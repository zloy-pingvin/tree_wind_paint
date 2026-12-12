# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto paint: wind colours computed from the tree's structure."""

import time

import bpy
import numpy as np

from . import analysis, bake_ao, crown_ao
from .colors import (BRANCHES_ATTR, object_mode, isolated, preview, read_corners, remember_wind_attribute,
                     set_active, show_colors, wind_attribute, write_channels)
from .translations import iface_

# Structure analysis is the slow part; repainting with other curve settings
# reuses it while the mesh, the material roles and the structure settings
# stay the same.
_cache = {}


def slot_roles(ob):
    roles, names = [], []
    for slot in ob.material_slots:
        mat = slot.material
        roles.append(mat.tree_wind_role if mat else 'AUTO')
        names.append(mat.name if mat else "")
    return roles, names


def tree_for(ob, md, settings):
    roles, names = slot_roles(ob)
    resolved = analysis.resolve_roles(md, roles, names)
    face_role = analysis.face_roles(md, resolved)
    key = (ob.data.as_pointer(), md.checksum(), tuple(resolved),
           settings.fork_ratio, settings.min_branch, settings.fork_angle,
           settings.phase_gap if not np.isin(face_role, analysis.WOOD).any() else None)
    tree = _cache.get(ob.name)
    if tree is None or tree[0] != key:
        tree = (key, analysis.analyze(md, face_role, settings.fork_ratio, settings.min_branch,
                                      settings.fork_angle, phase_gap=settings.phase_gap))
        _cache.clear()
        _cache[ob.name] = tree
    return tree[1], face_role, resolved


def _alpha_values(context, ob, md, tree, face_role, settings, attr_name):
    mode = settings.leaf_ao
    leaf_faces = face_role == analysis.LEAF
    leaf = leaf_faces[md.loop_poly]
    if tree.root is not None or mode == 'BAKE':
        ao = bake_ao.ambient_occlusion(context, ob, md, tree.height, settings.ao_distance,
                                       tree, face_role, leaves=mode == 'BAKE')
        alpha = ao * bake_ao.ground_gradient(md, settings.ground_height, tree.zmin, tree.height)
    else:
        # On foliage alone, all non-baked modes can paint alpha without Cycles.
        alpha = np.ones(md.nl)
    if mode == 'NONE':
        alpha[leaf] = 1.0
    elif mode == 'RED':
        # The bake may have recreated colour layers. Read the current painted red by name.
        alpha[leaf] = read_corners(ob.data, ob.data.color_attributes[attr_name])[leaf, 0] if attr_name else 0.0
    elif mode in {'CROWN_DEPTH', 'CROWN_CENTER'}:
        alpha[leaf] = crown_ao.leaf_values(md, leaf_faces, mode, ob.tree_wind_crown_offset)
    if mode != 'NONE' and settings.leaf_ao_black:
        black = settings.leaf_ao_black
        alpha[leaf] = black + (1.0 - black) * alpha[leaf]
    return alpha


class TREEWIND_OT_reset_settings(bpy.types.Operator):
    bl_idname = "tree_wind.reset_settings"
    bl_label = "Reset Settings"
    bl_description = ("Restore the Auto Paint and Tree Structure defaults for this scene. "
                      "Use Auto Paint to apply them to a mesh")
    bl_options = {'UNDO'}

    def execute(self, context):
        settings = context.scene.tree_wind
        for name in ("flutter_power", "group_seed", "phase_gap", "bend_power", "rigid_leafless",
                     "ao_distance", "ground_height", "leaf_ao", "leaf_ao_black",
                     "fork_ratio", "fork_angle", "min_branch"):
            setattr(settings, name, settings.bl_rna.properties[name].default)
        ob = context.active_object
        if ob and ob.type == 'MESH' and ob.is_editable:
            ob.property_unset("tree_wind_crown_offset")
        return {'FINISHED'}


class TREEWIND_OT_auto_paint(bpy.types.Operator):
    bl_idname = "tree_wind.auto_paint"
    bl_label = "Auto Paint"
    bl_description = ("Paint wind colours from the tree's structure: B bends branches toward "
                      "their tips, G gives each big branch its own time offset, R makes leaf "
                      "tips flutter")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH'

    def execute(self, context):
        ob = context.active_object
        settings = context.scene.tree_wind
        channels = settings.channels()
        if not channels and not settings.paint_a:
            self.report({'WARNING'}, iface_("No channels selected"))
            return {'CANCELLED'}
        if isolated(ob.data):
            self.report({'ERROR'}, iface_("Apply or cancel the channel being painted first"))
            return {'CANCELLED'}
        t0 = time.perf_counter()
        ao_error = None
        with object_mode(ob):
            me = ob.data
            md = analysis.MeshData(me)
            try:
                tree, face_role, _roles = tree_for(ob, md, settings)
            except analysis.TreeError as ex:
                self.report({'ERROR'}, iface_(str(ex)))
                return {'CANCELLED'}
            attr = wind_attribute(me, create=bool(channels))
            name = attr.name if attr is not None else None
            if channels:
                rgb, mask = analysis.compute_colors(
                    tree, md, face_role, settings.paint_params(), analysis.read_uv(me))
                write_channels(me, attr, rgb, channels, mask)
            else:
                mask = face_role[md.loop_poly] != analysis.SKIP
            if settings.paint_a:
                try:
                    alpha = _alpha_values(context, ob, md, tree, face_role, settings, name)
                except RuntimeError as ex:
                    if not channels:
                        self.report({'WARNING'}, iface_("AO bake failed: {:s}").format(str(ex)))
                        return {'CANCELLED'}
                    # R G B are written already: finish, so the change stays one undo step
                    ao_error = str(ex)
                else:
                    attr = wind_attribute(me, create=True)
                    name = attr.name
                    write_channels(me, attr, alpha, ['A'], mask)
                    channels = channels + ['A']
            set_active(me, name)
        show_colors(context)
        preview(context)
        info = analysis.summary(tree)
        self.report({'INFO'}, iface_("Painted {:s}: {:d} branches ({:d} limbs), {:d} leaves, {:.2f} s").format(
            "".join(channels), info["chains"], info["limbs"], info["leaves"],
            time.perf_counter() - t0))
        if ao_error is not None:
            self.report({'WARNING'}, iface_("AO bake failed: {:s}").format(ao_error))
        return {'FINISHED'}


class TREEWIND_OT_show_structure(bpy.types.Operator):
    bl_idname = "tree_wind.show_structure"
    bl_label = "Show Branches"
    bl_description = ("Paint each found branch and the leaves hanging on it in its own colour "
                      "into a separate attribute, to check how the tree was understood")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == 'MESH' and isolated(ob.data) is None

    def execute(self, context):
        ob = context.active_object
        settings = context.scene.tree_wind
        if isolated(ob.data):
            # it would make its helper active and the brush would paint there
            self.report({'ERROR'}, iface_("Apply or cancel the channel being painted first"))
            return {'CANCELLED'}
        with object_mode(ob):
            me = ob.data
            md = analysis.MeshData(me)
            try:
                tree, face_role, _roles = tree_for(ob, md, settings)
            except analysis.TreeError as ex:
                self.report({'ERROR'}, iface_(str(ex)))
                return {'CANCELLED'}
            loop_role = face_role[md.loop_poly]
            rng = np.random.default_rng(7)
            if tree.root is None:
                lc = np.where(loop_role == analysis.LEAF, tree.leaf_island[md.loop_vert], -1)
                pal = rng.uniform(0.15, 1.0, (tree.leaf_count, 3))[tree.phase_group]
            else:
                leaves = np.flatnonzero(tree.leaf_island >= 0)
                leaf_chain = np.full(md.nv, -1, np.int64)
                leaf_chain[leaves] = tree.chain[tree.leaf_host[tree.leaf_island[leaves]]]
                lc = np.where(loop_role == analysis.LEAF, leaf_chain[md.loop_vert], tree.chain[md.loop_vert])
                pal = rng.uniform(0.15, 1.0, (len(tree.level), 3))
                pal[tree.root] = (0.35, 0.2, 0.1)
            rgba = np.ones((md.nl, 4), np.float32)
            ok = lc >= 0
            rgba[ok, :3] = pal[lc[ok]]
            rgba[~ok, :3] = 0.0
            remember_wind_attribute(me)  # before the helper turns active
            attrs = me.color_attributes
            attr = attrs.get(BRANCHES_ATTR) or attrs.new(BRANCHES_ATTR, 'BYTE_COLOR', 'CORNER')
            attr.data.foreach_set("color_srgb", rgba.ravel())
            me.update()
            set_active(me, BRANCHES_ATTR)
        show_colors(context)
        if tree.root is None:
            groups = len(np.unique(tree.phase_group))
            self.report({'INFO'}, iface_("{:d} foliage islands in {:d} phase groups").format(
                tree.leaf_count, groups))
            return {'FINISHED'}
        info = analysis.summary(tree)
        self.report({'INFO'}, iface_("{:d} branches ({:d} limbs, {:d} levels), {:d} leaves; "
                              "shown in attribute TWP_Branches").format(
                                  info["chains"], info["limbs"], info["levels"], info["leaves"]))
        return {'FINISHED'}


CLASSES = (TREEWIND_OT_auto_paint, TREEWIND_OT_show_structure, TREEWIND_OT_reset_settings)
