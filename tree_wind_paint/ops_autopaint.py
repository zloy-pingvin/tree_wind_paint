# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto paint: wind colours computed from the tree's structure."""

import time

import bpy
import numpy as np

from . import analysis, bake_ao, crown_ao
from .colors import (BRANCHES_ATTR, object_mode, isolated, preview, read_corners,
                     set_active, show_colors, wind_attribute, write_channels)
from .translations import iface_

# Structure analysis is the slow part; repainting with other curve settings
# reuses it while the mesh, the material roles and the structure settings
# stay the same.
_cache = {}


def slot_roles(ob, *, for_uv=False):
    roles, names = [], []
    # A reed atlas can contain both stems and blades. Its name and face
    # counts cannot decide which UVs are paintable. Keep explicit overrides.
    mixed = for_uv and ob.tree_wind_structure == 'REEDS'
    for slot in ob.material_slots:
        mat = slot.material
        role = mat.tree_wind_role if mat else 'AUTO'
        roles.append('LEAF' if mixed and role == 'AUTO' else role)
        names.append(mat.name if mat else "")
    if mixed and not roles:
        return ('LEAF',), ("",)
    return tuple(roles), tuple(names)


def tree_for(ob, md, settings):
    roles, names = slot_roles(ob)
    reeds = ob.tree_wind_structure == 'REEDS'
    uv = reed_roles = None
    params = {}
    if reeds:
        # A single material can cover every part. Only explicit roles override shape.
        resolved = [analysis.ROLE_IDS.get(r, -1) for r in roles] or [-1]
        reed_roles = analysis.face_roles(md, resolved)
        face_role = np.where(reed_roles == analysis.SKIP, analysis.SKIP, analysis.LEAF)
    else:
        resolved = analysis.resolve_roles(md, roles, names)
        face_role = analysis.face_roles(md, resolved)
        if np.isin(face_role, analysis.WOOD).any():
            params.update(fork_ratio=settings.fork_ratio, min_branch=settings.min_branch,
                          fork_angle=settings.fork_angle)
            if analysis.LEAF in face_role:
                uv = analysis.read_uv(ob.data)
                params["card_gap"] = settings.card_gap
        else:
            params["phase_gap"] = settings.phase_gap
    key = (ob.data.as_pointer(), md.checksum(uv), reeds, tuple(resolved), tuple(params.items()))
    if key not in _cache:
        tree = analysis.analyze(md, face_role, uv=uv, reed_roles=reed_roles, **params)
        _cache.clear()
        _cache[key] = tree
    return _cache[key], face_role, uv


def _alpha_values(context, ob, md, tree, face_role, settings, attr_name):
    mode = settings.leaf_ao
    leaf_faces = face_role == analysis.LEAF
    leaf = leaf_faces[md.loop_poly]
    if tree.root is not None or mode == 'BAKE':
        ao = bake_ao.ambient_occlusion(context, ob, md, tree.height, settings.ao_distance,
                                       tree, face_role, leaves=mode == 'BAKE')
        if tree.reed_height is None:
            alpha = ao * bake_ao.ground_gradient(md, settings.ground_height, tree.zmin, tree.height)
        else:
            alpha = ao.copy()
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
    # Reed AO is generated on all parts, including the buried stems. Fade
    # the final alpha once, after the crown mode and leaf black point.
    if tree.reed_height is not None and settings.ground_height > 0:
        alpha *= bake_ao.ground_gradient(md, settings.ground_height, 0.0, tree.reed_height)
    return alpha


class TREEWIND_OT_reset_settings(bpy.types.Operator):
    bl_idname = "tree_wind.reset_settings"
    bl_label = "Reset Settings"
    bl_description = ("Restore the Auto Paint and Tree Structure defaults for this scene. "
                      "Use Auto Paint to apply them to a mesh")
    bl_options = {'UNDO'}

    def execute(self, context):
        settings = context.scene.tree_wind
        for name in ("flutter_power", "ground_height", "leaf_ao_black"):
            settings.pop(name, None)
        for name in ("card_gap", "group_seed", "phase_gap", "bend_power", "rigid_leafless",
                     "ao_distance", "leaf_ao",
                     "fork_ratio", "fork_angle", "min_branch"):
            setattr(settings, name, settings.bl_rna.properties[name].default)
        ob = context.active_object
        if ob and ob.type == 'MESH' and ob.is_editable:
            ob.property_unset("tree_wind_crown_offset")
            ob.property_unset("tree_wind_structure")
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
                tree, face_role, uv = tree_for(ob, md, settings)
            except analysis.TreeError as ex:
                self.report({'ERROR'}, iface_(str(ex)))
                return {'CANCELLED'}
            attr = wind_attribute(me, create=bool(channels))
            name = attr.name if attr is not None else None
            if channels:
                rgb, mask = analysis.compute_colors(
                    tree, md, face_role, settings.paint_params(), uv)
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
        if tree.reed_bend is not None:
            self.report({'INFO'}, iface_("Painted {:s} on {:d} stems").format(
                "".join(channels), len(np.unique(tree.phase_group))))
        else:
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
                tree, face_role, _ = tree_for(ob, md, settings)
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
            wind_attribute(me, remember=True)  # before the helper turns active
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
