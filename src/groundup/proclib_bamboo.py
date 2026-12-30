"""Bamboo and rattan for proclib: a clumping bamboo and a climbing rattan, one plant a
variant, culm by culm and leaflet by leaflet.

A proclib preset names an entry here through ``"patch"``. Both ride the patch path that
proclib_patch.py opened: that module merges ``PATCHES`` below into its own and
hands ``layout`` to this one for any entry whose ``"builder"`` is in ``BUILDERS``. The engine then
bakes the plant like the sago palm (proclib_sagopalm.py). The round tube comes from
proclib_fanpalm.py, the curve and ribbon from proclib_grass.py and the three-sided stalk
from proclib_papyrus.py.

Why not Infinigen's bamboo. ``treeconfigs.bamboo_tree`` was the obvious starting point. It
is one culm: a straight trunk with short side shoots and Infinigen's generic leaf cards, no clump,
no arching tops and no culm sheaths; and its tree genome realises a million-triangle mesh that a
40k budget decimates to a green blob. A clumping bamboo reads by its fountain of culms and the
feathery sprays along their arching tops, so it is drawn here directly. Infinigen has no rattan.

Two entries:
  bamboo   A sympodial (clumping) bamboo of Java's kept forest and steep flanks: Gigantochloa
           apus (bambu tali) and Dendrocalamus asper (bambu betung), the building and cordage
           bamboos of the Sunda islands. A tight clump of culms that rise
           straight from the foot, splay outward and arch over at the top, the lower third bare
           and the upper culm in alternate branch clusters carrying sprays of long lanceolate
           leaves. A few dead, straw-coloured culms (some snapped) stand in the clump, and new
           shoots in their brown sheaths come up at its edge.
  rattan   A clustering climbing rattan, Calamus (C. manan, C. caesius and their kin), the cane of
           the uplands' kept forest and the Sundaland cordage. Climbing stems rise from a clump at the foot of a host
           tree, lean in on its trunk and climb it, bare yellowish cane below and the leafy top in
           spiny sheaths; each pinnate leaf ends in a cirrus, the hooked whip a rattan climbs by.
           Juvenile rosettes of spiny leaves sit at the foot, and some stems lie in a loop of slack
           cane on the ground before they rise, the coil a rattan leaves when it slips down.
           THE HOST IS NOT DRAWN: the stems climb a column of radius ``host_r_m`` round the
           variant's own origin (z axis), so a scene places a rattan at a tree's foot, its origin
           on the trunk's axis. Placement is the caller's, not this module's.

Units are metres, z up, base on z = 0. Each range is drawn once per variant.

Bamboo:
  culms        living culms in the clump (the tallest is height_m; the rest 0.45-1.0 of it)
  clump_r_m    radius of the clump's foot
  height_m     the tallest culm, foot to tip along the culm
  culm_d_m     the thickest culm's diameter at the foot
  splay_deg    how far the outermost culms lean out (the inner ones less)
  arch         how far a culm bends over by its tip, as a share of a right angle
  bare         share of each culm, from the foot, with no branches
  branches     the most branch clusters a culm carries, one every ~0.8 m of its branched part
  branch_m     the longest branch (mid-culm); shorter near the tip
  leaves       leaves per branch (cut first to fit the budget; each leaf then widens to cover)
  leaf_m       leaf length
  leaf_w_m     leaf width
  dead         dead culms, straw-coloured, leafless, a share of them snapped
  shoots       new shoots at the clump's edge, cones in their brown sheaths
  lean_deg     the whole clump's lean

Rattan:
  stems        climbing stems (the tallest reaches climb_m)
  juveniles    rosettes at the foot, not yet climbing
  host_r_m     radius of the (undrawn) host trunk the stems climb
  foot_m       distance of the clump's foot from the host's axis
  climb_m      height the tallest stem reaches; the others 0.4-0.95 of it
  cane_d_m     bare cane diameter (the sheathed top is about twice it)
  leafy_m      length of each stem's leafy, sheathed top
  leaves       leaves on a stem's leafy top
  leaf_m       leaf length, sheath to last leaflet
  cirrus_m     the whip past the last leaflet
  pinnae       leaflet pairs per leaf (cut first to fit the budget)
  pinna_m      the longest leaflet
  pinna_w_m    its width
  spiral       turns a stem makes round the host on the way up
  loop         share of stems that lie in a coil of slack cane on the ground first
  lean_deg     how far the climbing column leans off vertical (the host's own lean)

What the parameters rest on (and proclib_refs/bamboo.json and rattan.json for
the photos):
  - Gigantochloa apus: densely tufted, culms 8-22 m, 4-13 cm across, erect with drooping tips,
    internodes 20-60 cm, branches from the mid-culm up in clusters with a dominant central one;
    leaf blades 13-49 x 2-9 cm. Dendrocalamus asper: culms 20-30 m, 8-20 cm across, the tips
    arching, the lower culm bare of branches; leaves 10-30 x 1-3 cm. Culm sheaths brown-hairy,
    caducous; new shoots dark in their sheaths (Dransfield & Widjaja 1995, Plant Resources of
    South-East Asia 7: Bamboos, PROSEA/Backhuys; Widjaja 2001, Identikit jenis-jenis bambu di
    Jawa, LIPI). The height is held to 10-20 m: a cut and tended clump of a kept forest.
  - Calamus manan: single-stemmed giant rattan, cane 3-8 cm without sheaths, to over 100 m;
    C. caesius: clustering, cane ~1 cm, 2.5 cm with sheaths. Leaves cirrate, 1.5-4 m with a cirrus
    of 1-2 m armed with grapnel spines, leaflets linear, regularly arranged, 25-45 cm; sheaths
    spiny; old stems shed their sheaths to leave the bare cane; climbing stems often lie in
    coils on the ground below the host (Dransfield & Manokaran 1993, Plant Resources of
    South-East Asia 6: Rattans, PROSEA/Pudoc; Dransfield 1979, A manual of the rattans of the
    Malay Peninsula, Malayan Forest Records 29). The climb is held to 7-18 m, the height of the
    host's crown, and the long cane above it, which runs through the canopy tree to tree, is not
    drawn: from the ground the cane disappears into the host's crown.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_grass as G      # noqa: E402  (stdlib only; never imports the patch module)
import proclib_papyrus as PAP  # noqa: E402  (stdlib only; never imports the patch module)
import proclib_fanpalm as FP   # noqa: E402  (stdlib only; never imports the patch module)

FILL = 0.95               # a plant aims at most this share of the budget
MIN_LEAVES = 3            # thinning never takes a bamboo branch below this many leaves
MIN_PINNAE = 8            # nor a rattan leaf below this many leaflet pairs
BUILDERS = ("bamboo", "rattan")

# Material names. proclib.FOLIAGE_WORDS puts "leaf" in slot 1; culm, branch and cane keep
# slot 0 (the bamboo's wood colour is its green culm). ``accents`` move the faces whose name holds
# the word to d5a_slot1.<word>. Never "fruit" or "berry": those are drop words.
MAT_CULM, MAT_BRANCH, MAT_BLEAF, MAT_BDEAD, MAT_SHEATH = (
    "bamboo_culm", "bamboo_branch", "bamboo_leaf", "bamboo_culm_dead", "bamboo_sheath")
MAT_CANE, MAT_RLEAF, MAT_RSTALK, MAT_RDEAD = (
    "rattan_cane", "rattan_leaf", "rattan_leaf_stalk", "rattan_leaf_dead")
BAMBOO_MATS = (MAT_CULM, MAT_BRANCH, MAT_BLEAF, MAT_BDEAD, MAT_SHEATH)
RATTAN_MATS = (MAT_CANE, MAT_RLEAF, MAT_RSTALK, MAT_RDEAD)
MATS = BAMBOO_MATS + RATTAN_MATS
PROCLIB_BUILDER = True   # proclib_patch.py finds this module by this line

# Colours are linear RGB, matched by eye to the reference photos. Both are evergreen and the wet
# tropics are aseasonal: one season each, which the engine asks for as "summer".
PATCHES = {
    "bamboo": {
        "builder": "bamboo",
        "culms": (24, 40), "clump_r_m": (0.7, 1.4), "height_m": (11.0, 19.0),
        "culm_d_m": (0.08, 0.14), "splay_deg": (3.0, 10.0), "arch": (0.55, 1.05),
        "bare": (0.3, 0.45), "branches": (12, 20), "branch_m": (1.0, 2.0), "leaves": (40, 60),
        "leaf_m": (0.28, 0.42), "leaf_w_m": (0.04, 0.065), "dead": (2, 5), "shoots": (1, 4),
        "lean_deg": (0.0, 6.0),
        "colors": {"summer": {"wood": [0.11, 0.15, 0.05], "foliage": [0.08, 0.17, 0.035]}},
        "accents": {"dead": [0.30, 0.24, 0.12], "sheath": [0.16, 0.10, 0.05]},
        "seasons": {"summer": {}},
    },
    "rattan": {
        "builder": "rattan",
        "stems": (2, 5), "juveniles": (1, 3), "host_r_m": (0.25, 0.45), "foot_m": (0.8, 1.8),
        "climb_m": (7.0, 18.0), "cane_d_m": (0.02, 0.04), "leafy_m": (4.0, 7.5),
        "leaves": (14, 22), "leaf_m": (1.6, 2.8), "cirrus_m": (0.8, 1.8), "pinnae": (20, 30),
        "pinna_m": (0.35, 0.5), "pinna_w_m": (0.04, 0.06), "spiral": (0.0, 0.6),
        "loop": (0.0, 0.6), "lean_deg": (0.0, 8.0),
        "colors": {"summer": {"wood": [0.24, 0.19, 0.10], "foliage": [0.05, 0.12, 0.03]}},
        "accents": {"dead": [0.22, 0.15, 0.08], "stalk": [0.09, 0.11, 0.045]},
        "seasons": {"summer": {}},
    },
}
RANGES = {
    "bamboo": ("culms", "clump_r_m", "height_m", "culm_d_m", "splay_deg", "arch", "bare",
               "branches", "branch_m", "leaves", "leaf_m", "leaf_w_m", "dead", "shoots",
               "lean_deg"),
    "rattan": ("stems", "juveniles", "host_r_m", "foot_m", "climb_m", "cane_d_m", "leafy_m",
               "leaves", "leaf_m", "cirrus_m", "pinnae", "pinna_m", "pinna_w_m", "spiral", "loop",
               "lean_deg"),
}
REQUIRED = ("builder", "colors", "accents", "seasons")
NOWHERE = lambda z: (0.0, 0.0)   # noqa: E731  (G.curve's comb: no wind shift)


def draw(rng, P):
    out = {}
    for k in RANGES[P["builder"]]:
        lo, hi = P[k]
        out[k] = rng.randint(lo, hi) if isinstance(lo, int) else rng.uniform(lo, hi)
    return out


def _at(pts, t):
    """The point and unit tangent ``t`` of the way along a polyline (by index)."""
    n = len(pts) - 1
    x = max(0.0, min(1.0, t)) * n
    k = min(n - 1, int(x))
    f = x - k
    p = tuple(pts[k][q] + (pts[k + 1][q] - pts[k][q]) * f for q in range(3))
    return p, G._norm(tuple(pts[k + 1][q] - pts[k][q] for q in range(3)))


def _azel(v):
    v = G._norm(v)
    return math.atan2(v[1], v[0]), math.asin(max(-1.0, min(1.0, v[2])))


# ---------------------------------------------------------------------------------------------
# Bamboo


def bamboo_leafspray(V, F, p, az, d, nleaf, rng, widen):
    """A spray of ``nleaf`` leaves fanned from point ``p`` round azimuth ``az``: each a tapering
    ribbon pointing out and hanging down, the bamboo's drooping leaf."""
    # One triangle a leaf (a two-point ribbon): a lanceolate blade at a scatter's distance, and
    # the budget goes into the number of leaves, which is what makes the spray read as a mass.
    for j in range(nleaf):
        a = az + (j - 0.5 * (nleaf - 1)) * rng.uniform(0.3, 0.5) + rng.uniform(-0.2, 0.2)
        el = math.radians(rng.uniform(-60.0, 0.0))
        L = d["leaf_m"] * rng.uniform(0.75, 1.1)
        G.ribbon(V, F, [p, tuple(p[k] + L * FP._dir(a, el)[k] for k in range(3))],
                 d["leaf_w_m"] * widen, MAT_BLEAF, taper=1.0)


def culm_curve(base, az, tilt, L, arch, n):
    """A culm's points: straight up the bole at ``tilt`` off vertical, bending over only in its
    upper part (the bend grows as t cubed), by ``arch`` of a right angle at the tip."""
    pts = [base]
    x, y, z = base
    seg = L / n
    ca, sa = math.cos(az), math.sin(az)
    for i in range(1, n + 1):
        t = (i - 0.5) / n
        e = (math.pi / 2 - tilt) - arch * (math.pi / 2) * t ** 3
        x += seg * math.cos(e) * ca
        y += seg * math.cos(e) * sa
        z += seg * math.sin(e)
        pts.append((x, y, max(0.002, z)))
    return pts


def bamboo_culm(V, F, base, h, r0, az_out, tilt, arch, d, nleaf, rng, dead=False, snap=None):
    """One culm from ``base``: a tapering tube leaning ``tilt`` out towards ``az_out`` and arching
    over by ``arch``, branch clusters alternating up the culm above the bare foot, each branch a
    thin stalk carrying leaf sprays along its outer part. A dead culm is bare and may be snapped
    at ``snap`` of its length."""
    n = max(8, min(16, int(h / 1.1)))
    L = h * (snap if snap else 1.0)
    pts = culm_curve(base, az_out, tilt, L, arch * (snap or 1.0) ** 3, n)
    radii = [r0 * (1.0 - 0.65 * (i / n) * (snap or 1.0)) for i in range(n + 1)]
    FP.tube(V, F, pts, radii, MAT_BDEAD if dead else MAT_CULM, sides=6)
    if dead:
        return
    # A branch cluster at every other node of the branched part (internodes ~0.3-0.5 m), up to
    # ``branches`` of them.
    nb = max(3, min(d["branches"], int((1.0 - d["bare"]) * h / 0.8)))
    widen = min(2.0, d["leaves"] / float(nleaf))
    side = rng.uniform(0, 2 * math.pi)
    for i in range(nb):
        t = d["bare"] + (0.98 - d["bare"]) * (i + 0.5) / nb
        p, ax = _at(pts, t)
        cax, cel = _azel(ax)
        side += math.pi + rng.uniform(-0.7, 0.7)          # alternate, a little twisted
        # A branch leaves the culm at 20-50 degrees up from horizontal; where the culm arches
        # over, it goes down with it.
        el = math.radians(rng.uniform(20.0, 50.0)) + min(0.0, cel - math.radians(60.0))
        u = (t - d["bare"]) / (1.0 - d["bare"])
        bl = d["branch_m"] * (0.45 + 0.55 * math.sin(math.pi * (0.2 + 0.7 * u))) \
            * (h / d["height_m"]) ** 0.5 * rng.uniform(0.8, 1.15)
        bpts = G.curve(p, side, el, bl, 0.45, 2, NOWHERE)
        PAP.prism(V, F, bpts, 0.12 * r0, 0.03 * r0, MAT_BRANCH, rng.uniform(0, 6.3))
        # Leaves in sprays along the branch's outer part, and a few at the node itself on the
        # cluster's short secondary branchlets.
        nnode = max(1, nleaf // 5)
        rest = nleaf - nnode
        for s in range(5):
            q, bax = _at(bpts, 0.2 + 0.2 * s)
            baz, _ = _azel(bax)
            bamboo_leafspray(V, F, q, baz + rng.uniform(-0.6, 0.6), d,
                             rest // 5 + (1 if s < rest % 5 else 0), rng, widen)
        bamboo_leafspray(V, F, bpts[0], side + rng.uniform(-1.2, 1.2), d, nnode, rng, widen)


def bamboo_shoot(V, F, base, h, r0, rng):
    """A new shoot: a cone wrapped in brown sheaths, its tip just turning."""
    pts = G.curve(base, rng.uniform(0, 6.3), math.radians(rng.uniform(80, 88)), h, 0.05, 3,
                  NOWHERE)
    PAP.prism(V, F, pts, r0, 0.08 * r0, MAT_SHEATH, rng.uniform(0, 6.3))
    for i in range(3):                                   # the loose sheath blades at the tip
        p, _ = _at(pts, 0.55 + 0.15 * i)
        G.ribbon(V, F, G.curve(p, rng.uniform(0, 6.3), math.radians(60), 0.2 * h, 0.4, 2,
                               NOWHERE), 0.6 * r0, MAT_SHEATH, taper=0.95)


def bamboo(P, d, season, seed, name, nleaf, feet=None):
    """(V, F) for one clump. Every culm, branch and leaf comes from a generator keyed on the
    seed. ``feet``, a list, collects each living culm's (base, tip)."""
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    geo = random.Random("%s/plant/%d" % (name, seed))
    V, F = [], []
    lean = math.radians(d["lean_deg"])
    wind = geo.uniform(0, 2 * math.pi)
    R = d["clump_r_m"]
    total = d["culms"] + d["dead"]
    order = list(range(total))
    geo.shuffle(order)
    dead_ids = set(order[:d["dead"]])
    for c in range(total):
        # Culms fill the clump's foot on a sunflower spiral, the youngest outside.
        rr = R * math.sqrt((c + 0.5) / total) * geo.uniform(0.85, 1.05)
        a = c * 2.39996 + geo.uniform(-0.2, 0.2)
        base = (math.cos(a) * rr, math.sin(a) * rr, 0.0)
        out = rr / R
        tilt = math.radians(d["splay_deg"]) * (0.25 + 0.75 * out) * geo.uniform(0.7, 1.2)
        # The clump's lean pulls every culm the same way; add it as a tilt towards ``wind``.
        vx = math.sin(tilt) * math.cos(a) + math.sin(lean) * math.cos(wind)
        vy = math.sin(tilt) * math.sin(a) + math.sin(lean) * math.sin(wind)
        az_out = math.atan2(vy, vx)
        tilt_all = math.asin(min(0.9, math.hypot(vx, vy)))
        h = d["height_m"] * (1.0 if c == 0 else geo.uniform(0.45, 1.0) * (1.05 - 0.25 * out))
        h = min(h, d["height_m"])
        r0 = 0.5 * d["culm_d_m"] * (h / d["height_m"]) ** 0.6
        crng = random.Random(geo.random())
        if c in dead_ids:
            snap = crng.uniform(0.25, 0.7) if crng.random() < 0.5 else None
            bamboo_culm(V, F, base, h, r0, az_out, tilt_all, d["arch"] * 0.6, d, nleaf, crng,
                        dead=True, snap=snap)
            continue
        bamboo_culm(V, F, base, h, r0, az_out, tilt_all, d["arch"] * crng.uniform(0.8, 1.2), d,
                    nleaf, crng)
        if feet is not None:
            feet.append((base, h))
    srng = random.Random(geo.random())
    for s in range(d["shoots"]):
        a = srng.uniform(0, 2 * math.pi)
        rr = R * srng.uniform(0.95, 1.25)
        bamboo_shoot(V, F, (math.cos(a) * rr, math.sin(a) * rr, 0.0), srng.uniform(0.3, 1.6),
                     0.5 * d["culm_d_m"] * srng.uniform(0.9, 1.2), srng)
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


# ---------------------------------------------------------------------------------------------
# Rattan


def rattan_leaf(V, F, base, az, el, L, d, npin, rng, cirrus=True, dead=False):
    """One cirrate leaf from ``base`` along (az, el): a three-sided spiny rachis arching over,
    ``npin`` leaflet pairs in one plane along it, and past the last pair the cirrus, a thin whip
    that runs on and arches down. A juvenile's leaf has no cirrus; a dead leaf hangs folded."""
    droop = (0.6 if dead else 0.45) * rng.uniform(0.85, 1.2)
    pts = G.curve(base, az, el, L, droop, 5, NOWHERE)
    mat_stalk = MAT_RDEAD if dead else MAT_RSTALK
    mat_leaf = MAT_RDEAD if dead else MAT_RLEAF
    PAP.prism(V, F, pts, 0.012 * (L / 2.0) + 0.006, 0.004, mat_stalk, rng.uniform(0, 6.3))
    widen = min(2.2, d["pinnae"] / float(npin))
    t0 = 0.15
    for i in range(npin):
        t = t0 + (1.0 - t0) * (i + 0.5) / npin
        u = (t - t0) / (1.0 - t0)
        p, ax = _at(pts, t)
        side = G._norm(G._cross(ax, (0.0, 0.0, 1.0)))
        length = d["pinna_m"] * (0.5 + 0.5 * math.sin(math.pi * (0.1 + 0.8 * u))) \
            * (L / 1.8) ** 0.4 * rng.uniform(0.9, 1.08)
        fwd = math.radians(50.0 if not dead else 15.0) + rng.uniform(-0.08, 0.08)
        for sgn in (-1.0, 1.0):
            dv = tuple(math.cos(fwd) * ax[k] + sgn * math.sin(fwd) * side[k] for k in range(3))
            sag = length * (0.45 if not dead else 0.7)
            p1 = tuple(p[k] + 0.5 * length * dv[k] for k in range(3))
            p1 = (p1[0], p1[1], p1[2] - 0.2 * sag)
            p2 = (p[0] + length * dv[0], p[1] + length * dv[1], p[2] + length * dv[2] - sag)
            G.ribbon(V, F, [p, p1, p2], d["pinna_w_m"] * widen * (0.6 if dead else 1.0),
                     mat_leaf, taper=0.85)
    if cirrus and not dead:
        tip, tax = _at(pts, 1.0)
        caz, cel = _azel(tax)
        cpts = G.curve(tip, caz + rng.uniform(-0.3, 0.3), cel + math.radians(rng.uniform(5, 25)),
                       d["cirrus_m"] * (L / d["leaf_m"]) * rng.uniform(0.8, 1.15), 0.5, 3, NOWHERE)
        PAP.prism(V, F, cpts, 0.004, 0.0015, MAT_RSTALK, rng.uniform(0, 6.3))


def _climb_path(foot, H, d, rng, loop):
    """A climbing stem's path: out of the clump at ``foot``, perhaps a loop of slack cane on the
    ground, in to the host's trunk, then up it with a slow spiral and kinks where the cirri
    caught, to ``H``. Ends with the leafy top bending out of the column."""
    rh = d["host_r_m"]
    lean = math.radians(d["lean_deg"])
    lean_az = d["_lean_az"]
    pts = [foot]
    a0 = math.atan2(foot[1], foot[0])
    if loop:
        # A coil of slack cane on the ground beside the foot: one round, 0.6-1.2 m across.
        rc = rng.uniform(0.3, 0.6)
        cx, cy = foot[0] + math.cos(a0) * rc, foot[1] + math.sin(a0) * rc
        for k in range(1, 9):
            phi = a0 + math.pi + 2 * math.pi * k / 8
            pts.append((cx + math.cos(phi) * rc, cy + math.sin(phi) * rc, 0.03 + 0.02 * k / 8))
    # In to the trunk, rising: it meets the bark at 1-3 m.
    meet = rng.uniform(1.0, 3.0)
    a = a0 + rng.uniform(-0.4, 0.4)
    reach = rh + 1.5 * d["cane_d_m"]
    last = pts[-1]
    for k in range(1, 4):
        f = k / 3.0
        tx, ty = math.cos(a) * reach, math.sin(a) * reach
        pts.append((last[0] + (tx - last[0]) * f, last[1] + (ty - last[1]) * f,
                    last[2] + (meet - last[2]) * f ** 1.4))
    # Up the trunk.
    turns = d["spiral"] * rng.uniform(0.5, 1.5) * rng.choice((-1, 1))
    n = max(4, int((H - meet) / 0.9))
    for k in range(1, n + 1):
        f = k / float(n)
        z = meet + (H - meet) * f
        phi = a + 2 * math.pi * turns * f + 0.12 * math.sin(7.0 * f + rng.random())
        off = math.tan(lean) * z
        r = reach + rng.uniform(0.0, 0.12)            # kinks: the cane stands off the bark
        pts.append((math.cos(phi) * r + math.cos(lean_az) * off,
                    math.sin(phi) * r + math.sin(lean_az) * off, z))
    return pts, phi


def rattan(P, d, season, seed, name, npin, feet=None):
    """(V, F) for one rattan clump with its climbing stems. ``feet``, a list, collects each
    climbing stem's (foot, top)."""
    if season not in P["seasons"]:
        raise ValueError("patch %r has no season %r" % (name, season))
    geo = random.Random("%s/plant/%d" % (name, seed))
    d = dict(d)
    d["_lean_az"] = geo.uniform(0, 2 * math.pi)
    V, F = [], []
    ca = geo.uniform(0, 2 * math.pi)                     # which side of the host the clump is
    cfoot = (math.cos(ca) * d["foot_m"], math.sin(ca) * d["foot_m"])
    for s in range(d["stems"]):
        srng = random.Random(geo.random())
        H = d["climb_m"] * (1.0 if s == 0 else srng.uniform(0.4, 0.95))
        foot = (cfoot[0] + srng.uniform(-0.25, 0.25), cfoot[1] + srng.uniform(-0.25, 0.25), 0.0)
        loop = srng.random() < d["loop"]
        pts, phi = _climb_path(foot, H, d, srng, loop)
        leafy = min(d["leafy_m"], 0.6 * H)
        zcut = H - leafy
        cut = next(i for i, p in enumerate(pts) if p[2] >= zcut)
        cane = pts[:cut + 1]
        rc = 0.5 * d["cane_d_m"]
        FP.tube(V, F, cane, [rc] * len(cane), MAT_CANE, sides=5)
        # The leafy top: it leaves the column, bending outward away from the host, in its sheaths.
        top = cane[-1]
        out = (math.cos(phi), math.sin(phi), 0.0)
        tpts = [top]
        for k in range(1, 5):
            f = k / 4.0
            tpts.append((top[0] + out[0] * leafy * 0.45 * f ** 1.3,
                         top[1] + out[1] * leafy * 0.45 * f ** 1.3, top[2] + leafy * f * 0.9))
        FP.tube(V, F, tpts, [rc * 2.0 * (1.0 - 0.4 * k / 4.0) for k in range(5)], MAT_RSTALK,
                sides=5)
        if feet is not None:
            feet.append((foot, tpts[-1]))
        nl = d["leaves"]
        for i in range(nl):
            t = (i + 0.5) / nl
            p, _ = _at(tpts, t)
            az = phi + i * 2.39996 * 0.5 + srng.uniform(-0.4, 0.4)
            # Against the trunk a leaf turns out from it, never in through the host.
            dz = az - phi
            az = phi + math.atan2(math.sin(dz), math.cos(dz)) * 0.8
            el = math.radians(srng.uniform(-5.0, 40.0)) + 0.3 * t
            L = d["leaf_m"] * srng.uniform(0.8, 1.1) * (0.7 + 0.3 * t)
            rattan_leaf(V, F, p, az, el, L, d, npin, srng)
        for i in range(srng.randint(1, 2)):            # a dead leaf hanging under the crown
            p, _ = _at(tpts, 0.05)
            rattan_leaf(V, F, p, phi + srng.uniform(-1.0, 1.0), -math.radians(srng.uniform(30, 60)),
                        d["leaf_m"] * 0.7, d, max(MIN_PINNAE // 2, npin // 3), srng, dead=True)
    jrng = random.Random(geo.random())
    for j in range(d["juveniles"]):
        a = jrng.uniform(0, 2 * math.pi)
        r = jrng.uniform(0.3, 1.0)
        base = (cfoot[0] + math.cos(a) * r, cfoot[1] + math.sin(a) * r, 0.0)
        nl = jrng.randint(4, 7)
        for i in range(nl):
            rattan_leaf(V, F, base, i * 2.39996 + jrng.uniform(-0.2, 0.2),
                        math.radians(jrng.uniform(40, 70)), d["leaf_m"] * jrng.uniform(0.45, 0.7),
                        d, max(MIN_PINNAE, int(npin * 0.7)), jrng, cirrus=False)
    V = [(v[0], v[1], max(0.0, v[2])) for v in V]
    return V, F


# ---------------------------------------------------------------------------------------------


def plant(P, d, season, seed, name, k, feet=None):
    """Either builder, with ``k`` its thinning knob: leaves per bamboo branch, or leaflet pairs
    per rattan leaf."""
    fn = bamboo if P["builder"] == "bamboo" else rattan
    return fn(P, d, season, seed, name, k, feet=feet)


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape for one plant: one template, placed once at the origin.
    The knob (leaves per branch, or leaflet pairs per leaf) is cut until the plant fits FILL of
    ``budget``."""
    P = PATCHES[name]
    d = draw(random.Random("%s/geometry/%d" % (name, seed)), P)
    knob, floor = ("leaves", MIN_LEAVES) if P["builder"] == "bamboo" else ("pinnae", MIN_PINNAE)
    k = d[knob]
    for _ in range(60):
        worst = len(plant(P, d, season, seed, name, k)[1])
        if worst <= FILL * budget or k <= floor:
            break
        k = max(floor, min(k - 1, int(k * FILL * budget / worst)))
    if worst > FILL * budget:
        raise ValueError("%s s%d: %d triangles even at %d %s; raise the budget"
                         % (name, seed, worst, k, knob))
    V, F = plant(P, d, season, seed, name, k)
    d[knob + "_used"] = k
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    rad = max(math.hypot(v[0], v[1]) for v in V)
    return {"params": d, "templates": {"plant": (V, F)}, "copies": [("plant", eye)],
            "tris": len(F), "radius_m": rad, "height_m": max(v[2] for v in V)}
