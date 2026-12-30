"""Seagrass meadow, kelp forest and rockweed for proclib: one tile per variant.

Four proclib presets (rockweed has one a tide) name the entries here through ``"patch"``. They ride the patch path that
proclib_patch.py opened: that module merges ``PATCHES`` below into its own and
hands ``layout`` to this one for any entry whose ``"builder"`` is ``"seagrass"`` or ``"kelp"``,
so the engine bakes them exactly as it bakes a tussock or a reedbed. The prism is
proclib_reed.py's; the vector helpers are proclib_grass.py's.

Why not Infinigen's KelpMonocotFactory and SeaweedFactory. They were the obvious starting
point. KelpMonocotFactory is a single giant-kelp frond (Macrocystis: a long stipe with a
pneumatocyst and a small blade at every node). That is the Pacific kelp of the "kelp highway",
not the kelp of North Atlantic shores (Laminaria and Saccharina: one stipe, one big
blade). SeaweedFactory is a coral-like branched lump. Neither is a seagrass, and Infinigen's
monocots realise tens of thousands of triangles for one plant (the reed and tussock presets'
finding, .22). So the stands are drawn here, seeded, with every parameter a range
below. Both stand in water: nothing droops under its own weight. Leaves and blades are buoyant
and stream down-current, which ``stream`` draws: a blade leaves its base on its launch direction
and turns towards the current's, by ``current`` of the way at the tip.

Units are metres, z up, base on z = 0 (the sea floor). Each entry's ranges are drawn once per
variant.

``seagrass_meadow`` (builder "seagrass"), the Caribbean turtle-grass meadow:
  width_m     tile diameter; tiles scatter edge to edge into a meadow
  shoots      short shoots in the tile (thinned to fit the budget)
  leaves      leaves per turtle-grass shoot, fanned in one plane (distichous)
  leaf_m      turtle-grass leaf length; leaf_w_m its width
  manatee     share of shoots that are manatee grass (Syringodium): two or three thin round
              leaves, longer than the turtle grass's
  current     how far the leaves turn down-current by the tip (0 upright, 1 laid over)
  epiphyte    share of each older leaf, from the tip, crusted brown with epiphytes and lime
  gaps        how patchy the meadow is: the share of the tile under its sand-patch noise
  drift       share of shoots with a dead leaf lying on the sand beside them
Evergreen: the Caribbean meadow keeps its leaves all year, so the preset takes no season and
``seasons`` holds only "summer", the one the engine asks for.

``kelp_forest`` (builder "kelp"), the North Atlantic kelp stand of the Gulf of Maine, Doggerland
and cold volcanic coasts:
  width_m     tile diameter
  plants      adult plants in the tile
  digitate    share of adults that are forest kelp (Laminaria hyperborea / digitata: a stiff
              stipe and a hand of strap fingers); the rest are sugar kelp (Saccharina
              latissima: a short stipe and one long blade with ruffled edges)
  stipe_m     forest-kelp stipe length (sugar kelp's is a fifth of it)
  blade_m     forest-kelp blade length, palm and fingers; sugar kelp's is 1.5x
  blade_w_m   sugar-kelp blade width (the forest-kelp palm is 1.4x it)
  fingers     fingers on a forest-kelp blade
  juveniles   small sugar-kelp sporophytes in the understorey
  current     how far the blades turn down-current
Season content (``seasons``): ``grow`` the blade's length as a share of its full length,
``erode`` how much of the tip has worn away, ``fouled`` the share of plants whose outer blade is
crusted pale with lace bryozoan, ``torn`` the share stripped by storms to a stub, ``collar``
whether last year's blade still sits on the tip of the new one (the spring "May cast"), and
``epi`` the share of red-algal epiphyte tufts on the forest-kelp stipes.

``rockweed_low`` and ``rockweed_high`` (builder "weed"), the intertidal wrack of a
glaciated granite cove's shore (Gulf of Maine), one stand in its two tides. Both presets carry the same ranges and the same
seed key (``family``), so a seed is the same stand of plants at the same feet in both; only the
way the fronds lie differs. At low tide (``tide`` "low") the fronds hang limp off the rock and
lie out along it in a wet mat; at high tide ("high") the bladders float them upright and the
tips sway. Each plant is a disc holdfast, a short stalk and 3-5 fronds that fork in two again
and again (dichotomous), 3-4 forks deep. Two forms share the stand:
  width_m     tile diameter
  plants      plants in the tile (thinned to fit the budget, the same ones whatever it asks)
  fronds      fronds to a plant
  frond_m     bladder-wrack frond length (Fucus vesiculosus: a strap with paired bladders and
              swollen forked tips); knotted wrack (Ascophyllum nodosum) fronds are 1.6x
  knotted     share of plants that are knotted wrack: broader, one large bladder in a line
  strap_m     strap width of the bladder wrack (knotted wrack's is 1.25x)
  forks       dichotomous forks a frond makes
  fork_deg    the angle each fork opens by
  fertile     share of branch tips that are swollen, warty receptacles
  bladders    share of the places a bladder could sit that carries one
  bladder_m   bladder radius
No season: the wrack is the same all year at this scale. ``tide`` is in the entry, not a range.

What the parameters rest on (photos in proclib_refs/<preset>.json):
  - Thalassia testudinum Banks & Sol. ex K.D.Koenig: strap leaves 10-60 cm (usually 15-35) by
    4-12 mm with a rounded tip, 2-5 to a short shoot in two ranks; meadows of hundreds of shoots
    a square metre on sand in 1-10 m of water; older leaves carry an epiphyte and carbonate
    crust from the tip down. Syringodium filiforme Kütz.: terete leaves 1-2 mm thick, to 50 cm,
    2-3 a shoot, mixed through the turtle grass. (Phillips & Meñez 1988, Seagrasses,
    Smithsonian Contrib. Mar. Sci. 34; van Tussenbroek 1995, Mar. Biol. 122: 33-40.)
  - Laminaria hyperborea (Gunnerus) Foslie: stiff rough stipe 1-3 m that stands upright and
    carries red-algal epiphytes; digitate blade to 1.5 m. The new blade grows between Jan and
    June beneath the old one, which stays on its tip as a collar until it is shed in spring (the
    "May cast"). L. digitata: a flexible smooth stipe that bends with the swell. Saccharina
    latissima (L.) C.E.Lane et al.: short stipe, one undivided blade 1-3 m by 10-30 cm with
    undulate margins; the blades erode from the tip and are fouled by Membranipora membranacea
    in late summer and autumn, and winter storms strip them. (Kain 1979, A view of the genus
    Laminaria, Oceanogr. Mar. Biol. Ann. Rev. 17: 101-161; Lüning 1990, Seaweeds; Saunders &
    Metaxas 2008, Mar. Ecol. Prog. Ser. 362: 129-142.)
  - Fucus vesiculosus L.: fronds 15-100 cm (usually 30-60), 1-2.5 cm wide, flat with a distinct
    midrib, forking in two repeatedly; air bladders in pairs, one each side of the midrib;
    forked, swollen, warty receptacles at the tips. Ascophyllum nodosum (L.) Le Jol.: no
    midrib, fronds to 1-2 m, single egg-shaped bladders in a line along the frond. Both hold on
    by a small disc holdfast and stand in the mid shore, out of the water at low tide, where
    they lie limp and flat over the rock under their own mat; the bladders float them upright
    when the tide covers them. (Lüning 1990, Seaweeds; Baardseth 1970, A synopsis of biological
    data on knotted wrack, FAO Fish. Synopsis; Hurd et al. 2014, Seaweed Ecology and
    Physiology, 2nd ed.)
  - Where they are meant to go: seagrass in Caribbean lagoons, off the Yucatán and in tropical
    reef-island bays (seagrass meadow, manatee and turtle pasture); kelp below the tide line in
    the Gulf of Maine, on the Doggerland shore, on cold volcanic coasts and around Atlantic
    islands; rockweed with the kelp on the Gulf of Maine shore. Placement is the caller's, not
    this module's. A burn leaves them untouched, so no preset has a state.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G     # noqa: E402  (stdlib only; never imports the patch module)
import proclib_reed as REED   # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a tile aims at most this share of the budget
UP = (0.0, 0.0, 1.0)

# Material names. proclib.FOLIAGE_WORDS puts "grass" and "leaf" in slot 1, so the seagrass
# leaves and the kelp blades take the preset's foliage colour; a name with no foliage word (the
# kelp's stipe and haptera) is slot 0 and takes ``wood``. Each entry's ``accents`` move the faces
# whose name holds the word to d5a_slot1.<word>. No name holds two accent words; none holds a drop
# word, and the haptera are not called "holdfast", which holds "old".
SG_LEAF, SG_TIP, SG_ROUND, SG_DRIFT = ("seagrass_leaf", "seagrass_tip", "seagrass_round",
                                       "seagrass_drift")
KP_STIPE, KP_HAPTERA, KP_LEAF, KP_OLD, KP_FOULED, KP_EPI = (
    "kelp_stipe", "kelp_haptera", "kelp_leaf", "kelp_old_leaf", "kelp_fouled_leaf",
    "kelp_epiphyte_leaf")
SG_MATS = (SG_LEAF, SG_TIP, SG_ROUND, SG_DRIFT)
KP_MATS = (KP_STIPE, KP_HAPTERA, KP_LEAF, KP_OLD, KP_FOULED, KP_EPI)
RW_LEAF, RW_TIP, RW_BLADDER, RW_DISC = ("rockweed_leaf", "rockweed_tip_leaf",
                                        "rockweed_bladder_leaf", "rockweed_disc")
RW_MATS = (RW_LEAF, RW_TIP, RW_BLADDER, RW_DISC)
MATS = SG_MATS + KP_MATS + RW_MATS
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos (seen through clear shallow
# water, not lit by it: the scene adds the water). Turtle grass a bright yellow-green, its
# tips pale grey-buff with epiphyte and lime crust, manatee grass a shade bluer; kelp a golden
# olive-brown, the fresh spring blade lighter, last year's collar and the stipes darker,
# lace-bryozoan crust a pale grey.
PATCHES = {
    "seagrass_meadow": {
        "builder": "seagrass",
        "width_m": (0.9, 1.2), "shoots": (440, 600), "leaves": (2, 4), "leaf_m": (0.14, 0.32),
        "leaf_w_m": (0.007, 0.012), "manatee": (0.0, 0.35), "current": (0.15, 0.75),
        "epiphyte": (0.12, 0.3), "gaps": (0.0, 0.35), "drift": (0.02, 0.08),
        "colors": {"summer": {"wood": [0.10, 0.08, 0.05], "foliage": [0.07, 0.20, 0.035]}},
        "accents": {"tip": [0.22, 0.24, 0.14], "round": [0.045, 0.15, 0.05],
                    "drift": [0.16, 0.12, 0.06]},
        "seasons": {"summer": {}},
    },
    "kelp_forest": {
        "builder": "kelp",
        "width_m": (1.3, 1.8), "plants": (5, 8), "digitate": (0.4, 0.8), "stipe_m": (0.7, 1.5),
        "blade_m": (0.8, 1.3), "blade_w_m": (0.16, 0.28), "fingers": (6, 10),
        "juveniles": (3, 7), "current": (0.35, 0.85),
        "colors": {
            "summer": {"wood": [0.07, 0.05, 0.025], "foliage": [0.13, 0.085, 0.022]},
            "autumn": {"wood": [0.07, 0.05, 0.025], "foliage": [0.11, 0.075, 0.022]},
            "winter": {"wood": [0.07, 0.05, 0.025], "foliage": [0.095, 0.065, 0.02]},
            "spring": {"wood": [0.07, 0.05, 0.025], "foliage": [0.19, 0.13, 0.03]},
        },
        "accents": {"old": [0.06, 0.045, 0.02], "fouled": [0.34, 0.32, 0.26],
                    "epiphyte": [0.17, 0.03, 0.035]},
        "seasons": {
            "summer": {"grow": 1.0, "erode": 0.0, "fouled": 0.1, "torn": 0.0, "collar": False,
                       "epi": 0.9},
            "autumn": {"grow": 1.0, "erode": 0.15, "fouled": 0.6, "torn": 0.1, "collar": False,
                       "epi": 1.0},
            "winter": {"grow": 0.8, "erode": 0.3, "fouled": 0.25, "torn": 0.35,
                       "collar": False, "epi": 0.5},
            "spring": {"grow": 0.75, "erode": 0.0, "fouled": 0.0, "torn": 0.0, "collar": True,
                       "epi": 0.4},
        },
    },
    "rockweed_low": {
        "builder": "weed", "tide": "low", "family": "rockweed",
        "width_m": (0.7, 1.0), "plants": (10, 12), "fronds": (3, 4), "frond_m": (0.28, 0.5),
        "knotted": (0.0, 0.5), "strap_m": (0.010, 0.016), "forks": (4, 4), "fork_deg": (28, 50),
        "fertile": (0.3, 0.8), "bladders": (0.4, 0.9), "bladder_m": (0.006, 0.010),
        "colors": {"summer": {"wood": [0.05, 0.04, 0.025], "foliage": [0.075, 0.062, 0.018]}},
        "accents": {"tip": [0.17, 0.13, 0.025], "bladder": [0.11, 0.095, 0.03]},
        "seasons": {"summer": {}},
    },
    "rockweed_high": {
        "builder": "weed", "tide": "high", "family": "rockweed",
        "width_m": (0.7, 1.0), "plants": (10, 12), "fronds": (3, 4), "frond_m": (0.28, 0.5),
        "knotted": (0.0, 0.5), "strap_m": (0.010, 0.016), "forks": (4, 4), "fork_deg": (28, 50),
        "fertile": (0.3, 0.8), "bladders": (0.4, 0.9), "bladder_m": (0.006, 0.010),
        "colors": {"summer": {"wood": [0.05, 0.04, 0.025], "foliage": [0.105, 0.09, 0.022]}},
        "accents": {"tip": [0.22, 0.17, 0.03], "bladder": [0.15, 0.13, 0.04]},
        "seasons": {"summer": {}},
    },
}
SG_RANGES = ("width_m", "shoots", "leaves", "leaf_m", "leaf_w_m", "manatee", "current",
             "epiphyte", "gaps", "drift")
KP_RANGES = ("width_m", "plants", "digitate", "stipe_m", "blade_m", "blade_w_m", "fingers",
             "juveniles", "current")
RW_RANGES = ("width_m", "plants", "fronds", "frond_m", "knotted", "strap_m", "forks",
             "fork_deg", "fertile", "bladders", "bladder_m")
RANGES = {"seagrass": SG_RANGES, "kelp": KP_RANGES, "weed": RW_RANGES}
REQUIRED = ("builder", "colors", "accents", "seasons")
BUILDERS = ("seagrass", "kelp", "weed")


def draw(rng, P):
    out = {}
    for k in RANGES[P["builder"]]:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


# ── geometry (pure) ────────────────────────────────────────────────────────────────────────
def _dir(az, el):
    return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))


def stream(base, az, el, length, nseg, cur_az, bend, lift=0.15, flap=0.0, phase=0.0):
    """Points along a buoyant blade: it leaves ``base`` towards (az, el) and turns towards the
    current (``cur_az``, ``lift`` radians above level) by ``bend`` of the way at the tip; ``flap``
    waves it up and down along its length. Never below z = 0.002."""
    d0, dc = _dir(az, el), _dir(cur_az, lift)
    seg = length / nseg
    x, y, z = base
    pts = [base]
    for i in range(1, nseg + 1):
        t = (i - 0.5) / nseg
        w = min(1.0, bend * t ** 0.8)
        d = G._norm(tuple(d0[k] + (dc[k] - d0[k]) * w for k in range(3)))
        dz = flap * math.sin(phase + 2.0 * math.pi * 1.3 * t) * t
        x += seg * d[0]
        y += seg * d[1]
        z += seg * (d[2] + dz)
        z = max(0.002, z)
        pts.append((x, y, z))
    return pts


def _lateral(ax, roll):
    u = G._cross(ax, UP)
    if math.sqrt(sum(c * c for c in u)) < 1e-6:
        u = (1.0, 0.0, 0.0)
    u = G._norm(u)
    if roll:
        w = G._cross(ax, u)
        u = tuple(math.cos(roll) * u[k] + math.sin(roll) * w[k] for k in range(3))
    return u


def strip(V, F, pts, widths, mats, roll=0.0, ruffle=0.0, phase=0.0):
    """A blade along ``pts``: ``widths[i]`` across at point i, ``mats[s]`` on segment s. With
    ``ruffle`` 0 it is two vertices a row (2 triangles a segment); with a ruffle, three (edge,
    midrib, edge; 4 triangles a segment) and the edges wave out of the blade's plane by up to
    ``ruffle`` metres, out of phase with each other: sugar kelp's undulate margin."""
    n = len(pts) - 1
    rows = []
    for i, p in enumerate(pts):
        a, b = (pts[i], pts[i + 1]) if i < n else (pts[i - 1], pts[i])
        ax = G._norm(tuple(b[k] - a[k] for k in range(3)))
        u = _lateral(ax, roll)
        nv = G._cross(ax, u)
        hw = 0.5 * widths[i]
        if ruffle:
            o1 = ruffle * math.sin(phase + 1.1 * i) * (1 if 0 < i else 0)
            o2 = ruffle * math.sin(phase + 1.3 + 1.1 * i) * (1 if 0 < i else 0)
            rows.append([tuple(p[k] - u[k] * hw + nv[k] * o1 for k in range(3)), p,
                         tuple(p[k] + u[k] * hw + nv[k] * o2 for k in range(3))])
        else:
            rows.append([tuple(p[k] - u[k] * hw for k in range(3)),
                         tuple(p[k] + u[k] * hw for k in range(3))])
    m = len(rows[0])
    for s in range(n):
        verts = rows[s] + rows[s + 1]
        verts = [(x, y, max(0.0, z)) for x, y, z in verts]
        tris = []
        for j in range(m - 1):
            tris += [(j, j + 1, m + j + 1), (j, m + j + 1, m + j)]
        G._add(V, F, verts, tris, mats[s])


# ── seagrass ───────────────────────────────────────────────────────────────────────────────
NSEG_SG = 5               # segments a seagrass leaf


def _gap_noise(waves, x, y):
    return sum(math.sin(kx * x + px) * math.cos(ky * y + py)
               for kx, ky, px, py in waves) / len(waves)


def meadow(P, d, season, seed, name, thin=1.0, sites=None):
    """(V, F) for one seagrass tile. Every shoot's place and leaves come from season-free
    generators. ``thin`` keeps that share of the shoots, the same ones whatever the budget asks
    (each shoot draws a keep number); ``sites``, a list, collects each kept shoot's foot."""
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    R = 0.5 * d["width_m"]
    cur = geo.uniform(0, 2 * math.pi)
    waves = [(geo.uniform(4, 9), geo.uniform(4, 9), geo.uniform(0, 6.3), geo.uniform(0, 6.3))
             for _ in range(3)]
    cut = 1.0 - 2.0 * d["gaps"]                      # noise above this is a sand patch
    for i in range(d["shoots"]):
        srng = random.Random(geo.random())           # this shoot, season-free
        r = R * math.sqrt(srng.random())
        a = srng.uniform(0, 2 * math.pi)
        x, y = math.cos(a) * r, math.sin(a) * r
        keep_u, kind_u, drift_u = srng.random(), srng.random(), srng.random()
        fan = srng.uniform(0, math.pi)               # the shoot's plane
        lrng = random.Random(srng.random())
        if keep_u >= thin or _gap_noise(waves, x, y) > cut:
            continue
        if sites is not None:
            sites.append((x, y))
        manatee = kind_u < d["manatee"]
        n = lrng.randint(2, 3) if manatee else d["leaves"]
        for j in range(n):
            # the youngest leaf is in the middle of the fan and the shortest; the outer, older
            # leaves are longest and carry the crust
            side = (j - (n - 1) / 2.0)
            age = abs(side) / max(0.5, (n - 1) / 2.0)
            az = fan + (0.0 if side >= 0 else math.pi)
            el = math.radians(90 - lrng.uniform(4, 14) * (0.5 + abs(side)))
            L = (d["leaf_m"] * (1.25 if manatee else 1.0) * lrng.uniform(0.75, 1.15)
                 * (0.65 + 0.35 * age))
            bend = d["current"] * lrng.uniform(0.7, 1.2)
            flap = lrng.uniform(0.0, 0.25)
            ph = lrng.uniform(0, 6.3)
            roll = lrng.uniform(-0.6, 0.6)
            pts = stream((x, y, 0.0), az, el, L, NSEG_SG, cur + lrng.uniform(-0.3, 0.3), bend,
                         lift=0.35, flap=flap, phase=ph)
            if manatee:
                w = [0.0022] * (NSEG_SG + 1)
                mats = [SG_ROUND] * NSEG_SG
            else:
                w0 = d["leaf_w_m"] * lrng.uniform(0.85, 1.1)
                w = [w0 * (0.8 if k == 0 else (0.55 if k == NSEG_SG else 1.0))
                     for k in range(NSEG_SG + 1)]
                crust = round(d["epiphyte"] * age * NSEG_SG)
                mats = [SG_TIP if NSEG_SG - s <= crust else SG_LEAF for s in range(NSEG_SG)]
            strip(V, F, pts, w, mats, roll=roll)
        if drift_u < d["drift"]:                     # a shed leaf lying on the sand
            daz = lrng.uniform(0, 2 * math.pi)
            dl = d["leaf_m"] * lrng.uniform(0.35, 0.6)
            o = (x + lrng.uniform(-0.05, 0.05), y + lrng.uniform(-0.05, 0.05), 0.003)
            pts = [(o[0] + math.cos(daz) * dl * k / 3, o[1] + math.sin(daz) * dl * k / 3,
                    0.003 + 0.004 * math.sin(k)) for k in range(4)]
            strip(V, F, pts, [d["leaf_w_m"]] * 4, [SG_DRIFT] * 3)
    return V, F


# ── kelp ───────────────────────────────────────────────────────────────────────────────────
NSEG_FINGER = 10
NSEG_SUGAR = 18


def haptera(V, F, rng, base, r):
    """The holdfast: 5-7 root-like haptera from the stipe's foot out and down to the rock."""
    for i in range(rng.randint(5, 7)):
        a = rng.uniform(0, 2 * math.pi)
        reach = r * rng.uniform(0.6, 1.0)
        top = (base[0], base[1], r * rng.uniform(0.25, 0.45))
        mid = (base[0] + math.cos(a) * reach * 0.55, base[1] + math.sin(a) * reach * 0.55,
               r * 0.25)
        foot = (base[0] + math.cos(a) * reach, base[1] + math.sin(a) * reach, 0.0)
        REED.prism(V, F, [top, mid, foot], 0.006, 0.003, KP_HAPTERA, a)


def _mats(n, fouled_from, old_to=0):
    """Segment materials: old up to ``old_to``, fouled from ``fouled_from``, else fresh."""
    out = []
    for s in range(n):
        if s >= fouled_from:
            out.append(KP_FOULED)
        elif s < old_to:
            out.append(KP_OLD)
        else:
            out.append(KP_LEAF)
    return out


def digitate(V, F, rng, base, d, sc, cur, keep_u, foul_u, torn_u, epi_us):
    """A forest kelp: holdfast, stiff stipe leaning a little down-current, a palm and a hand of
    fingers streaming. Draws the same numbers whatever the season. In spring the fresh new palm
    sits at the stipe's tip and last year's hand rides on it (the collar)."""
    stiff = rng.uniform(0.0, 1.0)                    # 1 hyperborea-stiff, 0 digitata-flexible
    S = d["stipe_m"] * rng.uniform(0.75, 1.15) * (0.55 + 0.45 * stiff)
    r0 = rng.uniform(0.010, 0.016) * (0.7 + 0.3 * stiff)
    rot = rng.uniform(0, 6.3)
    az0 = rng.uniform(0, 2 * math.pi)
    tilt = math.radians(rng.uniform(2, 10))
    sbend = (1.0 - stiff) * rng.uniform(0.3, 0.7) + 0.05
    B = d["blade_m"] * rng.uniform(0.8, 1.15)
    PW = 1.4 * d["blade_w_m"] * rng.uniform(0.85, 1.15)
    n_f = d["fingers"]
    froll = [rng.uniform(-0.7, 0.7) for _ in range(n_f)]
    fspread = [rng.uniform(-0.2, 0.2) for _ in range(n_f)]
    flen = [rng.uniform(0.7, 1.05) for _ in range(n_f)]
    fflap = [rng.uniform(0.02, 0.12) for _ in range(n_f)]
    fph = [rng.uniform(0, 6.3) for _ in range(n_f)]
    flose = [rng.random() for _ in range(n_f)]
    epis = [(rng.uniform(0.45, 0.95), rng.uniform(0, 6.3), rng.uniform(0.04, 0.10),
             rng.uniform(0.3, 1.2)) for _ in epi_us]
    haptera(V, F, rng, base, 0.09 + 0.05 * stiff)
    spts = stream(base, az0, math.pi / 2 - tilt, S, 5, cur, sbend, lift=0.9)
    REED.prism(V, F, spts, r0, r0 * 0.45, KP_STIPE, rot)
    if stiff > 0.5:                                  # hyperborea's rough stipe carries epiphytes
        for (t, a, L, roll), u in zip(epis, epi_us):
            if u >= sc["epi"]:
                continue
            p, _ = REED._at(spts, t)
            ep = stream(p, a, 0.2, L, 2, cur, 0.6, lift=0.4)
            G.ribbon(V, F, ep, 0.025, KP_EPI, taper=0.6, roll=roll)
    tip = spts[-1]
    if torn_u < sc["torn"]:                          # stripped by a storm: a ragged stub
        stub = stream(tip, cur, 0.6, B * 0.15, 2, cur, 0.5, lift=0.3)
        strip(V, F, stub, [PW * 0.6, PW * 0.5, PW * 0.2], [KP_OLD, KP_OLD])
        return
    fouled = foul_u < sc["fouled"]
    grow = sc["grow"]
    palm_L = 0.22 * B * grow
    if sc["collar"]:                                 # new palm, then last year's whole hand
        palm = stream(tip, cur, 0.9, palm_L, 2, cur, 0.6, lift=0.3)
        strip(V, F, palm, [PW * 0.35, PW * 0.8, PW * 0.95], [KP_LEAF, KP_LEAF])
        neck = stream(palm[-1], cur, 0.3, 0.04, 1, cur, 0.5, lift=0.3)
        strip(V, F, neck, [PW * 0.95, PW * 0.6], [KP_OLD])
        palm = neck
        fmat_old, scale = True, 1.0
        pw = PW * 0.6
    else:
        palm = stream(tip, cur, 0.9, palm_L, 2, cur, 0.6, lift=0.3)
        strip(V, F, palm, [PW * 0.35, PW * 0.8, PW], [KP_LEAF, KP_LEAF])
        fmat_old, scale = False, grow
        pw = PW
    end = palm[-1]
    ax = G._norm(tuple(palm[-1][k] - palm[-2][k] for k in range(3)))
    u = _lateral(ax, 0.0)
    keep = 1.0 - sc["erode"]
    for i in range(n_f):
        if sc["erode"] and flose[i] < 0.5 * sc["erode"]:
            continue                                 # a finger worn away
        off = (i - (n_f - 1) / 2.0) / max(1, n_f - 1)
        fb = tuple(end[k] + u[k] * off * pw * 0.9 for k in range(3))
        L = 0.78 * B * flen[i] * scale * keep
        fw = pw / n_f * 1.15
        # the hand opens as a fan: each finger its own place across it, alternate ones higher
        faz = cur + off * 1.1 + fspread[i]
        fel = 0.3 + (0.35 if i % 2 else -0.1) + fspread[i]
        pts = stream(fb, faz, fel, L, NSEG_FINGER, cur + off * 0.5 + fspread[i] * 0.5,
                     0.8 * d["current"], lift=0.12 + (0.2 if i % 2 else 0.0),
                     flap=fflap[i], phase=fph[i])
        ws = [fw * (1.0 - 0.45 * k / NSEG_FINGER) for k in range(NSEG_FINGER + 1)]
        if fmat_old:
            mats = [KP_FOULED if fouled and s >= NSEG_FINGER // 2 else KP_OLD
                    for s in range(NSEG_FINGER)]
        else:
            mats = _mats(NSEG_FINGER, NSEG_FINGER // 2 if fouled else NSEG_FINGER)
        strip(V, F, pts, ws, mats, roll=froll[i])


def sugar(V, F, rng, base, d, sc, cur, foul_u, torn_u, size=1.0):
    """A sugar kelp: small holdfast, short stipe, one long blade with ruffled margins. In spring
    the fresh growth is the blade's lower part and last year's eroded blade its outer part."""
    S = 0.2 * d["stipe_m"] * rng.uniform(0.6, 1.2) * size
    az0 = rng.uniform(0, 2 * math.pi)
    tilt = math.radians(rng.uniform(5, 25))
    B = 1.5 * d["blade_m"] * rng.uniform(0.75, 1.2) * size
    W = d["blade_w_m"] * rng.uniform(0.8, 1.15) * (0.6 + 0.4 * size)
    roll = rng.uniform(-0.5, 0.5)
    ruff = W * rng.uniform(0.05, 0.1)
    ph = rng.uniform(0, 6.3)
    flap = rng.uniform(0.02, 0.1)
    bend = d["current"] * rng.uniform(0.8, 1.2)
    caz = cur + rng.uniform(-0.35, 0.35)
    haptera(V, F, rng, base, 0.05 * (0.5 + 0.5 * size))
    spts = stream(base, az0, math.pi / 2 - tilt, S, 2, caz, 0.3, lift=0.9)
    REED.prism(V, F, spts, 0.005 * size + 0.002, 0.003, KP_STIPE, az0)
    if torn_u < sc["torn"]:
        L, n = B * 0.18, 3
    else:
        L, n = B * sc["grow"] * (1.0 - sc["erode"]), NSEG_SUGAR
    pts = stream(spts[-1], caz, 1.0, L, n, caz, bend, lift=0.1, flap=flap, phase=ph)
    ws = []
    for k in range(n + 1):
        t = k / n
        ws.append(W * min(1.0, 0.15 + t * 5.0) * (1.0 - 0.35 * t * t))
    if torn_u < sc["torn"]:
        mats = [KP_OLD] * n
    else:
        fouled_from = int(n * 0.55) if foul_u < sc["fouled"] else n
        old_from = int(n * 0.55) if sc["collar"] else n   # spring: last year's outer blade
        mats = [KP_FOULED if s >= fouled_from else (KP_OLD if s >= old_from else KP_LEAF)
                for s in range(n)]
    strip(V, F, pts, ws, mats, roll=roll, ruffle=ruff, phase=ph)


def stand(P, d, season, seed, name, thin=1.0, feet=None):
    """(V, F) for one kelp tile. Every plant's place, form and shape come from season-free
    generators; the season decides blade length, wear, fouling, storm stubs, the spring collar
    and the epiphytes. ``thin`` keeps that share of the juveniles. ``feet`` collects each
    plant's foot."""
    sc = P["seasons"][season]
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    R = 0.5 * d["width_m"]
    cur = geo.uniform(0, 2 * math.pi)
    for i in range(d["plants"] + d["juveniles"]):
        prng = random.Random(geo.random())
        juvenile = i >= d["plants"]
        r = R * math.sqrt(prng.random()) * (1.0 if juvenile else 0.8)
        a = prng.uniform(0, 2 * math.pi)
        form_u, keep_u, foul_u, torn_u = (prng.random() for _ in range(4))
        epi_us = [prng.random() for _ in range(6)]
        size = prng.uniform(0.15, 0.35)
        grng = random.Random(prng.random())
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        if juvenile:
            if keep_u >= thin:
                continue
            if feet is not None:
                feet.append(base)
            sugar(V, F, grng, base, d, sc, cur, 1.0, 1.0, size=size)   # never fouled or torn
            continue
        if feet is not None:
            feet.append(base)
        if form_u < d["digitate"]:
            digitate(V, F, grng, base, d, sc, cur, keep_u, foul_u, torn_u, epi_us)
        else:
            sugar(V, F, grng, base, d, sc, cur, foul_u, torn_u)
    return V, F


# ── rockweed ───────────────────────────────────────────────────────────────────────────────
# How the fronds lie in each tide: ``lift`` is the elevation (radians) the strap turns towards,
# ``bend`` how far it turns by the tip, ``el`` the range a frond leaves the holdfast at, ``sway``
# how much the tips wave (the water moves them only when it covers them).
TIDE = {"low": {"lift": -1.35, "bend": 0.95, "el": (0.5, 1.1), "sway": 0.0},
        "high": {"lift": 1.25, "bend": 0.55, "el": (1.1, 1.45), "sway": 0.12}}
FORK_SHARE = (0.36, 0.27, 0.2, 0.16)    # a branch's length by its depth, of the frond's


def _rot(v, ax, ang):
    """``v`` turned by ``ang`` about the unit axis ``ax`` (Rodrigues)."""
    c, s = math.cos(ang), math.sin(ang)
    k = G._cross(ax, v)
    dot = sum(ax[i] * v[i] for i in range(3))
    return tuple(v[i] * c + k[i] * s + ax[i] * dot * (1 - c) for i in range(3))


def bladder(V, F, c, ax, u, r, mat):
    """An air bladder: a triangular bipyramid, 6 triangles, long axis ``ax``, centred on ``c``."""
    w = G._cross(ax, u)
    top = tuple(c[k] + ax[k] * r * 1.7 for k in range(3))
    bot = tuple(c[k] - ax[k] * r * 1.7 for k in range(3))
    eq = [tuple(c[k] + r * (math.cos(a) * u[k] + math.sin(a) * w[k]) for k in range(3))
          for a in (0.0, 2.094, 4.189)]
    verts = [(x, y, max(0.0, z)) for x, y, z in [top, bot] + eq]
    tris = [(0, 2, 3), (0, 3, 4), (0, 4, 2), (1, 3, 2), (1, 4, 3), (1, 2, 4)]
    G._add(V, F, verts, tris, mat)


def frond(V, F, rng, base, d, tide, knotted):
    """One frond: a strap that forks in two ``forks`` times. Every number is drawn whatever the
    tide; the tide decides only where each branch goes. Bladders sit along the branches that are
    not the last (knotted wrack's along the last too), and a last branch ends in a swollen
    receptacle or a plain tip."""
    T = TIDE[tide]
    az = rng.uniform(0, 2 * math.pi)
    el = rng.uniform(*T["el"]) + rng.uniform(-0.2, 0.2)
    n_a = G._cross(_dir(az, el), _dir(az + 1.2, 0.3))
    n_b = (math.cos(az + 1.57), math.sin(az + 1.57), 0.0)
    nrm = G._norm(tuple(0.5 * G._norm(n_a)[k] + 0.5 * n_b[k] for k in range(3)))
    L = d["frond_m"] * (1.6 if knotted else 1.0) * rng.uniform(0.75, 1.15)
    W = d["strap_m"] * (1.25 if knotted else 1.0) * rng.uniform(0.85, 1.15)
    fork = math.radians(d["fork_deg"]) * (0.7 if knotted else 1.0)
    nf = d["forks"] - (1 if knotted else 0)
    stack = [(base, az, el, 0, W)]
    while stack:
        p, baz, bel, lv, w0 = stack.pop()
        nseg = 4 if lv == 0 else 3
        Lb = L * FORK_SHARE[min(lv, 3)] * rng.uniform(0.85, 1.15)
        sway = T["sway"] * rng.uniform(0.3, 1.0)
        ph = rng.uniform(0, 6.3)
        roll = rng.uniform(-0.9, 0.9)
        last = lv >= nf - 1
        fert = rng.random() < d["fertile"]
        rb = [rng.random() for _ in range(nseg)]
        jit = [rng.uniform(0.8, 1.2) for _ in range(2)]
        pts = stream(p, baz, bel, Lb, nseg, baz + rng.uniform(-0.15, 0.15), T["bend"],
                     lift=T["lift"], flap=sway, phase=ph)
        w = [w0 * (1.0 - 0.18 * k / nseg) for k in range(nseg + 1)]
        mats = [RW_LEAF] * nseg
        if last:
            if fert:
                mats[-1] = RW_TIP
                w[-2], w[-1] = w[-2] * 1.45, w[-1] * 1.1
            else:
                w[-1] *= 0.3
        strip(V, F, pts, w, mats, roll=roll)
        if not last or knotted:
            for s in range(1, nseg):                     # a bladder where a bladder could sit
                if rb[s] >= d["bladders"] or (lv == 0 and s == 1):
                    continue
                c, tang = REED._at(pts, s / nseg)
                ax = G._norm(tang)
                u = _lateral(ax, roll)
                r = d["bladder_m"] * (1.5 if knotted else 1.0) * (0.8 + 0.4 * rb[(s + 1) % nseg])
                if knotted:
                    if s == nseg // 2:
                        bladder(V, F, c, ax, u, r, RW_BLADDER)
                else:
                    off = 0.5 * w[s] + r * 0.5
                    for sd in (-1, 1):
                        cc = tuple(c[k] + sd * u[k] * off for k in range(3))
                        bladder(V, F, cc, ax, u, r, RW_BLADDER)
        if last:
            continue
        a, b = pts[-2], pts[-1]
        dv = G._norm(tuple(b[k] - a[k] for k in range(3)))
        for sd, j in zip((-1, 1), jit):
            v = _rot(dv, nrm, sd * fork * j)
            caz = math.atan2(v[1], v[0])
            cel = math.asin(max(-1.0, min(1.0, v[2])))
            stack.append((b, caz, cel, lv + 1, w0 * 0.82))


def weed_tile(P, d, season, seed, name, thin=1.0, feet=None):
    """(V, F) for one rockweed tile in P's tide. A plant's place, form and every frond come from
    generators that never read the tide or ``thin`` (each plant draws a keep number), so the two
    tides are the same stand."""
    geo = random.Random("%s/plant/%d" % (P.get("family", name), seed))
    V, F = [], []
    R = 0.5 * d["width_m"]
    for i in range(d["plants"]):
        prng = random.Random(geo.random())
        r = R * math.sqrt(prng.random())
        a = prng.uniform(0, 2 * math.pi)
        keep_u, kind_u = prng.random(), prng.random()
        grng = random.Random(prng.random())
        if keep_u >= thin:
            continue
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        if feet is not None:
            feet.append(base)
        knotted = kind_u < d["knotted"]
        dr = 0.012 + 0.006 * grng.random()
        REED.prism(V, F, [(base[0], base[1], 0.0), (base[0], base[1], 0.004)], dr, dr * 0.5,
                   RW_DISC, grng.uniform(0, 6.3))
        REED.prism(V, F, [(base[0], base[1], 0.004), (base[0], base[1], 0.02)], 0.004, 0.003,
                   RW_DISC, grng.uniform(0, 6.3))
        top = (base[0], base[1], 0.02)
        for _ in range(d["fronds"]):
            frond(V, F, random.Random(grng.random()), top, d, P["tide"], knotted)
    return V, F


# ── layout ─────────────────────────────────────────────────────────────────────────────────
def tile(P, d, season, seed, name, thin=1.0, feet=None):
    if P["builder"] == "seagrass":
        return meadow(P, d, season, seed, name, thin, feet)
    if P["builder"] == "weed":
        return weed_tile(P, d, season, seed, name, thin, feet)
    return stand(P, d, season, seed, name, thin, feet)


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one tile: one template, placed once at the origin.
    Shoots (seagrass) or juveniles (kelp) are thinned until the season with the most triangles
    fits FILL of ``budget``, so every season of one seed is the same stand."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    d = draw(random.Random("%s/geometry/%d" % (P.get("family", name), seed)), P)
    thin = 1.0
    for _ in range(40):
        worst = max(len(tile(P, d, s, seed, name, thin)[1]) for s in P["seasons"])
        if worst <= FILL * budget:
            break
        thin *= max(0.5, min(0.97, FILL * budget / worst))
    V, F = tile(P, d, season, seed, name, thin)
    if worst > budget:
        raise ValueError("%s seed %d: %d triangles with every thinnable part gone; budget %d"
                         % (name, seed, worst, budget))
    d["thin"] = round(thin, 4)
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    top = max(v[2] for v in V) if V else 0.0
    return {"params": d, "templates": {name: (V, F)}, "copies": [(name, eye)],
            "tris": len(F), "radius_m": 0.5 * d["width_m"], "height_m": round(top, 3)}
