"""Fireweed (Chamaenerion angustifolium) for proclib: one clonal stand per variant, stem by stem.

A proclib preset names the entry here through ``"patch"``. It rides the patch path
(proclib_patch.py): the ``PROCLIB_BUILDER`` line below registers this module, so the patch path merges ``PATCHES`` and ``MATS`` and hands ``layout`` every entry
whose ``"builder"`` is ``"fireweed"``. The engine then bakes the stand as it bakes a tussock. The
curve and ribbon helpers are proclib_grass.py's, and the stem prism is proclib_reed.py's.

Why it is drawn and not an Infinigen factory. Infinigen has no tall unbranched forb with a
terminal raceme. Its small_plants are ferns, succulents and house plants, and its flowers
(FlowerFactory, FlowerPlantFactory) are a generic rosette and branching plant with no spike.
Fireweed is read from a distance by four things, and a scatter's budget can draw each of them.
It is a clone of upright, unbranched stems. Each stem has narrow leaves set all the way up it in
a spiral. In summer a magenta spike tops each stem, buds nodding at the tip, flowers open in the
middle and the long seed pods below. In autumn the leaves go scarlet and crimson and the split
pods spill white seed fluff. So the stand is drawn here, seeded, with every parameter a range
below.

Units are metres, z up, base on z = 0. Each entry's ranges are drawn once per variant:
  width_m     tile diameter: the patch of rhizome the stems come up from (tiles scatter edge to
              edge into a stand)
  stems       stem count in the tile
  height_m    tallest stem, raceme included; the stems at the tile's edge are shorter
  stem_d_m    stem thickness at the foot (tapering to ~40% at the tip)
  leaves      leaves per stem in full leaf (thinned with the raceme to fit the budget)
  leaf_m      leaf length at mid-stem; leaf_w_m its width at the widest
  raceme      share of the stem's height that is raceme (spike) in flower
  items       flowers, buds and pods on one raceme (thinned with the leaves)
  lean_deg    the whole stand leaning one way, degrees at the top
Season content (``seasons``), each share of a 0-1 order up the stem or along the raceme:
  dead        the share of leaves dead and brown (the lowest go first)
  kept        the share of leaves still on the stem (dead or alive)
  crimson     living leaves, from the bottom, that are crimson
  amber       living leaves, from the top, that are amber
  stalk       whether last year's stem is a dead grey-brown stalk (winter, spring)
  standing    the share of stalks still standing; broken the share of those snapped and hanging
  pod, flower the raceme's lower share in pod and the share in flower up to; buds above
              (summer). An autumn or winter raceme is all pods (pod 1.0).
  open        the share of pods, from the bottom, that have split into curled valves
  fluff       the share of split pods still holding their white seed fluff
  shoots      the share of stem sites with a new shoot (spring), shoot_h its height as a share
              of the stem's

What the parameters rest on (and proclib_refs/fireweed.json for the photos):
  - Chamaenerion angustifolium (L.) Scop. (Epilobium angustifolium L., Chamerion
    angustifolium): perennial herb with erect, usually unbranched stems 0.5-2.5 m. It spreads by
    rhizomes into dense clonal stands. The leaves are alternate and spirally set, narrowly
    lanceolate, 5-20 cm long, and sessile. The flowers are in a long terminal raceme that opens
    from the bottom up. Each has four magenta-pink petals 1-2 cm long on a long inferior ovary,
    and the buds nod at the tip. The capsule is long and slender, 4-10 cm, and splits into four
    valves that curl back. The seeds carry tufts of white silky hair, so a stand in seed looks
    smoked with white. The leaves turn red to purple in autumn (Myerscough 1980, Biological Flora
    of the British Isles: Epilobium angustifolium L., J. Ecol. 68: 1047-1074).
  - It is among the first plants on burnt and cleared ground. It comes from wind-blown seed and
    from rhizomes that survive under the burn. Dead stems stand through the winter (Pavek 1992,
    Chamerion angustifolium, Fire Effects Information System, USDA Forest Service).
  - Where it is meant to go: cut-over tracts in North American spruce forest, stump fields of
    grey spruce with fireweed and birch coming in, red-leaved in autumn. It is also the first
    green back on burnt ground after a catastrophe. Placement is the caller's, not this module's.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G     # noqa: E402  (stdlib only; never imports the patch module)
import proclib_reed as R      # noqa: E402  (stdlib only; prism and _at)

FILL = 0.95               # a tile aims at most this share of the budget

# Material names. The living stem names no proclib.FOLIAGE_WORDS word, so it is slot 0 and
# takes the season's "wood" colour (green-red in summer, red-brown in autumn). The living leaf
# holds "leaf", so it is slot 1 and takes the season's "foliage" colour (green, or scarlet in
# autumn). Each entry's ``accents`` move the faces whose name holds the word to d5a_slot1.<word>.
# No name holds two accent words, and none holds a drop word.
MAT_STEM, MAT_LEAF, MAT_CRIMSON, MAT_AMBER, MAT_DEAD = (
    "fireweed_stem", "fireweed_leaf", "fireweed_leaf_crimson", "fireweed_leaf_amber",
    "fireweed_leaf_dead")
MAT_STALK, MAT_PETAL, MAT_POD, MAT_HUSK, MAT_FLUFF = (
    "fireweed_stalk", "fireweed_petal", "fireweed_pod", "fireweed_husk", "fireweed_fluff")
MATS = (MAT_STEM, MAT_LEAF, MAT_CRIMSON, MAT_AMBER, MAT_DEAD, MAT_STALK, MAT_PETAL, MAT_POD,
        MAT_HUSK, MAT_FLUFF)
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos: mid-green summer leaves on
# green-red stems, magenta petals, purple-red buds and young pods; scarlet autumn leaves with
# crimson lower ones and amber tips, red-brown stems, the split pods still purple-red with white
# fluff; grey-brown winter stalks whose curled valves have bleached to straw; spring shoots dark
# green flushed red.
PATCHES = {
    "fireweed": {
        "builder": "fireweed",
        "width_m": (0.8, 1.1), "stems": (11, 16), "height_m": (1.1, 1.8),
        "stem_d_m": (0.006, 0.010), "leaves": (36, 48), "leaf_m": (0.10, 0.16),
        "leaf_w_m": (0.018, 0.028), "raceme": (0.22, 0.32), "items": (26, 36),
        "lean_deg": (1.0, 8.0),
        "colors": {
            "summer": {"wood": [0.13, 0.08, 0.05], "foliage": [0.06, 0.13, 0.035]},
            "autumn": {"wood": [0.15, 0.025, 0.02], "foliage": [0.40, 0.035, 0.02]},
            "winter": {"wood": [0.14, 0.08, 0.05], "foliage": [0.15, 0.07, 0.03]},
            "spring": {"wood": [0.12, 0.03, 0.035], "foliage": [0.07, 0.10, 0.03]},
        },
        "accents": {"crimson": [0.17, 0.012, 0.03], "amber": [0.48, 0.15, 0.02],
                    "dead": [0.15, 0.07, 0.03], "stalk": [0.22, 0.16, 0.10],
                    "petal": [0.55, 0.05, 0.30], "pod": [0.18, 0.025, 0.06],
                    "husk": [0.36, 0.28, 0.17], "fluff": [0.78, 0.76, 0.70]},
        "seasons": {
            "summer": {"dead": 0.08, "kept": 0.97, "crimson": 0.08, "amber": 0.0,
                       "stalk": False, "standing": 1.0, "broken": 0.0,
                       "pod": 0.35, "flower": 0.85, "open": 0.0, "fluff": 1.0,
                       "shoots": 0.0, "shoot_h": 0.0},
            "autumn": {"dead": 0.2, "kept": 0.85, "crimson": 0.35, "amber": 0.15,
                       "stalk": False, "standing": 1.0, "broken": 0.0,
                       "pod": 1.0, "flower": 1.0, "open": 0.8, "fluff": 0.9,
                       "shoots": 0.0, "shoot_h": 0.0},
            "winter": {"dead": 1.0, "kept": 0.06, "crimson": 0.0, "amber": 0.0,
                       "stalk": True, "standing": 1.0, "broken": 0.2,
                       "pod": 1.0, "flower": 1.0, "open": 1.0, "fluff": 0.12,
                       "shoots": 0.0, "shoot_h": 0.0},
            "spring": {"dead": 1.0, "kept": 0.0, "crimson": 0.1, "amber": 0.0,
                       "stalk": True, "standing": 0.6, "broken": 0.35,
                       "pod": 1.0, "flower": 1.0, "open": 1.0, "fluff": 0.0,
                       "shoots": 0.9, "shoot_h": 0.3},
        },
    },
}
RANGES = ("width_m", "stems", "height_m", "stem_d_m", "leaves", "leaf_m", "leaf_w_m", "raceme",
          "items", "lean_deg")
REQUIRED = RANGES + ("builder", "colors", "accents", "seasons")
SEASON_KEYS = ("dead", "kept", "crimson", "amber", "stalk", "standing", "broken", "pod",
               "flower", "open", "fluff", "shoots", "shoot_h")
LEAF_W = (0.3, 1.0, 0.6, 0.0)     # a lanceolate leaf's width along its midrib, base to tip
CROWD = 1.6                       # raceme internodes shorten to the tip: place = 1-(1-p)**CROWD


def draw(rng, P):
    out = {}
    for k in RANGES:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


def _off(p, u, s):
    return tuple(p[k] + u[k] * s for k in range(3))


def lance(V, F, pts, width, mat, roll=0.0):
    """A lanceolate leaf along ``pts`` (4 points): narrow at the base, widest a third of the way
    out, pointed at the tip, its width level across the midrib so the face shows from above and
    from the side. 5 triangles."""
    verts = []
    n = len(pts) - 1
    for i, p in enumerate(pts[:-1]):
        a = pts[i + 1]
        ax = G._norm(tuple(a[k] - p[k] for k in range(3)))
        u = G._cross(ax, (0.0, 0.0, 1.0))
        u = G._norm(u) if math.sqrt(sum(c * c for c in u)) > 1e-6 else (1.0, 0.0, 0.0)
        if roll:
            w = G._cross(ax, u)
            u = tuple(math.cos(roll) * u[k] + math.sin(roll) * w[k] for k in range(3))
        hw = 0.5 * width * LEAF_W[min(i, len(LEAF_W) - 1)]
        verts += [_off(p, u, -hw), _off(p, u, hw)]
    verts.append(pts[-1])
    tris = []
    for s in range(n - 1):
        a = 2 * s
        tris += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    a = 2 * (n - 1)
    tris.append((a, a + 1, 2 * n))
    G._add(V, F, verts, tris, mat)
    return 2 * n - 1


def flower(V, F, c, face, size, mat, turn):
    """Four petals round ``c``, the flower facing ``face``: each a kite from the centre, cupped
    a little forward. 8 triangles."""
    f = G._norm(face)
    u = G._norm(G._cross(f, (0.0, 0.0, 1.0)) if abs(f[2]) < 0.99 else (1.0, 0.0, 0.0))
    w = G._cross(f, u)
    for j in range(4):
        a = turn + j * math.pi / 2
        d = tuple(math.cos(a) * u[k] + math.sin(a) * w[k] for k in range(3))
        s = tuple(-math.sin(a) * u[k] + math.cos(a) * w[k] for k in range(3))
        mid = tuple(c[k] + d[k] * size * 0.62 + f[k] * size * 0.12 for k in range(3))
        tip = tuple(c[k] + d[k] * size + f[k] * size * 0.25 for k in range(3))
        G._add(V, F, [c, _off(mid, s, -0.4 * size), tip, _off(mid, s, 0.4 * size)],
               [(0, 1, 2), (0, 2, 3)], mat)
    return 8


def bud(V, F, base, d, length, mat):
    """A closed bud hanging from ``base`` along ``d``: a 3-sided spindle, thickest at a third of
    its length. 6 triangles."""
    ax = G._norm(d)
    u = G._norm(G._cross(ax, (0.0, 0.0, 1.0)) if abs(ax[2]) < 0.99 else (1.0, 0.0, 0.0))
    w = G._cross(ax, u)
    r = 0.22 * length
    mid = [tuple(base[k] + ax[k] * length * 0.35 + (math.cos(a) * u[k] + math.sin(a) * w[k]) * r
                 for k in range(3)) for a in (0.0, 2.09, 4.19)]
    G._add(V, F, mid + [tuple(base), _off(base, ax, length)],
           [(0, 1, 3), (1, 2, 3), (2, 0, 3), (1, 0, 4), (2, 1, 4), (0, 2, 4)], mat)
    return 6


def puff(V, F, c, size, mat, rng_vals):
    """A tuft of seed fluff: three diamonds crossed at ``c``, about ``size`` across, tilted by
    the three numbers in ``rng_vals``. 6 triangles."""
    t0, t1, t2 = rng_vals
    axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    for i in range(3):
        a = G._norm(tuple(axes[i][k] + (t0, t1, t2)[(i + k) % 3] * 0.6 for k in range(3)))
        b = G._norm(G._cross(a, axes[(i + 1) % 3]))
        h = 0.5 * size
        G._add(V, F, [_off(c, a, -h), _off(c, b, -0.55 * h), _off(c, a, h), _off(c, b, 0.55 * h)],
               [(0, 1, 2), (0, 2, 3)], mat)
    return 6


def leaves(V, F, rng, pts, top, n, length, width, sc, live):
    """``n`` leaves up the stem ``pts`` to the share ``top`` of it, spirally set, ascending and
    arching; longest at mid-stem, short near the foot and small where the raceme starts. A leaf's
    order is its place up the stem with some scatter: the lowest die first (``dead``), the
    lowest living ones are crimson and the highest amber. Every leaf draws the same numbers
    whatever the season, so the season only picks."""
    phase = rng.uniform(0, 2 * math.pi)
    for i in range(n):
        t = 0.04 + (top - 0.04) * (i + rng.uniform(0.2, 0.8)) / n
        u_ord, u_kept = rng.random(), rng.random()
        az = phase + i * 2.39996 + rng.uniform(-0.25, 0.25)
        rise = rng.uniform(25, 55)
        droop = rng.uniform(0.25, 0.55)
        roll = rng.uniform(-0.4, 0.4)
        size = rng.uniform(0.8, 1.15)
        if not live or u_kept >= sc["kept"]:
            continue
        s = (t - 0.04) / max(top - 0.04, 1e-6)
        L = length * size * (0.35 + 0.65 * math.sin(math.pi * min(1.0, 0.25 + 0.85 * s)))
        order = 0.75 * s + 0.25 * u_ord
        if order < sc["dead"]:
            mat, droop = MAT_DEAD, droop * 1.8
        elif order < sc["dead"] + sc["crimson"]:
            mat = MAT_CRIMSON
        elif order > 1.0 - sc["amber"]:
            mat = MAT_AMBER
        else:
            mat = MAT_LEAF
        base, _ = R._at(pts, t)
        lp = G.curve(base, az, math.radians(rise + 20 * s), L, droop, 3, lambda z: (0.0, 0.0))
        lance(V, F, lp, width * size * (0.75 + 0.25 * math.sin(math.pi * s)), mat, roll)


def raceme(V, F, rng, pts, t0, n, sc, stalk, scale):
    """``n`` flowers, buds and pods up the stem ``pts`` from the share ``t0`` to the tip, spirally
    set, oldest at the bottom. Below ``pod`` an item is a pod (purple-red, held close and
    ascending; the lowest ``open`` split into two curled valves with a tuft of fluff, and on
    last year's stalk every pod is split and bleached, ``MAT_HUSK``), up to
    ``flower`` an open flower on its ovary held out from the stem, and above that a nodding bud.
    The raceme's internodes shorten towards the tip (``CROWD``), so the pods stand apart at the
    bottom and the buds cluster at the apex. Every item draws the same numbers whatever the
    season."""
    phase = rng.uniform(0, 2 * math.pi)
    for i in range(n):
        p = (i + rng.uniform(0.15, 0.85)) / n                  # 0 at the bottom, 1 at the tip
        az = phase + i * 2.39996 + rng.uniform(-0.3, 0.3)
        pod_l = scale * rng.uniform(0.045, 0.075) * (1.0 - 0.35 * p)
        pod_up = math.radians(rng.uniform(50, 70))
        valve = rng.uniform(0.6, 1.0)
        tuft = rng.uniform(0.6, 1.1)
        tilt = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
        u_fluff = rng.random()
        petal = scale * rng.uniform(0.014, 0.02)
        turn = rng.uniform(0, math.pi / 2)
        bud_l = scale * rng.uniform(0.009, 0.014)
        base, d = R._at(pts, t0 + (1.0 - t0) * (1.0 - (1.0 - p) ** CROWD))
        if p < sc["pod"]:
            if p < sc["pod"] * sc["open"] or stalk:
                # split: two of the four valves curled out and down, fluff where they part;
                # purple-red while the stem lives, bleached straw on last year's stalk
                mat = MAT_HUSK if stalk else MAT_POD
                for side in (0.0, math.pi):
                    vp = G.curve(base, az + side * 0.35, pod_up, pod_l * valve, 1.4, 2,
                                 lambda z: (0.0, 0.0))
                    G.ribbon(V, F, vp, 0.004, mat, taper=0.6)
                if u_fluff < sc["fluff"]:
                    tip = G.curve(base, az, pod_up, pod_l * 0.55, 0.3, 1, lambda z: (0.0, 0.0))[-1]
                    puff(V, F, tip, scale * 0.05 * tuft, MAT_FLUFF, tilt)
            else:
                vp = G.curve(base, az, pod_up, pod_l, 0.1, 2, lambda z: (0.0, 0.0))
                G.ribbon(V, F, vp, 0.004, MAT_POD, taper=0.5)
        elif p < sc["flower"]:
            ov = G.curve(base, az, math.radians(25), pod_l * 0.4, 0.1, 1, lambda z: (0.0, 0.0))
            G.ribbon(V, F, ov, 0.004, MAT_POD, taper=0.3)
            face = G._norm((math.cos(az), math.sin(az), 0.35))
            flower(V, F, ov[-1], face, petal, MAT_PETAL, turn)
        else:                                                  # a nodding bud on its pedicel
            ped = G.curve(base, az, math.radians(20), bud_l * 0.6, 0.6, 1, lambda z: (0.0, 0.0))
            G.ribbon(V, F, ped, 0.003, MAT_POD, taper=0.3)
            hang = (math.cos(az) * 0.6, math.sin(az) * 0.6, -0.8)
            bud(V, F, ped[-1], hang, bud_l, MAT_POD)


def tile(P, d, season, seed, name, thin=1.0, feet=None):
    """(V, F) for one fireweed stand in one season. Every stem's place, height, leaves and raceme
    come from season-free generators, so one seed is one stand in every season; the season decides
    which leaves are dead, red or fallen, what the raceme carries, whether the stems are last
    year's stalks (standing, snapped or gone) and (spring) where the new shoots stand. ``feet``,
    a list, collects each stem's (foot, height, tilt)."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    H, Rad = d["height_m"], 0.5 * d["width_m"]
    lean = math.radians(d["lean_deg"])
    wind = geo.uniform(0, 2 * math.pi)

    def comb(z):
        s = math.tan(lean) * z * min(1.0, z / H)
        return (math.cos(wind) * s, math.sin(wind) * s)

    n_leaves = max(6, int(round(d["leaves"] * thin)))
    n_items = max(6, int(round(d["items"] * thin)))
    for i in range(d["stems"]):
        srng = random.Random(geo.random())                  # this stem, season-free
        r = Rad * math.sqrt(srng.random())
        a = srng.uniform(0, 2 * math.pi)
        out = r / Rad if Rad else 0.0
        h = H * (1.0 - 0.3 * out ** 2) * srng.uniform(0.72, 1.0)
        tilt = math.radians(srng.uniform(0.0, 5.0) + 7.0 * out * srng.random())
        az = a + srng.uniform(-0.5, 0.5)
        bend = srng.uniform(0.0, 0.06)
        rot = srng.uniform(0, 2 * math.pi)
        rac = d["raceme"] * srng.uniform(0.85, 1.15)
        stand_u, broke_u, shoot_u = srng.random(), srng.random(), srng.random()
        snap_at, snap_drop = srng.uniform(0.45, 0.75), srng.uniform(2.0, 2.8)
        snap_az = srng.uniform(-0.8, 0.8)
        lrng, rrng, shrng = (random.Random(srng.random()) for _ in range(3))
        sh_off = (srng.uniform(-0.05, 0.05), srng.uniform(-0.05, 0.05))
        sh_h = srng.uniform(0.7, 1.15)
        r0 = 0.5 * d["stem_d_m"] * srng.uniform(0.8, 1.15)
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        if feet is not None:
            feet.append((base, h, tilt))
        elev = math.pi / 2 - tilt
        stalk = sc["stalk"]
        if stalk and stand_u >= sc["standing"]:              # last year's stalk has fallen
            pts = None
        elif stalk and broke_u < sc["broken"]:
            lo = G.curve(base, az, elev, h * snap_at, bend, 3, comb)
            hi = G.curve(lo[-1], wind + snap_az, elev - snap_drop, h * (1 - snap_at), 0.15, 2,
                         lambda z: (0.0, 0.0))
            pts = lo + hi[1:]
        else:
            pts = G.curve(base, az, elev, h, bend, 5, comb)
        if pts is not None:
            R.prism(V, F, pts, r0, r0 * 0.4, MAT_STALK if stalk else MAT_STEM, rot)
            leaves(V, F, lrng, pts, 1.0 - rac, n_leaves, d["leaf_m"], d["leaf_w_m"], sc,
                   sc["kept"] > 0.0)
            raceme(V, F, rrng, pts, 1.0 - rac, n_items, sc, stalk, 1.0)
        if shoot_u < sc["shoots"]:                          # this spring's shoot from the rhizome
            sb = (base[0] + sh_off[0], base[1] + sh_off[1], 0.0)
            hs = h * sc["shoot_h"] * sh_h
            spts = G.curve(sb, az, math.pi / 2 - tilt * 0.5, hs, 0.03, 3, lambda z: (0.0, 0.0))
            R.prism(V, F, spts, r0 * 0.9, r0 * 0.35, MAT_STEM, rot)
            ssc = dict(sc, dead=0.0, kept=1.0, amber=0.0)
            leaves(V, F, shrng, spts, 1.0, max(6, int(n_leaves * 0.6)), d["leaf_m"] * 0.7,
                   d["leaf_w_m"] * 0.85, ssc, True)
    # a snapped stalk's hanging top and a drooping dead leaf come to rest on the ground
    return [(x, y, max(0.0, z)) for x, y, z in V], F


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one stand: one template, placed once at the origin.
    Leaves and raceme items are thinned together until the season with the most triangles fits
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
    return {"params": d, "templates": {"fireweed": (V, F)}, "copies": [("fireweed", eye)],
            "tris": len(F), "radius_m": 0.5 * d["width_m"], "height_m": d["height_m"]}
