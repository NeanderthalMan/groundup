"""Steppe grasses and sedge tussocks for proclib: one tussock per variant, blade by blade.

Three forms, each a proclib preset that names its entry here through ``"patch"``. They ride
the ground-cover path proclib_patch.py opened: that module merges ``PATCHES``
below into its own and hands ``layout`` and ``build`` to this one for any entry with
``"builder": "tussock"``, so the engine bakes a tussock exactly as it bakes a crowberry mat.

Why not Infinigen's monocots. The obvious starting points were TussockMonocotFactory, GrassesMonocotFactory
and GrassTuftFactory. The generic ``tussock`` preset already in the library is the first of
these: 445,000 triangles realised (512-1,024 leaves, each a fine-faced leaf mesh), collapsed to
2,900, a 1.5 m wide mound whose blades the decimation has fused into a lumpy shell
(<lib>/tussock/tussock-s1.json). A grass is a few hundred narrow blades, and a
blade that is a 4-9 triangle ribbon keeps reading as a blade at any budget a scatter can
afford; collapsing a fine one does not. GrassTuftFactory is the ribbon approach, but 5-15 cm
long, 30-60 blades and Bezier curves with no season, culm, awn or base. So the blades are drawn
here, seeded, with every parameter a range below, and the engine's bake treats the result as
an asset like any other.

Units are metres, z up, base on z = 0. Each form's ranges are drawn once per variant:
  height_m      leaf canopy height (a blade's tip reaches up to about this)
  width_m       tussock base diameter (the crown the leaves rise from)
  leaves        leaf count
  leaf_w_m      leaf width at the base (a ribbon stands for one leaf)
  erect_deg     (lo, hi) launch angle above horizontal, outer leaves to inner
  droop         how much a leaf bends over towards its tip (0 straight, 1 arches back to level)
  lean_deg      whole tussock combed downwind, degrees at the canopy top
  culms         flowering stems (the season scales how many stand)
  culm_h        culm height as a multiple of height_m
  base_h_m      height of the dead-leaf pedestal (sedge) or thatch collar (grasses)
Season content (``seasons``): ``dead`` the share of leaves that are dead or cured that season;
``culms`` the share of culms standing; ``heads`` whether they carry awns, panicles or spikes.

What the parameters rest on (and proclib_refs/<preset>.json for the photos):
  - Feather grass (Stipa pennata, S. capillata, S. lessingiana), the signature grass of the
    Pontic tall-grass steppe: dense tufts 30-60 cm of narrow inrolled grey-green leaves; culms
    40-90 cm; each floret carries an awn 20-40 cm long, plumose in its upper part, which makes
    the silver "feathers" the steppe waves with in May-June; awns shed by late summer; leaves
    cure straw-coloured in the dry season (Flora Europaea vol. 5; Euro+Med; Wesche et al. 2016,
    Palaearctic steppes, Biodivers. Conserv. 25: 2197-2231).
  - Steppe fescue (Festuca valesiaca, F. rupicola, F. ovina agg.), the cushion grass of the drier
    eastern steppe and the mammoth steppe: a tight
    hemispherical tuft 10-25 cm of bristle-fine glaucous leaves; culms 20-45 cm with a narrow
    panicle (same sources).
  - Tussock sedge (Carex elata, C. appropinquata; tussock-forming Carex of fens and wet meadows,
    and the sedge tussocks of boreal spruce bogs): a
    pedestal of dead leaf bases and roots 15-40 cm high, a fountain of keeled leaves 3-6 mm wide
    arching to the ground, triangular culms with dark brown spikes in spring; the leaves die back
    to straw in winter and the new ones push through the old (Flora of Great Britain and
    Ireland; Stace 2019).
"""
import math
import random

FILL = 0.95               # a tussock aims at most this share of the budget

# Material names. proclib.FOLIAGE_WORDS puts "grass" and "tussock" in slot 1; each form's
# ``accents`` move the faces whose name holds the word to d5a_slot1.<word>. Never a drop word.
MAT_LEAF, MAT_DEAD, MAT_CULM, MAT_AWN, MAT_PANICLE, MAT_SPIKE, MAT_BASE = (
    "grass_leaf", "grass_dead_leaf", "grass_culm", "grass_awn", "grass_panicle", "grass_spike",
    "tussock_base")
MATS = (MAT_LEAF, MAT_DEAD, MAT_CULM, MAT_AWN, MAT_PANICLE, MAT_SPIKE, MAT_BASE)

# Colours are linear RGB, matched by eye to the reference photos. ``colors[season]`` gives wood
# (unused: a tussock has no wood faces) and foliage (the living leaves); accents are the same all
# year: the base (the shadowed litter of the pedestal or collar), dead leaves, culms, awns,
# panicles, spikes. Accent words are matched as substrings, so no material name holds two.
PATCHES = {
    "feather_grass": {
        "builder": "tussock", "head": "awn",
        "height_m": (0.35, 0.6), "width_m": (0.12, 0.22), "leaves": (170, 240), "skirt": 0.15,
        "leaf_w_m": (0.0025, 0.0035), "erect_deg": (50.0, 85.0), "droop": (0.45, 0.85),
        "lean_deg": (8.0, 28.0), "culms": (14, 28), "culm_h": (0.85, 1.15),
        "base_h_m": (0.02, 0.04), "awn_len_m": (0.25, 0.4),
        "colors": {
            "summer": {"wood": [0.14, 0.12, 0.07], "foliage": [0.13, 0.16, 0.07]},
            "autumn": {"wood": [0.14, 0.12, 0.07], "foliage": [0.32, 0.25, 0.11]},
            "winter": {"wood": [0.14, 0.12, 0.07], "foliage": [0.30, 0.26, 0.17]},
            "spring": {"wood": [0.14, 0.12, 0.07], "foliage": [0.10, 0.18, 0.05]},
        },
        "accents": {"base": [0.13, 0.11, 0.08], "dead": [0.28, 0.23, 0.15], "culm": [0.36, 0.31, 0.16],
                    "awn": [0.62, 0.61, 0.55]},
        "seasons": {"summer": {"dead": 0.2, "culms": 1.0, "heads": True},
                    "autumn": {"dead": 0.55, "culms": 0.6, "heads": False},
                    "winter": {"dead": 0.9, "culms": 0.3, "heads": False},
                    "spring": {"dead": 0.35, "culms": 0.0, "heads": False}},
    },
    "fescue_cushion": {
        "builder": "tussock", "head": "panicle",
        "height_m": (0.12, 0.22), "width_m": (0.06, 0.12), "leaves": (220, 300), "skirt": 0.3,
        "leaf_w_m": (0.0018, 0.0026), "erect_deg": (30.0, 88.0), "droop": (0.4, 0.8),
        "lean_deg": (0.0, 10.0), "culms": (4, 12), "culm_h": (1.6, 2.2),
        "base_h_m": (0.01, 0.025),
        "colors": {
            "summer": {"wood": [0.14, 0.12, 0.07], "foliage": [0.11, 0.15, 0.12]},
            "autumn": {"wood": [0.14, 0.12, 0.07], "foliage": [0.17, 0.17, 0.10]},
            "winter": {"wood": [0.14, 0.12, 0.07], "foliage": [0.21, 0.19, 0.12]},
            "spring": {"wood": [0.14, 0.12, 0.07], "foliage": [0.10, 0.17, 0.10]},
        },
        "accents": {"base": [0.13, 0.11, 0.08], "dead": [0.30, 0.25, 0.16], "culm": [0.34, 0.30, 0.17],
                    "panicle": [0.30, 0.24, 0.17]},
        "seasons": {"summer": {"dead": 0.35, "culms": 1.0, "heads": True},
                    "autumn": {"dead": 0.5, "culms": 0.5, "heads": True},
                    "winter": {"dead": 0.65, "culms": 0.25, "heads": False},
                    "spring": {"dead": 0.3, "culms": 0.6, "heads": True}},
    },
    "sedge_tussock": {
        "builder": "tussock", "head": "spike",
        "height_m": (0.45, 0.75), "width_m": (0.22, 0.36), "leaves": (170, 240), "skirt": 0.6,
        "leaf_w_m": (0.004, 0.006), "erect_deg": (45.0, 85.0), "droop": (0.7, 1.1),
        "lean_deg": (0.0, 12.0), "culms": (6, 16), "culm_h": (0.7, 1.0),
        "base_h_m": (0.15, 0.35),
        "colors": {
            "summer": {"wood": [0.10, 0.07, 0.04], "foliage": [0.07, 0.12, 0.035]},
            "autumn": {"wood": [0.10, 0.07, 0.04], "foliage": [0.20, 0.16, 0.06]},
            "winter": {"wood": [0.10, 0.07, 0.04], "foliage": [0.30, 0.24, 0.13]},
            "spring": {"wood": [0.10, 0.07, 0.04], "foliage": [0.08, 0.16, 0.04]},
        },
        "accents": {"base": [0.11, 0.09, 0.065], "dead": [0.26, 0.22, 0.15], "culm": [0.12, 0.16, 0.06],
                    "spike": [0.06, 0.04, 0.025]},
        "seasons": {"summer": {"dead": 0.15, "culms": 0.7, "heads": True},
                    "autumn": {"dead": 0.5, "culms": 0.2, "heads": True},
                    "winter": {"dead": 0.95, "culms": 0.0, "heads": False},
                    "spring": {"dead": 0.55, "culms": 1.0, "heads": True}},
    },
}
RANGES = ("height_m", "width_m", "leaves", "leaf_w_m", "droop", "lean_deg", "culms", "culm_h",
          "base_h_m", "awn_len_m")
REQUIRED = ("builder", "head", "height_m", "width_m", "leaves", "leaf_w_m", "erect_deg", "droop",
            "lean_deg", "culms", "culm_h", "base_h_m", "colors", "accents", "seasons")


def draw(rng, P):
    out = {}
    for k in RANGES:
        if k in P:
            lo, hi = P[k]
            out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


def _norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _add(V, F, verts, tris, mat):
    b = len(V)
    V.extend(verts)
    F.extend((b + i, b + j, b + k, mat) for i, j, k in tris)


def curve(base, azim, elev, length, droop, nseg, comb):
    """Points along a blade: launched at ``elev`` radians above horizontal towards ``azim``,
    bending down under its own weight by ``droop`` of a right angle by the tip, whatever the
    launch angle (a steep leaf still arches over; a low one ends below level);
    ``comb(z)`` is the downwind shift (dx, dy) at height z, the tussock's lean."""
    pts = [base]
    x, y, z = base
    seg = length / nseg
    ca, sa = math.cos(azim), math.sin(azim)
    for i in range(1, nseg + 1):
        t = (i - 0.5) / nseg
        e = elev - droop * (math.pi / 2) * t ** 1.5
        x += seg * math.cos(e) * ca
        y += seg * math.cos(e) * sa
        z += seg * math.sin(e)
        pts.append((x, y, max(0.002, z)))
    return [(p[0] + comb(p[2])[0], p[1] + comb(p[2])[1], p[2]) for p in pts]


def ribbon(V, F, pts, w0, mat, taper=1.0, roll=0.0):
    """A flat ribbon along ``pts``, ``w0`` wide at the base tapering to a point (2 triangles a
    segment, one at the tip). The width lies across the blade and level, so an arching leaf
    shows its face from above and from the side; ``roll`` turns it about the axis."""
    n = len(pts) - 1
    verts, tris = [], []
    for i, p in enumerate(pts[:-1]):
        a = pts[i + 1] if i < n else p
        ax = _norm(tuple(a[k] - p[k] for k in range(3)))
        u = _cross(ax, (0.0, 0.0, 1.0))
        if math.sqrt(sum(c * c for c in u)) < 1e-6:
            u = (1.0, 0.0, 0.0)
        u = _norm(u)
        if roll:
            w = _cross(ax, u)
            u = tuple(math.cos(roll) * u[k] + math.sin(roll) * w[k] for k in range(3))
        hw = 0.5 * w0 * (1.0 - taper * i / n)
        verts += [tuple(p[k] - u[k] * hw for k in range(3)), tuple(p[k] + u[k] * hw for k in range(3))]
    verts.append(pts[-1])
    for s in range(n - 1):
        a = 2 * s
        tris += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    a = 2 * (n - 1)
    tris.append((a, a + 1, 2 * n))
    _add(V, F, verts, tris, mat)
    return 2 * n - 1


def head(V, F, kind, tip, axis, size, mat, rng):
    """A flower head at a culm tip: a panicle (two crossed narrow quads along the axis) or a
    spike (a slim triangular spindle). The awn is drawn by the caller as a ribbon."""
    ax = _norm(axis)
    u = _norm(_cross(ax, (0.0, 0.0, 1.0)) if abs(ax[2]) < 0.99 else (1.0, 0.0, 0.0))
    w = _cross(ax, u)
    if kind == "panicle":
        L, hw = size, size * 0.07
        for side in (u, w):
            pts = [tuple(tip[k] - ax[k] * L + side[k] * s * hw for k in range(3)) for s in (-1, 1)]
            pts += [tuple(tip[k] - ax[k] * L * 0.45 + side[k] * s * hw * 1.4 for k in range(3))
                    for s in (-1, 1)]
            pts.append(tuple(tip[k] + ax[k] * L * 0.08 for k in range(3)))
            _add(V, F, pts, [(0, 1, 3), (0, 3, 2), (2, 3, 4)], mat)
        return 6
    L, r = size, size * 0.16                          # spike: 3-sided spindle, 6 triangles
    mid = [tuple(tip[k] - ax[k] * L * 0.5 + (math.cos(a) * u[k] + math.sin(a) * w[k]) * r
                 for k in range(3)) for a in (0.0, 2.09, 4.19)]
    top = tuple(tip[k] for k in range(3))
    bot = tuple(tip[k] - ax[k] * L for k in range(3))
    _add(V, F, mid + [top, bot], [(0, 1, 3), (1, 2, 3), (2, 0, 3),
                                  (1, 0, 4), (2, 1, 4), (0, 2, 4)], mat)
    return 6


def pedestal(V, F, rng, radius, height, n=9):
    """The tussock's base: a lumpy column of dead leaf bases (sedge) or a low thatch collar
    (grasses), flared at the foot, open underneath. 4n triangles."""
    b = len(V)
    V.append((0.0, 0.0, height))
    rings = ((0.82, 1.0), (1.0, 0.55), (1.18, 0.0))
    for ring, (rr, zz) in enumerate(rings):
        for i in range(n):
            a = 2 * math.pi * (i + 0.5 * ring) / n + rng.uniform(-0.15, 0.15)
            k = rng.uniform(0.85, 1.15)
            V.append((math.cos(a) * rr * radius * k, math.sin(a) * rr * radius * k,
                      zz * height * (rng.uniform(0.9, 1.08) if zz else 1.0)))
    F.extend((b, b + 1 + i, b + 1 + (i + 1) % n, MAT_BASE) for i in range(n))
    for ring in range(2):
        b0, b1 = b + 1 + ring * n, b + 1 + (ring + 1) * n
        for i in range(n):
            j = (i + 1) % n
            F.extend([(b0 + i, b1 + i, b1 + j, MAT_BASE), (b0 + i, b1 + j, b0 + j, MAT_BASE)])
    return 5 * n


def tussock(P, d, season, seed, name, thin=1.0):
    """(V, F) for one tussock in one season. The leaves, culms and their shapes come from
    season-free generators, so one seed is one plant in every season; the season decides which
    leaves are dead, how many culms stand and whether they carry heads."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    H, R = d["height_m"], 0.5 * d["width_m"]
    base_h = d["base_h_m"]
    lean = math.radians(d["lean_deg"])
    wind = geo.uniform(0, 2 * math.pi)
    top = H + base_h

    def comb(z):
        s = math.tan(lean) * z * min(1.0, z / top)
        return (math.cos(wind) * s, math.sin(wind) * s)

    pedestal(V, F, geo, R * (0.85 if P["head"] == "spike" else 0.7), base_h)
    e_lo, e_hi = (math.radians(a) for a in P["erect_deg"])
    n_leaves = max(12, int(d["leaves"] * thin))
    nseg = 5 if P["head"] == "spike" else 4
    for i in range(n_leaves):
        r = R * math.sqrt(geo.random())
        a = geo.uniform(0, 2 * math.pi)
        out = r / R if R else 0.0                    # outer leaves launch lower
        elev = e_hi - (e_hi - e_lo) * (0.35 * geo.random() + 0.65 * out)
        length = H * geo.uniform(0.6, 1.0) * (1.0 + 0.3 * (1.0 - math.sin(elev)))
        droop = d["droop"] * geo.uniform(0.7, 1.3)
        dead_u = geo.random()                        # this leaf's place in the dying order
        roll = geo.uniform(-0.6, 0.6)
        base = (math.cos(a) * r, math.sin(a) * r, base_h * geo.uniform(0.6, 1.0))
        pts = curve(base, a + geo.uniform(-0.3, 0.3), elev, length, droop, nseg, comb)
        ribbon(V, F, pts, d["leaf_w_m"] * geo.uniform(0.8, 1.2),
               MAT_DEAD if dead_u < sc["dead"] else MAT_LEAF, roll=roll)
    # The skirt: last year's leaves, dead in every season, falling from the rim of the base over
    # its sides (the grey-buff skirts of the sedge photos; a thinner brown one on the grasses).
    rim = R * (0.85 if P["head"] == "spike" else 0.7)
    for i in range(int(n_leaves * P.get("skirt", 0.0))):
        a = geo.uniform(0, 2 * math.pi)
        base = (math.cos(a) * rim * geo.uniform(0.75, 1.0), math.sin(a) * rim * geo.uniform(0.75, 1.0),
                base_h * geo.uniform(0.85, 1.0))
        elev = math.radians(geo.uniform(5, 45))
        length = (base_h * 1.7 + 0.3 * H) * geo.uniform(0.75, 1.15)
        pts = curve(base, a + geo.uniform(-0.25, 0.25), elev, length,
                    geo.uniform(1.0, 1.5), nseg, comb)
        ribbon(V, F, pts, d["leaf_w_m"] * geo.uniform(1.2, 1.8), MAT_DEAD, roll=geo.uniform(-0.6, 0.6))
    n_culms = max(1, int(d["culms"] * thin))
    for i in range(n_culms):
        stand_u = geo.random()
        r = R * 0.6 * math.sqrt(geo.random())
        a = geo.uniform(0, 2 * math.pi)
        elev = math.radians(geo.uniform(68, 88))
        length = H * d["culm_h"] * geo.uniform(0.85, 1.1)
        awn_a = geo.uniform(-0.5, 0.5)
        awn_len = d.get("awn_len_m", 0.0) * geo.uniform(0.8, 1.15)
        hsize = geo.uniform(0.7, 1.2)
        if stand_u >= sc["culms"]:
            continue                                 # the season has not raised or has broken it
        base = (math.cos(a) * r, math.sin(a) * r, base_h * 0.8)
        pts = curve(base, a, elev, length, 0.15, 4, comb)
        ribbon(V, F, pts, 0.002, MAT_CULM, taper=0.6)
        if not sc["heads"]:
            continue
        tip, prev = pts[-1], pts[-2]
        axis = tuple(tip[k] - prev[k] for k in range(3))
        if P["head"] == "awn":
            # the plumose awn: arching out of the culm tip and over, combed downwind
            az = wind + awn_a
            apts = curve(tip, az, math.radians(50), awn_len, 1.25, 7, lambda z: (0.0, 0.0))
            ribbon(V, F, apts, 0.007 * hsize, MAT_AWN, taper=0.7)
        elif P["head"] == "panicle":
            head(V, F, "panicle", tip, axis, 0.035 * hsize, MAT_PANICLE, geo)
        else:
            head(V, F, "spike", tip, axis, 0.04 * hsize, MAT_SPIKE, geo)
            lo = tuple(tip[k] - (tip[k] - prev[k]) * 0.9 for k in range(3))
            head(V, F, "spike", lo, axis, 0.03 * hsize, MAT_SPIKE, geo)
    return V, F


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one tussock: one template, placed once at the origin.
    Leaves and culms are thinned together until the season with the most triangles fits FILL of
    ``budget``, so every season of one seed is the same plant."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    thin = 1.0
    for _ in range(40):
        worst = max(len(tussock(P, d, s, seed, name, thin)[1]) for s in P["seasons"])
        if worst <= FILL * budget:
            break
        thin *= 0.95
    V, F = tussock(P, d, season, seed, name, thin)
    d["thin"] = round(thin, 4)
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return {"params": d, "templates": {"tussock": (V, F)}, "copies": [("tussock", eye)],
            "tris": len(F), "radius_m": 0.5 * d["width_m"], "height_m": d["height_m"]}
