# SPDX-License-Identifier: GPL-3.0-or-later
"""Procedural leaf AO from the envelope or the centre of the foliage."""

import numpy as np
from mathutils.kdtree import KDTree


def _depth_ao(points, samples, longest_side, face_count):
    """Distance inside a voxel envelope fitted to the leaves, in mesh coordinates."""
    # Sparse trees need coarser cells so neighbouring cards describe a canopy.
    # The grid stays bounded even for dense, high-poly trees.
    cells = int(np.clip(2 * np.cbrt(face_count), 10, 64))
    cell_size = longest_side / cells
    grid_points = points / cell_size + 3
    shape = np.ceil(grid_points.max(axis=0)).astype(int) + 4
    occupied = np.zeros(shape, dtype=bool)
    indices = np.rint(samples / cell_size + 3).astype(int)
    occupied[tuple(indices.T)] = True

    # Close small gaps between cards. Along each axis mark the span between
    # the first and last occupied cell. Requiring two spans retains separate
    # clusters and broad openings that a single convex hull would bridge.
    for axis in range(3):
        occupied = occupied | np.roll(occupied, 1, axis) | np.roll(occupied, -1, axis)
    votes = np.zeros(shape, dtype=np.uint8)
    for axis in range(3):
        front = np.logical_or.accumulate(occupied, axis=axis)
        back = np.flip(np.logical_or.accumulate(np.flip(occupied, axis), axis=axis), axis)
        votes += front & back
    inside = votes >= 2
    interior = inside.copy()
    for axis in range(3):
        interior &= np.roll(inside, 1, axis) & np.roll(inside, -1, axis)
    surface = np.argwhere(inside & ~interior)
    kd = KDTree(len(surface))
    for index, cell in enumerate(surface):
        kd.insert(cell, index)
    kd.balance()
    depth = np.fromiter((kd.find(p)[2] for p in grid_points), dtype=float, count=len(points))
    # Discount the one-cell dilation. An isolated card has no shaded interior.
    depth = np.maximum(depth - 1.5, 0.0)
    # A one-cell minimum falloff avoids turning a nearly flat clump black.
    return 1.0 - depth / max(1.0, depth.max())


def crown_frame(coords):
    """Automatic pivot and half extents in mesh-local coordinates."""
    lo = coords.min(axis=0)
    radii = (coords.max(axis=0) - lo) * 0.5
    return lo + radii, radii


def leaf_values(md, leaf_faces, mode, offset=(0.0, 0.0, 0.0)):
    """AO for the leaf corners in mesh loop order; bark never defines the crown."""
    loops = np.flatnonzero(leaf_faces[md.loop_poly])
    if not len(loops):
        return np.empty(0)
    verts, inverse = np.unique(md.loop_vert[loops], return_inverse=True)
    coords = md.co[verts]
    center, radii = crown_frame(coords)
    radius = radii.max()
    if radius == 0:
        return np.ones(len(loops))
    if mode == 'CROWN_CENTER':
        axes = radii > radius * 1e-8
        # Start at the automatic pivot. On flat cards, an offset perpendicular
        # to the plane uses the widest radius as its falloff distance.
        delta = np.where(axes, coords - center, 0.0) - offset
        radial = delta / np.where(axes, radii, radius)
        values = np.minimum(np.linalg.norm(radial, axis=1), 1.0)
    else:
        lo = coords.min(axis=0)
        points = coords - lo
        corners = points[inverse]
        counts = md.poly_total[leaf_faces]
        starts = np.cumsum(counts) - counts
        centres = np.add.reduceat(corners, starts, axis=0) / counts[:, None]
        midpoints = (corners + (md.co[md.loop_vert[md.loop_next[loops]]] - lo)) * 0.5
        samples = np.concatenate((points, midpoints, centres))
        values = _depth_ao(points, samples, 2.0 * radius, len(counts))
    return values[inverse]
