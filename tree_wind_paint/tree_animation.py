# SPDX-License-Identifier: GPL-3.0-or-later
"""Geometry Nodes equivalent of the Tree Animation material subgraph."""

import bpy
import numpy as np


MODE = "Tree Animation"
# Independent sockets allow switching models without replacing the modifier
# or reassigning animated inputs.
PARAMS = (
    ("Object Height", 15., .001, 10000., "Height used to weight stem rotation"),
    ("Stem Speed", 2., 0., 10., "Speed through the stem noise texture"),
    ("Stem Wind Offset", .25, 0., 10., "Strength of stem rotation"),
    ("Stem Time Offset", 1., 0., 100., "Exponent of the scale-based stem phase"),
    ("Branches Speed", 1.5, 0., 10., "Speed through the branch noise texture"),
    ("Branches Offset", 1., 0., 10., "Branch motion weighted by B, with phase from G"),
    ("Leaves Tiling", .3, 0., 100., "Spatial frequency of the leaf noise volume"),
    ("Leaves Speed", 3., 0., 100., "Speed of the leaf noise along the wind direction"),
    ("Leaves Offset", 1.5, 0., 10., "Leaf motion weighted by R"),
    ("Wind X", .5, -10., 10., "X component of Wind Direction"),
    ("Wind Y", 0., -10., 10., "Y component of Wind Direction"),
)
DEFAULTS = {"Tree " + name: default for name, default, *_ in PARAMS}
LINE = "wind"
VOLUME = "leaves"
SIZE = 128
COLS = 16
ROWS = SIZE // COLS
TILE = SIZE + 2


def _smooth_noise(size, dimensions, step, sigma, deviation, frequency=0.):
    """Overlap periodic Gaussian pulses. For gusts, the cosine adds a return swing."""
    rng = np.random.default_rng(76)
    shape = (size // step,) * dimensions + (3,)
    values = rng.uniform(-1, 1, shape).astype(np.float32)
    # Sample at texel centres. Neighbouring pulses keep the velocity continuous
    # across grid points, where interpolating with smoothstep used to stop all axes.
    cell, offset = np.divmod(np.arange(size), step)
    radius = int(np.ceil(3 * sigma / step))
    shifts = np.arange(-radius, radius + 1)[:, None]
    distance = (offset + .5 - step * .5 - shifts * step).astype(np.float32)
    weights = np.exp(-.5 * (distance / sigma) ** 2)
    if frequency:
        weights *= np.cos(frequency * distance)
    for axis in range(dimensions):
        filtered = np.zeros((size,) * (axis + 1) + shape[axis + 1:], np.float32)
        for indices, weight in zip(cell + shifts, weights):
            samples = values.take(indices, axis, mode='wrap')
            samples *= weight.reshape((size,) + (1,) * (dimensions - axis))
            filtered += samples
        values = filtered
    values *= deviation / values.std()
    if frequency:
        # Round off strong gusts instead of clipping the peaks into flat spots.
        peaks = np.abs(values) > 105
        v = values[peaks]
        values[peaks] = np.sign(v) * (105 + 22 * np.tanh((np.abs(v) - 105) / 22))
    return np.rint(values + 128).clip(0, 255).astype(np.uint8)


def _image(name, pixels):
    height, width = pixels.shape[:2]
    image = bpy.data.images.new(name, width, height, alpha=False, is_data=True)
    try:
        rgba = np.ones((height, width, 4), np.float32)
        np.multiply(pixels, 1 / 255, out=rgba[:, :, :3])
        image.pixels.foreach_set(rgba.ravel())
        image.update()
        image.pack()
        return image
    except Exception:
        bpy.data.images.remove(image)
        raise


def prepare_noise(tree):
    """Create the shared, packed images only when Tree Animation is selected."""
    samplers = [n for n in tree.nodes if n.get("twp_noise")]
    if all(n.inputs["Image"].default_value for n in samplers):
        return
    line = _smooth_noise(2048, 1, step=8, sigma=7., deviation=61.1, frequency=.2)[None, :, :]
    volume = _smooth_noise(SIZE, 3, step=4, sigma=2.37, deviation=24.3)
    # One wrapped border texel keeps bilinear filtering inside each slice.
    padded = np.pad(volume, ((0, 0), (1, 1), (1, 1), (0, 0)), mode='wrap')
    atlas = padded.reshape(ROWS, COLS, TILE, TILE, 3).transpose(0, 2, 1, 3, 4)
    images = {}
    previous = [n.inputs["Image"].default_value for n in samplers]
    try:
        images[LINE] = _image("TWP Wind Noise", line)
        images[VOLUME] = _image("TWP Leaf Noise", atlas.reshape(ROWS * TILE, COLS * TILE, 3))
        for node in samplers:
            node.inputs["Image"].default_value = images[node["twp_noise"]]
    except Exception:
        for node, image in zip(samplers, previous):
            node.inputs["Image"].default_value = image
        for image in images.values():
            bpy.data.images.remove(image)
        raise


def _sample(b, texture, uv):
    node = b.node("GeometryNodeImageTexture", interpolation='Linear', extension='REPEAT')
    node["twp_noise"] = texture
    b.feed(node.inputs["Vector"], uv)
    return node.outputs["Color"]


def _volume(b, position):
    """Trilinear sampling via two bilinear samples in adjacent atlas tiles."""
    x, y, z = b.xyz(position)
    u = b.add(b.mul(b.math('FRACT', x), SIZE), 1.)
    v = b.add(b.mul(b.math('FRACT', y), SIZE), 1.)
    depth = b.add(b.mul(b.math('FRACT', z), SIZE), -.5)
    first = b.math('FLOOR', depth)

    def slice_color(index):
        wrapped = b.math('FLOORED_MODULO', index, SIZE)
        col = b.math('MODULO', wrapped, COLS)
        row = b.math('FLOOR', b.mul(wrapped, 1 / COLS))
        tx = b.mul(b.add(b.mul(col, TILE), u), 1 / (COLS * TILE))
        ty = b.mul(b.add(b.mul(row, TILE), v), 1 / (ROWS * TILE))
        return _sample(b, VOLUME, b.combine(tx, ty, 0.))

    low = slice_color(first)
    high = slice_color(b.add(first, 1.))
    return b.vector('ADD', low, b.scale(b.vector('SUBTRACT', high, low), b.math('FRACT', depth)))


def build_offset(b, inputs, pos, z, t, scale_x, scale_z, rgb):
    r, g, blue = rgb
    p = {name: inputs["Tree " + name] for name, *_ in PARAMS}
    wind = b.combine(p["Wind X"], p["Wind Y"], 0.)

    def signed(color):
        return b.vector('SUBTRACT', b.scale(color, 2.), (1., 1., 1.))

    def line_noise(time):
        return signed(_sample(b, LINE, b.combine(time, .5, 0.)))

    # The material converts the X scale to the stem time coordinate.
    phase = b.math('POWER', b.mul(scale_x, .8), p["Stem Time Offset"])
    stem_time = b.add(b.mul(t, p["Stem Speed"], .002), phase)
    angles = b.scale(b.vector('ADD', line_noise(stem_time), wind),
                     b.mul(p["Stem Wind Offset"], .1, scale_z))
    ax, ay, _ = b.xyz(angles)
    rotated = pos
    for axis, angle in (('X_AXIS', b.mul(ay, -1.)), ('Y_AXIS', ax)):
        rotation = b.node("ShaderNodeVectorRotate", rotation_type=axis)
        b.feed(rotation.inputs["Vector"], rotated)
        b.feed(rotation.inputs["Angle"], angle)
        rotated = rotation.outputs[0]
    height = b.math('DIVIDE', z, p["Object Height"])
    stem = b.scale(b.vector('SUBTRACT', rotated, pos), height)

    # Keep each displaced vertex at its original distance from the pivot.
    branch_time = b.add(b.mul(t, p["Branches Speed"], .005), g)
    branch = b.scale(b.vector('ADD', line_noise(branch_time), wind),
                     b.mul(blue, p["Branches Offset"], .1))
    displaced = b.vector('ADD', pos, branch)
    correction = b.math('SUBTRACT', b.vector('LENGTH', pos), b.vector('LENGTH', displaced))
    branch = b.vector('ADD', branch, b.scale(b.vector('NORMALIZE', displaced), correction))

    # G shifts the branch sample only. Leaf flutter follows the moving volume.
    tiled = b.scale(pos, b.mul(scale_z, p["Leaves Tiling"], .5))
    drift = b.scale(wind, b.mul(t, p["Leaves Speed"], .2))
    flutter = signed(_volume(b, b.vector('SUBTRACT', tiled, drift)))
    leaves = b.scale(b.vector('ADD', flutter, b.scale(wind, 1 / 3)),
                     b.mul(r, p["Leaves Offset"], .05))
    return b.vector('ADD', b.vector('ADD', stem, branch), leaves)
