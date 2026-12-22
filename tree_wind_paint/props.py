# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene settings and the per-material role."""

import math

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty

from .analysis import DEFAULT_CARD_GAP, DEFAULT_PHASE_GAP
from .colors import ICON, preview, srgb_to_linear


# Set while an operator changes several channel toggles at once: the view
# is refreshed once afterwards instead of after every toggle.
BATCH = {"on": False}


def _show_picked(_self, context):
    if not BATCH["on"]:
        preview(context)


def _uv_preview_changed(_self, context):
    from . import uv_preview   # it imports this module
    uv_preview.redraw(context, rebuild=True)


def _uv_preview_redraw(_self, context):
    from . import uv_preview
    uv_preview.redraw(context)


def _redraw_pivot(_self, context):
    wm = getattr(context, "window_manager", None)
    for window in wm.windows if wm else ():
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()

# Enum values are saved in .blend files as numbers: every item has a fixed
# number that must never change, new items get new numbers.
ROLE_ITEMS = (
    ('AUTO', "Auto", "By the name (leaf, needle... are leaves; dead, dry... are bare "
                     "branches; bark, trunk, branch... are bark), otherwise by shape: small "
                     "loose islands are leaves", 0),
    ('BARK', "Bark", "Trunk and branches", 1),
    ('BARE', "Bare Branches", "Dead or leafless branches: no leaf hangs on them and they do "
                              "not bend", 4),
    ('LEAF', "Leaves", "Leaf cards", 2),
    ('SKIP', "Skip", "Leave these faces unpainted", 3),
)

# What leaves get in alpha (numbers fixed, see ROLE_ITEMS)
LEAF_AO_ITEMS = (
    ('BAKE', "Baked AO", "The baked ambient occlusion, as on the bark", 0),
    ('NONE', "None", "Alpha 1: no shading on leaves", 1),
    ('RED', "From Red", "The leaf's red channel (flutter: 0 at the stem, 1 at the tip), so "
                        "the leaf is darker toward the branch", 2),
    ('CROWN_DEPTH', "Crown Depth", "Darken leaves by their distance inside the foliage envelope", 3),
    ('CROWN_CENTER', "Crown Center", "Darken leaves toward the center of the foliage bounds", 4),
)


def _get_leaf_ao(settings):
    stored = settings.get("leaf_ao_store")
    if stored is not None:
        return stored
    if settings.is_property_set("ao_on_leaves"):
        return 0 if settings.ao_on_leaves else 1  # legacy Baked AO / None
    return 3  # Crown Depth


def _vertex_brush(settings, *, color=False):
    """Blend lives on the brush. Colors can also live in unified settings."""
    ts = settings.id_data.tool_settings
    vp = ts.vertex_paint if ts else None
    if vp is None:
        return None
    if color:
        ups = getattr(vp, "unified_paint_settings", None) or ts.unified_paint_settings
        # Newer Blender versions store the switch on each brush.
        owner = vp.brush if hasattr(vp.brush, "use_unified_color") else ups
        if vp.brush is None or owner.use_unified_color:
            return ups
    return vp.brush


_BLEND_TO_BRUSH = {0: 'MIX', 1: 'ADD', 2: 'MUL'}
_BRUSH_TO_BLEND = {v: k for k, v in _BLEND_TO_BRUSH.items()}


def _get_blend(settings):
    if "pending_blend" in settings:
        return settings["pending_blend"]
    brush = _vertex_brush(settings)
    if brush is not None and brush.blend in _BRUSH_TO_BLEND:
        return _BRUSH_TO_BLEND[brush.blend]
    return settings.get("gradient_blend_store", 0)


def _set_blend(settings, value):
    settings["gradient_blend_store"] = value
    brush = _vertex_brush(settings)
    if brush is None:
        settings["pending_blend"] = value
        return
    brush.blend = _BLEND_TO_BRUSH[value]
    settings.pop("pending_blend", None)


def brush_grey(attr, settings=None):
    """Brush colour in the channel's sRGB scale."""
    if settings is None:
        settings = bpy.context.scene.tree_wind
    key = "pending_" + attr
    if key in settings:
        return settings[key]
    target = _vertex_brush(settings, color=True)
    if target is None:
        return 0.0
    color = getattr(target, attr)
    if target.bl_rna.properties[attr].subtype == 'COLOR_GAMMA':  # Blender 4.5
        return sum(color) / 3.0
    # Match the exact sRGB curve used by color_srgb, including at mid-grey.
    total = 0.0
    for c in color:
        total += 12.92 * max(c, 0.0) if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return min(total / 3.0, 1.0)


def set_brush_grey(settings, attr, value):
    target = _vertex_brush(settings, color=True)
    key = "pending_" + attr
    if target is None:
        settings[key] = value
        return
    if target.bl_rna.properties[attr].subtype == 'COLOR':
        value = float(srgb_to_linear(value))
    setattr(target, attr, (value,) * 3)
    settings.pop(key, None)


@persistent
def _sync_brush(scene, _depsgraph):
    # Blender allocates VertexPaint lazily on the first switch into paint mode.
    if scene.tool_settings.vertex_paint is None:
        return
    settings = scene.tree_wind
    for attr in ("color", "secondary_color"):
        key = "pending_" + attr
        if key in settings:
            set_brush_grey(settings, attr, settings[key])
    if "pending_blend" in settings and _vertex_brush(settings) is not None:
        _set_blend(settings, settings["pending_blend"])


GRADIENT_CHANNEL_ITEMS = (
    ('R', "R", "Leaf flutter", ICON['R'], 0),
    ('G', "G", "Time offset", ICON['G'], 1),
    ('B', "B", "Branch bend", ICON['B'], 2),
    ('A', "A", "Ambient occlusion: every copy of a card gets the same value", ICON['A'], 3),
)

GRADIENT_BLEND_ITEMS = (
    ('REPLACE', "Replace", "The new value replaces the old one", 0),
    ('ADD', "Add", "The new value is added to the old one", 1),
    ('MULTIPLY', "Multiply", "The old value is multiplied by the new one", 2),
)

GRADIENT_SCOPE_ITEMS = (
    ('CARD', "Card Under Cursor", "Only the UV island the drag starts on, on every leaf that "
                                  "shares its UVs", 0),
    ('ALL', "All Faces", "Every face shown in the UV editor", 1),
)


def _structure_float(key, *, default, reeds, **kwargs):
    """Follow the scene's structure until the user sets a value."""
    def get(self):
        if key in self:
            return self[key]
        return reeds if self.structure == 'REEDS' else default

    def set_value(self, value):
        self[key] = value

    return FloatProperty(default=default, get=get, set=set_value, **kwargs)


class TreeWindSettings(bpy.types.PropertyGroup):
    structure: EnumProperty(
        name="Structure", default='TREE', options=set(), update=_redraw_pivot,
        description="Choose the Auto Paint mode for this scene",
        items=(('TREE', "Tree", "Trees, shrubs and grass cards", 0),
               ('REEDS', "Reeds", "Separate upright stems with leaves and seed heads. "
                "Bend increases along local Z from the object origin to the tallest stem tip", 1)))
    # The channel toggles also pick what the viewport shows (colors.preview).
    paint_r: BoolProperty(name="R", default=True, update=_show_picked,
                          description="Write and show the red channel (leaf flutter)")
    paint_g: BoolProperty(name="G", default=True, update=_show_picked,
                          description="Write and show the green channel (time offset)")
    paint_b: BoolProperty(name="B", default=True, update=_show_picked,
                          description="Write and show the blue channel (branch bend)")
    paint_a: BoolProperty(
        name="A", default=True, update=_show_picked,
        description="Write the alpha channel: ambient occlusion baked with Cycles, darker toward "
                    "the ground (the Crysis convention: A = AO)")
    ao_distance: FloatProperty(
        name="AO Range", default=0.26, min=0.001, max=1.0, subtype='FACTOR',
        description="How far occluders count, as a share of tree height")
    ground_height: _structure_float(
        "ground_height", name="Ground Gradient", default=0.10, reeds=0.30, min=0.0, max=1.0, subtype='FACTOR',
        description="Ground fade as a fraction of plant height. In Reeds, a leaf that dips below the object "
                    "origin has no flutter, even at zero fade. AO follows actual height and halves at the origin")
    # old on/off switch, kept so files that turned it off keep their choice
    ao_on_leaves: BoolProperty(
        name="AO on Leaves", default=True, options={'HIDDEN'},
        description="Write the shading into leaves too; off: leaves get alpha 1 (no shading)")
    leaf_ao: EnumProperty(
        name="Leaf AO", items=LEAF_AO_ITEMS, default='CROWN_DEPTH',
        get=_get_leaf_ao,
        set=lambda self, value: self.__setitem__("leaf_ao_store", value), update=_redraw_pivot,
        description="What the leaves get in the alpha channel")
    leaf_ao_black: _structure_float(
        "leaf_ao_black", name="Leaf AO Black Point", default=0.10, reeds=0.50, min=0.0, max=1.0, subtype='FACTOR',
        description="Lift black to this value and keep white at 1. In Reeds, Ground Gradient applies afterwards")

    # Grey values of the vertex paint brush colours, in the stored (sRGB)
    # scale: what lands in the channel. Not stored here, they read and
    # write Blender's own brush colours, so its X (swap) and Ctrl+X (fill)
    # keep working with them.
    brush_value: FloatProperty(
        name="Brush Value", min=0.0, max=1.0, subtype='FACTOR',
        get=lambda self: brush_grey("color", self),
        set=lambda self, value: set_brush_grey(self, "color", value),
        description="Value the brush paints into the channel (X swaps it with the second value)")
    brush_value_2: FloatProperty(
        name="Second Value", min=0.0, max=1.0, subtype='FACTOR',
        get=lambda self: brush_grey("secondary_color", self),
        set=lambda self, value: set_brush_grey(self, "secondary_color", value),
        description="The second brush value (X swaps the two)")

    bend_power: FloatProperty(
        name="Bend Curve", default=2.0, min=0.2, max=16.0,
        description="Steepness of the blue gradient: 1 is linear, "
                    "higher keeps the bend near the tips")
    rigid_leafless: BoolProperty(
        name="Leafless Branches Don't Bend", default=True,
        description="Branches with no leaves on them or on anything they carry get no blue "
                    "gradient: they keep the blue of the point they grow from (0 on the trunk)")
    group_seed: IntProperty(
        name="Phase Seed", default=0, min=0,
        description="Shuffles the green values")
    phase_gap: FloatProperty(
        name="Phase Link Distance", default=DEFAULT_PHASE_GAP, min=0.0, soft_max=0.1,
        precision=4, step=0.1,
        description="Shown only when faces use Leaves and none use Bark or Bare Branches. "
                    "On trees, leaves inherit G from their branch.\n"
                    "On foliage-only meshes, vertices within this distance share G (local Blender units). "
                    "Zero links only coincident vertices")
    flutter_power: _structure_float(
        "flutter_power", name="Flutter Curve", default=3.0, reeds=2.0, min=0.2, max=16.0,
        description="Steepness of the red gradient from the leaf stem to its tip")
    card_gap: FloatProperty(
        name="Card Link Distance", default=DEFAULT_CARD_GAP, min=0.0, soft_max=0.01,
        precision=4, step=0.01,
        description="Maximum gap from a card base to another card's edge in local mesh units. "
                    "Zero keeps direct contacts only. Linked cards inherit RGB at the joint.\n"
                    "Requires foliage and wood. Run Auto Paint to update")
    fork_ratio: FloatProperty(
        name="Fork Ratio", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
        description="The trunk ends at the first branch at least this long compared to "
                    "the rest of the trunk. Set to 0 to keep the trunk through the fork")
    fork_angle: FloatProperty(
        name="Fork Max Angle", default=math.radians(40.0), min=0.0, max=math.radians(90.0),
        subtype='ANGLE',
        description="Only a branch growing upward within this angle of vertical can split "
                    "the trunk; a long branch going sideways (pines, firs) is just a branch")
    min_branch: FloatProperty(
        name="Min Branch", default=0.01, min=0.0, max=0.2, subtype='FACTOR',
        description="Shorter tips (share of tree height) are bark bumps, not branches")

    uv_r: BoolProperty(name="R", default=True, description="Copy the red channel")
    uv_g: BoolProperty(name="G", default=False, description="Copy the green channel")
    uv_b: BoolProperty(name="B", default=False, description="Copy the blue channel")
    uv_a: BoolProperty(name="A", default=False, description="Copy the alpha channel")

    gradient_channel: EnumProperty(name="Channel", default='R', items=GRADIENT_CHANNEL_ITEMS)
    gradient_power: FloatProperty(
        name="Curve", default=1.0, min=0.2, max=16.0,
        description="1 is linear, higher keeps the gradient low until near its end")
    gradient_scope: EnumProperty(name="Scope", items=GRADIENT_SCOPE_ITEMS, default='CARD')

    # gradient tools in the 3D viewport (ops_gradient)
    # One blend for the brush and the gradients: it reads and writes the vertex
    # paint brush's own blend (Mix / Add / Multiply), which works on the stored
    # values just like the gradients do.
    gradient_blend: EnumProperty(
        name="Blend",
        items=GRADIENT_BLEND_ITEMS,
        get=_get_blend, set=_set_blend,
        description="How the brush and the gradients combine with the channel "
                    "(the same as the brush blend in the header)")
    radial_shape: EnumProperty(
        name="Shape", default='CIRCLE',
        items=(('CIRCLE', "Circle", "A circle on the screen: everything inside it as seen", 0),
               ('SPHERE', "Sphere", "A sphere in 3D around the point on the surface where the "
                                    "drag starts", 1)))
    uv_brush_radius: IntProperty(
        name="Brush Radius", default=30, min=2, max=500, subtype='PIXEL',
        description="Radius of the UV brush on the screen ([ and ] while painting)")
    uv_brush_hardness: FloatProperty(
        name="Hardness", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
        description="Share of the brush radius painted at full strength; it fades out beyond")
    uv_preview: BoolProperty(
        name="Color Preview", default=False, update=_uv_preview_changed,
        description="Show in the UV editor the faces the UV tools paint, filled with the picked "
                    "channel as a grey. Copies of a card that lie on top of each other are "
                    "drawn once")
    uv_preview_opacity: FloatProperty(
        name="Opacity", default=1.0, min=0.1, max=1.0, subtype='FACTOR', update=_uv_preview_redraw,
        description="Opacity of the color preview: lower it to see the texture through")
    gradient_radius: FloatProperty(
        name="Cylinder Radius", default=0.3, min=0.0001, soft_max=10.0, subtype='DISTANCE',
        description="Radius of the cylinder the linear gradient paints in "
                    "(mouse wheel while dragging)")

    def paint_params(self):
        from .analysis import PaintParams
        p = PaintParams()
        for name in ("bend_power", "rigid_leafless", "group_seed", "flutter_power", "ground_height"):
            setattr(p, name, getattr(self, name))
        return p

    def channels(self):
        return [c for c, on in (('R', self.paint_r), ('G', self.paint_g), ('B', self.paint_b)) if on]

    def uv_channels(self):
        return [c for c, on in (('R', self.uv_r), ('G', self.uv_g), ('B', self.uv_b),
                                ('A', self.uv_a)) if on]


CLASSES = (TreeWindSettings,)


def migrate_structure(*, saving=False):
    # Older files store the Reeds enum (1) on individual objects. Never
    # override an explicit scene choice, including Tree after Reset Settings.
    for scene in bpy.data.scenes:
        if not scene.is_editable or scene.tree_wind.is_property_set("structure"):
            continue
        for ob in scene.objects:
            data = ob.bl_system_properties_get() if hasattr(ob, "bl_system_properties_get") else ob
            if data is not None and data.get("tree_wind_structure") == 1:
                # On load this is a legacy scene. At save time an old object
                # may have just been appended to an untouched Tree scene.
                scene.tree_wind.structure = 'TREE' if saving else 'REEDS'
                break


@persistent
def _save_structure(*_args):
    migrate_structure(saving=True)


def register():
    bpy.types.Scene.tree_wind = PointerProperty(type=TreeWindSettings)
    # Enabling the extension in an already open file uses a restricted context.
    bpy.app.timers.register(migrate_structure)
    bpy.app.handlers.save_pre.append(_save_structure)
    bpy.types.Object.tree_wind_crown_offset = FloatVectorProperty(
        name="Crown Pivot Offset", size=3, subtype='TRANSLATION', unit='LENGTH',
        default=(0, 0, 0), precision=3, update=_redraw_pivot,
        description="Move this object's AO pivot from the automatic foliage center along its local axes. "
                    "Use Auto Paint to apply the shading")
    bpy.app.handlers.depsgraph_update_post.append(_sync_brush)
    bpy.types.Material.tree_wind_role = EnumProperty(
        name="Wind Role", items=ROLE_ITEMS, default='AUTO',
        description="What these faces are for wind painting")


def unregister():
    bpy.app.handlers.save_pre.remove(_save_structure)
    bpy.app.handlers.depsgraph_update_post.remove(_sync_brush)
    del bpy.types.Material.tree_wind_role
    if bpy.app.timers.is_registered(migrate_structure):
        bpy.app.timers.unregister(migrate_structure)
    del bpy.types.Object.tree_wind_crown_offset
    del bpy.types.Scene.tree_wind
