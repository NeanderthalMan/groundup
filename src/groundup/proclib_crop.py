"""Farmed ground for proclib: four plot tiles, each a piece of field with its crop on it.

A proclib preset names an entry here through ``"patch"``. The module rides the patch path
(proclib_patch.py discovers it by the PROCLIB_BUILDER line), so the engine bakes a plot
exactly as it bakes a reedbed tile: one mesh, placed once, base on z = 0, centred, in metres.

    cereal_terrace   barley or emmer on a dry-stone terrace bench
    rice_paddy       a bunded rice bay on an earthen terrace step, with taro on the back bund
    nw_garden        a New World garden plot: beans on pole tripods, squash and gourd, chili,
                     a cotton row and papaya at the edge, on red soil
    spice_garden     pepper on poles between beds of ginger and turmeric, banana at the edge

Where each one grows is the caller's to place; the presets are built for these settings:
  - barley and emmer on terraces: a volcanic Atlantic island's flank, a Black Sea upland vale
    and the terraces below it, Giza's flood-plain fields and Gadir's hinterland;
  - rice in flooded terraces and paddy, taro, banana, and pepper on poles with ginger and
    turmeric in the spice gardens: a tropical Sundaland island. No chillies and no papaya
    there: both are New World plants;
  - beans, squash, chili and gourd, papaya and guava as orchard edging, a cotton plot or two:
    a Caribbean harbour's garden ground and terraces, New World crops only and no grain. The
    rule: no Old World crop in the Americas. Guava is left to the broadleaf preset (the
    site kit's ``guava`` kind already maps there); maize is not on the list, so the beans
    climb poles, not maize.
Each entry's ``crops`` and ``region`` say what it grows and where, and the selftest holds the
two biogeography rules against them.

Seasons. A scene bakes every preset in one season (``GROUNDUP_PROCLIB_SEASON``), so the season names
here are the calendar quarter of the scene's date, read as the state of the field at that site,
not the weather word: a late-autumn scene asks for ``autumn`` and gets every plot in its autumn
state. Autumn is stubble in the fields in the north and the end of the dry season in the tropics.
  - cereal: summer ripe and standing; **autumn stubble**, with straw litter, green weeds and a
    ploughed strip on some benches; winter the autumn-sown crop up in rows; spring green and
    growing (the Mediterranean round: sown in autumn, cut in early summer);
  - paddy (a site south of the equator, dry season roughly June to October): summer the
    dry-season crop ripe on low water; **autumn harvest**, the bay drained, part cut to stubble
    and the sheaves standing; winter the rains' transplanting, flooded with seedlings; spring
    tall and green under water;
  - New World garden: **autumn the end of the dry season**: squash vines
    withering round ripe gourds, bean vines dry with pods, chillies red, cotton bolls open;
    winter fallow mounds with dead vines and bare poles; spring young plants; summer growing.
    "End of the dry season" is a simplification for the whole tropics; at the Yucatán
    Channel's latitude (~22N) September to November is climatologically late in the wet season, so a
    harvest-time garden is the state that reads right either way;
  - spice garden: **autumn the dry season's end**: ginger and turmeric tops yellowing and dying
    back (that is when the rhizomes are dug), some beds already dug, pepper spikes turning red;
    winter the rains' flush, short new shoots and pepper in flower; spring and summer full leaf,
    green spikes.

One seed is one plot in every season: the bench, the walls, the beds, every plant's place and
its own numbers come from season-free generators, and the season picks what each place shows.
Every triangle-heavy population (stems, hills, clumps, leaves) thins together until the season
with the most triangles fits FILL of the budget, so the seasons of one seed stay one plot.

Units are metres, z up. Each entry's ranges are drawn once per variant:
  length_m, depth_m   the tile along the terrace (x) and across it (y)
  riser_m             the step's height at the front (y = -depth/2). The wall's foot is z = 0 and
                      the tread is at the riser's top; a riser under RISER_MIN is a flat plot
  plus each plot's own (row spacing, hill spacing, mound spacing, bed widths, plant heights).

Materials. ``crop_leaf`` (living leaves and vines) is foliage, slot 1, in the season's foliage
colour; ``plot_pole`` (poles, papaya and cotton stems) is slot 0, the wood colour; every other
material names one accent word and keeps that accent's colour in d5a_slot1.<word>. No name holds
two accent words or a drop word ("berry" and "fruit" drop a face, so a pepper berry is a spike).

What the shapes rest on (the photos the sheets set them beside are in
proclib_refs/<preset>.json):
  - Hulled barley and emmer stand 0.7-1.1 m at harvest; barley's ear nods on a bent neck with
    long awns, emmer's flattened ear stays upright; sown in rows 15-25 cm apart. Ancient terrace
    walls are dry stone, battered back, 0.5-1.5 m high on a slope of the Spine flank's kind.
  - Wet rice is transplanted in hills 20-30 cm apart, 5-15 tillers a hill, 0.8-1.2 m tall with
    a drooping golden panicle at harvest; bays are held by earth bunds 15-30 cm high. Taro
    stands on the bunds: heart-shaped leaves on 0.6-1 m petioles.
  - Climbing beans on pole tripods, squash runners 1-3 m with broad round leaves, chilli bushes
    0.4-0.8 m, tree cotton (Gossypium hirsutum/barbadense) 1-2 m with white open bolls, papaya
    2-4 m with a crown of long-petioled palmate leaves and fruit under it.
  - Black pepper (Piper nigrum) is a climber trained on poles or living trees to 3-4 m, its
    berries on pendant spikes 8-15 cm, green, then red as they ripen; ginger and turmeric are
    1 m clumps of leafy pseudostems whose tops yellow and die back when the rhizomes are ready.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G     # noqa: E402  (stdlib only; never imports the patch module)

PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line
BUILDERS = ("plot",)
FILL = 0.95              # a plot aims at most this share of the budget
RISER_MIN = 0.25         # a drawn riser lower than this is a flat plot: no wall, no step

MAT_STONE, MAT_SOIL, MAT_TILLED, MAT_WATER, MAT_POLE = (
    "plot_stone", "plot_soil", "plot_tilled", "plot_water", "plot_pole")
MAT_STRAW, MAT_EARS, MAT_LEAF, MAT_WITHERED = (
    "crop_straw", "crop_ears", "crop_leaf", "crop_withered_leaf")
MAT_GOURD, MAT_POD, MAT_CHILI, MAT_COTTON, MAT_PAPAYA, MAT_SPIKE = (
    "crop_gourd", "crop_pod", "crop_chili", "crop_cotton", "crop_papaya", "pepper_spike")
MATS = (MAT_STONE, MAT_SOIL, MAT_TILLED, MAT_WATER, MAT_POLE, MAT_STRAW, MAT_EARS, MAT_LEAF,
        MAT_WITHERED, MAT_GOURD, MAT_POD, MAT_CHILI, MAT_COTTON, MAT_PAPAYA, MAT_SPIKE)
UNACCENTED = (MAT_LEAF, MAT_POLE)   # the two slot materials; every other one is an accent

# Biogeography: no Old World crop in the Americas, no New World crop in Sundaland. A crop in an entry's
# ``crops`` must be allowed in its ``region``.
NEW_WORLD_ONLY = ("squash", "chili", "papaya", "guava", "cotton_nw", "maize")
OLD_WORLD_ONLY = ("barley", "emmer", "rice", "taro", "banana", "pepper", "ginger", "turmeric",
                  "coconut")
REGIONS = ("old_world_north", "sundaland", "americas")


def allowed(crop, region):
    if region == "americas":
        return crop not in OLD_WORLD_ONLY
    return crop not in NEW_WORLD_ONLY


_STONE = [0.24, 0.22, 0.19]     # grey-brown dry stone (a volcanic island's flank quarry is grey)
_STRAW = [0.50, 0.40, 0.21]
_WITHER = [0.30, 0.23, 0.11]

PATCHES = {
    "cereal_terrace": {
        "builder": "plot", "plot": "cereal", "region": "old_world_north",
        "crops": ("barley", "emmer"),
        "length_m": (5.0, 7.0), "depth_m": (2.6, 4.0), "riser_m": (0.6, 1.3),
        "batter": (0.08, 0.2), "row_m": (0.17, 0.24), "step_m": (0.07, 0.1),
        "stems": (3, 5), "height_m": (0.7, 1.0), "emmer": (0.0, 1.0),
        "tilled_share": (0.0, 0.5), "weeds": (0.02, 0.08),
        "colors": {   # foliage: living leaves (young crop, weeds); wood unused
            "summer": {"wood": [0.20, 0.15, 0.10], "foliage": [0.20, 0.22, 0.06]},
            "autumn": {"wood": [0.20, 0.15, 0.10], "foliage": [0.08, 0.15, 0.04]},
            "winter": {"wood": [0.20, 0.15, 0.10], "foliage": [0.07, 0.16, 0.04]},
            "spring": {"wood": [0.20, 0.15, 0.10], "foliage": [0.08, 0.20, 0.04]},
        },
        "accents": {"stone": _STONE, "soil": [0.16, 0.11, 0.07], "tilled": [0.09, 0.065, 0.045],
                    "straw": _STRAW, "ears": [0.46, 0.34, 0.15], "withered": _WITHER},
        "seasons": {"summer": {"stage": "ripe"}, "autumn": {"stage": "stubble"},
                    "winter": {"stage": "sown"}, "spring": {"stage": "green"}},
    },
    "rice_paddy": {
        "builder": "plot", "plot": "paddy", "region": "sundaland",
        "crops": ("rice", "taro"),
        "length_m": (4.0, 6.0), "depth_m": (3.0, 4.5), "riser_m": (0.35, 0.9),
        "slope_deg": (48.0, 65.0), "bund_h": (0.15, 0.25), "bund_w": (0.3, 0.45),
        "hill_m": (0.22, 0.3), "tillers": (6, 10), "height_m": (0.8, 1.05),
        "cut_share": (0.3, 0.8), "sheaves": (3, 8), "taro": (0, 4),
        "colors": {
            "summer": {"wood": [0.20, 0.15, 0.10], "foliage": [0.16, 0.18, 0.05]},
            "autumn": {"wood": [0.20, 0.15, 0.10], "foliage": [0.09, 0.15, 0.04]},
            "winter": {"wood": [0.20, 0.15, 0.10], "foliage": [0.09, 0.22, 0.05]},
            "spring": {"wood": [0.20, 0.15, 0.10], "foliage": [0.06, 0.18, 0.04]},
        },
        "accents": {"soil": [0.12, 0.09, 0.065], "water": [0.09, 0.12, 0.115],
                    "straw": [0.52, 0.42, 0.20], "ears": [0.55, 0.40, 0.13], "withered": _WITHER},
        "seasons": {"summer": {"stage": "ripe", "water": 0.015},
                    "autumn": {"stage": "harvest", "water": None},
                    "winter": {"stage": "planted", "water": 0.08},
                    "spring": {"stage": "green", "water": 0.06}},
    },
    "nw_garden": {
        "builder": "plot", "plot": "garden", "region": "americas",
        "crops": ("bean", "squash", "gourd", "chili", "cotton_nw", "papaya"),
        "length_m": (5.0, 7.0), "depth_m": (4.0, 5.5), "riser_m": (0.0, 0.9),
        "batter": (0.05, 0.15), "mound_m": (0.95, 1.25), "mound_h": (0.1, 0.18),
        "cotton": (0.0, 1.0), "papaya": (0, 2),
        "colors": {
            "summer": {"wood": [0.22, 0.17, 0.11], "foliage": [0.06, 0.16, 0.04]},
            "autumn": {"wood": [0.22, 0.17, 0.11], "foliage": [0.10, 0.15, 0.04]},
            "winter": {"wood": [0.22, 0.17, 0.11], "foliage": [0.10, 0.14, 0.05]},
            "spring": {"wood": [0.22, 0.17, 0.11], "foliage": [0.08, 0.20, 0.05]},
        },
        # Caribbean: pale coralline limestone and a skin of red soil
        "accents": {"stone": [0.48, 0.44, 0.34], "soil": [0.21, 0.08, 0.04],
                    "tilled": [0.15, 0.06, 0.03], "gourd": [0.55, 0.33, 0.07],
                    "pod": [0.40, 0.31, 0.17], "chili": [0.48, 0.04, 0.02],
                    "cotton": [0.82, 0.80, 0.76], "papaya": [0.50, 0.38, 0.05],
                    "withered": _WITHER},
        "seasons": {"summer": {"stage": "growing", "grow": 1.0, "wither": 0.05, "fruit": 0.4},
                    "autumn": {"stage": "harvest", "grow": 1.0, "wither": 0.55, "fruit": 1.0},
                    "winter": {"stage": "fallow", "grow": 0.6, "wither": 1.0, "fruit": 0.15},
                    "spring": {"stage": "young", "grow": 0.4, "wither": 0.0, "fruit": 0.0}},
    },
    "spice_garden": {
        "builder": "plot", "plot": "spice", "region": "sundaland",
        "crops": ("pepper", "ginger", "turmeric", "banana"),
        "length_m": (5.0, 7.0), "depth_m": (4.0, 5.5), "riser_m": (0.0, 0.8),
        "slope_deg": (50.0, 65.0), "bed_w": (0.9, 1.2), "path_w": (0.35, 0.5),
        "bed_h": (0.1, 0.18), "pole_m": (1.8, 2.4), "pole_h": (2.8, 3.8),
        "clump_m": (0.3, 0.4), "turmeric": (0.0, 1.0), "banana": (0, 2),
        "colors": {
            "summer": {"wood": [0.20, 0.15, 0.10], "foliage": [0.05, 0.15, 0.035]},
            "autumn": {"wood": [0.20, 0.15, 0.10], "foliage": [0.08, 0.14, 0.035]},
            "winter": {"wood": [0.20, 0.15, 0.10], "foliage": [0.07, 0.19, 0.04]},
            "spring": {"wood": [0.20, 0.15, 0.10], "foliage": [0.05, 0.16, 0.035]},
        },
        "accents": {"soil": [0.17, 0.10, 0.06], "tilled": [0.11, 0.065, 0.04],
                    "spike": [0.45, 0.05, 0.03], "withered": _WITHER},
        "seasons": {"summer": {"stage": "lush", "grow": 1.0, "wither": 0.1, "dug": 0.0,
                               "red": 0.1, "spikes": 1.0},
                    "autumn": {"stage": "dieback", "grow": 0.9, "wither": 0.65, "dug": 0.35,
                               "red": 0.55, "spikes": 1.0},
                    "winter": {"stage": "flush", "grow": 0.45, "wither": 0.0, "dug": 0.0,
                               "red": 0.0, "spikes": 0.5},
                    "spring": {"stage": "lush", "grow": 0.85, "wither": 0.05, "dug": 0.0,
                               "red": 0.0, "spikes": 0.8}},
    },
}
COMMON = ("length_m", "depth_m", "riser_m")
REQUIRED = COMMON + ("builder", "plot", "region", "crops", "colors", "accents", "seasons")
STAGES = {"cereal": ("ripe", "stubble", "sown", "green"),
          "paddy": ("ripe", "harvest", "planted", "green"),
          "garden": ("growing", "harvest", "fallow", "young"),
          "spice": ("lush", "dieback", "flush")}


def draw(rng, P):
    out = {}
    for k in sorted(P):
        v = P[k]
        if isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], (int, float)):
            out[k] = rng.randint(*v) if isinstance(v[0], int) else rng.uniform(*v)
    return out


# ── primitives (pure: V a list of (x, y, z), F of (i, j, k, material)) ─────────────────────
_add = G._add


def quad(V, F, a, b, c, d, mat):
    _add(V, F, [a, b, c, d], [(0, 1, 2), (0, 2, 3)], mat)


def slab(V, F, x0, x1, y0, y1, step, zfn, matfn):
    """A grid surface over [x0, x1] x [y0, y1] at about ``step``; ``matfn(x, y)`` picks each
    cell's material from its centre."""
    nx = max(1, int(round((x1 - x0) / step)))
    ny = max(1, int(round((y1 - y0) / step)))
    b = len(V)
    for j in range(ny + 1):
        y = y0 + (y1 - y0) * j / ny
        for i in range(nx + 1):
            x = x0 + (x1 - x0) * i / nx
            V.append((x, y, zfn(x, y)))
    for j in range(ny):
        for i in range(nx):
            a = b + j * (nx + 1) + i
            c = a + nx + 1
            m = matfn(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny)
            F.append((a, a + 1, c + 1, m))
            F.append((a, c + 1, c, m))


def tube(V, F, pts, r0, r1, mat, sides=3):
    """A ``sides``-sided tube along ``pts``, open at both ends: a pole, a stem, a trunk."""
    n = len(pts) - 1
    verts = []
    for i, p in enumerate(pts):
        q = pts[min(i + 1, n)] if i < n else p
        o = pts[i - 1] if i == n else p
        ax = G._norm(tuple(q[k] - o[k] for k in range(3)))
        u = G._cross(ax, (0.0, 0.0, 1.0)) if abs(ax[2]) < 0.99 else (1.0, 0.0, 0.0)
        u = G._norm(u)
        w = G._cross(ax, u)
        r = r0 + (r1 - r0) * i / n
        for j in range(sides):
            a = 2.0 * math.pi * j / sides
            verts.append(tuple(p[k] + r * (math.cos(a) * u[k] + math.sin(a) * w[k]) for k in range(3)))
    tris = []
    for i in range(n):
        for j in range(sides):
            a, b = sides * i + j, sides * i + (j + 1) % sides
            tris += [(a, b, b + sides), (a, b + sides, a + sides)]
    _add(V, F, verts, tris, mat)


def blob(V, F, c, rx, rz, mat, n=5):
    """A low-poly ellipsoid (4n triangles): a gourd, a boll, a papaya."""
    x, y, z = c
    b = len(V)
    V.append((x, y, z + rz))
    for ring, (s, h) in enumerate(((0.8, 0.55), (0.8, -0.55))):
        for i in range(n):
            a = 2 * math.pi * (i + 0.5 * ring) / n
            V.append((x + math.cos(a) * rx * s, y + math.sin(a) * rx * s, z + h * rz))
    V.append((x, y, z - rz))
    top, r0, r1, bot = b, b + 1, b + 1 + n, b + 1 + 2 * n
    for i in range(n):
        j = (i + 1) % n
        F.append((top, r0 + i, r0 + j, mat))
        F.append((r0 + i, r1 + i, r0 + j, mat))
        F.append((r0 + j, r1 + i, r1 + j, mat))
        F.append((bot, r1 + j, r1 + i, mat))


def fan(V, F, c, az, tilt, r, mat, n=6, notch=0.25):
    """A round leaf (n triangles): a fan about ``c`` in a plane facing up, its forward axis at
    azimuth ``az`` tipped ``tilt`` radians from level; a notch at the petiole (heart, palmate)."""
    u = (math.cos(az) * math.cos(tilt), math.sin(az) * math.cos(tilt), math.sin(tilt))
    w = (-math.sin(az), math.cos(az), 0.0)
    b = len(V)
    V.append(c)
    for i in range(n + 1):
        th = -math.pi + notch + (2 * math.pi - 2 * notch) * i / n
        rr = r * (0.75 + 0.25 * math.cos(th) ** 2)
        V.append(tuple(c[k] + rr * (math.cos(th) * u[k] + math.sin(th) * w[k]) for k in range(3)))
    F.extend((b, b + 1 + i, b + 2 + i, mat) for i in range(n))


def blade(V, F, base, az, elev, length, droop, nseg, width, mat, taper=1.0, roll=0.0):
    """A leaf, culm or vine: G.curve then G.ribbon (2 nseg - 1 triangles)."""
    pts = G.curve(base, az, elev, length, droop, nseg, lambda z: (0.0, 0.0))
    G.ribbon(V, F, pts, width, mat, taper=taper, roll=roll)
    return pts


def waves(rng, n, k0, k1):
    return [(rng.uniform(k0, k1), rng.uniform(k0, k1), rng.uniform(0, 6.3), rng.uniform(0, 6.3))
            for _ in range(n)]


def noise(W, x, y):
    return sum(math.sin(kx * x + px) * math.cos(ky * y + py) for kx, ky, px, py in W) / len(W)


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


# ── the step: a dry-stone wall or an earth bank at the front, soil skirts at the sides ─────
def stone_wall(V, F, rng, x0, x1, y, h, batter, mat):
    """Coursed dry stone from z = 0 to ``h`` along y, leaning back ``batter`` (run per rise).
    Each stone is a front face standing slightly proud and a top face, over a backing plane
    that shows in the joints."""
    def yf(z):
        return y + batter * z
    quad(V, F, (x0, yf(0) + 0.03, 0.0), (x1, yf(0) + 0.03, 0.0),
         (x1, yf(h) + 0.03, h), (x0, yf(h) + 0.03, h), mat)
    z = 0.0
    while z < h - 1e-6:
        ch = rng.uniform(0.16, 0.28)
        if h - z - ch < 0.1:
            ch = h - z
        x = x0 - rng.uniform(0.0, 0.25)
        while x < x1:
            bl = rng.uniform(0.25, 0.5)
            out = rng.uniform(0.0, 0.04)
            xa, xb = max(x, x0) + 0.012, min(x + bl, x1) - 0.012
            za, zb = z + 0.012, z + ch - (0.012 if z + ch < h - 1e-6 else 0.0)
            if xb - xa > 0.05:
                fa, fb = yf(za) - out, yf(zb) - out
                back = yf(zb) + 0.1
                quad(V, F, (xa, fa, za), (xb, fa, za), (xb, fb, zb), (xa, fb, zb), mat)
                quad(V, F, (xa, fb, zb), (xb, fb, zb), (xb, back, zb), (xa, back, zb), mat)
            x += bl
        z += ch


def earth_bank(V, F, x0, x1, y, h, run, W, tufts, rng, wither, thin):
    """A sloped earth riser from (y, 0) to (y + run, h), lumpy, with grass tufts on it."""
    def zf(xx, yy):
        t = (yy - y) / run
        return max(0.0, min(h, h * t + 0.04 * noise(W, xx, yy) * math.sin(math.pi * t)))
    slab(V, F, x0, x1, y, y + run, 0.25, zf, lambda xx, yy: MAT_SOIL)
    if not tufts:
        return
    n = int((x1 - x0) / 0.18 * thin)
    for i in range(n):
        x = x0 + (x1 - x0) * (i + rng.uniform(0.1, 0.9)) / n
        t = rng.uniform(0.15, 0.9)
        u = rng.random()
        base = (x, y + run * t, h * t)
        mat = MAT_WITHERED if u < wither else MAT_LEAF
        for k in range(3):
            blade(V, F, base, rng.uniform(0, 6.3), rng.uniform(0.9, 1.3), rng.uniform(0.1, 0.22),
                  0.4, 2, 0.008, mat)


def skirts(V, F, x0, x1, y0, y1, yt, h, mat):
    """Soil faces closing the step's two ends: foot from y0 to y1 at z = 0, tread from yt."""
    for x in (x0, x1):
        _add(V, F, [(x, y0, 0.0), (x, y1, 0.0), (x, y1, h), (x, yt, h)],
             [(0, 1, 2), (0, 2, 3)], mat)


def step(V, F, rng, d, P, kind, season_sc, thin, earth_tufts_wither=0.3):
    """The front of a plot: (R, y_tread_front). ``kind`` "stone" or "earth"; a riser under
    RISER_MIN (only a garden or spice plot draws one) is flat ground."""
    L, D, R = d["length_m"], d["depth_m"], d["riser_m"]
    x0, x1, yfront, yback = -L / 2, L / 2, -D / 2, D / 2
    if R < RISER_MIN:
        return 0.0, yfront
    if kind == "stone":
        stone_wall(V, F, rng, x0, x1, yfront, R, d["batter"], MAT_STONE)
        yt = yfront + d["batter"] * R + 0.1
    else:
        run = R / math.tan(math.radians(d["slope_deg"]))
        W = waves(rng, 3, 2.0, 6.0)
        earth_bank(V, F, x0, x1, yfront, R, run, W, True, rng, earth_tufts_wither, thin)
        yt = yfront + run
    skirts(V, F, x0, x1, yfront, yback, yt, R, MAT_SOIL)
    return R, yt


# ── cereal: barley or emmer on a dry-stone bench ───────────────────────────────────────────
def cereal_site(V, F, prng, base, d, stage, emmer, tilled, nstems):
    weed_u, litter_u = prng.random(), prng.random()
    if stage == "stubble":
        if tilled:
            return
        if weed_u < d["weeds"]:
            for k in range(5):
                blade(V, F, base, prng.uniform(0, 6.3), prng.uniform(0.15, 0.5),
                      prng.uniform(0.05, 0.11), 0.3, 1, 0.02, MAT_LEAF)
        if litter_u < 0.12:
            blade(V, F, (base[0], base[1], base[2] + 0.005), prng.uniform(0, 6.3), 0.02,
                  prng.uniform(0.15, 0.35), 0.0, 1, 0.012, MAT_STRAW, taper=0.3)
    az0 = prng.uniform(0, 2 * math.pi)
    H = d["height_m"]
    for k in range(nstems):
        a = az0 + 2 * math.pi * k / nstems + prng.uniform(-0.5, 0.5)
        tilt = math.radians(prng.uniform(2, 10))
        h = H * prng.uniform(0.8, 1.05)
        b = (base[0] + prng.uniform(-0.015, 0.015), base[1] + prng.uniform(-0.015, 0.015), base[2])
        stub, ear_l, awn = prng.uniform(0.08, 0.22), prng.uniform(0.06, 0.1), prng.uniform(0.06, 0.12)
        leaf_az, nod = prng.uniform(0, 6.3), prng.uniform(0.7, 1.1)
        if stage == "sown":
            if k < 2:
                blade(V, F, b, a, math.pi / 2 - 4 * tilt, h * 0.15, 0.3, 1, 0.005, MAT_LEAF)
        elif stage == "green":
            blade(V, F, b, a, math.pi / 2 - tilt, h * 0.55, 0.05, 2, 0.006, MAT_LEAF)
            blade(V, F, (b[0], b[1], b[2] + h * 0.15), leaf_az, 0.9, 0.22, 0.6, 2, 0.012, MAT_LEAF)
        elif stage == "ripe":
            pts = blade(V, F, b, a, math.pi / 2 - tilt, h, 0.05, 3, 0.005, MAT_STRAW, taper=0.4)
            tip, prev = pts[-1], pts[-2]
            az_t = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
            el_t = math.asin(max(-1.0, min(1.0, G._norm(tuple(tip[i] - prev[i] for i in range(3)))[2])))
            ear = blade(V, F, tip, az_t, el_t, ear_l, 0.1 if emmer else nod, 2, 0.013, MAT_EARS,
                        taper=0.5)
            e_tip, e_prev = ear[-1], ear[-2]
            ea = math.atan2(e_tip[1] - e_prev[1], e_tip[0] - e_prev[0])
            ee = math.asin(max(-1.0, min(1.0, G._norm(tuple(e_tip[i] - e_prev[i] for i in range(3)))[2])))
            blade(V, F, e_tip, ea, ee, awn * (0.6 if emmer else 1.2), 0.1, 1, 0.004, MAT_EARS)
            blade(V, F, (b[0], b[1], b[2] + h * 0.3), leaf_az, 0.4, 0.2, 0.8, 2, 0.01, MAT_WITHERED)
        elif stage == "stubble":
            blade(V, F, b, a, math.pi / 2 - tilt * 1.5, stub, 0.0, 1, 0.006, MAT_STRAW, taper=0.2)


def cereal(V, F, P, d, sc, seed, name, thin, feet):
    geo = random.Random("%s/step/%d" % (name, seed))
    R, yt = step(V, F, geo, d, P, "stone", sc, thin)
    L, D = d["length_m"], d["depth_m"]
    W = waves(geo, 3, 1.0, 4.0)
    row = d["row_m"]
    stage = sc["stage"]
    tilled_from = D / 2 - d["tilled_share"] * (D / 2 - yt)

    def is_tilled(y):
        return stage == "sown" or (stage == "stubble" and y > tilled_from)

    def zf(x, y):
        return R + 0.02 * noise(W, x, y) + 0.012 * math.sin(2 * math.pi * y / row)

    slab(V, F, -L / 2, L / 2, yt, D / 2, 0.12, zf,
         lambda x, y: MAT_TILLED if is_tilled(y) else MAT_SOIL)
    sites = random.Random("%s/sites/%d" % (name, seed))
    stepx = d["step_m"] / thin
    nstems = max(2, int(round(d["stems"] * min(1.0, thin * 1.5))))
    y = yt + 0.12
    while y < D / 2 - 0.05:
        x = -L / 2 + sites.uniform(0.0, stepx)
        while x < L / 2 - 0.02:
            px, py = x + sites.uniform(-0.02, 0.02), y + sites.uniform(-0.03, 0.03)
            prng = random.Random(sites.random())
            base = (px, py, zf(px, py))
            feet.append(base)
            cereal_site(V, F, prng, base, d, stage, d["emmer"] >= 0.5, is_tilled(py), nstems)
            x += stepx * sites.uniform(0.8, 1.2)
        y += row


# ── paddy: a bunded rice bay on an earth step ──────────────────────────────────────────────
def rice_hill(V, F, prng, base, d, stage, cut, ntill):
    H = d["height_m"]
    az0 = prng.uniform(0, 2 * math.pi)
    for k in range(ntill):
        a = az0 + 2 * math.pi * k / ntill + prng.uniform(-0.4, 0.4)
        tilt = math.radians(prng.uniform(4, 18))
        h = H * prng.uniform(0.8, 1.05)
        leaf_az = a + prng.uniform(-0.8, 0.8)
        stub, pan = prng.uniform(0.15, 0.25), prng.uniform(0.17, 0.24)
        if stage == "planted":
            if k < 4:
                blade(V, F, base, a, math.pi / 2 - 2 * tilt, prng.uniform(0.2, 0.3), 0.35, 2,
                      0.006, MAT_LEAF)
            continue
        if stage == "harvest" and cut:
            blade(V, F, base, a, math.pi / 2 - tilt, stub, 0.0, 1, 0.007, MAT_STRAW, taper=0.2)
            continue
        ripe = stage in ("ripe", "harvest")
        pts = blade(V, F, base, a, math.pi / 2 - tilt, h * 0.9, 0.12, 3, 0.008,
                    MAT_STRAW if ripe else MAT_LEAF, taper=0.5)
        blade(V, F, (base[0], base[1], base[2] + h * 0.25), leaf_az, 1.0, h * 0.45, 0.7, 2, 0.011,
              MAT_WITHERED if ripe else MAT_LEAF)
        if ripe:
            tip = pts[-1]
            blade(V, F, tip, a, 0.6, pan, 1.6, 3, 0.022, MAT_EARS, taper=0.7)


def sheaf(V, F, prng, base, h):
    """A rice sheaf stood up to dry: straws drawn in to a tie, panicles drooping from the top."""
    top = (base[0], base[1], base[2] + h)
    n = 8
    for i in range(n):
        a = 2 * math.pi * i / n + prng.uniform(-0.2, 0.2)
        foot = (base[0] + math.cos(a) * 0.09, base[1] + math.sin(a) * 0.09, base[2])
        G.ribbon(V, F, [foot, (top[0] + math.cos(a) * 0.02, top[1] + math.sin(a) * 0.02, top[2])],
                 0.03, MAT_STRAW, taper=0.4)
    for i in range(6):
        blade(V, F, top, 2 * math.pi * i / 6 + prng.uniform(-0.3, 0.3), 0.7, 0.2, 1.7, 3, 0.03,
              MAT_EARS, taper=0.6)


def taro(V, F, prng, base, wither):
    for k in range(prng.randint(4, 6)):
        a = prng.uniform(0, 2 * math.pi)
        u = prng.random()
        pts = blade(V, F, base, a, prng.uniform(1.0, 1.35), prng.uniform(0.55, 0.9), 0.25, 2,
                    0.02, MAT_LEAF)
        fan(V, F, pts[-1], a, -prng.uniform(0.4, 0.9), prng.uniform(0.18, 0.28),
            MAT_WITHERED if u < wither else MAT_LEAF, n=6, notch=0.45)


def paddy(V, F, P, d, sc, seed, name, thin, feet):
    geo = random.Random("%s/step/%d" % (name, seed))
    R, yt = step(V, F, geo, d, P, "earth", sc, thin)
    L, D = d["length_m"], d["depth_m"]
    bh, bw = d["bund_h"], d["bund_w"]
    W = waves(geo, 3, 1.5, 5.0)
    x0, x1, y0, y1 = -L / 2, L / 2, yt, D / 2

    def zf(x, y):
        # the bund is a ridge a bund-width wide: up from the tile's edge, down into the bay,
        # so the edge meets the bank's top (or the next tile's bund) at the tread's own level
        e = min(x - x0, x1 - x, y - y0, y1 - y)
        ridge = max(0.0, math.sin(math.pi * e / bw)) ** 0.6 if e < bw else 0.0
        return R + bh * ridge + 0.02 * noise(W, x, y)

    slab(V, F, x0, x1, y0, y1, 0.15, zf, lambda x, y: MAT_SOIL)
    if sc["water"] is not None:
        zw = R + sc["water"]
        slab(V, F, x0 + bw * 0.6, x1 - bw * 0.6, y0 + bw * 0.6, y1 - bw * 0.6, 0.6,
             lambda x, y: zw, lambda x, y: MAT_WATER)
    sites = random.Random("%s/sites/%d" % (name, seed))
    sp = d["hill_m"] / math.sqrt(thin)
    ntill = max(3, int(round(d["tillers"] * min(1.0, thin * 1.5))))
    cut_y = y1 - bw - d["cut_share"] * (y1 - y0 - 2 * bw)
    stage = sc["stage"]
    y = y0 + bw + sp * 0.5
    while y < y1 - bw:
        x = x0 + bw + sp * 0.5
        while x < x1 - bw:
            px, py = x + sites.uniform(-0.03, 0.03), y + sites.uniform(-0.03, 0.03)
            prng = random.Random(sites.random())
            base = (px, py, R)
            feet.append(base)
            rice_hill(V, F, prng, base, d, stage, py > cut_y, ntill)
            x += sp
        y += sp
    srng = random.Random("%s/sheaves/%d" % (name, seed))
    for i in range(d["sheaves"]):
        px = srng.uniform(x0 + bw + 0.2, x1 - bw - 0.2)
        py = srng.uniform(cut_y + 0.1, y1 - bw - 0.1) if cut_y < y1 - bw - 0.2 else None
        h = srng.uniform(0.45, 0.6)
        prng = random.Random(srng.random())
        if stage == "harvest" and py is not None:
            sheaf(V, F, prng, (px, py, R), h)
    trng = random.Random("%s/taro/%d" % (name, seed))
    for i in range(d["taro"]):
        px = x0 + (x1 - x0) * (i + trng.uniform(0.2, 0.8)) / max(1, d["taro"])
        py = y1 - bw * 0.5
        prng = random.Random(trng.random())
        base = (px, py, zf(px, py))
        feet.append(base)
        taro(V, F, prng, base, {"harvest": 0.35, "ripe": 0.2}.get(stage, 0.05))


# ── New World garden: mounds of beans, squash, gourd and chili; cotton; papaya ────────────
def squash(V, F, prng, base, gz, sc, gourd, box):
    """``box`` (half length, half depth): the runners stay on the tile, turning along its edge."""
    grow, wither, fruit = sc["grow"], sc["wither"], sc["fruit"]
    fallow = sc["stage"] == "fallow"
    for r in range(prng.randint(3, 5)):
        a = prng.uniform(0, 2 * math.pi)
        Lr = prng.uniform(1.0, 1.8) * (0.6 if fallow else grow)
        n = 6
        pts = []
        wob = prng.uniform(-0.4, 0.4)
        for i in range(n + 1):
            t = i / n
            aa = a + wob * t
            x, y = base[0] + math.cos(aa) * Lr * t, base[1] + math.sin(aa) * Lr * t
            x, y = max(-box[0], min(box[0], x)), max(-box[1], min(box[1], y))
            pts.append((x, y, gz(x, y) + 0.02))
        G.ribbon(V, F, pts, 0.016, MAT_WITHERED if fallow else MAT_LEAF, taper=0.6)
        for i in range(1, n + 1):
            p = pts[i]
            u, hgt, r_l, tl = prng.random(), prng.uniform(0.12, 0.3), prng.uniform(0.12, 0.18), prng.uniform(-0.3, 0.3)
            if fallow:
                continue
            c = (p[0], p[1], p[2] + hgt * grow)
            fan(V, F, c, prng.uniform(0, 6.3), tl, r_l * (0.5 + 0.5 * grow),
                MAT_WITHERED if u < wither else MAT_LEAF, n=6, notch=0.3)
        for i in range(2):
            u, t, rr = prng.random(), prng.uniform(0.3, 1.0), prng.uniform(0.09, 0.16)
            if u < fruit * 0.6:
                p = pts[int(t * n)]
                if gourd:            # a bottle gourd: a body and a neck
                    blob(V, F, (p[0], p[1], p[2] + rr * 0.7), rr * 0.9, rr * 0.75, MAT_GOURD)
                    blob(V, F, (p[0] + rr * 0.9 * math.cos(a), p[1] + rr * 0.9 * math.sin(a),
                                p[2] + rr * 0.55), rr * 0.5, rr * 0.45, MAT_GOURD)
                else:
                    blob(V, F, (p[0], p[1], p[2] + rr * 0.65), rr, rr * 0.7, MAT_GOURD)


def beans(V, F, prng, base, sc, thin):
    grow, wither, fruit = sc["grow"], sc["wither"], sc["fruit"]
    h = prng.uniform(1.8, 2.2)
    a0 = prng.uniform(0, 2 * math.pi)
    apex = (base[0], base[1], base[2] + h)
    for k in range(3):
        a = a0 + 2 * math.pi * k / 3
        foot = (base[0] + math.cos(a) * 0.32, base[1] + math.sin(a) * 0.32, base[2] - 0.02)
        tube(V, F, [foot, apex], 0.016, 0.012, MAT_POLE)
        nl = max(4, int(14 * thin))
        for i in range(nl):
            t = 0.05 + 0.85 * (i + prng.uniform(0, 1)) / nl
            u, az, pod_u = prng.random(), prng.uniform(0, 6.3), prng.random()
            if t > grow + 0.05:
                continue
            p = tuple(foot[j] + (apex[j] - foot[j]) * t for j in range(3))
            if sc["stage"] == "fallow" and u > 0.25:
                continue
            blade(V, F, p, az, prng.uniform(-0.2, 0.4), 0.11, 0.3, 2, 0.075,
                  MAT_WITHERED if u < wither else MAT_LEAF)
            if pod_u < fruit * 0.7:
                blade(V, F, p, az, -1.3, prng.uniform(0.1, 0.15), 0.0, 2, 0.014,
                      MAT_POD if sc["stage"] in ("harvest", "fallow") else MAT_LEAF, taper=0.5)


def chili(V, F, prng, base, sc):
    grow, wither, fruit = sc["grow"], sc["wither"], sc["fruit"]
    fallow = sc["stage"] == "fallow"
    for k in range(prng.randint(5, 7)):
        a = prng.uniform(0, 2 * math.pi)
        pts = blade(V, F, base, a, prng.uniform(1.0, 1.4), prng.uniform(0.35, 0.6) * grow, 0.15,
                    2, 0.008, MAT_LEAF)
        for i in range(4):
            u, t, fu = prng.random(), prng.uniform(0.3, 1.0), prng.random()
            p = pts[1] if t < 0.65 else pts[2]
            if not fallow or u < 0.3:
                blade(V, F, p, prng.uniform(0, 6.3), prng.uniform(-0.2, 0.3), 0.07 * grow, 0.2, 1,
                      0.028, MAT_WITHERED if (fallow or u < wither * 0.5) else MAT_LEAF)
            if fu < fruit * 0.5:
                blade(V, F, p, prng.uniform(0, 6.3), -1.2, 0.055, 0.0, 2, 0.014,
                      MAT_CHILI if sc["stage"] in ("harvest", "fallow") else MAT_LEAF, taper=0.6)


def cotton(V, F, prng, base, sc):
    grow, wither, fruit = sc["grow"], sc["wither"], sc["fruit"]
    for k in range(prng.randint(4, 6)):
        a = prng.uniform(0, 2 * math.pi)
        pts = blade(V, F, base, a, prng.uniform(1.15, 1.45), prng.uniform(1.0, 1.4) * grow, 0.1, 3,
                    0.014, MAT_POLE, taper=0.6)
        for i in range(6):
            u, t, fu = prng.random(), prng.uniform(0.25, 1.0), prng.random()
            j = min(3, int(t * 3) + 1)
            p = pts[j]
            if sc["stage"] != "fallow":
                fan(V, F, (p[0], p[1], p[2] + 0.02), prng.uniform(0, 6.3), prng.uniform(-0.3, 0.3),
                    0.06, MAT_WITHERED if u < wither else MAT_LEAF, n=5, notch=0.4)
            if fu < fruit * 0.8:
                open_ = sc["stage"] in ("harvest", "fallow")
                blob(V, F, (p[0], p[1], p[2] + 0.03), 0.035 if open_ else 0.022,
                     0.03 if open_ else 0.025, MAT_COTTON if open_ else MAT_LEAF, n=4)


def papaya(V, F, prng, base, sc):
    grow, wither, fruit = sc["grow"], sc["wither"], sc["fruit"]
    h = prng.uniform(2.0, 3.5) * (0.5 + 0.5 * grow)
    lean = prng.uniform(0, 0.12)
    la = prng.uniform(0, 6.3)
    top = (base[0] + math.cos(la) * lean * h, base[1] + math.sin(la) * lean * h, base[2] + h)
    tube(V, F, [base, tuple(base[k] + (top[k] - base[k]) * 0.5 for k in range(3)), top],
         0.09, 0.05, MAT_POLE, sides=4)
    n = prng.randint(10, 14)
    for i in range(n):
        a = 2.39996 * i + prng.uniform(-0.2, 0.2)
        low = i / float(n)                   # the first drawn are the lowest, oldest leaves
        u = prng.random()
        dead = u < wither * 0.4 + (0.3 if low < 0.2 else 0.0)
        pts = blade(V, F, top, a, 0.9 - 1.3 * (1 - low) * 0.6, prng.uniform(0.6, 0.9), 0.35, 2,
                    0.02, MAT_WITHERED if dead else MAT_LEAF)
        fan(V, F, pts[-1], a, -0.3, prng.uniform(0.25, 0.35),
            MAT_WITHERED if dead else MAT_LEAF, n=7, notch=0.5)
    nf = int(prng.randint(4, 10) * max(fruit, 0.4 if grow > 0.5 else 0.0))
    for i in range(nf):
        a = prng.uniform(0, 6.3)
        blob(V, F, (top[0] + math.cos(a) * 0.09, top[1] + math.sin(a) * 0.09,
                    top[2] - prng.uniform(0.1, 0.35)), 0.06, 0.1, MAT_PAPAYA)


def garden(V, F, P, d, sc, seed, name, thin, feet):
    geo = random.Random("%s/step/%d" % (name, seed))
    R, yt = step(V, F, geo, d, P, "stone", sc, thin)
    L, D = d["length_m"], d["depth_m"]
    W = waves(geo, 3, 1.5, 5.0)
    sites = random.Random("%s/sites/%d" % (name, seed))
    sp = d["mound_m"]
    has_cotton = d["cotton"] >= 0.4
    y_end = D / 2 - (0.9 if has_cotton else 0.35)
    mounds = []
    y = yt + 0.45
    while y < y_end:
        x = -L / 2 + 0.45 + sites.uniform(0, 0.2)
        while x < L / 2 - 0.4:
            mounds.append((x + sites.uniform(-0.1, 0.1), y + sites.uniform(-0.1, 0.1),
                           sites.random(), sites.random()))
            x += sp
        y += sp
    mh = d["mound_h"]
    fallow = sc["stage"] == "fallow"

    def gz(x, y):
        z = R + 0.015 * noise(W, x, y)
        for mx, my, _p, _s in mounds:
            q = ((x - mx) ** 2 + (y - my) ** 2) / 0.36 ** 2
            if q < 1.0:
                z = max(z, R + mh * (1 - q) ** 1.5)
        return z

    slab(V, F, -L / 2, L / 2, yt, D / 2, 0.11, gz,
         lambda x, y: MAT_TILLED if fallow else MAT_SOIL)
    for mx, my, pick, s in mounds:
        prng = random.Random(s)
        base = (mx, my, gz(mx, my))
        feet.append(base)
        box = (L / 2 - 0.1, D / 2 - 0.1)
        if pick < 0.3:
            squash(V, F, prng, base, gz, sc, False, box)
        elif pick < 0.45:
            squash(V, F, prng, base, gz, sc, True, box)
        elif pick < 0.75:
            beans(V, F, prng, base, sc, thin)
        else:
            chili(V, F, prng, base, sc)
    if has_cotton:
        x = -L / 2 + 0.4
        while x < L / 2 - 0.3:
            px, py = x + sites.uniform(-0.08, 0.08), D / 2 - 0.45 + sites.uniform(-0.06, 0.06)
            prng = random.Random(sites.random())
            base = (px, py, gz(px, py))
            feet.append(base)
            cotton(V, F, prng, base, sc)
            x += 0.7
    prng = random.Random("%s/papaya/%d" % (name, seed))
    for i in range(d["papaya"]):
        side = -1 if i == 0 else 1
        px, py = side * (L / 2 - 0.35), D / 2 - prng.uniform(0.25, 0.6)
        r2 = random.Random(prng.random())
        base = (px, py, gz(px, py))
        feet.append(base)
        papaya(V, F, r2, base, sc)


# ── spice garden: pepper on poles, ginger and turmeric beds, banana ───────────────────────
def pepper(V, F, prng, base, d, sc, thin):
    h = d["pole_h"] * prng.uniform(0.9, 1.05)
    top = (base[0] + prng.uniform(-0.08, 0.08), base[1] + prng.uniform(-0.08, 0.08), base[2] + h)
    tube(V, F, [base, top], 0.05, 0.035, MAT_POLE, sides=4)
    vine_top = 0.95 if sc["stage"] != "flush" else 0.9
    rad = prng.uniform(0.2, 0.3)             # the trained vine is a leafy column ~0.5 m across
    nl = max(24, int(150 * thin))
    for i in range(nl):
        t = 0.04 + vine_top * (i + prng.uniform(0, 1)) / nl
        a = prng.uniform(0, 2 * math.pi)
        u, su, ru = prng.random(), prng.random(), prng.random()
        r = rad * (1.0 - 0.4 * t) * prng.uniform(0.3, 1.0)
        p = tuple(base[k] + (top[k] - base[k]) * t for k in range(3))
        p = (p[0] + math.cos(a) * r, p[1] + math.sin(a) * r, p[2])
        blade(V, F, p, a, prng.uniform(-0.4, 0.3), prng.uniform(0.14, 0.2), 0.3, 2, 0.12,
              MAT_WITHERED if u < sc["wither"] * 0.15 else MAT_LEAF)
        if su < 0.45 * sc["spikes"]:
            blade(V, F, p, a, -1.45, prng.uniform(0.08, 0.12) * (0.6 if sc["stage"] == "flush" else 1.0),
                  0.0, 2, 0.013, MAT_SPIKE if ru < sc["red"] else MAT_LEAF, taper=0.4)


def rhizome_clump(V, F, prng, base, sc, turmeric, dug):
    if dug:
        return
    grow, wither = sc["grow"], sc["wither"]
    lodge = prng.uniform(0.0, 0.5) * wither
    for k in range(prng.randint(4, 7)):
        a = prng.uniform(0, 2 * math.pi)
        u = prng.random()
        dead = u < wither
        mat = MAT_WITHERED if dead else MAT_LEAF
        h = prng.uniform(0.6, 1.0) * grow
        el = math.pi / 2 - math.radians(prng.uniform(3, 15)) - lodge
        if turmeric:
            for i in range(prng.randint(3, 5)):
                blade(V, F, base, a + prng.uniform(-0.5, 0.5), el - 0.3, h * prng.uniform(0.6, 0.9),
                      0.45 + lodge, 3, 0.09, mat, taper=0.9)
            continue
        pts = blade(V, F, base, a, el, h, 0.08 + lodge, 3, 0.014, mat, taper=0.4)
        for i in range(prng.randint(5, 8)):
            t = 0.25 + 0.7 * i / 8.0
            p = pts[min(3, int(t * 3) + 1)]
            side = a + (math.pi / 2 if i % 2 else -math.pi / 2)
            blade(V, F, p, side, 0.3, h * 0.25, 0.4, 2, 0.028, mat, taper=0.9)


def banana(V, F, prng, base, sc):
    h = prng.uniform(2.0, 3.0) * (0.5 + 0.5 * sc["grow"])
    top = (base[0], base[1], base[2] + h)
    tube(V, F, [base, top], 0.12, 0.08, MAT_LEAF, sides=5)
    n = prng.randint(6, 9)
    for i in range(n):
        a = 2.39996 * i + prng.uniform(-0.3, 0.3)
        old = i < 2
        u = prng.random()
        dead = old or u < sc["wither"] * 0.4
        blade(V, F, top, a, -1.0 if old else prng.uniform(0.5, 1.2), prng.uniform(1.5, 2.2),
              1.2 if old else 0.6, 4, 0.42, MAT_WITHERED if dead else MAT_LEAF, taper=0.3,
              roll=prng.uniform(-0.3, 0.3))


def spice(V, F, P, d, sc, seed, name, thin, feet):
    geo = random.Random("%s/step/%d" % (name, seed))
    R, yt = step(V, F, geo, d, P, "earth", sc, thin)
    L, D = d["length_m"], d["depth_m"]
    W = waves(geo, 3, 1.5, 5.0)
    period = d["bed_w"] + d["path_w"]
    y0 = yt + 0.1

    def bed_of(y):
        k = int((y - y0) // period)
        f = (y - y0) - k * period
        return k, f

    def gz(x, y):
        k, f = bed_of(y)
        e = min(f, d["bed_w"] - f) if f < d["bed_w"] else -1.0
        lift = d["bed_h"] * smooth(e / 0.15) if e > 0 else 0.0
        return R + lift + 0.015 * noise(W, x, y)

    nbeds = max(1, int((D / 2 - y0) // period) + (1 if (D / 2 - y0) % period > d["bed_w"] * 0.8 else 0))
    drng = random.Random("%s/dug/%d" % (name, seed))
    bed_dig = [drng.random() for _ in range(nbeds)]

    def is_dug(y):
        k, _f = bed_of(y)
        return k < nbeds and bed_dig[k] < sc["dug"]

    slab(V, F, -L / 2, L / 2, yt, D / 2, 0.1, gz,
         lambda x, y: MAT_TILLED if is_dug(y) else MAT_SOIL)
    sites = random.Random("%s/sites/%d" % (name, seed))
    sp = d["clump_m"] / math.sqrt(thin)
    for k in range(nbeds):
        yc = y0 + k * period + d["bed_w"] / 2
        if yc > D / 2 - 0.2:
            break
        if k % 2 == 0:                        # a pepper bed: one row of poles down its middle
            x = -L / 2 + 0.5 + sites.uniform(0, 0.3)
            while x < L / 2 - 0.4:
                px, py = x, yc + sites.uniform(-0.08, 0.08)
                prng = random.Random(sites.random())
                base = (px, py, gz(px, py))
                feet.append(base)
                pepper(V, F, prng, base, d, sc, thin)
                x += d["pole_m"] * sites.uniform(0.9, 1.1)
            continue
        turmeric = sites.random() < d["turmeric"]
        yy = yc - d["bed_w"] / 2 + 0.15
        while yy < yc + d["bed_w"] / 2 - 0.1:
            x = -L / 2 + 0.2 + sites.uniform(0, sp * 0.5)
            while x < L / 2 - 0.15:
                px, py = x + sites.uniform(-0.04, 0.04), yy + sites.uniform(-0.04, 0.04)
                prng = random.Random(sites.random())
                base = (px, py, gz(px, py))
                feet.append(base)
                rhizome_clump(V, F, prng, base, sc, turmeric, is_dug(py))
                x += sp
            yy += sp
    brng = random.Random("%s/banana/%d" % (name, seed))
    for i in range(d["banana"]):
        px = (-1 if i == 0 else 1) * (L / 2 - brng.uniform(0.3, 0.6))
        py = D / 2 - brng.uniform(0.3, 0.6)
        prng = random.Random(brng.random())
        base = (px, py, gz(px, py))
        feet.append(base)
        banana(V, F, prng, base, sc)


PLOTS = {"cereal": cereal, "paddy": paddy, "garden": garden, "spice": spice}


def plot(name, season, seed, thin=1.0, feet=None):
    """(V, F, params) for one plot in one season; ``feet``, a list, collects every plant's place."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    V, F = [], []
    PLOTS[P["plot"]](V, F, P, d, P["seasons"][season], seed, name, thin,
                     feet if feet is not None else [])
    return [(x, y, max(0.0, z)) for x, y, z in V], F, d


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one plot: one template, placed once at the origin.
    The plants thin together until the season with the most triangles fits FILL of ``budget``,
    so every season of one seed is the same plot."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    thin = 1.0
    for _ in range(40):
        worst = max(len(plot(name, s, seed, thin)[1]) for s in P["seasons"])
        if worst <= FILL * budget:
            break
        thin *= max(0.5, min(0.97, FILL * budget / worst))
    V, F, d = plot(name, season, seed, thin)
    d["thin"] = round(thin, 4)
    d["crop"] = ("emmer" if d.get("emmer", 0) >= 0.5 else "barley") if P["plot"] == "cereal" else None
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return {"params": d, "templates": {"plot": (V, F)}, "copies": [("plot", eye)],
            "tris": len(F), "radius_m": 0.5 * math.hypot(d["length_m"], d["depth_m"]),
            "height_m": max(v[2] for v in V)}
