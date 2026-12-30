"""Papyrus for proclib: one clump of culms per variant, each culm and umbel ray drawn.

A proclib preset names the entry here through ``"patch"``. It rides the patch path that
proclib_patch.py opened and the steppe grasses widened: that module
merges ``PATCHES`` below into its own and hands ``layout`` to this one for any entry with
``"builder": "umbel"``, so the engine bakes a clump exactly as it bakes a tussock. The ribbon and
curve helpers are proclib_grass.py's.

Why not Infinigen. The monocot factories were the obvious starting point. Infinigen has no papyrus, and its
monocots (ReedMonocotFactory, TussockMonocotFactory) realise hundreds of thousands of fine-faced
leaf triangles that decimation fuses into a shell (the grass module's docstring measured
tussock at 445k). A papyrus head is a hundred thread-thin rays; a ray that is a 3-triangle
ribbon keeps reading as a ray at a scatter's budget, and a collapsed fine one does not.

Units are metres, z up, base on z = 0. Each entry's ranges are drawn once per variant:
  height_m    tallest culm (the inner culms; the outer and young ones are shorter)
  width_m     clump diameter at the ground (the rhizome mat the culms rise from)
  culms       culm count
  culm_d_m    culm thickness at the base (a triangular prism tapering to ~30% at the umbel)
  sheath_m    height of the brown scale-leaf sheaths round each culm's foot
  rays        rays per mature umbel (thinned together with nothing else to fit the budget)
  ray_m       ray length in a mature umbel
  spread_deg  how far a mature umbel's outer rays open from the culm's axis (90 = level)
  splay_deg   how far the outermost culms lean out from vertical (inner ones stand straight)
  lean_deg    the whole clump combed downwind, degrees at the top
Season content (``seasons``): ``young`` the share of culms that are new shoots (short, with a
closed brush of a head), ``dead`` the share that are dead and brown, ``broken`` the share of the
dead that have snapped and hang, ``flower`` the share of mature umbels carrying brown spikelets
at their ray tips.

What the parameters rest on (and proclib_refs/papyrus.json for the photos):
  - Cyperus papyrus L.: culms 1.5-5 m, triangular in section, smooth, leafless, up to 6 cm thick
    at the base, which is sheathed in brown papery scale leaves; at the top an involucre of short
    bracts and an umbel of 100-200 (to 300) thread-like green rays 10-30 cm long, each ending in
    a few linear bracteoles and small clusters of brown spikelets; the young head is a tight
    brush that opens into a globe, the old rays droop. Culms rise close together from a stout
    creeping rhizome and form dense stands; a culm lives some months, then browns and falls,
    so every stand carries dead and broken culms (Flora of Tropical East Africa, Cyperaceae,
    Haines & Lye 1983; Gaudet 1975, Mineral concentrations in papyrus..., Aquat. Bot.; Terer
    et al. 2012, Cyperus papyrus, IUCN Red List / Kew species profile).
  - Seasons. Papyrus is evergreen and flowers through the year in the tropics; at the Nile's
    latitude growth slows in the cool months and picks up in spring. The seasons here are kept
    modest on purpose: more young shoots in spring, the fullest green heads in summer, more brown
    flowering heads and dead culms in autumn, the most dead and broken culms and the dullest
    green in winter. There is no bare or cured state.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G     # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a clump aims at most this share of the budget

# Material names. proclib.FOLIAGE_WORDS puts "monocot" in slot 1; each entry's ``accents``
# move the faces whose name holds the word to d5a_slot1.<word>. The living culm takes the
# preset's foliage colour. No name holds two accent words, and none holds a drop word.
MAT_CULM, MAT_UMBEL, MAT_SHEATH, MAT_SPIKELET, MAT_DEAD = (
    "papyrus_monocot", "papyrus_monocot_umbel", "papyrus_monocot_sheath",
    "papyrus_monocot_spikelet", "papyrus_monocot_dead")
MATS = (MAT_CULM, MAT_UMBEL, MAT_SHEATH, MAT_SPIKELET, MAT_DEAD)

# Colours are linear RGB, matched by eye to the reference photos: culms a clean mid green, the
# umbel's rays a lighter yellow-green, the sheaths brown, spikelets rust-brown, dead culms straw.
PATCHES = {
    "papyrus": {
        "builder": "umbel",
        "height_m": (2.4, 4.2), "width_m": (0.5, 1.1), "culms": (36, 54),
        "culm_d_m": (0.025, 0.045), "sheath_m": (0.15, 0.35), "rays": (90, 140),
        "ray_m": (0.28, 0.42), "spread_deg": (100.0, 130.0), "splay_deg": (6.0, 18.0),
        "lean_deg": (1.0, 8.0),
        "colors": {
            "summer": {"wood": [0.20, 0.14, 0.07], "foliage": [0.09, 0.19, 0.04]},
            "autumn": {"wood": [0.20, 0.14, 0.07], "foliage": [0.10, 0.18, 0.04]},
            "winter": {"wood": [0.20, 0.14, 0.07], "foliage": [0.11, 0.16, 0.05]},
            "spring": {"wood": [0.20, 0.14, 0.07], "foliage": [0.10, 0.22, 0.04]},
        },
        "accents": {"umbel": [0.17, 0.27, 0.05], "sheath": [0.22, 0.14, 0.07],
                    "spikelet": [0.22, 0.13, 0.05], "dead": [0.34, 0.27, 0.15]},
        "seasons": {"summer": {"young": 0.12, "dead": 0.08, "broken": 0.5, "flower": 0.35},
                    "autumn": {"young": 0.06, "dead": 0.16, "broken": 0.5, "flower": 0.6},
                    "winter": {"young": 0.04, "dead": 0.26, "broken": 0.6, "flower": 0.2},
                    "spring": {"young": 0.30, "dead": 0.12, "broken": 0.6, "flower": 0.15}},
    },
}
RANGES = ("height_m", "width_m", "culms", "culm_d_m", "sheath_m", "rays", "ray_m",
          "spread_deg", "splay_deg", "lean_deg")
REQUIRED = RANGES + ("builder", "colors", "accents", "seasons")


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


def prism(V, F, pts, r0, r1, mat, rot=0.0):
    """A triangular tube along ``pts``, radius r0 at the foot to r1 at the top, open at both
    ends: the papyrus culm's three faces. 6 triangles a segment."""
    n = len(pts) - 1
    verts = []
    for i, p in enumerate(pts):
        q = pts[min(i + 1, n)] if i < n else p
        o = pts[i - 1] if i == n else p
        ax = G._norm(tuple(q[k] - o[k] for k in range(3)))
        u, w = _frame(ax)
        r = r0 + (r1 - r0) * i / n
        for j in range(3):
            a = rot + 2.0 * math.pi * j / 3
            v = [p[k] + r * (math.cos(a) * u[k] + math.sin(a) * w[k]) for k in range(3)]
            verts.append((v[0], v[1], max(0.0, v[2])))      # a tilted foot stays above ground
    tris = []
    for i in range(n):
        for j in range(3):
            a, b = 3 * i + j, 3 * i + (j + 1) % 3
            tris += [(a, b, b + 3), (a, b + 3, a + 3)]
    G._add(V, F, verts, tris, mat)
    return 6 * n


def umbel(V, F, tip, axis, n_rays, ray_m, spread, droop, rng, ray_mat, tip_mat, bract_mat):
    """The head: a few short involucral bracts, then ``n_rays`` rays fanned over a cap of
    half-angle ``spread`` round ``axis``, each a 2-segment ribbon bending by ``droop``, with a
    1-triangle spikelet cluster at its end when ``tip_mat`` is set. The rays are spread evenly
    over the cap (a golden-angle spiral, jittered), so a thinned head is still round."""
    ax = G._norm(axis)
    u, w = _frame(ax)
    for i in range(5):                                      # involucral bracts
        a = 2 * math.pi * i / 5 + rng.uniform(-0.3, 0.3)
        th = math.radians(rng.uniform(45, 75))
        d = tuple(math.cos(th) * ax[k] + math.sin(th) * (math.cos(a) * u[k] + math.sin(a) * w[k])
                  for k in range(3))
        az, el = _azel(d)
        G.ribbon(V, F, G.curve(tip, az, el, ray_m * rng.uniform(0.15, 0.3), 0.3, 2,
                               lambda z: (0.0, 0.0)), 0.008, bract_mat)
    c_lo = math.cos(spread)
    for i in range(n_rays):
        t = (i + 0.5) / n_rays
        th = math.acos(1.0 - t * (1.0 - c_lo)) * rng.uniform(0.9, 1.05)
        a = i * 2.39996 + rng.uniform(-0.25, 0.25)
        d = tuple(math.cos(th) * ax[k] + math.sin(th) * (math.cos(a) * u[k] + math.sin(a) * w[k])
                  for k in range(3))
        az, el = _azel(d)
        L = ray_m * rng.uniform(0.75, 1.15) * (0.75 + 0.25 * math.sin(min(th, math.pi / 2)))
        pts = G.curve(tip, az, el, L, droop * rng.uniform(0.7, 1.3), 2, lambda z: (0.0, 0.0))
        G.ribbon(V, F, pts, 0.006, ray_mat, taper=0.35)
        if tip_mat:
            end, prev = pts[-1], pts[-2]
            az2, el2 = _azel(tuple(end[k] - prev[k] for k in range(3)))
            G.ribbon(V, F, G.curve(end, az2, el2, 0.025, 0.0, 1, lambda z: (0.0, 0.0)),
                     0.01, tip_mat)


def clump(P, d, season, seed, name, thin=1.0, feet=None):
    """(V, F) for one clump in one season. Every culm's place, height and shape comes from a
    season-free generator, so one seed is one clump in every season; the season decides which
    culms are young, dead or broken and which heads flower. ``feet``, a list, collects each
    culm's (foot, azimuth, tilt)."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    H, R = d["height_m"], 0.5 * d["width_m"]
    lean = math.radians(d["lean_deg"])
    wind = geo.uniform(0, 2 * math.pi)

    def comb(z):
        s = math.tan(lean) * z * min(1.0, z / H)
        return (math.cos(wind) * s, math.sin(wind) * s)

    n_rays = max(12, int(round(d["rays"] * thin)))
    for i in range(d["culms"]):
        r = R * math.sqrt(geo.random())
        a = geo.uniform(0, 2 * math.pi)
        out = r / R if R else 0.0
        h = H * (1.0 - 0.35 * out ** 1.5) * geo.uniform(0.75, 1.0)
        tilt = math.radians(d["splay_deg"]) * out * geo.uniform(0.5, 1.3) + math.radians(geo.uniform(0, 3))
        az = a + geo.uniform(-0.4, 0.4)
        bend = geo.uniform(0.0, 0.06)
        state_u, broke_u, flower_u = geo.random(), geo.random(), geo.random()
        young_h = geo.uniform(0.3, 0.65)
        snap_at, snap_drop = geo.uniform(0.35, 0.75), geo.uniform(1.6, 2.6)
        rot = geo.uniform(0, 2 * math.pi)
        hrng = random.Random(geo.random())                  # this culm's head, season-free
        young = state_u < sc["young"]
        dead = state_u > 1.0 - sc["dead"]
        broken = dead and broke_u < sc["broken"]
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        if feet is not None:                                # the selftest's view of the plant
            feet.append((base, az, tilt))
        elev = math.pi / 2 - tilt
        length = h * (young_h if young else 1.0)
        r0 = 0.5 * d["culm_d_m"] * (0.7 if young else 1.0)
        mat = MAT_DEAD if dead else MAT_CULM
        if broken:
            lo = G.curve(base, az, elev, length * snap_at, bend, 3, comb)
            hi = G.curve(lo[-1], az + geo_jit(hrng), elev - snap_drop, length * (1 - snap_at),
                         0.1, 2, lambda z: (0.0, 0.0))
            pts = lo + hi[1:]
        else:
            pts = G.curve(base, az, elev, length, bend, 5, comb)
        prism(V, F, pts, r0, r0 * 0.3, mat, rot)
        sh = d["sheath_m"] * (0.6 if young else 1.0)
        spts = G.curve(base, az, elev, sh, 0.0, 1, comb)
        prism(V, F, spts, r0 * 1.35, r0 * 1.1, MAT_DEAD if dead else MAT_SHEATH, rot)
        tip, prev = pts[-1], pts[-2]
        axis = tuple(tip[k] - prev[k] for k in range(3))
        if young:                                           # a closed brush, pointing up
            umbel(V, F, tip, axis, max(8, n_rays // 3), d["ray_m"] * 0.55, math.radians(14), 0.0,
                  hrng, MAT_UMBEL, None, MAT_SHEATH)
        elif broken:                                        # a shattered head hanging down
            umbel(V, F, tip, axis, max(6, n_rays // 3), d["ray_m"] * 0.8, math.radians(40), 0.6,
                  hrng, MAT_DEAD, None, MAT_DEAD)
        else:
            umbel(V, F, tip, axis, n_rays, d["ray_m"], math.radians(d["spread_deg"]), 1.05,
                  hrng, MAT_DEAD if dead else MAT_UMBEL,
                  MAT_SPIKELET if (not dead and flower_u < sc["flower"]) else None,
                  MAT_DEAD if dead else MAT_SHEATH)
    return V, F


def geo_jit(rng):
    return rng.uniform(-0.5, 0.5)


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one clump: one template, placed once at the origin.
    The rays per umbel are thinned until the season with the most triangles fits FILL of
    ``budget``, so every season of one seed is the same clump."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    # The heads are nearly all of the triangles and scale with the ray count, so the first guess
    # is proportional; the loop then only trims what the fixed culm and bract faces left over.
    thin = 1.0
    for _ in range(40):
        worst = max(len(clump(P, d, s, seed, name, thin)[1]) for s in P["seasons"])
        if worst <= FILL * budget:
            break
        thin *= max(0.5, min(0.97, FILL * budget / worst))
    V, F = clump(P, d, season, seed, name, thin)
    d["thin"] = round(thin, 4)
    d["rays_used"] = max(12, int(round(d["rays"] * thin)))
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return {"params": d, "templates": {"clump": (V, F)}, "copies": [("clump", eye)],
            "tris": len(F), "radius_m": 0.5 * d["width_m"], "height_m": d["height_m"]}
