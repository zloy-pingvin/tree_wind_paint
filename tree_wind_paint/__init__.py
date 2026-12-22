# SPDX-License-Identifier: GPL-3.0-or-later
"""
Tree Wind Paint: vertex colours for engine wind animation of trees.

Channels: B bends branches (0 at a branch base, 1 at its tip), G is a time
offset shared by a big branch and everything on it, R makes leaves flutter
(0 at the stem, 1 at the tip). Auto Paint computes them from the mesh;
Manual Paint by Channel and the UV tools correct them by hand.

Metadata lives in blender_manifest.toml; extensions carry no bl_info.
"""

import bpy

from bpy.app.handlers import persistent

from . import (ops_autopaint, ops_channel, ops_gradient, ops_uv, ops_uv_brush, preferences, props,
               translations, ui, uv_preview, wind_preview)

CLASSES = (props.CLASSES + ops_autopaint.CLASSES + ops_channel.CLASSES + ops_gradient.CLASSES
           + ops_uv.CLASSES + ops_uv_brush.CLASSES + wind_preview.CLASSES + ui.CLASSES + preferences.CLASSES)


# X swaps the two brush values and Ctrl+X fills, as in Vertex Paint. The UV
# editor has nothing on these keys (only Texture Paint uses them).
_keymaps = []


def _register_keymaps():
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:  # background mode
        return
    km = kc.keymaps.new(name="UV Editor", space_type='EMPTY')
    _keymaps.append((km, km.keymap_items.new("tree_wind.swap_values", 'X', 'PRESS')))
    _keymaps.append((km, km.keymap_items.new("tree_wind.uv_fill", 'X', 'PRESS', ctrl=True)))
    km = kc.keymaps.new(name="Vertex Paint", space_type='EMPTY')
    _keymaps.append((km, km.keymap_items.new("tree_wind.sample_value", 'LEFTMOUSE', 'PRESS', alt=True)))


@persistent
def _on_load(*_args):
    # a tool that was running in the file before: Blender ends the tool, its
    # drawing would stay
    ops_gradient.stop_all()
    ops_uv.stop_all()
    ui.reset_mesh_cache()
    props.migrate_structure()


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    props.register()
    ui.register_pivot()
    translations.register()
    _register_keymaps()
    wind_preview.register()
    uv_preview.register()
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    if ui.mesh_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(ui.mesh_update)
    for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if ui.reset_mesh_cache not in handlers:
            handlers.append(ui.reset_mesh_cache)
    preferences.apply_saved_category()


def unregister():
    # running gradient tools: their drawing would outlive the add-on
    ops_gradient.stop_all()
    ops_uv.stop_all()
    uv_preview.unregister()
    ui.unregister_pivot()
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if ui.mesh_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(ui.mesh_update)
    for handlers in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if ui.reset_mesh_cache in handlers:
            handlers.remove(ui.reset_mesh_cache)
    ui.reset_mesh_cache()
    try:
        wind_preview.unregister()
    except AttributeError:
        pass   # bpy.data not reachable in this context: nothing to clean
    for km, kmi in _keymaps:
        km.keymap_items.remove(kmi)
    _keymaps.clear()
    translations.unregister()
    props.unregister()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
