"""Ground-cover patches for proclib's Infinigen engine: a low carpet, not single plants.

A patch preset names one of ``PATCHES`` with ``"patch": "<name>"``. proclib.py passes it in
the job; the engine (proclib_infinigen.py, in Infinigen's venv) calls ``build(job)``
instead of Infinigen's example module, then bakes the result like any other asset: survey,
plan, stand, paint, export, sidecar.

Why not Infinigen's own factories. The obvious start was small_plants + LichenFactory +
MossFactory. On the build host (2026-12-26) LichenFactory cannot run: it grows its thallus with
``infinigen.infinigen_gpl.extras.diff_growth``, the optional GPL package, which is not
installed (and would bring GPL into the library). MossFactory makes one 5 cm stalk of about 80
triangles, a particle meant to be scattered ten thousand times over a terrain; a 1.5 m patch of
them would cost millions of triangles. small_plants holds ferns, succulents and house plants,
none of them an ericoid dwarf shrub. So the patch is built here, in the same spirit as
proclib_species.py: seeded, parameterised geometry that the engine's bake treats exactly
as an Infinigen asset.

The layout and every template mesh are pure Python (``random.Random(seed)``, lists of vertices
and triangles), so the selftest can check heights, outline, season content and the triangle
count without Blender. Only ``build`` imports bpy: it turns the layout into one mesh per
template and one linked duplicate per placed copy, parented to an empty, which is what the
engine's survey walks.

Crowberry heath (Empetrum nigrum) with reindeer lichen (Cladonia). What the parameters rest on:
  - crowberry is a prostrate evergreen dwarf shrub, its stems creeping and rooting, the shoots
    ascending at the tips, 10-25 cm tall where sheltered and a few cm on exposed headlands,
    forming mats a metre or more across; its leaves are needle-like, 4-6 mm, densely set and
    rolled, so a shoot reads as a dark green bottle-brush about 1 cm thick (Bell & Tallis 1973,
    Biological Flora of the British Isles: Empetrum nigrum, J. Ecol. 61: 289-305);
  - leaves dark green in summer, bronze to purplish-brown through winter; minute purplish flowers
    in early spring; black drupes 4-6 mm ripening late summer and often hanging on over winter
    (same source);
  - Cladonia "reindeer lichen" grows as pale grey-green cushions 3-10 cm tall in gaps and at the
    edges of the heath, where the dwarf shrubs are thinnest (Ahti 1961, Ann. Bot. Soc. Vanamo
    32; and the reference photos in proclib_refs/crowberry_heath.json);
  - on an exposed granite headland (heath and crowberry, grey granite through thin turf) the
    mat is wind-cut: low and thin to windward, deeper in the lee, the shoots leaning downwind.

Units are metres, z up, base on z = 0. Every range is (lo, hi), drawn uniformly per variant:
  radius_m       mean radius of the patch outline
  lobes          amplitude of the outline's 2nd-4th harmonics, a share of the radius
  height_m       mat height at the centre, before wind and hummocks
  crown_exp      dome profile (1 - d^2) ** crown_exp: low a flat-topped mat, high a dome
  hummock        hummock relief, a share of the height
  wind           how much lower the windward edge is (0 none, 0.6 a wind-cut headland mat)
  lean_deg       shoot lean downwind at the edge (half that at the centre), degrees
  spacing_m      clump spacing (thinned further if the budget needs it)
  shoots         crowberry shoots per clump template
  shoot_len_m    shoot length, base to tip
  lichen_share   share of clump sites that are lichen in the gaps and on the edge
Season content (``SEASONS``): drupes per shoot and flowers per shoot.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as GRASS     # noqa: E402  (stdlib only; never imports this module)
import proclib_papyrus as UMBEL   # noqa: E402  (stdlib only; never imports this module)

TEMPLATE_H = 0.15         # a clump template's tips reach about this; a copy is z-scaled to the mat
N_CLUMPS = 6              # clump templates per variant
N_CUSHIONS = 3            # lichen cushion templates per variant
FILL = 0.95               # the layout aims at most this share of the budget
LAST = {}                 # build()'s drawn parameters, read back by the engine for the sidecar

# Material names: the engine sorts faces by name (proclib.FOLIAGE_WORDS puts "leaf" in
# slot 1, a name without a foliage word in slot 0) and the preset's ``accents`` move "lichen",
# "drupe" and "flower" faces to their own materials, d5a_slot1.<word>. Never "berry", so never
# "crowberry": berry is a drop word (fruit is dropped from a tree), and a material named
# crowberry_leaf dropped the whole mat on the first trial bake.
MAT_STEM, MAT_LEAF, MAT_LICHEN, MAT_DRUPE, MAT_FLOWER, MAT_DEAD = (
    "empetrum_stem", "empetrum_leaf", "lichen", "empetrum_drupe", "empetrum_flower",
    "empetrum_dead_leaf")
MATS = (MAT_STEM, MAT_LEAF, MAT_LICHEN, MAT_DRUPE, MAT_FLOWER, MAT_DEAD)
DEAD_SHARE = 0.3          # of a hummock's faces: the brown dead shoot tips every photo shows

PATCHES = {
    "crowberry_heath": {
        "radius_m": (0.55, 1.0), "lobes": (0.04, 0.14), "height_m": (0.09, 0.2),
        "crown_exp": (0.3, 0.9), "hummock": (0.1, 0.3), "wind": (0.0, 0.6),
        "lean_deg": (5.0, 30.0), "spacing_m": (0.13, 0.16), "shoots": (4, 6),
        "shoot_len_m": (0.12, 0.22), "lichen_share": (0.15, 0.45),
        # linear RGB, per season, matched by eye to proclib_refs/
        # crowberry_heath.json: stems grey-brown; leaves olive green in summer (the mat's
        # average of bright shoots and brown dead tips), bronze-tinged in autumn, bronze-brown
        # in winter, fresh green in spring; lichen pale grey-green all year; drupes black.
        "colors": {
            "summer": {"wood": [0.09, 0.06, 0.04], "foliage": [0.05, 0.1, 0.025]},
            "autumn": {"wood": [0.09, 0.06, 0.04], "foliage": [0.06, 0.075, 0.025]},
            "winter": {"wood": [0.09, 0.06, 0.04], "foliage": [0.075, 0.045, 0.02]},
            "spring": {"wood": [0.09, 0.06, 0.04], "foliage": [0.07, 0.14, 0.03]},
        },
        "accents": {"lichen": [0.33, 0.36, 0.25], "drupe": [0.012, 0.01, 0.015],
                    "dead": [0.1, 0.06, 0.035],
                    "flower": [0.32, 0.06, 0.14]},
        "seasons": {"summer": {"drupes": 0.0, "flowers": 0.0},
                    "autumn": {"drupes": 0.8, "flowers": 0.0},
                    "winter": {"drupes": 0.3, "flowers": 0.0},
                    "spring": {"drupes": 0.0, "flowers": 1.2}},
    },
}
REQUIRED = ("radius_m", "lobes", "height_m", "crown_exp", "hummock", "wind", "lean_deg",
            "spacing_m", "shoots", "shoot_len_m", "lichen_share", "colors", "accents", "seasons")

# Single tussocks (steppe grasses and sedge) are drawn by proclib_grass.py and
# ride this path: their entries carry "builder": "tussock", and layout() hands them over.
PATCHES.update(GRASS.PATCHES)
# Papyrus clumps are drawn by proclib_papyrus.py: "builder": "umbel".
PATCHES.update(UMBEL.PATCHES)
ALL_MATS = MATS + tuple(m for m in GRASS.MATS + UMBEL.MATS if m not in MATS)


def colors_for(name, season):
    """The preset ``colors`` for a patch in a season: wood, foliage and the accents."""
    p = PATCHES[name]
    if season not in p["colors"]:
        raise ValueError("patch %r has no season %r (known: %s)"
                         % (name, season, ", ".join(p["colors"])))
    c = {k: list(v) for k, v in p["colors"][season].items()}
    c["accents"] = {k: list(v) for k, v in p["accents"].items()}
    return c


# Builder modules (reed, fan palm, marine, sago, bamboo, ...) register themselves: any
# proclib_<x>.py beside this one with a line ``PROCLIB_BUILDER = True`` is imported here, its PATCHES
# and MATS merged and its ``layout`` dispatched by each entry's "builder". Nobody
# edits this file to add one: `proclib_builder.py NAME --builders a,b` writes the module and
# `--check` says whether every module that declares builders carries the marker.
import importlib  # noqa: E402
import re as _re  # noqa: E402

_MARK = _re.compile(r"^PROCLIB_BUILDER\s*=\s*True\b", _re.M)
BUILDER_MODULES = {}     # "builder" value -> module, for layout()


def _discover():
    here = os.path.dirname(os.path.abspath(__file__))
    for fn in sorted(os.listdir(here)):
        if not (fn.startswith("proclib_") and fn.endswith(".py")) or fn.endswith("_selftest.py"):
            continue
        with open(os.path.join(here, fn), encoding="utf-8") as fh:
            if not _MARK.search(fh.read()):
                continue
        mod = importlib.import_module(fn[:-3])
        PATCHES.update(mod.PATCHES)
        global ALL_MATS
        ALL_MATS = ALL_MATS + tuple(m for m in mod.MATS if m not in ALL_MATS)
        for p in mod.PATCHES.values():
            BUILDER_MODULES[p["builder"]] = mod


_discover()


def draw(rng, P):
    """One variant's parameters: each range drawn once."""
    out = {}
    for k in REQUIRED:
        v = P[k]
        if isinstance(v, tuple):
            out[k] = rng.randint(*v) if isinstance(v[0], int) else rng.uniform(*v)
    return out


# ── geometry (pure: lists of (x, y, z) and (i, j, k, material)) ───────────────────────────
def _add(V, F, verts, tris, mat):
    b = len(V)
    V.extend(verts)
    F.extend((b + i, b + j, b + k, mat) for i, j, k in tris)


def _norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def octa(V, F, c, r, mat):
    """A small octahedron (8 triangles): a drupe."""
    x, y, z = c
    pts = [(x + r, y, z), (x - r, y, z), (x, y + r, z), (x, y - r, z), (x, y, z + r), (x, y, z - r)]
    _add(V, F, pts, [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
                     (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)], mat)


def star(V, F, c, r, mat):
    """Two crossed quads (4 triangles), face up: a flower."""
    x, y, z = c
    pts = [(x - r, y, z), (x + r, y, z), (x, y - r, z + r * 0.3), (x, y + r, z + r * 0.3),
           (x, y, z - r * 0.2), (x, y, z + r * 0.6)]
    _add(V, F, pts, [(0, 1, 5), (0, 4, 1), (2, 3, 5), (2, 4, 3)], mat)


def shoot(V, F, rng, base, azim, length, rise, drupes, flowers, deco):
    """A crowberry shoot: a creeping woody base, then a leafy, ascending bottle-brush.

    The base segment is a triangular prism (6 triangles, stem); the four leafy segments are two
    crossed ribbons along the axis (4 triangles a segment, leaf), tapering to the tip. Drupes
    and flowers sit on the leafy part; ``drupes`` and ``flowers`` are expected counts, drawn
    from ``deco`` so the shoot itself is the same in every season."""
    ca, sa = math.cos(azim), math.sin(azim)
    wob = rng.uniform(-0.25, 0.25)
    pts = []
    for i in range(6):
        t = i / 5.0
        d = length * t
        side = wob * length * t * t
        pts.append((base[0] + ca * d - sa * side, base[1] + sa * d + ca * side,
                    base[2] + TEMPLATE_H * rise * t ** 1.5))
    # woody base: a prism from pts[0] to pts[1]
    ax = _norm(tuple(pts[1][k] - pts[0][k] for k in range(3)))
    u = _norm(_cross(ax, (0, 0, 1)))
    w = _cross(ax, u)
    r = 0.0025
    ring = [tuple(math.cos(a) * u[k] * r + math.sin(a) * w[k] * r for k in range(3))
            for a in (0.0, 2.1, 4.2)]
    verts = [tuple(p[k] + o[k] for k in range(3)) for p in pts[:2] for o in ring]
    _add(V, F, verts, [(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4), (2, 0, 3), (2, 3, 5)], MAT_STEM)
    # leafy part: two crossed ribbons over pts[1:]
    for ribbon in (0, 1):
        verts = []
        for i in range(1, 6):
            j = min(i, 4)
            ax = _norm(tuple(pts[j + 1][k] - pts[j][k] for k in range(3))) if i < 5 else ax
            u = _norm(_cross(ax, (0, 0, 1)))
            if ribbon:
                u = _cross(ax, u)
            hw = 0.012 * (1.0 - 0.55 * (i - 1) / 4.0)
            verts += [tuple(pts[i][k] - u[k] * hw for k in range(3)),
                      tuple(pts[i][k] + u[k] * hw for k in range(3))]
        tris = []
        for s in range(4):
            a = 2 * s
            tris += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
        _add(V, F, verts, tris, MAT_LEAF)
    for count, fn, mat, rad in ((drupes, octa, MAT_DRUPE, 0.0028), (flowers, star, MAT_FLOWER, 0.002)):
        n = int(count) + (1 if deco.random() < count - int(count) else 0)
        for _ in range(n):
            t = deco.uniform(0.35, 0.85)
            i = min(4, int(t * 5))
            f = t * 5 - i
            p = tuple(pts[i][k] * (1 - f) + pts[i + 1][k] * f for k in range(3))
            fn(V, F, (p[0] + deco.uniform(-0.006, 0.006), p[1] + deco.uniform(-0.006, 0.006),
                      p[2] + (0.004 if fn is star else deco.uniform(-0.004, 0.002))), rad, mat)


def dome(V, F, rng, n, radius, height, mat, lump=0.2):
    """A lumpy low dome on z = 0, open underneath: a top vertex and three rings of ``n``
    (5n triangles). ``lump`` is the radial and vertical jitter. Returns the ring-0 vertices
    (the dome's shoulder) for decorations."""
    b = len(V)
    V.append((0.0, 0.0, height * rng.uniform(0.85, 1.1)))
    rings = ((0.55, 0.88), (0.85, 0.5), (1.0, 0.0))
    for ring, (rr, zz) in enumerate(rings):
        for i in range(n):
            a = 2 * math.pi * (i + 0.5 * ring) / n + rng.uniform(-0.2, 0.2)
            k = rng.uniform(1 - lump, 1 + lump)
            V.append((math.cos(a) * rr * radius * k, math.sin(a) * rr * radius * k,
                      zz * height * (rng.uniform(1 - lump, 1 + lump) if zz else 1.0)))
    F.extend((b, b + 1 + i, b + 1 + (i + 1) % n, mat) for i in range(n))
    for ring in range(2):
        b0, b1 = b + 1 + ring * n, b + 1 + (ring + 1) * n
        for i in range(n):
            j = (i + 1) % n
            F.extend([(b0 + i, b1 + i, b1 + j, mat), (b0 + i, b1 + j, b0 + j, mat)])
    return [V[b + 1 + i] for i in range(n)] + [V[b]]


def clump(rng, n_shoots, shoot_len, drupes, flowers, deco):
    """A clump template: the dense leafy hummock a crowberry mat is made of (a lumpy dark dome,
    which is what the overlapping shoots read as from a few metres) with ``n_shoots`` shoots
    creeping out of its foot and ascending past its shoulder, for the ragged edge and the
    tips that stand proud of the mat. Drupes and flowers sit on the shoots and the dome's top."""
    V, F = [], []
    r = rng.uniform(0.12, 0.17)
    h = TEMPLATE_H * rng.uniform(0.7, 0.85)
    f0 = len(F)
    top = dome(V, F, rng, 9, r, h, MAT_LEAF, lump=0.25)
    for fi in range(f0, len(F)):           # mottle the hummock with dead brown tips
        if rng.random() < DEAD_SHARE:
            F[fi] = F[fi][:3] + (MAT_DEAD,)
    a0 = rng.uniform(0, 2 * math.pi)
    for i in range(n_shoots):
        azim = a0 + 2 * math.pi * i / n_shoots + rng.uniform(-0.4, 0.4)
        if i % 2:          # creeping out of the foot past the shoulder: the ragged edge
            base = (math.cos(azim) * r * 0.3, math.sin(azim) * r * 0.3, 0.0)
            length, rise = shoot_len * rng.uniform(0.75, 1.15), rng.uniform(0.7, 1.1)
        else:              # a tip standing proud of the top: the mat's fuzz
            d = r * rng.uniform(0.1, 0.5)
            base = (math.cos(azim + 2.5) * d, math.sin(azim + 2.5) * d, h * 0.55)
            length, rise = shoot_len * rng.uniform(0.35, 0.55), rng.uniform(0.5, 0.8)
        shoot(V, F, rng, base, azim, length, rise, drupes, flowers, deco)
    for count, fn, mat, rad in ((drupes, octa, MAT_DRUPE, 0.0028), (flowers, star, MAT_FLOWER, 0.002)):
        n = int(round(count * 3))
        for _ in range(n):
            p = top[deco.randrange(len(top))]
            fn(V, F, (p[0] * 0.95 + deco.uniform(-0.01, 0.01), p[1] * 0.95 + deco.uniform(-0.01, 0.01),
                      p[2] + 0.002), rad, mat)
    return V, F


def cushion(rng):
    """A Cladonia cushion: a lumpy low dome, 35 triangles, about 1 unit wide and 0.45 tall
    (scaled per copy)."""
    V, F = [], []
    dome(V, F, rng, 7, 0.5, 0.45, MAT_LICHEN, lump=0.2)
    return V, F


# ── layout (pure) ──────────────────────────────────────────────────────────────────────────
def _matrix(loc, rz, tilt_axis, tilt, sxy, sz):
    """4x4 (row-major lists) = T . R_tilt . R_z . S, which Blender stores exactly as
    location, rotation and scale (S is diagonal and commutes with R_z)."""
    cz, sz_ = math.cos(rz), math.sin(rz)
    Rz = [[cz, -sz_, 0], [sz_, cz, 0], [0, 0, 1]]
    x, y, z = tilt_axis
    c, s, C = math.cos(tilt), math.sin(tilt), 1 - math.cos(tilt)
    Rt = [[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
          [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
          [z * x * C - y * s, z * y * C + x * s, c + z * z * C]]
    R = [[sum(Rt[i][k] * Rz[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    S = (sxy, sxy, sz)
    M = [[R[i][j] * S[j] for j in range(3)] + [loc[i]] for i in range(3)]
    return M + [[0.0, 0.0, 0.0, 1.0]]


def layout(name, season, seed, budget):
    """Everything ``build`` makes for one variant, without bpy.

    Returns {"params", "templates": {tname: (V, F)}, "copies": [(tname, 4x4)], "tris",
    "radius_m", "height_m"}. The clump spacing grows until the copies fit FILL of ``budget``."""
    if PATCHES[name].get("builder") in BUILDER_MODULES:
        return BUILDER_MODULES[PATCHES[name]["builder"]].layout(name, season, seed, budget)
    P = PATCHES[name]
    if P.get("builder") == "tussock":
        return GRASS.layout(name, season, seed, budget)
    if P.get("builder") == "umbel":
        return UMBEL.layout(name, season, seed, budget)
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    # One seed is one mat in every season: its shape, sites and shoots come from season-free
    # generators, and only the drupes and flowers (``deco``) and the colours change.
    geo = random.Random("%s/geometry/%d" % (name, seed))
    d = draw(geo, P)
    shapes = random.Random("%s/templates/%d" % (name, seed)).random()

    def make(sname):
        sc = P["seasons"][sname]
        rng = random.Random(shapes)
        deco = random.Random("%s/%s/%d" % (name, sname, seed))
        out = {}
        for i in range(N_CLUMPS):
            out["clump%d" % i] = clump(rng, d["shoots"], d["shoot_len_m"],
                                       sc["drupes"], sc["flowers"], deco)
        for i in range(N_CUSHIONS):
            out["cushion%d" % i] = cushion(rng)
        return out

    templates = make(season)
    tris = {k: len(F) for k, (V, F) in templates.items()}
    worst = {k: max(len(make(s)[k][1]) for s in P["seasons"]) for k in templates}
    R0, H = d["radius_m"], d["height_m"]
    harm = [(k, geo.uniform(0, d["lobes"]), geo.uniform(0, 2 * math.pi)) for k in (2, 3, 4)]
    wind_az = geo.uniform(0, 2 * math.pi)
    hum = [(geo.uniform(4, 9), geo.uniform(4, 9), geo.uniform(0, 6.3), geo.uniform(0, 6.3))
           for _ in range(3)]
    gaps = [(geo.uniform(3, 6), geo.uniform(3, 6), geo.uniform(0, 6.3), geo.uniform(0, 6.3))
            for _ in range(2)]

    def radius(th):
        return R0 * (1.0 + sum(a * math.sin(k * th + ph) for k, a, ph in harm))

    def noise(waves, x, y):
        return sum(math.sin(kx * x + px) * math.cos(ky * y + py)
                   for kx, ky, px, py in waves) / len(waves)

    def height(x, y):
        th = math.atan2(y, x)
        dd = math.hypot(x, y) / radius(th)
        if dd >= 1.0:
            return 0.0, dd, th
        h = H * (1.0 - dd * dd) ** d["crown_exp"]
        h *= 1.0 + d["hummock"] * noise(hum, x, y)
        h *= 1.0 - d["wind"] * max(0.0, math.cos(th - wind_az)) * dd
        return max(0.025, h), dd, th

    spacing = d["spacing_m"]
    for _ in range(40):
        copies, total = [], 0
        site = random.Random("%s/sites/%d" % (name, seed))
        n = int(1.4 * R0 / spacing) + 1
        for gi in range(-n, n + 1):
            for gj in range(-n, n + 1):
                x = (gi + site.uniform(-0.45, 0.45)) * spacing
                y = (gj + site.uniform(-0.45, 0.45)) * spacing
                h, dd, th = height(x, y)
                pick = site.random()
                if dd >= 1.0:
                    continue
                gap = noise(gaps, x, y)
                lichen_p = d["lichen_share"] * (0.4 + 1.6 * dd * dd) * (1.6 if gap > 0.25 else 0.6)
                rz = site.uniform(0, 2 * math.pi)
                if pick < lichen_p:
                    for _k in range(site.randint(1, 3)):
                        t = "cushion%d" % site.randrange(N_CUSHIONS)
                        w = site.uniform(0.06, 0.15)
                        loc = (x + site.uniform(-0.05, 0.05), y + site.uniform(-0.05, 0.05), 0.0)
                        copies.append((t, _matrix(loc, site.uniform(0, 6.3), (1, 0, 0), 0.0,
                                                  w, w * site.uniform(0.7, 1.2))))
                        total += worst[t]
                    continue
                t = "clump%d" % site.randrange(N_CLUMPS)
                lee = (math.cos(wind_az + math.pi), math.sin(wind_az + math.pi))
                axis = (-lee[1], lee[0], 0.0)          # tilt about this tips the shoots leeward
                tilt = math.radians(d["lean_deg"]) * (0.5 + 0.5 * dd)
                sxy = site.uniform(0.8, 1.2)
                copies.append((t, _matrix((x, y, 0.0), rz, axis, tilt, sxy, h / TEMPLATE_H)))
                total += worst[t]
        if total <= FILL * budget:
            break
        spacing *= 1.05
    d["spacing_used_m"] = round(spacing, 4)
    total = sum(tris[t] for t, _m in copies)
    return {"params": d, "templates": templates, "copies": copies, "tris": total,
            "radius_m": R0, "height_m": H}


# ── Blender (Infinigen's venv only) ────────────────────────────────────────────────────────
def build(job):
    """Make the variant in the current Blender scene and return the root empty's name."""
    import bpy
    from mathutils import Matrix
    L = layout(job["patch"], job.get("season") or "summer", int(job["seed"]), int(job["budget"]))
    LAST["params"] = dict(L["params"], copies=len(L["copies"]), tris_planned=L["tris"])
    mats = {}
    for nm in ALL_MATS:
        mats[nm] = bpy.data.materials.get(nm) or bpy.data.materials.new(nm)
    meshes = {}
    for tname, (V, F) in L["templates"].items():
        used = [m for m in ALL_MATS if any(f[3] == m for f in F)]
        me = bpy.data.meshes.new(tname)
        me.from_pydata(V, [], [f[:3] for f in F])
        for m in used:
            me.materials.append(mats[m])
        idx = {m: i for i, m in enumerate(used)}
        me.polygons.foreach_set("material_index", [idx[f[3]] for f in F])
        me.update()
        meshes[tname] = me
    root = bpy.data.objects.new(job["name"], None)
    bpy.context.scene.collection.objects.link(root)
    for i, (tname, M) in enumerate(L["copies"]):
        ob = bpy.data.objects.new("%s.%04d" % (tname, i), meshes[tname])
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = root
        ob.matrix_world = Matrix(M)
    bpy.context.view_layer.update()
    return root.name
