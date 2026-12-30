"""Common reed (Phragmites australis) for proclib: one reedbed tile per variant, culm by culm.

A proclib preset names the entry here through ``"patch"``. It rides the patch path that
proclib_patch.py opened and the steppe grasses widened: that
module merges ``PATCHES`` below into its own and hands ``layout`` to this one for any entry with
``"builder": "reedbed"``, so the engine bakes a reedbed exactly as it bakes a tussock. The ribbon
and curve helpers are proclib_grass.py's.

Why not Infinigen's ReedMonocotFactory. It was the obvious starting point, and the generic
``reed`` preset already in the library is it: one stalk of fine-faced leaves that realises tens
of thousands of triangles and has to be split into islands and carded to fit a 1,500-triangle
budget (proclib.py's reed row; the engine's island carding). It has no plume, no straw, no
standing dead, and one stalk is not a stand. A reed is read from a distance by three things: a
thicket of thin upright culms, flat leaves held level and turned downwind like flags, and a
plume on every culm. A culm that is a 3-sided prism, a leaf that is a 5-triangle ribbon and a
plume that is a fan of short wide ribbons keep reading as those at a scatter's budget. So the
stand is drawn here, seeded, with every parameter a range below.

Units are metres, z up, base on z = 0. Each entry's ranges are drawn once per variant:
  width_m     tile diameter: the patch of rhizome the culms rise from (tiles scatter edge to edge
              into a bed)
  culms       culm count in the tile (a dense stand: ~40-80 shoots a square metre)
  height_m    tallest culm; the culms at the tile's edge and the late ones are shorter
  culm_d_m    culm thickness at the foot (tapering to ~35% under the plume)
  leaves      leaves per culm in full leaf (thinned with the plume branches to fit the budget)
  leaf_m      leaf length; leaf_w_m its width at the base
  plume_m     panicle length; branches its branch count
  lean_deg    the whole stand combed downwind, degrees at the top
  flag        how far the leaves turn from alternate (0) to all pointing downwind (1)
Season content (``seasons``): ``dead`` the share of this year's leaves that are dead or cured,
``kept`` the share still on the culm, ``straw`` whether this year's culms are dead straw,
``plume`` "bloom" (the purple-brown flowering panicle), "silk" (the grey-buff seeding plume) or
"tatter" (last year's plume, half its branches gone), ``broken`` the share of straw culms snapped
and hanging, ``shoots`` the share of culm sites with a new green shoot and ``shoot_h`` its height
as a share of the culm's (spring only: the shoots come up through last year's standing straw).

What the parameters rest on (and proclib_refs/reedbed.json for the photos):
  - Phragmites australis (Cav.) Trin. ex Steud.: culms 1-4 m (to 6), 0.5-1.5 cm thick, hollow,
    unbranched; leaves alternate in two ranks, flat, 20-50 cm by 1-4 cm, grey-green, spreading
    near-horizontal and drooping at the tip, turning on their sheaths to stream downwind;
    panicle 15-40 cm, dense and many-branched, purplish-brown at flowering in late summer, then
    grey-buff and silky with the long hairs of the rachilla; the leaves cure and fall in autumn,
    the culms stand through winter as straw with their plumes, and the new shoots come up through
    them in spring (Haslam 1972, Biological Flora of the British Isles: Phragmites communis,
    J. Ecol. 60: 585-610; Flora of North America vol. 25; Stace 2019).
  - Stand density: 30-200 shoots a square metre, higher in brackish and nutrient-rich water
    (Haslam 1972; Clevering & Lissner 1999, Aquat. Bot. 64: 185-208). The tile uses the middle.
  - Where it is meant to go: Black Sea, Iberian (Gadir) and Nile wetlands (with papyrus and
    tamarisk on the Nile banks), the Delta and the Indus. Placement is the caller's, not this
    module's.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G     # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a tile aims at most this share of the budget

# Material names. proclib.FOLIAGE_WORDS puts "reed" in slot 1, so living culms and leaves take
# the preset's season foliage colour; each entry's ``accents`` move the faces whose name holds the
# word to d5a_slot1.<word>. No name holds two accent words, and none holds a drop word.
MAT_LIVE, MAT_STRAW, MAT_DEAD, MAT_BLOOM, MAT_PLUME = (
    "reed_live", "reed_straw", "reed_dead_leaf", "reed_bloom", "reed_plume")
MATS = (MAT_LIVE, MAT_STRAW, MAT_DEAD, MAT_BLOOM, MAT_PLUME)
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos: grey-green summer leaves,
# yellowing buff in autumn, the culms gold then pale straw; plumes purple-brown in bloom and
# grey-buff in seed; dead leaves a darker buff than the straw.
PATCHES = {
    "reedbed": {
        "builder": "reedbed",
        "width_m": (0.8, 1.2), "culms": (42, 60), "height_m": (2.0, 3.4),
        "culm_d_m": (0.007, 0.012), "leaves": (9, 13), "leaf_m": (0.28, 0.45),
        "leaf_w_m": (0.02, 0.032), "plume_m": (0.2, 0.34), "branches": (12, 18),
        "lean_deg": (2.0, 14.0), "flag": (0.3, 0.8),
        "colors": {
            "summer": {"wood": [0.16, 0.13, 0.07], "foliage": [0.07, 0.13, 0.05]},
            "autumn": {"wood": [0.16, 0.13, 0.07], "foliage": [0.24, 0.20, 0.07]},
            "winter": {"wood": [0.16, 0.13, 0.07], "foliage": [0.34, 0.27, 0.14]},
            "spring": {"wood": [0.16, 0.13, 0.07], "foliage": [0.08, 0.17, 0.04]},
        },
        "accents": {"straw": [0.42, 0.33, 0.18], "dead": [0.30, 0.22, 0.11],
                    "bloom": [0.17, 0.09, 0.08], "plume": [0.50, 0.42, 0.30]},
        "seasons": {
            "summer": {"dead": 0.12, "kept": 1.0, "straw": False, "plume": "bloom",
                       "broken": 0.0, "shoots": 0.0, "shoot_h": 0.0},
            "autumn": {"dead": 0.55, "kept": 0.85, "straw": False, "plume": "silk",
                       "broken": 0.0, "shoots": 0.0, "shoot_h": 0.0},
            "winter": {"dead": 1.0, "kept": 0.15, "straw": True, "plume": "silk",
                       "broken": 0.15, "shoots": 0.0, "shoot_h": 0.0},
            "spring": {"dead": 1.0, "kept": 0.0, "straw": True, "plume": "tatter",
                       "broken": 0.2, "shoots": 0.75, "shoot_h": 0.35},
        },
    },
}
RANGES = ("width_m", "culms", "height_m", "culm_d_m", "leaves", "leaf_m", "leaf_w_m", "plume_m",
          "branches", "lean_deg", "flag")
REQUIRED = RANGES + ("builder", "colors", "accents", "seasons")
PLUMES = ("bloom", "silk", "tatter")


def draw(rng, P):
    out = {}
    for k in RANGES:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


def _azel(v):
    v = G._norm(v)
    return math.atan2(v[1], v[0]), math.asin(max(-1.0, min(1.0, v[2])))


def _frame(ax):
    u = G._norm(G._cross(ax, (0.0, 0.0, 1.0)) if abs(ax[2]) < 0.99 else (1.0, 0.0, 0.0))
    return u, G._cross(ax, u)


def _at(pts, t):
    """The point a share ``t`` of the way along the polyline ``pts`` (by vertex index), and the
    direction there."""
    n = len(pts) - 1
    f = max(0.0, min(1.0, t)) * n
    i = min(int(f), n - 1)
    s = f - i
    p = tuple(pts[i][k] + (pts[i + 1][k] - pts[i][k]) * s for k in range(3))
    return p, tuple(pts[i + 1][k] - pts[i][k] for k in range(3))


def prism(V, F, pts, r0, r1, mat, rot=0.0):
    """A 3-sided tube along ``pts``, radius r0 at the foot to r1 at the top, open at both ends:
    a culm. 6 triangles a segment."""
    n = len(pts) - 1
    verts = []
    for i, p in enumerate(pts):
        q = pts[min(i + 1, n)] if i < n else p
        o = pts[i - 1] if i == n else p
        u, w = _frame(G._norm(tuple(q[k] - o[k] for k in range(3))))
        r = r0 + (r1 - r0) * i / n
        for j in range(3):
            a = rot + 2.0 * math.pi * j / 3
            v = [p[k] + r * (math.cos(a) * u[k] + math.sin(a) * w[k]) for k in range(3)]
            verts.append((v[0], v[1], max(0.0, v[2])))
    tris = []
    for i in range(n):
        for j in range(3):
            a, b = 3 * i + j, 3 * i + (j + 1) % 3
            tris += [(a, b, b + 3), (a, b + 3, a + 3)]
    G._add(V, F, verts, tris, mat)
    return 6 * n


def leaves(V, F, rng, pts, n, length, width, wind, flag, dead, kept, live_mat, start=0.12):
    """``n`` leaves up the culm ``pts`` in two alternate ranks, each turned towards the wind by
    ``flag``, launched near level and drooping to the tip. A leaf is dead when its place in the
    dying order (lower leaves first) is under ``dead`` and still on the culm when under ``kept``.
    Every leaf draws the same numbers whatever the season, so the season only picks."""
    rank = rng.uniform(0, 2 * math.pi)
    for i in range(n):
        t = start + (0.86 - start) * (i + rng.uniform(0.2, 0.8)) / n
        u_dead, u_kept = rng.random(), rng.random()
        side = rank + (math.pi if i % 2 else 0.0) + rng.uniform(-0.4, 0.4)
        dx = (1 - flag) * math.cos(side) + flag * math.cos(wind)
        dy = (1 - flag) * math.sin(side) + flag * math.sin(wind)
        az = math.atan2(dy, dx)
        elev = math.radians(rng.uniform(20, 50))
        L = length * rng.uniform(0.7, 1.1) * (0.55 + 0.45 * math.sin(math.pi * min(1.0, t * 1.1)))
        droop = rng.uniform(0.6, 1.0)
        w = width * rng.uniform(0.8, 1.15)
        roll = rng.uniform(-0.5, 0.5)
        order = 0.6 * t + 0.4 * u_dead
        is_dead = order < dead
        if u_kept >= kept:
            continue
        base, _ = _at(pts, t)
        lp = G.curve(base, az, elev, L, droop * (1.4 if is_dead else 1.0), 3, lambda z: (0.0, 0.0))
        G.ribbon(V, F, lp, w, MAT_DEAD if is_dead else live_mat, taper=0.9, roll=roll)


def plume(V, F, rng, tip, axis, length, n_br, kind, wind):
    """The panicle at the culm tip: a rachis nodding downwind and ``n_br`` branches fanned round
    it, each a short wide ribbon (the silky hairs are what make a reed plume read as a mass).
    "tatter" keeps half the branches, shorter and narrower. Draws the same numbers whatever
    ``kind`` is."""
    ax = G._norm(axis)
    az0, el0 = _azel(ax)
    nod = rng.uniform(0.25, 0.7)
    # nod the rachis towards the wind's side
    dz = (math.cos(wind) * math.sin(nod), math.sin(wind) * math.sin(nod))
    rd = G._norm((ax[0] * math.cos(nod) + dz[0], ax[1] * math.cos(nod) + dz[1], ax[2] * math.cos(nod)))
    az, el = _azel(rd)
    rach = G.curve(tip, az, el, length, rng.uniform(0.2, 0.5), 3, lambda z: (0.0, 0.0))
    mat = MAT_BLOOM if kind == "bloom" else MAT_PLUME
    G.ribbon(V, F, rach, 0.006, mat, taper=0.8)
    wide = {"bloom": 0.022, "silk": 0.034, "tatter": 0.018}[kind]
    for i in range(n_br):
        t = 0.05 + 0.9 * (i + rng.uniform(0.0, 1.0)) / n_br
        a = i * 2.39996 + rng.uniform(-0.3, 0.3)
        th = math.radians(rng.uniform(10, 32))
        Lb = length * rng.uniform(0.35, 0.6) * (1.0 - 0.55 * t)
        roll = rng.uniform(-1.2, 1.2)
        gone = rng.random()
        if kind == "tatter" and gone < 0.5:
            continue
        p, d = _at(rach, t)
        d = G._norm(d)
        u, w = _frame(d)
        bd = tuple(math.cos(th) * d[k] + math.sin(th) * (math.cos(a) * u[k] + math.sin(a) * w[k])
                   for k in range(3))
        baz, bel = _azel(bd)
        bp = G.curve(p, baz, bel, Lb * (0.75 if kind == "tatter" else 1.0), 0.25, 2,
                     lambda z: (0.0, 0.0))
        G.ribbon(V, F, bp, wide, mat, taper=0.7, roll=roll)


def tile(P, d, season, seed, name, thin=1.0, feet=None):
    """(V, F) for one reedbed tile in one season. Every culm's place, height, leaves and plume
    come from season-free generators, so one seed is one stand in every season; the season decides
    which leaves are dead or fallen, whether the culms are straw, which have snapped, what the
    plumes look like and (spring) where the new shoots stand. ``feet``, a list, collects each
    culm's (foot, height, tilt)."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    H, R = d["height_m"], 0.5 * d["width_m"]
    lean = math.radians(d["lean_deg"])
    wind = geo.uniform(0, 2 * math.pi)

    def comb(z):
        s = math.tan(lean) * z * min(1.0, z / H)
        return (math.cos(wind) * s, math.sin(wind) * s)

    n_leaves = max(3, int(round(d["leaves"] * thin)))
    n_br = max(5, int(round(d["branches"] * thin)))
    for i in range(d["culms"]):
        crng = random.Random(geo.random())                  # this culm, season-free
        r = R * math.sqrt(crng.random())
        a = crng.uniform(0, 2 * math.pi)
        out = r / R if R else 0.0
        h = H * (1.0 - 0.3 * out ** 2) * crng.uniform(0.7, 1.0)
        tilt = math.radians(crng.uniform(0.0, 6.0) + 8.0 * out * crng.random())
        az = a + crng.uniform(-0.5, 0.5)
        bend = crng.uniform(0.0, 0.08)
        rot = crng.uniform(0, 2 * math.pi)
        broke_u, shoot_u = crng.random(), crng.random()
        snap_at, snap_drop = crng.uniform(0.5, 0.8), crng.uniform(2.2, 2.9)
        snap_az = crng.uniform(-0.6, 0.6)
        lrng, prng, srng = (random.Random(crng.random()) for _ in range(3))
        sh_off = (crng.uniform(-0.04, 0.04), crng.uniform(-0.04, 0.04))
        sh_h = crng.uniform(0.7, 1.15)
        r0 = 0.5 * d["culm_d_m"] * crng.uniform(0.8, 1.15)
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        if feet is not None:
            feet.append((base, h, tilt))
        elev = math.pi / 2 - tilt
        broken = sc["straw"] and broke_u < sc["broken"]
        if broken:
            lo = G.curve(base, az, elev, h * snap_at, bend, 3, comb)
            hi = G.curve(lo[-1], wind + snap_az, elev - snap_drop, h * (1 - snap_at), 0.1, 2,
                         lambda z: (0.0, 0.0))
            pts = lo + hi[1:]
        else:
            pts = G.curve(base, az, elev, h, bend, 4, comb)
        culm_mat = MAT_STRAW if sc["straw"] else MAT_LIVE
        prism(V, F, pts, r0, r0 * 0.35, culm_mat, rot)
        if sc["kept"] > 0.0:
            leaves(V, F, lrng, pts, n_leaves, d["leaf_m"], d["leaf_w_m"], wind, d["flag"],
                   sc["dead"], sc["kept"], MAT_LIVE)
        tip, prev = pts[-1], pts[-2]
        plume(V, F, prng, tip, tuple(tip[k] - prev[k] for k in range(3)),
              d["plume_m"] * (0.8 if broken else 1.0), n_br, sc["plume"], wind)
        if shoot_u < sc["shoots"]:                          # this spring's shoot by last year's
            sb = (base[0] + sh_off[0], base[1] + sh_off[1], 0.0)
            spts = G.curve(sb, az, math.pi / 2 - tilt * 0.5, h * sc["shoot_h"] * sh_h, 0.05, 2,
                           lambda z: (0.0, 0.0))
            prism(V, F, spts, r0 * 0.8, r0 * 0.25, MAT_LIVE, rot)
            leaves(V, F, srng, spts, max(3, n_leaves // 2), d["leaf_m"] * 0.75, d["leaf_w_m"],
                   wind, d["flag"] * 0.5, 0.0, 1.0, MAT_LIVE, start=0.2)
    # a snapped culm's hanging plume and a drooping dead leaf come to rest on the ground
    return [(x, y, max(0.0, z)) for x, y, z in V], F


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one tile: one template, placed once at the origin.
    Leaves and plume branches are thinned together until the season with the most triangles fits
    FILL of ``budget``, so every season of one seed is the same stand."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    thin = 1.0
    for _ in range(40):
        worst = max(len(tile(P, d, s, seed, name, thin)[1]) for s in P["seasons"])
        if worst <= FILL * budget:
            break
        thin *= max(0.5, min(0.97, FILL * budget / worst))
    V, F = tile(P, d, season, seed, name, thin)
    d["thin"] = round(thin, 4)
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return {"params": d, "templates": {"reedbed": (V, F)}, "copies": [("reedbed", eye)],
            "tris": len(F), "radius_m": 0.5 * d["width_m"], "height_m": d["height_m"]}
