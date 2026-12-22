# SPDX-License-Identifier: GPL-3.0-or-later
"""
Tree structure analysis for wind vertex colours.

Everything here works on plain numpy arrays read from a mesh in object mode:

- faces are split into bark and leaves by material (see resolve_roles);
- separate bark pieces are bridged to the piece they come closest to, so
  the bark becomes one connected graph rooted at the trunk base;
- geodesic distance from the trunk base runs over that graph (Dijkstra);
- a merge tree of that distance splits the bark into chains: vertices are
  taken from the farthest one down, every tip starts a chain, and where two
  chains meet the shorter one normally becomes a child of the longer one.
  A continuous stem reaching the top of the crown keeps its path past
  attached side branches (tiny chains are bark bumps and get absorbed);
- the trunk chain is cut at the first fork whose side chain is about as long
  as the rest of the trunk, so a crown that splits into limbs gets one limb
  per chain instead of the longest limb counting as trunk;
- leaf cards attach to wood or to an edge of another card.

Colour values are produced in display (sRGB) space, which is what the bytes
of a byte colour attribute hold and what FBX exports by default.
"""

import hashlib
import heapq
import itertools
import math
import re

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_point_line
from mathutils.interpolate import poly_3d_calc
from mathutils.kdtree import KDTree

# BARE: bark of dead or leafless branches; part of the tree's structure, but
# no leaf hangs on it.
BARK, LEAF, SKIP, BARE = 0, 1, 2, 3
ROLE_IDS = {'BARK': BARK, 'LEAF': LEAF, 'SKIP': SKIP, 'BARE': BARE}
WOOD = (BARK, BARE)

LEAF_WORDS = ("leaf", "leaves", "foliage", "frond", "needle", "petal", "blossom",
              "flower", "grass", "лист", "хвоя", "иголк", "трав")
BARE_WORDS = ("dead", "dry", "bare", "сух", "мертв", "мёртв", "голы")
BARK_WORDS = ("bark", "trunk", "branch", "wood", "stem", "кора", "ствол", "ветк")

# Leaf cards are small loose islands; bark pieces are big. Face-weighted
# median island size of a material at or below this means leaves.
LEAF_ISLAND_MAX_VERTS = 64
# Default maximum vertex gap in mesh-local Blender units for sharing a foliage-only G phase.
DEFAULT_PHASE_GAP = 0.005
# Additional stem-to-edge tolerance on trees, in local mesh units.
DEFAULT_CARD_GAP = 0.0
# Isolated cards often overlap at their bases. Only the first fifth
# of a parent card can be a shared base.
CARD_BASE_FRACTION = 0.2

UV_KEY_STEP = 1e-5

# Share of tree height above a trunk fork where more stems can leave.
FORK_ZONE = 0.1
# A crown splits into stems in the lower part of a tree; near the top of a
# conifer every upward branch is long next to the little trunk left, which
# is no fork.
FORK_MAX_HEIGHT = 0.6
# A single basal bark piece reaching this share of the wood height is
# evidence of a continuous leader, including on a leaning tree.
LEADER_MIN_HEIGHT = 0.9
# Share of tree height: bark pieces this close count as touching.
CONTACT_GAP = 0.015


class TreeError(Exception):
    pass


def mesh_array(coll, attr, dtype, width=1):
    """Bulk-read a scalar or vector property using Blender's native dtype."""
    shape = len(coll) if width == 1 else (len(coll), width)
    buf = np.empty(shape, dtype=dtype)
    coll.foreach_get(attr, buf.ravel())
    return buf


def next_corners(count, starts):
    """Successor of each loop, wrapping at the end of each polygon."""
    nxt = np.arange(count) + 1
    if len(starts):
        ends = np.append(starts[1:], count) - 1
        nxt[ends] = starts
    return nxt


class MeshData:
    """Plain arrays of a mesh (the mesh must not be in edit mode)."""

    def __init__(self, me):
        nv, nl, npoly = len(me.vertices), len(me.loops), len(me.polygons)
        self.nv, self.nl, self.npoly = nv, nl, npoly
        self.co = mesh_array(me.vertices, "co", np.float32, 3).astype(np.float64)
        self.loop_vert = mesh_array(me.loops, "vertex_index", np.int32).astype(np.int64)
        self.poly_start = mesh_array(me.polygons, "loop_start", np.int32).astype(np.int64)
        self.poly_total = mesh_array(me.polygons, "loop_total", np.int32).astype(np.int64)
        self.poly_mat = mesh_array(me.polygons, "material_index", np.int32).astype(np.int64)
        self.poly_select = mesh_array(me.polygons, "select", bool)
        self.loop_poly = np.repeat(np.arange(npoly), self.poly_total)
        self.loop_next = next_corners(nl, self.poly_start)

    def checksum(self, uv=None):
        h = hashlib.blake2b(digest_size=16)
        for a in (self.co, self.loop_vert, self.poly_start, self.poly_mat):
            h.update(np.ascontiguousarray(a))
        if uv is not None:
            h.update(np.ascontiguousarray(uv))
        return h.hexdigest()

    def face_island_sizes(self):
        return face_island_sizes(self.nv, self.loop_vert, self.loop_vert[self.loop_next],
                                 self.loop_vert[self.poly_start])


def read_uv(me, name=None):
    """Per-corner UVs of the named (or active) UV map, or None."""
    layers = me.uv_layers
    layer = layers.get(name) if name else layers.active
    if layer is None:
        return None
    return mesh_array(layer.data, "uv", np.float32, 2).astype(np.float64)


def uv_keys(uv):
    """One int64 per corner; equal for corners at the same UV point."""
    q = np.round(uv / UV_KEY_STEP).astype(np.int64)
    return q[:, 0] * 4_000_000_007 + q[:, 1]


# --- graph helpers -----------------------------------------------------------

def components(n, a, b):
    """Connected components of a graph with n nodes and edges a[i]-b[i].

    Returns one label per node (the smallest node id of its component).
    """
    lab = np.arange(n)
    if len(a) == 0:
        return lab
    while True:
        m = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, a, m)
        np.minimum.at(new, b, m)
        while True:
            jumped = new[new]
            if np.array_equal(jumped, new):
                break
            new = jumped
        if np.array_equal(new, lab):
            return lab
        lab = new


def _group_order(groups, count):
    """Stable order and slice boundaries for each group, including empty ones."""
    bounds = np.empty(count + 1, np.int64)
    bounds[0] = 0
    np.cumsum(np.bincount(groups, minlength=count), out=bounds[1:])
    return np.argsort(groups, kind="stable"), bounds


def _csr(n, a, b, w):
    order, ptr = _group_order(np.concatenate([a, b]), n)
    dst = np.concatenate([b, a])
    return ptr, dst[order], np.concatenate([w, w])[order]


def _dijkstra(ptr, dst, w, sources, n, with_pred=False):
    dist = [math.inf] * n
    pred = [-1] * n if with_pred else None
    ip, ds, ws = ptr.tolist(), dst.tolist(), w.tolist()
    heap = []
    for s in sources:
        dist[s] = 0.0
        heap.append((0.0, s))
    heapq.heapify(heap)
    while heap:
        dd, x = heapq.heappop(heap)
        if dd > dist[x]:
            continue
        for k in range(ip[x], ip[x + 1]):
            y = ds[k]
            nd = dd + ws[k]
            if nd < dist[y]:
                dist[y] = nd
                if with_pred:
                    pred[y] = x
                heapq.heappush(heap, (nd, y))
    if with_pred:
        return np.array(dist), np.array(pred, np.int64)
    return np.array(dist)


def _kdtree(co, verts):
    kd = KDTree(len(verts))
    for v in verts.tolist():
        kd.insert(co[v], v)
    kd.balance()
    return kd


def _role_edges(md, face_role, roles):
    loops = np.flatnonzero(np.isin(face_role[md.loop_poly], roles))
    return md.loop_vert[loops], md.loop_vert[md.loop_next[loops]]


def _group_min_indices(groups, values):
    """First minimum per group, in group order. Stable ties matter at joints."""
    order = np.lexsort((values, groups))
    labels = groups[order]
    first = np.ones(len(order), bool)
    first[1:] = labels[1:] != labels[:-1]
    return order[first]


# --- material roles ----------------------------------------------------------

def guess_role_by_name(name):
    low = name.lower()
    if any(w in low for w in LEAF_WORDS):
        return LEAF
    if any(w in low for w in BARE_WORDS):
        return BARE
    if any(w in low for w in BARK_WORDS) or re.search(r"(?<![a-z])limbs?(?![a-z])", low):
        return BARK
    return None


def resolve_roles(md, slot_roles, slot_names):
    """Role per material slot. slot_roles holds 'AUTO'/'BARK'/'BARE'/'LEAF'/'SKIP'.

    AUTO goes by the material name first, then by island size: leaf cards
    are small loose islands.
    """
    return resolve_face_slots(md.poly_mat, slot_roles, slot_names, md.face_island_sizes)


def face_island_sizes(nv, edge_a, edge_b, face_vertex):
    labels = components(nv, edge_a, edge_b)
    return np.bincount(labels, minlength=nv)[labels[face_vertex]]


def resolve_face_slots(poly_mat, slot_roles, slot_names, face_sizes):
    """Resolve Auto by shape only when a face uses an unnamed/ambiguous slot."""
    if not slot_roles:
        slot_roles, slot_names = ['AUTO'], [""]
    roles = []
    undecided = []
    for i, (role, name) in enumerate(zip(slot_roles, slot_names)):
        if role != 'AUTO':
            roles.append(ROLE_IDS[role])
            continue
        guess = guess_role_by_name(name)
        roles.append(guess)
        if guess is None:
            undecided.append(i)
    if undecided:
        sizes = None
        poly_mat = np.clip(poly_mat, 0, len(roles) - 1)
        for i in undecided:
            faces = np.flatnonzero(poly_mat == i)
            if not len(faces):
                roles[i] = SKIP
                continue
            if sizes is None:
                sizes = face_sizes()
            median = np.median(sizes[faces])
            roles[i] = LEAF if median <= LEAF_ISLAND_MAX_VERTS else BARK
    return roles


def face_roles(md, roles):
    return np.take(roles, md.poly_mat, mode='clip')


# --- structure ---------------------------------------------------------------

class Tree:
    """Result of analyze(); per-vertex arrays have one entry per mesh vertex."""
    d = None          # geodesic distance from the trunk base (bark), nan elsewhere
    chain = None      # chain id per bark vertex, -1 elsewhere
    tip_d = None      # per chain
    base_d = None     # per chain: distance where it starts (attaches)
    parent = None     # per chain, -1 for the trunk
    fork_phase_candidates = None  # long chains starting near the detected trunk fork
    grow_on = None    # per chain: the chain it physically grows from (differs from
                      # parent only for crown stems made limbs, see _split_trunk)
    tip_vert = None   # per chain: its farthest vertex
    level = None      # per chain: 0 trunk, 1 limbs on the trunk, ...
    limb = None       # first branch off the trunk, used by the B gradient
    root = 0          # trunk chain id, None for foliage without wood
    axis = None       # xy of the trunk base
    height = 1.0
    zmin = 0.0
    leaf_island = None   # per vertex, -1 for non-leaf vertices
    leaf_count = 0
    phase_group = None   # G index per chain (-1 on trunk) or representative card on foliage
    foliage_ramp = None  # per vertex, normalized height within a freestanding card
    reed_height = None   # tallest stem above the origin for the ground fades in R and A
    reed_flutter_z = None  # highest point reached along each blade from its attachment
    reed_bend = None     # height above the pivot, normalized including solid seed heads
    reed_contacts = ()   # blade vertices, stem polygon, interpolation weights
    leaf_base = None     # per leaf island: vertex nearest to the bark
    leaf_host = None     # per leaf island: bark vertex it hangs on
    leaf_near = None     # per vertex: nearest bark vertex of a leaf vertex, -1 elsewhere
    leaf_joints = ()     # (corners, stem vertex, parent edge or None), parents first
    card_uv = None       # UVs, corner keys and stems shared by joint detection and paint
    bare = None          # per vertex: bark of the BARE role only (dead branches)
    graph = None         # (a, b): bark edges plus bridges
    bridges = 0
    bridge_pairs = None  # (n, 2): parent-side vertex, entry vertex of a loose bark piece
    island = None        # per vertex: bark island id, -1 elsewhere


def _surface(md, faces):
    starts = md.poly_start[faces].tolist()
    totals = md.poly_total[faces].tolist()
    polys = [md.loop_vert[s:s + t].tolist() for s, t in zip(starts, totals)]
    return BVHTree.FromPolygons(md.co.tolist(), polys), polys


def _surface_contacts(md, face_role, bark, island, max_gap):
    """Every bark vertex that comes within max_gap of the bark SURFACE of
    another island, as links (u, x, weight) to each corner x of the face it
    comes nearest to, weighted by the gap plus the way along that face.
    A low-poly trunk has its vertices a metre apart, so a branch touching it
    between two rings is far from any trunk vertex."""
    faces = np.flatnonzero(np.isin(face_role, WOOD))
    co = md.co
    bvh, polys = _surface(md, faces)
    face_isl = island[md.loop_vert[md.poly_start[faces]]].tolist()
    isl = island.tolist()
    links = []
    for u in bark.tolist():
        iu = isl[u]
        best = None
        for loc, _nrm, idx, dist in bvh.find_nearest_range(co[u], max_gap):
            if face_isl[idx] != iu and (best is None or dist < best[0]):
                best = (dist, idx, loc)
        if best is None:
            continue
        dist, idx, loc = best
        hit = np.array(loc)
        for x in polys[idx]:
            links.append((u, x, dist + float(np.linalg.norm(hit - co[x]))))
    return links


def _bridge_islands(co, bark, island, root_isl):
    """Links that join every bark island to the root island: [(u, v, gap)]."""
    n_isl = int(island[bark].max()) + 1
    if n_isl == 1:
        return []
    kd = _kdtree(co, bark)
    isl = island.tolist()
    best = {}
    for u in bark.tolist():
        iu = isl[u]
        for _co, v, dist in kd.find_n(co[u], 12):
            iv = isl[v]
            if iv != iu:
                key = (iu, iv)
                if key not in best or dist < best[key][0]:
                    best[key] = (dist, u, v)
                break
    links = [[] for _ in range(n_isl)]
    for (iu, iv), (dist, u, v) in best.items():
        links[iu].append((dist, iv, u, v))
        links[iv].append((dist, iu, v, u))

    members = [[] for _ in range(n_isl)]
    for v in bark.tolist():
        members[isl[v]].append(v)

    reached = [False] * n_isl
    bridges = []

    def grow(start):
        reached[start] = True
        heap = list(links[start])
        heapq.heapify(heap)
        while heap:
            dist, iv, u, v = heapq.heappop(heap)
            if reached[iv]:
                continue
            reached[iv] = True
            bridges.append((u, v, dist))
            for item in links[iv]:
                if not reached[item[1]]:
                    heapq.heappush(heap, item)

    grow(root_isl)
    while not all(reached):
        # A group of islands that only touch each other: link its closest
        # vertex to the reached part, then keep growing from there.
        best_link = None
        for i in range(n_isl):
            if reached[i]:
                continue
            step = max(1, len(members[i]) // 64)
            for u in members[i][::step]:
                found = kd.find(co[u], filter=lambda x: reached[isl[x]])
                if found[1] is not None and (best_link is None or found[2] < best_link[0]):
                    best_link = (found[2], i, found[1], u)
        dist, i, v, u = best_link
        bridges.append((v, u, dist))
        grow(i)
    return bridges


def analyze(md, face_role, fork_ratio=0.5, min_branch=0.01, fork_angle=math.radians(40.0),
            phase_gap=DEFAULT_PHASE_GAP, card_gap=DEFAULT_CARD_GAP, uv=None, reed_roles=None):
    """Build the Tree for a mesh. min_branch is a fraction of tree height,
    fork_angle in radians."""
    tree = Tree()
    co = md.co
    nv = md.nv

    ba, bb = _role_edges(md, face_role, WOOD)
    bark_mask = np.zeros(nv, bool)
    bark_mask[ba] = True
    # Each face is a closed loop, so both edge columns cover the same vertices.
    bark = np.flatnonzero(bark_mask)
    leaves = _group_leaves(tree, md, face_role)
    if not len(bark):
        if not len(leaves):
            raise TreeError("No paintable faces: assign a Leaves or Bark material role")
        tree.root = None
        tree.level = np.empty(0, np.int64)
        tree.zmin = float(co[leaves, 2].min())
        tree.height = max(float(np.ptp(co[leaves, 2])), 1e-6)
        if reed_roles is not None:
            _reeds(tree, md, leaves, reed_roles, uv)
        else:
            tree.phase_group = _foliage_phase_groups(tree, md, leaves, phase_gap)
            tree.foliage_ramp = _foliage_ramp(tree, md, leaves)
        return tree

    lab = components(nv, ba, bb)
    island = np.full(nv, -1, np.int64)
    island[bark] = np.unique(lab[bark], return_inverse=True)[1].ravel()
    tree.island = island

    zs = co[bark, 2]
    zmin = float(zs.min())
    tree.zmin = zmin
    height = max(float(zs.max()) - zmin, 1e-6)
    root_v = int(bark[np.argmin(zs)])
    root_isl = island[root_v]
    in_root = bark[island[bark] == root_isl]
    sources = in_root[co[in_root, 2] <= zmin + 0.01 * height]
    tree.axis = co[sources, :2].mean(axis=0)
    tree.height = height

    bark_lengths = np.linalg.norm(co[ba] - co[bb], axis=1)
    bridges = _bridge_islands(co, bark, island, root_isl)
    if bridges:
        contacts = _surface_contacts(md, face_role, bark, island, CONTACT_GAP * height)
        # A piece of bark attaches where it is nearest to the root along the
        # tree, not where its gap is smallest: in a dense crown a piece can
        # touch a neighbour with its tip, and then its gradient would run
        # backwards. Walk over every contact, then keep, per island, the
        # contact the shortest path came in through.
        links = bridges + contacts
        lu = np.array([l[0] for l in links], np.int64)
        lv = np.array([l[1] for l in links], np.int64)
        lw = np.array([max(l[2], 1e-6) for l in links])
        ptr, dst, w = _csr(nv, np.concatenate([ba, lu]), np.concatenate([bb, lv]),
                           np.concatenate([bark_lengths, lw]))
        d_all, pred = _dijkstra(ptr, dst, w, sources.tolist(), nv, with_pred=True)
        entries = bark[_group_min_indices(island[bark], d_all[bark])]
        weight = {}
        for u, v, wt in links:
            for key in ((u, v), (v, u)):
                if wt < weight.get(key, math.inf):
                    weight[key] = wt
        bridges = []
        for m in entries.tolist():
            u = int(pred[m])
            if island[m] != root_isl and u >= 0 and island[u] != island[m]:
                bridges.append((u, m, weight[(u, m)]))
    tree.bridges = len(bridges)
    tree.bridge_pairs = np.array([(b[0], b[1]) for b in bridges], np.int64).reshape(-1, 2)
    if bridges:
        bu, bv = tree.bridge_pairs.T
        bw = np.array([max(b[2], 1e-6) for b in bridges])
        ga, gb = np.concatenate([ba, bu]), np.concatenate([bb, bv])
        gw = np.concatenate([bark_lengths, bw])
    else:
        ga, gb = ba, bb
        gw = bark_lengths
    tree.graph = (ga, gb)  # bark edges and bridges
    ptr, dst, w = _csr(nv, ga, gb, gw)
    d = _dijkstra(ptr, dst, w, sources.tolist(), nv)
    d[~bark_mask] = np.nan
    tree.d = d

    leader_tip = None
    if bridges:
        tip = int(in_root[np.argmax(d[in_root])])
        if co[tip, 2] >= zmin + LEADER_MIN_HEIGHT * height:
            leader_tip = tip
    _merge_tree(tree, bark, ptr, dst, min_branch * height, leader_tip)
    tree.fork_phase_candidates = _split_trunk(tree, co, fork_ratio, fork_angle)
    _branch_groups(tree, co)
    # leaves never hang on bare (dead) bark, unless there is nothing else
    live = np.zeros(nv, bool)
    live[md.loop_vert[face_role[md.loop_poly] == BARK]] = True
    tree.bare = bark_mask & ~live
    live_bark = np.flatnonzero(live)
    _hang_leaves(tree, md, face_role, leaves, live_bark if len(live_bark) else bark, card_gap, uv)
    return tree


def _merge_tree(tree, bark, ptr, dst, min_len, leader_tip=None):
    d = tree.d
    dl = d.tolist()
    ip, ds = ptr.tolist(), dst.tolist()
    order = bark[np.argsort(-d[bark], kind="stable")].tolist()

    uf = list(range(len(dl)))

    def find(x):
        while uf[x] != x:
            uf[x] = uf[uf[x]]
            x = uf[x]
        return x

    added = [False] * len(dl)
    chain = [-1] * len(dl)
    tip_d, base_d, parent, tip_vert, alive = [], [], [], [], []
    # comp root -> [max d, current chain, members or None, chains]
    # members are kept only while the comp is short enough to be absorbed.
    comp = {}

    for v in order:
        dv = dl[v]
        roots = []
        for k in range(ip[v], ip[v + 1]):
            u = ds[k]
            if added[u]:
                r = find(u)
                if r not in roots:
                    roots.append(r)
        added[v] = True
        if not roots:
            c = len(tip_d)
            tip_d.append(dv)
            base_d.append(dv)
            parent.append(-1)
            tip_vert.append(v)
            alive.append(True)
            comp[v] = [dv, c, [v], [c]]
            chain[v] = c
            continue
        roots.sort(key=lambda r: -comp[r][0])
        if len(roots) > 1 and leader_tip is not None and added[leader_tip]:
            # Keep the continuation of the basal stem through this junction.
            # Within min_len of its tip even a ring of bark can look like a fork.
            leader = find(leader_tip)
            if leader in roots and comp[leader][0] - dv >= min_len:
                roots.remove(leader)
                roots.insert(0, leader)
        elder = comp[roots[0]]
        for r in roots[1:]:
            young = comp.pop(r)
            if young[0] - dv < min_len and young[2] is not None:
                for m in young[2]:
                    chain[m] = elder[1]
                for c in young[3]:
                    alive[c] = False
            else:
                parent[young[1]] = elder[1]
                base_d[young[1]] = dv
                elder[3].extend(young[3])
            if elder[2] is not None:
                if young[2] is None:
                    elder[2] = None
                else:
                    elder[2].extend(young[2])
            uf[r] = roots[0]
        uf[v] = roots[0]
        chain[v] = elder[1]
        if elder[2] is not None:
            elder[2].append(v)
            if elder[0] - dv >= min_len:
                elder[2] = None

    # Remaining comps: normally one (the bridges connect all bark).
    roots_left = [c[1] for c in comp.values()]
    chain = np.array(chain, np.int64)
    alive_ids = np.flatnonzero(alive)
    remap = np.full(len(alive), -1, np.int64)
    remap[alive_ids] = np.arange(len(alive_ids))
    chain[chain >= 0] = remap[chain[chain >= 0]]
    tree.chain = chain
    tree.tip_d = np.array(tip_d)[alive_ids]
    tree.base_d = np.array(base_d)[alive_ids]
    par = np.array(parent, np.int64)[alive_ids]
    par[par >= 0] = remap[par[par >= 0]]
    tree.parent = par
    tree.tip_vert = np.array(tip_vert, np.int64)[alive_ids]
    roots_left = [int(remap[c]) for c in roots_left]
    for c in roots_left:
        tree.base_d[c] = float(np.nanmin(d[chain == c]))
    # the trunk is the remaining chain that holds the distance origin
    tree.root = min(roots_left, key=lambda c: tree.base_d[c])


def _split_trunk(tree, co, fork_ratio, fork_angle):
    """End the trunk at the first fork whose side chain is about as long as
    the rest of the trunk and grows upward like a second stem (within
    fork_angle of vertical); the trunk's continuation becomes a limb.
    A long side branch that goes sideways (a conifer's) is not a fork."""
    root = tree.root
    tree.grow_on = tree.parent.copy()
    kids = np.flatnonzero(tree.parent == root)
    if not len(kids) or fork_ratio <= 0:
        return
    top = tree.tip_d[root]
    cos_max = math.cos(fork_angle)
    z_limit = tree.zmin + FORK_MAX_HEIGHT * tree.height

    def stem(c):
        """Long as the rest of the trunk and growing upward: a second stem."""
        if tree.tip_d[c] - tree.base_d[c] < fork_ratio * (top - tree.base_d[c]):
            return False
        vs = np.flatnonzero(tree.chain == c)
        base = co[vs[np.argmin(tree.d[vs])]]
        if base[2] > z_limit:
            return False
        way = co[tree.tip_vert[c]] - base
        return way[2] >= cos_max * np.linalg.norm(way)

    fork = next((tree.base_d[c] for c in kids[np.argsort(tree.base_d[kids])] if stem(c)), None)
    if fork is None:
        return
    limb = len(tree.tip_d)
    tree.tip_d = np.append(tree.tip_d, top)
    tree.base_d = np.append(tree.base_d, fork)
    tree.parent = np.append(tree.parent, root)
    tree.grow_on = np.append(tree.grow_on, root)
    tree.tip_vert = np.append(tree.tip_vert, tree.tip_vert[root])
    upper = (tree.chain == root) & (tree.d > fork)
    tree.chain[upper] = limb
    moved = (tree.parent == root) & (tree.base_d > fork)
    moved[limb] = False
    tree.parent[moved] = limb
    tree.grow_on[moved] = limb
    tree.tip_d[root] = fork
    lower = np.flatnonzero(tree.chain == root)
    tree.tip_vert[root] = lower[np.argmax(tree.d[lower])]
    # A crown often splits into several stems a little apart: stems that
    # leave the trunk's continuation just above the fork are limbs of
    # their own. They still grow on that continuation (grow_on), which
    # their blue starts from.
    zone = FORK_ZONE * tree.height
    for c in np.flatnonzero((tree.parent == limb) & (tree.base_d <= fork + zone)):
        if stem(c):
            tree.parent[c] = root

    # A broad fork can form several junctions close together, on either arm.
    # Large lateral arms leaving this fork need their own wind phase even
    # when they do not qualify as upright stems for the blue bend gradient.
    return ((tree.base_d >= fork) & (tree.base_d <= fork + zone)
            & (tree.tip_d - tree.base_d >= fork_ratio * (top - tree.base_d)))


def _branch_groups(tree, co):
    """Resolve levels, bend limbs and phase owners together, parent first."""
    n = len(tree.tip_d)
    level = np.full(n, -1, np.int64)
    level[tree.parent < 0] = 0
    limb = np.arange(n)
    phase = np.arange(n)
    candidates = tree.fork_phase_candidates
    for c in range(n):
        path = []
        x = c
        while level[x] < 0:
            path.append(x)
            x = tree.parent[x]
        for child in reversed(path):
            parent = tree.parent[child]
            level[child] = level[parent] + 1
            if level[child] == 1:
                continue
            limb[child] = limb[parent]
            # Only large arms of the fork can start another phase. Branches
            # that left the trunk lower down keep their original group.
            if (candidates is not None and candidates[child]
                    and tree.base_d[limb[child]] >= tree.tip_d[tree.root]):
                continue
            phase[child] = phase[parent]
    tree.level = level
    tree.limb = limb
    # Rank the owners once. Changing the seed only changes their G values.
    # Stable angular order keeps chain ID as the tie-breaker.
    heads = np.flatnonzero(phase == np.arange(n))
    heads = heads[heads != tree.root]
    xy = co[tree.tip_vert[heads], :2] - tree.axis
    angles = np.arctan2(xy[:, 1], xy[:, 0])
    rank = np.full(n, -1, np.int64)
    rank[heads[np.argsort(angles, kind="stable")]] = np.arange(len(heads))
    tree.phase_group = rank[phase]


def _group_leaves(tree, md, face_role):
    """Connected cards using leaf faces only, even if another material shares vertices."""
    la, lb = _role_edges(md, face_role, (LEAF,))
    leaves = np.unique(la)
    tree.leaf_island = np.full(md.nv, -1, np.int64)
    if len(leaves):
        lab = components(md.nv, la, lb)
        groups, inverse = np.unique(lab[leaves], return_inverse=True)
        tree.leaf_island[leaves] = inverse.ravel()
        tree.leaf_count = len(groups)
    return leaves


def _phase_cells_touch(probes, members, gap, cell_trees):
    if len(probes) > len(members):
        probes, members = members, probes
    if len(members) < 16:
        return any(math.dist(p, q) <= gap for p in probes for q in members)

    # Avoid a Cartesian product of two dense neighbouring cells with no contact.
    # Cell-local units keep KDTree's float32 search well scaled. The final
    # inclusive test still uses the input coordinates at double precision.
    key = id(members)
    origin = members[0]
    kd = cell_trees.get(key)
    if kd is None:
        kd = KDTree(len(members))
        for i, q in enumerate(members):
            kd.insert(tuple((x - y) / gap for x, y in zip(q, origin)), i)
        kd.balance()
        cell_trees[key] = kd
    for p in probes:
        pos = tuple((x - y) / gap for x, y in zip(p, origin))
        for _, i, _distance in kd.find_range(pos, 1.000001):
            if math.dist(p, members[i]) <= gap:
                return True
    return False


def _foliage_phase_groups(tree, md, leaves, phase_gap):
    """Link foliage cards by vertex-to-vertex distance, including chains of contacts."""
    islands = tree.leaf_island[leaves]
    points, first, inverse = np.unique(md.co[leaves], axis=0, return_index=True, return_inverse=True)
    # Collapse exact duplicates first so an import seam gets one spatial query per position.
    owners = islands[first]
    other = owners[inverse.ravel()]
    shared = islands != other
    groups = components(tree.leaf_count, islands[shared], other[shared])
    if phase_gap == 0 or np.all(groups == groups[0]):
        return groups
    if phase_gap >= np.linalg.norm(np.ptp(points, axis=0)):
        return np.zeros_like(groups)

    # Even opposite corners of a half-gap cell are within range. Join each
    # occupied cell once, then find at most one contact between neighbouring cells.
    parent = groups.tolist()
    remaining = len(np.unique(groups))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a, b):
        nonlocal remaining
        if a != b:
            parent[max(a, b)] = min(a, b)
            remaining -= 1

    cell_size = phase_gap * (0.5 + 1e-12)  # include roundoff at the two-cell search boundary
    cells = {}
    for point, owner in zip(points.tolist(), owners.tolist()):
        cell = tuple(math.floor(x / cell_size) for x in point)
        if cell in cells:
            first, members = cells[cell]
            join(root(first), root(owner))
            members.append(point)
        else:
            cells[cell] = (owner, [point])
        if remaining == 1:
            return np.zeros_like(groups)

    # Examine each cell pair once. A separation of three cell indices on
    # any axis puts all points farther apart than the inclusive threshold.
    offsets = [delta for delta in itertools.product(range(-2, 3), repeat=3) if delta > (0, 0, 0)]
    cell_trees = {}
    for (x, y, z), (owner, members) in cells.items():
        for dx, dy, dz in offsets:
            other = cells.get((x + dx, y + dy, z + dz))
            if other is None:
                continue
            other_owner, neighbours = other
            a, b = root(owner), root(other_owner)
            if a != b and _phase_cells_touch(members, neighbours, phase_gap, cell_trees):
                join(a, b)
                if remaining == 1:
                    return np.zeros_like(groups)
    return np.array([root(i) for i in range(tree.leaf_count)], dtype=np.int64)


def _island_bounds(points, groups, count):
    low = np.full((count, points.shape[1]), np.inf)
    high = np.full_like(low, -np.inf)
    np.minimum.at(low, groups, points)
    np.maximum.at(high, groups, points)
    return low, high


def _foliage_ramp(tree, md, leaves):
    """Pin the whole bottom edge of each card. Flat cards use their longest planar axis."""
    groups = tree.leaf_island[leaves]
    points = md.co[leaves]
    low, high = _island_bounds(points, groups, tree.leaf_count)
    span = high - low
    flat = span[:, 2] <= span.max(axis=1) * 1e-6
    axis = np.where(flat, span[:, :2].argmax(axis=1), 2)[groups]
    length = span[groups, axis]
    offset = points[np.arange(len(leaves)), axis] - low[groups, axis]
    ramp = np.zeros(md.nv)
    ramp[leaves] = np.divide(offset, length, out=np.zeros_like(offset), where=length > 0)
    return ramp


def _blade_ends(a, b, quad, island, parts, uv):
    """Find the two ends of a ribbon even when a fold hides them in projection."""
    # On a one-quad-wide strip only the two end edges have both vertices
    # used by a single face. Single quads have four such edges.
    uses = np.bincount(a, minlength=len(island))
    terminal = (uses[a] == 1) & (uses[b] == 1) & quad
    ends = {}
    for u, v in zip(a[terminal], b[terminal]):
        ends.setdefault(island[u], []).append([u, v])
    ends = {i: pair for i, pair in ends.items()
            if len(pair) == 2 and len(set(pair[0] + pair[1])) == 4 and uses[parts[i]].max() == 2}
    if uv is None:
        return ends

    # Triangulated and wider strips can still have straight end rows in UV.
    # Ignore seams and never assume which way the texture is oriented.
    groups = island[a]
    coords = np.empty((len(island), 2), dtype=uv.dtype)
    coords[a] = uv
    split = np.any(coords[a] != uv, axis=1)
    low, high = _island_bounds(uv, groups, len(parts))
    span = high - low
    narrow = (span.min(axis=1) > 0) & (span.max(axis=1) > 2 * span.min(axis=1))
    narrow[groups[split]] = False
    for i in np.flatnonzero(narrow):
        vs = parts[i]
        if i in ends or len(vs) < 6:
            continue
        axis = span[i].argmax()
        t = coords[vs, axis]
        margin = 0.01 * span[i, axis]
        first = vs[t <= low[i, axis] + margin]
        last = vs[t >= high[i, axis] - margin]
        if len(first) >= 2 and len(last) >= 2 and len(first) + len(last) < len(vs):
            ends[i] = (first, last)
    return ends


def _plume_cards(md, a, b, island, span):
    """Distinguish open leaf cards from solid heads and their narrow open caps."""
    # Only edges used once form the outline. Interior diagonals and winding
    # must not change the result when a card is subdivided or triangulated.
    keys = np.minimum(a, b) * md.nv + np.maximum(a, b)
    _, first, count = np.unique(keys, return_index=True, return_counts=True)
    rim = first[count == 1]
    a, b = a[rim], b[rim]
    # A card has one continuous outline reaching the far end and back.
    # Adding both rims of a hollow stalk would make it look like a card.
    roots = components(md.nv, a, b)[a]
    length = np.linalg.norm(md.co[a] - md.co[b], axis=1)
    perimeter = np.bincount(roots, weights=length)
    outline = np.flatnonzero(perimeter)
    owners = island[outline]
    cards = np.zeros(len(span), bool)
    long_enough = perimeter[outline] >= 2 * np.linalg.norm(span[owners], axis=1)
    cards[owners[long_enough]] = True
    return cards


def _reeds(tree, md, leaves, roles, uv):
    """Loose upright stalks, blades and multi-card seed heads. No UV layout required."""
    co = md.co
    island = tree.leaf_island
    groups = island[leaves]
    order, bounds = _group_order(groups, tree.leaf_count)
    parts = np.split(leaves[order], bounds[1:-1])
    low, high = _island_bounds(co[leaves], groups, tree.leaf_count)
    span = high - low
    # Stalks originate in the bottom quarter of the clump, independent of the pivot.
    stem = ((low[:, 2] <= tree.zmin + 0.25 * tree.height) &
            (span[:, 2] > 1.5 * np.linalg.norm(span[:, :2], axis=1)))
    faces = island[md.loop_vert[md.poly_start]]
    stem[faces[roles == LEAF]] = False
    stem[faces[np.isin(roles, WOOD)]] = True
    if not stem.any():
        raise TreeError("No upright stems found. Use Auto for mixed materials or Bark for stems")
    surface, polys = _surface(md, np.flatnonzero((roles != SKIP) & stem[faces]))
    phase = tree.phase_group = np.full(tree.leaf_count, -1, np.int64)
    red = tree.foliage_ramp = np.zeros(md.nv)
    bend = tree.reed_bend = np.zeros(md.nv)
    flutter_z = tree.reed_flutter_z = co[:, 2].copy()
    blades = np.zeros(tree.leaf_count, bool)
    roots = np.zeros(md.nv, bool)
    # Ground fades depend on stems alone, regardless of what grows at their tips.
    tree.reed_height = max(0.0, high[stem, 2].max())
    tree.reed_contacts = []
    tips = np.zeros_like(low)
    unique = {}
    stalks = np.flatnonzero(stem)
    for i in stalks:
        vs = parts[i]
        xyz = co[vs]
        # Duplicate plants must not separate during playback.
        key = xyz[np.lexsort(xyz.T)].tobytes()
        phase[i] = unique.setdefault(key, len(unique))
        top = high[i, 2]
        bend[vs] = np.maximum(xyz[:, 2], 0)
        tips[i] = xyz[xyz[:, 2] >= top - span[i, 2] * 0.01].mean(axis=0)

    tip_tree = _kdtree(tips, stalks)
    foliage = (roles != SKIP) & ~stem[faces]
    loops = np.flatnonzero(foliage[md.loop_poly])
    a, b = md.loop_vert[loops], md.loop_vert[md.loop_next[loops]]
    quad = md.poly_total[md.loop_poly[loops]] == 4
    ends = _blade_ends(a, b, quad, island, parts, uv[loops] if uv is not None else None)
    cards = _plume_cards(md, a, b, island, span)
    solid_bases = {}

    for i in np.flatnonzero(~stem):
        vs = parts[i]
        xyz = co[vs]
        center = xyz.mean(axis=0)
        _, k, gap = tip_tree.find(center)
        # A separate, compact cap above the stem can protrude past the head
        # radius. Keep it with the head without widening the search below.
        radius = span[k, 2] / 8
        at_tip = low[i, 2] >= 0 and gap <= radius and (
            np.linalg.norm(xyz - tips[k], axis=1).max() <= radius or
            (low[i, 2] >= high[k, 2] and np.linalg.norm(span[i]) <= radius))
        if at_tip:
            phase[i] = phase[k]
            if not cards[i]:
                # Solid heads and their caps continue the stalk's height gradient.
                bend[vs] = xyz[:, 2]
                margin = span[i, 2] * 0.1
                solid_bases[i] = xyz[xyz[:, 2] <= low[i, 2] + margin].mean(axis=0)
                tips[i] = xyz[xyz[:, 2] >= high[i, 2] - margin].mean(axis=0)
                continue
            bend[vs] = bend[parts[k]].max()

        edges = ends.get(i)
        if edges is None:
            # Single cards and irregular blades have no unique pair of end edges.
            centered = xyz - center
            axis = np.linalg.svd(centered, full_matrices=False)[2][0]
            t = centered @ axis
            margin = 0.09 * np.ptp(t)
            edges = (vs[t <= t.min() + margin], vs[t >= t.max() - margin])
        centers = [co[edge].mean(axis=0) for edge in edges]
        if at_tip:
            # Each card in the plume flutters from its own base to its tip.
            base = np.argmin(np.linalg.norm(centers - tips[k], axis=1))
            height = tips[k, 2]
        else:
            hits = [surface.find_nearest(c) for c in centers]
            base = int(hits[1][3] < hits[0][3])
            point, _, face, _ = hits[base]
            poly = polys[face]
            phase[i] = phase[island[poly[0]]]
            weights = poly_3d_calc([Vector(co[v]) for v in poly], point)
            tree.reed_contacts.append((vs, poly, weights))
            height = point.z
        blades[i] = True
        roots[edges[base]] = True
        flutter_z[vs] = np.maximum(xyz[:, 2], height)

    # A detached spike can be closer to a neighbouring stalk than its own.
    # Follow solid joints from bottom to top, leaving separate stalks independent.
    if len(solid_bases) > 1:
        heads = _kdtree(tips, np.array(list(solid_bases)))
        for i in sorted(solid_bases, key=lambda j: high[j, 2]):
            base = solid_bases[i]
            _, parent, gap = heads.find(base)
            if (high[parent, 2] < high[i, 2] and gap <= span[i, 2] * 0.1
                    and gap < tip_tree.find(base)[2]):
                phase[i] = phase[parent]

    # Normalize once so the tallest solid tip still has room to bend.
    tallest = bend.max()
    if tallest > 0:
        bend /= tallest

    if blades.any():
        # All blades are disconnected, so one multi-source pass measures
        # travel along the mesh from each blade's own base edge.
        mask = blades[island[a]]
        a, b = a[mask], b[mask]
        edges = _csr(md.nv, a, b, np.linalg.norm(co[a] - co[b], axis=1))
        distance = _dijkstra(*edges, np.flatnonzero(roots), md.nv)
        for i in np.flatnonzero(blades):
            # A blade dipping below the pivot keeps its stem's G and B,
            # but its entire flutter ramp stays at zero, even with no fade.
            if low[i, 2] < 0:
                continue
            vs = parts[i]
            length = distance[vs].max()
            if length > 0:
                red[vs] = distance[vs] / length
            # At equal distances take the higher side of the blade first.
            path = vs[np.lexsort((-flutter_z[vs], distance[vs]))]
            flutter_z[path] = np.maximum.accumulate(flutter_z[path])


def _card_joints(tree, md, face_role, leaves, base, card_gap, uv):
    """Keep structural contacts at mesh precision. Only a card's base
    can bridge a gap, so a nearby tip won't join two independent cards."""
    co = md.co
    eps = tree.height * np.finfo(np.float32).eps
    faces = np.flatnonzero(face_role == LEAF)
    bvh, polys = _surface(md, faces)
    island = tree.leaf_island
    contacts = {}
    nearby = {}
    for u in leaves.tolist():
        i = island[u]
        tolerance = min(card_gap, base[i]) if u == tree.leaf_base[i] else 0.
        radius = max(eps, tolerance)
        for _, _, face, _ in bvh.find_nearest_range(co[u], radius):
            poly = polys[face]
            j = island[poly[0]]
            if i == j:
                continue
            first = md.poly_start[faces[face]]
            for corner, a in enumerate(poly):
                b = poly[(corner + 1) % len(poly)]
                hit, f = intersect_point_line(co[u], co[a], co[b])
                if 0 <= f <= 1 and math.dist(hit, co[u]) <= eps:
                    end = a if f < .5 else b
                    if math.dist(co[u], co[end]) > eps or np.array_equal(co[u], co[end]):
                        contacts.setdefault((i, j), {})[u] = (first + corner, f)
                        break
                if tolerance:
                    if f < 0:
                        hit, f = co[a], 0.
                    elif f > 1:
                        hit, f = co[b], 1.
                    gap = math.dist(hit, co[u])
                    if gap <= tolerance:
                        candidate = (gap, first + corner, f)
                        if (i, j) not in nearby or candidate < nearby[i, j]:
                            nearby[i, j] = candidate
    if not contacts and not nearby:
        return

    # Crossed planes share a spine. A single contact between two such
    # groups is a branch joint, not another plane of the same twig.
    crossed = [(i, j) for (i, j), hits in contacts.items() if len(hits) > 1]
    group = components(tree.leaf_count, *np.asarray(crossed).T) if crossed else np.arange(tree.leaf_count)
    paired = {group[i] for i, _ in crossed}
    cards = island[leaves]
    # Each card's nearest point is already known. Reduce only those points
    # to find the root for a group of crossed cards.
    if crossed:
        nearest = np.full(tree.leaf_count, np.inf)
        np.minimum.at(nearest, group, base)
        tied = base == nearest[group]
        closest = np.full(tree.leaf_count, md.nv, np.int64)
        np.minimum.at(closest, group[tied], tree.leaf_base[tied])
        base = nearest[group]
    loops = np.flatnonzero(face_role[md.loop_poly] == LEAF)
    stems = tree.leaf_base if uv is None else _card_uv(tree, md, loops, uv)[1]
    span = np.zeros(tree.leaf_count)
    np.maximum.at(span, cards, np.linalg.norm(co[leaves] - co[stems[cards]], axis=1))

    def shared_base(i, j, u):
        if group[i] in paired or group[j] in paired:
            return False
        parent = math.dist(co[u], co[stems[j]]) / max(span[j], eps)
        if parent > CARD_BASE_FRACTION:
            return False
        child = math.dist(co[u], co[stems[i]]) / max(span[i], eps)
        return math.hypot(parent, child) <= math.sqrt(2) * CARD_BASE_FRACTION

    parents = {}
    for (i, j), hits in contacts.items():
        child, parent = group[i], group[j]
        if child == parent or base[child] <= eps:
            continue
        u, edge = next(iter(hits.items()))
        if shared_base(i, j, u):
            continue
        # Two contacts at different positions can be overlapping base edges.
        # A duplicated joint vertex gives the same contact in both directions.
        reverse = contacts.get((j, i))
        if reverse and (base[parent] >= base[child] - eps or
                        not np.array_equal(co[u], co[next(iter(reverse))])):
            continue
        candidate = (base[parent], parent, u, edge)
        if child not in parents or candidate < parents[child]:
            parents[child] = candidate
    # A gap must be smaller than the distance to wood. Prefer direct
    # contacts, then the closest parent edge toward the trunk.
    for (i, j), (gap, loop, f) in sorted(nearby.items(), key=lambda item: item[1]):
        child, parent = group[i], group[j]
        if (child in parents or base[parent] >= base[child] or gap >= base[child]
                or shared_base(i, j, tree.leaf_base[i])):
            continue
        # A nearby descendant must never turn an exact chain into a cycle.
        seen = {child}
        ancestor = parent
        while ancestor in parents and ancestor not in seen:
            seen.add(ancestor)
            ancestor = parents[ancestor][1]
        if ancestor not in seen:
            parents[child] = (base[parent], parent, tree.leaf_base[i], (loop, f))
    children = {}
    for child, (_, parent, u, edge) in parents.items():
        children.setdefault(parent, []).append((child, u, edge))
    # Start at wood. Cyclic or ambiguous groups without a root keep their
    # ordinary UV-based gradients.
    # A shared edge alone can just be a UV seam or a duplicated backside.
    # Only re-anchor a standalone pair if a vertex lies inside another edge.
    spines = {group[i] for i, j in crossed
              if any(0 < f < 1 for _, f in contacts[i, j].values())}
    pending = sorted((children.keys() | spines) - parents.keys())
    if not pending:
        return
    owners = group[island[md.loop_vert[loops]]]
    order, bounds = _group_order(owners, tree.leaf_count)
    ordered = loops[order]
    joints = []
    while pending:
        parent = pending.pop()
        if parent in paired and parent not in parents:
            corners = ordered[bounds[parent]:bounds[parent + 1]]
            verts = md.loop_vert[corners]
            root = closest[parent]
            tree.leaf_host[island[verts]] = tree.leaf_near[root]
            joints.append((corners, root, None))
        for child, u, (a, f) in children.get(parent, ()):
            corners = ordered[bounds[child]:bounds[child + 1]]
            tree.leaf_host[island[md.loop_vert[corners]]] = tree.leaf_host[island[md.loop_vert[a]]]
            joints.append((corners, u, (a, md.loop_next[a], f)))
            pending.append(child)
    tree.leaf_joints = joints


def _hang_leaves(tree, md, face_role, leaves, bark, card_gap, uv):
    tree.leaf_near = np.full(md.nv, -1, np.int64)
    if not len(leaves):
        tree.leaf_base = np.zeros(0, np.int64)
        tree.leaf_host = np.zeros(0, np.int64)
        return
    isl = tree.leaf_island[leaves]
    kd = _kdtree(md.co, bark)
    near_v = np.empty(len(leaves), np.int64)
    near_d = np.empty(len(leaves))
    co = md.co
    for i, v in enumerate(leaves.tolist()):
        _c, idx, dist = kd.find(co[v])
        near_v[i] = idx
        near_d[i] = dist
    picks = _group_min_indices(isl, near_d)
    tree.leaf_base = leaves[picks]
    tree.leaf_host = near_v[picks]
    tree.leaf_near[leaves] = near_v
    if tree.leaf_count > 1:
        _card_joints(tree, md, face_role, leaves, near_d[picks], card_gap, uv)


# --- colours -----------------------------------------------------------------

class PaintParams:
    # The engine sways the trunk itself (by height, as in Crysis), so the
    # trunk stays at B = 0. B grows with distance along a limb (a branch on
    # the trunk) and everything growing on it reads the same function, so
    # the colour where a branch or a leaf attaches is exactly its parent's,
    # for any curve. Large fork arms can have independent phases in G.
    bend_power = 2.0       # steepness of B: 1 is linear
    rigid_leafless = True  # branches carrying no leaves keep the B of their attachment
    group_seed = 0
    flutter_power = 3.0    # steepness of R from leaf stem to tip
    ground_height = 0.30  # share of tallest reed above the pivot used to fade in flutter
    # fixed, not shown to the user
    bend_min_length = 0.15  # share of height: a gradient is never squeezed into less
    leaf_ramp = 0.5        # 0: a leaf takes its host's B; 1: B keeps growing along the leaf
    group_low = 0.05       # limb G values are spread over [low, high]
    group_high = 0.8       # (kept below trunk_g so no limb looks like the trunk)
    trunk_g = 1.0
    flutter_by_uv = True   # one stem per leaf card type, same R for corners at one UV point
    bark_flutter = 0.0


class _Bend:
    """B as a function of (chain, distance from the trunk base)."""

    def __init__(self, tree, p):
        self.tree = tree
        self.power = p.bend_power
        root = tree.root
        n = len(tree.tip_d)
        min_len = max(p.bend_min_length * tree.height, 1e-6)
        # Propagate flexibility and the farthest moving tip in one pass.
        moving = np.full(n, not p.rigid_leafless, bool)
        moving[tree.chain[tree.leaf_host]] = True
        tips = tree.tip_d.copy()
        for c in np.argsort(-tree.level, kind="stable"):
            par = tree.parent[c]
            if par >= 0 and moving[c]:
                moving[par] = True
                tips[par] = max(tips[par], tips[c])

        # A leafless branch (and all it carries) is held at the B of the
        # point where the first leafless branch on its way attaches.
        self.held_at = np.full(n, -1, np.int64)
        if p.rigid_leafless:
            for c in np.lexsort((tree.level, tree.base_d)):
                par = tree.grow_on[c]
                if par < 0:
                    continue
                if self.held_at[par] >= 0:
                    self.held_at[c] = self.held_at[par]
                elif not moving[c]:
                    self.held_at[c] = c
        limb = tree.limb
        self.base = tree.base_d[limb]
        self.span = np.maximum(tips[limb] - self.base, min_len)
        self.start = np.zeros(n)
        # crown stems made limbs start from the limb they grow on
        for c in np.argsort(tree.base_d, kind="stable"):
            on = tree.grow_on[c]
            if limb[c] == c and on >= 0 and on != root:
                self.start[limb == c] = self(np.array([on]), np.array([tree.base_d[c]]))[0]

    def __call__(self, c, d):
        held = self.held_at[c]
        on_hold = held >= 0
        c = np.where(on_hold, held, c)
        d = np.where(on_hold, self.tree.base_d[np.maximum(held, 0)], d)
        t = np.clip((d - self.base[c]) / self.span[c], 0.0, 1.0) ** self.power
        b = self.start[c] + (1.0 - self.start[c]) * t
        return np.where(c == self.tree.root, 0.0, b)


def _phase_value(index, p):
    offset = (p.group_seed * 0.2718281828) % 1.0
    return p.group_low + (p.group_high - p.group_low) * ((offset + index * 0.6180339887498949) % 1.0)


def card_keys(md, uv, loops=slice(None)):
    """Dense corner IDs and count of distinct (material, UV point) pairs."""
    pairs = np.stack([md.poly_mat[md.loop_poly[loops]], uv_keys(uv[loops])], axis=1)
    unique, ids = np.unique(pairs, axis=0, return_inverse=True)
    return ids.ravel(), len(unique)


def _card_uv(tree, md, loops, uv):
    """Cache corner keys and the stem UV most copies of each card have nearest to bark."""
    if tree.card_uv is not None:
        cached, keys, stems = tree.card_uv
        if uv is cached or np.array_equal(uv, cached):
            return keys, stems
    keys, key_count = card_keys(md, uv, loops)
    lv = md.loop_vert
    stems = tree.leaf_base
    vkey = np.zeros(md.nv, np.int64)
    vkey[lv[loops]] = keys
    # card types: faces linked through the UV points they share
    lab = components(md.npoly + key_count, md.loop_poly[loops], md.npoly + keys)
    card = np.full(len(stems), -1, np.int64)
    card[tree.leaf_island[lv[loops]]] = lab[md.loop_poly[loops]]
    # votes: (card, uv key of its current stem)
    pairs, counts = np.unique(np.stack([card, vkey[stems]], axis=1), axis=0, return_counts=True)
    winners = _group_min_indices(pairs[:, 0], -counts)
    win_card, win_key = pairs[winners].T
    leaves = np.flatnonzero(tree.leaf_island >= 0)
    isl = tree.leaf_island[leaves]
    chosen = win_key[np.searchsorted(win_card, card)]
    hit = vkey[leaves] == chosen[isl]
    out = stems.copy()
    out[isl[hit]] = leaves[hit]
    tree.card_uv = (uv, keys, out)
    return keys, out


def ground_ramp(z, fade_height):
    """Smooth rise from zero at ground level. A zero width keeps a hard cutoff."""
    if fade_height <= 0:
        return z > 0
    t = np.clip(z / max(fade_height, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def compute_colors(tree, md, face_role, p, uv=None):
    """Per-corner RGB in sRGB space and the mask of corners it covers."""
    loop_role = face_role[md.loop_poly]
    if tree.root is None:
        leaf = loop_role == LEAF
        verts = md.loop_vert[leaf]
        t = tree.foliage_ramp[verts]
        rgb = np.zeros((md.nl, 3))
        rgb[leaf, 0] = t ** p.flutter_power
        rgb[leaf, 1] = _phase_value(tree.phase_group, p)[tree.leaf_island[verts]]
        if tree.reed_bend is None:
            rgb[leaf, 2] = t ** p.bend_power
        else:
            rgb[leaf, 0] *= ground_ramp(tree.reed_flutter_z[verts], tree.reed_height * p.ground_height)
            # Interpolate the painted B, not the height before applying Bend Curve.
            bend = tree.reed_bend ** p.bend_power
            for blade, poly, weights in tree.reed_contacts:
                bend[blade] = np.dot(bend[poly], weights)
            rgb[leaf, 2] = bend[verts]
        return rgb, leaf
    co = md.co
    nv = md.nv
    bend = _Bend(tree, p)
    gval = np.where(tree.phase_group < 0, p.trunk_g, _phase_value(tree.phase_group, p))

    vB = np.zeros(nv)
    bark = np.flatnonzero(tree.chain >= 0)
    c = tree.chain[bark]
    vB[bark] = bend(c, tree.d[bark])
    if p.rigid_leafless and tree.bare.any():
        # A connected piece of dead bark (a dry tip, a stub, dead twigs on
        # it, joined by welds or bridges) holds one blue: the one of the
        # point where the dead part begins.
        ga, gb = tree.graph
        keep = tree.bare[ga] & tree.bare[gb]
        lab = components(nv, ga[keep], gb[keep])
        dead = np.flatnonzero(tree.bare)
        heads = dead[_group_min_indices(lab[dead], tree.d[dead])]
        head_of = np.full(nv, -1, np.int64)
        head_of[lab[heads]] = heads
        h = head_of[lab[dead]]
        vB[dead] = bend(tree.chain[h], tree.d[h])
    lv = md.loop_vert
    rgb = np.zeros((md.nl, 3))
    wood = np.isin(loop_role, WOOD)
    wood_verts = lv[wood]
    rgb[wood, 0] = p.bark_flutter
    rgb[wood, 1] = gval[tree.chain[wood_verts]]
    rgb[wood, 2] = vB[wood_verts]

    leaves = np.flatnonzero(tree.leaf_island >= 0)
    if len(leaves):
        loops = np.flatnonzero(loop_role == LEAF)
        stems = tree.leaf_base
        by_uv = p.flutter_by_uv and uv is not None
        if by_uv:
            keys, stems = _card_uv(tree, md, loops, uv)
        isl = tree.leaf_island[leaves]
        stem = stems[isl]
        host = tree.leaf_near[stem]
        hc = tree.chain[host]
        dh = tree.d[host]
        dist = np.linalg.norm(co[leaves] - co[stem], axis=1)
        # at the stem both equal the bark vertex the leaf hangs on
        leaf_rgb = np.empty((nv, 3))
        leaf_rgb[leaves, 2] = bend(hc, dh + p.leaf_ramp * dist)
        leaf_rgb[leaves, 1] = gval[hc]
        rmax = np.zeros(len(stems))
        np.maximum.at(rmax, isl, dist)
        leaf_rgb[leaves, 0] = (dist / np.maximum(rmax[isl], 1e-9)) ** p.flutter_power
        rgb[loops] = leaf_rgb[lv[loops]]
        if by_uv:
            mean = np.bincount(keys, weights=rgb[loops, 0]) / np.bincount(keys)
            rgb[loops, 0] = mean[keys]
        rgb[loops[np.isin(lv[loops], stems)], 0] = 0.0
        # Each copy inherits its own joint after UV averaging. Sample the
        # actual parent corners so UV seams and nested twigs stay continuous.
        if tree.leaf_joints:
            along = np.zeros(nv)
            along[leaves] = dh + p.leaf_ramp * dist
            chain = tree.chain.copy()
            chain[leaves] = hc
            for corners, root, edge in tree.leaf_joints:
                verts = lv[corners]
                span = np.linalg.norm(co[verts] - co[root], axis=1)
                if edge is None:
                    host = tree.leaf_near[root]
                    chain[verts] = tree.chain[host]
                    red, green, blue = 0., gval[tree.chain[host]], vB[host]
                    start = tree.d[host]
                else:
                    a, b, f = edge
                    chain[verts] = chain[lv[a]]
                    red, green, blue = (1 - f) * rgb[a] + f * rgb[b]
                    start = (1 - f) * along[lv[a]] + f * along[lv[b]]
                rgb[corners, 0] = red + (1 - red) * (span / max(span.max(), 1e-9)) ** p.flutter_power
                rgb[corners, 1] = green
                along[verts] = start + p.leaf_ramp * span
                c = chain[verts]
                rgb[corners, 2] = np.minimum(1., blue + bend(c, along[verts]) - bend(c, start))

    return np.clip(rgb, 0.0, 1.0), loop_role != SKIP


def summary(tree):
    return {
        "chains": len(tree.level),
        "limbs": int((tree.level == 1).sum()),
        "levels": int(tree.level.max()) if len(tree.level) else 0,
        "leaves": tree.leaf_count,
        "bridges": tree.bridges,
    }
