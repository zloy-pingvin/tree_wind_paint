# SPDX-License-Identifier: GPL-3.0-or-later
"""
Colour preview in the UV editor.

Blender draws every copy of a leaf card on top of the others and never the
colours, so it is hard to see what a UV tool paints. The preview draws the
faces the UV tools work on once: one mesh for all the copies that share UV
points, filled with the channel the tools paint (as a grey, like the brush
values). A UV point shared by copies of different values shows their mean.

The preview is rebuilt when a mesh changes (a depsgraph update); a brush
stroke sends its values straight in, so painting stays fast on big trees.
"""

import time
import traceback

import bpy
import gpu
import numpy as np
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

from . import analysis
from .colors import CHANNEL_INDEX, TEMP_ATTR, isolated, wind_attribute
from .ops_autopaint import slot_roles
from .ops_uv import mesh_arrays, scope_corners

WIRE = (0.05, 0.5, 1.0, 0.9)

# dirty: rebuild at the next draw. stroke: a brush stroke keeps the values
# current itself, the mesh updates it causes are not a reason to rebuild.
# until: no rebuild before this time (a drag updates the mesh at every step,
# and a build of a big tree takes a while): the last build shows meanwhile.
STATE = {"dirty": True, "key": None, "data": None, "stroke": False, "handle": None, "builds": 0,
         "until": 0.0, "timer": False}
PAUSE = 2.0   # builds take a third of the time at most


class _Data:
    """One mesh for all copies: UV points, triangles, edges, and for every
    shown corner the point it sits at and the colour element it reads."""

    def __init__(self, context, ob, s):
        me = ob.data
        iso = isolated(me)
        attr = me.color_attributes.get(TEMP_ATTR) if iso else wind_attribute(me)
        if attr is None:
            raise ValueError("no colours")
        self.mesh = me.as_pointer()
        self.grey = bool(iso)
        self.channel = 0 if iso else CHANNEL_INDEX[s.gradient_channel]
        self.point_domain = attr.domain == 'POINT'
        name = attr.name   # now: mesh_arrays rewrites the layers in Edit Mode
        with mesh_arrays(ob) as src:
            uv = analysis.read_uv(src)
            layer = src.color_attributes.get(name)
            md = analysis.MeshData(src)
            if uv is None or layer is None or len(uv) != md.nl:
                raise ValueError("no UVs")
            count = len(layer.data)
            buf = np.empty(count * 4, np.float32)
            layer.data.foreach_get("color_srgb", buf)
            mask = scope_corners(context, ob, me, md, uv, 'ALL', None)
        if mask is None or not mask.any():
            raise ValueError("nothing shown")
        rgba = buf.reshape(count, 4)
        self.vals = (rgba[:, :3].mean(axis=1) if self.grey else rgba[:, self.channel]).astype(np.float64)

        loops = np.where(mask)[0]
        keys, first, inv = np.unique(analysis.uv_keys(uv[loops]), return_index=True, return_inverse=True)
        self.inv = inv.ravel()
        self.npts = npts = len(keys)
        self.points = np.ascontiguousarray(uv[loops][first], np.float32)
        self.elem = md.loop_vert[loops] if self.point_domain else loops
        self.count = np.maximum(np.bincount(self.inv, minlength=npts), 1)
        point = np.full(md.nl, -1, np.int64)
        point[loops] = self.inv

        # A face can be concave in UV even when the mesh face is convex in 3D.
        whole = (np.bincount(md.loop_poly[loops], minlength=md.npoly) == md.poly_total) & (md.poly_total >= 3)
        start, total = md.poly_start[whole], md.poly_total[whole]
        tris = _uv_triangles(self.points, point, start, total)
        self.tris = np.ascontiguousarray(_unique_rows(tris, npts), np.int32)
        face_loops = np.where(whole[md.loop_poly])[0]
        a, b = point[face_loops], point[md.loop_next[face_loops]]
        edges = np.stack([np.minimum(a, b), np.maximum(a, b)], axis=1)
        self.edges = np.ascontiguousarray(_unique_rows(edges, npts), np.int32)
        self._fill = self._wire = None
        self._opacity = None

    def matches(self, ob, grey, channel, count):
        return (self.mesh == ob.data.as_pointer() and self.grey == grey and self.channel == channel
                and len(self.vals) == count)

    def set_values(self, idx, values):
        self.vals[idx] = values
        self._fill = None

    def draw(self, opacity):
        if not len(self.tris):
            return
        smooth = gpu.shader.from_builtin('SMOOTH_COLOR')
        if self._fill is None or self._opacity != opacity:
            v = np.bincount(self.inv, weights=self.vals[self.elem], minlength=self.npts) / self.count
            col = np.empty((self.npts, 4), np.float32)
            col[:, :3] = np.clip(v, 0.0, 1.0)[:, None]
            col[:, 3] = opacity
            self._fill = batch_for_shader(smooth, 'TRIS', {"pos": self.points, "color": col},
                                          indices=self.tris)
            self._opacity = opacity
        flat = gpu.shader.from_builtin('UNIFORM_COLOR')
        if self._wire is None:
            self._wire = batch_for_shader(flat, 'LINES', {"pos": self.points}, indices=self.edges)
        gpu.state.blend_set('ALPHA')
        self._fill.draw(smooth)
        flat.bind()
        flat.uniform_float("color", WIRE)
        self._wire.draw(flat)
        gpu.state.blend_set('NONE')


def _uv_triangles(points, point, start, total):
    triangles = []
    for n in np.unique(total):
        starts = start[total == n]
        offsets = np.arange(n)
        # Real trees can have hundreds of thousands of copies of just a few
        # cards. Bound the temporary indexing, turn and sorting arrays.
        batch_size = max(1, 32768 // n)
        for step in range(0, len(starts), batch_size):
            faces = point[starts[step:step + batch_size, None] + offsets]
            if n == 3:
                triangles.append(np.unique(np.sort(faces, axis=1), axis=0))
                continue
            # Every copy needs the same diagonals, regardless of its starting
            # loop or winding. Otherwise opacity accumulates inside one card.
            rows = np.arange(len(faces))
            first = np.argmin(faces, axis=1)
            forward = faces[rows, (first + 1) % n] <= faces[rows, first - 1]
            indices = first[:, None] + np.where(forward, 1, -1)[:, None] * offsets
            faces = np.unique(faces[rows[:, None], indices % n], axis=0)
            poly = points[faces].astype(np.float64)
            edges = np.roll(poly, -1, axis=1) - poly
            following = np.roll(edges, -1, axis=1)
            turns = edges[:, :, 0] * following[:, :, 1] - edges[:, :, 1] * following[:, :, 0]
            concave = (turns.min(axis=1) < 0) & (turns.max(axis=1) > 0)
            for face in faces[concave]:
                outline = [Vector((x, y, 0.0)) for x, y in points[face]]
                result = tessellate_polygon([outline])
                if result:
                    triangles.append(face[np.asarray(result)])
            convex = faces[~concave]
            if len(convex):
                for i in range(1, n - 1):
                    triangles.append(convex[:, [0, i, i + 1]])
    if not triangles:
        return np.empty((0, 3), np.int64)
    return np.sort(np.concatenate(triangles), axis=1)


def _unique_rows(rows, n):
    """Unique rows of an int array with values below n (2 or 3 columns)."""
    if not len(rows):
        return rows
    if n > 2_000_000:   # the packed key would not fit 64 bits
        return np.unique(rows, axis=0)
    key = rows[:, 0]
    for k in range(1, rows.shape[1]):
        key = key * n + rows[:, k]
    return rows[np.unique(key, return_index=True)[1]]


def _current(context, ob, s):
    me = ob.data
    # Object/paint mode scope follows the material role, including Auto by name.
    # A change on the Material datablock need not tag the Mesh for an update.
    role_key = tuple(map(tuple, slot_roles(ob))) if ob.mode != 'EDIT' else None
    key = (ob.as_pointer(), me.as_pointer(), ob.mode, context.scene.tool_settings.use_uv_select_sync,
           isolated(me) or s.gradient_channel, role_key)
    if STATE["dirty"] or STATE["key"] != key:
        start = time.perf_counter()
        if STATE["key"] == key and STATE["data"] is not None and start < STATE["until"]:
            if not STATE["timer"]:
                STATE["timer"] = True
                bpy.app.timers.register(_later, first_interval=STATE["until"] - start)
            return STATE["data"]
        STATE["dirty"] = False
        STATE["key"] = key
        STATE["builds"] += 1
        try:
            STATE["data"] = _Data(context, ob, s)
        except ValueError:
            STATE["data"] = None
        except Exception:
            STATE["data"] = None
            traceback.print_exc()
        end = time.perf_counter()
        STATE["until"] = end + PAUSE * (end - start)
    return STATE["data"]


def _later():
    """The pause after a build is over: draw again, with what changed meanwhile."""
    STATE["timer"] = False
    wm = bpy.context.window_manager
    for window in wm.windows if wm else ():
        for area in window.screen.areas:
            if area.type == 'IMAGE_EDITOR':
                area.tag_redraw()
    return None


def _draw():
    context = bpy.context
    s = getattr(context.scene, "tree_wind", None)
    if s is None or not s.uv_preview:
        return
    space = context.space_data
    if getattr(space, "mode", None) != 'UV':
        return
    ob = context.active_object
    if ob is None or ob.type != 'MESH':
        return
    data = _current(context, ob, s)
    if data is None:
        return
    # UV space to region pixels
    region = context.region
    u0, v0 = region.view2d.region_to_view(0.0, 0.0)
    u1, v1 = region.view2d.region_to_view(float(region.width), float(region.height))
    if u1 == u0 or v1 == v0:
        return
    sx, sy = region.width / (u1 - u0), region.height / (v1 - v0)
    with gpu.matrix.push_pop():
        gpu.matrix.translate((-u0 * sx, -v0 * sy, 0.0))
        gpu.matrix.scale((sx, sy, 1.0))
        data.draw(s.uv_preview_opacity)


def push(ob, grey, channel, count, idx, values):
    """A brush stroke changed these colour elements (of count in all)."""
    data = STATE["data"]
    if data is not None and not STATE["dirty"] and data.matches(ob, grey, channel, count):
        data.set_values(idx, values)


def mark_dirty():
    STATE["dirty"] = True


def redraw(context):
    screen = getattr(context, "screen", None)
    for area in screen.areas if screen else ():
        if area.type == 'IMAGE_EDITOR':
            area.tag_redraw()


@persistent
def _on_update(_scene, depsgraph):
    if STATE["stroke"]:
        return
    # the mesh itself: edits, colours, selection. A modifier playing (the
    # wind preview) updates the object only and leaves the preview alone.
    if depsgraph.id_type_updated('MESH'):
        STATE["dirty"] = True


@persistent
def _on_reset(*_args):
    # another file, or an undo step: the data is not the one kept here
    STATE["dirty"] = True
    STATE["data"] = None
    STATE["key"] = None
    STATE["stroke"] = False
    STATE["until"] = 0.0


_HANDLERS = ((bpy.app.handlers.depsgraph_update_post, _on_update),
             (bpy.app.handlers.load_post, _on_reset),
             (bpy.app.handlers.undo_post, _on_reset),
             (bpy.app.handlers.redo_post, _on_reset))


def register():
    for handlers, func in _HANDLERS:
        if func not in handlers:
            handlers.append(func)
    if STATE["handle"] is None:
        STATE["handle"] = bpy.types.SpaceImageEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    for handlers, func in _HANDLERS:
        if func in handlers:
            handlers.remove(func)
    if STATE["handle"] is not None:
        try:
            bpy.types.SpaceImageEditor.draw_handler_remove(STATE["handle"], 'WINDOW')
        except ValueError:
            pass
        STATE["handle"] = None
    if bpy.app.timers.is_registered(_later):
        bpy.app.timers.unregister(_later)
    STATE["timer"] = False
    _on_reset()
