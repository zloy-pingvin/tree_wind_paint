# SPDX-License-Identifier: GPL-3.0-or-later
"""
Gradient tools for painting a channel by hand (see ops_channel).

The value goes from the brush value at the start of the drag to the second
brush value at its end, on the grey copy of the channel being painted.

- Linear: the ends of the line stick to the surface under the cursor, so a
  gradient can run along a branch even when it goes into depth. Only the
  inside of a cylinder around the line is painted; the mouse wheel sets its
  radius while dragging.
- Radial, circle: everything inside a circle on the screen, as seen.
- Radial, sphere: everything within a 3D distance of the point on the
  surface where the drag starts.

Outside the cylinder, circle or sphere nothing changes. Blend modes:
replace, add, multiply. Vertex paint selection masking is respected.
"""

import math

import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

from .analysis import mesh_array
from .colors import TEMP_ATTR, object_mode, isolated, loop_verts, paint_grey, paint_mask
from .ops_channel import _painting_poll
from .props import brush_grey
from .translations import iface_

CIRCLE_SEGMENTS = 48
UNIT_CIRCLE = tuple((math.cos(math.tau * i / CIRCLE_SEGMENTS), math.sin(math.tau * i / CIRCLE_SEGMENTS))
                    for i in range(CIRCLE_SEGMENTS + 1))
WHEEL_STEP = 1.15

# The gradient tool that is waiting for or doing a drag: the panel shows its
# button pressed. A new start makes the running one stop (by token).
RUNNING = {"mode": None, "token": 0}

# Draw handlers of the running tools (this one and the UV gradient), so that
# turning the add-on off can remove them: Blender drops the modal operators of
# an unregistered class, but not their draw callbacks.
HANDLERS = {}


# The region Blender itself has the mouse on. A toolbar or a sidebar drawn
# over the main region (region overlap) takes the clicks on its buttons only:
# the empty part of a toolbar belongs to the main region, and only Blender
# knows where that part is. A cursor callback is drawn just for the region
# under the mouse, so callbacks for every kind of region tell: the one drawn
# last is where the mouse is.
HOVER = {"area": 0, "region": None}
# a second click soon after the first comes as DOUBLE_CLICK: a press all the same
PRESSES = {'PRESS', 'DOUBLE_CLICK'}
CURSORS = {}
REGION_KINDS = ('WINDOW', 'UI', 'TOOLS', 'TOOL_HEADER', 'HEADER', 'FOOTER', 'TOOL_PROPS', 'HUD',
                'ASSET_SHELF', 'ASSET_SHELF_HEADER')


def _hover(_xy):
    context = bpy.context
    HOVER["area"] = context.area.as_pointer() if context.area else 0
    HOVER["region"] = context.region.type if context.region else None


def _watch_hover(space):
    if space.__name__ in CURSORS:
        return
    kind = 'VIEW_3D' if space is bpy.types.SpaceView3D else 'IMAGE_EDITOR'
    handles = CURSORS[space.__name__] = []
    for region in REGION_KINDS:
        try:
            handles.append(bpy.types.WindowManager.draw_cursor_add(_hover, (), kind, region))
        except (TypeError, ValueError):
            pass   # a region kind this Blender does not have


def _unwatch_hover(name=None):
    """Stop watching a space (all spaces without a name) once no tool runs there."""
    for key in [name] if name else list(CURSORS):
        if key in CURSORS and not any(k[0] == key for k in HANDLERS):
            for handle in CURSORS.pop(key):
                try:
                    bpy.types.WindowManager.draw_cursor_remove(handle)
                except (ValueError, RuntimeError):
                    pass
    if not CURSORS:
        HOVER["region"] = None


def add_handler(space, token, draw):
    handle = space.draw_handler_add(draw, (), 'WINDOW', 'POST_PIXEL')
    HANDLERS[(space.__name__, token)] = (space, handle)
    _watch_hover(space)


def remove_handler(space, token):
    entry = HANDLERS.pop((space.__name__, token), None)
    if entry is not None:
        entry[0].draw_handler_remove(entry[1], 'WINDOW')
    _unwatch_hover(space.__name__)


def stop_all():
    """Remove the drawing of every running tool (on unregister, on file load)."""
    for space, handle in list(HANDLERS.values()):
        try:
            space.draw_handler_remove(handle, 'WINDOW')
        except ValueError:
            pass
    HANDLERS.clear()
    _unwatch_hover()
    RUNNING["mode"] = None
    RUNNING["token"] += 1
    workspace = getattr(bpy.context, "workspace", None)
    if workspace is not None:
        workspace.status_text_set(None)


def window_region(area):
    return next((region for region in area.regions if region.type == 'WINDOW'), None)


def over_window(area, region, event):
    """The mouse is on the area's main region, as Blender routes clicks.

    With region overlap the toolbar, the sidebar and the tool header lie
    over the main region. A click on their buttons is theirs; a click on
    the empty part of a toolbar goes to the main region. Inside such a
    rectangle the answer is Blender's own (HOVER): the region it had the
    mouse on at the last redraw. That is at most a frame old while the mouse
    moves; a tool's own drag does not update it, so a press right where a
    drag ended counts as one more on the main region.
    """
    mx, my = event.mouse_x, event.mouse_y
    if not (region.x <= mx < region.x + region.width and region.y <= my < region.y + region.height):
        return False
    for other in area.regions:
        if other == region or other.width <= 1 or other.height <= 1:
            continue
        if other.x <= mx < other.x + other.width and other.y <= my < other.y + other.height:
            return HOVER["region"] == 'WINDOW' and HOVER["area"] == area.as_pointer()
    return True


def toggle_off(context, running, space, mode):
    """A tool's button pressed again while that tool runs: stop it.
    Returns True when it did."""
    if running["mode"] != mode:
        return False
    remove_handler(space, running["token"])
    running["token"] += 1   # the running tool sees it at its next event and ends
    running["mode"] = None
    for area in context.screen.areas:
        area.tag_redraw()
    context.workspace.status_text_set(None)
    return True


def draw_guides(segs, strips):
    """Draw drag guides in their gradient colours over a dark outline.

    segs: [(positions, colours)] drawn as LINES; strips: [(positions, colour)]
    drawn as LINE_STRIP. Grey on a grey viewport needs the outline.
    """
    shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    gpu.state.blend_set('ALPHA')
    dark = (0.0, 0.0, 0.0, 0.7)
    for width, outline in ((4.0, True), (2.0, False)):
        try:
            gpu.state.line_width_set(width)
        except Exception:
            pass
        for pos, cols in segs:
            cols = [dark] * len(pos) if outline else cols
            batch_for_shader(shader, 'LINES', {"pos": pos, "color": cols}).draw(shader)
        for pos, col in strips:
            col = dark if outline else col
            batch_for_shader(shader, 'LINE_STRIP', {"pos": pos, "color": [col] * len(pos)}).draw(shader)
    try:
        gpu.state.line_width_set(1.0)
    except Exception:
        pass
    gpu.state.blend_set('NONE')


def _circle(center, radius):
    cx, cy = center
    return [(cx + radius * x, cy + radius * y) for x, y in UNIT_CIRCLE]


def triangle_hit(co, triangles, origin, direction):
    """Return the front triangle and interpolation weights at the cursor."""
    if not len(triangles):
        return None, None
    bvh = BVHTree.FromPolygons(co.tolist(), triangles.tolist(), all_triangles=True)
    hit, _, index, _ = bvh.ray_cast(origin, direction)
    if hit is None:
        return None, None
    return index, poly_3d_calc([Vector(p) for p in co[triangles[index]]], hit)


def sample_surface(ob, origin, direction):
    """Read the working copy, including strokes that haven't been applied yet."""
    me = ob.data
    attr = me.color_attributes.get(TEMP_ATTR)
    if attr is None or not len(me.polygons):
        return None
    # Blender caches the ray tree. Its face indices refer to the original
    # mesh, so use them only when no modifier could have remapped faces.
    face = -1
    if ob.is_evaluated and not ob.modifiers:
        found, _, _, face = ob.ray_cast(origin, direction)
        if not found:
            return None
    tris = me.loop_triangles
    if face >= 0 and not me.polygons[face].hide:
        # Use Blender's own diagonals, including on concave polygons.
        poly = me.polygons[face]
        start = poly.loop_start - 2 * face  # each preceding n-gon has n-2 triangles
        loops = np.array([tris[i].loops[:] for i in range(start, start + poly.loop_total - 2)])
        co = np.array([me.vertices[v].co[:] for v in poly.vertices])
        triangles = loops - poly.loop_start
    else:
        # A hidden front face must not block picks on the mesh behind it.
        loops = mesh_array(tris, "loops", np.int32, 3)
        hidden = mesh_array(me.polygons, "hide", bool)
        if hidden.any():
            loops = loops[~hidden[mesh_array(tris, "polygon_index", np.int32)]]
        triangles = loop_verts(me)[loops]
        co = mesh_array(me.vertices, "co", np.float32, 3)
    index, weights = triangle_hit(co, triangles, origin, direction)
    if index is None:
        return None
    indices = loops[index]
    if attr.domain == 'POINT':
        indices = [me.loops[int(i)].vertex_index for i in indices]
    # Interpolate in the same scale as Apply and the brush sliders.
    grey = [sum(attr.data[int(i)].color_srgb[:3]) / 3 for i in indices]
    return float(np.dot(weights, grey))


class TREEWIND_OT_sample_value(bpy.types.Operator):
    bl_idname = "tree_wind.sample_value"
    bl_label = "Sample Channel Value"
    bl_description = "Use the channel value under the cursor as the brush value"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.region_data is not None and _painting_poll(context)

    def invoke(self, context, event):
        region, view = context.region, context.region_data
        px = (event.mouse_region_x, event.mouse_region_y)
        origin = view3d_utils.region_2d_to_origin_3d(region, view, px)
        direction = view3d_utils.region_2d_to_vector_3d(region, view, px)
        ob = context.active_object.evaluated_get(context.evaluated_depsgraph_get())
        inv = ob.matrix_world.inverted_safe()
        value = sample_surface(ob, inv @ origin, inv.to_3x3() @ direction)
        if value is None:
            return {'CANCELLED'}
        context.scene.tree_wind.brush_value = value
        context.area.tag_redraw()
        return {'FINISHED'}


class TREEWIND_OT_gradient(bpy.types.Operator):
    bl_idname = "tree_wind.gradient"
    bl_label = "Gradient"
    bl_description = ("Drag in the viewport: the channel goes from the brush value at the start "
                      "to the second value at the end")
    # no REGISTER: the drag cannot be redone from a panel
    bl_options = {'UNDO'}

    mode: EnumProperty(
        name="Mode",
        items=(('LINEAR', "Linear", "Along a line, inside a cylinder around it", 0),
               ('RADIAL', "Radial", "Out from a point, inside a circle or a sphere", 1)))

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and isolated(ob.data) is not None

    # --- setup ----------------------------------------------------------------

    def invoke(self, context, event):
        if toggle_off(context, RUNNING, bpy.types.SpaceView3D, self.mode):
            return {'CANCELLED'}
        area = context.area
        region = window_region(area) if area and area.type == 'VIEW_3D' else None
        if region is None or region.data is None:
            self.report({'ERROR'}, iface_("Run it from the 3D viewport"))
            return {'CANCELLED'}
        ob = context.active_object
        self._local = None
        self._refresh(ob)
        # the drag paints this object in this mode; anything else cancels it
        self._ob_ptr = ob.as_pointer()
        self._ob_mode = ob.mode
        self._area = area
        self._region = region
        self._rv3d = region.data
        self._a = self._b = None
        RUNNING["token"] += 1
        RUNNING["mode"] = self.mode
        self._token = RUNNING["token"]
        add_handler(bpy.types.SpaceView3D, self._token, self._draw)
        context.window_manager.modal_handler_add(self)
        self._status(context)
        area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _refresh(self, ob):
        """World positions and the BVH for ray hits, rebuilt when the mesh or
        the object's transform changed since they were made (while the tool
        waits, Blender works as usual: the tree may be moved or edited)."""
        me = ob.data
        local = mesh_array(me.vertices, "co", np.float32, 3)
        # the faces too: the same vertices can be joined differently
        loops = loop_verts(me)
        totals = mesh_array(me.polygons, "loop_total", np.int32)
        topology = np.concatenate([loops, totals])
        mw = np.array(ob.matrix_world)
        if self._local is not None and np.array_equal(local, self._local) \
                and np.array_equal(topology, self._topology) and np.array_equal(mw, self._matrix):
            return
        self._local, self._topology, self._matrix = local, topology, mw
        self._co = local @ mw[:3, :3].T + mw[:3, 3]
        me.calc_loop_triangles()
        tris = mesh_array(me.loop_triangles, "vertices", np.int32, 3)
        self._bvh = BVHTree.FromPolygons(self._co.tolist(), tris.tolist(), all_triangles=True)
        self._center = Vector(self._co.mean(axis=0))

    def _same_mesh(self, context):
        """Still the object, mode and channel copy the tool started on.

        While the tool waits, clicks and keys reach Blender: the channel may be
        applied, the object changed, an undo step taken.
        """
        if not self.poll(context):
            return False
        ob = context.active_object
        return (ob.as_pointer() == self._ob_ptr and ob.mode == self._ob_mode
                and TEMP_ATTR in ob.data.color_attributes)

    def _status(self, context):
        if self.mode == 'LINEAR':
            text = iface_("Drag a line · wheel while dragging: cylinder radius · Esc / right click: cancel")
        else:
            text = iface_("Drag from the centre · Esc / right click: cancel")
        context.workspace.status_text_set(text)

    def _cleanup(self, context):
        remove_handler(bpy.types.SpaceView3D, self._token)
        if RUNNING["token"] == self._token:
            RUNNING["mode"] = None
            context.workspace.status_text_set(None)
        self._area.tag_redraw()

    # --- 3D points under the cursor ---------------------------------------------

    def _project(self, px, through, *, surface=True):
        """Pick the surface or fall back to the view plane through a known point."""
        origin = view3d_utils.region_2d_to_origin_3d(self._region, self._rv3d, px)
        direction = view3d_utils.region_2d_to_vector_3d(self._region, self._rv3d, px)
        if surface:
            hit = self._bvh.ray_cast(origin, direction)[0]
            if hit is not None:
                return hit
        normal = self._rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
        hit = geometry.intersect_line_plane(origin, origin + direction, through, normal)
        return hit if hit is not None else through.copy()

    def _px_radius(self, at, radius):
        """Screen size in pixels of a world distance at a point."""
        right = self._rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
        p0 = view3d_utils.location_3d_to_region_2d(self._region, self._rv3d, at)
        p1 = view3d_utils.location_3d_to_region_2d(self._region, self._rv3d, at + right * radius)
        if p0 is None or p1 is None:
            return 0.0
        return (p1 - p0).length

    def _ends(self):
        """World start and end points of the drag."""
        settings = bpy.context.scene.tree_wind
        sphere = self.mode == 'RADIAL' and settings.radial_shape == 'SPHERE'
        return self._a3, self._project(self._b, self._a3, surface=not sphere)

    # --- drawing ----------------------------------------------------------------

    def _draw(self):
        # the handler runs for every 3D view: draw only in the one dragged in
        if self._a is None or bpy.context.area != self._area:
            return
        settings = bpy.context.scene.tree_wind
        v0 = brush_grey("color")
        v1 = brush_grey("secondary_color")
        c0 = (v0, v0, v0, 1.0)
        c1 = (v1, v1, v1, 1.0)
        segs = []    # (pos, colours) for 'LINES'
        strips = []  # (pos, colour) for 'LINE_STRIP'
        a = Vector(self._a)
        b = Vector(self._b)
        segs.append(([self._a, self._b], [c0, c1]))
        if self.mode == 'LINEAR':
            a3, b3 = self._ends()
            ra = self._px_radius(a3, settings.gradient_radius)
            rb = self._px_radius(b3, settings.gradient_radius)
            strips.append((_circle(self._a, ra), c0))
            strips.append((_circle(self._b, rb), c1))
            side = b - a
            if side.length > 1e-6:
                n = Vector((-side.y, side.x)).normalized()
                for sign in (1, -1):
                    segs.append(([tuple(a + n * ra * sign), tuple(b + n * rb * sign)], [c0, c1]))
        else:
            if settings.radial_shape == 'SPHERE':
                a3, b3 = self._ends()
                r = self._px_radius(a3, (b3 - a3).length)
            else:
                r = (b - a).length
            strips.append((_circle(self._a, 4.0), c0))
            strips.append((_circle(self._a, r), c1))
        draw_guides(segs, strips)

    # --- events -----------------------------------------------------------------

    def modal(self, context, event):
        region = self._region
        x = event.mouse_x - region.x
        y = event.mouse_y - region.y
        settings = context.scene.tree_wind
        dragging = self._a is not None
        if RUNNING["token"] != self._token or not self._same_mesh(context):
            self._cleanup(context)
            return {'CANCELLED'}
        inside = over_window(self._area, region, event)
        if event.value == 'PRESS' and (event.type == 'ESC' or (event.type == 'RIGHTMOUSE' and inside)):
            self._cleanup(context)
            return {'CANCELLED'}
        if not dragging:
            # waiting: everything but a press in the viewport goes on to Blender (keys, panel...)
            if event.type == 'LEFTMOUSE' and event.value in PRESSES and inside and not event.alt:
                self._refresh(context.active_object)
                self._a = self._b = (x, y)
                self._a3 = self._project(self._a, self._center)
                self._area.tag_redraw()
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            self._b = (x, y)
        elif event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and self.mode == 'LINEAR':
            step = WHEEL_STEP if event.type == 'WHEELUPMOUSE' else 1.0 / WHEEL_STEP
            settings.gradient_radius = max(settings.gradient_radius * step, 1e-4)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            a, b = self._a, self._b
            ends = self._ends()
            self._cleanup(context)
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 4:
                self.report({'WARNING'}, iface_("Drag a line, not a click"))
                return {'CANCELLED'}
            count = self._apply(context, a, b, ends)
            self.report({'INFO'}, iface_("Gradient on {:d} vertices").format(count))
            return {'FINISHED'}
        elif event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN',
                            'TRACKPADZOOM', 'NDOF_MOTION'}:
            return {'PASS_THROUGH'}
        self._area.tag_redraw()
        return {'RUNNING_MODAL'}

    def execute(self, context):
        # Only interactive: it needs the drag in the viewport.
        return {'CANCELLED'}

    # --- painting ---------------------------------------------------------------

    def _weights(self, settings, a, b, ends):
        """(inside mask, gradient position 0..1) per vertex."""
        p = self._co
        a3, b3 = (np.array(v, np.float64) for v in ends)
        if self.mode == 'LINEAR':
            d = b3 - a3
            length2 = max(float(d @ d), 1e-12)
            t = ((p - a3) @ d) / length2
            radial = np.linalg.norm(p - (a3 + t[:, None] * d), axis=1)
            inside = (t >= 0.0) & (t <= 1.0) & (radial <= settings.gradient_radius)
            return inside, np.clip(t, 0.0, 1.0)
        if settings.radial_shape == 'SPHERE':
            radius = max(float(np.linalg.norm(b3 - a3)), 1e-9)
            dist = np.linalg.norm(p - a3, axis=1)
            return dist <= radius, np.clip(dist / radius, 0.0, 1.0)
        # circle on the screen
        m = np.array(self._rv3d.perspective_matrix)
        clip = np.c_[p, np.ones(len(p))] @ m.T
        w = clip[:, 3]
        front = w > 1e-9
        ndc = clip[:, :2] / np.where(front, w, 1.0)[:, None]
        px = (ndc * 0.5 + 0.5) * np.array([self._region.width, self._region.height])
        radius = max(math.dist(a, b), 1e-9)
        dist = np.linalg.norm(px - np.array(a, np.float64), axis=1)
        return front & (dist <= radius), np.clip(dist / radius, 0.0, 1.0)

    def _apply(self, context, a, b, ends):
        settings = context.scene.tree_wind
        v_start = brush_grey("color")
        v_end = brush_grey("secondary_color")
        inside, t = self._weights(settings, a, b, ends)
        value = v_start + (v_end - v_start) * t
        ob = context.active_object
        me = ob.data
        with object_mode(ob):
            lv, mask = paint_mask(me)
            mask &= inside[lv]
            paint_grey(me, value[lv], settings.gradient_blend, mask)
        return len(np.unique(lv[mask]))


CLASSES = (TREEWIND_OT_sample_value, TREEWIND_OT_gradient)
