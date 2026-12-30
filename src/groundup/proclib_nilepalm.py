"""Nile palms for proclib: the date palm and the doum palm, frond by frond.

A proclib preset names an entry here through ``"patch"``. It rides the patch path that
proclib_patch.py opened, which finds this module by its PROCLIB_BUILDER line and
hands ``layout`` every entry whose "builder" is "datepalm" or "doumpalm". The engine then bakes
the palm the way it bakes a fan palm or a sago clump. The curve and ribbon helpers come from
proclib_grass.py, the three-sided stalk from proclib_papyrus.py, and the trunk tube and
the fan leaf from proclib_fanpalm.py.

Why not Infinigen's palms. CoconutTreeFactory and PalmTreeFactory draw one trunk with one crown.
They have no offshoots, no forked trunk and no fan leaf, and their geometry-node leaves realise a
dense mesh that decimation fuses. The two palms below are drawn leaflet by leaflet and segment
by segment instead, as the sago palm and the fan palms are.

Two entries, one builder each:
  date_palm   Phoenix dactylifera, the feather palm of desert river banks and
              Giza's valley floor and worked groves. A tall straight
              trunk clothed in the stubs of old leaf bases, a round crown of stiff grey-green
              pinnate fronds whose leaflets stand up from the rachis in a V and turn to spines at
              its foot, offshoots at the base and sometimes a second or third trunk from them.
              Half the seeds are female trees hanging bunches of dates under the crown.
  doum_palm   Hyphaene thebaica, the Nile's branching fan palm. The
              trunk forks in a Y once to three times, and every tip carries a small crown of stiff
              grey-green costapalmate fans on spiny petioles, with a few dead leaves under it.
              Half the seeds are female trees with clusters of glossy brown fruit under the crowns.

Units are metres, z up, base on z = 0. Each range is drawn once per variant.
Date palm:
  stems       trunked stems in the clump (the first is the tallest; the rest grew from offshoots)
  suckers     trunkless offshoots at the foot, each a small rosette of fronds
  trunk_m     the tallest trunk, ground to crown; the others are 0.3-0.8 of it
  trunk_d_m   trunk diameter, leaf bases included
  boots       share of the trunk under the crown still carrying old leaf bases
  fronds      living fronds in the tallest crown (a younger trunk carries 0.75 of them, a sucker
              0.2-0.35, shorter and with fewer leaflets)
  dead        dead fronds hanging in a skirt under the crown
  frond_m     leaf length, sheath to tip
  petiole     share of the leaf that is bare petiole
  spines      share of the leaf, after the petiole, whose leaflets are spines
  pinnae      leaflet pairs per frond past the spines (thinned first to fit the budget)
  pinna_m     the longest leaflet, at mid-blade
  pinna_w_m   its width
  vee_deg     how far the leaflets stand up out of the rachis plane (the V)
  droop       how far the rachis arches over by its tip
  splay_deg   how far the younger stems lean out of the clump
  lean_deg    the whole palm's lean
  bunches     date bunches on a female tree's tallest crown
Doum palm:
  stems       stems from the base (the first is the tallest)
  suckers     trunkless rosettes of fans at the foot
  trunk_m     height of the tallest stem's crowns
  trunk_d_m   trunk diameter at the foot; each fork's branches are 0.85-0.92 of their parent
  forks       times the trunk forks on its way up (1 to 3, so 2 to 8 crowns)
  fork_deg    a branch's angle off its parent at a fork
  fork_at     where the first fork is, as a share of the height
  fronds      living fans per crown
  dead        dead fans hanging under each crown
  petiole_m, blade_m, segments, span_deg, split, keel, droop: the fan leaf, as in
              proclib_fanpalm.py (segments thinned first to fit the budget)
  splay_deg   how far the outer stems lean out
  lean_deg    the whole palm's lean
  bunches     fruit clusters per crown on a female tree
``female`` (both): the share of seeds that are female trees. Both palms are dioecious and evergreen,
so neither takes a season: the bunches are what a female tree carries from late summer into winter
(dates ripen August to November in Egypt; a doum fruit takes most of a year to ripen, so bunches of
some age hang through most of it). That suits an autumn scene. A spring scene would want them off, which
is a male seed's look.

What the parameters rest on (and proclib_refs/<preset>.json for the photos):
  - Phoenix dactylifera: trunk to 15-25 m, 30-50 cm thick, covered in persistent leaf bases;
    suckers (offshoots) at the base, so an unmanaged palm stands in a clump; leaves pinnate, 3-6 m,
    grey-green and glaucous, 100-120 in a mature cultivated crown, leaflets induplicate, rigid,
    20-40 cm by 1-3 cm, in several planes; the lowest leaflets turned into spines up to ~15 cm;
    dioecious; female inflorescences become pendulous bunches of oblong dates, 3-7 cm, green
    ripening yellow to red-brown (Barrow 1998, A monograph of Phoenix L. (Palmae: Coryphoideae),
    Kew Bulletin 53; Zaid & de Wet 2002, Botanical and systematic description of the date palm,
    FAO Plant Production and Protection Paper 156; Boulos 2005, Flora of Egypt vol. 4). The crown
    here is held to 40-56 fronds: at a scatter's budget a full crown's leaflets would be cut too
    thin to read. Beside the reference photos it reads sparser than a mature orchard palm. Wild date palms
    were not yet domesticated at 12.9 ka (Tengberg 2012, Beginnings and early history of date palm
    garden cultivation in the Middle East, J. Arid Environments 86); this is the wild-type habit,
    and where to place it is the caller's choice.
  - Hyphaene thebaica: trunk to 10-17 m, 20-40 cm thick, dichotomously branched, often several
    times, each branch ending in a crown of 15-30 costapalmate leaves; petiole 0.6-1.2 m with black
    curved spines on its margins; blade about 1 m, grey-green, cut to about the middle into 20-30
    segments; old trunks smooth with ring scars, leaf bases persisting under the crowns; often
    clustered from the base; dioecious; fruit ovoid, 6-10 cm, glossy orange-brown to chestnut,
    in large hanging clusters (Dransfield, Uhl, Asmussen, Baker, Harley & Lewis 2008, Genera
    Palmarum, 2nd ed., Kew, Hyphaene; Boulos 2005, Flora of Egypt vol. 4). The crowns here carry
    18-26 fans; a palm with many crowns has its fans' segments thinned to fit the budget.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G      # noqa: E402  (stdlib only; never imports the patch module)
import proclib_papyrus as PAP  # noqa: E402  (stdlib only; never imports the patch module)
import proclib_fanpalm as FP   # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a palm aims at most this share of the budget
MIN_PINNAE = 14           # thinning never takes a date frond below this many leaflet pairs
MIN_SEGMENTS = 7          # nor a doum fan below this many segments

# Material names. proclib.FOLIAGE_WORDS puts "leaf" in slot 1; "bark" keeps the trunks and leaf
# bases in slot 0. ``accents`` move the faces whose name holds the word to d5a_slot1.<word>. Never
# "fruit", "berry" or "coconut": those are drop words and the engine would throw the faces away.
MAT_D_BARK, MAT_D_LEAF, MAT_D_STALK, MAT_D_DEAD, MAT_D_DRUPE = (
    "datepalm_bark", "datepalm_leaf", "datepalm_leaf_stalk", "datepalm_leaf_dead",
    "datepalm_leaf_drupe")
MAT_H_BARK, MAT_H_LEAF, MAT_H_STALK, MAT_H_DEAD, MAT_H_DRUPE = (
    "doumpalm_bark", "doumpalm_leaf", "doumpalm_leaf_stalk", "doumpalm_leaf_dead",
    "doumpalm_leaf_drupe")
MATS = (MAT_D_BARK, MAT_D_LEAF, MAT_D_STALK, MAT_D_DEAD, MAT_D_DRUPE,
        MAT_H_BARK, MAT_H_LEAF, MAT_H_STALK, MAT_H_DEAD, MAT_H_DRUPE)
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos.
PATCHES = {
    "date_palm": {
        "builder": "datepalm",
        "stems": (1, 3), "suckers": (0, 5), "trunk_m": (8.0, 17.0), "trunk_d_m": (0.38, 0.52),
        "boots": (0.45, 0.95), "fronds": (40, 56), "dead": (0, 9), "frond_m": (3.2, 4.6),
        "petiole": (0.08, 0.12), "spines": (0.1, 0.16), "pinnae": (64, 90),
        "pinna_m": (0.32, 0.45), "pinna_w_m": (0.024, 0.034), "vee_deg": (24.0, 38.0),
        "droop": (0.14, 0.26), "splay_deg": (10.0, 24.0), "lean_deg": (0.0, 7.0),
        "bunches": (4, 9), "female": 0.5,
        "colors": {"summer": {"wood": [0.13, 0.10, 0.075], "foliage": [0.11, 0.155, 0.10]}},
        "accents": {"dead": [0.26, 0.20, 0.13], "stalk": [0.17, 0.17, 0.09],
                    "drupe": [0.40, 0.12, 0.03]},
        "seasons": {"summer": {}},
    },
    "doum_palm": {
        "builder": "doumpalm",
        "stems": (1, 2), "suckers": (0, 2), "trunk_m": (8.0, 15.0), "trunk_d_m": (0.26, 0.38),
        "forks": (1, 3), "fork_deg": (22.0, 34.0), "fork_at": (0.3, 0.5),
        "fronds": (18, 26), "dead": (1, 4), "petiole_m": (0.8, 1.2), "blade_m": (0.9, 1.25),
        "segments": (20, 30), "span_deg": (190.0, 240.0), "split": (0.42, 0.52),
        "keel": (0.3, 0.5), "droop": (0.12, 0.28), "splay_deg": (12.0, 26.0),
        "lean_deg": (0.0, 6.0), "bunches": (1, 3), "female": 0.5,
        "colors": {"summer": {"wood": [0.10, 0.09, 0.075], "foliage": [0.15, 0.20, 0.15]}},
        "accents": {"dead": [0.26, 0.21, 0.15], "stalk": [0.14, 0.15, 0.10],
                    "drupe": [0.30, 0.12, 0.035]},
        "seasons": {"summer": {}},
    },
}
DATE_RANGES = ("stems", "suckers", "trunk_m", "trunk_d_m", "boots", "fronds", "dead", "frond_m",
               "petiole", "spines", "pinnae", "pinna_m", "pinna_w_m", "vee_deg", "droop",
               "splay_deg", "lean_deg", "bunches")
DOUM_RANGES = ("stems", "suckers", "trunk_m", "trunk_d_m", "forks", "fork_deg", "fork_at",
               "fronds", "dead", "petiole_m", "blade_m", "segments", "span_deg", "split", "keel",
               "droop", "splay_deg", "lean_deg", "bunches")
RANGES = {"datepalm": DATE_RANGES, "doumpalm": DOUM_RANGES}
REQUIRED_COMMON = ("builder", "female", "colors", "accents", "seasons")
EYE = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def draw(rng, P):
    """One variant's parameters: each range drawn once, then whether it is a female tree."""
    out = {}
    for k in RANGES[P["builder"]]:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    out["sex"] = "female" if rng.random() < P["female"] else "male"
    return out


def _at(pts, t):
    """The point and unit tangent ``t`` of the way along a polyline (by index)."""
    n = len(pts) - 1
    x = t * n
    k = min(n - 1, int(x))
    f = x - k
    p = tuple(pts[k][q] + (pts[k + 1][q] - pts[k][q]) * f for q in range(3))
    return p, G._norm(tuple(pts[k + 1][q] - pts[k][q] for q in range(3)))


def _rot(ax, toward, ang):
    """``ax`` turned by ``ang`` radians towards the unit direction ``toward`` (square to it)."""
    return G._norm(tuple(math.cos(ang) * ax[k] + math.sin(ang) * toward[k] for k in range(3)))


def _square(ax, v):
    """``v`` made square to the unit ``ax`` and normalised."""
    d = sum(v[k] * ax[k] for k in range(3))
    return G._norm(tuple(v[k] - d * ax[k] for k in range(3)))


def octa(V, F, c, r, mat, stretch=1.3):
    """A small closed octahedron, stretched along z: one date or one doum fruit. 8 triangles."""
    verts = [(c[0] + r, c[1], c[2]), (c[0] - r, c[1], c[2]), (c[0], c[1] + r, c[2]),
             (c[0], c[1] - r, c[2]), (c[0], c[1], c[2] + r * stretch),
             (c[0], c[1], max(0.0, c[2] - r * stretch))]
    tris = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    G._add(V, F, verts, tris, mat)


def trunk(V, F, base, h, d_m, tilt, taz, wig, flare, mat):
    """A palm trunk from ``base``, ``h`` tall, leaning ``tilt`` towards ``taz``; returns the
    points and radii. Palms barely taper; the foot flares a little."""
    n = max(3, min(14, int(h / 0.9) + 2))
    pts, radii = [], []
    for i in range(n + 1):
        t = i / n
        off = math.tan(tilt) * h * t ** 1.4
        sway = wig[1] * h * math.sin(3.0 * t + wig[0])
        pts.append((base[0] + math.cos(taz) * off - math.sin(taz) * sway,
                    base[1] + math.sin(taz) * off + math.cos(taz) * sway, base[2] + h * t))
        radii.append(0.5 * d_m * (1.0 + flare * max(0.0, 0.1 - t) / 0.1) * (1.0 - 0.08 * t))
    FP.tube(V, F, pts, radii, mat)
    return pts, radii


def leaf_bases(V, F, pts, radii, share, rng, mat, stub_m, spacing):
    """Old leaf bases spiralled up the top ``share`` of a trunk: short stubs angled up and out,
    one every ``spacing`` metres of trunk."""
    h = pts[-1][2] - pts[0][2]
    n = len(pts) - 1
    nb = int(share * h / spacing)
    for i in range(nb):
        t = 1.0 - share * (i + 0.5) / max(1, nb)
        k = min(n - 1, int(t * n))
        c, _ = _at(pts, t)
        ba = i * 2.39996 + rng.uniform(-0.2, 0.2)
        rr = radii[k]
        foot = (c[0] + math.cos(ba) * rr * 0.75, c[1] + math.sin(ba) * rr * 0.75, c[2])
        spts = G.curve(foot, ba, math.radians(rng.uniform(40, 70)), stub_m * rng.uniform(0.7, 1.2),
                       0.0, 1, lambda z: (0.0, 0.0))
        PAP.prism(V, F, spts, rr * 0.42, rr * 0.22, mat, rng.uniform(0, 6.3))


# ── date palm ──────────────────────────────────────────────────────────────────────────────
def date_frond(V, F, base, az, el, L, d, npin, rng, dead=False):
    """One date-palm leaf from ``base`` along (az, el), ``L`` long: a three-sided petiole and
    rachis arching over by ``droop``, spines along its first stretch past the petiole, then
    ``npin`` leaflet pairs. The leaflets are stiff, point forward along the rachis and stand up
    out of its plane in a V, in three alternating planes (induplicate, in groups); they are
    longest at mid-blade. A dead frond hangs, its leaflets folded down along it."""
    droop = d["droop"] * (1.6 if dead else 1.0) * rng.uniform(0.85, 1.15)
    pts = G.curve(base, az, el, L, droop, 7, lambda z: (0.0, 0.0))
    r0 = 0.045 * (L / 4.0)
    mat_stalk = MAT_D_DEAD if dead else MAT_D_STALK
    mat_leaf = MAT_D_DEAD if dead else MAT_D_LEAF
    PAP.prism(V, F, pts, r0, r0 * 0.12, mat_stalk, rng.uniform(0, 2 * math.pi))
    t0 = d["petiole"]
    t1 = t0 + d["spines"]
    ns = max(3, int(npin * d["spines"] / (1.0 - t1) * 0.6))   # spines sit closer than leaflets
    widen = min(2.0, d["pinnae"] / float(npin))
    w0 = d["pinna_w_m"] * widen ** 0.5 * (L / 4.0) ** 0.5
    pmax = d["pinna_m"] * (L / 4.0) ** 0.6
    vee = math.radians(d["vee_deg"])
    for i in range(ns + npin):
        spine = i < ns
        if spine:
            t = t0 + (t1 - t0) * (i + 0.5) / ns
            length = (0.08 + 0.1 * (i + 1) / ns) * rng.uniform(0.85, 1.1)
            width = 0.01
            fwd = math.radians(30.0)
            lift = vee + math.radians(15.0)
        else:
            j = i - ns
            t = t1 + (1.0 - t1) * (j + 0.5) / npin
            u = (t - t1) / (1.0 - t1)
            length = pmax * (0.45 + 0.55 * math.sin(math.pi * (0.1 + 0.75 * u))) * rng.uniform(0.9, 1.08)
            width = w0
            fwd = math.radians(38.0 if not dead else 15.0) + rng.uniform(-0.06, 0.06)
            lift = vee + math.radians((-14.0, 0.0, 14.0)[j % 3]) if not dead else -math.radians(40)
        p, ax = _at(pts, t)
        side = G._norm(G._cross(ax, (0.0, 0.0, 1.0)))
        up = G._cross(side, ax)
        if up[2] < 0:
            up = tuple(-c for c in up)
        for sgn in (-1.0, 1.0):
            out = tuple(math.cos(lift) * sgn * side[k] + math.sin(lift) * up[k] for k in range(3))
            dvec = tuple(math.cos(fwd) * ax[k] + math.sin(fwd) * out[k] for k in range(3))
            sag = length * (0.08 + 0.06 * (0.0 if spine else u)) if not dead else length * 0.5
            p1 = (p[0] + 0.5 * length * dvec[0], p[1] + 0.5 * length * dvec[1],
                  p[2] + 0.5 * length * dvec[2] - 0.25 * sag)
            p2 = (p[0] + length * dvec[0], p[1] + length * dvec[1], p[2] + length * dvec[2] - sag)
            if spine:
                G.ribbon(V, F, [p, p2], width, mat_leaf, taper=0.9)
            else:
                G.ribbon(V, F, [p, p1, p2], width * (0.7 if dead else 1.0), mat_leaf, taper=0.8)


def date_bunch(V, F, top, az, rng, tall):
    """A bunch of dates: a stout stalk arching out of the crown between the lower leaves and
    down, and a mop of fruit-laden strands hanging from its end."""
    L = rng.uniform(0.7, 1.1) * min(1.0, 0.4 + tall)
    pts = G.curve((top[0], top[1], top[2] - 0.25), az, math.radians(rng.uniform(5, 25)), L, 1.1, 4,
                  lambda z: (0.0, 0.0))
    PAP.prism(V, F, pts, 0.035, 0.02, MAT_D_DRUPE, rng.uniform(0, 6.3))
    end = pts[-1]
    for k in range(rng.randint(9, 14)):
        a = az + rng.uniform(-1.2, 1.2)
        q = (end[0] + 0.05 * math.cos(a), end[1] + 0.05 * math.sin(a), end[2])
        G.ribbon(V, F, G.curve(q, a, -math.radians(rng.uniform(55, 85)), rng.uniform(0.35, 0.6),
                               0.2, 2, lambda z: (0.0, 0.0)),
                 rng.uniform(0.06, 0.09), MAT_D_DRUPE, taper=0.5)


def date_crown(V, F, top, h, d, npin, rng, scale, nfr, ndead, bunches):
    """One date-palm crown at ``top``: living fronds from erect in the centre to drooping below
    level outside, a skirt of ``ndead`` dead fronds hanging against the trunk, and ``bunches``
    bunches of dates hung between the lower leaves."""
    low = math.radians(-38.0 if h > 1.5 else 8.0)
    for i in range(nfr):
        t = (i + 0.5) / nfr
        el = math.radians(78.0) - t * (math.radians(78.0) - low) + math.radians(rng.uniform(-6, 6))
        az = i * 2.39996 + rng.uniform(-0.15, 0.15)
        L = d["frond_m"] * scale * rng.uniform(0.88, 1.08) * (0.78 + 0.22 * min(1.0, 2 * t))
        date_frond(V, F, top, az, el, L, d, npin, rng)
    reach = d["frond_m"] * scale
    hang = math.degrees(math.asin(min(1.0, 0.85 * max(h, 0.05) / reach)))
    for i in range(ndead):
        az = rng.uniform(0, 2 * math.pi)
        el = -math.radians(min(84.0, hang) * rng.uniform(0.8, 1.0))
        date_frond(V, F, (top[0], top[1], top[2] - 0.2), az, el, reach * rng.uniform(0.6, 0.8), d,
                   max(MIN_PINNAE // 2, npin // 3), rng, dead=True)
    for i in range(bunches):
        date_bunch(V, F, top, i * 2.39996 + rng.uniform(-0.3, 0.3), rng, h / max(1.0, d["trunk_m"]))


def date_palm(P, d, season, seed, name, npin, feet=None):
    """(V, F) for one date palm and its offshoots. Every stem, frond and leaf base comes from a
    generator keyed on the seed. ``feet``, a list, collects each stem's (base, crown)."""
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
        elif not sucker:                         # an offshoot that made its own trunk
            r = geo.uniform(0.45, 1.1)
            a = geo.uniform(0, 2 * math.pi)
            h = d["trunk_m"] * geo.uniform(0.3, 0.8)
        else:                                    # an offshoot at the foot, still trunkless
            r = geo.uniform(0.35, 1.0)
            a = geo.uniform(0, 2 * math.pi)
            h = geo.uniform(0.0, 0.5)
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        tilt = lean + math.radians(d["splay_deg"]) * (0.15 if st == 0 else 1.0) * geo.uniform(0.6, 1.2)
        taz = wind if st == 0 else a
        wig = (geo.uniform(0, 6.3), geo.uniform(0.0, 0.025))
        frng = random.Random(geo.random())
        if h > 0.5:
            pts, radii = trunk(V, F, base, h, d["trunk_d_m"] * (h / d["trunk_m"]) ** 0.15, tilt,
                               taz, wig, 0.3, MAT_D_BARK)
            top = pts[-1]
            leaf_bases(V, F, pts, radii, d["boots"], frng, MAT_D_BARK, 0.25, 0.075)
        else:
            top = (base[0], base[1], h)
        if feet is not None:
            feet.append((base, top))
        if sucker:                               # small fronds need fewer leaflets to read
            scale = frng.uniform(0.35, 0.6)
            nfr = max(4, int(d["fronds"] * frng.uniform(0.2, 0.35)))
            date_crown(V, F, top, h, d, max(10, int(npin * 0.4)), frng, scale, nfr, 0, 0)
            continue
        scale = 0.8 + 0.2 * (h / d["trunk_m"])
        bunches = d["bunches"] if (d["sex"] == "female" and st == 0) else 0
        date_crown(V, F, top, h, d, npin, frng, scale, d["fronds"] if st == 0 else int(d["fronds"] * 0.75),
                   d["dead"] if st == 0 else d["dead"] // 2, bunches)
    # A low frond's tips rest on the ground rather than through it; the engine sets the lowest
    # vertex on z = 0, so one tip below would lift the whole palm.
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


# ── doum palm ──────────────────────────────────────────────────────────────────────────────
def _fan(d):
    """The keys proclib_fanpalm.frond reads, from a doum draw."""
    return {k: d[k] for k in ("petiole_m", "blade_m", "trunk_d_m", "span_deg", "split", "keel",
                              "droop")}


SHORTEN = 0.68            # each doum segment above a fork is this share of the one below it
FORK_ON = 0.7             # the chance a branch above the first fork forks again, if it may


def doum_branch(V, F, base, ax, length, seg, d_m, forks, depth, plane, fork_deg, geo, crowns):
    """One doum trunk segment from ``base`` along unit ``ax``, ``length`` long, curving back
    towards upright as palm branches do. Then either a fork (always at the first; above it with
    FORK_ON chance while ``forks`` remain) into two branches ``seg`` long, each turned
    ``fork_deg`` degrees off this one in a plane square to the last fork's, or a crown tip,
    appended to ``crowns`` as (tip, axis, radius)."""
    n = max(2, min(8, int(length / 0.8) + 1))
    up = (0.0, 0.0, 1.0)
    pts, radii = [base], [0.5 * d_m * (1.25 if depth == 0 else 1.0)]
    p, a = base, ax
    for i in range(1, n + 1):
        a = G._norm(tuple(a[k] + (0.12 if depth == 0 else 0.2) * (up[k] - a[k]) for k in range(3)))
        p = tuple(p[k] + a[k] * length / n for k in range(3))
        pts.append(p)
        radii.append(0.5 * d_m * (1.0 - 0.05 * i / n))
    FP.tube(V, F, pts, radii, MAT_H_BARK)
    tip = pts[-1]
    if forks > 0 and (depth == 0 or geo.random() < FORK_ON):
        pl = _square(a, plane)
        nxt = G._cross(a, pl)                          # the next fork turns a quarter round
        for sgn in (-1.0, 1.0):
            child = _rot(a, tuple(sgn * c for c in pl), math.radians(fork_deg) * geo.uniform(0.8, 1.15))
            doum_branch(V, F, tip, child, seg * geo.uniform(0.85, 1.15), seg * SHORTEN,
                        d_m * geo.uniform(0.85, 0.92), forks - 1, depth + 1, nxt, fork_deg, geo,
                        crowns)
    else:
        crowns.append((tip, a, radii[-1]))


def doum_crown(V, F, tip, ax, rr, d, nseg, rng, nfr, ndead):
    """A small fan crown on a branch tip: a short collar of leaf bases, fans from erect to just
    below level, and ``ndead`` dead fans hanging under it."""
    collar = [tip, tuple(tip[k] + 0.6 * ax[k] for k in range(3))]
    leaf_bases(V, F, collar, [rr, rr], 1.0, rng, MAT_H_BARK, 0.22, 0.1)
    top = collar[-1]
    fan = _fan(d)
    low = math.radians(-32.0)                      # the oldest living fans droop below level
    for i in range(nfr):
        t = (i + 0.5) / nfr
        el = math.radians(80.0) - t * (math.radians(80.0) - low) + math.radians(rng.uniform(-6, 6))
        az = i * 2.39996 + rng.uniform(-0.15, 0.15)
        FP.frond(V, F, top, az, el, fan, nseg, rng, MAT_H_LEAF, MAT_H_STALK)
    for i in range(ndead):
        az = rng.uniform(0, 2 * math.pi)
        el = -math.radians(rng.uniform(55, 80))
        FP.frond(V, F, tip, az, el, fan, nseg, rng, MAT_H_DEAD, MAT_H_DEAD, dead=True)
    return top


def doum_bunch(V, F, top, az, rng):
    """A cluster of doum fruit: a stalk arching out from among the leaf bases and down, and
    15-24 egg-shaped fruits hanging round its end."""
    pts = G.curve((top[0], top[1], top[2] - 0.35), az, math.radians(rng.uniform(0, 20)),
                  rng.uniform(0.5, 0.8), 1.2, 3, lambda z: (0.0, 0.0))
    PAP.prism(V, F, pts, 0.02, 0.012, MAT_H_STALK, rng.uniform(0, 6.3))
    end = pts[-1]
    for k in range(rng.randint(15, 24)):
        a = rng.uniform(0, 2 * math.pi)
        rad = rng.uniform(0.02, 0.16)
        c = (end[0] + rad * math.cos(a), end[1] + rad * math.sin(a),
             end[2] - rng.uniform(0.0, 0.35) - 0.5 * rad)
        octa(V, F, c, rng.uniform(0.03, 0.04), MAT_H_DRUPE, stretch=1.35)


def doum_palm(P, d, season, seed, name, nseg, feet=None):
    """(V, F) for one doum palm, its clustered stems and suckers. ``feet``, a list, collects each
    stem's (base, first crown tip, number of crowns); a sucker's is (base, base, 0)."""
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    wind = geo.uniform(0, 2 * math.pi)
    lean = math.radians(d["lean_deg"])
    for st in range(d["stems"] + d["suckers"]):
        sucker = st >= d["stems"]
        frng = random.Random(geo.random())
        if sucker:                              # a trunkless rosette of fans at the foot
            a, r = geo.uniform(0, 2 * math.pi), geo.uniform(0.5, 1.4)
            base = (math.cos(a) * r, math.sin(a) * r, 0.0)
            small = dict(d, petiole_m=d["petiole_m"] * 0.6, blade_m=d["blade_m"] * 0.7)
            nfr = max(4, int(d["fronds"] * frng.uniform(0.35, 0.6)))
            for i in range(nfr):
                t = (i + 0.5) / nfr
                el = math.radians(78.0 - 58.0 * t + frng.uniform(-6, 6))
                FP.frond(V, F, base, i * 2.39996, el, _fan(small), nseg, frng, MAT_H_LEAF, MAT_H_STALK)
            if feet is not None:
                feet.append((base, base, 0))
            continue
        if st == 0:
            r, a, H, forks = 0.0, 0.0, d["trunk_m"], d["forks"]
        else:
            r, a = geo.uniform(0.4, 1.0), geo.uniform(0, 2 * math.pi)
            H, forks = d["trunk_m"] * geo.uniform(0.45, 0.85), max(0, d["forks"] - geo.randint(0, 1))
        base = (math.cos(a) * r, math.sin(a) * r, 0.0)
        taz = wind if st == 0 else a
        tilt = lean + math.radians(d["splay_deg"]) * (0.15 if st == 0 else 1.0) * geo.uniform(0.6, 1.2)
        ax = (math.sin(tilt) * math.cos(taz), math.sin(tilt) * math.sin(taz), math.cos(tilt))
        # The first segment reaches the first fork at ``fork_at`` of the height; the segments
        # above it shrink by SHORTEN a fork, sized so that a branch that forks every time it may
        # ends its crown near H (the 0.9 allows for the fork angles).
        tail = sum(SHORTEN ** k for k in range(forks))
        first = H * d["fork_at"] if forks else H - 0.6
        seg = (H - 0.6 - first) / (0.9 * tail) if forks else 0.0
        pa = geo.uniform(0, math.pi)
        crowns = []
        doum_branch(V, F, base, ax, first, seg, d["trunk_d_m"] * (1.0 if st == 0 else 0.85),
                    forks, 0, (math.cos(pa), math.sin(pa), 0.0), d["fork_deg"], geo, crowns)
        female = d["sex"] == "female"
        for ci, (tip, cax, rr) in enumerate(crowns):
            crng = random.Random(frng.random())
            top = doum_crown(V, F, tip, cax, rr, d, nseg, crng, d["fronds"], d["dead"])
            if female:
                for b in range(d["bunches"]):
                    doum_bunch(V, F, top, crng.uniform(0, 2 * math.pi), crng)
        if feet is not None:
            feet.append((base, crowns[0][0], len(crowns)))
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


# ── layout ─────────────────────────────────────────────────────────────────────────────────
def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one palm: one template placed once at the origin.
    A date palm's leaflet pairs, or a doum's segments per fan, are cut until it fits FILL of
    ``budget``."""
    P = PATCHES[name]
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    if P["builder"] == "datepalm":
        make, knob, floor = date_palm, "pinnae", MIN_PINNAE
    else:
        make, knob, floor = doum_palm, "segments", MIN_SEGMENTS
    n = d[knob]
    for _ in range(60):
        worst = len(make(P, d, season, seed, name, n)[1])
        if worst <= FILL * budget or n <= floor:
            break
        n = max(floor, min(n - 1, int(n * FILL * budget / worst)))
    if worst > FILL * budget:
        raise ValueError("%s s%d: %d triangles even at %d %s; raise the budget"
                         % (name, seed, worst, n, knob))
    V, F = make(P, d, season, seed, name, n)
    d[knob + "_used"] = n
    rad = max(math.hypot(v[0], v[1]) for v in V)
    return {"params": d, "templates": {"palm": (V, F)}, "copies": [("palm", EYE)],
            "tris": len(F), "radius_m": rad, "height_m": max(v[2] for v in V)}
