"""Sago palm for proclib: one suckering clump per variant, frond by frond.

A proclib preset names the entry here through ``"patch"``. It rides the patch path that
proclib_patch.py opened: that module merges ``PATCHES`` below into its own and
hands ``layout`` to this one for any entry with ``"builder": "sagopalm"``. The engine then bakes
the clump the way it bakes a fan palm (proclib_fanpalm.py, whose trunk tube and
inflorescence this module reuses). The curve and ribbon helpers come from proclib_grass.py
and the three-sided stalk from proclib_papyrus.py.

Why not Infinigen's palms. the tropic_plants palm factories was the obvious starting point.
PalmTreeFactory draws one coconut-style trunk; its leaf (LeafPalmPlantFactory) is a feather frond,
but the factory has no clump, no suckers and no trunkless shoots, and its geometry-node tree
realises a dense mesh that decimation fuses. A clump of a dozen crowns of 5-8 m fronds has to be
drawn leaflet by leaflet to keep the feather read at a scatter's budget.

One entry:
  sago_palm   Metroxylon sagu, the swamp palm of tropical island valley floors and the
              black-water swamp forest up the rivers, a staple starch. A clump: one tall stem, a few younger trunked
              stems round it, and a ring of trunkless suckers at the foot, every crown a shuttlecock
              of long, arching pinnate fronds with their leaflets in one plane. Old leaf sheaths
              clothe the upper trunk; a few dead fronds hang under each crown.

Units are metres, z up, base on z = 0. Each range is drawn once per variant:
  stems       trunked stems in the clump (the first is the tallest)
  suckers     trunkless shoots at the foot, each a small rosette of fronds
  trunk_m     the tallest stem's trunk, ground to crown; the others are 0.2-0.85 of it
  trunk_d_m   trunk diameter at breast height
  sheaths     share of the trunk under the crown still clothed in old leaf sheaths
  fronds      living fronds per trunked crown (a sucker carries 0.3-0.6 of them, shorter)
  dead        dead fronds hanging under each trunked crown
  frond_m     leaf length, sheath to tip
  petiole     share of the leaf that is sheath and bare petiole, before the first leaflets
  pinnae      leaflet pairs per frond (thinned first to fit the budget, then widened to cover)
  pinna_m     the longest leaflet, at mid-rachis
  pinna_w_m   its width
  droop       how far the rachis arches over by its tip
  splay_deg   how far the outer stems lean out of the clump
  lean_deg    the whole clump's lean
  infl_m      height of the terminal inflorescence above the crown
Stage (``flowering``, ``fruiting``): the share of clumps whose tallest stem has reached the end of
its life. Metroxylon sagu is hapaxanthic: a stem flowers once, from a huge erect branched
inflorescence at its top, sets fruit for about two years while its leaves die back, and then dies;
the suckers carry the clump on. The wet tropics are aseasonal, so the preset takes no season: the stage is
drawn per seed, and a clump in flower or fruit is a seed, not a month.

What the parameters rest on (and proclib_refs/sago_palm.json for the photos):
  - Clustering palm, spreading by suckers into clumps of stems at every age; trunk 10-15 m (to
    25 m) at flowering, 35-60 cm thick, clothed in leaf bases when young; leaves pinnate, 5-9 m,
    about 20 in a crown, leaflets regularly arranged in one plane, linear, up to ~1.5 m long and
    6-10 cm wide; petioles and sheaths spiny in some forms, smooth in others; hapaxanthic,
    flowering at 8-15 years from a terminal inflorescence 4-7.5 m tall with many first-order
    branches; fruit globose, ~4-5 cm, covered in yellow-brown overlapping scales, maturing over
    about two years, after which the stem dies (Flach 1997, Sago palm, Metroxylon sagu Rottb.,
    IPGRI, Promoting the conservation and use of underutilized and neglected crops 13;
    McClatchey, Manner & Elevitch 2006, Metroxylon amicarum, M. paulcoxii, M. sagu, M.
    salomonense, M. vitiense, and M. warburgii (sago palm), Species Profiles for Pacific Island
    Agroforestry; Rauwerdink 1986, An essay on Metroxylon, the sago palm, Principes 30).
  - The trunk here is held to 6-12 m: a tended stand is cut for its starch just before the stem
    flowers, so most trunks in it are young-to-middle-aged; the shares of flowering and fruiting
    stems are kept low for the same reason.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G      # noqa: E402  (stdlib only; never imports the patch module)
import proclib_papyrus as PAP  # noqa: E402  (stdlib only; never imports the patch module)
import proclib_fanpalm as FP   # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a clump aims at most this share of the budget
MIN_PINNAE = 14           # thinning never takes a frond below this many leaflet pairs

# Material names. proclib.FOLIAGE_WORDS puts "leaf" and "flower" in slot 1; "bark" keeps the
# trunks and sheaths in slot 0. ``accents`` move the faces whose name holds the word to
# d5a_slot1.<word>. Never "fruit", "berry" or "coconut": those are drop words.
MAT_BARK, MAT_LEAF, MAT_STALK, MAT_DEAD, MAT_FLOWER, MAT_DRUPE = (
    "sago_bark", "sago_leaf", "sago_leaf_stalk", "sago_leaf_dead",
    "sago_flower", "sago_leaf_drupe")
MATS = (MAT_BARK, MAT_LEAF, MAT_STALK, MAT_DEAD, MAT_FLOWER, MAT_DRUPE)
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos.
PATCHES = {
    "sago_palm": {
        "builder": "sagopalm",
        "stems": (2, 5), "suckers": (3, 7), "trunk_m": (6.0, 12.0), "trunk_d_m": (0.38, 0.55),
        "sheaths": (0.35, 0.8), "fronds": (14, 20), "dead": (2, 5), "frond_m": (5.5, 8.0),
        "petiole": (0.22, 0.3), "pinnae": (56, 72), "pinna_m": (1.2, 1.6),
        "pinna_w_m": (0.09, 0.12), "droop": (0.3, 0.5), "splay_deg": (6.0, 16.0),
        "lean_deg": (0.0, 6.0), "infl_m": (3.5, 5.5),
        "flowering": 0.12, "fruiting": 0.12,
        "colors": {"summer": {"wood": [0.13, 0.10, 0.07], "foliage": [0.06, 0.14, 0.035]}},
        "accents": {"dead": [0.22, 0.15, 0.08], "stalk": [0.11, 0.15, 0.05],
                    "flower": [0.36, 0.25, 0.11], "drupe": [0.20, 0.13, 0.05]},
        # Evergreen and aseasonal: one season, which the engine asks for as "summer".
        "seasons": {"summer": {}},
    },
}
RANGES = ("stems", "suckers", "trunk_m", "trunk_d_m", "sheaths", "fronds", "dead", "frond_m",
          "petiole", "pinnae", "pinna_m", "pinna_w_m", "droop", "splay_deg", "lean_deg", "infl_m")
REQUIRED = RANGES + ("builder", "flowering", "fruiting", "colors", "accents", "seasons")


def draw(rng, P):
    out = {}
    for k in RANGES:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    u = rng.random()
    out["stage"] = ("flowering" if u < P["flowering"] else
                    "fruiting" if u < P["flowering"] + P["fruiting"] else "vegetative")
    return out


def _at(pts, t):
    """The point and unit tangent ``t`` of the way along a polyline (by index)."""
    n = len(pts) - 1
    x = t * n
    k = min(n - 1, int(x))
    f = x - k
    p = tuple(pts[k][q] + (pts[k + 1][q] - pts[k][q]) * f for q in range(3))
    return p, G._norm(tuple(pts[k + 1][q] - pts[k][q] for q in range(3)))


def frond(V, F, base, az, el, L, d, npin, rng, mat_leaf, mat_stalk, dead=False):
    """One pinnate leaf from ``base`` along (az, el), ``L`` long: a three-sided sheath, petiole
    and rachis arching over by ``droop``, and ``npin`` leaflet pairs in one plane along the
    rachis past the petiole. The leaflets are longest at mid-rachis and point forward along it;
    each one sags at its tip. Thinned below the drawn ``pinnae``, each leaflet widens to keep
    the frond's leaf area. A dead frond hangs: its leaflets fold down along the rachis."""
    droop = d["droop"] * (1.4 if dead else 1.0) * rng.uniform(0.85, 1.15)
    pts = G.curve(base, az, el, L, droop, 7, lambda z: (0.0, 0.0))
    r0 = 0.07 * (d["trunk_d_m"] / 0.45) * (L / 7.0)
    PAP.prism(V, F, pts, r0, r0 * 0.15, mat_stalk, rng.uniform(0, 2 * math.pi))
    widen = min(2.0, d["pinnae"] / float(npin))
    w0 = d["pinna_w_m"] * widen * (L / 7.0) ** 0.5
    pmax = d["pinna_m"] * (L / 7.0) ** 0.6
    t0 = d["petiole"]
    for i in range(npin):
        t = t0 + (1.0 - t0) * (i + 0.5) / npin
        u = (t - t0) / (1.0 - t0)
        p, ax = _at(pts, t)
        side = G._norm(G._cross(ax, (0.0, 0.0, 1.0)))
        length = pmax * (0.35 + 0.65 * math.sin(math.pi * (0.12 + 0.8 * u))) * rng.uniform(0.9, 1.08)
        fwd = math.radians(55.0 if not dead else 20.0) + rng.uniform(-0.08, 0.08)
        for sgn in (-1.0, 1.0):
            dvec = tuple(math.cos(fwd) * ax[k] + sgn * math.sin(fwd) * side[k] for k in range(3))
            sag = length * ((0.35 + 0.25 * u) if not dead else 0.75)
            lift = length * (0.08 if not dead else -0.2)
            p1 = (p[0] + 0.5 * length * dvec[0], p[1] + 0.5 * length * dvec[1],
                  p[2] + 0.5 * length * dvec[2] + lift - 0.25 * sag)
            p2 = (p[0] + length * dvec[0], p[1] + length * dvec[1],
                  p[2] + length * dvec[2] + lift - sag)
            G.ribbon(V, F, [p, p1, p2], w0 * (0.6 if dead else 1.0), mat_leaf, taper=0.85)


def terminal(V, F, top, d, rng, mat_tip):
    """The hapaxanthic inflorescence: a stout axis standing straight up out of the crown with
    first-order branches arching out all the way up it, shorter towards the top, each carrying
    a few rachillae of flowers or fruit."""
    H = d["infl_m"]
    axis = [(top[0], top[1], top[2] + H * i / 5.0) for i in range(6)]
    PAP.prism(V, F, axis, 0.13 * d["trunk_d_m"] / 0.45, 0.03, MAT_BARK)
    nb = rng.randint(12, 16)
    for i in range(nb):
        t = 0.08 + 0.85 * i / max(1, nb - 1)
        p = (top[0], top[1], top[2] + H * t)
        a = i * 2.39996 + rng.uniform(-0.2, 0.2)
        blen = H * (0.42 - 0.3 * t) * rng.uniform(0.85, 1.1)
        bp = G.curve(p, a, math.radians(rng.uniform(15, 35)), blen, 0.45, 4, lambda z: (0.0, 0.0))
        PAP.prism(V, F, bp, 0.05, 0.015, MAT_STALK)
        for j in range(4):
            q = bp[1 + j]
            for sgn in (-1, 1):
                ra = a + sgn * rng.uniform(0.5, 1.1)
                G.ribbon(V, F, G.curve(q, ra, rng.uniform(-0.9, -0.2), blen * 0.45, 0.4, 2,
                                       lambda z: (0.0, 0.0)), 0.12, mat_tip, taper=0.5)


def crown(V, F, top, h, d, npin, rng, scale, nfr, ndead):
    """One crown at ``top``: living fronds in a shuttlecock (youngest steep in the middle,
    oldest outside and near level) and ``ndead`` dead fronds hanging no lower than the ground."""
    # Sago fronds ascend steeply, a V or shuttlecock (the photos), and never lie out flat.
    low = math.radians(22.0 if h > 0.5 else 30.0)
    for i in range(nfr):
        t = (i + 0.5) / nfr
        el = math.radians(82.0) - t * (math.radians(82.0) - low) + math.radians(rng.uniform(-6, 6))
        az = i * 2.39996 + rng.uniform(-0.15, 0.15)
        L = d["frond_m"] * scale * rng.uniform(0.85, 1.08) * (0.75 + 0.25 * min(1.0, 2 * t))
        frond(V, F, top, az, el, L, d, npin, rng, MAT_LEAF, MAT_STALK)
    reach = d["frond_m"] * scale
    hang = math.degrees(math.asin(min(1.0, 0.8 * max(h, 0.05) / reach)))
    for i in range(ndead):
        az = rng.uniform(0, 2 * math.pi)
        el = -math.radians(min(80.0, hang) * rng.uniform(0.7, 1.0)) if h > 0.5 \
            else math.radians(rng.uniform(2, 10))
        frond(V, F, top, az, el, reach * rng.uniform(0.5, 0.7), d, max(MIN_PINNAE // 2, npin // 3),
              rng, MAT_DEAD, MAT_DEAD, dead=True)


def clump(P, d, season, seed, name, npin, feet=None):
    """(V, F) for one clump. Every stem, frond and sheath comes from a season-free generator
    keyed on the seed. ``feet``, a list, collects each stem's (base, crown)."""
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    wind = geo.uniform(0, 2 * math.pi)
    lean = math.radians(d["lean_deg"])
    for st in range(d["stems"] + d["suckers"]):
        sucker = st >= d["stems"]
        if st == 0:
            r, a, h = 0.0, 0.0, d["trunk_m"]
        elif not sucker:
            r = geo.uniform(0.7, 1.6)
            a = geo.uniform(0, 2 * math.pi)
            h = d["trunk_m"] * geo.uniform(0.2, 0.85)
        else:
            r = geo.uniform(1.0, 2.6)
            a = geo.uniform(0, 2 * math.pi)
            h = geo.uniform(0.0, 0.4)
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        tilt = lean + math.radians(d["splay_deg"]) * (0.2 if st == 0 else 1.0) * geo.uniform(0.6, 1.2)
        taz = wind if st == 0 else a
        wig = (geo.uniform(0, 6.3), geo.uniform(0.0, 0.03))
        frng = random.Random(geo.random())
        if h > 0.5:
            n = max(3, min(12, int(h / 0.8) + 2))
            pts, radii = [], []
            for i in range(n + 1):
                t = i / n
                off = math.tan(tilt) * h * t ** 1.4
                sway = wig[1] * h * math.sin(3.0 * t + wig[0])
                pts.append((base[0] + math.cos(taz) * off - math.sin(taz) * sway,
                            base[1] + math.sin(taz) * off + math.cos(taz) * sway, h * t))
                flare = 1.0 + 0.4 * max(0.0, 0.12 - t) / 0.12
                radii.append(0.5 * d["trunk_d_m"] * (h / d["trunk_m"]) ** 0.25 * flare
                             * (1.0 - 0.1 * t))
            FP.tube(V, F, pts, radii, MAT_BARK)
            top = pts[-1]
            ns = int(d["sheaths"] * h / 0.35)              # old sheaths, spiralled up the trunk
            for i in range(ns):
                t = 1.0 - d["sheaths"] * (i + 0.5) / max(1, ns)
                k = min(n - 1, int(t * n))
                c, _ = _at(pts, t)
                ba = i * 2.39996 + frng.uniform(-0.2, 0.2)
                rr = radii[k]
                foot = (c[0] + math.cos(ba) * rr * 0.7, c[1] + math.sin(ba) * rr * 0.7, c[2])
                spts = G.curve(foot, ba, math.radians(frng.uniform(55, 75)),
                               rr * frng.uniform(1.2, 2.0), 0.0, 1, lambda z: (0.0, 0.0))
                PAP.prism(V, F, spts, rr * 0.5, rr * 0.25, MAT_BARK, frng.uniform(0, 6.3))
        else:
            top = (base[0], base[1], h)
        if feet is not None:
            feet.append((base, top))
        stage = d["stage"] if st == 0 else "vegetative"
        if sucker:
            scale = frng.uniform(0.45, 0.7)
            nfr = max(3, int(d["fronds"] * frng.uniform(0.3, 0.6)))
            crown(V, F, top, h, d, max(MIN_PINNAE, int(npin * 0.75)), frng, scale, nfr, 0)
            continue
        scale = 0.75 + 0.25 * (h / d["trunk_m"])
        nfr, ndead = d["fronds"], d["dead"]
        if stage == "flowering":                       # the crown starts to fail
            nfr, ndead = int(nfr * 0.7), ndead + 1
        elif stage == "fruiting":                      # most leaves dead or gone
            nfr, ndead = max(3, int(nfr * 0.3)), ndead + 3
        crown(V, F, top, h, d, npin, frng, scale, nfr, ndead)
        if stage != "vegetative":
            terminal(V, F, top, d, random.Random(frng.random()),
                     MAT_FLOWER if stage == "flowering" else MAT_DRUPE)
    # A low frond's tips rest on the ground rather than through it; the engine sets the lowest
    # vertex on z = 0, so one tip below would lift the whole clump.
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one clump: one template, placed once at the origin.
    The leaflet pairs per frond are cut until the clump fits FILL of ``budget``."""
    P = PATCHES[name]
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    npin = d["pinnae"]
    for _ in range(60):
        worst = len(clump(P, d, season, seed, name, npin)[1])
        if worst <= FILL * budget or npin <= MIN_PINNAE:
            break
        npin = max(MIN_PINNAE, min(npin - 1, int(npin * FILL * budget / worst)))
    if worst > FILL * budget:
        raise ValueError("%s s%d: %d triangles even at %d leaflet pairs; raise the budget"
                         % (name, seed, worst, npin))
    V, F = clump(P, d, season, seed, name, npin)
    d["pinnae_used"] = npin
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    rad = max(math.hypot(v[0], v[1]) for v in V)
    return {"params": d, "templates": {"palm": (V, F)}, "copies": [("palm", eye)],
            "tris": len(F), "radius_m": rad, "height_m": max(v[2] for v in V)}
