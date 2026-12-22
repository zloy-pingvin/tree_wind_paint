# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidebar panels: 3D View > Tree Wind and UV Editor > Tree Wind."""

from functools import lru_cache

import bmesh
import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

from . import analysis, crown_ao, ops_gradient, ops_uv, wind_preview
from .colors import ICON, PREVIEW_ATTR, isolated, wind_attribute
from .ops_autopaint import slot_roles
from .translations import iface_

ROLE_NAMES = {analysis.LEAF: "Leaves", analysis.BARK: "Bark", analysis.BARE: "Bare Branches"}


def _read_version():
    """Add-on version from blender_manifest.toml next to this file."""
    import os
    import tomllib
    try:
        with open(os.path.join(os.path.dirname(__file__), "blender_manifest.toml"), "rb") as f:
            return tomllib.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


VERSION = _read_version()

DEFAULT_CATEGORY = "Tree Wind"


def _mesh(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == 'MESH' else None


def _edit_face_sizes(bm):
    # Read the live edit mesh without flushing edits or writing ID data in draw().
    indices = {v: i for i, v in enumerate(bm.verts)}
    edges = np.array([(indices[e.verts[0]], indices[e.verts[1]]) for e in bm.edges if e.link_faces],
                     dtype=np.intp).reshape(-1, 2)
    first = np.fromiter((indices[f.verts[0]] for f in bm.faces), dtype=np.intp)
    return analysis.face_island_sizes(len(indices), edges[:, 0], edges[:, 1], first)


@lru_cache(maxsize=1)
def _mesh_info(me, slots, edit_mode, reeds, need_center):
    """Share the material pass between Settings and the crown pivot overlay."""
    if reeds and not need_center:
        return None, None
    roles, names = slots
    if edit_mode:
        bm = bmesh.from_edit_mesh(me)
        materials = np.fromiter((f.material_index for f in bm.faces), dtype=np.int32)
    else:
        md = analysis.MeshData(me) if need_center else None
        materials = md.poly_mat if md else analysis.mesh_array(me.polygons, "material_index", np.int32)

    def sizes():
        return _edit_face_sizes(bm) if edit_mode else (md or analysis.MeshData(me)).face_island_sizes()

    link = None
    if reeds:
        resolved = [analysis.SKIP if r == 'SKIP' else analysis.LEAF for r in roles] or [analysis.LEAF]
    else:
        resolved = analysis.resolve_face_slots(materials, roles, names, sizes)
    faces = np.take(resolved, materials, mode='clip')
    if analysis.LEAF not in faces:
        return None, None
    if not reeds:
        link = "card_gap" if np.isin(faces, analysis.WOOD).any() else "phase_gap"
    if not need_center:
        return link, None
    leaf = faces == analysis.LEAF
    if edit_mode:
        coords = np.asarray([v.co[:] for f, use in zip(bm.faces, leaf) if use for v in f.verts])
    else:
        coords = md.co[md.loop_vert[leaf[md.loop_poly]]]
    center, _ = crown_ao.crown_frame(coords)
    return link, Vector(center)


def crown_pivot_points(context):
    """World-space automatic and offset positions, only for the active Crown Center mesh."""
    if context.scene.tree_wind.leaf_ao != 'CROWN_CENTER':
        return None
    ob = _mesh(context)
    if ob is None:
        return None
    reeds = context.scene.tree_wind.structure == 'REEDS'
    _, center = _mesh_info(ob.data, slot_roles(ob), ob.data.is_editmode, reeds, True)
    if center is None:
        return None
    return ob.matrix_world @ center, ob.matrix_world @ (center + Vector(ob.tree_wind_crown_offset))


def _draw_crown_pivot():
    ctx = bpy.context
    space = ctx.space_data
    if not space.overlay.show_overlays or ctx.region_data is None:
        return
    points = crown_pivot_points(ctx)
    if points is None or not ctx.active_object.visible_get(viewport=space):
        return
    origin, pivot = (location_3d_to_region_2d(ctx.region, ctx.region_data, pt) for pt in points)
    if pivot is None:
        return
    scale = ctx.preferences.system.ui_scale
    x, y = pivot
    arm = 6 * scale
    amber, pale = (1.0, 0.55, 0.06, 1.0), (0.85, 0.9, 0.95, 0.9)
    lines = [([(x-arm, y), (x+arm, y), (x, y-arm), (x, y+arm)], [amber] * 4)]
    rings = [(ops_gradient._circle(pivot, 10 * scale), amber)]
    if origin is not None and (origin - pivot).length > 12 * scale:
        lines.insert(0, ([origin, pivot], [pale, amber]))
        rings.append((ops_gradient._circle(origin, 3 * scale), pale))
    ops_gradient.draw_guides(lines, rings)


_pivot_handle = None


def register_pivot():
    global _pivot_handle
    if _pivot_handle is None and not bpy.app.background:
        _pivot_handle = bpy.types.SpaceView3D.draw_handler_add(_draw_crown_pivot, (), 'WINDOW', 'POST_PIXEL')


def unregister_pivot():
    global _pivot_handle
    if _pivot_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_pivot_handle, 'WINDOW')
        _pivot_handle = None


@persistent
def mesh_update(_scene, depsgraph):
    if depsgraph.id_type_updated('MESH'):
        reset_mesh_cache()


@persistent
def reset_mesh_cache(*_args):
    _mesh_info.cache_clear()


def channel_toggles(layout, s, names, chans="RGB"):
    """Channel toggle buttons, each with its channel's icon."""
    grid = layout.grid_flow(row_major=True, columns=len(chans), even_columns=True, align=True)
    for ch, name in zip(chans, names):
        grid.prop(s, name, toggle=True, icon=ICON[ch], text="")


def brush_controls(layout, s):
    """Shared values, blend and shortcuts for 3D and UV painting."""
    row = layout.row(align=True)
    row.prop(s, "brush_value", text="")
    row.operator("tree_wind.swap_values", text="", icon='ARROW_LEFTRIGHT')
    secondary = row.row(align=True)
    secondary.active = False  # Dim the second value but keep it editable.
    secondary.prop(s, "brush_value_2", text="")
    layout.row().prop(s, "gradient_blend", expand=True)
    hint = layout.row(align=True)
    hint.alignment = 'LEFT'
    hint.active = False
    hint.label(text="Alt+LMB:")
    hint.label(text="", icon='EYEDROPPER')
    hint.separator(factor=0.5)
    hint.label(text="X: swap")
    hint.separator(factor=0.5)
    hint.label(text="Ctrl+X: fill")


def uv_copy_controls(layout, settings, iso):
    sub = layout.column()
    sub.enabled = iso is None
    channel_toggles(sub, settings, ("uv_r", "uv_g", "uv_b", "uv_a"), "RGBA")
    layout.operator("tree_wind.uv_copy", icon='UV_SYNC_SELECT')


def channel_prop(layout, s, name, ch, *, slider=False):
    """A setting marked with the icon of the channel it acts on."""
    row = layout.row()
    for channel in ch:
        row.label(text="", icon=ICON[channel])
    row.prop(s, name, slider=slider)


class TREEWIND_PT_main(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_label = "Tree Wind"

    def draw_header(self, context):
        self.layout.label(text="", icon='OUTLINER_OB_FORCE_FIELD')

    def draw_header_preset(self, context):
        if VERSION:
            row = self.layout.row()
            row.active = False
            row.label(text="v" + VERSION, translate=False)

    def draw(self, context):
        layout = self.layout
        ob = _mesh(context)
        if ob is None:
            layout.label(text="Select a tree mesh", icon='INFO')
            return
        s = context.scene.tree_wind
        me = ob.data

        box = layout.box()
        box.label(text="Materials", icon='MATERIAL')
        if not ob.material_slots:
            box.label(text="No materials: roles are guessed by shape")
        for slot in ob.material_slots:
            mat = slot.material
            if mat is None:
                continue
            split = box.split(factor=0.5, align=True)
            split.label(text=mat.name, translate=False)
            split.prop(mat, "tree_wind_role", text="")
            if mat.tree_wind_role == 'AUTO':
                # what Auto picked, under the drop-down so it is not cut off
                guess = None if s.structure == 'REEDS' else analysis.guess_role_by_name(mat.name)
                hint = box.split(factor=0.5)
                hint.label(text="")
                hint.active = False
                hint.label(text="→ " + (iface_(ROLE_NAMES[guess]) if guess is not None
                                        else iface_("by shape")), translate=False)

        attr = wind_attribute(me)
        col = layout.column()
        col.label(text=iface_("Attribute: ") + (attr.name if attr else iface_("WindColor (new)")),
                  icon='GROUP_VCOL', translate=False)
        # a click shows that channel alone, Shift+click adds it, All turns every one on
        channels = "".join(s.channels()) + ("A" if s.paint_a else "")
        row = col.grid_flow(row_major=True, columns=5, even_columns=True, align=True)
        for ch in "RGBA":
            op = row.operator("tree_wind.pick_channels", text="", icon=ICON[ch],
                              depress=ch in channels)
            op.channel = ch
        row.operator("tree_wind.pick_channels", text="All",
                     depress=channels == "RGBA").channel = 'ALL'
        if ob.mode != 'OBJECT':
            # the preview writes mesh data, which only object mode allows safely
            note = col.row()
            note.alert = True
            note.label(text="Channel view: Object Mode only", icon='ERROR')
        elif PREVIEW_ATTR in me.color_attributes:
            note = col.row()
            note.active = False
            note.label(text="Preview: turn on RGB for export", icon='INFO')
        big = col.row()
        big.scale_y = 1.4
        big.enabled = bool(channels)
        label = iface_("Auto Paint {:s}").format(channels) if channels else iface_("No channels selected")
        big.operator("tree_wind.auto_paint", text=label, icon='BRUSH_DATA', translate=False)
        row = col.row(align=True)
        row.operator("tree_wind.show_wind", icon='OUTLINER_OB_FORCE_FIELD')
        label = "Show Stems" if s.structure == 'REEDS' else "Show Branches"
        row.operator("tree_wind.show_structure", text=label, icon='OUTLINER_OB_EMPTY')


def _mesh_poll(cls, context):
    return _mesh(context) is not None


class TREEWIND_PT_settings(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_parent_id = "TREEWIND_PT_main"
    bl_label = "Settings"
    bl_options = {'DEFAULT_CLOSED'}

    poll = classmethod(_mesh_poll)

    def draw(self, context):
        s = context.scene.tree_wind
        col = self.layout.column(align=True)
        ob = context.active_object
        reeds = s.structure == 'REEDS'
        link, _ = _mesh_info(ob.data, slot_roles(ob), ob.data.is_editmode, reeds, s.leaf_ao == 'CROWN_CENTER')
        channel_prop(col, s, "flutter_power", 'R')
        if link == "card_gap":
            channel_prop(col, s, "card_gap", 'R')
        channel_prop(col, s, "group_seed", 'G')
        if link == "phase_gap":
            channel_prop(col, s, "phase_gap", 'G')
        channel_prop(col, s, "bend_power", 'B')
        if not reeds:
            channel_prop(col, s, "rigid_leafless", 'B')
        channel_prop(col, s, "ao_distance", 'A')
        channel_prop(col, s, "ground_height", 'RA' if reeds else 'A')
        channel_prop(col, s, "leaf_ao", 'A')
        if s.leaf_ao == 'CROWN_CENTER':
            col.label(text="Crown Pivot Offset", icon=ICON['A'])
            axes = col.row(align=True)
            axes.use_property_decorate = False
            for i, axis in enumerate("XYZ"):
                axes.prop(context.active_object, "tree_wind_crown_offset", index=i, text=axis, translate=False)
        if s.leaf_ao != 'NONE':
            channel_prop(col, s, "leaf_ao_black", 'A', slider=True)


class TREEWIND_PT_structure(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_parent_id = "TREEWIND_PT_main"
    bl_label = "Tree Structure"
    bl_options = {'DEFAULT_CLOSED'}

    poll = classmethod(_mesh_poll)

    def draw(self, context):
        s = context.scene.tree_wind
        col = self.layout.column()
        col.row(align=True).prop(s, "structure", expand=True)
        if s.structure == 'REEDS':
            col.label(text="B starts at the object origin", icon='OBJECT_ORIGIN')
            return
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(s, "fork_ratio")
        col.prop(s, "fork_angle")
        col.prop(s, "min_branch")


class TREEWIND_PT_paint_defaults(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_parent_id = "TREEWIND_PT_main"
    bl_label = "Reset Settings"
    bl_options = {'HIDE_HEADER'}
    bl_order = 2

    poll = classmethod(_mesh_poll)

    def draw(self, context):
        self.layout.operator("tree_wind.reset_settings", icon='LOOP_BACK')


class TREEWIND_PT_wind_preview(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_parent_id = "TREEWIND_PT_main"
    bl_label = "Wind Preview"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 1

    poll = classmethod(_mesh_poll)

    def draw_header(self, context):
        self.layout.label(text="", icon='PLAY')

    def draw(self, context):
        layout = self.layout
        ob = _mesh(context)
        mod = wind_preview.modifier(ob)
        tree = wind_preview.tree_mode(ob, mod)
        layout.operator_menu_enum("tree_wind.wind_model", "model",
                                  text=wind_preview.NEW_MODEL if tree else wind_preview.OLD_MODEL,
                                  translate=False)
        playing = (context.screen is not None and context.screen.is_animation_playing
                   and mod is not None and mod.show_viewport)
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("tree_wind.wind_preview", text="Stop" if playing else "Play Wind",
                     icon='PAUSE' if playing else 'PLAY', depress=playing)
        pinned = wind_preview.pinned(ob, mod)
        row.operator("tree_wind.wind_pin", text="", icon='PINNED' if pinned else 'UNPINNED',
                     depress=pinned)
        if not wind_preview.usable(mod):
            hint = layout.column(align=True)
            hint.active = False
            hint.label(text="The tree moves only while playing")
            layout.operator("tree_wind.reset_wind_preview", icon='LOOP_BACK')
            return
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        if tree:
            for name, *_ in wind_preview.tree_animation.PARAMS:
                if name in {"Branches Speed", "Leaves Tiling", "Wind X"}:
                    col.separator()
                field = col.row(align=True) if name == "Object Height" else col
                wind_preview.draw_input(field, mod, "Tree " + name, text=name, translate=False)
                if name == "Object Height":
                    field.operator("tree_wind.auto_height", text="Auto")
        else:
            wind_preview.draw_input(col, mod, wind_preview.ADAPT_HEIGHT, text=iface_(wind_preview.ADAPT_HEIGHT))
            if wind_preview.get_input(mod, wind_preview.ADAPT_HEIGHT):
                wind_preview.draw_input(col, mod, wind_preview.REF_HEIGHT, text=iface_(wind_preview.REF_HEIGHT))
            col.separator()
            for name, *_ in wind_preview.PARAMS:
                if name in {"Branch Offset", "Leaves Offset"}:
                    col.separator()
                wind_preview.draw_input(col, mod, name, text=name, translate=False)
            col.separator()
            wind_preview.draw_input(col, mod, "Wind", text="Wind")
        layout.operator("tree_wind.reset_wind_preview", icon='LOOP_BACK')
        seconds = wind_preview.loop_seconds(mod)
        box = layout.box()
        if seconds is None:
            box.label(text="No short repeat at these speeds", icon='INFO')
        else:
            fps = context.scene.render.fps / context.scene.render.fps_base
            box.label(text=iface_("Repeats every {:.2f} s ({:d} frames)").format(
                seconds, round(seconds * fps)), icon='FILE_REFRESH', translate=False)
            box.operator("tree_wind.wind_loop_range", icon='PREVIEW_RANGE')
        note = layout.row()
        note.active = False
        note.label(text="Pinned for rendering" if pinned else "Stop before static export", icon='EXPORT')


class TREEWIND_PT_channels(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_label = "Manual Paint by Channel"

    poll = classmethod(_mesh_poll)

    def draw(self, context):
        layout = self.layout
        me = context.active_object.data
        iso = isolated(me)
        if iso:
            src, channel = iso
            layout.label(text=iface_("Painting {:s} of {:s}").format(channel, src),
                         icon=ICON.get(channel, 'BRUSH_DATA'), translate=False)
            s = context.scene.tree_wind
            brush_controls(layout, s)
            box = layout.box()
            row = box.row(align=True)
            running = ops_gradient.RUNNING["mode"]
            row.operator("tree_wind.gradient", text="Linear", icon='IPO_LINEAR',
                         depress=running == 'LINEAR').mode = 'LINEAR'
            row.operator("tree_wind.gradient", text="Radial", icon='SPHERECURVE',
                         depress=running == 'RADIAL').mode = 'RADIAL'
            box.prop(s, "gradient_radius")
            box.row().prop(s, "radial_shape", expand=True)
            row = layout.row(align=True)
            row.operator("tree_wind.randomize_parts", icon='MOD_NOISE')
            row.operator("tree_wind.levels", icon='SEQ_HISTOGRAM')
            layout.separator(factor=1.0)
            row = layout.row(align=True)
            row.scale_y = 1.3
            row.operator("tree_wind.channel_apply", text="Apply", icon='CHECKMARK', depress=True)
            cancel = row.row(align=True)
            cancel.alert = True
            cancel.operator("tree_wind.channel_cancel", icon='X')
        else:
            grid = layout.grid_flow(row_major=True, columns=4, even_columns=True, align=True)
            grid.scale_y = 1.3
            for ch in ('R', 'G', 'B', 'A'):
                grid.operator("tree_wind.channel_edit", text="", icon=ICON[ch]).channel = ch


class TREEWIND_PT_uv(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_label = "Paint by UV"

    poll = classmethod(_mesh_poll)

    def draw(self, context):
        uv_copy_controls(self.layout, context.scene.tree_wind, isolated(context.active_object.data))


# short lines: the sidebar is narrow and labels do not wrap
UV_HELP = (
    "1. Paint one copy",
    "   (Manual Paint by Channel)",
    "2. Select it: Edit Mode, or",
    "   Vertex Paint with face mask",
    "3. Copy to Same UV: every",
    "   face at the same UV points",
    "   gets its values",
    "UV Gradient: UV Editor >",
    "   Sidebar > Tree Wind",
)


class _UVHelp:
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_label = "How to Use"
    bl_options = {'DEFAULT_CLOSED'}

    poll = classmethod(_mesh_poll)

    def draw_header(self, context):
        self.layout.label(text="", icon='QUESTION')

    def draw(self, context):
        col = self.layout.column(align=True)
        col.active = False
        for line in self.lines:
            col.label(text=line)


class TREEWIND_PT_uv_help(_UVHelp, bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_parent_id = "TREEWIND_PT_uv"
    lines = UV_HELP


class TREEWIND_PT_uv_editor(bpy.types.Panel):
    bl_space_type = 'IMAGE_EDITOR'
    bl_region_type = 'UI'
    bl_category = "Tree Wind"
    bl_label = "Tree Wind"

    poll = classmethod(_mesh_poll)

    def draw_header(self, context):
        self.layout.label(text="", icon='OUTLINER_OB_FORCE_FIELD')

    def draw(self, context):
        layout = self.layout
        s = context.scene.tree_wind
        me = context.active_object.data
        iso = isolated(me)
        if iso:
            layout.label(text=iface_("Painting {:s} of {:s}").format(iso[1], iso[0]),
                         icon='BRUSH_DATA', translate=False)
        grid = layout.grid_flow(row_major=True, columns=4, even_columns=True, align=True)
        # while a channel is being painted the UV tools paint that channel
        grid.enabled = iso is None
        for ch in ('R', 'G', 'B', 'A'):
            grid.prop_enum(s, "gradient_channel", ch, text="", icon=ICON[ch])
        brush_controls(layout, s)
        running = ops_uv.UV_RUNNING["mode"]
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("tree_wind.uv_gradient", text="Linear", icon='IPO_LINEAR',
                     depress=running == 'LINEAR').mode = 'LINEAR'
        row.operator("tree_wind.uv_gradient", text="Radial", icon='SPHERECURVE',
                     depress=running == 'RADIAL').mode = 'RADIAL'
        row.operator("tree_wind.uv_brush", text="Brush", icon='BRUSH_DATA',
                     depress=running == 'BRUSH')
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(s, "gradient_power")
        col.prop(s, "gradient_scope")
        col.prop(s, "uv_brush_radius")
        col.prop(s, "uv_brush_hardness")
        row = layout.row(align=True)
        row.prop(s, "uv_preview", toggle=True, icon='HIDE_OFF' if s.uv_preview else 'HIDE_ON')
        sub = row.row(align=True)
        sub.active = s.uv_preview
        sub.prop(s, "uv_preview_opacity", text="", slider=True)
        layout.separator()
        uv_copy_controls(layout, s, iso)


UV_EDITOR_HELP = (
    "1. Edit Mode: select the leaves",
    "   (the UV editor shows them)",
    "2. Pick the channel and values",
    "3. Linear or Radial, then drag",
    "   across a card: stem to tip",
    "Card Under Cursor: that card",
    "   and every copy of it",
    "All Faces: all selected faces",
    "   at once (select a group)",
    "Esc / right click: cancel",
)


class TREEWIND_PT_uv_editor_help(_UVHelp, bpy.types.Panel):
    bl_space_type = 'IMAGE_EDITOR'
    bl_parent_id = "TREEWIND_PT_uv_editor"
    lines = UV_EDITOR_HELP


def set_category(name):
    """Move every panel to the sidebar tab with this name."""
    name = name.strip() or DEFAULT_CATEGORY
    if all(cls.bl_category == name for cls in CLASSES):
        return
    for cls in reversed(CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    for cls in CLASSES:
        cls.bl_category = name
        bpy.utils.register_class(cls)


CLASSES = (
    TREEWIND_PT_main,
    TREEWIND_PT_settings,
    TREEWIND_PT_structure,
    TREEWIND_PT_wind_preview,
    TREEWIND_PT_paint_defaults,
    TREEWIND_PT_channels,
    TREEWIND_PT_uv,
    TREEWIND_PT_uv_help,
    TREEWIND_PT_uv_editor,
    TREEWIND_PT_uv_editor_help,
)
