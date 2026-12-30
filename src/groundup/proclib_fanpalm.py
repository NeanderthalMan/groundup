"""Fan palms for proclib: one palm (or one clump) per variant, frond by frond.

A proclib preset names an entry here through ``"patch"``. It rides the patch path that
proclib_patch.py opened: that module merges ``PATCHES`` below into its own and
hands ``layout`` to this one for any entry with ``"builder": "fanpalm"``. The engine then bakes
the palm the way it bakes a papyrus clump. The curve and ribbon helpers come from
proclib_grass.py and the triangular tube from proclib_papyrus.py.

Why not Infinigen's palms. tropic_plants' palm factories was the obvious starting point.
PalmTreeFactory is one coconut-style geometry-node tree. Its leaf is LeafPalmPlantFactory's
feather frond, and its only knobs are curvature and stem length. There is no fan (palmate) leaf,
no trunkless habit and no clump, and the node tree realises a dense mesh that decimation fuses.
A fan blade drawn as a pleated grid keeps its pleats and split tips at a scatter's budget.

Three entries, all from one builder:
  fan_palm        the Caribbean thatch palm: Sabal (palmetto, cabbage palm, Yucatán huano) with
                  Coccothrinax and Thrinax in mind. One trunk, a round crown of strongly curved
                  costapalmate leaves, the old leaf bases ("boots") still on the upper trunk and a
                  skirt of dead fronds under the crown. Caribbean terrace edges, the Yucatán karst.
  palmetto        the same palms before they make a trunk. A young Sabal spends years to decades
                  in an establishment phase with its stem underground, and Sabal minor never
                  makes one. Fronds rise straight from the ground in one to three crowns, with
                  dead fronds lying round them, in low thorn scrub and palmetto inland of
                  the Caribbean coast.
  fan_palm_dwarf  Chamaerops humilis, Europe's one native palm, the Iberian
                  variant around Gadir: a clump of short fibrous stems, stiff grey-green palmate
                  (not costapalmate) leaves cut more than halfway into narrow segments.

Units are metres, z up, base on z = 0. Each entry's ranges are drawn once per variant:
  stems       stems in the clump (1 for a single palm)
  trunk_m     the tallest stem's trunk, ground to crown (0 = trunkless); the others are shorter
  trunk_d_m   trunk diameter at breast height
  boots       share of the trunk under the crown that still carries leaf bases
  fronds      living fronds per crown
  dead        dead fronds per crown (hanging in a skirt on a trunk, lying round a trunkless one)
  petiole_m   leaf stalk length
  blade_m     blade radius, hastula to segment tip
  segments    segments per blade (thinned first to fit the budget)
  span_deg    the fan's spread round the hastula
  split       share of the blade radius where the segments part (the rest are free tips)
  keel        how far the costa folds the two half-blades up into a V (0 for a palmate leaf)
  droop       how far the blade and its tips sag under their own weight
  splay_deg   how far the outer stems of a clump lean out
  lean_deg    the whole palm's lean at the crown
  infl_m      inflorescence length
Season content (``seasons``): ``flower`` the share of crowns carrying a flowering inflorescence,
``drupe`` the share carrying one in fruit. The palm itself is evergreen: its fronds, boots and
dead skirt are the same in every season.

What the parameters rest on (and proclib_refs/<preset>.json for the photos):
  - Sabal palmetto: trunk to 20 m, mostly 10-15, 25-45 cm thick; 15-30 costapalmate leaves, the
    blade 1-2 m, strongly curved back along the costa, cut about halfway into 40-90 segments with
    drooping threadlike tips; petioles 1-2 m, unarmed; old leaf bases persist in a crisscross on
    younger trunks and fall from older ones; inflorescences arch out beyond the leaves; flowers
    creamy white in early summer; fruit a black drupe ~1 cm, ripe autumn to winter; survives
    fire and resprouts from the protected bud (Zona 1990, A monograph of Sabal (Arecaceae:
    Coryphoideae), Aliso 12; Flora of North America vol. 22, Sabal). Sabal yapa and S. mexicana
    are the Yucatán's thatch palms, to ~15 m; Coccothrinax readii and Thrinax radiata are
    shorter, slender, with palmate leaves (Quero 1992, Las palmas silvestres de la península de
    Yucatán). The trunk here is held to 3-9 m: the preset wants a short trunk, and a terrace
    edge or scrub stand of young-to-middle-aged palms is mostly that.
  - Establishment phase: Sabal palmetto's stem grows downward and stays underground for years to
    decades before the trunk rises (McPherson & Williams 1996, Establishment growth of cabbage
    palm, Sabal palmetto, Am. Midl. Nat. 136). Sabal minor: trunk usually subterranean, leaves
    1-2 m (FNA vol. 22).
  - Chamaerops humilis: clumping, stems 0-2 (rarely 4) m, covered in fibre and old leaf bases;
    leaves palmate, blade 50-80 cm, cut into 10-20 stiff segments; petiole 20-100 cm, spiny;
    grey-green to glaucous; yellow flowers among the leaves in spring, brown-yellow fruit in
    autumn (Flora iberica vol. 18, Arecaceae; Herrera 1989, Pollination and fruit of Chamaerops
    humilis, Bot. J. Linn. Soc.).
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G      # noqa: E402  (stdlib only; never imports the patch module)
import proclib_papyrus as PAP  # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a palm aims at most this share of the budget
MIN_SEGMENTS = 7          # thinning never takes a blade below this

# Material names. proclib.FOLIAGE_WORDS puts "leaf" and "flower" in slot 1; "bark" keeps the
# trunk and boots in slot 0 (wood for certain, the engine's WOOD_WORDS). Each entry's ``accents``
# move the faces whose name holds the word to d5a_slot1.<word>. Never "fruit" or "berry": those
# are drop words and the engine would throw the faces away.
MAT_BARK, MAT_LEAF, MAT_STALK, MAT_DEAD, MAT_FLOWER, MAT_DRUPE = (
    "fanpalm_bark", "fanpalm_leaf", "fanpalm_leaf_stalk", "fanpalm_leaf_dead",
    "fanpalm_flower", "fanpalm_leaf_drupe")
MATS = (MAT_BARK, MAT_LEAF, MAT_STALK, MAT_DEAD, MAT_FLOWER, MAT_DRUPE)
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

_SEASONS_SABAL = {"spring": {"flower": 0.25, "drupe": 0.0},
                  "summer": {"flower": 0.7, "drupe": 0.0},
                  "autumn": {"flower": 0.0, "drupe": 0.6},
                  "winter": {"flower": 0.0, "drupe": 0.35}}
_ACCENTS = {"dead": [0.24, 0.19, 0.13], "flower": [0.62, 0.58, 0.40], "drupe": [0.025, 0.022, 0.02]}

# Colours are linear RGB, matched by eye to the reference photos.
PATCHES = {
    "fan_palm": {
        "builder": "fanpalm",
        "stems": (1, 1), "trunk_m": (3.0, 9.0), "trunk_d_m": (0.26, 0.40), "boots": (0.25, 0.8),
        "fronds": (26, 36), "dead": (6, 14), "petiole_m": (0.8, 1.3), "blade_m": (0.95, 1.3),
        "segments": (24, 34), "span_deg": (200.0, 250.0), "split": (0.4, 0.5),
        "keel": (0.45, 0.7), "droop": (0.45, 0.75), "splay_deg": (0.0, 0.0),
        "lean_deg": (0.0, 12.0), "infl_m": (1.6, 2.4),
        "colors": {s: {"wood": [0.19, 0.17, 0.14], "foliage": [0.07, 0.15, 0.05]}
                   for s in ("summer", "autumn", "winter", "spring")},
        "accents": _ACCENTS,
        "seasons": _SEASONS_SABAL,
    },
    "palmetto": {
        "builder": "fanpalm",
        "stems": (1, 3), "trunk_m": (0.0, 0.0), "trunk_d_m": (0.12, 0.2), "boots": (0.0, 0.0),
        "fronds": (10, 16), "dead": (3, 6), "petiole_m": (0.8, 1.4), "blade_m": (0.5, 0.8),
        "segments": (20, 30), "span_deg": (160.0, 210.0), "split": (0.28, 0.4),
        "keel": (0.1, 0.25), "droop": (0.1, 0.25), "splay_deg": (0.0, 0.0),
        "lean_deg": (0.0, 6.0), "infl_m": (0.9, 1.5),
        "colors": {s: {"wood": [0.17, 0.14, 0.10], "foliage": [0.07, 0.15, 0.10]}
                   for s in ("summer", "autumn", "winter", "spring")},
        "accents": _ACCENTS,
        "seasons": _SEASONS_SABAL,
    },
    "fan_palm_dwarf": {
        "builder": "fanpalm",
        "stems": (3, 6), "trunk_m": (0.3, 1.4), "trunk_d_m": (0.10, 0.15), "boots": (0.8, 1.0),
        "fronds": (16, 24), "dead": (8, 14), "petiole_m": (0.3, 0.6), "blade_m": (0.35, 0.5),
        "segments": (14, 20), "span_deg": (150.0, 200.0), "split": (0.3, 0.42),
        "keel": (0.0, 0.08), "droop": (0.08, 0.2), "splay_deg": (8.0, 22.0),
        "lean_deg": (0.0, 5.0), "infl_m": (0.25, 0.4),
        "colors": {s: {"wood": [0.16, 0.12, 0.08], "foliage": [0.11, 0.17, 0.10]}
                   for s in ("summer", "autumn", "winter", "spring")},
        "accents": {"dead": [0.24, 0.19, 0.13], "flower": [0.55, 0.45, 0.08],
                    "drupe": [0.22, 0.06, 0.03]},
        "seasons": {"spring": {"flower": 0.7, "drupe": 0.0},
                    "summer": {"flower": 0.1, "drupe": 0.2},
                    "autumn": {"flower": 0.0, "drupe": 0.7},
                    "winter": {"flower": 0.0, "drupe": 0.25}},
    },
}
RANGES = ("stems", "trunk_m", "trunk_d_m", "boots", "fronds", "dead", "petiole_m", "blade_m",
          "segments", "span_deg", "split", "keel", "droop", "splay_deg", "lean_deg", "infl_m")
REQUIRED = RANGES + ("builder", "colors", "accents", "seasons")


def draw(rng, P):
    out = {}
    for k in RANGES:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


def _dir(az, el):
    return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))


def tube(V, F, pts, radii, mat, sides=7):
    """A round tube along ``pts`` with a radius per point, open at both ends: 2*sides
    triangles a segment."""
    n = len(pts)
    verts = []
    for i, p in enumerate(pts):
        q = pts[min(i + 1, n - 1)]
        o = pts[max(i - 1, 0)]
        ax = G._norm(tuple(q[k] - o[k] for k in range(3)))
        # One frame all the way up (world x made square to the axis): a frame that falls back
        # to another reference past a tilt twists the tube into a pinch where it switches.
        ref = (1.0, 0.0, 0.0) if abs(ax[0]) < 0.9 else (0.0, 1.0, 0.0)
        dot = sum(ref[k] * ax[k] for k in range(3))
        u = G._norm(tuple(ref[k] - dot * ax[k] for k in range(3)))
        w = G._cross(ax, u)
        for j in range(sides):
            a = 2.0 * math.pi * (j + 0.5 * (i % 2)) / sides
            v = [p[k] + radii[i] * (math.cos(a) * u[k] + math.sin(a) * w[k]) for k in range(3)]
            verts.append((v[0], v[1], max(0.0, v[2])))
    tris = []
    for i in range(n - 1):
        for j in range(sides):
            a, b = sides * i + j, sides * i + (j + 1) % sides
            tris += [(a, b, b + sides), (a, b + sides, a + sides)]
    G._add(V, F, verts, tris, mat)


def blade(V, F, hastula, fwd, az, R, nseg, span, split, keel, droop, mat, rng):
    """A fan blade at ``hastula``, centred on ``fwd``, its width across the frond's azimuth
    ``az`` (so a steep young leaf shows its edge to the side, not a disc). The fused part is a
    pleated grid (a ridge down each segment, a sinus between); past ``split`` each segment is a
    free tip that sags further. ``keel`` folds the half-blades up about the costa (Sabal's V);
    ``droop`` pulls everything down by the square of the distance from the hastula. 9*nseg
    triangles."""
    f = G._norm(fwd)
    side = (-math.sin(az), math.cos(az), 0.0)
    dot = sum(side[k] * f[k] for k in range(3))
    s = G._norm(tuple(side[k] - dot * f[k] for k in range(3)))
    n = G._cross(s, f)
    if n[2] < 0:                                       # the blade's face looks up, not down
        n = tuple(-c for c in n)
    cols = 2 * nseg + 1
    pleat = 0.25 * span / (2 * nseg)                   # ridge height per metre of radius
    wob = [rng.uniform(-0.04, 0.04) for _ in range(cols)]

    def point(j, rho):
        phi = -0.5 * span + span * j / (cols - 1) + wob[j] * 0.3
        r = rho * R
        d = tuple(math.cos(phi) * f[k] + math.sin(phi) * s[k] for k in range(3))
        up = keel * r * abs(math.sin(phi)) + (pleat * r if j % 2 else -pleat * r * 0.3)
        p = [hastula[k] + r * d[k] + up * n[k] for k in range(3)]
        p[2] -= droop * R * rho * rho
        return tuple(p)

    verts = [hastula]
    rows = (0.5 * split, split)
    for rho in rows:
        verts += [point(j, rho) for j in range(cols)]
    tris = []
    for j in range(cols - 1):                          # the hastula fan
        tris.append((0, 1 + j, 2 + j))
    for j in range(cols - 1):                          # the second band
        a, c = 1 + j, 1 + cols + j
        tris += [(a, c, c + 1), (a, c + 1, a + 1)]
    G._add(V, F, verts, tris, mat)
    seg_w = R * split * span / nseg
    for i in range(nseg):                              # the free tips, one per segment ridge
        j = 2 * i + 1
        p0 = point(j, split)
        p1 = point(j, 0.5 * (1.0 + split))
        p2 = point(j, 1.0)
        sag = droop * R * (0.25 + rng.uniform(0.0, 0.35))
        p1 = (p1[0], p1[1], p1[2] - 0.4 * sag)
        p2 = (p2[0], p2[1], p2[2] - sag)
        G.ribbon(V, F, [p0, p1, p2], seg_w * rng.uniform(0.75, 0.95), mat, taper=0.8)
    return 9 * nseg


def frond(V, F, base, az, el, d, nseg, rng, mat_blade, mat_stalk, dead=False):
    """One leaf: a three-sided petiole from ``base`` along (az, el), then its blade. A dead
    frond hangs: its blade narrows and folds down."""
    L = d["petiole_m"] * rng.uniform(0.85, 1.1)
    pts = G.curve(base, az, el, L, 0.15 if not dead else 0.05, 3, lambda z: (0.0, 0.0))
    r0 = 0.018 * (d["trunk_d_m"] / 0.3) ** 0.5
    PAP.prism(V, F, pts, r0, r0 * 0.6, mat_stalk, rng.uniform(0, 2 * math.pi))
    tip, prev = pts[-1], pts[-2]
    fwd = tuple(tip[k] - prev[k] for k in range(3))
    R = d["blade_m"] * rng.uniform(0.85, 1.1)
    if dead:                                           # shrivelled, folded shut along the costa
        blade(V, F, tip, fwd, az, R * 0.85, max(MIN_SEGMENTS, nseg // 2), math.radians(50),
              0.55, 0.5, 0.05, mat_blade, rng)
    else:
        blade(V, F, tip, fwd, az, R, nseg, math.radians(d["span_deg"]) * rng.uniform(0.9, 1.05),
              d["split"], d["keel"], d["droop"], mat_blade, rng)


def inflorescence(V, F, base, az, d, rng, mat_axis, mat_tip):
    """A branched panicle arching out of the crown: an axis and six to nine branches, each
    ending in a ribbon of flowers or fruit."""
    L = d["infl_m"]
    pts = G.curve(base, az, math.radians(rng.uniform(15, 40)), L, 0.6, 4, lambda z: (0.0, 0.0))
    PAP.prism(V, F, pts, 0.012, 0.005, mat_axis)
    nb = rng.randint(6, 9)
    for i in range(nb):
        t = 0.35 + 0.6 * i / max(1, nb - 1)
        k = min(len(pts) - 2, int(t * (len(pts) - 1)))
        p = pts[k]
        a = az + (1 if i % 2 else -1) * rng.uniform(0.4, 0.9)
        G.ribbon(V, F, G.curve(p, a, rng.uniform(-0.6, 0.1), L * rng.uniform(0.15, 0.25), 0.5, 2,
                               lambda z: (0.0, 0.0)), 0.05, mat_tip, taper=0.6)


def palm(P, d, season, seed, name, nseg, feet=None):
    """(V, F) for one palm or clump in one season. Every stem, frond and boot comes from a
    season-free generator, so one seed is one palm in every season; the season only decides
    which crowns carry an inflorescence and whether it is in flower or fruit. ``feet``, a list,
    collects each stem's (base, crown)."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    wind = geo.uniform(0, 2 * math.pi)
    lean = math.radians(d["lean_deg"])
    for st in range(d["stems"]):
        if st == 0:
            r, a, h = 0.0, 0.0, d["trunk_m"]
        else:
            r = geo.uniform(0.15, 0.45) * (1.0 if d["trunk_m"] else 1.8)
            a = geo.uniform(0, 2 * math.pi)
            h = d["trunk_m"] * geo.uniform(0.3, 0.9)
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        tilt = lean + math.radians(d["splay_deg"]) * (1.0 if st else 0.2) * geo.uniform(0.6, 1.2)
        taz = wind if st == 0 else a
        wig = (geo.uniform(0, 6.3), geo.uniform(0.0, 0.04))
        sub = geo.random()                                # this stem's fronds, season-free
        frng = random.Random(sub)
        if h > 0.05:
            n = max(3, min(12, int(h / 0.5) + 2))
            pts, radii = [], []
            for i in range(n + 1):
                t = i / n
                off = math.tan(tilt) * h * t ** 1.6
                sway = wig[1] * h * math.sin(3.0 * t + wig[0])
                pts.append((base[0] + math.cos(taz) * off - math.sin(taz) * sway,
                            base[1] + math.sin(taz) * off + math.cos(taz) * sway, h * t))
                flare = 1.0 + 0.5 * max(0.0, 0.15 - t) / 0.15
                radii.append(0.5 * d["trunk_d_m"] * flare * (1.0 - 0.15 * t))
            tube(V, F, pts, radii, MAT_BARK)
            top = pts[-1]
            nb = int(d["boots"] * h / 0.07)                # leaf bases, spiralled up the trunk
            for i in range(nb):
                t = 1.0 - d["boots"] * (i + 0.5) / max(1, nb)
                k = min(n - 1, int(t * n))
                f = t * n - k
                c = tuple(pts[k][q] + (pts[k + 1][q] - pts[k][q]) * f for q in range(3))
                ba = i * 2.39996 + frng.uniform(-0.2, 0.2)
                rr = radii[k]
                foot = (c[0] + math.cos(ba) * rr * 0.8, c[1] + math.sin(ba) * rr * 0.8, c[2])
                bpts = G.curve(foot, ba, math.radians(frng.uniform(40, 65)),
                               rr * frng.uniform(0.6, 1.1), 0.0, 1, lambda z: (0.0, 0.0))
                PAP.prism(V, F, bpts, rr * 0.45, rr * 0.3, MAT_BARK, frng.uniform(0, 6.3))
        else:
            top = base
        if feet is not None:
            feet.append((base, top))
        # The living fronds: youngest in the middle and steep, oldest outside and low. A
        # trunkless crown's oldest fronds stay above the ground.
        nf = d["fronds"]
        low = math.radians(-15.0 if h > 0.05 else 20.0)
        for i in range(nf):
            t = (i + 0.5) / nf
            el = math.radians(80.0) - t * (math.radians(80.0) - low) + math.radians(frng.uniform(-6, 6))
            az = i * 2.39996 + frng.uniform(-0.15, 0.15)
            frond(V, F, top, az, el, d, nseg, frng, MAT_LEAF, MAT_STALK)
        # The dead skirt, or the litter. A skirt hangs no lower than the ground: on a short
        # stem the dead fronds splay out instead of hanging straight down.
        reach = d["petiole_m"] + 0.9 * d["blade_m"]
        hang = math.degrees(math.asin(min(1.0, 0.9 * h / reach)))
        for i in range(d["dead"]):
            az = frng.uniform(0, 2 * math.pi)
            if h > 0.05:
                el = -math.radians(min(85.0, hang) * frng.uniform(0.75, 1.0))
            else:
                el = math.radians(frng.uniform(2, 12))
            dbase = top if h > 0.05 else (top[0], top[1], 0.02)
            frond(V, F, dbase, az, el, d, nseg, frng, MAT_DEAD, MAT_DEAD, dead=True)
        infl_u, infl_az = frng.random(), frng.uniform(0, 2 * math.pi)
        irng = random.Random(frng.random())
        if infl_u < sc["flower"]:
            inflorescence(V, F, top, infl_az, d, irng, MAT_STALK, MAT_FLOWER)
        elif infl_u > 1.0 - sc["drupe"]:
            inflorescence(V, F, top, infl_az, d, irng, MAT_STALK, MAT_DRUPE)
    # A low frond's sagging tips (and the litter) rest on the ground rather than through it;
    # the engine sets the lowest vertex on z = 0, so one tip below would lift the whole palm.
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one palm: one template, placed once at the origin.
    The segments per blade are cut until the season with the most triangles fits FILL of
    ``budget``, so every season of one seed is the same palm."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    nseg = d["segments"]
    for _ in range(60):
        worst = max(len(palm(P, d, s, seed, name, nseg)[1]) for s in P["seasons"])
        if worst <= FILL * budget or nseg <= MIN_SEGMENTS:
            break
        nseg = max(MIN_SEGMENTS, min(nseg - 1, int(nseg * FILL * budget / worst)))
    if worst > FILL * budget:
        raise ValueError("%s s%d: %d triangles even at %d segments; raise the budget"
                         % (name, seed, worst, nseg))
    V, F = palm(P, d, season, seed, name, nseg)
    d["segments_used"] = nseg
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    rad = max(math.hypot(v[0], v[1]) for v in V)
    return {"params": d, "templates": {"palm": (V, F)}, "copies": [("palm", eye)],
            "tris": len(F), "radius_m": rad, "height_m": max(v[2] for v in V)}
