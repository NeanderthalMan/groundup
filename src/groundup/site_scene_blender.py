"""blender-site-kit: build and render a site scene from a job folder of data.

    blender -b --factory-startup --python-exit-code 1 -P site_scene_blender.py -- JOB_DIR [options]

Reads JOB_DIR/spec.json and the binary grids it names, builds the scene from nothing (terrain,
swept walls, terraces, the fill, instanced scatter layers, a hero edifice, footprints, points,
cameras, sun), saves
a .blend, renders one image per camera (an 8-bit PNG, or a multilayer EXR when the spec's
``render.output`` asks; one per frame when it has ``render.frames``) and, when the spec asks, a
contact sheet. It owns no
numbers: geometry, heights, camera positions, palette additions and the land colouring all
arrive in the spec, whose format is the render kit's spec document. The built-in palette and land colours are defaults
that a spec overrides through ``palette`` and ``terrain.shading``.

Render engine: --engine, else $SITE_SCENE_ENGINE, else ``spec.render.engine`` (EEVEE | CYCLES);
EEVEE by default. EEVEE needs a display; on a headless host use CYCLES.

Copyright (c) 2026 NeanderthalMan. MIT License; see LICENSE.

Options after JOB_DIR:

    --out DIR                 write the .blend, renders and result.json here instead of JOB_DIR
    --device CPU|GPU|AUTO     Cycles device (default CPU; GPU fails if none; AUTO falls back)
    --gpu-api CUDA,OPTIX,...  backends tried in order for GPU/AUTO (default CUDA,OPTIX,HIP,ONEAPI,METAL)
    --engine EEVEE|CYCLES     overrides the spec and $SITE_SCENE_ENGINE
    --samples N               Cycles samples
    --resolution WxH
    --cameras a,b             render only these cameras (by spec name)
    --threads N               CPU render threads (default: all)
    --frames a-b              render only these frames of the spec's ``render.frames``

A spec that names ``"kit": {"version": N}`` must match KIT_VERSION, or this exits 3 before
building anything. Exit 4: GPU asked for and none found. Exit 2: bad arguments. On success
``result.json`` lists every file written. Run it with ``--python-exit-code 1`` so an uncaught
error is a non-zero exit too.
"""
import json
import math
import os
import re
import sys
import time
import zlib

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

KIT_VERSION = 8
T0 = time.time()


# ── archetypes (pure Python: no bpy, no numpy; a test can exec this section alone) ────────
# A fill class's ``shape`` names an archetype. Each is a template: vertices written as
# (sx, ox, sy, oy, sz, oz), so that for a row with footprint w × d and height h the local point
# is x = sx*w + ox (along the row's axis), y = sy*d + oy (across it), z = sz*h + oz (up from
# z0). Faces wind counter-clockwise seen from outside. Each face has a material slot: 0 is the
# class's ``material``, 1 is its ``material2`` (the roof, the awning's canopy, the dock's
# piles), which defaults to ``material``. Buildings are open underneath; everything else is
# closed.

def _arch_box(p):
    v = [(sx * .5, 0, sy * .5, 0, 0, 0) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    v += [(x, 0, y, 0, 1, 0) for x, _o, y, _p, _z, _q in v]
    f = [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, f, [1, 0, 0, 0, 0]


def _arch_pyramid(p):
    v = [(sx * .5, 0, sy * .5, 0, 0, 0) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    v.append((0, 0, 0, 0, 1, 0))
    return v, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], [0, 0, 0, 0]


def _ring(sx, ox, sy, oy, sz, oz):
    """Four corners (-,-) (+,-) (+,+) (-,+) of a rectangle at one height."""
    return [(a * sx, a * ox, b * sy, b * oy, sz, oz) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _walls(lo, hi):
    """Quads between two corner rings (indices of four vertices each), facing out."""
    return [(lo[k], lo[(k + 1) % 4], hi[(k + 1) % 4], hi[k]) for k in range(4)]


def _inner_walls(lo, hi):
    """Quads between two corner rings, facing in (a court, a roof well)."""
    return [(lo[(k + 1) % 4], lo[k], hi[k], hi[(k + 1) % 4]) for k in range(4)]


def _band(outer, inner):
    """The flat band between an outer and an inner ring of corners, facing up."""
    return [(outer[k], outer[(k + 1) % 4], inner[(k + 1) % 4], inner[k]) for k in range(4)]


def _gabled(p, hip):
    eave = p.get("eave", 0.6)
    ridge = p.get("ridge", 0.4) if hip else 1.0      # the ridge's share of the length w
    v = _ring(.5, 0, .5, 0, 0, 0) + _ring(.5, 0, .5, 0, eave, 0)
    v += [(-.5 * ridge, 0, 0, 0, 1, 0), (.5 * ridge, 0, 0, 0, 1, 0)]
    f = _walls([0, 1, 2, 3], [4, 5, 6, 7])
    f += [(5, 6, 9), (7, 4, 8), (4, 5, 9, 8), (6, 7, 8, 9)]
    end = 1 if hip else 0                            # a hip end is roof; a gable end is wall
    return v, f, [0, 0, 0, 0, end, end, 1, 1]


def _arch_parapet(p):
    t, ph = p.get("thick", 0.4), p.get("parapet", 0.9)
    v = (_ring(.5, 0, .5, 0, 0, 0) + _ring(.5, 0, .5, 0, 1, 0)
         + _ring(.5, -t, .5, -t, 1, 0) + _ring(.5, -t, .5, -t, 1, -ph))
    o0, o1, i1, i0 = [0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11], [12, 13, 14, 15]
    f = _walls(o0, o1) + _band(o1, i1) + _inner_walls(i0, i1) + [tuple(i0)]
    return v, f, [0] * 12 + [1]


def _arch_courtyard(p):
    if "wing" in p:                                  # wings of fixed depth in metres
        wx, wy = (p["wing"], p["wing"]) if isinstance(p["wing"], (int, float)) else p["wing"]
        inner = (.5, -wx, .5, -wy)
    else:                                            # or a court that is a share of the plot
        cx, cy = p.get("court", (0.5, 0.5))
        inner = (.5 * cx, 0, .5 * cy, 0)
    v = (_ring(.5, 0, .5, 0, 0, 0) + _ring(.5, 0, .5, 0, 1, 0)
         + _ring(*inner, 0, 0) + _ring(*inner, 1, 0))
    o0, o1, i0, i1 = [0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11], [12, 13, 14, 15]
    f = _walls(o0, o1) + _band(o1, i1) + _inner_walls(i0, i1)
    return v, f, [0] * 4 + [1] * 4 + [0] * 4


def _arch_stepped(p):
    """Tiers of equal height, each inset by ``inset`` of the plot on every side; with
    ``front_only`` they step back from the front (-d side) alone, a stair profile run along w."""
    n, ins = int(p.get("steps", 3)), p.get("inset", 0.12)
    if p.get("front_only"):
        prof = [(-.5, 0.0)]                          # (y, z) up the stair, then down the back
        for k in range(n):
            prof += [(-.5 + k * ins, (k + 1) / n), (-.5 + (k + 1) * ins, (k + 1) / n)]
        prof[-1] = (.5, 1.0)
        prof.append((.5, 0.0))
        m = len(prof)
        v = [(-.5, 0, y, 0, z, 0) for y, z in prof] + [(.5, 0, y, 0, z, 0) for y, z in prof]
        f = [tuple(range(m)), tuple(range(2 * m - 1, m - 1, -1))]     # the two stair ends
        s = [0, 0]
        for i in range(m - 1):                       # the treads (roof) and risers along w
            f.append((m + i, m + i + 1, i + 1, i))
            s.append(1 if prof[i][1] == prof[i + 1][1] else 0)
        return v, f, s
    v, f, s = [], [], []
    prev = None
    for k in range(n):
        lo = len(v)
        v += _ring(.5 - k * ins, 0, .5 - k * ins, 0, k / n, 0)
        v += _ring(.5 - k * ins, 0, .5 - k * ins, 0, (k + 1) / n, 0)
        foot, head = [lo, lo + 1, lo + 2, lo + 3], [lo + 4, lo + 5, lo + 6, lo + 7]
        f += _walls(foot, head)
        s += [0] * 4
        if prev:                                     # the tread round this tier's foot
            f += _band(prev, foot)
            s += [1] * 4
        prev = head
    f.append(tuple(prev))
    s.append(1)
    return v, f, s


def _arch_roundhouse(p):
    n, eave, o = int(p.get("seg", 12)), p.get("eave", 0.45), p.get("overhang", 0.6)
    cs = [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    v = [(.5 * c, 0, .5 * s, 0, 0, 0) for c, s in cs]                    # 0..n-1 the wall foot
    v += [(.5 * c, 0, .5 * s, 0, eave, 0) for c, s in cs]                # n..2n-1 the wall head
    v += [(.5 * c, o * c, .5 * s, o * s, eave, -.5 * o) for c, s in cs]  # 2n..3n-1 the eave lip
    v.append((0, 0, 0, 0, 1, 0))                                         # 3n the apex
    f, sl = [], []
    for k in range(n):
        j = (k + 1) % n
        f += [(k, j, n + j, n + k), (n + k, n + j, 2 * n + j, 2 * n + k), (2 * n + k, 2 * n + j, 3 * n)]
        sl += [0, 1, 1]
    return v, f, sl


def _arch_turfhouse(p):
    """A sunk house under a turf hump: earth banked from ``bank`` metres outside the walls up to
    the eaves at ``eave`` of h, a low roof hipped at both ends (each hip ``hip`` of w) whose
    ridge sags ``sag`` of h at its middle, all of it slot 1 (turf); a low porch of walling at the
    -w end (slot 0), ``porch`` of d wide, where the door is. Closed at the foot, so it can be
    instanced. A turf roof on banked walls reads as a hump in the ground, not as a box."""
    eave, hip, sag = p.get("eave", 0.32), p.get("hip", 0.22), p.get("sag", 0.05)
    bank, porch = p.get("bank", 1.2), p.get("porch", 0.34)
    v = _ring(.5, bank, .5, bank, 0, 0) + _ring(.5, 0, .5, 0, eave, 0)
    r = .5 - hip
    v += [(-r, 0, 0, 0, 1, 0), (0, 0, 0, 0, 1 - sag, 0), (r, 0, 0, 0, 1, 0)]     # 8, 9, 10 the ridge
    f = [(3, 2, 1, 0)] + _walls([0, 1, 2, 3], [4, 5, 6, 7])
    f += [(4, 5, 9, 8), (5, 10, 9), (6, 7, 8, 9), (6, 9, 10),                 # the two long pitches
          (5, 6, 10), (7, 4, 8)]                                              # the two hips
    s = [1] * len(f)
    pz = min(1.0, eave + .15)
    _closed_box(v, f, s, (-.5, -bank - .9), (-.5, .2), (-porch / 2, 0), (porch / 2, 0), (0, 0), (pz, 0), 0)
    return v, f, s


def _arch_stack(p):
    """A tapering round flue or chimney stack, ``top`` of its foot's width at the mouth, a little
    flared at the lip: clay-lined forge flues and crucible stacks, not a factory chimney."""
    t = p.get("top", 0.55)
    v, f, s = [], [], []
    _lathe(v, f, s, [(1, 0), (.86, .25), (t + .04, .9), (t + .12, .95), (t + .12, 1)], int(p.get("seg", 12)), 0)
    return v, f, s


def _arch_leanto(p):
    low = p.get("low", 0.55)                          # the front (-d side) wall's share of h
    v = _ring(.5, 0, .5, 0, 0, 0)
    v += [(-.5, 0, -.5, 0, low, 0), (.5, 0, -.5, 0, low, 0), (.5, 0, .5, 0, 1, 0), (-.5, 0, .5, 0, 1, 0)]
    return v, [(4, 5, 6, 7)] + _walls([0, 1, 2, 3], [4, 5, 6, 7]), [1, 0, 0, 0, 0]


def _closed_box(v, f, s, x0, x1, y0, y1, z0, z1, slot):
    """Append a closed box; each bound is a (scale, offset) pair, so it can follow w, d, h."""
    b = len(v)
    for z in (z0, z1):
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            v.append((x[0], x[1], y[0], y[1], z[0], z[1]))
    lo, hi = [b, b + 1, b + 2, b + 3], [b + 4, b + 5, b + 6, b + 7]
    f += [tuple(hi), (b + 3, b + 2, b + 1, b)] + _walls(lo, hi)
    s += [slot] * 6


def _arch_awning(p):
    """A sloped canopy on four corner posts: posts are slot 0, the canopy slot 1."""
    low, t, ps, ins = p.get("low", 0.75), p.get("thick", 0.12), p.get("post", 0.18), p.get("inset", 0.15)
    v, f, s = [], [], []
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = (.5 * sx, -sx * (ins + ps / 2)), (.5 * sy, -sy * (ins + ps / 2))
            top = (low, -t) if sy < 0 else (1, -t)
            _closed_box(v, f, s, (cx[0], cx[1] - ps / 2), (cx[0], cx[1] + ps / 2),
                        (cy[0], cy[1] - ps / 2), (cy[0], cy[1] + ps / 2), (0, 0), top, 0)
    bays = int(p.get("bays", 1))                     # a long hall: posts between the corners too
    for k in range(1, bays):
        x = -.5 + k / bays
        for sy in (-1, 1):
            cy = (.5 * sy, -sy * (ins + ps / 2))
            top = (low, -t) if sy < 0 else (1, -t)
            _closed_box(v, f, s, (x, -ps / 2), (x, ps / 2), (cy[0], cy[1] - ps / 2), (cy[0], cy[1] + ps / 2),
                        (0, 0), top, 0)
    b = len(v)                                       # the canopy: a slab sloping up to the back
    for dz in (-t, 0):
        v += [(-.5, 0, -.5, 0, low, dz), (.5, 0, -.5, 0, low, dz), (.5, 0, .5, 0, 1, dz), (-.5, 0, .5, 0, 1, dz)]
    lo, hi = [b, b + 1, b + 2, b + 3], [b + 4, b + 5, b + 6, b + 7]
    f += [tuple(hi), (b + 3, b + 2, b + 1, b)] + _walls(lo, hi)
    s += [1] * 6
    return v, f, s


def _arch_dock(p):
    """A deck on two rows of piles: z0 is the piles' foot (the bed), h the deck's top above it.
    The deck is slot 0, the piles slot 1."""
    n, t, ps, ins = int(p.get("piles", 6)), p.get("deck", 0.5), p.get("pile", 0.35), p.get("inset", 0.3)
    v, f, s = [], [], []
    _closed_box(v, f, s, (-.5, 0), (.5, 0), (-.5, 0), (.5, 0), (1, -t), (1, 0), 0)
    for i in range(n):
        cx = -.5 + (i + .5) / n
        for sy in (-1, 1):
            cy = (.5 * sy, -sy * (ins + ps / 2))
            _closed_box(v, f, s, (cx, -ps / 2), (cx, ps / 2), (cy[0], cy[1] - ps / 2),
                        (cy[0], cy[1] + ps / 2), (0, 0), (1, -t), 1)
    return v, f, s


# ── scatter prototypes (kit v3) ───────────────────────────────────────────────────────────
# The small things a scatter layer instances: trees, reeds, hulls and yard clutter. Each is a
# template like the buildings above, written in shares only (every offset 0), so one prototype
# built at w = d = h = 1 serves every instance through the instance's own scale. All of them
# are closed solids: slot 0 is the wood, stone or stalk, slot 1 the foliage, the deck, the
# hanging hides or the ash.

def _lathe(v, f, s, prof, n, slot, cap_foot=True):
    """A closed solid of revolution about the footprint's centre. ``prof`` is [(r, z)], r a
    share of the half-footprint (1 reaches the edge of w and d), from the foot up; a last r of
    0 closes to an apex, otherwise the top is capped."""
    cs = [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    rings = []
    for r, z in prof:
        if r == 0:
            v.append((0, 0, 0, 0, z, 0))
            rings.append(len(v) - 1)
        else:
            rings.append(list(range(len(v), len(v) + n)))
            v += [(.5 * r * c, 0, .5 * r * sn, 0, z, 0) for c, sn in cs]
    if cap_foot and isinstance(rings[0], list):
        f.append(tuple(reversed(rings[0])))
        s.append(slot)
    for lo, hi in zip(rings, rings[1:]):
        for k in range(n):
            j = (k + 1) % n
            if isinstance(hi, int):
                f.append((lo[k], lo[j], hi))
            else:
                f.append((lo[k], lo[j], hi[j], hi[k]))
            s.append(slot)
    if isinstance(rings[-1], list):
        f.append(tuple(rings[-1]))
        s.append(slot)


def _tetra(v, f, s, pts, slot):
    """A closed tetrahedron on four template points, wound outward whatever their order."""
    b = len(v)
    v += pts
    p = [(q[0], q[2], q[4]) for q in pts]            # its shape at w = d = h = 1
    a, c, d, e = p
    u = [c[i] - a[i] for i in range(3)]
    w = [d[i] - a[i] for i in range(3)]
    x = [e[i] - a[i] for i in range(3)]
    vol = (u[0] * (w[1] * x[2] - w[2] * x[1]) - u[1] * (w[0] * x[2] - w[2] * x[0])
           + u[2] * (w[0] * x[1] - w[1] * x[0]))
    tris = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)] if vol > 0 else \
           [(0, 1, 2), (0, 3, 1), (1, 3, 2), (0, 2, 3)]
    f += [tuple(b + i for i in t) for t in tris]
    s += [slot] * 4


def _proto_conifer(p):
    """A trunk under ``tiers`` stacked cones (spruce, fir, pine): the crown starts at ``crown``
    of the height, each tier ``taper`` narrower than the one below."""
    n, tiers, cb = int(p.get("seg", 8)), int(p.get("tiers", 3)), p.get("crown", 0.15)
    taper, trunk = p.get("taper", 0.22), p.get("trunk", 0.16)
    v, f, s = [], [], []
    _lathe(v, f, s, [(trunk, 0), (trunk, cb + 0.05)], 6, 0)
    step = (1.0 - cb) / (tiers + 0.6)
    for k in range(tiers):
        zb = cb + k * step
        _lathe(v, f, s, [(1.0 - taper * k, zb), (0, zb + 1.6 * step)], n, 1)
    return v, f, s


def _proto_broadleaf(p):
    """A trunk under a rounded crown (oak, birch, fig, olive); ``flat`` spreads it into a wide
    low dome (an olive, a stone pine, an acacia)."""
    n, cb, trunk = int(p.get("seg", 12)), p.get("crown", 0.35), p.get("trunk", 0.14)
    v, f, s = [], [], []
    _lathe(v, f, s, [(trunk, 0), (trunk * 0.8, cb + 0.08)], 6, 0)
    q = 1.0 - cb
    if p.get("flat"):
        prof = [(0.55, cb), (1.0, cb + 0.45 * q), (0.75, cb + 0.85 * q), (0.3, 1.0)]
    else:
        prof = [(0.55, cb), (1.0, cb + 0.35 * q), (0.85, cb + 0.75 * q), (0, 1.0)]
    _lathe(v, f, s, prof, n, 1)
    return v, f, s


def _proto_palm(p):
    """A slim trunk and ``fronds`` drooping leaves, each a thin closed wedge."""
    n = int(p.get("fronds", 7))
    v, f, s = [], [], []
    _lathe(v, f, s, [(0.09, 0), (0.07, 0.9)], 6, 0)
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        c, sn = math.cos(a), math.sin(a)
        pc, ps = -sn, c
        top = (0, 0, 0, 0, 1.0, 0)
        b1 = (.5 * (0.18 * c + 0.07 * pc), 0, .5 * (0.18 * sn + 0.07 * ps), 0, 0.93, 0)
        b2 = (.5 * (0.18 * c - 0.07 * pc), 0, .5 * (0.18 * sn - 0.07 * ps), 0, 0.93, 0)
        tip = (.5 * c, 0, .5 * sn, 0, 0.62, 0)
        _tetra(v, f, s, [top, b1, b2, tip], 1)
    return v, f, s


def _proto_shrub(p):
    """A low rounded bush (scrub, maquis, a sapling's crown on no visible stem)."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(0.75, 0), (1.0, 0.45), (0.6, 0.85), (0, 1.0)], int(p.get("seg", 8)), 1)
    return v, f, s


def _proto_reeds(p):
    """A clump of ``blades`` thin stalks spread over the footprint by the golden angle, the
    tallest reaching h; seed heads are not drawn."""
    n = int(p.get("blades", 9))
    v, f, s = [], [], []
    for k in range(n):
        r = 0.85 * math.sqrt((k + 0.5) / n)
        a = k * 2.39996
        cx, cy = .5 * r * math.cos(a), .5 * r * math.sin(a)
        ht = 1.0 if k == 0 else 0.62 + 0.36 * ((k * 0.618) % 1.0)
        lean = 0.12 * ((k * 0.382) % 1.0)
        tw = 0.05
        _tetra(v, f, s, [(cx - tw, 0, cy - tw, 0, 0, 0), (cx + tw, 0, cy - tw, 0, 0, 0),
                         (cx, 0, cy + tw, 0, 0, 0),
                         (cx + lean * math.cos(a), 0, cy + lean * math.sin(a), 0, ht, 0)], 0)
    return v, f, s


_HULL = [(0.5, 0.0), (0.33, 0.40), (0.05, 0.5), (-0.30, 0.44), (-0.5, 0.24)]   # bow → stern, +y side


def _proto_hull(p):
    """A planked hull, length along w and beam across d: a keel strip, a bilge and a gunwale
    with a little sheer, decked over (slot 1). With ``open`` it is an open boat instead (hide
    over a frame): a gunwale band and a floor sunk inside it. With ``mast`` the hull takes
    ``hull`` of the height and a mast stands amidships to the top."""
    hz = p.get("hull", 0.24) if p.get("mast") else 1.0
    sheer = p.get("sheer", 0.2)
    half = _HULL + [(x, -y) for x, y in reversed(_HULL[1:])]
    v, f, s = [], [], []
    rings = []
    for (sx, sy, z) in ((0.86, 0.14, 0.0), (0.94, 0.78, 0.45), (1.0, 1.0, 1.0)):
        rings.append(list(range(len(v), len(v) + len(half))))
        for x, y in half:
            zz = z if z < 1.0 else 1.0 - sheer * (1.0 - abs(x) / 0.5)
            v.append((x * sx, 0, y * sy, 0, zz * hz, 0))
    m = len(half)
    f.append(tuple(reversed(rings[0])))
    s.append(0)
    for lo, hi in zip(rings, rings[1:]):
        for k in range(m):
            j = (k + 1) % m
            f.append((lo[k], lo[j], hi[j], hi[k]))
            s.append(0)
    if p.get("open"):                                # a gunwale band, the inside, a sunk floor
        g = rings[-1]
        inner, floor = len(v), len(v) + m
        for (sx, sy, z) in ((0.9, 0.8, None), (0.82, 0.64, 0.45)):
            for k, (x, y) in enumerate(half):
                zz = v[g[k]][4] if z is None else z * hz
                v.append((x * sx, 0, y * sy, 0, zz, 0))
        for k in range(m):
            j = (k + 1) % m
            f += [(g[k], g[j], inner + j, inner + k), (floor + j, floor + k, inner + k, inner + j)]
            s += [0, 1]
        f.append(tuple(range(floor, floor + m)))
        s.append(1)
    else:
        f.append(tuple(rings[-1]))
        s.append(1)
    if p.get("mast"):
        _closed_box(v, f, s, (-0.012, 0), (0.012, 0), (-0.04, 0), (0.04, 0),
                    (hz * (1 - sheer), 0), (1, 0), 0)
    return v, f, s


def _proto_rack(p):
    """A drying rack: four posts, two rails, and hides or split fish hanging between (slot 1)."""
    v, f, s = [], [], []
    for x in (-.45, .45):
        for y in (-.3, .3):
            _closed_box(v, f, s, (x - .03, 0), (x + .03, 0), (y - .06, 0), (y + .06, 0), (0, 0), (1, 0), 0)
    for y in (-.3, .3):
        _closed_box(v, f, s, (-.5, 0), (.5, 0), (y - .05, 0), (y + .05, 0), (.92, 0), (1, 0), 0)
    for y in (-.3, .3):
        _closed_box(v, f, s, (-.4, 0), (.4, 0), (y - .02, 0), (y + .02, 0), (.35, 0), (.9, 0), 1)
    return v, f, s


def _proto_stone_stack(p):
    """Stacked stone: three courses, each smaller and set off-centre on the one below."""
    v, f, s = [], [], []
    for (x0, x1, y0, y1, z0, z1) in ((-.5, .5, -.5, .5, 0, .45), (-.36, .4, -.4, .3, .45, .78),
                                     (-.2, .16, -.22, .18, .78, 1.0)):
        _closed_box(v, f, s, (x0, 0), (x1, 0), (y0, 0), (y1, 0), (z0, 0), (z1, 0), 0)
    return v, f, s


def _proto_boulder(p):
    """A field boulder: a squat six-sided lump, widest low, with a blunt top. Each
    instance's own width, depth, height, yaw and roll make it irregular."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(0.85, 0), (1.0, 0.3), (0.8, 0.75), (0.35, 1.0)], int(p.get("seg", 6)), 0)
    return v, f, s


def _proto_fire_pit(p):
    """A ring of hearth stones (an annulus ``ring`` deep) round a bed of ash (slot 1)."""
    n, ring = int(p.get("seg", 10)), p.get("ring", 0.3)
    cs = [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    v, f, s = [], [], []
    for r, z in ((1, 0), (1, 1), (1 - ring, 1), (1 - ring, 0)):
        v += [(.5 * r * c, 0, .5 * r * sn, 0, z, 0) for c, sn in cs]
    ob, ot, it, ib = (list(range(k * n, (k + 1) * n)) for k in range(4))
    for k in range(n):
        j = (k + 1) % n
        f += [(ob[k], ob[j], ot[j], ot[k]), (ot[k], ot[j], it[j], it[k]),
              (it[k], it[j], ib[j], ib[k]), (ib[k], ib[j], ob[j], ob[k])]
        s += [0, 0, 0, 0]
    _lathe(v, f, s, [(1 - ring - 0.02, 0), (1 - ring - 0.02, 0.3)], n, 1)
    return v, f, s


# ── work-yard prototypes (kit v5) ─────────────────────────────────────────────────────────
# The things a place's trades leave lying about: fences, stacked goods, log piles, sledges,
# heaps, kilns, slipways, people, beasts, carts, scaffolding and smoke. Like the scatter
# prototypes above they are written in shares only and instanced from the ``economy`` block.

def _orient(v, f, s, f0):
    """Turn the faces from index ``f0`` on outward if they enclose a negative volume at 1 x 1 x 1
    (signed tetrahedra from the origin: valid for any closed surface)."""
    p = [(q[0] + q[1], q[2] + q[3], q[4] + q[5]) for q in v]
    vol = 0.0
    for face in f[f0:]:
        a = p[face[0]]
        for k in range(1, len(face) - 1):
            b, c = p[face[k]], p[face[k + 1]]
            vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                    + a[2] * (b[0] * c[1] - b[1] * c[0]))
    if vol < 0:
        f[f0:] = [tuple(reversed(face)) for face in f[f0:]]


def _prism(v, f, s, ra, rb, slot):
    """A closed prism between two rings of template points with the same count."""
    b, n, f0 = len(v), len(ra), len(f)
    v += ra + rb
    f.append(tuple(range(b, b + n)))
    f.append(tuple(range(b + 2 * n - 1, b + n - 1, -1)))
    for k in range(n):
        j = (k + 1) % n
        f.append((b + k, b + n + k, b + n + j, b + j))
    s += [slot] * (n + 2)
    _orient(v, f, s, f0)


def _lathe_at(v, f, s, prof, n, slot, cx, cy, rx, ry):
    """``_lathe`` about (cx, cy) instead of the centre, its radii scaled by (rx, ry)."""
    b = len(v)
    _lathe(v, f, s, prof, n, slot)
    v[b:] = [(cx + q[0] * rx, 0, cy + q[2] * ry, 0, q[4], 0) for q in v[b:]]


def _octagon(n=8):
    return [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]


def _proto_fence_run(p):
    """One fence panel along w: ``posts`` posts the full height, two rails between (slot 1).
    A long fence is a row of panels, so a post stays a post at any length."""
    n = max(2, int(p.get("posts", 2)))
    pw = p.get("post", 0.04)
    v, f, s = [], [], []
    for i in range(n):
        x = -.5 + pw + (1 - 2 * pw) * i / (n - 1)
        _closed_box(v, f, s, (x - pw, 0), (x + pw, 0), (-.5, 0), (.5, 0), (0, 0), (1, 0), 0)
    for z in (.35, .8):
        _closed_box(v, f, s, (-.5, 0), (.5, 0), (-.25, 0), (.25, 0), (z, 0), (z + .1, 0), 1)
    return v, f, s


def _proto_cargo_stack(p):
    """Goods stacked on the ground. ``kind``: bale (two courses of bales), jar (a grid of
    jars), ingot (bars in crossed layers) or basket (a grid of round baskets)."""
    kind = p.get("kind", "bale")
    v, f, s = [], [], []
    if kind in ("jar", "basket"):
        nx, ny = int(p.get("nx", 3)), int(p.get("ny", 2))
        prof = ([(.55, 0), (1, .35), (.8, .8), (.45, .88), (.5, 1)] if kind == "jar"
                else [(.85, 0), (1, .75), (1, 1)])
        for i in range(nx):
            for j in range(ny):
                _lathe_at(v, f, s, prof, 8, 0, -.5 + (i + .5) / nx, -.5 + (j + .5) / ny, 1.0 / nx, 1.0 / ny)
    elif kind == "ingot":
        for k in range(4):
            for i in range(3):
                c = -.5 + (i + .5) / 3
                x, y = ((-.5, .5), (c - .12, c + .12)) if k % 2 == 0 else ((c - .12, c + .12), (-.5, .5))
                _closed_box(v, f, s, (x[0], 0), (x[1], 0), (y[0], 0), (y[1], 0), (k / 4, 0), ((k + 1) / 4, 0), 0)
    else:
        for i in range(3):
            for j in range(2):
                _closed_box(v, f, s, (-.5 + i / 3 + .01, 0), (-.5 + (i + 1) / 3 - .01, 0),
                            (-.5 + j / 2 + .01, 0), (-.5 + (j + 1) / 2 - .01, 0), (0, 0), (.5, 0), 0)
        for i in range(2):
            _closed_box(v, f, s, (-.34 + i / 3 + .01, 0), (-.34 + (i + 1) / 3 - .01, 0),
                        (-.3, 0), (.3, 0), (.5, 0), (1, 0), 1)
    return v, f, s


def _proto_log_pile(p):
    """Logs along w stacked three, two, one, each an eight-sided prism."""
    rz = 1.0 / (2 + 2 * math.sqrt(3))
    oc = _octagon()
    v, f, s = [], [], []
    for t in range(3):
        cz = rz * (1 + t * math.sqrt(3))
        for i in range(3 - t):
            cy = (i - (2 - t) / 2) / 3
            ring = [(cy + c / 6, cz + sn * rz) for c, sn in oc]
            _prism(v, f, s, [(-.5, 0, y, 0, z, 0) for y, z in ring],
                   [(.5, 0, y, 0, z, 0) for y, z in ring], 0)
    return v, f, s


def _proto_sledge(p):
    """A sledge: two runners, a deck across them and a lashed load (slot 1)."""
    v, f, s = [], [], []
    for y0, y1 in ((-.45, -.33), (.33, .45)):
        _closed_box(v, f, s, (-.5, 0), (.5, 0), (y0, 0), (y1, 0), (0, 0), (.25, 0), 0)
    _closed_box(v, f, s, (-.42, 0), (.42, 0), (-.5, 0), (.5, 0), (.25, 0), (.4, 0), 0)
    _closed_box(v, f, s, (-.35, 0), (.3, 0), (-.38, 0), (.38, 0), (.4, 0), (1, 0), 1)
    return v, f, s


def _proto_mound(p):
    """A heap: spoil, slag, a charcoal clamp or a midden, told apart by material alone."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(1, 0), (.8, .45), (.42, .82), (0, 1)], int(p.get("seg", 10)), 0)
    return v, f, s


def _jit(seed, k):
    """A fixed pseudo-random share in [-0.5, 0.5) for template point ``k`` of variant ``seed``:
    the same every build, different between variants."""
    x = math.sin(seed * 12.9898 + k * 78.233) * 43758.5453
    return x - math.floor(x) - 0.5


def _arch_hide_shelter(p):
    """A shelter of hide or matting thrown over a pole frame, drawn slack, because a crisp
    gable reads as a modern ridge tent. The cover (slot 1) runs along w between ``bays`` + 1
    ribs; its cross-section is ``profile``, [(y, z)] shares from the eave to the crown (default:
    a ridge shelter, low eaves at ``eave`` and a straight pitch). Between the ribs the cover dips
    ``sag`` of h at mid-slope, the whole ridge droops ``droop`` at the middle of its run, every
    slope bellies in ``belly``, and the eaves wander ``wobble`` (all fixed by ``seed``, so a
    camp mixes a few seeds). Below the eaves a skirt reaches the ground, flaring ``flare``. The
    ends are hide pulled round the end ribs and bellied out ``end`` of w, not flat gables. With
    ``trestle`` (the default) each end rib is a pair of crossed poles (slot 0) whose tips stand
    ``poke`` of h above the crown, and a ridge-pole runs the length on top, ``pole`` metres
    thick: a ridge-pole shelter on A-trestles, as a travelling camp pitches it. The
    slopes are lumpy by ``lump``; the -w end is closed to the ground and the +w end has a low
    door ``door`` of d wide (0 closes it)."""
    eave = p.get("eave", 0.14)
    prof = [tuple(q) for q in p.get("profile") or
            [(.5 * (1 - u), eave + (1 - eave) * u) for u in (0, .25, .5, .75, 1)]]
    bays, sub = max(1, int(p.get("bays", 3))), max(2, int(p.get("sub", 4)))
    sag, droop, belly = p.get("sag", 0.09), p.get("droop", 0.1), p.get("belly", 0.07)
    wob, seed, flare = p.get("wobble", 0.05), p.get("seed", 1), p.get("flare", 0.06)
    endb, trestle = p.get("end", 0.11), p.get("trestle", True)
    lump, door = p.get("lump", 0.025), p.get("door", 0.13)
    pole, poke = p.get("pole", 0.08), p.get("poke", 0.16)
    a = .5 - endb                                   # the end ribs stand at x = ±a
    m = len(prof)
    nst = bays * sub + 1
    v, f, s = [], [], []
    rings = []
    for i in range(nst):
        x = -a + 2 * a * i / (nst - 1)
        ph = (i % sub) / sub                         # 0 at a rib, rising mid-bay
        dip = math.sin(math.pi * ph)
        dr = droop * math.sin(math.pi * i / (nst - 1))
        pts = []
        for side in (-1, 1):
            half = []
            for j, (y, z) in enumerate(prof[:-1]):
                u = j / (m - 1)                      # 0 at the eave, 1 at the crown
                slope = math.sin(math.pi * u)
                zz = z - belly * slope - sag * dip * slope - dr * u
                yy = y
                if j == 0:                           # the eave line wanders in and out, up and down
                    yy += wob * _jit(seed, i * 7 + (side + 1))
                    zz += wob * _jit(seed, i * 11 + side + 5)
                else:                                # and the hide is lumpy, never a plane
                    zz += lump * _jit(seed, i * 17 + j * 5 + side + 3)
                half.append((side * yy, max(zz, 0.0)))
            y0 = side * (prof[0][0] * (1 + flare) + wob * _jit(seed, i * 13 + side + 9))
            half.insert(0, (y0, 0.0))                # the skirt's foot on the ground
            pts.append(half)
        crown = (0.0, prof[-1][1] - droop * math.sin(math.pi * i / (nst - 1)))
        ring = pts[0] + [crown] + list(reversed(pts[1]))
        rings.append([(x, 0, y, 0, z, 0) for y, z in ring])
    k = len(rings[0])
    for r in rings:
        v += r
    for i in range(nst - 1):
        b0, b1 = i * k, (i + 1) * k
        for j in range(k - 1):
            f.append((b0 + j, b1 + j, b1 + j + 1, b0 + j + 1))
            s.append(1)
    for i, sx in ((0, -1), (nst - 1, 1)):            # the ends: hide pulled round, bellied out
        r = rings[i]
        c = len(v)
        v.append((sx * (a + endb), 0, 0, 0, r[k // 2][4] * 0.32, 0))
        b = i * k
        tri = [(b + j, b + j + 1, c) for j in range(k - 1)]
        # the foot across the end: closed at the -w end; at the +w end a low door, ``door`` of d
        # wide, with the hide either side of it pegged down
        if sx < 0 or door <= 0:
            tri.append((b + k - 1, b, c))
        else:
            dl, dr = len(v), len(v) + 1
            v += [(sx * (a + endb * .7), 0, -door / 2, 0, 0, 0), (sx * (a + endb * .7), 0, door / 2, 0, 0, 0)]
            tri += [(b, dl, c), (dr, b + k - 1, c)]
        for t in tri:
            f.append(t if sx < 0 else tuple(reversed(t)))
            s.append(1)
    if trestle:
        zc = prof[-1][1]
        yt = -prof[0][0] * poke / zc * (1 + flare)  # a leg's tip, past the crossing
        # pole thickness in metres (fill rows, built at their real size), or with ``pole_share``
        # as a share of w, d and h (scatter and economy prototypes, built at 1 x 1 x 1, where
        # metre offsets are dropped)
        q = p.get("pole_share")
        def X(base, m):
            return (base + (m / pole * q if q else 0), 0 if q else m)
        h2 = pole / 2
        sq = ((-h2, -h2), (h2, -h2), (h2, h2), (-h2, h2))
        for sx in (-1, 1):
            for side in (-1, 1):
                yb = side * prof[0][0] * (1 + flare)
                ra = [X(sx * a, dx) + X(yb, dy) + (0, 0) for dx, dy in sq]
                rb = [X(sx * a, dx) + X(side * yt, dy) + (zc + poke, 0) for dx, dy in sq]
                _prism(v, f, s, ra, rb, 0)
        for i in range(nst - 1):                     # the ridge-pole, on the drooping crown
            xa = -a - (endb * .6 if i == 0 else 0) + 2 * a * i / (nst - 1)
            xb = -a + 2 * a * (i + 1) / (nst - 1) + (endb * .6 if i == nst - 2 else 0)
            za = rings[i][k // 2][4]
            zb = rings[i + 1][k // 2][4]
            ra = [(xa, 0) + X(0, dy) + X(za, dz) for dy, dz in ((-h2, 0), (h2, 0), (h2, pole), (-h2, pole))]
            rb = [(xb, 0) + X(0, dy) + X(zb, dz) for dy, dz in ((-h2, 0), (h2, 0), (h2, pole), (-h2, pole))]
            _prism(v, f, s, ra, rb, 0)
    return v, f, s


def _proto_kiln(p):
    """A kiln or furnace: a round clay body narrowing to an open-topped flue."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(1, 0), (1, .5), (.75, .8), (.38, .92), (.38, 1)], int(p.get("seg", 12)), 0)
    return v, f, s


def _proto_slipway(p):
    """A ramp rising along w from ``low`` of h at its foot to h; its top face is slot 1."""
    lo = p.get("low", 0.1)
    v = _ring(.5, 0, .5, 0, 0, 0)
    v += [(-.5, 0, -.5, 0, lo, 0), (.5, 0, -.5, 0, 1, 0), (.5, 0, .5, 0, 1, 0), (-.5, 0, .5, 0, lo, 0)]
    return v, [(4, 5, 6, 7), (3, 2, 1, 0)] + _walls([0, 1, 2, 3], [4, 5, 6, 7]), [1, 0, 0, 0, 0, 0]


def _proto_figure(p):
    """A standing person: a body (slot 0) and a head (slot 1)."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(.6, 0), (.75, .45), (1, .72), (.5, .8)], 8, 0)
    _lathe(v, f, s, [(.35, .82), (.5, .9), (0, 1)], 8, 1)
    return v, f, s


def _proto_smoke(p):
    """A column of smoke widening as it rises."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(.25, 0), (.55, .35), (.9, .7), (1, .88), (0, 1)], int(p.get("seg", 10)), 0)
    return v, f, s


def _proto_puff(p):
    """One rounded puff of smoke or steam, a squat ball; a plume is several, growing and
    drifting. A single column that widens to a flat top reads as a funnel."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(.35, 0), (.8, .12), (1, .4), (.92, .68), (.55, .92), (0, 1)], int(p.get("seg", 10)), 0)
    return v, f, s


def _proto_post(p):
    """A bollard, a stump or a marker post."""
    v, f, s = [], [], []
    _lathe(v, f, s, [(1, 0), (1, .85), (.8, 1)], int(p.get("seg", 8)), 0)
    return v, f, s


def _proto_sheerlegs(p):
    """Two legs splayed along w and meeting at the top, for lifting a mast or a stone."""
    v, f, s = [], [], []
    for x, xi in ((-.5, -.4), (.5, .4)):
        _tetra(v, f, s, [(x, 0, 0, 0, 0, 0), (xi, 0, .12, 0, 0, 0), (xi, 0, -.12, 0, 0, 0),
                         (0, 0, 0, 0, 1, 0)], 0)
    return v, f, s


def _proto_beast(p):
    """A four-legged beast facing +w: body, neck and head, legs; with ``pack`` a load slung
    across its back (slot 1)."""
    v, f, s = [], [], []
    _closed_box(v, f, s, (-.42, 0), (.28, 0), (-.3, 0), (.3, 0), (.42, 0), (.82, 0), 0)
    _closed_box(v, f, s, (.28, 0), (.5, 0), (-.14, 0), (.14, 0), (.62, 0), (1, 0), 0)
    for cx in (-.34, .2):
        for y0, y1 in ((-.28, -.16), (.16, .28)):
            _closed_box(v, f, s, (cx - .05, 0), (cx + .05, 0), (y0, 0), (y1, 0), (0, 0), (.42, 0), 0)
    if p.get("pack"):
        _closed_box(v, f, s, (-.3, 0), (.15, 0), (-.5, 0), (.5, 0), (.6, 0), (.9, 0), 1)
    return v, f, s


def _proto_cart(p):
    """A two-wheeled cart facing +w: eight-sided wheels, a bed, shafts and a load (slot 1)."""
    v, f, s = [], [], []
    oc = _octagon()
    for y0, y1 in ((-.5, -.4), (.4, .5)):
        ring = [(.22 * c, .32 + .32 * sn) for c, sn in oc]
        _prism(v, f, s, [(x, 0, y0, 0, z, 0) for x, z in ring], [(x, 0, y1, 0, z, 0) for x, z in ring], 0)
    _closed_box(v, f, s, (-.45, 0), (.35, 0), (-.38, 0), (.38, 0), (.36, 0), (.52, 0), 0)
    for y0, y1 in ((-.3, -.25), (.25, .3)):
        _closed_box(v, f, s, (.35, 0), (.5, 0), (y0, 0), (y1, 0), (.42, 0), (.48, 0), 0)
    _closed_box(v, f, s, (-.4, 0), (.3, 0), (-.33, 0), (.33, 0), (.52, 0), (1, 0), 1)
    return v, f, s


def _proto_scaffold(p):
    """Poles at four corners, ledgers and a plank deck (slot 1) at each of ``levels``."""
    lv = max(1, int(p.get("levels", 3)))
    v, f, s = [], [], []
    for x in (-.48, .48):
        for y in (-.48, .48):
            _closed_box(v, f, s, (x - .02, 0), (x + .02, 0), (y - .02, 0), (y + .02, 0), (0, 0), (1, 0), 0)
    for k in range(1, lv + 1):
        z = k / lv
        for y in (-.48, .48):
            _closed_box(v, f, s, (-.5, 0), (.5, 0), (y - .015, 0), (y + .015, 0), (z - .03, 0), (z, 0), 0)
        _closed_box(v, f, s, (-.46, 0), (.46, 0), (-.3, 0), (.3, 0), (z - .06, 0), (z - .04, 0), 1)
    return v, f, s


# ── roofed buildings with eaves (kit v5.1) ────────────────────────────────────────────────
# A box under a flush roof reads as a block at eye height: the eave line is the wall line, so
# nothing breaks the silhouette. A vernacular building has low walls, a roof thick enough to
# see (thatch, turf, bark, planks) and eaves that run out past the walls and drop below the
# wall head, throwing a shadow band across the wall. ``house`` draws that, in shares only, so it
# serves the fill, a named point and an instanced work-yard prototype alike.

def _proto_house(p):
    """Walls (slot 0) under a roof slab (slot 1). ``roof`` is ``gable`` (a ridge along w) or
    ``lean`` (one pitch, high at the +d side). ``eave`` is the wall head as a share of h (for a
    lean roof, the front wall's; the back wall rises to the roof). ``over`` is how far the eaves
    run out past the long walls, a share of d; ``gable_over`` past the end walls, a share of w;
    ``thick`` the roof's depth, a share of h. The eaves follow the pitch down past the wall head,
    and the whole stays within h at the ridge. Closed, so it can be instanced."""
    roof = p.get("roof", "gable")
    eave, o, g = p.get("eave", 0.5), p.get("over", 0.14), p.get("gable_over", 0.05)
    t = p.get("thick", 0.08)
    top = 1.0 - t                                    # the roof's underside at the ridge (back)
    v, f, s = [], [], []
    _closed_box(v, f, s, (-.5, 0), (.5, 0), (-.5, 0), (.5, 0), (0, 0), (eave, 0), 0)
    xa, xb = -.5 - g, .5 + g
    if roof == "lean":
        # the back wall above the front wall's head, as a wedge along w
        _prism(v, f, s, [(-.5, 0, y, 0, z, 0) for y, z in ((-.5, eave), (.5, eave), (.5, top))],
               [(.5, 0, y, 0, z, 0) for y, z in ((-.5, eave), (.5, eave), (.5, top))], 0)
        k = (top - eave)                             # the underside's rise across d
        zf = max(eave - k * o, 0.12)                 # the front eave, run out and dropped
        zb = top + k * o
        prof = [(-.5 - o, zf), (.5 + o, zb), (.5 + o, zb + t), (-.5 - o, zf + t)]
    else:
        # the gable ends above the wall head, as a triangular prism along w
        tri = ((-.5, eave), (.5, eave), (0, top))
        _prism(v, f, s, [(-.5, 0, y, 0, z, 0) for y, z in tri],
               [(.5, 0, y, 0, z, 0) for y, z in tri], 0)
        ze = max(eave - 2 * (top - eave) * o, 0.12)  # the eave, run out and dropped
        prof = [(-.5 - o, ze), (-.5 - o, ze + t), (0, 1.0), (.5 + o, ze + t), (.5 + o, ze), (0, top)]
    _prism(v, f, s, [(xa, 0, y, 0, z, 0) for y, z in prof], [(xb, 0, y, 0, z, 0) for y, z in prof], 1)
    return v, f, s


def _arch_bridge(p):
    """A stone arch bridge spanning w, its roadway d wide: solid abutments at either end, a
    segmental arch between them whose crown is ``rise`` of h, the deck at h, and a parapet
    (slot 1) ``par`` of h high and ``pt`` of d thick along each side. Spans water, so the
    underside of the arch is drawn and the abutments are closed; the foot is open."""
    rise, par, pt, ab = p.get("rise", 0.62), p.get("par", 0.3), p.get("pt", 0.09), p.get("abut", 0.16)
    n = int(p.get("seg", 10))
    xs = [-.5, -.5 + ab] + [-.5 + ab + (1 - 2 * ab) * k / n for k in range(1, n)] + [.5 - ab, .5]
    def under(x):                                    # the intrados: 0 at the abutments, rise at the crown
        if x <= -.5 + ab or x >= .5 - ab:
            return 0.0
        t = (x + .5 - ab) / (1 - 2 * ab)
        return rise * math.sin(math.pi * t) ** 0.8
    if p.get("hump") or p.get("ring"):
        return _humped_bridge(p, xs, under)
    v, f, s = [], [], []
    for x in xs:
        z = under(x)
        v += [(x, 0, -.5, 0, z, 0), (x, 0, .5, 0, z, 0), (x, 0, -.5, 0, 1, 0), (x, 0, .5, 0, 1, 0)]
    for k in range(len(xs) - 1):
        a, b = 4 * k, 4 * (k + 1)
        f += [(a, b, b + 2, a + 2),                 # the -d face (spandrel)
              (b + 1, a + 1, a + 3, b + 3),         # the +d face
              (a + 2, b + 2, b + 3, a + 3),         # the deck
              (a + 1, b + 1, b, a)]                 # the arch's underside, facing down
        s += [0, 0, 0, 0]
    last = 4 * (len(xs) - 1)
    f += [(0, 2, 3, 1), (last + 1, last + 3, last + 2, last)]     # the two ends
    s += [0, 0]
    for y0, y1 in ((-.5, -.5 + pt), (.5 - pt, .5)):
        _closed_box(v, f, s, (-.5, 0), (.5, 0), (y0, 0), (y1, 0), (1, 0), (1 + par, 0), 1)
    return v, f, s


def _humped_bridge(p, xs, under):
    """_arch_bridge with a hump and an arch ring: the roadway climbs from ``1 - hump`` of h at
    each end to h at the crown, so a road can meet it at either end at its own height; the
    parapets follow it; the intrados is ``round`` (an exponent on the sine, 0.5 near a half
    circle); and a band of voussoirs ``ring`` of h deep stands proud of each face (slot 1), so
    the arch reads from the bank as an arch and not as a slot under a slab."""
    hump, ring, par, pt = p.get("hump", 0.0), p.get("ring", 0.0), p.get("par", 0.3), p.get("pt", 0.09)
    rise, ab, rnd_ = p.get("rise", 0.62), p.get("abut", 0.16), p.get("round", 0.8)
    proud = p.get("proud", 0.12)                     # metres the ring stands off the face
    def deck(x):                                     # a smooth hump: level-ish at the crown
        return 1.0 - hump * (1.0 - math.cos(math.pi * x))
    def intra(x):
        if x <= -.5 + ab or x >= .5 - ab:
            return 0.0
        t = (x + .5 - ab) / (1 - 2 * ab)
        return min(rise * math.sin(math.pi * t) ** rnd_, deck(x) - par * 0.5)
    v, f, s = [], [], []
    for x in xs:
        z, top = intra(x), deck(x)
        v += [(x, 0, -.5, 0, z, 0), (x, 0, .5, 0, z, 0), (x, 0, -.5, 0, top, 0), (x, 0, .5, 0, top, 0)]
    for k in range(len(xs) - 1):
        a, b = 4 * k, 4 * (k + 1)
        f += [(a, b, b + 2, a + 2), (b + 1, a + 1, a + 3, b + 3), (a + 2, b + 2, b + 3, a + 3), (a + 1, b + 1, b, a)]
        s += [0, 0, 0, 0]
    last = 4 * (len(xs) - 1)
    f += [(0, 2, 3, 1), (last + 1, last + 3, last + 2, last)]
    s += [0, 0]
    for y0, y1 in ((-.5, -.5 + pt), (.5 - pt, .5)):              # the parapets, on the hump
        b0 = len(v)
        for x in xs:
            top = deck(x)
            v += [(x, 0, y0, 0, top, 0), (x, 0, y1, 0, top, 0), (x, 0, y1, 0, top + par, 0), (x, 0, y0, 0, top + par, 0)]
        for k in range(len(xs) - 1):
            a, b = b0 + 4 * k, b0 + 4 * (k + 1)
            f += [(a, b, b + 3, a + 3), (b + 1, a + 1, a + 2, b + 2), (a + 3, b + 3, b + 2, a + 2)]
            s += [1, 1, 1]
        e = b0 + 4 * (len(xs) - 1)
        f += [(b0, b0 + 3, b0 + 2, b0 + 1), (e + 1, e + 2, e + 3, e)]
        s += [1, 1]
    if ring:
        arch = [x for x in xs if -.5 + ab <= x <= .5 - ab]
        for sy, y in ((-1, -.5), (1, .5)):                       # the voussoirs on each face
            b0 = len(v)
            for x in arch:
                z = intra(x)
                zt = min(z + ring, deck(x) - 0.02)
                v += [(x, 0, y, sy * proud, z, 0), (x, 0, y, sy * proud, zt, 0),
                      (x, 0, y, 0, z, 0), (x, 0, y, 0, zt, 0)]
            for k in range(len(arch) - 1):
                a, b = b0 + 4 * k, b0 + 4 * (k + 1)
                face = (a, b, b + 1, a + 1) if sy < 0 else (b, a, a + 1, b + 1)
                f += [face, (a, a + 2, b + 2, b) if sy < 0 else (b, b + 2, a + 2, a),
                      (a + 1, b + 1, b + 3, a + 3) if sy < 0 else (b + 1, a + 1, a + 3, b + 3)]
                s += [1, 1, 1]
    return v, f, s


# ── street and workshop props (v8): shares only, like every scatter prototype ──
def _proto_heap(p):
    """A heap of lumps: a low uneven cone with ``lumps`` pieces half sunk in it. ``seed`` picks which."""
    seed, n, m = int(p.get("seed", 1)), 14, int(p.get("lumps", 60))
    rnd = lambda k: (math.sin(seed * 12.9898 + k * 78.233) * 43758.5453) % 1.0
    top = lambda r: .74 * (1 - r) ** 1.15                        # the cone's height at a share of its radius
    v, f, s = [], [], []
    _lathe(v, f, s, [(.94, 0), (.72, top(.76)), (.45, top(.48)), (.2, top(.22)), (0, .7)], n, 0)
    for k in range(m):
        r, a, big = .9 * math.sqrt(rnd(3 * k)), 2 * math.pi * rnd(3 * k + 1), (.05 + .07 * rnd(3 * k + 2)) * float(p.get("size", 1.0))
        cx, cy, cz = .5 * r * math.cos(a) * .93, .5 * r * math.sin(a) * .93, top(r)
        t, b, f0 = a + 6 * rnd(k + 500), len(v), len(f)
        pts = [(big * math.cos(t + j * math.pi / 2) * (.7 + .6 * rnd(5 * k + j)), big * math.sin(t + j * math.pi / 2) * (.7 + .6 * rnd(5 * k + j + 9)), 0) for j in range(4)]
        for x, y, z in pts + [(0, 0, 1.5 * big), (0, 0, -1.5 * big)]:
            v.append((max(-.5, min(.5, cx + x)), 0, max(-.5, min(.5, cy + y)), 0, max(0.0, min(1.0, cz + z)), 0))
        for j in range(4):
            i = (j + 1) % 4
            f += [(b + j, b + i, b + 4), (b + i, b + j, b + 5)]
            s += [1, 1]
        _orient(v, f, s, f0)
    return v, f, s


def _proto_anvil(p):
    """An anvil (slot 1) on its stump: a foot, a waist, a face and a tapering horn along +w."""
    v, f, s = [], [], []
    _lathe_at(v, f, s, [(1, 0), (.94, .5), (.97, .58)], 10, 0, -.06, 0, .62, 1.0)
    for x0, x1, y, z0, z1 in ((-.3, .18, .26, .58, .66), (-.2, .08, .15, .66, .8), (-.36, .2, .2, .8, 1.0)):
        _closed_box(v, f, s, (x0, 0), (x1, 0), (-y, 0), (y, 0), (z0, 0), (z1, 0), 1)
    _prism(v, f, s, [(.2, 0, y, 0, z, 0) for y, z in ((-.2, .84), (.2, .84), (.2, 1), (-.2, 1))],
           [(.5, 0, y, 0, z, 0) for y, z in ((-.03, .96), (.03, .96), (.03, 1), (-.03, 1))], 1)
    return v, f, s


def _proto_bellows(p):
    """A forge bellows on its frame: two boards (slot 0) hinged at the nozzle, pleated hide between (slot 1)."""
    v, f, s = [], [], []
    for x in (-.42, .1):
        for y in (-.4, .4):
            _closed_box(v, f, s, (x - .04, 0), (x + .04, 0), (y - .06, 0), (y + .06, 0), (0, 0), (.5, 0), 0)
    _closed_box(v, f, s, (-.5, 0), (.22, 0), (-.5, 0), (.5, 0), (.45, 0), (.52, 0), 0)
    n = max(1, int(p.get("pleats", 4)))
    for k in range(2 * n):                                     # each pleat goes out and in again
        a, b = k / (2.0 * n), (k + 1) / (2.0 * n)
        ya, yb = ((.36, .46) if k % 2 == 0 else (.46, .36))
        ring = lambda t, y: [(-.46, 0, -y, 0, .52 + .4 * t, 0), (-.46, 0, y, 0, .52 + .4 * t, 0),
                             (.2, 0, y * .5, 0, .52 + .1 * t, 0), (.2, 0, -y * .5, 0, .52 + .1 * t, 0)]
        _prism(v, f, s, ring(a, ya), ring(b, yb), 1)
    _prism(v, f, s, [(-.5, 0, -.5, 0, .92, 0), (-.5, 0, .5, 0, .92, 0), (.22, 0, .3, 0, .62, 0), (.22, 0, -.3, 0, .62, 0)],
           [(-.5, 0, -.5, 0, 1, 0), (-.5, 0, .5, 0, 1, 0), (.22, 0, .3, 0, .68, 0), (.22, 0, -.3, 0, .68, 0)], 0)
    _prism(v, f, s, [(.2, 0, y, 0, z, 0) for y, z in ((-.12, .48), (.12, .48), (.12, .64), (-.12, .64))],
           [(.5, 0, y, 0, z, 0) for y, z in ((-.05, .5), (.05, .5), (.05, .58), (-.05, .58))], 0)
    return v, f, s


def _proto_trough(p):
    """A trough hewn from one piece, standing on two blocks, and what it holds (slot 1)."""
    v, f, s = [], [], []
    for x in (-.34, .34):
        _closed_box(v, f, s, (x - .07, 0), (x + .07, 0), (-.42, 0), (.42, 0), (0, 0), (.18, 0), 0)
    _closed_box(v, f, s, (-.5, 0), (.5, 0), (-.5, 0), (.5, 0), (.18, 0), (.36, 0), 0)
    for x0, x1, y0, y1 in ((-.5, .5, -.5, -.36), (-.5, .5, .36, .5), (-.5, -.43, -.36, .36), (.43, .5, -.36, .36)):
        _closed_box(v, f, s, (x0, 0), (x1, 0), (y0, 0), (y1, 0), (.36, 0), (1, 0), 0)
    _closed_box(v, f, s, (-.43, 0), (.43, 0), (-.36, 0), (.36, 0), (.36, 0), (float(p.get("full", .85)), 0), 1)
    return v, f, s


def _proto_barrel(p):
    """A staved barrel, bellied, with four hoops standing proud (slot 1) and a head set below the rim."""
    n = int(p.get("seg", 14))
    belly = lambda z: .8 + .16 * (1 - (2 * z - 1) ** 2)
    v, f, s = [], [], []
    _lathe(v, f, s, [(belly(z), z) for z in (0, .2, .35, .5, .65, .8, 1)] + [(.72, 1), (.72, .95)], n, 0)
    for z in (.06, .27, .68, .89):
        a, b = belly(z), belly(z + .05)
        _lathe(v, f, s, [(a - .02, z), (a + .035, z), (b + .035, z + .05), (b - .02, z + .05)], n, 1)
    return v, f, s


def _proto_basket(p):
    """A woven basket, its courses stepping in and out, heaped with something (slot 1)."""
    n, v, f, s = int(p.get("seg", 12)), [], [], []
    prof = []
    for k in range(7):
        z = k / 7.5
        r = .66 + .3 * z ** .7
        prof += [(r, z), (r + .035, z + .06)]
    top = prof[-1][0]
    _lathe(v, f, s, prof + [(top, .93), (top - .1, .93), (top - .1, .8)], n, 0)
    _lathe(v, f, s, [(top - .12, .78), (top - .14, .9), (.35, .98), (0, 1)], n, 1)
    return v, f, s


def _proto_pot(p):
    """A thrown pot: a narrow foot, a shoulder, a neck and a turned-out lip, dark inside (slot 1)."""
    n, v, f, s = int(p.get("seg", 14)), [], [], []
    _lathe(v, f, s, [(.42, 0), (.72, .16), (.96, .42), (1, .58), (.86, .75), (.52, .87), (.46, .92), (.6, 1), (.5, 1), (.38, .92)], n, 0)
    _lathe(v, f, s, [(.37, .915), (.37, .925)], n, 1)
    return v, f, s


def _proto_bench(p):
    """A plank bench on two splayed trestles."""
    v, f, s = [], [], []
    _closed_box(v, f, s, (-.5, 0), (.5, 0), (-.5, 0), (.5, 0), (.86, 0), (1, 0), 0)
    for x in (-.38, .38):
        for y in (-1, 1):
            _prism(v, f, s, [(x + a, 0, .44 * y + b, 0, 0, 0) for a, b in ((-.025, -.06), (.025, -.06), (.025, .06), (-.025, .06))],
                   [(x + a, 0, .24 * y + b, 0, .86, 0) for a, b in ((-.025, -.06), (.025, -.06), (.025, .06), (-.025, .06))], 0)
        _closed_box(v, f, s, (x - .02, 0), (x + .02, 0), (-.34, 0), (.34, 0), (.38, 0), (.5, 0), 0)
    return v, f, s


def _proto_hanging_cloth(p):
    """Cloths (slot 1) over a sagging line between two posts; ``n`` of them, each falling in folds."""
    v, f, s = [], [], []
    for x in (-.49, .49):
        _closed_box(v, f, s, (x - .01, 0), (x + .01, 0), (-.1, 0), (.1, 0), (0, 0), (1, 0), 0)
    sag = lambda x: .95 - .08 * (1 - (x / .48) ** 2)
    xs = [-.48 + .96 * k / 8 for k in range(9)]
    for a, b in zip(xs, xs[1:]):                               # the line itself
        sq = ((-.02, -.006), (.02, -.006), (.02, .006), (-.02, .006))
        _prism(v, f, s, [(a, 0, y, 0, sag(a) + z, 0) for y, z in sq], [(b, 0, y, 0, sag(b) + z, 0) for y, z in sq], 0)
    n = max(1, int(p.get("n", 3)))
    for i in range(n):
        x0, x1 = -.45 + .9 * i / n + .02, -.45 + .9 * (i + 1) / n - .02
        drop, m = (.55, .72, .48, .64)[i % 4], 12
        for k in range(m):
            a, b = x0 + (x1 - x0) * k / m, x0 + (x1 - x0) * (k + 1) / m
            fold = lambda x: .34 * math.sin((x - x0) / (x1 - x0) * 5 * math.pi + i)
            row = lambda x, q: [(x, 0, q * fold(x) - .05, 0, 0, 0), (x, 0, q * fold(x) + .05, 0, 0, 0)]
            zt, zb = (sag(a) + sag(b)) / 2, (sag(a) + sag(b)) / 2 - drop
            quad = lambda q, z: [(t[0], 0, t[2], 0, z, 0) for t in (row(a, q)[0], row(b, q)[0], row(b, q)[1], row(a, q)[1])]
            _prism(v, f, s, quad(1.0, zb), quad(.1, zt), 1)
    return v, f, s


ARCHETYPES = {
    "turfhouse": _arch_turfhouse, "stack": _arch_stack,
    "box": _arch_box, "pyramid": _arch_pyramid, "house": _proto_house, "bridge": _arch_bridge,
    "pitched": lambda p: _gabled(p, False), "hipped": lambda p: _gabled(p, True),
    "parapet": _arch_parapet, "courtyard": _arch_courtyard, "stepped": _arch_stepped,
    "roundhouse": _arch_roundhouse, "leanto": _arch_leanto, "awning": _arch_awning,
    "dock": _arch_dock,
    # scatter prototypes (v3)
    "conifer": _proto_conifer, "broadleaf": _proto_broadleaf, "palm": _proto_palm,
    "shrub": _proto_shrub, "reeds": _proto_reeds, "hull": _proto_hull, "rack": _proto_rack,
    "stone_stack": _proto_stone_stack, "fire_pit": _proto_fire_pit, "boulder": _proto_boulder,
    # work-yard prototypes (v5)
    "fence_run": _proto_fence_run, "cargo_stack": _proto_cargo_stack, "log_pile": _proto_log_pile,
    "sledge": _proto_sledge, "mound": _proto_mound, "kiln": _proto_kiln, "slipway": _proto_slipway,
    "figure": _proto_figure, "smoke": _proto_smoke, "puff": _proto_puff, "post": _proto_post,
    "sheerlegs": _proto_sheerlegs,
    "beast": _proto_beast, "cart": _proto_cart, "scaffold": _proto_scaffold,
    # street and workshop props (v8)
    "heap": _proto_heap, "anvil": _proto_anvil, "bellows": _proto_bellows, "trough": _proto_trough, "barrel": _proto_barrel,
    "basket": _proto_basket, "pot": _proto_pot, "bench": _proto_bench, "hanging_cloth": _proto_hanging_cloth,
}
SCATTER_PROTOS = ("conifer", "broadleaf", "palm", "shrub", "reeds", "hull", "rack",
                  "stone_stack", "fire_pit", "boulder", "heap", "anvil", "bellows", "trough", "barrel", "basket",
                  "pot", "bench", "hanging_cloth")
YARD_PROTOS = ("fence_run", "cargo_stack", "log_pile", "sledge", "mound", "kiln", "slipway",
               "figure", "smoke", "post", "sheerlegs", "beast", "cart", "scaffold")
# slack pole-frame shelters, registered apart from the table above so a sibling
# branch adding archetypes there does not collide with this one
ARCHETYPES["hide_shelter"] = _arch_hide_shelter


def archetype(shape, params=None):
    """(vertices, faces, slots) for a fill class's shape and params; KeyError for an unknown one."""
    return ARCHETYPES[shape](params or {})
# ── end archetypes ──────────────────────────────────────────────────────────────────────

# ── render rules (pure Python: no bpy, no numpy; site_scene_kit execs this section alone) ──
# What ``render.output``, ``render.frames`` and a keyed camera or sun mean, in one place, so the
# spec side refuses a bad block before a render box ever sees it. Every refusal is a ValueError.

# pass name in the spec -> the view-layer switches it turns on ("cycles." = the Cycles half)
RENDER_PASSES = {
    "depth": ("use_pass_z",), "mist": ("use_pass_mist",), "normal": ("use_pass_normal",),
    "position": ("use_pass_position",), "uv": ("use_pass_uv",), "vector": ("use_pass_vector",),
    "diffuse": ("use_pass_diffuse_direct", "use_pass_diffuse_indirect", "use_pass_diffuse_color"),
    "glossy": ("use_pass_glossy_direct", "use_pass_glossy_indirect", "use_pass_glossy_color"),
    "transmission": ("use_pass_transmission_direct", "use_pass_transmission_indirect",
                     "use_pass_transmission_color"),
    "volume": ("cycles.use_pass_volume_direct", "cycles.use_pass_volume_indirect"),
    "emission": ("use_pass_emit",), "environment": ("use_pass_environment",),
    "ao": ("use_pass_ambient_occlusion",),
}
DEFAULT_PASSES = ("depth", "normal", "position", "diffuse", "glossy", "emission", "mist")
CRYPTOMATTES = ("object", "material", "asset")
EXR_CODECS = ("ZIP", "ZIPS", "PIZ", "DWAA", "DWAB", "RLE", "NONE")
EXR_COLORSPACES = ("ACEScg", "Linear Rec.709")
KEY_INTERP = ("linear", "smooth", "hold")


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _names(block, key, default, known):
    got = block.get(key, default)
    if not isinstance(got, (list, tuple)) or any(not isinstance(n, str) for n in got):
        raise ValueError("render.output.%s must be a list of names" % key)
    bad = sorted(set(got) - set(known))
    if bad:
        raise ValueError("render.output.%s: unknown %s (known: %s)"
                         % (key, ", ".join(bad), ", ".join(known)))
    return [n for n in known if n in got]


def output_config(render):
    """``render.output`` with its defaults filled in. Without the block: the 8-bit PNG."""
    o = render.get("output")
    if o is None:
        return {"format": "PNG"}
    if not isinstance(o, dict):
        raise ValueError("render.output must be an object")
    fmt = str(o.get("format", "EXR")).upper()
    if fmt not in ("PNG", "EXR"):
        raise ValueError("render.output.format must be PNG or EXR, not %r" % o.get("format"))
    known = {"format"} if fmt == "PNG" else {"format", "depth", "codec", "colorspace", "passes",
                                             "cryptomatte", "preview"}
    extra = sorted(set(o) - known)
    if extra:
        raise ValueError("render.output: %s not read with format %s" % (", ".join(extra), fmt))
    if fmt == "PNG":
        return {"format": "PNG"}
    c = {"format": "EXR", "depth": o.get("depth", "half"), "codec": str(o.get("codec", "ZIP")).upper(),
         "colorspace": o.get("colorspace", "ACEScg"),
         "passes": _names(o, "passes", DEFAULT_PASSES, tuple(RENDER_PASSES)),
         "cryptomatte": _names(o, "cryptomatte", CRYPTOMATTES, CRYPTOMATTES),
         "preview": o.get("preview", False)}
    for key, ok in (("depth", ("half", "float")), ("codec", EXR_CODECS),
                    ("colorspace", EXR_COLORSPACES), ("preview", (True, False))):
        if c[key] not in ok:
            raise ValueError("render.output.%s must be one of %s, not %r"
                             % (key, ", ".join(map(str, ok)), c[key]))
    if "vector" in c["passes"] and render.get("motion_blur"):
        raise ValueError("render.output: Cycles writes no vector pass with motion_blur on; drop one")
    return c


def frame_config(spec):
    """{"frames": [first, last] or None, "fps", "shutter": None or frames}, every keyed camera and
    the sun checked on the way."""
    r = spec.get("render") or {}
    fr = r.get("frames")
    if fr is not None and (not isinstance(fr, (list, tuple)) or len(fr) != 2
                           or any(not isinstance(f, int) or isinstance(f, bool) for f in fr)
                           or not 0 <= fr[0] <= fr[1]):
        raise ValueError("render.frames must be [first, last], whole numbers from 0 up")
    fps = r.get("fps", 24)
    if not _number(fps) or fps < 1:
        raise ValueError("render.fps must be a number from 1 up, not %r" % (fps,))
    mb, shutter = r.get("motion_blur"), None
    if mb:
        shutter = mb.get("shutter", 0.5) if isinstance(mb, dict) else 0.5
        if not _number(shutter) or not 0 < shutter <= 1:
            raise ValueError("render.motion_blur.shutter is in frames, above 0 and at most 1")
        if fr is None:
            raise ValueError("render.motion_blur needs render.frames")
    for c in spec.get("cameras", []):
        check_keys("camera %s" % c["name"], c, camera_fields(c))
    sun = spec.get("sun") or {}
    if ("date" in sun or "hour" in sun) and not ("azimuth_deg" in sun and "elevation_deg" in sun):
        raise ValueError("sun: a date and hour still need site_scene_kit.resolve_sun to turn them "
                         "into azimuth_deg and elevation_deg")
    check_keys("sun", sun, SUN_FIELDS)
    if not _number(r.get("exposure", 0.0)) or abs(r.get("exposure", 0.0)) > 20:
        raise ValueError("render.exposure is in stops, from -20 to 20")
    return {"frames": list(fr) if fr is not None else None, "fps": fps, "shutter": shutter}


def frames_arg(text, frames):
    """``--frames a-b`` (or one frame, ``a``) as [a, b], inside the spec's own range."""
    if frames is None:
        raise ValueError("--frames: the job has no render.frames")
    a, _, b = text.partition("-")
    try:
        got = [int(a), int(b or a)]
    except ValueError:
        raise ValueError("--frames wants a-b, not %r" % text)
    if not frames[0] <= got[0] <= got[1] <= frames[1]:
        raise ValueError("--frames %s is not inside the job's %d-%d" % (text, frames[0], frames[1]))
    return got


# ``world.sky``: 1 is a clear day's air, aerosol and ozone; strength scales the sky's own units
# to the kit's sun lamp, whose energy is 7 for a clear overhead sun (site_scene_kit.clear_sun).
SKY_DEFAULTS = {"air": 1.0, "aerosol": 1.0, "ozone": 1.0, "altitude_m": 0.0, "strength": 7.0 / 131.1}


def sky_config(world):
    """``world.sky`` with its defaults filled in, or None without one."""
    sky = world.get("sky")
    if sky is None:
        return None
    if not isinstance(sky, dict):
        raise ValueError("world.sky must be an object")
    if world.get("hdri"):
        raise ValueError("world has both a sky and an hdri; keep one")
    extra = sorted(set(sky) - set(SKY_DEFAULTS))
    if extra:
        raise ValueError("world.sky: a sky has no %s (known: %s)" % (", ".join(extra), ", ".join(SKY_DEFAULTS)))
    c = dict(SKY_DEFAULTS, **sky)
    for k, v in c.items():
        if not _number(v) or v < 0 or (k in ("air", "aerosol", "ozone") and v > 10):
            raise ValueError("world.sky.%s is out of range: %r" % (k, v))
    return c


# What hangs in the air (kit v8): ``volumes``, baked to OpenVDB by site_volumes.py, and ``fires``.
VOLUME_FIELDS = {
    "plume": {"at": None, "radius_m": 0.6, "height_m": 40.0, "rise_ms": 2.5, "wind_ms": (1.5, 0.0), "spread": 0.18,
              "density": 1.2, "turbulence": 0.7, "voxel_m": None, "color": "#b9b4ac", "seed": 1},
    "haze": {"bounds": None, "base": 0.0, "visibility_m": 8000.0, "falloff_m": 60.0, "patchy": 0.35,
             "color": "#e8ecf0", "seed": 1},
}
FIRE_FIELDS = {"at": None, "lumens": None, "temperature_k": 1900.0, "size_m": 0.3, "flicker": 0.25,
               "ember_m": 0.0, "seed": 1}
LUMEN_WATTS = 7.0 / 1e5            # the kit's sun, energy 7, is a 100,000 lux noon; lamps share its scale


def _fields(who, item, known, extra=()):
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) \
            or not item["name"] or item["name"].strip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"):
        raise ValueError("%s: each needs a name of letters, digits, _ and -" % who)
    who = "%s %s" % (who, item["name"])
    bad = sorted(set(item) - set(known) - {"name", "source"} - set(extra))
    if bad:
        raise ValueError("%s: does not read %s" % (who, ", ".join(bad)))
    v = dict(known, **item)
    for k, n in (("at", 3), ("wind_ms", 2), ("bounds", 4)):
        if k in known and not (isinstance(v[k], (list, tuple)) and len(v[k]) == n and all(map(_number, v[k]))):
            raise ValueError("%s: %s must be %d numbers" % (who, k, n))
    for k in known:
        if k not in ("at", "wind_ms", "bounds", "color", "voxel_m") and not _number(v[k]):
            raise ValueError("%s: %s must be a number, not %r" % (who, k, v[k]))
    for k in ("radius_m", "height_m", "rise_ms", "density", "visibility_m", "falloff_m", "lumens", "size_m"):
        if k in known and v[k] <= 0:
            raise ValueError("%s: %s must be above 0" % (who, k))
    for k in ("turbulence", "patchy", "flicker"):
        if k in known and not 0 <= v[k] < 1:
            raise ValueError("%s: %s runs from 0 up to 1" % (who, k))
    if not isinstance(v["seed"], int) or v["seed"] < 0:
        raise ValueError("%s: seed must be a whole number from 0 up" % who)
    return v


def _unique(who, items):
    names = [v["name"] for v in items]
    if len(set(names)) != len(names):
        raise ValueError("%s: two have the same name" % who)
    return items


def volume_config(spec):
    """``volumes`` with every default filled in."""
    out = []
    for item in spec.get("volumes") or []:
        kind = item.get("kind") if isinstance(item, dict) else None
        if kind not in VOLUME_FIELDS:
            raise ValueError("volumes: kind must be one of %s, not %r" % (", ".join(VOLUME_FIELDS), kind))
        v = _fields("volumes", item, VOLUME_FIELDS[kind], ("kind", "file", "sha256"))
        if kind == "plume":
            if v["voxel_m"] is None:
                v["voxel_m"] = v["radius_m"] / 3.0
            if not _number(v["voxel_m"]) or v["voxel_m"] <= 0 or v["spread"] < 0:
                raise ValueError("volumes %s: voxel_m must be above 0 and spread not below it" % v["name"])
        elif not (v["bounds"][0] < v["bounds"][2] and v["bounds"][1] < v["bounds"][3]):
            raise ValueError("volumes %s: bounds are [e0, n0, e1, n1], the low corner first" % v["name"])
        out.append(v)
    return _unique("volumes", out)


def fire_config(spec):
    """``fires`` with every default filled in."""
    return _unique("fires", [_fields("fires", f, FIRE_FIELDS) for f in spec.get("fires") or []])


def fire_level(fire, seconds):
    """How bright a fire stands at a time, about 1: five sines between 1 and 5 Hz, their rates and
    phases from its seed, so it never repeats within a shot and never jumps."""
    def rnd(k):
        x = math.sin(fire["seed"] * 12.9898 + k * 78.233) * 43758.5453
        return x - math.floor(x)
    n = sum(math.sin(2 * math.pi * ((1.0 + 4.0 * rnd(k)) * seconds + rnd(k + 9))) / (1 + k) for k in range(5))
    return 1.0 + fire["flicker"] * n / (1 + 1 / 2 + 1 / 3 + 1 / 4 + 1 / 5)


SUN_FIELDS = {"azimuth_deg": None, "elevation_deg": None, "energy": 7.0}


def camera_fields(c):
    return {"eye": None, "target": None, ("ortho_scale" if "ortho_scale" in c else "lens"): None}


def check_keys(who, item, fields):
    keys = item.get("keys")
    if keys is None:
        return
    if not isinstance(keys, list) or not keys:
        raise ValueError("%s: keys must be a list of {frame, ...}" % who)
    if item.get("interp", "smooth") not in KEY_INTERP:
        raise ValueError("%s: interp must be one of %s" % (who, ", ".join(KEY_INTERP)))
    last = None
    for k in keys:
        f = k.get("frame") if isinstance(k, dict) else None
        if not isinstance(f, int) or isinstance(f, bool) or (last is not None and f <= last):
            raise ValueError("%s: every key needs a whole-number frame, in rising order" % who)
        last = f
        extra = sorted(set(k) - set(fields) - {"frame"})
        if extra:
            raise ValueError("%s: a key cannot set %s" % (who, ", ".join(extra)))
        for name, default in fields.items():
            v = k.get(name, item.get(name, default))
            vec = name in ("eye", "target")
            if not (len(v) == 3 and all(map(_number, v)) if vec and isinstance(v, (list, tuple))
                    else not vec and _number(v)):
                raise ValueError("%s: key at frame %d has a bad %s: %r" % (who, f, name, v))


def keyed_at(item, fields, frame):
    """{field: value} of a camera or sun at ``frame``. A key leaves out what stays at the item's
    own value; before the first key and after the last the value holds. ``smooth`` is a cubic
    through the keys that starts and ends at rest; ``linear`` joins them; ``hold`` steps."""
    base = {n: item.get(n, d) for n, d in fields.items()}
    keys = item.get("keys")
    if not keys:
        return base
    how, ts = item.get("interp", "smooth"), [k["frame"] for k in keys]
    i = max([0] + [j for j, t in enumerate(ts) if t <= frame])
    j = min(i + 1, len(keys) - 1)
    u = 0.0 if i == j or frame <= ts[0] else (frame - ts[i]) / float(ts[j] - ts[i])

    def one(vals):
        a, b = vals[i], vals[j]
        if how == "hold" or u == 0.0:
            return float(a)
        if how == "linear":
            return a + (b - a) * u

        def slope(k):
            if k in (0, len(ts) - 1):
                return 0.0
            return (vals[k + 1] - vals[k - 1]) / float(ts[k + 1] - ts[k - 1])
        h, u2, u3 = ts[j] - ts[i], u * u, u * u * u
        return ((2 * u3 - 3 * u2 + 1) * a + (u3 - 2 * u2 + u) * h * slope(i)
                + (3 * u2 - 2 * u3) * b + (u3 - u2) * h * slope(j))

    out = {}
    for n in fields:
        vs = [k.get(n, base[n]) for k in keys]
        out[n] = ([one([v[x] for v in vs]) for x in range(3)] if n in ("eye", "target") else one(vs))
    return out


# The wind (kit v8), one field for everything that bends: gusts are waves travelling downwind.
# Strength is 0 (still) to 1 (as far as a plant bends); a reader multiplies it by its own angle.
WIND_FIELDS = {"from_deg": 250.0, "speed_ms": 4.0, "gust": 0.6, "seed": 1}
GRASS_POSES, GRASS_BEND = 12, 1.15                      # poses a clump is baked in, radians at the last


def wind_config(spec):
    """The ``wind`` block whole, or None. ``from_deg`` is a compass bearing, as weather reports."""
    w = spec.get("wind")
    if not w:
        return None
    bad = sorted(set(w) - set(WIND_FIELDS) - {"source"})
    if bad:
        raise ValueError("wind has no %s (known: %s)" % (", ".join(bad), ", ".join(sorted(WIND_FIELDS))))
    w = dict(WIND_FIELDS, **w)
    for k in WIND_FIELDS:
        if isinstance(w[k], bool) or not isinstance(w[k], (int, float)) or not math.isfinite(w[k]):
            raise ValueError("wind.%s must be a number" % k)
    if not 0 <= w["speed_ms"] <= 60 or not 0 <= w["gust"] <= 1:
        raise ValueError("wind needs speed_ms 0 to 60 and gust 0 to 1")
    return w


def wind_waves(w):
    """(mean strength, [(east, north, per second, phase, strength)]): strength at a place and time
    is the mean plus each wave's strength * sin(east * e + north * n - per_second * t + phase)."""
    mean = 1.0 - math.exp(-w["speed_ms"] / 9.0)
    down = math.radians(w["from_deg"] + 180.0)
    waves, x = [], (int(w["seed"]) * 48271 + 11) % 2147483647
    for k, long_m in enumerate((47.0, 29.0, 17.0, 11.0, 6.1, 3.7)):
        x = x * 48271 % 2147483647                       # a fixed little generator, the same everywhere
        side = (x / 2147483647.0 - 0.5) * 1.1
        x = x * 48271 % 2147483647
        q = 2 * math.pi / long_m
        waves.append((q * math.sin(down + side), q * math.cos(down + side), q * w["speed_ms"] * 0.8,
                      2 * math.pi * x / 2147483647.0, mean * w["gust"] * (0.36, 0.3, 0.26, 0.2, 0.12, 0.07)[k]))
    return mean, waves


def wind_at(w, e, n, t):
    """The wind's strength, 0 to 1, at a place (metres) and time (seconds)."""
    mean, waves = wind_waves(w)
    return max(0.0, min(1.0, mean + sum(a * math.sin(x * e + y * n - o * t + p) for x, y, o, p, a in waves)))


def bent(v, h, angle):
    """A point of a plant ``h`` tall once its top leans ``angle`` radians toward +x: the stem is an
    arc, so it bends more the higher it is and keeps its length."""
    z = max(0.0, v[2])
    a = angle * z / h
    if abs(a) < 1e-6:
        return (v[0], v[1], v[2])
    r = h / angle
    return (r * (1 - math.cos(a)) + v[0] * math.cos(a), v[1], r * math.sin(a) - v[0] * math.sin(a))


# ── end render rules ────────────────────────────────────────────────────────────────────


def die(code, msg):
    print("SITE_SCENE_ERROR %d: %s" % (code, msg), file=sys.stderr, flush=True)
    sys.exit(code)


def parse_args(argv):
    if not argv or argv[0].startswith("--"):
        die(2, "usage: blender -b --factory-startup -P site_scene_blender.py -- JOB_DIR [options]")
    o = {"job": os.path.abspath(argv[0]), "render": True}
    vals = {"--out", "--device", "--gpu-api", "--engine", "--samples", "--resolution",
            "--cameras", "--threads", "--frames"}
    i = 1
    while i < len(argv):
        k = argv[i]
        if k == "--no-render":
            o["render"] = False
        elif k in vals:
            if i + 1 >= len(argv):
                die(2, "%s needs a value" % k)
            o[k[2:].replace("-", "_")] = argv[i + 1]
            i += 1
        else:
            die(2, "unknown option %s" % k)
        i += 1
    try:
        if "samples" in o:
            o["samples"] = int(o["samples"])
        if "threads" in o:
            o["threads"] = int(o["threads"])
        if "resolution" in o:
            w, h = o["resolution"].lower().split("x")
            o["resolution"] = [int(w), int(h)]
    except ValueError as exc:
        die(2, "bad value: %s" % exc)
    o["device"] = o.get("device", "CPU").upper()
    if o["device"] not in ("CPU", "GPU", "AUTO"):
        die(2, "--device must be CPU, GPU or AUTO")
    return o


ARGS = parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
JOB = os.path.realpath(ARGS["job"])
OUT = os.path.abspath(ARGS.get("out", JOB))
os.makedirs(OUT, exist_ok=True)
if os.path.exists(os.path.join(OUT, "result.json")):   # a stale one would read as done
    os.remove(os.path.join(OUT, "result.json"))
RENDER = ARGS["render"]
with open(os.path.join(JOB, "spec.json"), encoding="utf-8") as _fh:
    spec = json.load(_fh)
_want = spec.get("kit", {}).get("version")
if _want is not None and _want != KIT_VERSION:
    die(3, "job wants render kit v%s, this is v%d" % (_want, KIT_VERSION))
for _c in (spec.get("fill") or {}).get("classes", []):
    if _c.get("shape", "box") not in ARCHETYPES:
        die(2, "fill class %r has an unknown shape %r (known: %s)"
            % (_c.get("name"), _c.get("shape"), ", ".join(sorted(ARCHETYPES))))
for _c in ((spec.get("scatter") or {}).get("kinds", [])
           + ((spec.get("economy") or {}).get("instances") or {}).get("kinds", [])):
    if _c.get("shape") not in ARCHETYPES:
        die(2, "scatter kind %r has an unknown shape %r (known: %s)"
            % (_c.get("name"), _c.get("shape"), ", ".join(sorted(ARCHETYPES))))
ONLY = [c.strip() for c in ARGS.get("cameras", "").split(",") if c.strip()]
_unknown = sorted(set(ONLY) - {c["name"] for c in spec["cameras"]})
if _unknown:
    die(2, "--cameras names no camera in the spec: %s" % ", ".join(_unknown))
try:
    OUTPUT = output_config(spec.get("render") or {})
    TIME = frame_config(spec)
    VOLUMES, FIRES = volume_config(spec), fire_config(spec)
    sky_config(spec.get("world") or {})
    if any("file" not in v for v in VOLUMES):
        raise ValueError("volumes: not baked yet; run site_volumes.py on the job")
    FRAMES = frames_arg(ARGS["frames"], TIME["frames"]) if "frames" in ARGS else TIME["frames"]
except ValueError as _exc:
    die(2, str(_exc))
ENGINE = (ARGS.get("engine") or os.environ.get("SITE_SCENE_ENGINE")
          or (spec.get("render") or {}).get("engine") or "EEVEE").upper()
if OUTPUT["format"] == "EXR" and ENGINE != "CYCLES":
    die(2, "render.output EXR needs the CYCLES engine; EEVEE does not write every pass")


def job_file(name):
    """A data file the spec names, which must sit inside the job folder (no absolute paths, no
    ``..``): a render box runs jobs it did not write."""
    p = os.path.realpath(os.path.join(JOB, name))     # realpath: a symlink out counts as out
    if os.path.isabs(name) or os.path.commonpath([p, JOB]) != JOB:
        die(2, "spec names a file outside the job folder: %r" % name)
    return p


def safe_name(s):
    """A camera name as a file name any OS accepts."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._") or "camera"


def hexc(h, a=1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, a)


# The default palette: chalk white, basalt black, iron red, grey repair block, rose-gold,
# verdigris, kelp brown, cedar amber, and no blue except the water. Dwelling fill is paler and
# flatter than any named material, so generated massing never competes with named buildings.
PALETTE = {
    "river": ("#3d4a3c", 0.06),
    "white_stone": ("#e9e3d6", 0.7), "basalt": ("#2b2a2a", 0.6), "iron_red": ("#8e3b26", 0.7),
    "grey_block": ("#8d8a84", 0.8), "living_rock": ("#77736c", 0.85), "seawall": ("#7c7972", 0.8),
    "orichalcum": ("#c98a62", 0.3), "bronze": ("#5e8a72", 0.45), "kelp": ("#3a3424", 0.9),
    "timber": ("#a8763f", 0.75), "scaffold": ("#d9b44a", 0.8), "paving": ("#c9bfae", 0.85),
    "cemetery": ("#8f927d", 0.9), "tenement": ("#a49f95", 0.85),
    "dwelling": ("#d8d4cc", 0.95), "water": ("#2f5f6e", 0.08),
    # fill classes: warm limewash compounds, wet grey sealed blocks, kelp-stained ruin stone,
    # sun-bleached canvas, kitchen-garden green, olive-dark trees, farm daub
    "compound": ("#cdbf9f", 0.9), "sealed": ("#6f6c66", 0.7), "ruin": ("#5d5a4b", 0.85),
    "tent": ("#cbbd9a", 0.95), "garden": ("#5f7034", 0.95), "tree": ("#3f4f2a", 0.9),
    "farm": ("#bfae8a", 0.9),
    # roofs (v2): straw-grey thatch, smoked hide, weathered timber shingle, sun-faded canopy
    "thatch": ("#887a5c", 0.95), "hide": ("#7d6450", 0.9), "shingle": ("#5c4a38", 0.85),
    "canopy": ("#c7b48a", 0.95), "wet_timber": ("#4a3c2a", 0.8),
    # metal sheathing for a hero edifice
    "silver": ("#d7dadc", 0.28), "gold": ("#d9ad4b", 0.25),
    # scatter (v3): bark, foliage, reed, ash, a hull's deck. Fill is paler than the named
    # materials, with one exception: foliage may be darker than that, but never below L* 26
    # (conifer, the darkest), so a forest reads as a mass of green and not as a black wall,
    # and a tree never outweighs the named stone it stands beside. Birch bark is the one pale
    # trunk
    "bark": ("#4f4336", 0.9), "conifer": ("#2f4131", 0.9), "pine": ("#3e5034", 0.9),
    "broadleaf": ("#4d5c36", 0.9), "olive_leaf": ("#66704f", 0.9), "holm_leaf": ("#4f5745", 0.9),
    "birch_bark": ("#b8b2a4", 0.85), "birch_leaf": ("#6f7c44", 0.9), "frond": ("#4b5a2e", 0.9),
    "scrub": ("#59603f", 0.95), "reed": ("#80875a", 0.95), "ash": ("#9b968c", 0.95),
    "deck": ("#8a7254", 0.85),
    # work yards (v5): tracks and their verges, ruts, spoil, slag, charcoal, middens, kiln
    # clay, logs, nets, cloth and skin, hung linen, dye and tan liquor, chaff, and smoke
    "track": ("#a29479", 0.95), "verge": ("#7f7a58", 0.95), "rut": ("#5f5445", 0.95),
    "spoil": ("#8a8170", 0.95), "slag": ("#45403b", 0.8), "charcoal": ("#3f3b37", 0.95),
    "midden": ("#6b5e48", 0.95), "waster": ("#a0705a", 0.9), "clay": ("#a4785a", 0.9),
    "furnace": ("#7a5a48", 0.85), "log": ("#8b6a48", 0.85), "net": ("#7d7562", 0.95),
    "cloth": ("#8a7a62", 0.95), "skin": ("#9c7a60", 0.8), "linen": ("#e2dccb", 0.95),
    "dye": ("#5b3f5e", 0.3), "tan_liquor": ("#5a4630", 0.3), "chaff": ("#cdb980", 0.95),
    "bale_cloth": ("#b19a72", 0.95), "smoke": ("#b9b6b0", 1.0),
    # herding country: hay-ricks and stacked dung cakes
    "hay": ("#b09a5c", 0.95), "dung": ("#5c4b37", 0.95),
    # cut-over ground: heaped brash, and the rust-red of a fireweed patch in autumn
    "slash": ("#6a5a40", 0.95), "fireweed": ("#8c5448", 0.95),
}
ALPHA = {"smoke": 0.35}                                # see-through materials, by name
ALPHA.update(spec.get("alpha", {}))
for _k, _v in spec.get("palette", {}).items():       # the place's own materials
    PALETTE[_k] = tuple(_v)
METALLIC = {"orichalcum": 0.8, "bronze": 0.8, "silver": 0.95, "gold": 0.95}
METALLIC.update(spec.get("metallic", {}))
MATS = {}


def principled(name, color, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexc(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


# Stone surfaces (opt-in, by material name: spec["stone"] = {name: {scale, vary, joint, mortar,
# bump}}). A flat colour reads as plaster or as a block; laid stone needs its stones. Each stone
# is a Voronoi cell of the world position (so a wall, a roof and a corral share one coursing and
# nothing stretches with an object's scale), toned lighter or darker than the base colour by
# ``vary``, with darker joints ``joint`` metres wide and a bump that sinks them. A spec without
# the key builds every material as before.
#
# ``"pattern": "coursed"`` lays squared blocks in level courses instead (the Voronoi default is
# irregular rubble or polygonal stone): ``course`` is a course's height in metres (default 0.3),
# ``block`` a block's length (default 0.6), ``joint`` the mortar's width in metres (default 0.02),
# and every second course is shifted half a block. ``vary``, ``mortar`` and ``bump`` mean what
# they do for Voronoi stone; ``scale`` is ignored. The pattern is read from world position, so a
# wall, a footing and a pier share one coursing. Any other ``pattern`` (or none) is the Voronoi.
STONE = spec.get("stone", {})


def coursed_stone_material(key, color, rough, cfg):
    m = principled(key, color, rough)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    c, vary = hexc(color), cfg.get("vary", 0.22)
    # The brick texture is two-dimensional (it reads its vector's x and y), so it is box-projected:
    # one brick per world plane, and the face's dominant normal axis picks which one a point shows.
    # A wall lays its courses along the wall and up its height whatever way it faces.
    mo = cfg.get("mortar", 0.55)

    def plane(axes):
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(sep.outputs[axes[0]], comb.inputs["X"])
        nt.links.new(sep.outputs[axes[1]], comb.inputs["Y"])
        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.offset = 0.5
        brick.offset_frequency = 2
        brick.squash = 1.0
        brick.inputs["Scale"].default_value = 1.0
        brick.inputs["Brick Width"].default_value = cfg.get("block", 0.6)
        brick.inputs["Row Height"].default_value = cfg.get("course", 0.3)
        brick.inputs["Mortar Size"].default_value = cfg.get("joint", 0.02)
        brick.inputs["Mortar Smooth"].default_value = 0.1
        brick.inputs["Color1"].default_value = tuple(x * (1 - vary) for x in c[:3]) + (1.0,)
        brick.inputs["Color2"].default_value = tuple(min(1.0, x * (1 + vary)) for x in c[:3]) + (1.0,)
        brick.inputs["Mortar"].default_value = tuple(x * mo for x in c[:3]) + (1.0,)
        nt.links.new(comb.outputs["Vector"], brick.inputs["Vector"])
        return brick

    def math(op, a, b_):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b_)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                nt.links.new(v, n.inputs[i])
        return n.outputs["Value"]

    nsep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nrm = nt.nodes.new("ShaderNodeNewGeometry")
    nt.links.new(nrm.outputs["Normal"], nsep.inputs["Vector"])
    ax, ay, az = (math("ABSOLUTE", nsep.outputs[k], 0.0) for k in ("X", "Y", "Z"))
    on_x = math("MULTIPLY", math("GREATER_THAN", ax, ay), math("GREATER_THAN", ax, az))
    on_y = math("MULTIPLY", math("GREATER_THAN", ay, math("SUBTRACT", ax, 1e-6)), math("GREATER_THAN", ay, az))
    bx, by, bz = plane(("Y", "Z")), plane(("X", "Z")), plane(("X", "Y"))

    def pick(out):
        m1 = nt.nodes.new("ShaderNodeMix")
        m1.data_type = "RGBA"
        nt.links.new(on_y, m1.inputs["Factor"])
        nt.links.new(bz.outputs[out], m1.inputs["A"])
        nt.links.new(by.outputs[out], m1.inputs["B"])
        m2 = nt.nodes.new("ShaderNodeMix")
        m2.data_type = "RGBA"
        nt.links.new(on_x, m2.inputs["Factor"])
        nt.links.new(m1.outputs["Result"], m2.inputs["A"])
        nt.links.new(bx.outputs[out], m2.inputs["B"])
        return m2.outputs["Result"]

    nt.links.new(pick("Color"), b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = cfg.get("bump", 0.5)
    bump.inputs["Distance"].default_value = 0.05
    nt.links.new(pick("Fac"), bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def stone_material(key, color, rough, cfg):
    if cfg.get("pattern") == "coursed":
        return coursed_stone_material(key, color, rough, cfg)
    m = principled(key, color, rough)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    scale = cfg.get("scale", 1.6)
    cells = nt.nodes.new("ShaderNodeTexVoronoi")
    cells.inputs["Scale"].default_value = scale
    nt.links.new(geo.outputs["Position"], cells.inputs["Vector"])
    edge = nt.nodes.new("ShaderNodeTexVoronoi")
    edge.feature = "DISTANCE_TO_EDGE"
    edge.inputs["Scale"].default_value = scale
    nt.links.new(geo.outputs["Position"], edge.inputs["Vector"])
    c, vary = hexc(color), cfg.get("vary", 0.22)
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(cells.outputs["Color"], bw.inputs["Color"])
    tone = nt.nodes.new("ShaderNodeValToRGB")          # each stone its own shade of the colour
    els = tone.color_ramp.elements
    els[0].position, els[0].color = 0.0, tuple(x * (1 - vary) for x in c[:3]) + (1.0,)
    els[1].position, els[1].color = 1.0, tuple(min(1.0, x * (1 + vary)) for x in c[:3]) + (1.0,)
    nt.links.new(bw.outputs["Val"], tone.inputs["Fac"])
    joint = nt.nodes.new("ShaderNodeValToRGB")         # 1 in a stone's face, the mortar's shade in a joint
    w = cfg.get("joint", 0.05) * scale
    jel = joint.color_ramp.elements
    jel[0].position, jel[0].color = 0.0, (cfg.get("mortar", 0.55),) * 3 + (1.0,)
    jel[1].position, jel[1].color = w, (1.0, 1.0, 1.0, 1.0)
    nt.links.new(edge.outputs["Distance"], joint.inputs["Fac"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    nt.links.new(tone.outputs["Color"], mul.inputs[0])
    nt.links.new(joint.outputs["Color"], mul.inputs[1])
    nt.links.new(mul.outputs["Vector"], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = cfg.get("bump", 0.5)
    bump.inputs["Distance"].default_value = 0.05
    nt.links.new(edge.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


# Pinned CC0 PBR materials (opt-in, by material name: spec["pbr"] = {name: {maps: {color,
# normal, roughness: {file}}, tile_m}}, written by site_scene_kit.apply_pbr). The maps
# are box-projected from world position scaled by tile_m, so walls, posts and decks share one
# grain, nothing stretches with an object's scale and no mesh needs UVs. A spec without the key
# builds every material as before; a key named here wins over its STONE entry.
PBR = spec.get("pbr", {})


def pbr_material(key, cfg):
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    scale = nt.nodes.new("ShaderNodeVectorMath")
    scale.operation = "SCALE"
    scale.inputs["Scale"].default_value = 1.0 / cfg["tile_m"]
    nt.links.new(geo.outputs["Position"], scale.inputs[0])

    def tex(role, colour):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(job_file(cfg["maps"][role]["file"]), check_existing=True)
        t.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
        t.projection, t.projection_blend = "BOX", 0.25
        nt.links.new(scale.outputs["Vector"], t.inputs["Vector"])
        return t

    maps = cfg["maps"]
    nt.links.new(tex("color", True).outputs["Color"], b.inputs["Base Color"])
    if "roughness" in maps:
        nt.links.new(tex("roughness", False).outputs["Color"], b.inputs["Roughness"])
    if "normal" in maps:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex("normal", False).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


def mat(key):
    if key not in MATS and key in PBR:
        MATS[key] = pbr_material(key, PBR[key])
    if key not in MATS and key in STONE:
        c, r = PALETTE[key]
        MATS[key] = stone_material(key, c, r, STONE[key])
    if key not in MATS:
        c, r = PALETTE[key]
        MATS[key] = principled(key, c, r, METALLIC.get(key, 0.0))
        if key in ALPHA:                              # smoke: see-through in both engines
            m = MATS[key]
            m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = ALPHA[key]
            for attr, val in (("blend_method", "BLEND"), ("surface_render_method", "BLENDED")):
                if hasattr(m, attr):
                    try:
                        setattr(m, attr, val)
                    except TypeError:
                        pass
    return MATS[key]


def ringwall_material(repair):
    """White over black over red up the riser face, read from the mesh's `band` attribute (0 at
    the terrace below, 1 at its own level — baked per vertex, interpolated exactly up a vertical
    face), mixed toward the grey repair
    block by `repair` (lowest tiers most rebuilt). Kelp-black at the foot, below band_lo."""
    key = "ringwall_%.2f" % repair
    if key in MATS:
        return MATS[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.75
    band = nt.nodes.new("ShaderNodeAttribute"); band.attribute_name = "band"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, hexc("#2e2a1f")       # kelp-black foot
    els[1].position, els[1].color = 0.10, hexc(PALETTE["iron_red"][0])
    e = els.new(0.38); e.color = hexc(PALETTE["basalt"][0])
    e = els.new(0.60); e.color = hexc(PALETTE["white_stone"][0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["Factor"].default_value = repair
    mix.inputs["B"].default_value = hexc(PALETTE["grey_block"][0])
    nt.links.new(band.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["A"])
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    MATS[key] = m
    return m


def collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def tag(obj, props):
    for k, v in props.items():
        obj[k] = v if isinstance(v, (int, float, str)) else json.dumps(v)


def link(obj, coll, m):
    coll.objects.link(obj)
    if m is not None:
        obj.data.materials.append(m)
    return obj


# ── reset ──────────────────────────────────────────────────────────────────────────────
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
META = spec["meta"]
root = collection(META.get("title", META.get("place", "Site")))
c_ground = collection("Ground", root)
c_walls = collection(META.get("walls_collection", "Walls and terraces"), root)
c_canon = collection("Named canon features", root)
c_fill = collection("Generated fill (illustrative)", root)
c_cams = collection("Cameras + light", root)

# ── terrain ────────────────────────────────────────────────────────────────────────────
T = spec["terrain"]
nu, nv = T["nu"], T["nv"]
H = np.fromfile(job_file(T["heights"]), dtype=np.float32).reshape(nu, nv)
Z = np.fromfile(job_file(T["zones"]), dtype=np.uint8).reshape(nu, nv)
uu = T["u0"] + np.arange(nu) * T["step"]
vv = T["v0"] + np.arange(nv) * T["step"]
UG, VG = np.meshgrid(uu, vv, indexing="ij")
ue, un = T["u_axis_en"]
ve, vn = T["v_axis_en"]
X = UG * ue + VG * ve
Y = UG * un + VG * vn
NEAR = T.get("near")                                  # the ground refined toward the cameras (site_ground.py)
if NEAR:
    verts = np.fromfile(job_file(NEAR["verts"]), dtype="<f4").reshape(-1, 3)
    loops = np.fromfile(job_file(NEAR["loops"]), dtype="<i4")
    sizes = np.fromfile(job_file(NEAR["sizes"]), dtype="u1").astype(np.int32)
    if sizes.sum() != len(loops) or loops.min() < 0 or loops.max() >= len(verts):
        die(2, "terrain.near: its files do not belong together")
else:
    verts = np.stack([X, Y, H], axis=-1).reshape(-1, 3)
    ii, jj = np.meshgrid(np.arange(nu - 1), np.arange(nv - 1), indexing="ij")
    a = (ii * nv + jj).ravel()
    loops = np.stack([a, a + nv, a + nv + 1, a + 1], axis=-1).ravel()   # wound for +Z normals in the EN frame
    sizes = np.full(len(a), 4, dtype=np.int32)
me = bpy.data.meshes.new("terrain")
me.vertices.add(len(verts))
me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
me.loops.add(len(loops))
me.loops.foreach_set("vertex_index", loops.astype(np.int32))
me.polygons.add(len(sizes))
me.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int32))
me.polygons.foreach_set("loop_total", sizes)
me.update(calc_edges=True)
me.validate()
if me.polygons and me.polygons[len(me.polygons) // 2].normal.z < 0:
    me.flip_normals()
# The land colouring. These are defaults; a spec overrides any of them through
# spec["terrain"]["shading"] (hex colours, metres, slopes). "fields": null switches the field
# patchwork off, for a place with no farmed belt.
SH = {"zones": ["#6f7444", "#a29a6c", "#a99a76", "#55603a"],   # 0 land, 1 under a terrace, 2 shelf / beach, 3 river floor
      "mid": [150.0, 350.0], "top": [650.0, 400.0], "scrub": "#8f8458", "rock": "#4a4640",
      "steep": [0.45, 0.5], "cliff_rock": "#3b3733", "plot": [170.0, 120.0],
      "tones": ["#7a7a45", "#8c8650", "#6a733f", "#9a8f5e", "#626b3b"], "fields": [2.0, 520.0],
      "land_zones": [0]}
SH.update(T.get("shading", {}))
zone_cols = np.array([hexc(c) for c in SH["zones"]], dtype=np.float32)
col = zone_cols[Z.ravel()]
# Land by height: green-olive low down, drier scrub higher, bare dark rock toward the crest.
h = H.ravel()[:, None]
mid = np.clip((h - SH["mid"][0]) / SH["mid"][1], 0, 1)
top = np.clip((h - SH["top"][0]) / SH["top"][1], 0, 1)
scrub = np.array(hexc(SH["scrub"])[:3])
rock = np.array(hexc(SH["rock"])[:3])
land = col[:, :3] * (1 - mid) + scrub * mid
land = land * (1 - top) + rock * top
# steep ground is bare rock (cliffs, crags)
gu, gv = np.gradient(H, T["step"])
steep = np.clip((np.hypot(gu, gv).ravel()[:, None] - SH["steep"][0]) / SH["steep"][1], 0, 1)
cliff_rock = np.array(hexc(SH["cliff_rock"])[:3])
# the field patchwork below the scrub line: a tone per plot, picked by a hash of the plot index
if SH["fields"]:
    pi_ = np.floor(UG.ravel() / SH["plot"][0]).astype(np.int64)
    pj_ = np.floor((VG.ravel() + 37.0 * np.sin(UG.ravel() / 900.0)) / SH["plot"][1]).astype(np.int64)
    hsh = ((pi_ * 73856093) ^ (pj_ * 19349663)) % len(SH["tones"])
    tones = np.array([hexc(c)[:3] for c in SH["tones"]], dtype=np.float32)
    fields = (h[:, 0] > SH["fields"][0]) & (h[:, 0] < SH["fields"][1])
    land = np.where(fields[:, None], land * 0.45 + tones[hsh] * 0.55, land)
land = land * (1 - steep) + cliff_rock * steep
col[:, :3] = np.where(np.isin(Z.ravel(), SH["land_zones"])[:, None], land, col[:, :3])
# ground use (v5): zones painted over the land colouring: fields, pasture, yards, salt pans
EC = spec.get("economy") or {}


def in_ring(px, py, ring):
    """Even-odd point-in-polygon for arrays of points against one ring of [e, n]."""
    hit = np.zeros(px.shape, bool)
    n_ = len(ring)
    for k in range(n_):
        x1, y1 = ring[k]
        x2, y2 = ring[(k + 1) % n_]
        crosses = (y1 > py) != (y2 > py)
        xs = (x2 - x1) * (py - y1) / ((y2 - y1) or 1e-12) + x1
        hit ^= crosses & (px < xs)
    return hit


for g in EC.get("ground", []):
    ring = np.array(g["ring"], np.float64)
    px_, py_ = X.ravel(), Y.ravel()
    box = ((px_ >= ring[:, 0].min()) & (px_ <= ring[:, 0].max())
           & (py_ >= ring[:, 1].min()) & (py_ <= ring[:, 1].max()))
    sel = np.flatnonzero(box)
    if not len(sel):
        continue
    sel = sel[in_ring(px_[sel], py_[sel], g["ring"])]
    if not len(sel):
        continue
    tones = np.array([hexc(c)[:3] for c in g["tones"]], np.float32)
    pat = g.get("pattern", "plain")
    if pat == "strips":
        ax_, ay_ = g.get("axis", [1.0, 0.0])
        idx = np.floor((px_[sel] * -ay_ + py_[sel] * ax_) / g.get("strip_m", 14.0)).astype(np.int64)
    elif pat == "bands":
        idx = np.floor(H.ravel()[sel] / g.get("band_m", 2.0)).astype(np.int64)
    elif pat == "plots":
        pm = g.get("plot_m", 40.0)
        idx = (np.floor(px_[sel] / pm).astype(np.int64) * 73856093) ^ (np.floor(py_[sel] / pm).astype(np.int64) * 19349663)
    else:
        idx = np.zeros(len(sel), np.int64)
    mix_ = g.get("mix", 0.7)
    col[sel, :3] = col[sel, :3] * (1 - mix_) + tones[idx % len(tones)] * mix_
if NEAR:                                              # the grid's colours, read where the finer vertices are
    det = ue * vn - un * ve
    gx = np.clip(((verts[:, 0] * vn - verts[:, 1] * ve) / det - T["u0"]) / T["step"], 0, nu - 1)
    gy = np.clip(((verts[:, 1] * ue - verts[:, 0] * un) / det - T["v0"]) / T["step"], 0, nv - 1)
    gi, gj = np.minimum(gx.astype(int), nu - 2), np.minimum(gy.astype(int), nv - 2)
    fx, fy, C = (gx - gi)[:, None], (gy - gj)[:, None], col.reshape(nu, nv, 4)
    col = ((C[gi, gj] * (1 - fx) + C[gi + 1, gj] * fx) * (1 - fy)
           + (C[gi, gj + 1] * (1 - fx) + C[gi + 1, gj + 1] * fx) * fy).astype(np.float32)
attr = me.color_attributes.new("zone", "FLOAT_COLOR", "POINT")
attr.data.foreach_set("color", col.ravel())
tmat = bpy.data.materials.new("terrain")
tmat.use_nodes = True
nt = tmat.node_tree
ca = nt.nodes.new("ShaderNodeVertexColor")
ca.layer_name = "zone"
nt.links.new(ca.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
# What the near ground is made of: two tones, roughness, and the pattern that breaks it up under
# the mesh's own cells (noise or stones, its size in cells a metre, its height in metres).
GROUND_LOOK = {"soil": ("#6b5a44", "#4f422f", 0.95, "noise", 14.0, 0.03), "grass": ("#5d6636", "#948c58", 0.95, "noise", 18.0, 0.07),
               "scree": ("#918a7e", "#69635a", 0.9, "stones", 4.5, 0.06), "rock": ("#7d786f", "#57534c", 0.85, "noise", 3.2, 0.06),
               "wet": ("#41392c", "#2d2920", 0.3, "noise", 9.0, 0.006), "silt": ("#9c9079", "#877a63", 0.9, "noise", 30.0, 0.003),
               "wear": ("#8f7e64", "#786850", 0.92, "noise", 20.0, 0.005)}


def ground_nodes(nt, near):
    """Lay the near ground's materials over the land colouring, by the shares each vertex carries."""
    names, n_, l_ = near["layer_names"], nt.nodes, nt.links
    W = np.fromfile(job_file(near["layers"]), dtype="u1").reshape(len(verts), len(names)).astype(np.float32) / 255.0
    layers = [n for n in names if n in GROUND_LOOK]
    # each layer is mixed over the ones before it, so it carries its share of what they add up to
    sofar, over = np.zeros(len(verts), np.float32), {}
    for n in layers:
        w = W[:, names.index(n)]
        if n == "wear":                                   # lies on top of whatever is there
            over[n] = w
            continue
        sofar = sofar + w
        over[n] = np.where(sofar > 1e-6, w / np.maximum(sofar, 1e-6), 0.0)
    over["near"] = W[:, names.index("near")]
    chans, socks = list(over), {}
    for k in range(0, len(chans), 4):
        part = chans[k:k + 4]
        at = me.color_attributes.new("ground_%d" % (k // 4), "FLOAT_COLOR", "POINT")
        at.data.foreach_set("color", np.stack([over[c] for c in part] + [np.ones(len(verts), np.float32)] * (4 - len(part)), 1).ravel())
        vc = n_.new("ShaderNodeVertexColor")
        vc.layer_name = at.name
        sep = n_.new("ShaderNodeSeparateColor")
        l_.new(vc.outputs["Color"], sep.inputs["Color"])
        socks.update(zip(part, [sep.outputs["Red"], sep.outputs["Green"], sep.outputs["Blue"], vc.outputs["Alpha"]]))
    pos = n_.new("ShaderNodeNewGeometry").outputs["Position"]

    def mix(kind, a, b, fac):
        m_ = n_.new("ShaderNodeMix")
        m_.data_type = kind
        ins = [s for s in m_.inputs if s.enabled]
        for sock, v in zip(ins, (fac, a, b)):
            if hasattr(v, "is_output"):
                l_.new(v, sock)
            else:
                sock.default_value = v
        return next(s for s in m_.outputs if s.enabled)

    def look(layer):
        c1, c2, rough, kind, scale, high = GROUND_LOOK[layer]
        key = near.get("materials", {}).get(layer)
        if key in PALETTE and key not in PBR:
            c1, rough = PALETTE[key]
            c2 = c1
        if key in PBR:
            cfg = PBR[key]
            sc = n_.new("ShaderNodeVectorMath")
            sc.operation = "SCALE"
            sc.inputs["Scale"].default_value = 1.0 / cfg["tile_m"]
            l_.new(pos, sc.inputs[0])

            def tex(role, colour):
                t_ = n_.new("ShaderNodeTexImage")
                t_.image = bpy.data.images.load(job_file(cfg["maps"][role]["file"]), check_existing=True)
                t_.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
                t_.projection, t_.projection_blend = "BOX", 0.25
                l_.new(sc.outputs["Vector"], t_.inputs["Vector"])
                return t_.outputs["Color"]
            colour = tex("color", True)
            grey = n_.new("ShaderNodeRGBToBW")            # the map's own light and dark stands for its relief
            l_.new(colour, grey.inputs["Color"])
            tall = grey.outputs["Val"]
            return colour, tex("roughness", False) if "roughness" in cfg["maps"] else rough, tall, high
        if kind == "stones":
            t_ = n_.new("ShaderNodeTexVoronoi")
            t_.inputs["Scale"].default_value = scale
            l_.new(pos, t_.inputs["Vector"])
            tone, inv = n_.new("ShaderNodeSeparateColor"), n_.new("ShaderNodeMath")
            l_.new(t_.outputs["Color"], tone.inputs["Color"])
            inv.operation = "SUBTRACT"
            inv.inputs[0].default_value = 1.0
            l_.new(t_.outputs["Distance"], inv.inputs[1])
            fac, tall = tone.outputs["Red"], inv.outputs["Value"]
        else:
            t_ = n_.new("ShaderNodeTexNoise")
            t_.inputs["Scale"].default_value, t_.inputs["Detail"].default_value = scale, 6.0
            l_.new(pos, t_.inputs["Vector"])
            wide = n_.new("ShaderNodeTexNoise")           # and patches of a metre or two, which carry at a distance
            wide.inputs["Scale"].default_value, wide.inputs["Detail"].default_value = 0.6, 4.0
            l_.new(pos, wide.inputs["Vector"])
            tall, sharp = t_.outputs["Fac"], n_.new("ShaderNodeMapRange")
            sharp.inputs["From Min"].default_value, sharp.inputs["From Max"].default_value = 0.35, 0.65
            l_.new(mix("FLOAT", t_.outputs["Fac"], wide.outputs["Fac"], 0.55), sharp.inputs["Value"])
            fac = sharp.outputs["Result"]
        return mix("RGBA", hexc(c1), hexc(c2), fac), rough, tall, high

    colour = rough = high = None
    for n in layers:
        c_, r_, t_, h_ = look(n)
        scaled = n_.new("ShaderNodeMath")
        scaled.operation = "MULTIPLY"
        l_.new(t_, scaled.inputs[0])
        scaled.inputs[1].default_value = h_
        if colour is None:
            colour, rough, high = c_, r_, scaled.outputs["Value"]
            continue
        colour, rough = mix("RGBA", colour, c_, socks[n]), mix("FLOAT", rough, r_, socks[n])
        high = mix("FLOAT", high, scaled.outputs["Value"], socks[n])
    b_ = n_["Principled BSDF"]
    l_.new(mix("RGBA", ca.outputs["Color"], colour, socks["near"]), b_.inputs["Base Color"])
    l_.new(mix("FLOAT", 0.95, rough, socks["near"]), b_.inputs["Roughness"])
    bump = n_.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 1.0           # the heights above are already metres
    l_.new(socks["near"], bump.inputs["Strength"])
    l_.new(high, bump.inputs["Height"])
    l_.new(bump.outputs["Normal"], b_.inputs["Normal"])


if hasattr(me, "shade_smooth"):
    me.shade_smooth()
terrain = link(bpy.data.objects.new("Terrain", me), c_ground, tmat)
tag(terrain, {"source": T.get("source", "spec.json terrain"), "generated": True})
if NEAR:
    ground_nodes(nt, NEAR)
    tag(terrain, {"near_source": NEAR.get("source", "")})

# sea at z = 0. An inland place sets spec["sea"] = false; the water material stays for rivers
wm = principled("sea", PALETTE["water"][0], 0.22)
wm.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.88
if spec.get("sea", True):
    sx = (np.max(np.abs(X)) + 2000)
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, 0))
    sea = bpy.context.active_object
    sea.name = META.get("sea_name", "Sea (z = 0)")
    sea.scale = (sx * 2.2, sx * 2.2, 1)
    for c in sea.users_collection:
        c.objects.unlink(sea)
    link(sea, c_ground, None)
    sea.data.materials.append(wm)


# ── rivers (kit v8): a surface down each line, its ripples running with the water ─────────
def river_material(colour, rough):
    mt = bpy.data.materials.new("river")
    mt.use_nodes = True
    n_, l_ = mt.node_tree.nodes, mt.node_tree.links
    b_ = n_["Principled BSDF"]
    b_.inputs["Base Color"].default_value, b_.inputs["Roughness"].default_value = hexc(colour), rough
    at = n_.new("ShaderNodeAttribute")
    at.attribute_name = "flow"                                # metres downstream (less the distance run), across, depth
    sep = n_.new("ShaderNodeSeparateXYZ")
    l_.new(at.outputs["Vector"], sep.inputs["Vector"])
    run = n_.new("ShaderNodeMath")
    run.operation, run.name = "SUBTRACT", "run"
    run.inputs[1].default_value = 0.0
    l_.new(sep.outputs["X"], run.inputs[0])
    tall = None
    for along, across, weight in ((0.55, 2.4, 0.030), (2.2, 6.5, 0.008)):   # cells a metre: drawn out downstream
        xyz, t_, m_ = n_.new("ShaderNodeCombineXYZ"), n_.new("ShaderNodeTexNoise"), n_.new("ShaderNodeMath")
        for sock, src, k in (("X", run.outputs["Value"], along), ("Y", sep.outputs["Y"], across)):
            s_ = n_.new("ShaderNodeMath")
            s_.operation = "MULTIPLY"
            s_.inputs[1].default_value = k
            l_.new(src, s_.inputs[0])
            l_.new(s_.outputs["Value"], xyz.inputs[sock])
        t_.inputs["Scale"].default_value, t_.inputs["Detail"].default_value = 1.0, 3.0
        l_.new(xyz.outputs["Vector"], t_.inputs["Vector"])
        m_.operation = "MULTIPLY_ADD"
        m_.inputs[1].default_value = weight
        l_.new(t_.outputs["Fac"], m_.inputs[0])
        if tall is not None:
            l_.new(tall, m_.inputs[2])
        else:
            m_.inputs[2].default_value = 0.0
        tall = m_.outputs["Value"]
    bump = n_.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 1.0
    l_.new(tall, bump.inputs["Height"])
    l_.new(bump.outputs["Normal"], b_.inputs["Normal"])
    # shallow water shows its bed: clear at the margin, near opaque by half a metre
    clear = n_.new("ShaderNodeMapRange")
    clear.inputs["From Max"].default_value = 0.5
    clear.inputs["To Min"].default_value, clear.inputs["To Max"].default_value = 0.25, 0.9
    l_.new(sep.outputs["Z"], clear.inputs["Value"])
    l_.new(clear.outputs["Result"], b_.inputs["Alpha"])
    return mt, run


for rv in spec.get("rivers", []):
    if "rows" not in rv:
        die(2, "river %s has no surface yet; run site_ground.refine on the job" % rv.get("name"))
    if len(rv["rows"]) < 2:
        continue                                          # out of reach of every camera
    R_ = np.array(rv["rows"], np.float64)
    de, dn = np.gradient(R_[:, 0]), np.gradient(R_[:, 1])
    size = np.maximum(np.hypot(de, dn), 1e-9)
    across = np.linspace(-1.0, 1.0, 9)
    half = R_[:, 3:4] * 1.02 + 0.03                       # a little under the bank, so no gap shows
    px = R_[:, 0:1] - (dn / size)[:, None] * across * half
    py = R_[:, 1:2] + (de / size)[:, None] * across * half
    V_ = np.stack([px, py, np.repeat(R_[:, 2:3], 9, 1)], -1).reshape(-1, 3)
    k_ = (np.arange(len(R_) - 1)[:, None] * 9 + np.arange(8)).ravel()
    rme = bpy.data.meshes.new(rv["name"])
    rme.from_pydata(V_.tolist(), [], np.stack([k_, k_ + 9, k_ + 10, k_ + 1], 1)[:, ::-1].tolist())
    if len(rme.polygons) and rme.polygons[0].normal.z < 0:
        rme.flip_normals()
    fl = rme.attributes.new("flow", "FLOAT_VECTOR", "POINT")
    deep = 0.35 * np.sqrt(R_[:, 3:4]) * (1 - across ** 2)
    fl.data.foreach_set("vector", np.stack([np.repeat(R_[:, 4:5], 9, 1), across * R_[:, 3:4], deep], -1).astype(np.float32).ravel())
    rme.shade_smooth()
    rm, run_ = river_material(*PALETTE["river"])
    ro = link(bpy.data.objects.new(rv["name"], rme), c_ground, rm)
    tag(ro, {"source": rv.get("source", "declared in the job's rivers"), "generated": True})
    if TIME["frames"]:
        fall = max(0.0, (R_[0, 2] - R_[-1, 2]) / max(R_[-1, 4] - R_[0, 4], 1e-6))
        speed = rv.get("speed_ms", min(2.5, 0.3 + 8.0 * math.sqrt(fall)))
        for f in (TIME["frames"][0] - 1, TIME["frames"][1] + 1):
            run_.inputs[1].default_value = speed * f / float(TIME["fps"])
            run_.inputs[1].keyframe_insert("default_value", frame=f)
        ad = rm.node_tree.animation_data
        cs_ = ad.action.fcurves if hasattr(ad.action, "fcurves") else [
            fc for layer in ad.action.layers for strip in layer.strips for fc in strip.channelbag(ad.action_slot).fcurves]
        for fc in cs_:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


# ── sweeps (walls, moles, quays, ribbons) ──────────────────────────────────────────────
def sweep_mesh(name, rows):
    """rows: [le, ln, re, rn, ztop, zbot] → closed solid strip.

    A draped row (an economy track) carries several top heights instead of
    one: [le, ln, re, rn, z_0 .. z_(n-1), zbot], z_k spaced evenly from the left edge to the
    right, so the strip's top follows the ground across its width."""
    bm = bmesh.new()
    rings = []
    for row in rows:
        le, ln, re_, rn = row[:4]
        tops, zb = row[4:-1], row[-1]
        n = len(tops)
        ring = []
        for j, zt in enumerate(tops):
            f = j / (n - 1) if n > 1 else 0.0
            if n == 1:
                ring += [bm.verts.new((le, ln, zt)), bm.verts.new((re_, rn, zt))]
            else:
                ring.append(bm.verts.new((le + (re_ - le) * f, ln + (rn - ln) * f, zt)))
        ring += [bm.verts.new((re_, rn, zb)), bm.verts.new((le, ln, zb))]
        rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        m = len(r0)
        for k in range(m):
            bm.faces.new((r0[k], r0[(k + 1) % m], r1[(k + 1) % m], r1[k]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return bpy.data.objects.new(name, me)


for w in spec.get("walls", []):
    o = sweep_mesh(w["props"]["name"], w["rows"])
    link(o, c_walls, mat(w.get("material", "kelp")))
    tag(o, w["props"])

# ── stonework: stones laid on the walls, gates, towers and streets (site_masonry.py) ──
STONEWORK = spec.get("stonework")
if not STONEWORK and (spec.get("gates") or spec.get("towers") or any(w.get("masonry") for w in spec.get("walls", []))
                      or any(x.get("paving") for x in spec.get("lines", []))):
    die(2, "the spec asks for stonework that is not laid yet; run site_masonry.py on the job")


def toned(key):
    """The material ``key``, its colour multiplied by each stone's own tone and broken up by a fine
    grain. A ``stone`` pattern is left out: here the stones are real."""
    name = key + " laid"
    if name in MATS:
        return MATS[name]
    if key in PBR:
        m = mat(key).copy()
        m.name = name
    else:
        m = principled(name, *PALETTE[key], METALLIC.get(key, 0.0))
    nt = m.node_tree
    nd, ln, b = nt.nodes, nt.links, nt.nodes["Principled BSDF"]
    tone, geo = nd.new("ShaderNodeAttribute"), nd.new("ShaderNodeNewGeometry")
    tone.attribute_name = "tone"
    grain, span = nd.new("ShaderNodeTexNoise"), nd.new("ShaderNodeMapRange")
    grain.inputs["Scale"].default_value, grain.inputs["Detail"].default_value = 9.0, 9.0
    grain.inputs["Roughness"].default_value = 0.7
    span.inputs["From Min"].default_value, span.inputs["From Max"].default_value = 0.3, 0.7
    span.inputs["To Min"].default_value, span.inputs["To Max"].default_value = 0.82, 1.12
    ln.new(geo.outputs["Position"], grain.inputs["Vector"])
    ln.new(grain.outputs["Fac"], span.inputs["Value"])
    stain, wash = nd.new("ShaderNodeTexNoise"), nd.new("ShaderNodeMapRange")       # rain and lichen, across many stones
    stain.inputs["Scale"].default_value, stain.inputs["Detail"].default_value = 0.7, 5.0
    wash.inputs["From Min"].default_value, wash.inputs["From Max"].default_value = 0.35, 0.65
    wash.inputs["To Min"].default_value, wash.inputs["To Max"].default_value = 0.78, 1.08
    ln.new(geo.outputs["Position"], stain.inputs["Vector"])
    ln.new(stain.outputs["Fac"], wash.inputs["Value"])
    half, both = nd.new("ShaderNodeMath"), nd.new("ShaderNodeMath")
    half.operation = both.operation = "MULTIPLY"
    ln.new(tone.outputs["Fac"], half.inputs[0])
    ln.new(span.outputs["Result"], half.inputs[1])
    ln.new(half.outputs["Value"], both.inputs[0])
    ln.new(wash.outputs["Result"], both.inputs[1])
    col, mul = b.inputs["Base Color"], nd.new("ShaderNodeVectorMath")
    mul.operation = "SCALE"
    if col.is_linked:
        ln.new(col.links[0].from_socket, mul.inputs[0])
    else:
        mul.inputs[0].default_value = tuple(col.default_value)[:3]
    ln.new(both.outputs["Value"], mul.inputs["Scale"])
    ln.new(mul.outputs["Vector"], col)
    if not b.inputs["Normal"].is_linked:
        bump = nd.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.45, 0.012
        ln.new(grain.outputs["Fac"], bump.inputs["Height"])
        ln.new(bump.outputs["Normal"], b.inputs["Normal"])
    MATS[name] = m
    return m


if STONEWORK:
    c_stone = collection("Generated stonework (illustrative)", root)
    _sw = {k: np.fromfile(job_file(STONEWORK[k]), dtype=t) for k, t in
           (("verts", "<f4"), ("loops", "<i4"), ("sizes", "u1"), ("slots", "u1"), ("tones", "u1"))}
    for p in STONEWORK["parts"]:
        (v0, vn), (l0, ln_), (f0, fn) = p["verts"], p["loops"], p["faces"]
        V, L = _sw["verts"][3 * v0:3 * (v0 + vn)], _sw["loops"][l0:l0 + ln_]
        S = _sw["sizes"][f0:f0 + fn].astype(np.int32)
        if len(V) != 3 * vn or S.sum() != len(L) or not len(L) or L.min() < 0 or L.max() >= vn:
            die(2, "stonework %r: its files do not belong together" % p["name"])
        me = bpy.data.meshes.new(p["name"])
        me.vertices.add(vn)
        me.vertices.foreach_set("co", V)
        me.loops.add(len(L))
        me.loops.foreach_set("vertex_index", L)
        me.polygons.add(fn)
        me.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(S)[:-1]]).astype(np.int32))
        me.polygons.foreach_set("loop_total", S)
        me.update(calc_edges=True)
        for k in p["materials"]:
            me.materials.append(toned(k))
        me.polygons.foreach_set("material_index", _sw["slots"][f0:f0 + fn].astype(np.int32))
        me.attributes.new("tone", "FLOAT", "POINT").data.foreach_set("value", _sw["tones"][v0:v0 + vn].astype(np.float32) / 128.0)
        o = bpy.data.objects.new(p["name"], me)
        c_stone.objects.link(o)
        tag(o, p["props"])

# Terrace top: a walkable street-and-garden surface.
terrace_top = principled("terrace_top", "#a59b77", 0.95)
for t in spec.get("terraces", []):
    bm = bmesh.new()
    zt, zf = t["level"], t["foot"]
    ot = [bm.verts.new((r[0], r[1], zt)) for r in t["rows"]]
    it = [bm.verts.new((r[2], r[3], zt)) for r in t["rows"]]
    of = [bm.verts.new((r[0], r[1], zf)) for r in t["rows"]]
    inf = [bm.verts.new((r[2], r[3], zf)) for r in t["rows"]]
    tops, sides = [], []
    for i in range(len(ot) - 1):
        q = [ot[i], ot[i + 1], it[i + 1], it[i]]
        if len(set(q)) == 4 and (it[i].co - it[i + 1].co).length > 1e-3:
            tops.append(bm.faces.new(q))
        else:                                         # the summit sector: inner arc collapses
            tops.append(bm.faces.new([ot[i], ot[i + 1], it[i]]))
        sides.append(bm.faces.new([of[i], of[i + 1], ot[i + 1], ot[i]]))       # the riser
        if (it[i].co - it[i + 1].co).length > 1e-3:
            sides.append(bm.faces.new([inf[i + 1], inf[i], it[i], it[i + 1]]))
    for end in (0, len(ot) - 1):
        if not t.get("closed") and (it[end].co - ot[end].co).length > 1e-3:
            sides.append(bm.faces.new([of[end], ot[end], it[end], inf[end]]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.material_index = 0 if f.normal.z > 0.7 else 1
    me = bpy.data.meshes.new(t["props"]["name"])
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(t["props"]["name"], me)
    c_walls.objects.link(o)
    tag(o, t["props"])
    if t.get("drowned"):                              # kelp-black floor and wall under the sea
        me.materials.append(mat("kelp"))
        me.materials.append(mat("kelp"))
        if t["parapet"]:
            link(sweep_mesh(t["props"]["name"] + " — wall", t["parapet"]), c_walls, mat("kelp"))
        for di, rows in enumerate(t.get("dry_wall", [])):  # dry-land stretches of a drowned wall
            link(sweep_mesh(t["props"]["name"] + " — wall on the isthmus %d" % di, rows),
                 c_walls, mat("grey_block"))
        continue
    me.materials.append(terrace_top)
    me.materials.append(ringwall_material(t["repair"]))
    lo, hi = t["band_lo"], t["band_hi"]
    ba = me.attributes.new("band", "FLOAT", "POINT")
    ba.data.foreach_set("value", [(v.co.z - lo) / max(hi - lo, 0.1) for v in me.vertices])
    pp = sweep_mesh(t["props"]["name"] + " — parapet", t["parapet"])
    link(pp, c_walls, mat("white_stone"))
    cap = [[r[0], r[1], r[2], r[3], r[4] + 0.35, r[4]] for r in t["parapet"]]
    link(sweep_mesh(t["props"]["name"] + " — orichalcum cap", cap), c_walls, mat("orichalcum"))

# ── the fill: one mesh per class, built in numpy ─────────────────────────────────────────
FL = spec.get("fill")
if FL and FL["count"]:
    rows = np.fromfile(job_file(FL["rows"]), dtype=np.float32).reshape(-1, FL["stride"])
    cls = np.fromfile(job_file(FL["classes_file"]), dtype=np.uint8)
    c_fillb = collection("Generated fill — buildings, ruins, camps, gardens (illustrative)", root)
    for ci, cdef in enumerate(FL["classes"]):
        R = rows[cls == ci]
        if not len(R):
            continue
        e, n, z0, hh, w, d, ax, ay = (c[:, None] for c in R.T)
        px, py = -ay, ax
        N = len(R)
        tv, faces, slots = archetype(cdef["shape"], cdef.get("params"))
        TV = np.array(tv, np.float64)                  # (k, 6): sx ox sy oy sz oz
        lx = TV[:, 0] * w + TV[:, 1]
        ly = TV[:, 2] * d + TV[:, 3]
        nv_ = len(tv)
        V = np.empty((N, nv_, 3), np.float32)
        V[..., 0] = e + ax * lx + px * ly
        V[..., 1] = n + ay * lx + py * ly
        V[..., 2] = z0 + TV[:, 4] * hh + TV[:, 5]
        base = (np.arange(N) * nv_)[:, None]
        loops = np.concatenate([np.array(f)[None, :] + base for f in faces], axis=1).ravel()
        sizes = np.tile([len(f) for f in faces], N)
        me = bpy.data.meshes.new("fill — " + cdef["name"])
        me.vertices.add(N * nv_)
        me.vertices.foreach_set("co", V.ravel())
        me.loops.add(len(loops))
        me.loops.foreach_set("vertex_index", loops.astype(np.int32))
        me.polygons.add(len(sizes))
        starts = np.concatenate([[0], np.cumsum(sizes)[:-1]])
        me.polygons.foreach_set("loop_start", starts.astype(np.int32))
        me.polygons.foreach_set("loop_total", sizes.astype(np.int32))
        me.update(calc_edges=True)
        # Blender 4.1+ shades a face smooth unless it is marked sharp: a box must be flat
        sf = me.attributes.new("sharp_face", "BOOLEAN", "FACE")
        sf.data.foreach_set("value", np.ones(len(sizes), dtype=bool))
        o = link(bpy.data.objects.new("Fill — %s (%d)" % (cdef["name"], N), me), c_fillb,
                 mat(cdef["material"]))
        if 1 in slots:                                 # the roof (canopy, piles) material
            me.materials.append(mat(cdef.get("material2", cdef["material"])))
            me.polygons.foreach_set("material_index", np.tile(np.array(slots, np.int32), N))
        tag(o, {"source": FL["source"], "generated": True, "count": N, "shape": cdef["shape"]})

# ── scatter layers: one prototype per kind, instanced onto its points (kit v3) ────────────
def proto_mesh(name, shape, params):
    """A scatter prototype at w = d = h = 1 (its template's shares; offsets are not used)."""
    tv, faces, slots = archetype(shape, params)
    me = bpy.data.meshes.new(name)
    me.from_pydata([(sx + ox, sy + oy, sz + oz) for sx, ox, sy, oy, sz, oz in tv], [],
                   [tuple(f) for f in faces])
    me.update(calc_edges=True)
    sf = me.attributes.new("sharp_face", "BOOLEAN", "FACE")
    sf.data.foreach_set("value", np.ones(len(faces), dtype=bool))
    return me, slots


def scatter_group(name, proto):
    """Instance on Points: ``proto`` on every point, rotated by its ``rot`` (Euler XYZ: roll,
    0, yaw) and scaled by its ``scl`` (w, d, h). The instances are never realised, so the .blend
    keeps one prototype and the points."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nd, ln = ng.nodes, ng.links
    gi, go = nd.new("NodeGroupInput"), nd.new("NodeGroupOutput")
    iop, oi = nd.new("GeometryNodeInstanceOnPoints"), nd.new("GeometryNodeObjectInfo")
    oi.inputs["Object"].default_value = proto
    attrs = []
    for nm in ("rot", "scl"):
        a = nd.new("GeometryNodeInputNamedAttribute")
        a.data_type = "FLOAT_VECTOR"
        a.inputs["Name"].default_value = nm
        attrs.append(a)
    ln.new(gi.outputs[0], iop.inputs["Points"])
    ln.new(oi.outputs["Geometry"], iop.inputs["Instance"])
    ln.new(attrs[0].outputs["Attribute"], iop.inputs["Rotation"])
    ln.new(attrs[1].outputs["Attribute"], iop.inputs["Scale"])
    ln.new(iop.outputs[0], go.inputs[0])
    return ng


_LIB_CACHE = {}
LOOKS_USED = {}   # look plugin file -> [kind names drawn in it] (site_look.py)


def look_module(look):
    """The look plugin a kind's ``library.look`` names, loaded from its file."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import site_look
    return site_look.load_path(look["plugin"])


STATE_MATS = {}


def state_mat(gm):
    """A state glb material redrawn as one plain material keyed by its name
    (``d5a_slot0.burnt``, ``d5a_slot1.stump``, ``d5a_slot0.windthrown.soil``...), in the glb's
    own colour (already linear). One per name so a thousand stumps share three. the
    watercolour swap replaces the body of this; the names stay the contract."""
    name = gm.name if gm else "state"
    if name not in STATE_MATS:
        col = (0.3, 0.3, 0.3, 1.0)
        if gm is not None and gm.use_nodes:
            b = gm.node_tree.nodes.get("Principled BSDF")
            if b is not None:
                col = tuple(b.inputs["Base Color"].default_value)
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = col
        b.inputs["Roughness"].default_value = 0.95
        STATE_MATS[name] = m
    return STATE_MATS[name]


def library_protos(kd, parent):
    """A kind's baked procedural models (``library``, from proclib.py) as one
    collection of prototypes, each scaled to a 1 x 1 x 1 box standing on its origin so the
    instance's (w, d, h) scale sizes it like an archetype. Face slot 0 takes the kind's
    ``material``, slot 1 its ``material2``. Kinds sharing a file list share the collection.

    A state's variants (``library.state``) are not boxed: each is divided by its
    standing source's height (``frame_m``, uniformly), origin kept at the plant's foot, so a
    0.5 m stump stays 0.5 m and a felled trunk keeps its length; the instance's scale is then
    the one height figure (see the scatter loop). Their paint is the glb's own materials,
    one per name, because the kind's living colours would draw char as leaf."""
    lib = kd["library"]
    state = lib.get("state")
    look = None if state else lib.get("look")
    if look:
        plugin = look_module(look)
        LOOKS_USED.setdefault(look["plugin"], []).append(kd["name"])
    own = lib.get("paint") == "own"                            # a premade mesh keeps its own materials
    key = (tuple(lib["files"]), kd["material"], kd.get("material2", kd["material"]), state, own,
           json.dumps(look, sort_keys=True) if look else None)
    if key in _LIB_CACHE:
        return _LIB_CACHE[key]
    coll = collection("Proclib — " + kd["library"]["preset"] + " (" + kd["name"] + ")", parent)
    for rel in kd["library"]["files"]:
        if look:
            # A LOOK (a plugin, site_look.py): the plugin imports the model and returns its
            # parts, already prepared ONCE here (per variant, never per instance) and named
            # for its apply() to find. The parts are joined back into one object so the
            # scatter still picks one prototype per tree.
            parts = plugin.prepare(job_file(rel), os.path.splitext(os.path.basename(rel))[0], look)
            objs = [p[0] for p in sorted(parts, key=lambda t: t[0].name)]
            with bpy.context.temp_override(active_object=objs[0], selected_editable_objects=objs):
                if len(objs) > 1:
                    bpy.ops.object.join()
            o = objs[0]
            co = np.empty(len(o.data.vertices) * 3, np.float32)
            o.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            lo, hi = co.min(0), co.max(0)
            size = np.maximum(hi - lo, 1e-6)
            co = (co - np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])) / size
            o.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
            o.data.update()
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
            o.name = "Proclib — " + os.path.splitext(os.path.basename(rel))[0]
            o.hide_render = o.hide_viewport = True
            continue
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=job_file(rel))
        new = [o for o in bpy.data.objects if o not in before]
        meshes = [o for o in new if o.type == "MESH"]
        for o in meshes:
            o.data.transform(o.matrix_world)
            o.parent = None
            o.matrix_world = Matrix()
        for o in new:
            if o.type != "MESH":
                bpy.data.objects.remove(o)
        if not meshes:
            continue
        o = meshes[0]
        if len(meshes) > 1:
            with bpy.context.temp_override(active_object=o, selected_editable_objects=meshes):
                bpy.ops.object.join()
        names = [m.name if m else "" for m in o.data.materials]
        mi = np.zeros(len(o.data.polygons), np.int32)
        o.data.polygons.foreach_get("material_index", mi)
        if state:
            glb_mats = list(o.data.materials)
            o.data.materials.clear()
            for gm in glb_mats:
                o.data.materials.append(state_mat(gm))
            if not glb_mats:
                o.data.materials.append(mat(kd["material"]))
            o.data.polygons.foreach_set("material_index", np.clip(mi, 0, max(len(glb_mats) - 1, 0)))
            co = np.empty(len(o.data.vertices) * 3, np.float32)
            o.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            fi = lib["files"].index(rel)
            fr = (lib.get("frame_m") or [None] * len(lib["files"]))[fi]
            ref = float(fr[2]) if fr else float(max(co[:, 2].max() - co[:, 2].min(), 1e-6))
            o.data.vertices.foreach_set("co", (co / max(ref, 1e-6)).astype(np.float32).ravel())
            o.data.update()
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
            o.name = "Proclib — " + os.path.splitext(os.path.basename(rel))[0]
            o.hide_render = o.hide_viewport = True
            continue
        if not (own and any(names)):
            slot = np.array([1 if n.startswith("d5a_slot1") else 0 for n in names] or [0], np.int32)
            mi = slot[np.clip(mi, 0, len(slot) - 1)]
            o.data.materials.clear()
            o.data.materials.append(mat(kd["material"]))
            o.data.materials.append(mat(kd.get("material2", kd["material"])))
            o.data.polygons.foreach_set("material_index", mi)
        co = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        lo, hi = co.min(0), co.max(0)
        size = np.maximum(hi - lo, 1e-6)
        co = (co - np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])) / size
        o.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
        o.data.update()
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
        o.name = "Proclib — " + os.path.splitext(os.path.basename(rel))[0]
        o.hide_render = o.hide_viewport = True
    coll.hide_render = True
    _LIB_CACHE[key] = coll
    return coll


def library_group(name, coll):
    """As ``scatter_group``, but the instance is picked from ``coll``'s models, cycling by
    point index (Pick Instance wraps), so neighbouring trees differ."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nd, ln = ng.nodes, ng.links
    gi, go = nd.new("NodeGroupInput"), nd.new("NodeGroupOutput")
    iop, ci = nd.new("GeometryNodeInstanceOnPoints"), nd.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    iop.inputs["Pick Instance"].default_value = True
    attrs = []
    for nm in ("rot", "scl"):
        a = nd.new("GeometryNodeInputNamedAttribute")
        a.data_type = "FLOAT_VECTOR"
        a.inputs["Name"].default_value = nm
        attrs.append(a)
    ix = nd.new("GeometryNodeInputIndex")
    ln.new(gi.outputs[0], iop.inputs["Points"])
    ln.new(ci.outputs["Instances"], iop.inputs["Instance"])
    ln.new(ix.outputs["Index"], iop.inputs["Instance Index"])
    ln.new(attrs[0].outputs["Attribute"], iop.inputs["Rotation"])
    ln.new(attrs[1].outputs["Attribute"], iop.inputs["Scale"])
    ln.new(iop.outputs[0], go.inputs[0])
    return ng


def hero_materials(hero):
    """(bark, leaf) of a hero tree, from its photographed maps. Light passes through the leaves."""
    def tex(nt, cfg, role, colour):
        t_ = nt.nodes.new("ShaderNodeTexImage")
        t_.image = bpy.data.images.load(job_file(cfg["maps"][role]["file"]), check_existing=True)
        t_.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
        return t_.outputs["Color"]
    out = []
    for part in ("bark", "leaf"):
        cfg = hero[part]
        mt = bpy.data.materials.new("hero %s %s" % (hero["preset"], part))
        mt.use_nodes = True
        nt = mt.node_tree
        b_ = nt.nodes["Principled BSDF"]
        out.append(mt)
        if part == "bark":
            nt.links.new(tex(nt, cfg, "color", True), b_.inputs["Base Color"])
            nt.links.new(tex(nt, cfg, "roughness", False), b_.inputs["Roughness"])
            bump = nt.nodes.new("ShaderNodeBump")             # what is finer than the mesh's own furrows
            bump.inputs["Distance"].default_value, bump.inputs["Strength"].default_value = cfg["depth_m"] * 0.5, 0.6
            nt.links.new(tex(nt, cfg, "height", False), bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], b_.inputs["Normal"])
            continue
        hsv, pos, spot = nt.nodes.new("ShaderNodeHueSaturation"), nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeMapRange")
        nt.links.new(pos.outputs["Random Per Island"], spot.inputs["Value"])   # no two leaves quite alike
        spot.inputs["To Min"].default_value, spot.inputs["To Max"].default_value = 0.65 * cfg["value"], 1.35 * cfg["value"]
        nt.links.new(spot.outputs["Result"], hsv.inputs["Value"])
        nt.links.new(tex(nt, cfg, "color", True), hsv.inputs["Color"])
        nt.links.new(hsv.outputs["Color"], b_.inputs["Base Color"])
        b_.inputs["Roughness"].default_value = 0.45
        thru, mx = nt.nodes.new("ShaderNodeBsdfTranslucent"), nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(hsv.outputs["Color"], thru.inputs["Color"])
        mx.inputs[0].default_value = 0.4
        nt.links.new(b_.outputs[0], mx.inputs[1])
        nt.links.new(thru.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return out


def hero_protos(kd, parent):
    """A kind's hero trees, each divided by its height and no more, so an instance scaled by the
    height its row asks for keeps the tree's own proportions."""
    hero = kd["hero"]
    coll = collection("Hero — %s (%s)" % (hero["preset"], kd["name"]), parent)
    mats = dict(zip(("hero_bark", "hero_leaf"), hero_materials(hero)))
    for f in hero["files"]:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=job_file(f["file"]))
        new = [o for o in bpy.data.objects if o not in before]
        meshes = sorted((o for o in new if o.type == "MESH"), key=lambda o: o.name)
        for o in meshes:
            o.data.transform(Matrix.Scale(1.0 / f["height_m"], 4) @ o.matrix_world)
            o.parent, o.matrix_world = None, Matrix()
            for i, m in enumerate(list(o.data.materials)):
                o.data.materials[i] = mats[m.name.split(".")[0]]
        for o in new:
            if o.type != "MESH":
                bpy.data.objects.remove(o)
        o = meshes[0]
        with bpy.context.temp_override(active_object=o, selected_editable_objects=meshes):
            bpy.ops.object.join()
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
        o.name = "Hero — " + os.path.splitext(os.path.basename(f["file"]))[0]
        o.hide_render = o.hide_viewport = True
    return coll


def only_where(ng, near, metres):
    """Make an instancing group draw just its points nearer than ``metres`` to the camera, or just
    the rest. Returns the ``Eye`` socket and the cut, for ``set_eye``."""
    eye = ng.interface.new_socket("Eye", in_out="INPUT", socket_type="NodeSocketVector")
    nd, ln = ng.nodes, ng.links
    gi = next(n for n in nd if n.bl_idname == "NodeGroupInput")
    dist, cut = nd.new("ShaderNodeVectorMath"), nd.new("ShaderNodeMath")
    dist.operation = "DISTANCE"
    cut.operation = "LESS_THAN" if near else "GREATER_THAN"
    cut.inputs[1].default_value = float(metres)
    ln.new(nd.new("GeometryNodeInputPosition").outputs[0], dist.inputs[0])
    ln.new(gi.outputs[1], dist.inputs[1])
    ln.new(dist.outputs["Value"], cut.inputs[0])
    for iop in [n for n in nd if n.bl_idname == "GeometryNodeInstanceOnPoints"]:
        ln.new(cut.outputs[0], iop.inputs["Selection"])
    return eye.identifier, [(cut, float(metres))]


HERO_EYES = []
SC = spec.get("scatter")
SCATTER_COUNTS = {}
if SC and SC.get("count"):
    srows = np.fromfile(job_file(SC["rows"]), dtype=np.float32).reshape(-1, SC["stride"])
    skind = np.fromfile(job_file(SC["kinds_file"]), dtype=np.uint8)
    layers_on = SC.get("layers", {})
    c_scatter = collection("Scatter — trees, reeds, hulls, clutter (generated, instanced)", root)
    c_proto = collection("Scatter prototypes (not rendered)", c_scatter)
    c_layer = {}
    for ki, kd in enumerate(SC["kinds"]):
        R = srows[skind == ki]
        if not len(R) or layers_on.get(kd["layer"], True) is False:
            continue
        if kd["layer"] not in c_layer:
            c_layer[kd["layer"]] = collection("Scatter: " + kd["layer"], c_scatter)
        lib_coll = library_protos(kd, c_proto) if (kd.get("library") or {}).get("files") else None
        me, slots = proto_mesh("proto — " + kd["name"], kd["shape"], kd.get("params"))
        po = link(bpy.data.objects.new("Proto — " + kd["name"], me), c_proto, mat(kd["material"]))
        if 1 in slots:
            me.materials.append(mat(kd.get("material2", kd["material"])))
            me.polygons.foreach_set("material_index", np.array(slots, np.int32))
        po.hide_render = po.hide_viewport = True
        pts = bpy.data.meshes.new("points — " + kd["name"])
        pts.vertices.add(len(R))
        pts.vertices.foreach_set("co", np.ascontiguousarray(R[:, 0:3]).ravel())
        rot = np.zeros((len(R), 3), np.float32)
        rot[:, 0], rot[:, 2] = R[:, 7], R[:, 6]
        a = pts.attributes.new("rot", "FLOAT_VECTOR", "POINT")
        a.data.foreach_set("vector", rot.ravel())
        scl = np.ascontiguousarray(R[:, 3:6])
        if lib_coll is not None and kd["library"].get("state"):
            scl = np.repeat(R[:, 5:6], 3, axis=1)           # uniform: a felled tree is not squeezed
            if kd["library"].get("yaw") is not None:        # the scene's bearing, not a random yaw
                rot[:, 2] = kd["library"]["yaw"]
                a.data.foreach_set("vector", rot.ravel())
        a = pts.attributes.new("scl", "FLOAT_VECTOR", "POINT")
        a.data.foreach_set("vector", np.ascontiguousarray(scl).ravel())
        o = bpy.data.objects.new("Scatter — %s (%d)" % (kd["name"], len(R)), pts)
        c_layer[kd["layer"]].objects.link(o)
        md = o.modifiers.new("instance " + kd["name"], "NODES")
        md.node_group = (library_group("scatter — " + kd["name"], lib_coll) if lib_coll is not None
                         else scatter_group("scatter — " + kd["name"], po))
        if kd.get("hero"):
            HERO_EYES.append((md, *only_where(md.node_group, False, kd["hero"]["near_m"])))
            hp = pts.copy()
            hp.name = "hero points — " + kd["name"]
            hp.attributes["scl"].data.foreach_set("vector", np.repeat(R[:, 5:6], 3, axis=1).ravel())
            ho = bpy.data.objects.new("Scatter hero — " + kd["name"], hp)
            c_layer[kd["layer"]].objects.link(ho)
            hm = ho.modifiers.new("hero " + kd["name"], "NODES")
            hm.node_group = library_group("hero — " + kd["name"], hero_protos(kd, c_proto))
            HERO_EYES.append((hm, *only_where(hm.node_group, True, kd["hero"]["near_m"])))
            tag(ho, {"source": kd["hero"]["source"], "generated": True, "near_m": kd["hero"]["near_m"],
                     "licence": "; ".join("%s: %s" % (kd["hero"][p]["id"], kd["hero"][p]["licence"]) for p in ("bark", "leaf"))})
        tag(o, {"source": SC.get("source", ""), "generated": True, "count": len(R),
                "layer": kd["layer"], "kind": kd["name"], "shape": kd["shape"],
                "band": SC.get("band") or "",
                "proclib": kd["library"]["preset"] if lib_coll is not None else ""})
        SCATTER_COUNTS[kd["name"]] = len(R)
    print("scatter:", json.dumps(SCATTER_COUNTS), flush=True)


# ── tangled banks: baked mixed patches, three levels of detail by distance ─────────────────
def bank_group(name, coll, n_var, near, far):
    """Instance on Points picking, per point, prototype ``variant + n_var * level`` from
    ``coll`` (hero, then mid, then far shells, each n_var long), the level from the point's
    distance to the ``Eye`` input: under ``near`` hero, under ``far`` mid, else the shells."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    eye = ng.interface.new_socket("Eye", in_out="INPUT", socket_type="NodeSocketVector")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nd, ln = ng.nodes, ng.links
    gi, go = nd.new("NodeGroupInput"), nd.new("NodeGroupOutput")
    iop, ci = nd.new("GeometryNodeInstanceOnPoints"), nd.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    iop.inputs["Pick Instance"].default_value = True
    rot = nd.new("GeometryNodeInputNamedAttribute")
    rot.data_type = "FLOAT_VECTOR"
    rot.inputs["Name"].default_value = "rot"
    var = nd.new("GeometryNodeInputNamedAttribute")
    var.data_type = "FLOAT"
    var.inputs["Name"].default_value = "var"
    pos = nd.new("GeometryNodeInputPosition")
    dist = nd.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    ln.new(pos.outputs[0], dist.inputs[0])
    ln.new(gi.outputs[1], dist.inputs[1])
    g1, g2 = nd.new("ShaderNodeMath"), nd.new("ShaderNodeMath")
    g1.operation = g2.operation = "GREATER_THAN"
    g1.inputs[1].default_value, g2.inputs[1].default_value = float(near), float(far)
    ln.new(dist.outputs["Value"], g1.inputs[0])
    ln.new(dist.outputs["Value"], g2.inputs[0])
    lvl = nd.new("ShaderNodeMath")
    lvl.operation = "ADD"
    ln.new(g1.outputs[0], lvl.inputs[0])
    ln.new(g2.outputs[0], lvl.inputs[1])
    idx = nd.new("ShaderNodeMath")
    idx.operation = "MULTIPLY_ADD"                   # level * n_var + variant
    idx.inputs[1].default_value = float(n_var)
    ln.new(lvl.outputs[0], idx.inputs[0])
    ln.new(var.outputs["Attribute"], idx.inputs[2])
    ln.new(gi.outputs[0], iop.inputs["Points"])
    ln.new(ci.outputs["Instances"], iop.inputs["Instance"])
    ln.new(idx.outputs[0], iop.inputs["Instance Index"])
    ln.new(rot.outputs["Attribute"], iop.inputs["Rotation"])
    ln.new(iop.outputs[0], go.inputs[0])
    return ng, eye.identifier, [(g1, float(near)), (g2, float(far))]


BANK_EYES = []
BK = spec.get("banks")
if BK and BK.get("count"):
    brows = np.fromfile(job_file(BK["rows"]), dtype=np.float32).reshape(-1, BK["stride"])
    c_banks = collection("Tangled banks (generated, instanced by distance)", root)
    c_bproto = collection("Bank prototypes (not rendered)", c_banks)
    nv = len(BK["variants"])
    for lod in ("hero", "mid", "far"):                 # collection order is the pick index
        for v in BK["variants"]:
            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=job_file(v["files"][lod]))
            new = [o for o in bpy.data.objects if o not in before]
            meshes = [o for o in new if o.type == "MESH"]
            for o in meshes:
                o.data.transform(o.matrix_world)
                o.parent = None
                o.matrix_world = Matrix()
            for o in new:
                if o.type != "MESH":
                    bpy.data.objects.remove(o)
            o = meshes[0]
            if len(meshes) > 1:
                with bpy.context.temp_override(active_object=o, selected_editable_objects=meshes):
                    bpy.ops.object.join()
            glb_mats = list(o.data.materials)
            mi = np.zeros(len(o.data.polygons), np.int32)
            o.data.polygons.foreach_get("material_index", mi)
            o.data.materials.clear()
            for gm in glb_mats:
                o.data.materials.append(state_mat(gm))
            o.data.polygons.foreach_set("material_index", mi)
            for c in list(o.users_collection):
                c.objects.unlink(o)
            c_bproto.objects.link(o)
            o.name = "%02d %s — %s" % (len(c_bproto.objects), lod, v["name"])
            o.hide_render = o.hide_viewport = True
    c_bproto.hide_render = True
    pts = bpy.data.meshes.new("points — banks")
    pts.vertices.add(len(brows))
    pts.vertices.foreach_set("co", np.ascontiguousarray(brows[:, 0:3]).ravel())
    rot = np.zeros((len(brows), 3), np.float32)
    rot[:, 2] = brows[:, 3]
    a = pts.attributes.new("rot", "FLOAT_VECTOR", "POINT")
    a.data.foreach_set("vector", rot.ravel())
    a = pts.attributes.new("var", "FLOAT", "POINT")
    a.data.foreach_set("value", np.ascontiguousarray(brows[:, 5]))
    o = bpy.data.objects.new("Banks — %s (%d)" % (BK["key"], len(brows)), pts)
    c_banks.objects.link(o)
    ng, sock, cuts = bank_group("banks — " + BK["key"], c_bproto, nv, BK["near_m"], BK["mid_m"])
    md = o.modifiers.new("banks", "NODES")
    md.node_group = ng
    BANK_EYES.append((md, sock, cuts))
    tag(o, {"source": BK.get("source", ""), "generated": True, "count": len(brows), "key": BK["key"],
            "near_m": BK["near_m"], "mid_m": BK["mid_m"]})
    print("banks:", json.dumps({"key": BK["key"], "count": len(brows), "variants": nv}), flush=True)

# ── the economy (v5): tracks, then work yards, people, beasts and smoke, instanced ────────
def culled_group(name, proto, reach):
    """Instance on Points like ``scatter_group``, but only the points within ``reach`` metres of
    the group's ``Eye`` input, which the render loop sets to each camera's position in turn, so
    a small thing far off is never drawn (distance discipline)."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    eye = ng.interface.new_socket("Eye", in_out="INPUT", socket_type="NodeSocketVector")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nd, ln = ng.nodes, ng.links
    gi, go = nd.new("NodeGroupInput"), nd.new("NodeGroupOutput")
    iop, oi = nd.new("GeometryNodeInstanceOnPoints"), nd.new("GeometryNodeObjectInfo")
    oi.inputs["Object"].default_value = proto
    attrs = []
    for nm in ("rot", "scl"):
        a = nd.new("GeometryNodeInputNamedAttribute")
        a.data_type = "FLOAT_VECTOR"
        a.inputs["Name"].default_value = nm
        attrs.append(a)
    pos = nd.new("GeometryNodeInputPosition")
    dist = nd.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    lt = nd.new("ShaderNodeMath")
    lt.operation = "LESS_THAN"
    lt.inputs[1].default_value = float(reach)
    ln.new(pos.outputs[0], dist.inputs[0])
    ln.new(gi.outputs[1], dist.inputs[1])
    ln.new(dist.outputs["Value"], lt.inputs[0])
    ln.new(gi.outputs[0], iop.inputs["Points"])
    ln.new(lt.outputs[0], iop.inputs["Selection"])
    ln.new(oi.outputs["Geometry"], iop.inputs["Instance"])
    ln.new(attrs[0].outputs["Attribute"], iop.inputs["Rotation"])
    ln.new(attrs[1].outputs["Attribute"], iop.inputs["Scale"])
    ln.new(iop.outputs[0], go.inputs[0])
    return ng, eye.identifier, [(lt, float(reach))]


ECON_COUNTS, ECON_EYES = {}, []        # (modifier, socket id, [(compare node, metres)]) per culled kind
if EC:
    c_econ = collection("Economy — tracks, work yards, people, smoke (generated)", root)
    c_tracks = collection("Economy: tracks", c_econ)
    for ti, t in enumerate(EC.get("tracks", [])):
        for ri, rb in enumerate(t.get("ribbons", [])):
            if len(rb["rows"]) < 2 or (NEAR and t.get("worn")):   # a worn track is trodden into the near ground
                continue
            o = sweep_mesh("Track %d.%d — %s" % (ti, ri, t["name"]), rb["rows"])
            link(o, c_tracks, wm if rb["material"] == "water" else mat(rb["material"]))
            tag(o, {"source": EC.get("source", ""), "generated": True, "mode": t["mode"],
                    "length_m": t.get("length_m", 0.0)})
    EI = EC.get("instances") or {}
    if EI.get("count"):
        erows = np.fromfile(job_file(EI["rows"]), dtype=np.float32).reshape(-1, EI["stride"])
        ekind = np.fromfile(job_file(EI["kinds_file"]), dtype=np.uint8)
        layers_on = EC.get("layers", {})
        c_eproto = collection("Economy prototypes (not rendered)", c_econ)
        c_elayer = {}
        for ki, kd in enumerate(EI["kinds"]):
            R = erows[ekind == ki]
            if not len(R) or layers_on.get(kd["layer"], True) is False:
                continue
            if kd["layer"] not in c_elayer:
                c_elayer[kd["layer"]] = collection("Economy: " + kd["layer"], c_econ)
            me, slots = proto_mesh("eproto — " + kd["name"], kd["shape"], kd.get("params"))
            po = link(bpy.data.objects.new("EProto — " + kd["name"], me), c_eproto, mat(kd["material"]))
            if 1 in slots:
                me.materials.append(mat(kd.get("material2", kd["material"])))
                me.polygons.foreach_set("material_index", np.array(slots, np.int32))
            po.hide_render = po.hide_viewport = True
            pts = bpy.data.meshes.new("epoints — " + kd["name"])
            pts.vertices.add(len(R))
            pts.vertices.foreach_set("co", np.ascontiguousarray(R[:, 0:3]).ravel())
            rot = np.zeros((len(R), 3), np.float32)
            rot[:, 0], rot[:, 2] = R[:, 7], R[:, 6]
            a = pts.attributes.new("rot", "FLOAT_VECTOR", "POINT")
            a.data.foreach_set("vector", rot.ravel())
            a = pts.attributes.new("scl", "FLOAT_VECTOR", "POINT")
            a.data.foreach_set("vector", np.ascontiguousarray(R[:, 3:6]).ravel())
            o = bpy.data.objects.new("Economy — %s (%d)" % (kd["name"], len(R)), pts)
            c_elayer[kd["layer"]].objects.link(o)
            md = o.modifiers.new("instance " + kd["name"], "NODES")
            ng, sock, cuts = culled_group("economy — " + kd["name"], po, kd.get("show_m", 1e9))
            md.node_group = ng
            ECON_EYES.append((md, sock, cuts))
            tag(o, {"source": EC.get("source", ""), "generated": True, "count": len(R),
                    "layer": kd["layer"], "kind": kd["name"], "shape": kd["shape"],
                    "show_m": kd.get("show_m", 0)})
            ECON_COUNTS[kd["name"]] = len(R)
    print("economy:", json.dumps(ECON_COUNTS), flush=True)


# ── ground cover (kit v8): clumps instanced by the hundred thousand, bent by the wind ──────
def grass_group(name, coll, wind):
    """Instance on Points where each point picks, every frame, the pose of its clump that the
    wind there bends it to, and leans the little way left to the next pose."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nd, ln = ng.nodes, ng.links

    def math_(op, *vals):
        m_ = nd.new("ShaderNodeMath")
        m_.operation = op
        for sock, v in zip(m_.inputs, vals):
            if hasattr(v, "is_output"):
                ln.new(v, sock)
            else:
                sock.default_value = v
        return m_.outputs[0]

    def attr(nm, kind="FLOAT"):
        a_ = nd.new("GeometryNodeInputNamedAttribute")
        a_.data_type = kind
        a_.inputs["Name"].default_value = nm
        return a_.outputs["Attribute"]
    gi, go = nd.new("NodeGroupInput"), nd.new("NodeGroupOutput")
    iop, ci = nd.new("GeometryNodeInstanceOnPoints"), nd.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    iop.inputs["Pick Instance"].default_value = True
    strength = 0.0
    if wind:
        sec, sep = nd.new("GeometryNodeInputSceneTime").outputs["Seconds"], nd.new("ShaderNodeSeparateXYZ")
        ln.new(nd.new("GeometryNodeInputPosition").outputs[0], sep.inputs[0])
        strength, waves = wind_waves(wind)
        calm = strength
        for x_, y_, o_, p_, a_ in waves:
            at = math_("MULTIPLY_ADD", sep.outputs[0], x_, math_("MULTIPLY_ADD", sep.outputs[1], y_, math_("MULTIPLY_ADD", sec, -o_, p_)))
            strength = math_("MULTIPLY_ADD", math_("SINE", at), a_, strength)
        # each clump also shivers on its own, faster the smaller its phase
        ph = attr("phase")
        shiver = math_("SINE", math_("MULTIPLY_ADD", sec, math_("MULTIPLY_ADD", ph, -4.0, 11.0), math_("MULTIPLY", ph, 628.0)))
        strength = math_("MULTIPLY_ADD", shiver, 0.05 * calm, strength)
    level = math_("MULTIPLY", math_("MINIMUM", math_("MAXIMUM", strength, 0.0), 1.0), float(GRASS_POSES - 1))
    pose = math_("FLOOR", level)
    lean = math_("MULTIPLY", math_("SUBTRACT", level, pose), 0.6 * GRASS_BEND / (GRASS_POSES - 1))
    turn = nd.new("ShaderNodeCombineXYZ")
    ln.new(lean, turn.inputs[1])
    ln.new(attr("yaw"), turn.inputs[2])
    ln.new(gi.outputs[0], iop.inputs["Points"])
    ln.new(ci.outputs["Instances"], iop.inputs["Instance"])
    ln.new(math_("MULTIPLY_ADD", attr("var"), float(GRASS_POSES), pose), iop.inputs["Instance Index"])
    ln.new(turn.outputs[0], iop.inputs["Rotation"])
    ln.new(attr("scl", "FLOAT_VECTOR"), iop.inputs["Scale"])
    ln.new(iop.outputs[0], go.inputs[0])
    return ng


def leaf_material(name, rgb):
    """A blade: light passes through it, and no two clumps are quite the same tone."""
    mt = bpy.data.materials.new(name)
    mt.use_nodes = True
    n_, l_ = mt.node_tree.nodes, mt.node_tree.links
    b_, out = n_["Principled BSDF"], n_["Material Output"]
    hsv, info, rng = n_.new("ShaderNodeHueSaturation"), n_.new("ShaderNodeObjectInfo"), n_.new("ShaderNodeMapRange")
    hsv.inputs["Color"].default_value = (*rgb, 1.0)
    rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = 0.7, 1.35
    l_.new(info.outputs["Random"], rng.inputs["Value"])
    l_.new(rng.outputs["Result"], hsv.inputs["Value"])
    l_.new(hsv.outputs["Color"], b_.inputs["Base Color"])
    b_.inputs["Roughness"].default_value = 0.55
    thru, mx = n_.new("ShaderNodeBsdfTranslucent"), n_.new("ShaderNodeMixShader")
    l_.new(hsv.outputs["Color"], thru.inputs["Color"])
    mx.inputs[0].default_value = 0.35
    l_.new(b_.outputs[0], mx.inputs[1])
    l_.new(thru.outputs[0], mx.inputs[2])
    l_.new(mx.outputs[0], out.inputs["Surface"])
    return mt


GRASS, GRASS_COUNT = spec.get("grass"), None
if GRASS and GRASS.get("count"):
    WIND = wind_config(spec)
    grows = np.fromfile(job_file(GRASS["rows"]), dtype="<f4").reshape(-1, GRASS["stride"])
    gv = np.fromfile(job_file(GRASS["verts"]), dtype="<f4").reshape(-1, 3)
    gt = np.fromfile(job_file(GRASS["tris"]), dtype="<i4").reshape(-1, 3)
    gm_ = np.fromfile(job_file(GRASS["mats"]), dtype="u1")
    if len(grows) != GRASS["count"] or grows[:, 6].max() >= len(GRASS["variants"]):
        die(2, "grass: its files do not belong together")
    c_grass = collection("Ground cover (generated, instanced)", root)
    c_gproto = collection("Ground cover prototypes (not rendered)", c_grass)
    gmats = {k: [leaf_material("grass %s %s" % (k, m), rgb) for m, rgb in zip(GRASS["materials"], cols)]
             for k, cols in GRASS["colors"].items()}
    for vi, v in enumerate(GRASS["variants"]):                # collection order is the pick index
        (v0, vn_), (t0, tn_) = v["verts"], v["tris"]
        for pi_ in range(GRASS_POSES):
            a_ = GRASS_BEND * pi_ / (GRASS_POSES - 1)
            gme = bpy.data.meshes.new("grass %03d.%02d" % (vi, pi_))
            gme.from_pydata([bent(q, v["h"], a_) for q in gv[v0:v0 + vn_].tolist()] if pi_ else gv[v0:v0 + vn_].tolist(),
                            [], gt[t0:t0 + tn_].tolist())
            for m in gmats[v["kind"]]:
                gme.materials.append(m)
            gme.polygons.foreach_set("material_index", gm_[t0:t0 + tn_].astype(np.int32))
            o = bpy.data.objects.new("GProto %03d.%02d %s" % (vi, pi_, v["kind"]), gme)
            c_gproto.objects.link(o)
            o.hide_render = o.hide_viewport = True
    c_gproto.hide_render = True
    pts = bpy.data.meshes.new("points — ground cover")
    pts.vertices.add(len(grows))
    pts.vertices.foreach_set("co", np.ascontiguousarray(grows[:, 0:3]).ravel())
    # a clump is drawn bending toward its own +x, so its x is turned downwind, give or take
    toward = math.radians(270.0 - WIND["from_deg"]) if WIND else 0.0
    for nm, vals in (("yaw", grows[:, 3] + toward), ("var", grows[:, 6]), ("phase", grows[:, 7])):
        a = pts.attributes.new(nm, "FLOAT", "POINT")
        a.data.foreach_set("value", np.ascontiguousarray(vals, dtype=np.float32))
    a = pts.attributes.new("scl", "FLOAT_VECTOR", "POINT")
    a.data.foreach_set("vector", np.ascontiguousarray(grows[:, [4, 4, 5]]).ravel())
    o = bpy.data.objects.new("Ground cover (%d)" % len(grows), pts)
    c_grass.objects.link(o)
    md = o.modifiers.new("ground cover", "NODES")
    md.node_group = grass_group("ground cover", c_gproto, WIND)
    tag(o, {"source": GRASS.get("source", ""), "generated": True, "count": len(grows)})
    tri_n = np.array([v["tris"][1] for v in GRASS["variants"]])
    GRASS_COUNT = {"instances": len(grows), "triangles_drawn": int(tri_n[grows[:, 6].astype(int)].sum()),
                   "reach_m": GRASS["params"]["reach_m"]}
    print("ground cover:", json.dumps(GRASS_COUNT), flush=True)


def set_eye(loc, slack=0.0):
    """Point every culled economy kind, and the banks' levels of detail, at the camera about to
    render. A moving camera passes the middle of its path and, as ``slack``, the path's radius:
    every distance grows by it, so nothing appears or changes level in the middle of a shot."""
    for md, sock, cuts in ECON_EYES + BANK_EYES + HERO_EYES:
        for node, metres in cuts:
            node.inputs[1].default_value = metres + slack
        md[sock] = tuple(loc)
        md.id_data.update_tag()


# ── the hero edifice (``hero``; ``temple`` is read as an older name for it) ───────────────
TP = spec.get("hero") or spec.get("temple")
if TP:
    c_temple = collection(TP.get("collection", "Hero edifice"), c_canon)
    for p in TP["parts"]:
        bm = bmesh.new()
        e, n = p["at"]
        if p["kind"] == "box":
            ax, ay = p["axis"]
            px, py = -ay, ax
            w, d, z0, hh = p["w"], p["d"], p["z0"], p["h"]
            vs = []
            for z in (z0, z0 + hh):
                for sw, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    vs.append(bm.verts.new((e + ax * sw * w / 2 + px * sd * d / 2,
                                            n + ay * sw * w / 2 + py * sd * d / 2, z)))
            for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
                bm.faces.new([vs[i] for i in f])
        elif p["kind"] == "pyramid":                  # a square pyramid set on its axis
            ax, ay = p["axis"]
            px, py = -ay, ax
            w, d, z0, hh = p["w"], p["d"], p["z0"], p["h"]
            vs = [bm.verts.new((e + ax * sw * w / 2 + px * sd * d / 2,
                                n + ay * sw * w / 2 + py * sd * d / 2, z0))
                  for sw, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            apex = bm.verts.new((e, n, z0 + hh))
            bm.faces.new((vs[0], vs[3], vs[2], vs[1]))
            for k in range(4):
                bm.faces.new((vs[k], vs[(k + 1) % 4], apex))
        else:
            seg, rings_ = p["seg"], []
            for r, z in p["profile"]:
                if r < 1e-3:
                    rings_.append([bm.verts.new((e, n, p["z0"] + z))])
                    continue
                rings_.append([bm.verts.new((e + r * math.cos(2 * math.pi * k / seg),
                                             n + r * math.sin(2 * math.pi * k / seg), p["z0"] + z))
                               for k in range(seg)])
            for r0, r1 in zip(rings_, rings_[1:]):
                if len(r1) == 1:
                    for k in range(len(r0)):
                        bm.faces.new((r0[k], r0[(k + 1) % len(r0)], r1[0]))
                elif len(r0) == len(r1):
                    for k in range(len(r0)):
                        bm.faces.new((r0[k], r0[(k + 1) % len(r0)], r1[(k + 1) % len(r1)], r1[k]))
            if len(rings_[0]) > 2:
                bm.faces.new(rings_[0][::-1])
            if p.get("cap_top") and len(rings_[-1]) > 2:   # a drum's roof (opt-in)
                bm.faces.new(rings_[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(p["name"])
        bm.to_mesh(me)
        bm.free()
        if p["kind"] == "lathe" and hasattr(me, "shade_smooth"):
            me.shade_smooth()
        elif hasattr(me, "shade_flat"):
            me.shade_flat()
        o = link(bpy.data.objects.new(p["name"], me), c_temple, mat(p["material"]))
        tag(o, dict(TP["props"], **p.get("props", {})))   # a part may carry its own source

for ln in spec.get("lines", []):
    o = sweep_mesh(ln["props"]["name"], ln["rows"])
    m = wm if ln["material"] == "water" else mat(ln["material"])
    link(o, c_fill if ln["props"].get("generated") else c_canon, m)
    tag(o, ln["props"])

# ── footprints ─────────────────────────────────────────────────────────────────────────
for p in spec.get("polys", []):
    bm = bmesh.new()
    z0 = p["base"] - 1.5                              # bury the foot so a slope never shows a gap
    base = [bm.verts.new((e, n, z0)) for e, n in p["ring"]]
    f = bm.faces.new(base)
    bmesh.ops.recalc_face_normals(bm, faces=[f])
    if f.normal.z > 0:
        f.normal_flip()
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    top = [g for g in ext["geom"] if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=top, vec=(0, 0, p["height"] + 1.5))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(p["props"]["name"])
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(p["props"]["name"], me)
    link(o, c_fill if p["props"].get("generated") else c_canon, mat(p["material"]))
    tag(o, dict(p["props"], massing_height_m=p["height"]))

for pt in spec.get("points", []):
    e, n = pt["at"]
    if pt["shape"] not in ("cyl", "box") and pt["shape"] in ARCHETYPES:
        # a named point drawn as an archetype (a roofed building, a hull, a stack): footprint
        # w x d along rot_deg, height h, its foot at base; material2 is the roof
        w, d, h = pt["dims"]
        tv, faces, slots = archetype(pt["shape"], pt.get("params"))
        a = math.radians(pt.get("rot_deg", 0.0))
        ca, sa = math.cos(a), math.sin(a)
        verts = []
        for sx, ox, sy, oy, sz, oz in tv:
            x, y = sx * w + ox, sy * d + oy
            verts.append((e + ca * x - sa * y, n + sa * x + ca * y, pt["base"] + sz * h + oz))
        me = bpy.data.meshes.new(pt["props"]["name"])
        me.from_pydata(verts, [], [tuple(fc) for fc in faces])
        me.update(calc_edges=True)
        sf = me.attributes.new("sharp_face", "BOOLEAN", "FACE")
        sf.data.foreach_set("value", [True] * len(faces))
        o = bpy.data.objects.new(pt["props"]["name"], me)
        link(o, c_fill if pt["props"].get("generated") else c_canon, mat(pt["material"]))
        if 1 in slots:
            me.materials.append(mat(pt.get("material2", pt["material"])))
            me.polygons.foreach_set("material_index", [int(k) for k in slots])
        tag(o, pt["props"])
        continue
    if pt["shape"] == "cyl":
        r, h = pt["dims"]
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h + 1.0, vertices=24,
                                            location=(e, n, pt["base"] + h / 2 - 0.5))
    else:
        w, d, h = pt["dims"]
        bpy.ops.mesh.primitive_cube_add(size=1, location=(e, n, pt["base"] + h / 2 - 0.5))
        o = bpy.context.active_object
        o.scale = (w, d, h + 1.0)
        o.rotation_euler.z = math.radians(pt["rot_deg"])
    o = bpy.context.active_object
    o.name = pt["props"]["name"]
    for c in o.users_collection:
        c.objects.unlink(o)
    link(o, c_fill if pt["props"].get("generated") else c_canon, mat(pt["material"]))
    tag(o, pt["props"])

# ── light, world, cameras ──────────────────────────────────────────────────────────────
sun_d = bpy.data.lights.new("Sun", "SUN")
if "color" in spec["sun"]:
    sun_d.color = hexc(spec["sun"]["color"])[:3]
sun_d.angle = math.radians(1.5)
sun = bpy.data.objects.new("Sun", sun_d)
c_cams.objects.link(sun)


def sun_quat(az_deg, el_deg):
    az, el = math.radians(az_deg), math.radians(el_deg)
    to_sun = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    return (-to_sun).to_track_quat("-Z", "Y")


def fcurves_of(block):
    """A datablock's F-curves. Blender 5 keeps them in the action's channel bag for its slot."""
    ad = block.animation_data
    if hasattr(ad.action, "fcurves"):
        return list(ad.action.fcurves)
    return [fc for layer in ad.action.layers for strip in layer.strips
            for fc in strip.channelbag(ad.action_slot).fcurves]


def bake(ob, item, fields, pose, data_path, data_value):
    """Key ``ob`` on every frame of the job's whole range and one either side (motion blur looks
    past the ends), whatever --frames asks, so a part of a shot matches the whole. ``pose`` gives
    (location or None, quaternion) for the values at a frame; ``data_value`` the lens, scale or
    energy. Straight lines between frames; a ``hold`` steps half a frame early, which keeps the
    shutter from smearing a cut."""
    hold = item.get("interp") == "hold"
    a, b = TIME["frames"]
    ob.rotation_mode, last = "QUATERNION", None
    for f in range(a - 1, b + 2):
        v = keyed_at(item, fields, f)
        loc, q = pose(v)
        if last is not None and q.dot(last) < 0:       # the short way round between two frames
            q.negate()
        last = q.copy()
        at = f - 0.5 if hold else f
        if loc is not None:
            ob.location = loc
            ob.keyframe_insert("location", frame=at)
        ob.rotation_quaternion = q
        ob.keyframe_insert("rotation_quaternion", frame=at)
        setattr(ob.data, data_path, data_value(v))
        ob.data.keyframe_insert(data_path, frame=at)
    for block in (ob, ob.data):
        for fc in fcurves_of(block):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT" if hold else "LINEAR"


_sun0 = keyed_at(spec["sun"], SUN_FIELDS, (spec["sun"].get("keys") or [{"frame": 0}])[0]["frame"])
sun_d.energy = _sun0["energy"]
sun.rotation_euler = sun_quat(_sun0["azimuth_deg"], _sun0["elevation_deg"]).to_euler()
if spec["sun"].get("keys") and TIME["frames"]:
    bake(sun, spec["sun"], SUN_FIELDS, lambda v: (None, sun_quat(v["azimuth_deg"], v["elevation_deg"])),
         "energy", lambda v: v["energy"])

world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = hexc(spec.get("world", {}).get("color", "#c9d3d6"))
bg.inputs["Strength"].default_value = spec.get("world", {}).get("strength", 0.35)
hdri = spec.get("world", {}).get("hdri")
if hdri:
    # An equirectangular HDRI in the job folder lights the scene and fills the sky in place of
    # the flat colour. Its provenance (source, sha256, licence, credit) travels in the spec.
    wn, wl = world.node_tree.nodes, world.node_tree.links
    env = wn.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(job_file(hdri["file"]), check_existing=True)
    tc, mp = wn.new("ShaderNodeTexCoord"), wn.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value[2] = math.radians(hdri.get("rotation_deg", 0.0))
    wl.new(tc.outputs["Generated"], mp.inputs["Vector"])
    wl.new(mp.outputs["Vector"], env.inputs["Vector"])
    wl.new(env.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = hdri.get("strength", 1.0)
SKY = sky_config(spec.get("world") or {})
if SKY:
    # Blender's own physical sky, without its sun disc: the sun lamp is the sun. 4.2 calls the
    # model NISHITA and the haze dust; 5.x splits the model in two and says aerosol.
    sn = world.node_tree.nodes.new("ShaderNodeTexSky")
    for model in ("MULTIPLE_SCATTERING", "NISHITA"):
        try:
            sn.sky_type = model
            break
        except TypeError:
            continue
    sn.sun_disc = False
    sn.air_density, sn.ozone_density, sn.altitude = SKY["air"], SKY["ozone"], SKY["altitude_m"]
    setattr(sn, "aerosol_density" if hasattr(sn, "aerosol_density") else "dust_density", SKY["aerosol"])
    # the model is black under the horizon, which shows past the end of the sea or the ground:
    # every direction below it looks at the horizon instead
    _n, _l = world.node_tree.nodes, world.node_tree.links
    tc, up = _n.new("ShaderNodeTexCoord"), _n.new("ShaderNodeVectorMath")
    up.operation = "MAXIMUM"
    up.inputs[1].default_value = (-2.0, -2.0, 0.002)
    _l.new(tc.outputs["Generated"], up.inputs[0])
    _l.new(up.outputs["Vector"], sn.inputs["Vector"])
    _l.new(sn.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = SKY["strength"]

    def sky_to(v):
        sn.sun_elevation, sn.sun_rotation = math.radians(v["elevation_deg"]), math.radians(v["azimuth_deg"])
    sky_to(_sun0)
    if spec["sun"].get("keys") and TIME["frames"]:
        for f in range(TIME["frames"][0] - 1, TIME["frames"][1] + 2):
            sky_to(keyed_at(spec["sun"], SUN_FIELDS, f))
            sn.keyframe_insert("sun_elevation", frame=f)
            sn.keyframe_insert("sun_rotation", frame=f)
mist = scene.world.mist_settings
mist.start, mist.depth = 4000, 30000

# ── smoke, haze and fires (kit v8) ─────────────────────────────────────────────────────
def smoke_material(name, colour):
    mt = bpy.data.materials.new(name)
    mt.use_nodes = True
    nt = mt.node_tree
    nt.nodes.clear()
    vol, out_ = nt.nodes.new("ShaderNodeVolumePrincipled"), nt.nodes.new("ShaderNodeOutputMaterial")
    vol.inputs["Color"].default_value = hexc(colour)          # what is scattered of each ray met
    vol.inputs["Density"].default_value = 1.0                 # times the grid's own, in 1/m
    vol.inputs["Density Attribute"].default_value = "density"
    vol.inputs["Anisotropy"].default_value = 0.35             # smoke and mist throw light forward
    nt.links.new(vol.outputs["Volume"], out_.inputs["Volume"])
    return mt


if VOLUMES or FIRES:
    c_air = collection("Air and fire", root)
for v in VOLUMES:
    vd = bpy.data.volumes.new(v["name"])
    if "####" in v["file"]:
        a, b = TIME["frames"]
        for f in range(a, b + 1):
            if not os.path.exists(job_file(v["file"].replace("####", "%04d" % f))):
                die(2, "volume %s has no file for frame %d; run site_volumes.py on the job" % (v["name"], f))
        vd.filepath = job_file(v["file"].replace("####", "%04d" % a))
        vd.is_sequence, vd.sequence_mode = True, "EXTEND"
        vd.frame_start, vd.frame_duration, vd.frame_offset = a, b - a + 1, a - 1
    else:
        vd.filepath = job_file(v["file"])
        if not os.path.exists(vd.filepath):
            die(2, "volume %s has no file; run site_volumes.py on the job" % v["name"])
    vo = bpy.data.objects.new(v["name"], vd)
    tag(vo, {"source": v.get("source", "GENERATED: site_volumes.py, seed %d" % v["seed"])})
    link(vo, c_air, smoke_material("air " + v["name"], v["color"]))
for f in FIRES:
    watts = f["lumens"] * LUMEN_WATTS
    fd = bpy.data.lights.new(f["name"], "POINT")
    fd.shadow_soft_size = f["size_m"] / 2.0
    fd.use_nodes = True
    bb = fd.node_tree.nodes.new("ShaderNodeBlackbody")
    bb.inputs["Temperature"].default_value = f["temperature_k"]
    fd.node_tree.links.new(bb.outputs["Color"], fd.node_tree.nodes["Emission"].inputs["Color"])
    fo = bpy.data.objects.new(f["name"], fd)
    fo.location = f["at"]
    tag(fo, {"source": f.get("source", "declared in the job's fires")})
    c_air.objects.link(fo)
    parts = [(fd, "energy", watts)]
    if f["ember_m"] > 0:
        # a low heap of coals under the lamp, glowing at its temperature's colour; coals light
        # nothing themselves (the lamp does), so they add no noise
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
        me = bpy.data.meshes.new(f["name"] + " embers")
        bm.to_mesh(me)
        bm.free()
        eo = bpy.data.objects.new(me.name, me)
        r_ = f["ember_m"] / 2.0
        eo.scale, eo.location = (r_, r_, 0.35 * r_), (f["at"][0], f["at"][1], f["at"][2] - f["size_m"] / 2.0 - 0.35 * r_)
        gm = bpy.data.materials.new(f["name"] + " embers")
        gm.use_nodes = True
        nt = gm.node_tree
        ps = nt.nodes["Principled BSDF"]
        ps.inputs["Base Color"].default_value = (0.02, 0.018, 0.016, 1)
        ps.inputs["Roughness"].default_value = 0.95
        nz, rp, gb = (nt.nodes.new(t) for t in ("ShaderNodeTexNoise", "ShaderNodeValToRGB", "ShaderNodeBlackbody"))
        nz.inputs["Scale"].default_value = 6.0                # lumps about a sixth of the heap
        rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = 0.45, 0.65
        gb.inputs["Temperature"].default_value = max(1000.0, f["temperature_k"] - 500.0)
        ge = nt.nodes.new("ShaderNodeMath")
        ge.operation = "MULTIPLY"
        nt.links.new(nz.outputs["Fac"], rp.inputs["Fac"])
        nt.links.new(rp.outputs["Color"], ge.inputs[0])
        nt.links.new(gb.outputs["Color"], ps.inputs["Emission Color"])
        nt.links.new(ge.outputs["Value"], ps.inputs["Emission Strength"])
        link(eo, c_air, gm)
        for o_attr in ("visible_diffuse", "visible_glossy", "visible_transmission", "visible_shadow"):
            setattr(eo, o_attr, False)
        parts.append((ge.inputs[1], "default_value", 2.0))    # as bright as sunlit white at 7/pi
    for block, attr, base in parts:
        if TIME["frames"]:
            for fr in range(TIME["frames"][0] - 1, TIME["frames"][1] + 2):
                setattr(block, attr, base * fire_level(f, fr / float(TIME["fps"])))
                block.keyframe_insert(attr, frame=fr)
        else:
            setattr(block, attr, base * fire_level(f, 0.0))

cams, EYES = [], []                                    # EYES: (middle of the camera's path, its radius)
for c in spec["cameras"]:
    fields = camera_fields(c)
    if c.get("keys"):                                 # a still of a keyed camera is its first key
        c = dict(c, **keyed_at(c, fields, c["keys"][0]["frame"]))
    cd = bpy.data.cameras.new(c["name"])
    cd.clip_start, cd.clip_end = 0.05 if NEAR else 1.0, 120000.0
    if "ortho_scale" in c:
        cd.type = "ORTHO"
        cd.ortho_scale = c["ortho_scale"]
    else:
        cd.lens = c["lens"]
    co = bpy.data.objects.new("CAM " + c["name"], cd)
    c_cams.objects.link(co)
    co.location = Vector(c["eye"])
    d = Vector(c["target"]) - Vector(c["eye"])
    up = "Y" if abs(d.normalized().z) < 0.99 else "Y"
    co.rotation_euler = d.to_track_quat("-Z", up).to_euler()
    if "ortho_scale" in c:
        co.rotation_euler = (0, 0, 0)
    for k in ("eye_m", "serves", "why"):              # an eye-height camera: its height and what it serves
        if k in c:
            co[k] = c[k]
    cams.append(co)
    EYES.append((co.location.copy(), 0.0))
    if c.get("keys") and TIME["frames"]:
        ortho = "ortho_scale" in c
        bake(co, c, fields,
             lambda v: (v["eye"], Matrix().to_quaternion() if ortho else
                        (Vector(v["target"]) - Vector(v["eye"])).to_track_quat("-Z", "Y")),
             "ortho_scale" if ortho else "lens", lambda v: v["ortho_scale" if ortho else "lens"])
        path = [Vector(keyed_at(c, fields, f)["eye"])
                for f in range(TIME["frames"][0], TIME["frames"][1] + 1)]
        mid = Vector([(min(p[x] for p in path) + max(p[x] for p in path)) / 2 for x in range(3)])
        EYES[-1] = (mid, max((p - mid).length for p in path))
scene.camera = cams[0]
set_eye(*EYES[0])                                     # the saved .blend culls from the first camera


# ── provenance ─────────────────────────────────────────────────────────────────────────
m = META
if "readme_text" in m:                                # the spec writes its own provenance text
    txt = bpy.data.texts.new(m.get("readme_name", "%s_README" % m.get("place", "SITE").upper()))
    txt.write(m["readme_text"])
    scene[m.get("commit_key", "site_commit")] = m["commit"]
else:
    txt = bpy.data.texts.new("%s_README" % m.get("place", "SITE").upper())
    txt.write(
        "%s — generated scene. DO NOT EDIT; rebuild instead.\n\n"
        "Built from commit %s.\nRebuild: %s\n\nFrame: %s\n\n%s\n"
        "Every object carries name/source/description custom properties (Object > Custom Properties).\n"
        % (m.get("title", m.get("place")), m["commit"], m["rebuild"], m["frame"],
           "\n".join(m.get("notes", []))))
    scene["site_commit"] = m["commit"]

# ── render settings + save ─────────────────────────────────────────────────────────────
def enable_gpu(apis):
    """Switch Cycles to the first backend in ``apis`` that has a GPU. Returns (api, [names]) or
    (None, []). --factory-startup leaves the device list empty, so it is refreshed here."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for api in apis:
        try:
            prefs.compute_device_type = api
        except TypeError:                             # not built into this Blender
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == api]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == api
            return api, [d.name for d in gpus]
    return None, []


RS = spec.get("render", {})
engine = ENGINE
DEVICE = {"device": "CPU", "api": None, "gpus": []}
if engine == "CYCLES":
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    if ARGS["device"] in ("GPU", "AUTO"):
        apis = [a.strip().upper() for a in
                ARGS.get("gpu_api", "CUDA,OPTIX,HIP,ONEAPI,METAL").split(",") if a.strip()]
        api, gpus = enable_gpu(apis)
        if api:
            scene.cycles.device = "GPU"
            DEVICE = {"device": "GPU", "api": api, "gpus": gpus}
        elif ARGS["device"] == "GPU":
            die(4, "--device GPU but no GPU found through %s" % ",".join(apis))
        else:
            print("no GPU found through %s; rendering on CPU" % ",".join(apis), flush=True)
    scene.cycles.samples = int(ARGS.get("samples") or RS.get("samples", 48))
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    if VOLUMES:
        scene.cycles.volume_bounces = 2               # smoke lit only from outside reads as soot
    if ARGS.get("threads"):
        scene.render.threads_mode = "FIXED"
        scene.render.threads = ARGS["threads"]
    else:
        scene.render.threads_mode = "AUTO"
    print("cycles device:", json.dumps(DEVICE), flush=True)
else:
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
scene.render.resolution_x, scene.render.resolution_y = ARGS.get("resolution") or RS.get("resolution", [1600, 900])
scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
scene.view_settings.exposure = RS.get("exposure", 0.0)   # the PNG's view only; an EXR keeps the light
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError:
    pass
if RS.get("stamp") and OUTPUT["format"] == "PNG":     # burn the camera's name in; never into an EXR
    r = scene.render
    r.use_stamp = True
    for f in ("date", "time", "render_time", "frame", "frame_range", "memory", "hostname",
              "camera", "lens", "scene", "marker", "filename", "sequencer_strip"):
        if hasattr(r, "use_stamp_" + f):
            setattr(r, "use_stamp_" + f, False)
    r.use_stamp_note = True
    r.stamp_font_size = 22


def quiet_stamp():
    """No clock, host, path or timing in an image's metadata: the same job writes the same bytes."""
    for f in ("date", "time", "render_time", "memory", "hostname", "filename"):
        if hasattr(scene.render, "use_stamp_" + f):
            setattr(scene.render, "use_stamp_" + f, False)


def to_acescg():
    """Move the built scene to an ACEScg working space, colours and all. Blender 5 can; 4.2's
    working space is fixed at linear Rec.709, so there the EXR is converted as it is written.
    Blender's operator skips mesh colours (the terrain's zones), so those are converted here.
    Returns the working space the render is lit in."""
    if not hasattr(bpy.data, "colorspace"):
        return "Linear Rec.709"
    from mathutils import Color
    bpy.ops.wm.set_working_color_space(working_space="ACEScg", convert_colors=True)
    if bpy.data.colorspace.working_space != "ACEScg":
        die(1, "Blender refused the ACEScg working space")
    to = np.array([Color(c).from_rec709_linear_to_scene_linear()[:]
                   for c in ((1, 0, 0), (0, 1, 0), (0, 0, 1))], np.float32)
    for me in bpy.data.meshes:
        for at in me.color_attributes:
            if at.data_type != "FLOAT_COLOR" or not len(at.data):
                continue
            px = np.empty(len(at.data) * 4, np.float32)
            at.data.foreach_get("color", px)
            px = px.reshape(-1, 4)
            px[:, :3] = px[:, :3] @ to
            at.data.foreach_set("color", px.ravel())
    return "ACEScg"


def image_format(fmt):
    """Point the scene's image settings at the PNG (Blender's own defaults) or the EXR."""
    im = scene.render.image_settings
    exr = fmt == "EXR"
    if hasattr(im, "media_type"):                     # Blender 5 sorts formats by medium
        im.media_type = "MULTI_LAYER_IMAGE" if exr else "IMAGE"
    im.file_format = "OPEN_EXR_MULTILAYER" if exr else "PNG"
    im.color_depth = {"half": "16", "float": "32"}[OUTPUT["depth"]] if exr else "8"
    im.color_management = "OVERRIDE" if exr else "FOLLOW_SCENE"
    if exr:
        im.exr_codec = OUTPUT["codec"]
        im.linear_colorspace_settings.name = OUTPUT["colorspace"]


WORKING_SPACE = None
if OUTPUT["format"] == "EXR":
    WORKING_SPACE = to_acescg() if OUTPUT["colorspace"] == "ACEScg" else "Linear Rec.709"
    vl = scene.view_layers[0]
    for name in OUTPUT["passes"]:
        for attr in RENDER_PASSES[name]:
            half, _, leaf = attr.rpartition(".")
            setattr(vl.cycles if half else vl, leaf, True)
    for name in OUTPUT["cryptomatte"]:
        setattr(vl, "use_pass_cryptomatte_" + name, True)
    vl.pass_cryptomatte_depth = 6                     # three ranked pairs of (id, coverage) layers
    image_format("EXR")
if FRAMES:
    a, b = TIME["frames"]
    scene.frame_start, scene.frame_end = a, b
    scene.render.fps = max(1, int(round(TIME["fps"])))
    scene.render.fps_base = scene.render.fps / float(TIME["fps"])
    if TIME["shutter"]:
        scene.render.use_motion_blur = True
        scene.render.motion_blur_shutter = TIME["shutter"]
    scene.frame_set(FRAMES[0])
if FRAMES or OUTPUT["format"] == "EXR":
    quiet_stamp()
blend = os.path.join(OUT, safe_name(os.path.basename(m.get("blend", "%s.blend" % m.get("place", "site")))))
bpy.ops.wm.save_as_mainfile(filepath=blend)
print("saved", blend)


def contact_sheet(paths, names, thumb_w=800):
    """Every render on one page, 2 columns, at half size — built from the PNGs in numpy (no PIL
    inside Blender). The camera names are already stamped into each render."""
    ims = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size
        px = np.empty(w * h * 4, np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)
        step = max(1, int(round(w / float(thumb_w))))
        ims.append(px[::step, ::step])
        bpy.data.images.remove(im)
    th, tw = ims[0].shape[0], ims[0].shape[1]
    cols = 2
    rows = (len(ims) + cols - 1) // cols
    gap = 6
    W, Hh = cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap
    sheet = np.zeros((Hh, W, 4), np.float32)
    sheet[..., :3] = 0.09
    sheet[..., 3] = 1.0
    for i, px in enumerate(ims):
        r_, c_ = i // cols, i % cols
        y0 = Hh - gap - (r_ + 1) * th - r_ * gap             # Blender's pixels run bottom-up
        x0 = gap + c_ * (tw + gap)
        sheet[y0:y0 + px.shape[0], x0:x0 + px.shape[1]] = px[:th, :tw]
    out = bpy.data.images.new("contact_sheet", W, Hh, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    path = os.path.join(OUT, "contact_sheet.png")
    out.filepath_raw = path
    out.file_format = "PNG"
    out.save()
    return path


ALWAYS_HIDDEN = {ob.name for ob in scene.objects if ob.hide_render}   # recorded once, before any camera


def hide_for(cam_spec):
    """A camera's optional ``hide``: object-name prefixes left out of its render only (a
    cutaway can drop the terrain and the sea to show what lies underground)."""
    pre = tuple(cam_spec.get("hide", ()))
    for ob in scene.objects:
        if ob.name in ALWAYS_HIDDEN:        # hidden by the build (scatter prototypes): never shown
            ob.hide_render = True
        else:
            ob.hide_render = bool(pre) and ob.name.startswith(pre)


def settle(path):
    """Zero the render timings Cycles writes into an image's header (EXR attributes, PNG text
    chunks). Nothing switches them off, and they would make two renders of one job differ. The
    length stays, so no offset in the file moves."""
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    zero = lambda a, b: data.__setitem__(slice(a, b), re.sub(rb"[0-9]", b"0", bytes(data[a:b])))
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        at = 8
        while at < len(data):
            n, kind = int.from_bytes(data[at:at + 4], "big"), bytes(data[at + 4:at + 8])
            body, end = at + 8, at + 8 + n
            m_ = re.match(rb"cycles\.[^\0]+_time\0", bytes(data[body:end])) if kind == b"tEXt" else None
            if m_:
                zero(body + m_.end(), end)
                data[end:end + 4] = zlib.crc32(bytes(data[at + 4:end])).to_bytes(4, "big")
            at = end + 4
    else:
        for m_ in list(re.finditer(rb"cycles\.[^\0]{1,64}_time\0string\0", data)):
            n = int.from_bytes(data[m_.end():m_.end() + 4], "little")
            if n <= 32:
                zero(m_.end() + 4, m_.end() + 4 + n)
    with open(path, "wb") as fh:
        fh.write(data)


T_BUILT = time.time()
shots, previews, firsts, sheet = [], [], [], None      # firsts: each camera's first PNG, for the sheet
EXR = OUTPUT["format"] == "EXR"
WANT_PNG = EXR and (OUTPUT["preview"] or bool(RS.get("contact_sheet")))
if LOOKS_USED and cams:
    # Each look plugin repaints what its prepare() made (library_protos) and leaves the kit's
    # own materials as they are.
    scene.camera = cams[0]
    import site_look
    for path, used in sorted(LOOKS_USED.items()):
        site_look.load_path(path).apply(scene)
        print("look %s:" % os.path.splitext(os.path.basename(path))[0].replace("site_look_", ""),
              sorted(set(used)), flush=True)
if RENDER:
    for co, cs, eye in zip(cams, spec["cameras"], EYES):
        if ONLY and cs["name"] not in ONLY:
            continue
        hide_for(cs)
        scene.camera = co
        set_eye(*eye)
        scene.render.stamp_note_text = co.name[4:] + (
            "  ·  eye %.1f m  ·  %s" % (cs["eye_m"], cs.get("serves", "")) if "eye_m" in cs else "")
        for frame in (range(FRAMES[0], FRAMES[1] + 1) if FRAMES else (None,)):
            stem = os.path.join(OUT, "render_%s" % safe_name(co.name[4:]))
            if frame is not None:
                stem += ".%04d" % frame
                scene.frame_set(frame)
                if engine == "CYCLES":
                    scene.cycles.seed = frame         # the noise moves, the same way every run
            path = stem + (".exr" if EXR else ".png")
            scene.render.filepath = path
            bpy.ops.render.render(write_still=True)
            if EXR or FRAMES:
                settle(path)
            shots.append(path)
            png = path
            if WANT_PNG:
                png = stem + ".png"
                image_format("PNG")
                bpy.data.images["Render Result"].save_render(png, scene=scene)
                image_format("EXR")
                settle(png)
                previews.append(png)
            if not firsts or firsts[-1][0] != co.name:
                firsts.append((co.name, png))
            print("rendered", path, flush=True)
    print("RENDERS", json.dumps(shots))
    if RS.get("contact_sheet") and shots:
        sheet = contact_sheet([p for _, p in firsts], [c.name[4:] for c in cams])
        print("contact sheet:", sheet)

# ── result.json: what a render service reads back (written last, so its presence means done) ──
_rel = lambda p: os.path.relpath(p, OUT).replace(os.sep, "/")
result = {"status": "ok", "kit_version": KIT_VERSION, "blender": bpy.app.version_string,
          "place": META.get("place"), "commit": META.get("commit"), "engine": scene.render.engine,
          "samples": getattr(scene.cycles, "samples", None) if engine == "CYCLES" else None,
          "resolution": [scene.render.resolution_x, scene.render.resolution_y],
          "blend": _rel(blend), "renders": [_rel(p) for p in shots],
          "previews": [_rel(p) for p in previews],
          "output": dict(OUTPUT, working_space=WORKING_SPACE) if EXR else OUTPUT,
          "frames": FRAMES, "fps": TIME["fps"] if FRAMES else None,
          "contact_sheet": _rel(sheet) if sheet else None, "scatter": SCATTER_COUNTS,
          "economy": ECON_COUNTS, "grass": GRASS_COUNT,
          "seconds": {"build": round(T_BUILT - T0, 1), "render": round(time.time() - T_BUILT, 1)}}
result.update(DEVICE)
with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as _fh:
    json.dump(result, _fh, indent=2)
print("RESULT", json.dumps(result), flush=True)
