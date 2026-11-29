# SPDX-License-Identifier: GPL-3.0-or-later
"""
UV Brush: paint a channel with the mouse in the UV editor.

Every corner under the brush circle gets the brush value (in the channel the
UV editor panel picks, or in the grey copy while a channel is being painted),
and since copies of a leaf card share their UVs, every copy is painted at
once. Card Under Cursor keeps a stroke on the card it starts on (and its
copies); the selection decides which faces the UV editor shows.

A stroke is applied once: going over the same spot again in one stroke does
not add up (with Add or Multiply blending either). Each stroke is one undo
step; the tool stays on for the next one until Esc or a right click.

In Edit Mode the colours are written into the edit mesh, so they show as
you paint; the mesh arrays are refreshed from it at every stroke start.
"""

import math

import bmesh
import bpy
import numpy as np

from . import analysis, uv_preview
from .colors import (CHANNEL_INDEX, TEMP_ATTR, blend_values, isolated, preview, read_elements,
                     srgb_to_linear, wind_attribute)
from .ops_gradient import (PRESSES, _circle, add_handler, draw_guides, over_window,
                           remove_handler, toggle_off, window_region)
from .ops_uv import UV_RUNNING, mesh_arrays, scope_corners
from .props import brush_grey
from .translations import iface_

RESIZE_STEP = 1.15


def resized(radius, grow):
    """The brush radius one step bigger or smaller, by a pixel at least."""
    new = round(radius * RESIZE_STEP) if grow else round(radius / RESIZE_STEP)
    if new == radius:
        new = radius + (1 if grow else -1)
    return max(2, min(500, new))


class _Stroke:
    """What one stroke paints: the target channel of the colour attribute,
    its values at the start, the corners allowed, the weights so far."""

    def __init__(self, context, ob, point, scope):
        me = ob.data
        self.ob = ob
        self.edit = ob.mode == 'EDIT'
        s = context.scene.tree_wind
        if isolated(me):
            attr = me.color_attributes[TEMP_ATTR]
            self.grey = True
            self.channel = 0
        else:
            attr = wind_attribute(me)
            self.grey = False
            self.channel = CHANNEL_INDEX[s.gradient_channel]
        # what is needed of the attribute, now: mesh_arrays rewrites the mesh's
        # layers in Edit Mode and the reference then points elsewhere
        name = None if attr is None else attr.name
        if name is not None:
            self.point_domain = attr.domain == 'POINT'
            self.float_data = attr.data_type == 'FLOAT_COLOR'
        # the arrays as they are now, earlier strokes included
        with mesh_arrays(ob) as src:
            md = analysis.MeshData(src)
            uv = analysis.read_uv(src)
            if uv is None or len(uv) != md.nl:
                raise ValueError("The mesh has no UV map")
            mask = scope_corners(context, ob, me, md, uv, scope, point)
            if mask is None:
                raise ValueError("No faces in the UV editor: select leaves in Edit Mode")
            data = None if name is None else src.color_attributes.get(name)
            if data is None:
                raise ValueError("No wind colours yet: run Auto Paint")
            count = len(data.data)
            srgb = read_elements(data).astype(np.float64)
            self.rgba = read_elements(data, "color") if self.float_data else srgb.astype(np.float32)
        self.name = name
        if self.edit:
            # the mesh's colour data cannot be written in Edit Mode: the edit mesh takes it
            self.bm = bmesh.from_edit_mesh(me)
            if self.point_domain:
                layers = self.bm.verts.layers
                self.bm.verts.ensure_lookup_table()
                self.elems = list(self.bm.verts)
            else:
                layers = self.bm.loops.layers
                self.elems = [loop for face in self.bm.faces for loop in face.loops]
            group = layers.float_color if self.float_data else layers.color
            self.layer = group.get(self.name)
            if self.layer is None or len(self.elems) != count:
                raise ValueError("The edit mesh does not match the mesh: leave Edit Mode and back")
        n = count
        self.orig = (srgb[:, :3].mean(axis=1) if self.grey else srgb[:, self.channel]).copy()
        self.lv = md.loop_vert
        if self.point_domain:
            # a vertex is shared by every face around it: paint it only when
            # all of its corners are allowed
            total = np.bincount(md.loop_vert, minlength=n)
            allowed = np.bincount(md.loop_vert[mask], minlength=n)
            self.vert_ok = (total > 0) & (allowed == total)
        self.corners = np.where(mask)[0]
        self.uv = uv[self.corners]
        self.weight = np.zeros(n)
        self.value = brush_grey("color")
        self.blend = s.gradient_blend
        self.hardness = s.uv_brush_hardness
        # Replace gives the brush value alone: make it one per element
        self.target = np.clip(np.broadcast_to(blend_values(self.orig, self.value, self.blend),
                                              self.orig.shape), 0.0, 1.0)
        self.changed = set()

    def dab(self, centre, radius_uv):
        """Weights of one brush dab at centre (UV); radius_uv per axis."""
        d = (self.uv - np.asarray(centre)) / np.asarray(radius_uv)
        t = np.sqrt((d * d).sum(1))
        inside = t < 1.0
        if not inside.any():
            return
        h = min(self.hardness, 0.999)
        x = np.clip((t[inside] - h) / (1.0 - h), 0.0, 1.0)
        w = 1.0 - x * x * (3.0 - 2.0 * x)
        corners = self.corners[inside]
        if self.point_domain:
            elems = self.lv[corners]
            keep = self.vert_ok[elems]
            elems, w = elems[keep], w[keep]
        else:
            elems = corners
        if not len(elems):
            return
        cur = np.zeros(len(self.weight))
        np.maximum.at(cur, elems, w)
        grew = np.where(cur > self.weight + 1e-4)[0]
        self.weight[grew] = cur[grew]
        self._write(grew)

    def _write(self, idx):
        if not len(idx):
            return
        val = self.orig[idx] + (self.target[idx] - self.orig[idx]) * self.weight[idx]
        uv_preview.push(self.ob, self.grey, self.channel, len(self.orig), idx, val)
        # Keep other components in their native storage; converting the
        # complete FLOAT_COLOR buffer through sRGB would also edit them.
        stored = srgb_to_linear(val) if self.float_data and (self.grey or self.channel < 3) else val
        rgba = self.rgba[idx].copy()
        if self.grey:
            rgba[:, :3] = stored[:, None]
        else:
            rgba[:, self.channel] = stored
        if self.edit:
            layer, elems = self.layer, self.elems
            for i, c in zip(idx.tolist(), rgba.tolist()):
                elems[i][layer] = c
            self.changed.update(idx.tolist())
        else:
            self.rgba[idx] = rgba
            attr = self.ob.data.color_attributes[self.name]
            attr.data.foreach_set("color" if self.float_data else "color_srgb", self.rgba.ravel())
            self.changed.update(idx.tolist())

    def flush(self):
        if self.edit:
            bmesh.update_edit_mesh(self.ob.data, loop_triangles=False, destructive=False)
        else:
            self.ob.data.update()


class TREEWIND_OT_uv_brush(bpy.types.Operator):
    bl_idname = "tree_wind.uv_brush"
    bl_label = "UV Brush"
    bl_description = ("Paint the channel with the mouse in the UV editor: every copy of the card "
                      "under the brush is painted too. [ ] resize, Esc or right click: done")
    bl_options = set()   # one undo step per stroke, pushed by the tool

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH'

    def invoke(self, context, event):
        if toggle_off(UV_RUNNING, bpy.types.SpaceImageEditor, 'BRUSH'):   # pressed again: off
            for a in context.screen.areas:
                a.tag_redraw()
            context.workspace.status_text_set(None)
            return {'CANCELLED'}
        area = context.area
        region = window_region(area) if area and area.type == 'IMAGE_EDITOR' else None
        if region is None:
            self.report({'ERROR'}, iface_("Run it from the UV editor"))
            return {'CANCELLED'}
        self._area = area
        self._region = region
        self._stroke = None
        self._cursor = None
        self._last = None
        UV_RUNNING["token"] += 1
        UV_RUNNING["mode"] = 'BRUSH'
        self._token = UV_RUNNING["token"]
        add_handler(bpy.types.SpaceImageEditor, self._token, self._draw)
        context.window_manager.modal_handler_add(self)
        self._status(context)
        area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _status(self, context):
        context.workspace.status_text_set(iface_(
            "UV Brush: drag to paint · [ ] size · Esc / right click: done"))

    def _cleanup(self, context):
        remove_handler(bpy.types.SpaceImageEditor, self._token)
        if UV_RUNNING["token"] == self._token:
            UV_RUNNING["mode"] = None
            context.workspace.status_text_set(None)
        self._area.tag_redraw()

    def _draw(self):
        if self._cursor is None or bpy.context.area != self._area:
            return
        v = brush_grey("color")
        r = bpy.context.scene.tree_wind.uv_brush_radius
        col = (v, v, v, 1.0)
        draw_guides([], [(_circle(self._cursor, r), col),
                         (_circle(self._cursor, r * bpy.context.scene.tree_wind.uv_brush_hardness),
                          (v, v, v, 0.5))])

    def _radius_uv(self, radius_px):
        v2d = self._region.view2d
        x0, y0 = v2d.region_to_view(0.0, 0.0)
        x1, y1 = v2d.region_to_view(radius_px, radius_px)
        return (max(abs(x1 - x0), 1e-9), max(abs(y1 - y0), 1e-9))

    def _paint_to(self, context, px):
        """Dabs from the last point to px, a quarter radius apart."""
        r = context.scene.tree_wind.uv_brush_radius
        radius_uv = self._radius_uv(r)
        start = self._last or px
        steps = max(1, int(math.hypot(px[0] - start[0], px[1] - start[1]) / max(r * 0.25, 1.0)))
        v2d = self._region.view2d
        for i in range(1, steps + 1):
            f = i / steps
            p = (start[0] + (px[0] - start[0]) * f, start[1] + (px[1] - start[1]) * f)
            self._stroke.dab(v2d.region_to_view(*p), radius_uv)
        self._last = px
        self._stroke.flush()

    def _end_stroke(self, context):
        stroke = self._stroke
        self._stroke = None
        self._last = None
        uv_preview.STATE["stroke"] = False
        if stroke is not None and stroke.changed:
            bpy.ops.ed.undo_push(message=iface_("UV Brush"))
            if not stroke.edit:
                preview(context)

    def modal(self, context, event):
        region = self._region
        x = event.mouse_x - region.x
        y = event.mouse_y - region.y
        inside = over_window(self._area, region, event)
        if UV_RUNNING["token"] != self._token or not self.poll(context):
            self._end_stroke(context)
            self._cleanup(context)
            return {'CANCELLED'}
        s = context.scene.tree_wind
        if event.value == 'PRESS' and (event.type == 'ESC' or (event.type == 'RIGHTMOUSE' and inside)):
            self._end_stroke(context)
            self._cleanup(context)
            return {'FINISHED'}
        # only over the editor: elsewhere the keys are typed text
        if event.type in {'LEFT_BRACKET', 'RIGHT_BRACKET'} and event.value == 'PRESS' and inside:
            s.uv_brush_radius = resized(s.uv_brush_radius, event.type == 'RIGHT_BRACKET')
            self._area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE':
            cursor = (x, y) if inside else None   # no circle over the sidebar
            if cursor != self._cursor:
                self._cursor = cursor
                self._area.tag_redraw()
            if self._stroke is not None:
                self._paint_to(context, (x, y))
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if event.type == 'LEFTMOUSE' and event.value in PRESSES and inside:
            point = region.view2d.region_to_view(x, y)
            try:
                self._stroke = _Stroke(context, context.active_object, point, s.gradient_scope)
            except ValueError as ex:
                self.report({'WARNING'}, iface_(str(ex)))
                return {'RUNNING_MODAL'}
            uv_preview.STATE["stroke"] = True   # the stroke keeps the preview current itself
            self._paint_to(context, (x, y))
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE' and self._stroke is not None:
            self._end_stroke(context)
            return {'RUNNING_MODAL'}
        if self._stroke is not None:
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}


CLASSES = (TREEWIND_OT_uv_brush,)
