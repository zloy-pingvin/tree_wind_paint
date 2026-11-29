# SPDX-License-Identifier: GPL-3.0-or-later
"""
Wind Preview: the tree moves in the viewport as UNIGINE moves it.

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
linear value, so the colour goes back to sRGB first. Positions are the
mesh's own (object space), as in the shader. The object's rotation and
scale are left out of the stem's z term and the wind (approximate there).
"""

import bpy
from bpy.app.handlers import persistent

from .colors import isolated, wind_attribute
from .translations import iface_

GROUP = "TWP Wind Preview"
MODIFIER = "TWP_WindPreview"
MODIFIER_UID = "twp_wind_preview_modifier_uid"
GROUP_VERSION = 4   # bump when the node tree below changes: old groups get rebuilt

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

    def math(self, op, a, b=0.0, c=0.0):
        n = self.node("ShaderNodeMath", operation=op)
        self.feed(n.inputs[0], a)
        self.feed(n.inputs[1], b)
        if len(n.inputs) > 2:
            self.feed(n.inputs[2], c)
        return n.outputs[0]

    def add(self, *terms):
        out = terms[0]
        for t in terms[1:]:
            out = self.math('ADD', out, t)
        return out

    def mul(self, *terms):
        out = terms[0]
        for t in terms[1:]:
            out = self.math('MULTIPLY', out, t)
        return out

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
    sep_p = b.node("ShaderNodeSeparateXYZ")
    b.feed(sep_p.inputs[0], pos)
    x, y, z = sep_p.outputs[0], sep_p.outputs[1], sep_p.outputs[2]
    t = b.node("GeometryNodeInputSceneTime").outputs["Seconds"]

    selfob = b.node("GeometryNodeSelfObject")
    info = b.node("GeometryNodeObjectInfo")
    b.feed(info.inputs["Object"], selfob.outputs[0])
    sep_o = b.node("ShaderNodeSeparateXYZ")
    b.feed(sep_o.inputs[0], info.outputs["Location"])

    # stem
    scale = b.math('MAXIMUM', b.mul(z, p["Stem Offset"]), 0.0)
    s2 = b.mul(scale, scale)
    angle = b.math('MULTIPLY_ADD', b.add(sep_o.outputs[0], sep_o.outputs[1]), p["Stem Noise"],
                   b.mul(p["Stem Speed"], t))
    a03, a09 = b.mul(angle, 0.3), b.mul(angle, 0.9)
    sx = b.mul(b.math('SINE', a09), b.math('COSINE', a03), s2)
    sy = b.mul(b.math('COSINE', a09), b.math('SINE', a03), s2)
    # dot(offset, centre - vertex): the centre is the origin of the mesh's own space
    sz = b.mul(b.add(b.mul(sx, x), b.mul(sy, y)), -1.0, p["Stem Radius"])
    stem = b.combine(sx, sy, sz)
    wind_off = b.node("ShaderNodeVectorMath", operation='SCALE')
    b.feed(wind_off.inputs[0], gin.outputs["Wind"])
    b.feed(wind_off.inputs["Scale"], s2)

    # branch and leaves, delayed per branch by G; the material's sliders reach
    # the shader scaled (Material::set_shader_animation_parameters)
    delay = b.mul(g, 100.0)
    t_branch = b.math('MULTIPLY_ADD', b.mul(p["Branch Speed"], BRANCH_SPEED), t, delay)
    amp_branch = b.mul(bl, p["Branch Offset"], BRANCH_OFFSET)
    branch = b.combine(*(b.mul(amp_branch, b.noise(t_branch, v)) for v in NOISE))
    t_leaf = b.add(b.mul(p["Leaves Speed"], LEAF_SPEED, t),
                   b.mul(p["Leaves Noise"], LEAF_NOISE, b.add(x, y, z)), delay)
    amp_leaf = b.mul(r, p["Leaves Offset"], LEAF_OFFSET)
    leaves = b.combine(*(b.mul(amp_leaf, b.noise(t_leaf, v)) for v in NOISE))

    total = stem
    for part in (wind_off.outputs[0], branch, leaves):
        n = b.node("ShaderNodeVectorMath", operation='ADD')
        b.feed(n.inputs[0], total)
        b.feed(n.inputs[1], part)
        total = n.outputs[0]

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
    _build(tree)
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

def _socket_struct(mod, name):
    props = getattr(mod, "properties", None)
    inputs = getattr(props, "inputs", None) if props is not None else None
    if inputs is None:
        return None
    return getattr(inputs, input_ids(mod)[name], None)


def get_input(mod, name):
    sock = _socket_struct(mod, name)
    if sock is not None:
        return sock.value
    return mod[input_ids(mod)[name]]


def set_input(ob, mod, name, value):
    sock = _socket_struct(mod, name)
    if sock is not None:
        sock.value = value
    else:
        mod[input_ids(mod)[name]] = value
    # an ID property set from Python does not update the evaluated copy by itself
    ob.update_tag()


def draw_input(layout, mod, name, **kw):
    sock = _socket_struct(mod, name)
    if sock is not None:
        layout.prop(sock, "value", **kw)
    else:
        layout.prop(mod, '["%s"]' % input_ids(mod)[name], **kw)


def suspended(ob):
    """Context manager: the preview off while the real geometry is needed
    (the AO bake, its cache key)."""
    return _Suspend(modifier(ob))


class _Suspend:
    def __init__(self, mod):
        self.mod = mod

    def __enter__(self):
        if self.mod is not None:
            self.saved = (self.mod.show_viewport, self.mod.show_render)
            self.mod.show_viewport = self.mod.show_render = False
        return self

    def __exit__(self, *exc):
        if self.mod is not None:
            self.mod.show_viewport, self.mod.show_render = self.saved
        return False


VALUES_KEY = "twp_wind_preview_2"   # changed sliders, kept on the object (v2: only the ones off the defaults)
SLIDERS = [name for name, *_rest in PARAMS] + ["Wind"]


def _start(ob, attr_name):
    mod = ob.modifiers.new(MODIFIER, 'NODES')
    mod.node_group = node_group()
    ob[MODIFIER_UID] = mod.persistent_uid
    mod.show_viewport = False   # sync() turns it on while the timeline plays
    mod.show_in_editmode = False
    mod.show_on_cage = False
    set_input(ob, mod, "Attribute", attr_name)
    stored = ob.get(VALUES_KEY)
    if stored is not None:
        for name in SLIDERS:
            if name in stored:
                value = stored[name]
                set_input(ob, mod, name, tuple(value) if name == "Wind" else float(value))
    return mod


def _remove(ob):
    """Keep the sliders on the object and take the modifier off."""
    mod = modifier(ob)
    if mod is None:
        return
    if usable(mod):   # else there are no sliders to read: the values kept before stay
        # only what differs from the defaults: new defaults then reach old trees
        defaults = {name: default for name, default, *_rest in PARAMS}
        values = {}
        for name in SLIDERS:
            value = get_input(mod, name)
            if name == "Wind":
                if any(abs(v) > 1e-6 for v in value):
                    values[name] = list(value)
            elif abs(float(value) - defaults[name]) > 1e-6:
                values[name] = float(value)
        ob[VALUES_KEY] = values
    ob.modifiers.remove(mod)
    if MODIFIER_UID in ob:
        del ob[MODIFIER_UID]


def _previews():
    """(object, modifier) of every tree with a wind preview."""
    for ob in bpy.data.objects:
        if ob.type == 'MESH':
            mod = modifier(ob)
            if mod is not None:
                yield ob, mod


# The preview modifier stays on the tree. show_render is the user's on/off
# for that tree; show_viewport follows playback: the tree moves only while
# the timeline plays. Exporters (FBX, glTF) take the geometry as the viewport
# shows it, so a stopped timeline always exports the tree at rest.

def _may_move(ob):
    # not while painting: the brush works on the mesh at rest
    return ob.mode == 'OBJECT' and isolated(ob.data) is None


def is_playing():
    wm = bpy.context.window_manager
    return any(w.screen.is_animation_playing for w in wm.windows) if wm else False


def sync(playing):
    for ob, mod in _previews():
        on = playing and mod.show_render and _may_move(ob)
        if mod.show_viewport != on:
            mod.show_viewport = on


def rest(ob):
    """Show this tree at rest now (a channel is about to be painted)."""
    mod = modifier(ob)
    if mod is not None and mod.show_viewport:
        mod.show_viewport = False


@persistent
def _on_play(*_args):
    sync(True)


@persistent
def _on_stop(*_args):
    sync(False)


@persistent
def _on_load(*_args):
    # a file saved during playback: at rest until the next play
    sync(False)
    _watch_modes()   # a new file drops the subscriptions


@persistent
def _on_undo(*_args):
    # an undo step brings back the modifier as it was then, moving or not
    sync(is_playing())


def _on_mode():
    # into a paint mode while playing: at rest; back to Object Mode: moving again
    sync(is_playing())


_OWNER = object()


def _watch_modes():
    bpy.msgbus.clear_by_owner(_OWNER)
    bpy.msgbus.subscribe_rna(key=(bpy.types.Object, "mode"), owner=_OWNER, args=(), notify=_on_mode)


_HANDLERS = ((bpy.app.handlers.animation_playback_pre, _on_play),
             (bpy.app.handlers.animation_playback_post, _on_stop),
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
    # without the add-on nothing would switch it off: the trees stay at rest
    for _ob, mod in _previews():
        mod.show_viewport = False
        mod.show_render = False


def loop_seconds(mod):
    """Seconds after which the motion repeats exactly, or None (none short).

    Every term is a sine: the stem's at 0.6 and 1.2 x Stem Speed, the
    branches' at 2 x Branch Speed x (1.14, 0.83, 0.88, 1.20, 0.9, 0.96),
    the leaves' at 8 x Leaves Speed x the same. They all repeat after
    2 pi x lcm(5 / (3 Stem Speed), 50 / Branch Speed, 12.5 / Leaves Speed).
    """
    from fractions import Fraction
    from math import gcd, isclose, lcm, pi
    periods = []
    for name, base in (("Stem Speed", Fraction(5, 3)), ("Branch Speed", Fraction(50)),
                       ("Leaves Speed", Fraction(25, 2))):
        value = float(get_input(mod, name))
        if value == 0:
            continue
        # Recover normal decimal slider inputs from their Blender float32.
        # An arbitrary nearby rational (especially zero) is a different motion.
        speed = Fraction(value).limit_denominator(10000)
        if not isclose(float(speed), value, rel_tol=2**-24, abs_tol=0.):
            return None
        periods.append(base / speed)
    if not periods:
        return None
    num = 1
    den = 0
    for p in periods:
        num = lcm(num, p.numerator)
        den = gcd(den, p.denominator)
    seconds = 2 * pi * num / den
    return seconds if seconds <= MAX_LOOP else None


MAX_LOOP = 3600.0   # a longer repeat is no use for a looping clip


class TREEWIND_OT_wind_preview(bpy.types.Operator):
    """Play / stop the wind: puts the preview modifier on the tree the first
    time. From a script it only adds or turns on the modifier."""
    bl_idname = "tree_wind.wind_preview"
    bl_label = "Wind Preview"
    bl_description = ("Play the tree's wind in the viewport as UNIGINE moves it, from its wind "
                      "colours; press again to stop. The tree moves only while the timeline "
                      "plays, so exports always get it at rest")
    bl_options = set()

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH'

    def _ensure(self, ob):
        mod = modifier(ob)
        attr = wind_attribute(ob.data)
        name = attr.name if attr is not None else None
        if mod is None:
            if name is None:
                self.report({'WARNING'}, iface_("No wind colours yet: run Auto Paint"))
                return None
            mod = _start(ob, name)
        else:
            # the modifier stays on the tree for long: bring it up to date
            if not usable(mod):
                old_inputs = input_ids(mod)
                saved = {key: tuple(get_input(mod, key)) if key == "Wind" else get_input(mod, key)
                         for key in SLIDERS if key in old_inputs}
                mod.node_group = node_group()
                for key, value in saved.items():
                    set_input(ob, mod, key, value)
            ob[MODIFIER_UID] = mod.persistent_uid
            if name is not None and get_input(mod, "Attribute") != name:
                set_input(ob, mod, "Attribute", name)   # the wind colours were renamed
        mod.show_render = True   # Play on a tree means wind on that tree
        return mod

    def invoke(self, context, event):
        ob = context.active_object
        screen = context.screen
        if screen is not None and screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
            return {'FINISHED'}
        if isolated(ob.data) is not None:
            self.report({'WARNING'}, iface_("Apply or cancel the channel being painted first"))
            return {'CANCELLED'}
        had = modifier(ob) is not None
        if self._ensure(ob) is None:
            return {'CANCELLED'}
        mode = ob.mode
        if mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if not had or mode != 'OBJECT':
            # its own undo step: Ctrl+Z takes back this and not the edit before it
            bpy.ops.ed.undo_push(message=iface_("Wind Preview"))
        bpy.ops.screen.animation_play()
        return {'FINISHED'}

    def execute(self, context):
        if self._ensure(context.active_object) is None:
            return {'CANCELLED'}
        sync(is_playing())
        return {'FINISHED'}


class TREEWIND_OT_wind_toggle(bpy.types.Operator):
    bl_idname = "tree_wind.wind_toggle"
    bl_label = "Wind on This Tree"
    bl_description = "Whether this tree moves with the wind while the timeline plays, and in renders"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return modifier(context.active_object) is not None

    def execute(self, context):
        mod = modifier(context.active_object)
        mod.show_render = not mod.show_render
        sync(is_playing())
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
        if mod is not None:
            for name, default, *_ in PARAMS:
                set_input(ob, mod, name, default)
            set_input(ob, mod, "Wind", (0.0, 0.0, 0.0))
        if VALUES_KEY in ob:
            del ob[VALUES_KEY]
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
        _remove(context.active_object)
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


CLASSES = (TREEWIND_OT_wind_preview, TREEWIND_OT_wind_toggle, TREEWIND_OT_wind_preview_remove,
           TREEWIND_OT_wind_loop_range, TREEWIND_OT_reset_wind_preview)
