# SPDX-License-Identifier: GPL-3.0-or-later
"""
Wind Preview: two UNIGINE models share one Geometry Nodes modifier.
Tree Animation uses the material graph formula in tree_animation.py.

A Geometry Nodes modifier reads the wind colours and offsets the vertices
with the formula of UNIGINE's mesh_base material, leaves mode "geometry
vertex color based" (data/core/materials/base/objects/mesh/shaders/common/
vertex.h), with the same parameters as that material's Animation group:

- stem: scale = max(z * Stem Offset, 0); offset.xy = (sin 0.9a cos 0.3a,
  cos 0.9a sin 0.3a) * scale^2 with a = Stem Noise * (object x + y) + Stem
  Speed * t; offset.z = dot(offset.xy, centre - vertex) * Stem Radius; plus
  the global wind vector * scale^2;
- branch: B * Branch Offset * 0.3 * noise(Branch Speed * 2 * t + G * 100)
  per axis;
- leaves: R * Leaves Offset * 0.2 * noise(Leaves Speed * 8 * t + Leaves
  Noise * 10 * (x + y + z) + G * 100) per axis;
  (the 0.3, 2, 0.2, 8 and 10 are the engine's own scaling of the sliders);
- noise(t) = 0.5 * (cos(v1 t + v2) + sin(v3 t + v4)), three sets of v for
  x, y and z.

The engine reads the colour bytes / 255; Blender gives Geometry Nodes the
linear value, so the colour goes back to sRGB first. The original formula
uses mesh-local positions. Height adaptation evaluates branch and leaf
motion in world units relative to the tree origin. The stem stays local.
"""

from contextlib import contextmanager
from functools import partialmethod

import bpy
from bpy.app.handlers import persistent

from . import tree_animation
from .colors import isolated, wind_attribute
from .translations import iface_

GROUP = "TWP Wind Preview"
MODIFIER = "TWP_WindPreview"
MODIFIER_UID = "twp_wind_preview_modifier_uid"
TEMPORARY_UID = "twp_temporary_wind_uid"
GROUP_VERSION = 10   # New Tree Animation socket defaults. Preserve existing modifier values.
ADAPT_HEIGHT = "Adapt to Height"
REF_HEIGHT = "Reference Height"
DEFAULT_ADAPT_HEIGHT = True
DEFAULT_HEIGHT_METRES = 15.0
NEW_MODEL = "New UNIGINE Animation"
OLD_MODEL = "Old UNIGINE Animation"

# What the engine multiplies the material's sliders by before the shader
# (source/engine/render/Material.cpp, set_shader_animation_parameters).
# The stem sliders go through as they are.
LEAF_NOISE, LEAF_OFFSET, LEAF_SPEED = 10.0, 0.2, 8.0
BRANCH_OFFSET, BRANCH_SPEED = 0.3, 2.0

# (name, default, min, max, description): UNIGINE mesh_base defaults
# (name, default, min, max, description); defaults as the user's tree materials
PARAMS = (
    ("Stem Offset", 0.1, 0.0, 10.0, "Animation offset amplitude scale for vegetation stems"),
    ("Stem Radius", 0.01, 0.0, 10.0, "Animation rotation amplitude scale for vegetation stems"),
    ("Stem Speed", 1.0, 0.0, 10.0, "Animation time scale for vegetation stems"),
    ("Stem Noise", 1.0, 0.0, 10.0, "Spatial noise that varies the direction stems move in"),
    ("Branch Offset", 0.5, 0.0, 10.0, "Branch movement amplitude (blue channel)"),
    ("Branch Speed", 2.0, 0.0, 10.0, "Branch animation time scale"),
    ("Leaves Offset", 0.5, 0.0, 10.0, "Leaf movement amplitude (red channel)"),
    ("Leaves Speed", 1.0, 0.0, 100.0, "Leaf animation time scale"),
    ("Leaves Noise", 10.0, 0.0, 100.0, "Spatial noise that varies the direction leaves move in"),
)
NOISE = ((1.14, 1.05, 0.83, -9.22), (0.88, 4.55, 1.20, 1.43), (-0.9, 2.34, 0.96, 5.13))


class _Builder:
    """Small helper to wire math nodes: sockets or numbers in, socket out."""

    def __init__(self, tree):
        self.tree = tree
        self.x = 0

    def node(self, kind, **props):
        n = self.tree.nodes.new(kind)
        for key, value in props.items():
            setattr(n, key, value)
        n.location = (self.x, 0)
        self.x += 20
        return n

    def feed(self, sock, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, sock)
        else:
            sock.default_value = value

    def math(self, op, *values):
        n = self.node("ShaderNodeMath", operation=op)
        for i, value in enumerate(values):
            self.feed(n.inputs[i], value)
        return n.outputs[0]

    def _chain(self, op, out, *terms):
        for term in terms:
            out = self.math(op, out, term)
        return out

    add = partialmethod(_chain, 'ADD')
    mul = partialmethod(_chain, 'MULTIPLY')

    def noise(self, t, v):
        """0.5 * (cos(v1 t + v2) + sin(v3 t + v4))"""
        v1, v2, v3, v4 = v
        c = self.math('COSINE', self.math('MULTIPLY_ADD', t, v1, v2))
        s = self.math('SINE', self.math('MULTIPLY_ADD', t, v3, v4))
        return self.mul(self.add(c, s), 0.5)

    def to_srgb(self, c):
        """Linear -> sRGB (the bytes the engine reads)."""
        low = self.mul(c, 12.92)
        high = self.math('SUBTRACT', self.mul(self.math('POWER', self.math('MAXIMUM', c, 0.0),
                                                        1.0 / 2.4), 1.055), 0.055)
        is_high = self.math('GREATER_THAN', c, 0.0031308)
        return self.add(low, self.mul(self.math('SUBTRACT', high, low), is_high))

    def combine(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        self.feed(n.inputs[0], x)
        self.feed(n.inputs[1], y)
        self.feed(n.inputs[2], z)
        return n.outputs[0]

    def xyz(self, vector):
        n = self.node("ShaderNodeSeparateXYZ")
        self.feed(n.inputs[0], vector)
        return tuple(n.outputs)

    def vector(self, op, a, b=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self.feed(n.inputs[0], a)
        if b is not None:
            self.feed(n.inputs[1], b)
        return n.outputs["Value" if op in {'LENGTH', 'DOT_PRODUCT'} else "Vector"]

    def scale(self, vector, factor):
        n = self.node("ShaderNodeVectorMath", operation='SCALE')
        self.feed(n.inputs[0], vector)
        self.feed(n.inputs["Scale"], factor)
        return n.outputs[0]

    def direction(self, vector, matrix):
        n = self.node("FunctionNodeTransformDirection")
        self.feed(n.inputs["Direction"], vector)
        self.feed(n.inputs["Transform"], matrix)
        return n.outputs["Direction"]

    def switch_vector(self, switch, off, on):
        n = self.node("GeometryNodeSwitch", input_type='VECTOR')
        self.feed(n.inputs["Switch"], switch)
        self.feed(n.inputs["False"], off)
        self.feed(n.inputs["True"], on)
        return n.outputs[0]


def _build(tree):
    tree.nodes.clear()
    iface = tree.interface
    iface.clear()
    iface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    iface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    attr_sock = iface.new_socket("Attribute", in_out='INPUT', socket_type='NodeSocketString')
    attr_sock.default_value = "WindColor"
    for name, default, lo, hi, desc in PARAMS:
        s = iface.new_socket(name, in_out='INPUT', socket_type='NodeSocketFloat')
        s.default_value, s.min_value, s.max_value, s.description = default, lo, hi, desc
    wind = iface.new_socket("Wind", in_out='INPUT', socket_type='NodeSocketVector')
    wind.description = "Global wind direction (render_animation_wind), times the stem scale squared"
    adapt = iface.new_socket(ADAPT_HEIGHT, in_out='INPUT', socket_type='NodeSocketBool')
    adapt.default_value = DEFAULT_ADAPT_HEIGHT
    adapt.description = "Reduce branch and leaf movement on shorter plants"
    height = iface.new_socket(REF_HEIGHT, in_out='INPUT', socket_type='NodeSocketFloat')
    height.subtype = 'DISTANCE'
    height.min_value = 0.000001
    height.default_value = DEFAULT_HEIGHT_METRES
    height.description = "Trees at this height or taller use the full branch and leaf amplitudes"
    # Append new inputs so existing animated sockets keep their identifiers.
    model = iface.new_socket(tree_animation.MODE, in_out='INPUT', socket_type='NodeSocketBool')
    model.default_value = True
    for name, default, lo, hi, desc in tree_animation.PARAMS:
        s = iface.new_socket("Tree " + name, in_out='INPUT', socket_type='NodeSocketFloat')
        s.default_value, s.min_value, s.max_value, s.description = default, lo, hi, desc

    b = _Builder(tree)
    gin = b.node("NodeGroupInput")
    gout = b.node("NodeGroupOutput")
    p = {name: gin.outputs[name] for name, *_rest in PARAMS}

    named = b.node("GeometryNodeInputNamedAttribute", data_type='FLOAT_COLOR')
    b.feed(named.inputs["Name"], gin.outputs["Attribute"])
    sep_c = b.node("FunctionNodeSeparateColor")
    b.feed(sep_c.inputs[0], named.outputs["Attribute"])
    r = b.to_srgb(sep_c.outputs[0])
    g = b.to_srgb(sep_c.outputs[1])
    bl = b.to_srgb(sep_c.outputs[2])

    pos = b.node("GeometryNodeInputPosition").outputs[0]
    x, y, z = b.xyz(pos)
    t = b.node("GeometryNodeInputSceneTime").outputs["Seconds"]

    selfob = b.node("GeometryNodeSelfObject")
    info = b.node("GeometryNodeObjectInfo")
    b.feed(info.inputs["Object"], selfob.outputs[0])
    origin_x, origin_y, _ = b.xyz(info.outputs["Location"])

    # Measure the input geometry along its own up axis, before wind moves it.
    bounds = b.node("GeometryNodeBoundBox")
    b.feed(bounds.inputs["Geometry"], gin.outputs["Geometry"])
    mesh_height = b.math('SUBTRACT', b.xyz(bounds.outputs["Max"])[2], b.xyz(bounds.outputs["Min"])[2])
    transform = info.outputs["Transform"]
    scale_z = b.vector('LENGTH', b.direction((0, 0, 1), transform))
    world_height = b.mul(mesh_height, scale_z)
    strength = b.math('MINIMUM', b.math('DIVIDE', world_height, gin.outputs[REF_HEIGHT]), 1.0)

    # stem
    scale = b.math('MAXIMUM', b.mul(z, p["Stem Offset"]), 0.0)
    s2 = b.mul(scale, scale)
    angle = b.math('MULTIPLY_ADD', b.add(origin_x, origin_y), p["Stem Noise"],
                   b.mul(p["Stem Speed"], t))
    a03, a09 = b.mul(angle, 0.3), b.mul(angle, 0.9)
    sx = b.mul(b.math('SINE', a09), b.math('COSINE', a03), s2)
    sy = b.mul(b.math('COSINE', a09), b.math('SINE', a03), s2)
    # dot(offset, centre - vertex): the centre is the origin of the mesh's own space
    sz = b.mul(b.add(b.mul(sx, x), b.mul(sy, y)), -1.0, p["Stem Radius"])
    stem = b.combine(sx, sy, sz)
    wind_off = b.scale(gin.outputs["Wind"], s2)

    # branch and leaves, delayed per branch by G; the material's sliders reach
    # the shader scaled (Material::set_shader_animation_parameters)
    delay = b.mul(g, 100.0)
    t_branch = b.math('MULTIPLY_ADD', b.mul(p["Branch Speed"], BRANCH_SPEED), t, delay)
    amp_branch = b.mul(bl, p["Branch Offset"], BRANCH_OFFSET)
    branch = b.combine(*(b.mul(amp_branch, b.noise(t_branch, v)) for v in NOISE))
    # In adapted mode the noise samples a position in world units relative
    # to the tree origin. Applying scale must preserve the leaf phase too.
    adapt = gin.outputs[ADAPT_HEIGHT]
    noise_pos = b.switch_vector(adapt, pos, b.direction(pos, transform))
    coord_sum = b.vector('DOT_PRODUCT', noise_pos, (1, 1, 1))
    t_leaf = b.add(b.mul(p["Leaves Speed"], LEAF_SPEED, t),
                   b.mul(p["Leaves Noise"], LEAF_NOISE, coord_sum), delay)
    amp_leaf = b.mul(r, p["Leaves Offset"], LEAF_OFFSET)
    leaves = b.combine(*(b.mul(amp_leaf, b.noise(t_leaf, v)) for v in NOISE))

    crown = b.vector('ADD', branch, leaves)
    world_motion = b.scale(crown, strength)
    inverse = b.node("FunctionNodeInvertMatrix")
    b.feed(inverse.inputs["Matrix"], transform)
    local_motion = b.direction(world_motion, inverse.outputs["Matrix"])
    crown_offset = b.switch_vector(adapt, crown, local_motion)
    mesh_offset = b.vector('ADD', b.vector('ADD', stem, wind_off), crown_offset)
    scale_x = b.vector('LENGTH', b.direction((1, 0, 0), transform))
    tree_offset = tree_animation.build_offset(b, gin.outputs, pos, z, t, scale_x, scale_z, (r, g, bl))
    total = b.switch_vector(gin.outputs[tree_animation.MODE], mesh_offset, tree_offset)

    setpos = b.node("GeometryNodeSetPosition")
    b.feed(setpos.inputs["Geometry"], gin.outputs[0])
    b.feed(setpos.inputs["Offset"], total)
    tree.links.new(setpos.outputs[0], gout.inputs[0])
    tree["twp_version"] = GROUP_VERSION


def _wind_group(tree):
    # Existing releases already stamp their group. The display name belongs
    # to the user and is not evidence that we may modify or remove anything.
    return tree is not None and tree.bl_idname == 'GeometryNodeTree' and "twp_version" in tree


def node_group():
    for tree in bpy.data.node_groups:
        if _wind_group(tree) and tree.get("twp_version") == GROUP_VERSION and tree.library is None:
            return tree
    tree = bpy.data.node_groups.new(GROUP, 'GeometryNodeTree')
    try:
        _build(tree)
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise
    return tree


def modifier(ob):
    """The preview modifier of this object, if it has one."""
    if ob is None:
        return None
    uid = ob.get(MODIFIER_UID)
    for mod in ob.modifiers:
        if mod.type != 'NODES':
            continue
        if mod.persistent_uid == uid and (mod.node_group is None or _wind_group(mod.node_group)):
            return mod
        # Pre-UID .blend files identify their preview by its original name
        # and its stamped group. Do not adopt arbitrary uses of the group.
        if mod.name == MODIFIER and _wind_group(mod.node_group):
            return mod
    return None


def input_ids(mod):
    """Modifier keys of the group's inputs, by name (none without a group)."""
    if mod.node_group is None:
        return {}
    return {item.name: item.identifier for item in mod.node_group.interface.items_tree
            if item.item_type == 'SOCKET' and item.in_out == 'INPUT'}


def usable(mod):
    """The modifier has the preview group of this version: its sliders can
    be read and shown. A user may have cleared the group, and a tree painted
    with an older version has the older group until the next Play."""
    return (mod is not None and mod.type == 'NODES' and mod.node_group is not None
            and mod.node_group.get("twp_version") == GROUP_VERSION)


# Blender 5.2 keeps a node modifier's input values in mod.properties.inputs
# (one struct per socket, with .value); before that they were ID properties
# of the modifier (mod["Socket_2"]).

def _socket(mod, socket):
    # Wind inputs have unique names. Foreign groups can repeat names, so
    # the bake cache passes an interface socket directly.
    if isinstance(socket, str):
        socket = mod.node_group.interface.items_tree[socket]
    key = socket.identifier
    inputs = getattr(getattr(mod, "properties", None), "inputs", None)
    return key, getattr(inputs, key, None)


def get_input(mod, name):
    key, sock = _socket(mod, name)
    return sock.value if sock is not None else mod[key]


def set_input(ob, mod, name, value):
    key, sock = _socket(mod, name)
    if sock is not None:
        sock.value = value
    else:
        mod[key] = value
    # an ID property set from Python does not update the evaluated copy by itself
    ob.update_tag()


def draw_input(layout, mod, name, **kw):
    key, sock = _socket(mod, name)
    if sock is not None:
        layout.prop(sock, "value", **kw)
    else:
        layout.prop(mod, '["%s"]' % key, **kw)


@contextmanager
def suspended(ob):
    """Keep the tree at rest while evaluating or baking its AO."""
    mod = modifier(ob)
    if mod is None:
        yield
        return
    saved = mod.show_viewport, mod.show_render
    try:
        mod.show_viewport = mod.show_render = False
        yield
    finally:
        mod.show_viewport, mod.show_render = saved


VALUES_KEY = "twp_wind_preview_2"   # changed sliders, kept on the object (v2: only the ones off the defaults)
BRANCHES = "Tree Branches Offset"
AUTO_BRANCHES = "twp_auto_branches_offset"


def _branches_edited(ob, value):
    # Compare against the last applied default, even if the structure has since
    # changed. A saved override can equal the other structure's default.
    return (BRANCHES in ob.get(VALUES_KEY, {}) or
            value != ob.get(AUTO_BRANCHES, tree_animation.DEFAULTS[BRANCHES]))


def _auto_branches(ob, mod, *, reset=False):
    current = get_input(mod, BRANCHES)
    if not reset and _branches_edited(ob, current):
        return
    base = tree_animation.DEFAULTS[BRANCHES]
    target = 3.0 if ob.tree_wind_structure == 'REEDS' else base
    if current != target:
        set_input(ob, mod, BRANCHES, target)
    if target != ob.get(AUTO_BRANCHES, base):
        ob[AUTO_BRANCHES] = target


def _defaults(scene):
    units = scene.unit_settings
    values = {name: default for name, default, *_ in PARAMS}
    values["Wind"] = (0.0, 0.0, 0.0)
    values[ADAPT_HEIGHT] = DEFAULT_ADAPT_HEIGHT
    values[REF_HEIGHT] = DEFAULT_HEIGHT_METRES / (units.scale_length if units.system != 'NONE' else 1.0)
    values[tree_animation.MODE] = True
    values.update(tree_animation.DEFAULTS)
    return values


def _start(ob, attr_name):
    group = node_group()
    stored = ob.get(VALUES_KEY)
    tree = tree_mode(ob, None)
    if tree:
        tree_animation.prepare_noise(group)
    mod = ob.modifiers.new(MODIFIER, 'NODES')
    mod.node_group = group
    # A modifier deleted in Blender's stack bypasses _finish_preview.
    # Its last automatic offset does not describe this new modifier.
    ob.pop(AUTO_BRANCHES, None)
    ob[MODIFIER_UID] = mod.persistent_uid
    ob[TEMPORARY_UID] = mod.persistent_uid
    mod.show_render = False
    mod.show_viewport = False   # sync() turns it on while the timeline plays
    mod.show_in_editmode = False
    mod.show_on_cage = False
    set_input(ob, mod, "Attribute", attr_name)
    # A group already saved in the file may still default to the old model.
    set_input(ob, mod, tree_animation.MODE, tree)
    defaults = _defaults(bpy.context.scene)
    set_input(ob, mod, REF_HEIGHT, defaults[REF_HEIGHT])
    if stored is not None:
        for name in defaults:
            if name != tree_animation.MODE and name in stored:
                value = stored[name]
                set_input(ob, mod, name, tuple(value) if name == "Wind" else value)
    return mod


def _finish_preview(ob, mod, *, remove=False):
    """Keep pinned modifiers at rest. Save temporary settings before removal."""
    if not remove and pinned(ob, mod):
        mod.show_viewport = False
        return
    if _wind_group(mod.node_group):   # also preserve old groups removed before their first Play
        # only what differs from the defaults: new defaults then reach old trees
        available = input_ids(mod)
        values = {tree_animation.MODE: tree_mode(ob, mod)}
        for name, default in _defaults(bpy.context.scene).items():
            if name == tree_animation.MODE or name not in available:
                continue
            value = get_input(mod, name)
            if name == "Wind":
                if any(abs(v - d) > 1e-6 for v, d in zip(value, default)):
                    values[name] = list(value)
            elif name == BRANCHES:
                if _branches_edited(ob, value):
                    values[name] = value
            elif abs(float(value) - default) > 1e-6:
                values[name] = value
        ob[VALUES_KEY] = values
    ob.modifiers.remove(mod)
    for key in (AUTO_BRANCHES, MODIFIER_UID, TEMPORARY_UID):
        ob.pop(key, None)


def pinned(ob, mod):
    # Older saved modifiers can carry animation. Only remove previews that
    # we explicitly created as temporary or the user explicitly unpinned.
    return mod is not None and ob.get(TEMPORARY_UID) != mod.persistent_uid


def _upgrade_group(ob, mod, scene):
    # Copy the per-object inputs before replacing their socket storage.
    inputs = input_ids(mod)
    defaults = _defaults(scene)
    saved = {REF_HEIGHT: defaults[REF_HEIGHT], tree_animation.MODE: False}
    for key in ["Attribute", *defaults]:
        if key in inputs:
            value = get_input(mod, key)
            saved[key] = tuple(value) if key == "Wind" else value
    group = node_group()
    if saved.get(tree_animation.MODE):
        tree_animation.prepare_noise(group)
    mod.node_group = group
    for key, value in saved.items():
        set_input(ob, mod, key, value)


def _previews():
    """(object, modifier) of every tree with a wind preview."""
    for ob in bpy.data.objects:
        if ob.type == 'MESH':
            mod = modifier(ob)
            if mod is not None:
                yield ob, mod


# Scene Time is shared. Play Wind opts individual trees into this playback
# session. Native timeline playback starts with all render-enabled previews.
# Session IDs survive undo and renames without keeping deleted objects alive.
_players = None
_owns_playback = False
_visible_before_save = set()


@persistent
def _before_save(*_args):
    """Write the rest pose even for readers that do not have this add-on."""
    for ob, mod in _previews():
        if ob.is_editable and mod.show_viewport:
            _visible_before_save.add((ob.session_uid, mod.persistent_uid))
            mod.show_viewport = False


@persistent
def _after_save(*_args):
    # Save and Save Copy can also fail. Restore exactly the previews that were
    # playing, leaving manually paused trees and render visibility untouched.
    if not _visible_before_save:
        return
    try:
        for ob, mod in _previews():
            if (ob.session_uid, mod.persistent_uid) in _visible_before_save:
                mod.show_viewport = True
    finally:
        _visible_before_save.clear()


def is_playing():
    wm = bpy.context.window_manager
    return any(w.screen.is_animation_playing for w in wm.windows) if wm else False


def sync(playing, scene=None):
    if scene is None:
        scene = bpy.context.scene
    for ob, mod in _previews():
        on = (playing and (mod.show_render or not pinned(ob, mod))
              and (_players is None or ob.session_uid in _players)
              and ob.mode == 'OBJECT' and isolated(ob.data) is None)
        if on and ob.is_editable and mod.node_group is not None:
            version = mod.node_group.get("twp_version")
            if isinstance(version, int) and version < GROUP_VERSION:
                # Playback also enables source objects used by instances.
                # For trees in another scene use that scene's distance units.
                owner = scene
                if scene.objects.get(ob.name) != ob:
                    owner = next(iter(ob.users_scene), scene)
                _upgrade_group(ob, mod, owner)
            if usable(mod):
                _auto_branches(ob, mod)
        if mod.show_viewport != on:
            mod.show_viewport = on


def rest(ob):
    """Show this tree at rest now (a channel is about to be painted)."""
    mod = modifier(ob)
    if mod is not None and mod.show_viewport:
        mod.show_viewport = False


@persistent
def _on_play(scene=None, *_args):
    sync(True, scene)


@persistent
def _on_stop(*_args):
    global _players, _owns_playback
    _players = None
    _owns_playback = False
    _visible_before_save.clear()
    for ob, mod in _previews():
        if ob.is_editable:
            _finish_preview(ob, mod)


@persistent
def _on_load(*_args):
    # a file saved during playback: at rest until the next play
    _on_stop()
    _watch_modes()   # a new file drops the subscriptions


@persistent
def _on_undo(*_args):
    # Undo, redo and mode changes can all alter whether the tree should move.
    sync(is_playing())


_OWNER = object()


def _watch_modes():
    bpy.msgbus.clear_by_owner(_OWNER)
    bpy.msgbus.subscribe_rna(key=(bpy.types.Object, "mode"), owner=_OWNER, args=(), notify=_on_undo)


_HANDLERS = ((bpy.app.handlers.animation_playback_pre, _on_play),
             (bpy.app.handlers.animation_playback_post, _on_stop),
             (bpy.app.handlers.save_pre, _before_save),
             (bpy.app.handlers.save_post, _after_save),
             (bpy.app.handlers.save_post_fail, _after_save),
             (bpy.app.handlers.load_post, _on_load),
             (bpy.app.handlers.undo_post, _on_undo),
             (bpy.app.handlers.redo_post, _on_undo))


def register():
    for handlers, func in _HANDLERS:
        if func not in handlers:
            handlers.append(func)
    _watch_modes()


def unregister():
    for handlers, func in _HANDLERS:
        if func in handlers:
            handlers.remove(func)
    bpy.msgbus.clear_by_owner(_OWNER)
    # Pinned modifiers must remain available for rendering without the add-on.
    _on_stop()


def loop_seconds(mod):
    """Seconds after which the motion repeats exactly, or None (none short).

    Every term is a sine: the stem's at 0.6 and 1.2 x Stem Speed, the
    branches' at 2 x Branch Speed x (1.14, 0.83, 0.88, 1.20, 0.9, 0.96),
    the leaves' at 8 x Leaves Speed x the same. They all repeat after
    2 pi x lcm(5 / (3 Stem Speed), 50 / Branch Speed, 12.5 / Leaves Speed).
    """
    from fractions import Fraction
    from math import gcd, isclose, lcm, tau
    periods = []
    if get_input(mod, tree_animation.MODE):
        # A full wrap along each moving texture axis repeats the same samples.
        for offset, speed, divisor in (("Stem Wind Offset", "Stem Speed", 500),
                                       ("Branches Offset", "Branches Speed", 200),
                                       ("Leaves Offset", "Leaves Speed", 5)):
            if not get_input(mod, "Tree " + offset):
                continue
            rate = get_input(mod, "Tree " + speed)
            directions = (1.,)
            if speed == "Leaves Speed":
                directions = (get_input(mod, "Tree Wind X"), get_input(mod, "Tree Wind Y"))
            for component in directions:
                frequency = abs(rate * component) / divisor
                if not frequency:
                    continue
                fraction = Fraction(frequency).limit_denominator(10000)
                if not isclose(float(fraction), frequency, rel_tol=2**-23):
                    return None
                periods.append(1 / fraction)
        cycle = 1.
    else:
        for name, base in (("Stem Speed", Fraction(5, 3)), ("Branch Speed", Fraction(50)),
                           ("Leaves Speed", Fraction(25, 2))):
            value = float(get_input(mod, name))
            if value == 0:
                continue
            # Recover normal decimal slider inputs from their Blender float32.
            speed = Fraction(value).limit_denominator(10000)
            if not isclose(float(speed), value, rel_tol=2**-24, abs_tol=0.):
                return None
            periods.append(base / speed)
        cycle = tau
    if not periods:
        return None
    num = lcm(*(p.numerator for p in periods))
    den = gcd(*(p.denominator for p in periods))
    seconds = cycle * num / den
    return seconds if seconds <= MAX_LOOP else None


MAX_LOOP = 3600.0   # a longer repeat is no use for a looping clip


def tree_mode(ob, mod):
    if mod is not None:
        return (mod.node_group is not None and tree_animation.MODE in mod.node_group.interface.items_tree
                and get_input(mod, tree_animation.MODE))
    # Older previews omitted the model when it was mesh_base. Only an
    # object without any saved preview settings starts with the new model.
    stored = ob.get(VALUES_KEY)
    return stored is None or bool(stored.get(tree_animation.MODE))


def _play_tree(ob, playing):
    global _players, _owns_playback
    if not playing:
        _players = {ob.session_uid}
        _owns_playback = True
        try:
            result = bpy.ops.screen.animation_play()
        except RuntimeError:
            _on_stop()
            raise
        if 'FINISHED' not in result:
            _on_stop()
        return result
    if _players is not None:
        _players.add(ob.session_uid)
    sync(True)
    return {'FINISHED'}


def _stop_tree(ob, *, remove=False):
    global _players
    if _players is None:
        # A manual timeline start belongs to the user. Muting even its last
        # tree must leave the rest of the animation playing.
        _players = {tree.session_uid for tree, mod in _previews() if mod.show_viewport}
    _players.discard(ob.session_uid)
    _finish_preview(ob, modifier(ob), remove=remove)
    if _owns_playback and not any(tree.session_uid in _players and mod.show_viewport
                                  for tree, mod in _previews()):
        bpy.ops.screen.animation_cancel(restore_frame=False)


def _auto_height(context, ob, mod, *, force=False):
    key = "Tree Object Height"
    # Once the user edits a measured height, only the Auto button replaces it.
    previous = ob.get("twp_auto_height", tree_animation.DEFAULTS[key])
    if not force and get_input(mod, key) != previous:
        return True
    # Match the bounds at the input of Wind Preview, even during playback.
    index = ob.modifiers.find(mod.name)
    hidden = []
    try:
        for item in list(ob.modifiers)[index:]:
            if item.show_viewport:
                item.show_viewport = False
                hidden.append(item)
        height = ob.evaluated_get(context.evaluated_depsgraph_get()).dimensions.z
    finally:
        for item in hidden:
            item.show_viewport = True
    socket = mod.node_group.interface.items_tree[key]
    if not socket.min_value <= height <= socket.max_value:
        return False
    set_input(ob, mod, key, height)
    ob["twp_auto_height"] = get_input(mod, key)
    return True


class TREEWIND_OT_wind_model(bpy.types.Operator):
    bl_idname = "tree_wind.wind_model"
    bl_label = "Wind Model"
    bl_description = "Choose the wind formula for this object. Each model keeps its own settings"
    bl_options = {'UNDO'}

    model: bpy.props.EnumProperty(
        items=(('TREE', NEW_MODEL, "mesh_tree_animation_base", 1), ('MESH', OLD_MODEL, "mesh_base", 0)),
        default='TREE')

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and ob.is_editable

    def execute(self, context):
        ob = context.active_object
        mod = modifier(ob)
        enabled = self.model == 'TREE'
        if mod is None:
            if VALUES_KEY not in ob:
                ob[VALUES_KEY] = {}
            ob[VALUES_KEY][tree_animation.MODE] = enabled
        else:
            if not usable(mod):
                _upgrade_group(ob, mod, context.scene)
            if enabled:
                tree_animation.prepare_noise(mod.node_group)
                if mod.show_viewport and is_playing():
                    _auto_height(context, ob, mod)
            set_input(ob, mod, tree_animation.MODE, enabled)
        return {'FINISHED'}


def _ensure_preview(context, operator):
    ob = context.active_object
    mod = modifier(ob)
    attr = wind_attribute(ob.data)
    if mod is None:
        if attr is None:
            operator.report({'WARNING'}, iface_("No wind colours yet: run Auto Paint"))
            return None
        mod = _start(ob, attr.name)
    else:
        if not usable(mod):
            _upgrade_group(ob, mod, context.scene)
        ob[MODIFIER_UID] = mod.persistent_uid
        if attr is not None and get_input(mod, "Attribute") != attr.name:
            set_input(ob, mod, "Attribute", attr.name)
        mod.show_render = pinned(ob, mod)
    _auto_branches(ob, mod)
    if tree_mode(ob, mod) and not _auto_height(context, ob, mod):
        operator.report({'WARNING'}, iface_("Tree height is outside the Object Height range"))
    return mod


class TREEWIND_OT_wind_pin(bpy.types.Operator):
    bl_idname = "tree_wind.wind_pin"
    bl_label = "Pin Wind Modifier"
    bl_description = ("Keep the Geometry Nodes modifier for keyframes and rendering. "
                      "Unpin to remove it on stop or immediately if paused. Slider values are kept")
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and ob.is_editable and isolated(ob.data) is None

    def execute(self, context):
        ob = context.active_object
        mod = modifier(ob)
        if pinned(ob, mod):
            if is_playing() and mod.show_viewport:
                ob[TEMPORARY_UID] = mod.persistent_uid
                mod.show_render = False
            else:
                _finish_preview(ob, mod, remove=True)
        else:
            if mod is None:
                mod = _ensure_preview(context, self)
                if mod is None:
                    return {'CANCELLED'}
            del ob[TEMPORARY_UID]
            mod.show_render = True
        return {'FINISHED'}


class TREEWIND_OT_wind_preview(bpy.types.Operator):
    """Play / stop the wind: puts the preview modifier on the tree the first
    time. From a script it only adds or turns on the modifier."""
    bl_idname = "tree_wind.wind_preview"
    bl_label = "Wind Preview"
    bl_description = ("Start or stop wind for the active tree. Other trees keep playing. "
                      "New UNIGINE Animation measures the height unless you set it manually")
    bl_options = set()

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and ob.is_editable

    def invoke(self, context, event):
        ob = context.active_object
        playing = context.screen is not None and context.screen.is_animation_playing
        mod = modifier(ob)
        if playing and mod is not None and mod.show_viewport:
            _stop_tree(ob)
            return {'FINISHED'}
        if isolated(ob.data) is not None:
            self.report({'WARNING'}, iface_("Apply or cancel the channel being painted first"))
            return {'CANCELLED'}
        if _ensure_preview(context, self) is None:
            return {'CANCELLED'}
        mode = ob.mode
        if mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if mod is None or mode != 'OBJECT':
            # its own undo step: Ctrl+Z takes back this and not the edit before it
            bpy.ops.ed.undo_push(message=iface_("Wind Preview"))
        return _play_tree(ob, playing)

    def execute(self, context):
        if _ensure_preview(context, self) is None:
            return {'CANCELLED'}
        if is_playing():
            return _play_tree(context.active_object, True)
        sync(False)
        return {'FINISHED'}


class TREEWIND_OT_auto_height(bpy.types.Operator):
    bl_idname = "tree_wind.auto_height"
    bl_label = "Auto Height"
    bl_description = ("Set Object Height once from the tree at rest along its local Z axis, "
                      "including object scale. Click again after resizing")
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        mod = modifier(ob)
        return usable(mod) and ob.is_editable and tree_mode(ob, mod)

    def execute(self, context):
        ob = context.active_object
        if not _auto_height(context, ob, modifier(ob), force=True):
            self.report({'WARNING'}, iface_("Tree height is outside the Object Height range"))
            return {'CANCELLED'}
        return {'FINISHED'}


class TREEWIND_OT_reset_wind_preview(bpy.types.Operator):
    bl_idname = "tree_wind.reset_wind_preview"
    bl_label = "Reset Wind Parameters"
    bl_description = "Restore the stem, branch, leaf and wind vector defaults for this tree"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        if ob is None or ob.type != 'MESH':
            return False
        mod = modifier(ob)
        return usable(mod) if mod is not None else bool(ob.get(VALUES_KEY))

    def execute(self, context):
        ob = context.active_object
        mod = modifier(ob)
        tree = tree_mode(ob, mod)
        if tree:
            ob.pop("twp_auto_height", None)
        stored = ob.get(VALUES_KEY)
        for name, default in _defaults(context.scene).items():
            if name == tree_animation.MODE or (name in tree_animation.DEFAULTS) != tree:
                continue
            if mod is not None:
                if name == BRANCHES:
                    _auto_branches(ob, mod, reset=True)
                else:
                    set_input(ob, mod, name, default)
            if stored is not None and name in stored:
                del stored[name]
        if stored is not None and not stored:
            stored[tree_animation.MODE] = tree
        return {'FINISHED'}


class TREEWIND_OT_wind_preview_remove(bpy.types.Operator):
    bl_idname = "tree_wind.wind_preview_remove"
    bl_label = "Remove Wind Preview"
    bl_description = "Take the wind preview modifier off this tree (its values are kept)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return modifier(context.active_object) is not None

    def execute(self, context):
        ob = context.active_object
        mod = modifier(ob)
        if is_playing() and mod.show_viewport:
            _stop_tree(ob, remove=True)
        else:
            _finish_preview(ob, mod, remove=True)
        return {'FINISHED'}


class TREEWIND_OT_wind_loop_range(bpy.types.Operator):
    bl_idname = "tree_wind.wind_loop_range"
    bl_label = "Loop Frame Range"
    bl_description = ("Set the scene's frame range to one full repeat of the wind, so playback "
                      "and renders loop")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        mod = modifier(context.active_object)
        return usable(mod) and loop_seconds(mod) is not None

    def execute(self, context):
        scene = context.scene
        seconds = loop_seconds(modifier(context.active_object))
        frames = max(1, round(seconds * scene.render.fps / scene.render.fps_base))
        # the motion repeats from any frame: keep the start, end one repeat later
        scene.frame_end = scene.frame_start + frames - 1
        self.report({'INFO'}, iface_("Frames {:d}-{:d}: the wind repeats every {:.2f} s").format(
            scene.frame_start, scene.frame_end, seconds))
        return {'FINISHED'}


CLASSES = (TREEWIND_OT_wind_model, TREEWIND_OT_wind_preview, TREEWIND_OT_wind_pin, TREEWIND_OT_wind_preview_remove,
           TREEWIND_OT_wind_loop_range, TREEWIND_OT_auto_height, TREEWIND_OT_reset_wind_preview)
