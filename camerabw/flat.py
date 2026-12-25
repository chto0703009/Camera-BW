# SPDX-License-Identifier: GPL-3.0-or-later
"""Low-frequency flat field correction, measured separately per Bayer plane."""
from dataclasses import dataclass
import math
from pathlib import Path
import numpy as np
from camerabw.exposure import CHANNELS, FAIL_FRACTION, POSITIONS

TILE = 128            # Bayer cells per tile side on large sensors
MIN_TILES = 16        # Per axis, keeps interpolation accurate on small images
MIN_LEVEL = 1/32      # Darkest tile relative to the clipping reference
MAX_FALLOFF = 2.0     # EV between the brightest and darkest tile
MAX_STRUCTURE = .05   # EV, 99th percentile deviation from a smooth surface


@dataclass
class Flat:
    path: Path
    sha256: str
    body: tuple
    aperture: float | None
    shape: tuple
    grids: list       # R, G1, G2, B tile medians, normalized to a median of 1
    falloff: float    # EV, largest of the four channels


def _edges(size):
    return np.linspace(0, size, max(MIN_TILES, size//TILE)+1).round().astype(int)


def _smooth_residual(stops):
    """Deviation from a fourth-order surface. Lens and lamp falloff fit; an image does not."""
    y, x = np.meshgrid(*(np.linspace(-1, 1, n) for n in stops.shape), indexing="ij")
    design = np.column_stack([(x**i*y**j).ravel() for i in range(5) for j in range(5-i)])
    fit = design @ np.linalg.lstsq(design, stops.ravel(), rcond=None)[0]
    return float(np.percentile(np.abs(stops.ravel()-fit), 99))


def build(c):
    """Measure a blank, unrotated RAW whose linear data are black-corrected sensor DN."""
    if getattr(c, "heif", False):
        raise ValueError("Flat field requires a RAW file.")
    if getattr(c, "rotated", False):
        raise ValueError("Read the flat field in its original orientation.")
    if min(c.linear.shape) < 512:
        raise ValueError("The flat field image is too small.")
    grids, falloff = [], 0.0
    for (r, k), limit, name in zip(POSITIONS, c.code_range, CHANNELS):
        plane = c.linear[r::2, k::2]
        clipped = float(np.mean(plane >= limit))
        if clipped >= FAIL_FRACTION:
            raise ValueError(f"Flat field: {name} clipped {100*clipped:.3f}%. Use a shorter shutter speed.")
        ys, xs = (_edges(n) for n in plane.shape)
        # Medians suppress noise and small dust, so neither is copied into the scan.
        grid = np.array([[np.median(plane[a:b, d:e]) for d, e in zip(xs[:-1], xs[1:])]
                         for a, b in zip(ys[:-1], ys[1:])], dtype=float)
        if grid.max() < limit*MIN_LEVEL:
            raise ValueError(f"Flat field: {name} is too dark. Use a longer shutter speed.")
        if grid.min() <= 0 or math.log2(grid.max()/grid.min()) > MAX_FALLOFF:
            raise ValueError("Flat field: dark areas found. Remove the film and any holder edges from the frame.")
        if grid.min() < limit*MIN_LEVEL:
            raise ValueError(f"Flat field: {name} is too dark. Use a longer shutter speed.")
        stops = np.log2(grid)
        if _smooth_residual(stops) > MAX_STRUCTURE:
            raise ValueError("Flat field: the image is not blank. Photograph the light source without film.")
        falloff = max(falloff, float(np.ptp(stops)))
        grids.append(grid/np.median(grid))
    return Flat(c.path, c.sha256, c.body, c.aperture, c.linear.shape, grids, falloff)


def _interpolation(size):
    """Linear weights from tile centers to samples, extrapolated in the outer half tiles."""
    edges = _edges(size)
    centers = (edges[:-1]+edges[1:]-1)/2
    x = np.arange(size)
    i = np.clip(np.searchsorted(centers, x)-1, 0, len(centers)-2)
    t = (x-centers[i])/(centers[i+1]-centers[i])
    w = np.zeros((size, len(centers)), dtype=np.float32)
    w[x, i], w[x, i+1] = 1-t, t
    return w


def match(c, flat, same=False):
    """Raise on a mismatch. Return False if the aperture has to be checked by hand."""
    known = c.aperture is not None and flat.aperture is not None
    if (c.body != flat.body or c.linear.shape != flat.shape or
            (known and not math.isclose(c.aperture, flat.aperture, rel_tol=1e-6))):
        raise ValueError("The flat field must match the camera, image size and aperture.")
    if c.sha256 == flat.sha256 and not same:
        raise ValueError("The flat field and the scan are the same image.")
    return known


def apply(c, flat, same=False):
    """Correct c.linear. The measured values stay in c.sensor for clipping checks."""
    known = match(c, flat, same)
    source = getattr(c, "sensor", None)
    if source is None:
        source = c.linear
    turned = getattr(c, "rotated", False)
    view = source[::-1, ::-1] if turned else source
    out = np.empty(view.shape, dtype=np.float32)
    for (r, k), grid in zip(POSITIONS, flat.grids):
        plane = view[r::2, k::2]
        rows, cols = (_interpolation(n) for n in plane.shape)
        # Keep the separable interpolation independent of the BLAS matrix
        # product, which can return invalid float32 values on some Macs.
        vertical = np.einsum("ij,jk->ik", rows, grid.astype(np.float32))
        gain = np.einsum("ij,kj->ik", vertical, cols)
        out[r::2, k::2] = plane / gain
    c.sensor, c.linear, c.flat = source, out[::-1, ::-1] if turned else out, flat
    return known


def remove(c):
    if getattr(c, "sensor", None) is not None:
        c.linear = c.sensor
    c.sensor = c.flat = None
