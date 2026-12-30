"""Species skeletons for proclib's Infinigen engine: conifers Infinigen has no config for,
and broadleaves (``"form": "broadleaf"``, ``broadleaf(params, season)``; the birch).

Infinigen's ``treeconfigs.pine_tree`` is the only conifer it ships, and it is not
gin-configurable: its height, crown shape and branch angles are literals inside the function.
So a species is a parameter dict, **one file per species in species/<name>.py**
(``PARAMS = {...}``; see ``_load_species`` below and the directory's README: add or
retune a species there, never in this module), and ``conifer(params)`` builds the same
``(tree_kargs, twig_kargs, leaf_kargs)`` triple pine_tree returns, from those parameters. A
preset names one with ``"species": "<name>"``. proclib.py passes it in the job, and the
engine calls ``patch(generate_module, name)``. That replaces Infinigen's
``random_species`` with one that returns this skeleton and its leaf type, so TreeFactory
builds it with Infinigen's own twigs, needles, bark and skinning.

``SPECIES = {name: (fn, leaf_type)}``: ``fn()`` takes no arguments and draws every random
number from ``np.random``, which Infinigen has already seeded with the variant's seed
(FixedSeed in TreeFactory.__init__), so a seed gives the same tree every time.

Importable without numpy or bpy (proclib.py reads ``PARAMS`` in the system Python to
validate a preset and record the parameters in the sidecar). numpy, bpy and Infinigen are
imported inside ``conifer``, which runs only in Infinigen's venv.

Units: Infinigen's skeleton unit is 0.35 m (GenericTreeFactory.scale). Parameters here are
in metres and radians and are converted by ``conifer``.

The parameters (every range is (lo, hi), drawn uniformly per variant):
  height_m      trunk length, metres
  bole          bare-bole share of the height (no live branches below it)
  crown_ratio   longest branch (at the crown base) as a share of the height: crown width is
                about twice this
  crown_exp     branch length against height in the crown, L = Lmax * (1 - f) ** crown_exp,
                f = 0 at the crown base, 1 at the top: 1 a straight cone, below 1 a column
                with a blunt top, above 1 a concave spire
  whorl_m       trunk distance between whorls, metres
  per_whorl     branches per whorl
  angle         a branch's start angle from the trunk at the top and at the crown base,
                radians (pi/2 horizontal, more than pi/2 pointing down)
  droop         downward pull along each branch, at the top and at the crown base
  tip_up        upward pull on each branch (with a downward start it gives the Norway
                spruce's descending-then-upturned limb)
  club          (share of the height, gain): branches above that share are this much
                longer, the black spruce's dense club top; gain 1 for none
  lean_deg      trunk lean from vertical, degrees, at a random azimuth
  wander        trunk path noise (pine_tree uses 0.1)
  twig_depth    how far in from the branch tips twigs are placed (pine_tree 2.7)
  twig_scale    twig size range (pine_tree 0.7-0.9)
  fill          space-colonisation fill between whorls, 0 none, 1 pine_tree's
Optional:
  needles       {season: needle density 0-1} for a deciduous conifer (the larch); 1 if absent
  radius        (a, b): trunk skinning max radius a + b * height, units (default RADIUS)
"""
import math
import os

LEAF_PINE = "leaf_pine"
UNIT_M = 0.35                     # GenericTreeFactory.scale: one skeleton unit in metres
TRUNK_STEP = 0.8                  # pine_tree's trunk step, units
BRANCH_STEP = 0.8                 # branch step, units: pine_tree's; finer steps made thick, costly limbs
RADIUS = (0.06, 0.004)            # trunk skinning "Max radius" = a + b * height (units); a species' "radius" overrides

REQUIRED = ("height_m", "bole", "crown_ratio", "crown_exp", "whorl_m", "per_whorl", "angle",
            "droop", "tip_up", "club", "lean_deg", "wander", "twig_depth", "twig_scale", "fill")

# The species themselves live one per file in species/<name>.py,
# each a ``PARAMS = {...}`` dict under its comment block. They were one dict here, and every
# branch that added or retuned a species edited the same lines: four conflicted merges in a
# day (2026-12-26). One file per species means two branches working on two species never
# touch the same file. **To add a species, add a file; to retune one, edit its file; never
# put a species back in this module.** A merge conflict that shows a species block inside a
# ``PARAMS = {`` here is an old branch: move the block into its own file instead.
#
# Each species cites what its numbers rest on. Heights and crown shapes are the habit of the
# tree as it grows in the open or at a forest edge, which is what a scene's scatter shows.
SPECIES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "species")


def _load_species(directory=SPECIES_DIR):
    """``{name: params}`` from every ``<name>.py`` in ``directory`` (``_``-prefixed files
    skipped), in name order. Each file is plain literals defining ``PARAMS``; it runs with no
    imports, so this stays stdlib-only."""
    out = {}
    for fn in sorted(os.listdir(directory)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        name = fn[:-3]
        path = os.path.join(directory, fn)
        ns = {"__builtins__": {}}
        with open(path) as f:
            exec(compile(f.read(), path, "exec"), ns)
        params = ns.get("PARAMS")
        if not isinstance(params, dict):
            raise ValueError("%s defines no PARAMS dict" % path)
        out[name] = params
    return out


PARAMS = _load_species()

# Needle density on the twigs per season, for a deciduous conifer (the larch): a share of
# the evergreen's. A species without ``needles`` keeps them all year.
SEASONS = ("summer", "autumn", "winter", "spring")


def needle_density(params, season):
    """How densely needles sit on the twigs in ``season``: 1.0 for an evergreen."""
    return float(params.get("needles", {}).get(season or "summer", 1.0))


def check(params):
    """The missing or malformed keys of a parameter dict, as a list of strings (empty if fine)."""
    if params.get("form") == "broadleaf":
        return check_broadleaf(params)
    if params.get("form") == "shrub":
        return check_shrub(params)
    bad = ["missing %s" % k for k in REQUIRED if k not in params]
    for k in ("height_m", "bole", "crown_ratio", "crown_exp", "whorl_m", "tip_up", "club",
              "lean_deg", "twig_scale"):
        v = params.get(k)
        if v is not None and not (isinstance(v, (tuple, list)) and len(v) == 2):
            bad.append("%s is not a (lo, hi) pair" % k)
    for k in ("angle", "droop"):
        v = params.get(k)
        if v is not None and not (len(v) == 2 and all(len(x) == 2 for x in v)):
            bad.append("%s is not ((top lo, hi), (base lo, hi))" % k)
    if params.get("bole") and not 0 <= params["bole"][0] <= params["bole"][1] < 0.9:
        bad.append("bole out of [0, 0.9)")
    for s, d in params.get("needles", {}).items():
        if s not in SEASONS:
            bad.append("needles names unknown season %r" % s)
        elif not 0.0 <= float(d) <= 1.0:
            bad.append("needles %s density %r out of [0, 1]" % (s, d))
    return bad


def whorl_lengths(n_trunk, start, lmax, exp, club):
    """Branch length (units) of the whorl at each trunk index from ``start`` up. Pure; the
    selftest holds the shape (a cone tapers to the top, a club top is longer near it)."""
    out = []
    span = max(1, n_trunk - start)
    for i in range(start, n_trunk):
        f = (i - start) / float(span)
        length = lmax * (1.0 - f) ** exp
        if f >= club[0]:
            length *= club[1]
        out.append(max(0.6, length))
    return out


def conifer(params, season="summer"):
    """(tree_kargs, twig_kargs, leaf_kargs) for one variant, randomised from ``np.random``.
    ``season`` only thins the needles of a species with ``needles`` (the larch)."""
    import numpy as np
    from infinigen.assets.objects.trees import treeconfigs
    from infinigen.assets.objects.trees.tree import TreeParams

    u = lambda r: float(np.random.uniform(r[0], r[1]))          # noqa: E731
    height = u(params["height_m"]) / UNIT_M                     # units
    n_trunk = max(8, int(round(height / TRUNK_STEP)))
    whorl_every = max(1, int(round(u(params["whorl_m"]) / UNIT_M / TRUNK_STEP)))
    start = int(n_trunk * u(params["bole"]))
    lmax = u(params["crown_ratio"]) * height
    exp = u(params["crown_exp"])
    club = (params["club"][0], params["club"][1])
    a_top, a_base = u(params["angle"][0]), u(params["angle"][1])
    d_top, d_base = u(params["droop"][0]), u(params["droop"][1])
    tip_up = u(params["tip_up"])
    per = int(params["per_whorl"])

    whorls = list(range(max(1, start), n_trunk - 1, whorl_every))   # index 0 has no tangent
    lengths = whorl_lengths(n_trunk, start, lmax, exp, club)
    rows = []                                                    # one per branch
    for w in whorls:
        f = (w - start) / float(max(1, n_trunk - start))
        ln = lengths[w - start] * float(np.random.uniform(0.85, 1.1))
        az0 = float(np.random.uniform(0, 2 * math.pi))
        for k in range(per):
            az = az0 + 2 * math.pi * k / per + float(np.random.normal(0, 0.25))
            ang = a_base + (a_top - a_base) * f + float(np.random.normal(0, 0.05))
            droop = d_base + (d_top - d_base) * f
            rows.append((w, ln, az, ang, droop))

    def path_kargs(idx):
        _, ln, _, _, droop = rows[idx]
        pull = np.array([0.0, 0.0, tip_up - droop])
        return {"n_pts": max(2, int(round(ln / BRANCH_STEP))) + 1, "sz": BRANCH_STEP,
                "std": 0.15, "momentum": 0.85, "pull_dir": pull, "pull_init": 0.0,
                "pull_factor": 1.0}

    def spawn_kargs(idx):
        w, _, az, ang, _ = rows[idx]
        # get_spawn_pt rotates the trunk tangent by ``ang`` about ``axis2``; a horizontal axis
        # perpendicular to the azimuth swings the branch out along that azimuth.
        return {"rnd_idx": w, "ang_min": ang, "ang_max": ang, "ang_sign": 1,
                "axis2": [-math.sin(az), math.cos(az), 0.0]}

    lean = math.radians(u(params["lean_deg"]))
    lean_az = float(np.random.uniform(0, 2 * math.pi))
    init_vec = [math.sin(lean) * math.cos(lean_az), math.sin(lean) * math.sin(lean_az),
                math.cos(lean)]
    skeleton = {
        "n": 1,
        "path_kargs": lambda idx: {"n_pts": n_trunk + 1, "sz": TRUNK_STEP,
                                   "std": params["wander"], "momentum": 0.8},
        "spawn_kargs": lambda idx: {"init_vec": init_vec},
        "children": [{"n": len(rows), "path_kargs": path_kargs, "spawn_kargs": spawn_kargs,
                      "children": []}],
    }

    fill = float(params["fill"])
    base_z = start * TRUNK_STEP
    radius = params.get("radius", RADIUS)

    def att_fn(nodes):
        tmp = nodes[nodes[:, 2] > base_z + 1.0]
        if fill <= 0 or len(tmp) == 0:
            return tmp[:0]
        reps = max(1, int(round(5 * fill)))
        atts = [tmp + np.random.randn(*tmp.shape) * 0.35 for _ in range(reps)]
        return np.concatenate(atts, 0)[::5]

    lo, hi = params["twig_scale"]
    twig_kargs = TreeParams(
        skeleton=treeconfigs.pinetwig_config, trunk_spacecol=None, roots_spacecol=None,
        skinning={"Min radius": 0.005, "Max radius": 0.03, "Exponent": 1.3, "Scaling": 0.1,
                  "Profile res": 3},
        child_placement={"depth_range": (0, 5.0), "Density": needle_density(params, season),
                         "Min scale": 0.7, "Max scale": 0.9},
    )
    tree_kargs = TreeParams(
        skeleton=skeleton,
        skinning={"Min radius": 0.02, "Exponent": 1.6,
                  "Max radius": radius[0] + height * radius[1]},
        trunk_spacecol=({"atts": att_fn, "D": 0.3, "s": 0.4, "d": 6, "pull_dir": [0, 0, 0.2],
                         "n_steps": 12} if fill > 0 else None),
        roots_spacecol=None,
        child_placement={"depth_range": (0, float(params["twig_depth"])), "Density": 1.0,
                         "Min scale": lo, "Max scale": hi},
    )
    leaf_kargs = {"leaf_width": 0.05, "alpha": 0, "use_wave": False}
    return tree_kargs, twig_kargs, leaf_kargs


# A broadleaf's parameters (every range is (lo, hi), drawn uniformly per variant), with
# height_m, bole, crown_ratio, crown_exp, lean_deg, wander and twig_depth as for a conifer:
#   crown_peak    where along the crown the longest limb sits, as a share of the crown's
#                 length from its base: limbs grow from ~0.55 of the longest at the base to
#                 the longest here, then taper to the top as (1 - g) ** crown_exp, an ovoid
#   branch_m      trunk distance between single limbs, set spirally at the golden angle
#   angle         a limb's start angle from the trunk at the top and at the crown base,
#                 radians (0 straight up, pi/2 level)
#   arch          downward pull along each limb, at the top and at the crown base: the limb
#                 ascends, then its outer end arches over
#   weep_n        hanging shoots on the longest limb (a shorter limb carries fewer)
#   weep_m        length of a hanging shoot, metres
#   weep_droop    how hard the shoots hang: 0.9 is a silver birch's curtain, 0.25 a paper
#                 birch's barely drooping sprays
#   twig_scale    size of the leafy twigs Infinigen sets along the shoots
#   leaf_scale    leaf size on a twig (Infinigen's broadleaf at scale 0.5 is ~0.5 units long)
#   leaf_density  leaves per twig position in summer; autumn keeps 80 %, spring 70 %,
#                 winter none, so the winter tree is bare twigs
# Optional keys (the oak); left out, each keeps the birch's value, and none of
# them draws a random number, so a species without them builds exactly as before:
#   shoot_angle     (lo, hi) start angle of a limb's side shoots from the limb (0.5, 1.1)
#   shoot_rng       (lo, hi) stretch of the limb the shoots rise from, 0 its base (0.35, 0.98)
#   shoot_momentum  how straight a shoot runs: lower is more crooked (0.55)
#   shoot_std       a shoot's path noise (0.1)
#   limb_momentum   how straight a limb runs (0.7)
#   limb_std        a limb's path noise (0.12)
#   girth           trunk and limb thickness against the birch's skinning (1.0)
#   twig_inst       leafy twigs set at each twig position (2)
#   season_leaves   {season: share of summer leaves} over SEASON_LEAVES
#   leaf            {"type": an Infinigen leaf, "genome": {key: value or (lo, hi)}}: the
#                   leaf instead of Infinigen's broadleaf; a genome is laid over that leaf
#                   factory's own sampled one (only leaf_v2's is patched; see patch_leaf)
#   build_scale     Infinigen builds the tree this much smaller and the engine scales the
#                   reduced mesh back up by its inverse (the dipterocarp): bark
#                   is skinned at a fixed face size, so a 45 m trunk built full size passed
#                   14 GB before the survey. Topology is unchanged; see build_scale_of
BROADLEAF_REQUIRED = ("height_m", "bole", "crown_ratio", "crown_peak", "crown_exp", "branch_m",
                      "angle", "arch", "weep_n", "weep_m", "weep_droop", "lean_deg", "wander",
                      "twig_depth", "twig_scale", "leaf_scale", "leaf_density")
LEAF_BROADLEAF = "leaf_broadleaf"
SEASON_LEAVES = {"summer": 1.0, "autumn": 0.8, "spring": 0.7, "winter": 0.0}


def check_broadleaf(params):
    bad = ["missing %s" % k for k in BROADLEAF_REQUIRED if k not in params]
    for k in ("height_m", "bole", "crown_ratio", "crown_peak", "crown_exp", "branch_m", "weep_n",
              "weep_m", "weep_droop", "lean_deg", "twig_scale", "leaf_scale", "leaf_density"):
        v = params.get(k)
        if v is not None and not (isinstance(v, (tuple, list)) and len(v) == 2):
            bad.append("%s is not a (lo, hi) pair" % k)
    for k in ("angle", "arch"):
        v = params.get(k)
        if v is not None and not (len(v) == 2 and all(len(x) == 2 for x in v)):
            bad.append("%s is not ((top lo, hi), (base lo, hi))" % k)
    if params.get("bole") and not 0 <= params["bole"][0] <= params["bole"][1] < 0.9:
        bad.append("bole out of [0, 0.9)")
    pk = params.get("crown_peak")
    if pk and not 0 < pk[0] <= pk[1] < 1:
        bad.append("crown_peak out of (0, 1)")
    return bad


def limb_lengths(n_trunk, start, idxs, lmax, peak, exp):
    """Limb length (units) at each trunk index in ``idxs``: an ovoid that rises from 0.55 of
    ``lmax`` at the crown base to ``lmax`` at ``peak`` and tapers to the top. Pure; the
    selftest holds the shape."""
    span = float(max(1, n_trunk - start))
    out = []
    for i in idxs:
        g = min(1.0, max(0.0, (i - start) / span))
        if g < peak:
            shape = 0.55 + 0.45 * g / peak
        else:
            shape = ((1.0 - g) / (1.0 - peak)) ** exp
        out.append(max(0.8, lmax * shape))
    return out


def broadleaf(params, season="summer"):
    """(tree_kargs, twig_kargs, leaf_kargs) for one broadleaf variant, from ``np.random``."""
    import numpy as np
    from infinigen.assets.objects.trees import treeconfigs
    from infinigen.assets.objects.trees.tree import TreeParams

    u = lambda r: float(np.random.uniform(r[0], r[1]))          # noqa: E731
    k_build = float(params.get("build_scale", 1.0))              # see build_scale_of
    height = u(params["height_m"]) / UNIT_M
    n_trunk = max(10, int(round(height / TRUNK_STEP)))
    start = max(1, int(n_trunk * u(params["bole"])))
    step = max(1, int(round(u(params["branch_m"]) / UNIT_M / TRUNK_STEP)))
    lmax = u(params["crown_ratio"]) * height
    peak, exp = u(params["crown_peak"]), u(params["crown_exp"])
    a_top, a_base = u(params["angle"][0]), u(params["angle"][1])
    r_top, r_base = u(params["arch"][0]), u(params["arch"][1])
    weep_n = u(params["weep_n"])
    weep_len = u(params["weep_m"]) / UNIT_M
    weep_droop = u(params["weep_droop"])

    idxs = list(range(start, n_trunk - 2, step))
    lengths = limb_lengths(n_trunk, start, idxs, lmax, peak, exp)
    rows = []
    az = float(np.random.uniform(0, 2 * math.pi))
    for w, ln in zip(idxs, lengths):
        g = (w - start) / float(max(1, n_trunk - start))
        az += 2.39996 + float(np.random.normal(0, 0.3))           # golden angle, jittered
        ang = a_base + (a_top - a_base) * g + float(np.random.normal(0, 0.06))
        arch = r_base + (r_top - r_base) * g
        ln *= float(np.random.uniform(0.85, 1.12))
        rows.append((w, ln, az, ang, arch, max(1, int(round(weep_n * ln / lmax)))))

    limb_std, limb_mom = params.get("limb_std", 0.12), params.get("limb_momentum", 0.7)
    shoot_std, shoot_mom = params.get("shoot_std", 0.1), params.get("shoot_momentum", 0.55)
    shoot_ang = params.get("shoot_angle", (0.5, 1.1))
    shoot_rng = list(params.get("shoot_rng", (0.35, 0.98)))

    def limb_path(idx):
        _, ln, _, _, arch, _ = rows[idx]
        return {"n_pts": max(2, int(round(ln / BRANCH_STEP))) + 1, "sz": BRANCH_STEP,
                "std": limb_std, "momentum": limb_mom, "pull_dir": np.array([0.0, 0.0, -arch]),
                "pull_init": 0.0, "pull_factor": 1.0}

    def limb_spawn(idx):
        w, _, az, ang, _, _ = rows[idx]
        return {"rnd_idx": w, "ang_min": ang, "ang_max": ang, "ang_sign": 1,
                "axis2": [-math.sin(az), math.cos(az), 0.0]}

    shoot_step = BRANCH_STEP * 0.6

    def shoot_axis():
        a = float(np.random.uniform(0, 2 * math.pi))
        return [math.cos(a), math.sin(a), float(np.random.uniform(-0.3, 0.3))]

    def shoot_path(idx):
        n = max(2, int(round(weep_len * float(np.random.uniform(0.7, 1.2)) / shoot_step))) + 1
        return {"n_pts": n, "sz": shoot_step, "std": shoot_std, "momentum": shoot_mom,
                "pull_dir": np.array([0.0, 0.0, -weep_droop]), "pull_init": 0.0,
                "pull_factor": 1.0}

    def shoot_spawn(idx):
        return {"rng": shoot_rng, "ang_min": shoot_ang[0], "ang_max": shoot_ang[1],
                "axis2": shoot_axis}

    # Each limb carries its own number of hanging shoots, and recursive_path reads a child
    # config's ``n`` once for all its parents, so limbs are grouped by shoot count.
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(row[5], []).append(i)
    limb_configs = []
    for n_shoots, members in sorted(groups.items()):
        limb_configs.append({
            "n": len(members),
            "path_kargs": (lambda m: lambda idx: limb_path(m[idx]))(members),
            "spawn_kargs": (lambda m: lambda idx: limb_spawn(m[idx]))(members),
            "children": [{"n": n_shoots, "path_kargs": shoot_path,
                          "spawn_kargs": shoot_spawn}],
        })

    lean = math.radians(u(params["lean_deg"]))
    lean_az = float(np.random.uniform(0, 2 * math.pi))
    init_vec = [math.sin(lean) * math.cos(lean_az), math.sin(lean) * math.sin(lean_az),
                math.cos(lean)]
    skeleton = {
        "n": 1,
        "path_kargs": lambda idx: {"n_pts": n_trunk + 1, "sz": TRUNK_STEP,
                                   "std": params["wander"], "momentum": 0.8},
        "spawn_kargs": lambda idx: {"init_vec": init_vec},
        "children": limb_configs,
    }

    leaves = dict(SEASON_LEAVES, **params.get("season_leaves", {}))
    dens = u(params["leaf_density"]) * leaves.get(season, 1.0)
    llo, lhi = params["leaf_scale"]
    twig_kargs = TreeParams(
        skeleton=treeconfigs.generate_twig_config(),
        skinning={"Max radius": 0.01, "Min radius": 0.005},
        trunk_spacecol=None, roots_spacecol=None,
        child_placement={"Density": dens, "Multi inst": 3 if dens > 0 else 1,
                         "Min scale": llo, "Max scale": lhi},
    )
    lo, hi = params["twig_scale"]
    tree_kargs = TreeParams(
        skeleton=skeleton,
        skinning={"Min radius": 0.012 * k_build, "Exponent": 2.2,
                  "Max radius": (0.03 + height * 0.0022) * params.get("girth", 1.0) * k_build},
        trunk_spacecol=None, roots_spacecol=None,
        child_placement={"depth_range": (0, float(params["twig_depth"])), "Density": 1.0,
                         "Multi inst": int(params.get("twig_inst", 2)), "Pitch variance": 1.0, "Yaw variance": 10.0,
                         "Min scale": lo * k_build, "Max scale": hi * k_build},
    )
    leaf_kargs = {"leaf_width": float(np.random.uniform(0.15, 0.3)), "alpha": 0.0}
    return tree_kargs, twig_kargs, leaf_kargs


# A prostrate shrub's parameters (``"form": "shrub"``; the dwarf birch and dwarf willow).
# No trunk: several stems leave a root crown almost level, run out along the
# ground and turn up at their tips, each carrying short side shoots set sideways (so they stay
# near the ground) that also lift at the tips. Every range is (lo, hi), drawn per variant:
#   stems         main stems from the root crown
#   stem_m        length of a main stem, metres (the plant's radius is about this)
#   stem_rise     a stem's start angle above level, radians: 0 lies on the ground
#   rise          upward pull along each stem and shoot: how far the tips turn up, which with
#                 stem_rise sets the height (the dwarf birch's ascending shoots against the
#                 willow's mat)
#   shoots        side shoots per metre of stem
#   shoot_m       side shoot length, metres
#   lean          how strongly the stems crowd to one side (0 even all round, 1 all to one
#                 half): the wind-cut, downslope-spilling habit
#   wander        path noise, as a share of the step
#   twig_depth, twig_scale, leaf_scale, leaf_density   as for a broadleaf, at shrub scale
SHRUB_REQUIRED = ("stems", "stem_m", "stem_rise", "rise", "shoots", "shoot_m", "lean", "wander",
                  "twig_depth", "twig_scale", "leaf_scale", "leaf_density")
SHRUB_STEP = 0.25                 # units (~9 cm): a pine_tree step is longer than a dwarf stem


def check_shrub(params):
    bad = ["missing %s" % k for k in SHRUB_REQUIRED if k not in params]
    for k in SHRUB_REQUIRED:
        if k in ("wander", "twig_depth"):
            continue
        v = params.get(k)
        if v is not None and not (isinstance(v, (tuple, list)) and len(v) == 2
                                  and v[0] <= v[1]):
            bad.append("%s is not a (lo, hi) pair" % k)
    sr = params.get("stem_rise")
    if sr and not 0 <= sr[0] <= sr[1] < math.pi / 2:
        bad.append("stem_rise out of [0, pi/2)")
    ln = params.get("lean")
    if ln and not 0 <= ln[0] <= ln[1] <= 1:
        bad.append("lean out of [0, 1]")
    return bad


def stem_azimuths(n, lean, lean_az, jitter):
    """Azimuths of ``n`` stems round the root crown: evenly spaced (plus ``jitter``, a list of
    n offsets in radians), then squeezed towards ``lean_az`` by ``lean`` (0 none, 1 all into
    the half facing it). Pure; the selftest holds it."""
    out = []
    for k in range(n):
        a = 2 * math.pi * k / n + jitter[k]
        d = math.atan2(math.sin(a - lean_az), math.cos(a - lean_az))   # -pi..pi from lean_az
        out.append(lean_az + d * (1.0 - 0.5 * lean))
    return out


def shrub(params, season="summer"):
    """(tree_kargs, twig_kargs, leaf_kargs) for one prostrate shrub variant, from ``np.random``."""
    import numpy as np
    from infinigen.assets.objects.trees import treeconfigs
    from infinigen.assets.objects.trees.tree import TreeParams

    u = lambda r: float(np.random.uniform(r[0], r[1]))          # noqa: E731
    n_stems = max(2, int(round(u(params["stems"]))))
    lean = u(params["lean"])
    lean_az = float(np.random.uniform(0, 2 * math.pi))
    jit = [float(np.random.normal(0, 0.35)) for _ in range(n_stems)]
    azs = stem_azimuths(n_stems, lean, lean_az, jit)
    rise = u(params["rise"])
    wander = float(params["wander"]) * SHRUB_STEP
    shoot_len = params["shoot_m"]
    rows = []                                                    # (length units, az, elev, n shoots)
    for az in azs:
        ln_m = u(params["stem_m"])
        ln = ln_m / UNIT_M
        # stems facing the lean run longer: the side the plant spills towards
        facing = 0.5 * (1 + math.cos(az - lean_az))
        ln *= 1.0 + 0.4 * lean * (facing - 0.5)
        rows.append((ln, az, u(params["stem_rise"]),
                     max(1, int(round(u(params["shoots"]) * ln * UNIT_M)))))

    def stem_path(idx):
        ln = rows[idx][0]
        return {"n_pts": max(3, int(round(ln / SHRUB_STEP))) + 1, "sz": SHRUB_STEP,
                "std": wander, "momentum": 0.75, "pull_dir": np.array([0.0, 0.0, rise]),
                "pull_init": 0.0, "pull_factor": 1.0}

    def stem_spawn(idx):
        _, az, el, _ = rows[idx]
        return {"rnd_idx": 1, "init_vec": [math.cos(el) * math.cos(az),
                                           math.cos(el) * math.sin(az), math.sin(el)]}

    def shoot_path(idx):
        ln = u(shoot_len) / UNIT_M
        return {"n_pts": max(2, int(round(ln / SHRUB_STEP))) + 1, "sz": SHRUB_STEP,
                "std": wander, "momentum": 0.6, "pull_dir": np.array([0.0, 0.0, rise * 1.3]),
                "pull_init": 0.0, "pull_factor": 1.0}

    def shoot_spawn(idx):
        # rotated about the vertical, so a shoot leaves its stem sideways and stays low
        return {"rng": [0.25, 0.95], "ang_min": 0.6, "ang_max": 1.2, "axis2": [0.0, 0.0, 1.0]}

    groups = {}                   # recursive_path reads a child's ``n`` once for all parents
    for i, row in enumerate(rows):
        groups.setdefault(row[3], []).append(i)
    stem_configs = []
    for n_shoots, members in sorted(groups.items()):
        stem_configs.append({
            "n": len(members),
            "path_kargs": (lambda m: lambda idx: stem_path(m[idx]))(members),
            "spawn_kargs": (lambda m: lambda idx: stem_spawn(m[idx]))(members),
            "children": [{"n": n_shoots, "path_kargs": shoot_path,
                          "spawn_kargs": shoot_spawn}],
        })
    skeleton = {                  # the root crown: a stub the stems all leave from
        "n": 1,
        "path_kargs": lambda idx: {"n_pts": 3, "sz": 0.05, "std": 0.0, "momentum": 1.0},
        "spawn_kargs": lambda idx: {"init_vec": [0.0, 0.0, 1.0]},
        "children": stem_configs,
    }

    dens = u(params["leaf_density"]) * SEASON_LEAVES.get(season, 1.0)
    llo, lhi = params["leaf_scale"]
    twig_kargs = TreeParams(
        skeleton=treeconfigs.generate_twig_config(),
        skinning={"Max radius": 0.01, "Min radius": 0.005},
        trunk_spacecol=None, roots_spacecol=None,
        child_placement={"Density": dens, "Multi inst": 3 if dens > 0 else 1,
                         "Min scale": llo, "Max scale": lhi},
    )
    lo, hi = params["twig_scale"]
    tree_kargs = TreeParams(
        skeleton=skeleton,
        skinning={"Min radius": 0.002, "Exponent": 1.8, "Max radius": 0.007},
        trunk_spacecol=None, roots_spacecol=None,
        child_placement={"depth_range": (0, float(params["twig_depth"])), "Density": 1.0,
                         "Multi inst": 2, "Pitch variance": 1.0, "Yaw variance": 10.0,
                         "Min scale": lo, "Max scale": hi},
    )
    leaf_kargs = {"leaf_width": float(np.random.uniform(0.45, 0.6)), "alpha": 0.0}
    return tree_kargs, twig_kargs, leaf_kargs


# Aerial roots (the banyan). Infinigen cannot draw them in the skeleton: twigs
# go wherever a vertex is near a branch tip (rev_depth), so a root hanging from a limb would
# end in leaves, and its skin would thin to the tip. So the engine adds them after the bake,
# as plain tubes under the reduced wood, from a species' ``aerial_roots``:
#   pillars       (lo, hi) roots that reached the ground and thickened into pillar trunks
#   cords         (lo, hi) thin roots still hanging
#   pillar_r_m    (lo, hi) a pillar's radius at the ground (it thins to 0.55 of it at the limb)
#   cord_r_m      (lo, hi) a cord's radius at the limb (it thins to half at its tip)
#   reach         (lo, hi) how far down a cord hangs, as a share of its limb's height
#   band          (lo, hi) the limb heights roots hang from, as shares of the tree's height
#   inner         roots hang only outside this share of the crown's radius from the trunk
#   pillar_inner  pillars stand only outside this share
#   pillar_min_m  and at least this far from the trunk, metres
#   spacing_m     nearest two roots' anchors may be
#   sway_m        a cord's sideways wander per segment
#   sides         (pillar, cord) sides of each tube
#   segments      (pillar, cord) segments along each tube
#   props         optional: stilt roots (the red mangrove), arching from the
#                 lower trunk out and down to the ground, each maybe branching once:
#     n           (lo, hi) primary stilt roots
#     top_m       (lo, hi) the highest a root leaves the trunk, metres above the ground (the
#                 others spread evenly down to low_m)
#     low_m       the lowest a root leaves the trunk, metres
#     reach_m     (lo, hi) how far out a root lands, metres from the trunk axis, plus
#     reach_k     (lo, hi) metres more for each metre of height it leaves the trunk at
#     r_m         (lo, hi) a root's radius (thickening 15% to the ground; a branch is 0.7 of it)
#     exit        optional (lo, hi): how a root leaves the trunk, the rise of its first control
#                 point as a share of its height (below 0 heading down, above 0 up); default 0.06
#     sway_m      optional: sideways and vertical noise on the arch's inner points, metres, so
#                 no two roots trace the same curve; default 0
#     branch      the chance a primary root forks once on its arch, the fork landing farther out
#     sides, segments   of each tube
#   buttresses    optional: plank buttresses (the dipterocarp), thin fins that
#                 leave the trunk high up and run down and out to the ground, their top edge
#                 concave, each a slab thicker at its foot than at its edge:
#     n           (lo, hi) fins round the trunk, spaced evenly with some jitter
#     top_m       (lo, hi) how high the tallest fin leaves the trunk, metres (each fin draws
#                 0.5-1 of it)
#     reach_m     (lo, hi) how far out past the bark a fin runs along the ground, metres per
#                 metre of its height (about 1 makes a fin as long as it is high)
#     concave     (lo, hi) the top edge's exponent: z = h * (1 - s) ** concave, s from bark to
#                 tip; 1 a straight slope, 2-3 a curve that hugs the trunk and then runs flat
#     thick_m     (edge, foot) the fin's full thickness at its top edge and at the ground
#     sway_m      sideways wander of the fin at its outer end, metres: buttresses snake
#     cols, rows  quads along the fin and from the ground up to its edge
def buttress_max_tris(spec):
    """The most triangles the buttresses of ``spec`` (an ``aerial_roots`` spec) can make: two
    faces of cols x rows quads and the top edge's strip of cols quads, per fin. Pure."""
    bt = spec.get("buttresses")
    if not bt:
        return 0
    c, r = int(bt["cols"]), int(bt["rows"])
    return int(bt["n"][1]) * (2 * 2 * c * r + 2 * c)


def props_max_tris(spec):
    """The most triangles the stilt roots of ``spec`` (an ``aerial_roots`` spec) can make: every
    primary forking once. Pure."""
    pr = spec.get("props")
    if not pr:
        return 0
    return int(pr["n"][1]) * 2 * (2 * int(pr["sides"]) * int(pr["segments"]))


def roots_max_tris(spec):
    """The most triangles ``aerial_roots`` can return for ``spec``: what the engine keeps back
    from the wood's budget. Pure."""
    sp, sc = spec["sides"]
    gp, gc = spec["segments"]
    return (int(spec["pillars"][1]) * 2 * sp * gp + int(spec["cords"][1]) * (2 * sc * gc + sc)
            + props_max_tris(spec) + buttress_max_tris(spec))


def _bezier(p0, p1, p2, p3, t):
    """Points of the cubic Bézier p0..p3 at parameters ``t`` (k,). numpy arrays."""
    import numpy as np
    t = np.asarray(t)[:, None]
    s = 1.0 - t
    return s ** 3 * p0 + 3 * s * s * t * p1 + 3 * s * t * t * p2 + t ** 3 * p3


def _trunk_at(V, z, foot_c, z0):
    """(centre xy, radius) of the trunk in the wood vertices ``V`` at height ``z``: the
    vertices of a 24 cm slice within 1.5 m of the foot's centre (below the crown base that is
    trunk alone). Falls back to the foot."""
    import numpy as np
    m = (np.abs(V[:, 2] - z) < 0.12) & (np.hypot(V[:, 0] - foot_c[0], V[:, 1] - foot_c[1]) < 1.5)
    S = V[m]
    if len(S) < 4:
        return np.array(foot_c, float), 0.1
    c = np.median(S[:, :2], 0)
    return c, float(np.median(np.hypot(S[:, 0] - c[0], S[:, 1] - c[1])))


def prop_roots(V, spec, rng):
    """(verts, tris, info) of the stilt roots ``spec["props"]`` for wood vertices ``V`` (n, 3,
    metres, z up), drawn from ``rng``. Each root leaves the trunk heading out and a little
    down, arches, and comes down near vertical into the ground (z0, sunk 5 cm) — the red
    mangrove's skirt; a fork leaves the arch and lands farther out at its own azimuth. numpy
    only, so the selftest runs it."""
    import numpy as np
    pr = spec["props"]
    z0 = float(V[:, 2].min())
    foot = V[V[:, 2] < z0 + 0.3]
    foot_c = np.median(foot[:, :2], 0) if len(foot) else np.zeros(2)
    n = int(rng.integers(pr["n"][0], pr["n"][1] + 1))
    top = float(rng.uniform(*pr["top_m"]))
    k = float(rng.uniform(*pr["reach_k"]))
    sides, segs = int(pr["sides"]), int(pr["segments"])
    t = np.linspace(0, 1, segs + 1)
    up = np.array([0.0, 0.0, 1.0])
    az0 = float(rng.uniform(0, 2 * math.pi))
    verts, tris, base, forks = [], [], 0, 0

    def add(path, radii):
        nonlocal base
        v, tr = _tube(path, radii, sides, False)
        verts.append(v)
        tris.append(tr + base)
        base += len(v)

    for i in range(n):
        az = az0 + 2 * math.pi * i / n + float(rng.normal(0, 0.18))
        h = pr["low_m"] + (top - pr["low_m"]) * float(rng.uniform(0.15, 1.0)) ** 0.8
        d = np.array([math.cos(az), math.sin(az), 0.0])
        c, rt = _trunk_at(V, z0 + h, foot_c, z0)
        p0 = np.array([c[0], c[1], z0 + h]) + d * rt * 0.6          # sunk into the bark
        reach = float(rng.uniform(*pr["reach_m"])) + k * h
        end = np.array([foot_c[0], foot_c[1], z0 - 0.05]) + d * reach
        end[:2] += rng.normal(0, 0.08 * reach, 2)
        ex = pr.get("exit")
        rise = float(rng.uniform(*ex)) if ex else 0.06
        p1 = p0 + d * float(rng.uniform(0.3, 0.5)) * reach + up * rise * h
        p2 = end + up * float(rng.uniform(0.45, 0.75)) * h
        path = _bezier(p0, p1, p2, end, t)
        sway = float(pr.get("sway_m", 0.0))
        if sway:
            bend = np.sin(math.pi * t)[:, None]                  # 0 at both ends
            path = path + bend * rng.normal(0, sway, 3)[None] \
                + bend * rng.normal(0, sway * 0.4, (len(t), 3))
        r = float(rng.uniform(*pr["r_m"]))
        add(path, r * (1.0 + 0.15 * t))
        if rng.random() < pr["branch"]:
            tb = float(rng.uniform(0.3, 0.55))
            ib = int(round(tb * segs))                           # fork at a ring of the path
            b0, b1 = path[ib], path[min(ib + 1, segs)]
            tang = (b1 - b0) / (np.linalg.norm(b1 - b0) or 1.0)
            turn = float(rng.choice([-1.0, 1.0])) * float(rng.uniform(0.3, 0.6))
            d2 = np.array([math.cos(az + turn), math.sin(az + turn), 0.0])
            e2 = np.array([foot_c[0], foot_c[1], z0 - 0.05]) + d2 * reach * float(
                rng.uniform(1.15, 1.45))
            hb = b0[2] - z0
            span = float(np.linalg.norm(e2 - b0))
            add(_bezier(b0, b0 + tang * 0.3 * span, e2 + up * 0.6 * hb, e2, t),
                0.7 * r * (1.0 + 0.15 * t))
            forks += 1
    info = {"props": n, "forks": forks, "top_m": round(top, 2)}
    if not verts:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32), info
    return (np.concatenate(verts).astype(np.float32), np.concatenate(tris).astype(np.int32),
            info)


def buttresses(V, spec, rng):
    """(verts, tris, info) of the plank buttresses ``spec["buttresses"]`` for wood vertices
    ``V`` (n, 3, metres, z up), drawn from ``rng``. Each fin stands in the vertical plane
    through the trunk's foot at its azimuth, from inside the bark out to its tip on the
    ground, its foot 5 cm below z0. numpy only, so the selftest runs it."""
    import numpy as np
    bt = spec["buttresses"]
    z0 = float(V[:, 2].min())
    foot = V[V[:, 2] < z0 + 0.3]
    foot_c = np.median(foot[:, :2], 0) if len(foot) else np.zeros(2)
    n = int(rng.integers(bt["n"][0], bt["n"][1] + 1))
    top = float(rng.uniform(*bt["top_m"]))
    cols, rows = int(bt["cols"]), int(bt["rows"])
    t_edge, t_foot = bt["thick_m"]
    sway = float(bt.get("sway_m", 0.0))
    az0 = float(rng.uniform(0, 2 * math.pi))
    s = np.linspace(0, 1, cols + 1)
    q = np.linspace(0, 1, rows + 1)
    def ring(z):
        # (centre, radius) of the bark ring at height z: the slice's bounding-box centre, since
        # a median of points on a ring wanders by a large share of its radius.
        m = (np.abs(V[:, 2] - z) < 0.12) & (np.hypot(V[:, 0] - foot_c[0],
                                                     V[:, 1] - foot_c[1]) < 2.5)
        S = V[m, :2]
        if len(S) < 4:
            return np.array(foot_c, float), 0.3
        c = 0.5 * (S.min(0) + S.max(0))
        return c, float(np.median(np.hypot(S[:, 0] - c[0], S[:, 1] - c[1])))

    c0, rt0 = ring(z0 + 0.3)
    verts, tris, base, heights = [], [], 0, []
    for i in range(n):
        az = az0 + 2 * math.pi * i / n + float(rng.normal(0, 0.25))
        d = np.array([math.cos(az), math.sin(az), 0.0])
        side = np.array([-d[1], d[0], 0.0])
        h = top * float(rng.uniform(0.5, 1.0))
        _, rt = ring(z0 + h)
        rt = max(rt, 0.6 * rt0)
        reach = h * float(rng.uniform(*bt["reach_m"]))
        k = float(rng.uniform(*bt["concave"]))
        x = 0.7 * rt + (0.3 * rt + reach) * s                 # out from the axis, metres
        ztop = z0 + h * (1.0 - s) ** k                        # the concave top edge
        ztop[-1] = z0 + 0.02                                  # the tip meets the ground
        zfoot = z0 - 0.05
        lat = float(rng.normal(0, sway)) * s ** 2 \
            + float(rng.normal(0, 0.4 * sway)) * np.sin(math.pi * s)
        P = np.empty((cols + 1, rows + 1, 3))
        P[:, :, :2] = (c0[None, :] + d[None, :2] * x[:, None]
                       + side[None, :2] * lat[:, None])[:, None, :]
        P[:, :, 2] = zfoot + (ztop[:, None] - zfoot) * q[None, :]
        half = 0.5 * (t_foot + (t_edge - t_foot) * q)[None, :] * (1.0 - 0.5 * s)[:, None]
        L = (P + side[None, None] * half[:, :, None]).reshape(-1, 3)
        R = (P - side[None, None] * half[:, :, None]).reshape(-1, 3)
        w, nL = rows + 1, (cols + 1) * (rows + 1)
        F = []
        for a in range(cols):
            for b in range(rows):
                p, p2 = a * w + b, (a + 1) * w + b
                F += [(p, p2, p2 + 1), (p, p2 + 1, p + 1)]    # one face
        F = np.array(F, np.int32)
        E = []
        for a in range(cols):                                 # the top edge's strip
            l0, l1 = a * w + rows, (a + 1) * w + rows
            E += [(l0, l1 + nL, l1), (l0, l0 + nL, l1 + nL)]
        verts.append(np.vstack([L, R]))
        tris.append(np.vstack([F, F[:, ::-1] + nL, np.array(E, np.int32)]) + base)
        base += 2 * nL
        heights.append(round(h, 2))
    info = {"buttresses": n, "buttress_h_m": heights}
    if not verts:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32), info
    return (np.concatenate(verts).astype(np.float32), np.concatenate(tris).astype(np.int32),
            info)


def _anchors(V, spec, rng):
    """Root anchor points under the limbs of wood vertices ``V`` (n, 3): the lowest vertex
    in each 0.8 m column of the band, outside ``inner``. Returns (anchors, radial share,
    distance from the trunk in metres, z0, H)."""
    import numpy as np
    z0, H = float(V[:, 2].min()), float(np.ptp(V[:, 2]))
    foot = V[V[:, 2] < z0 + 0.1 * H]
    cx, cy = (np.median(foot[:, 0]), np.median(foot[:, 1])) if len(foot) else (0.0, 0.0)
    r = np.hypot(V[:, 0] - cx, V[:, 1] - cy)
    R = float(r.max()) or 1.0
    lo, hi = spec["band"]
    m = (V[:, 2] >= z0 + lo * H) & (V[:, 2] <= z0 + hi * H) & (r >= spec["inner"] * R)
    C, rc, rm = V[m], r[m] / R, r[m]
    if not len(C):
        return np.zeros((0, 3)), np.zeros(0), np.zeros(0), z0, H
    cell = np.floor(C[:, :2] / 0.8).astype(np.int64)
    key = cell[:, 0] * 1000003 + cell[:, 1]
    order = np.lexsort((C[:, 2], key))                  # by column, lowest first
    first = np.ones(len(order), bool)
    first[1:] = key[order][1:] != key[order][:-1]
    pick = order[first]
    pick = pick[rng.permutation(len(pick))]
    return C[pick], rc[pick], rm[pick], z0, H


def _tube(path, radii, sides, tip):
    """A tube of ``sides`` round ``path`` (k, 3) with ``radii`` (k,), closed to a point below
    its last ring when ``tip``. Returns (verts, tris)."""
    import numpy as np
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ring = np.stack([np.cos(a), np.sin(a), np.zeros(sides)], 1)
    V = (path[:, None, :] + radii[:, None, None] * ring[None]).reshape(-1, 3)
    T = []
    for i in range(len(path) - 1):
        for j in range(sides):
            p, q = i * sides + j, i * sides + (j + 1) % sides
            T += [(p, q, q + sides), (p, q + sides, p + sides)]
    if tip:
        t = len(V)
        V = np.vstack([V, path[-1] + np.array([0.0, 0.0, -radii[-1] * 2])])
        last = (len(path) - 1) * sides
        T += [(last + j, t, last + (j + 1) % sides) for j in range(sides)]
    return V, np.array(T, np.int32)


def aerial_roots(V, spec, rng):
    """(verts, tris, info) of the aerial roots for wood vertices ``V`` (n, 3, metres, z up),
    drawn from ``rng`` (a numpy Generator). Pillars go to the ground (z0, sunk 5 cm) under the
    outer limbs; cords hang part way. numpy only, no bpy, so the selftest runs it."""
    import numpy as np
    A, rc, rm, z0, H = _anchors(V, spec, rng)
    want_p = int(rng.integers(spec["pillars"][0], spec["pillars"][1] + 1))
    want_c = int(rng.integers(spec["cords"][0], spec["cords"][1] + 1))
    (sp, sc), (gp, gc) = spec["sides"], spec["segments"]
    chosen, kinds = [], []
    for a, share, dist in zip(A, rc, rm):
        if len(kinds) >= want_p + want_c:
            break
        if chosen and np.min(np.hypot(*(np.array(chosen)[:, :2] - a[:2]).T)) < spec["spacing_m"]:
            continue
        if kinds.count("p") < want_p and share >= spec["pillar_inner"] \
                and dist >= spec["pillar_min_m"]:
            kind = "p"
        elif kinds.count("c") < want_c:
            kind = "c"
        else:
            continue
        chosen.append(a)
        kinds.append(kind)
    verts, tris, base, n_tris = [], [], 0, 0
    for a, kind in zip(chosen, kinds):
        top = a + np.array([0.0, 0.0, 0.15])            # sunk into the limb above it
        if kind == "p":
            rb = float(rng.uniform(*spec["pillar_r_m"]))
            t = np.linspace(0, 1, gp + 1)
            bottom = np.array([a[0], a[1], z0 - 0.05]) + np.append(rng.normal(0, 0.15, 2), 0)
            path = top[None] + t[:, None] * (bottom - top)[None]
            radii = rb * (0.55 + 0.45 * t)
            radii[-1] *= 1.35                              # flare where it meets the ground
            v, tr = _tube(path, radii, sp, False)
        else:
            r0 = float(rng.uniform(*spec["cord_r_m"]))
            drop = float(rng.uniform(*spec["reach"])) * (top[2] - z0)
            t = np.linspace(0, 1, gc + 1)
            path = top[None] + t[:, None] * np.array([0.0, 0.0, -drop])[None]
            path[1:, :2] += np.cumsum(rng.normal(0, spec["sway_m"], (gc, 2)), 0)
            radii = r0 * (1.0 - 0.5 * t)
            v, tr = _tube(path, radii, sc, True)
        verts.append(v)
        tris.append(tr + base)
        base += len(v)
        n_tris += len(tr)
    info = {"pillars": kinds.count("p"), "cords": kinds.count("c"), "tris": n_tris,
            "anchors_found": int(len(A))}
    if spec.get("props") and len(V):
        pv, pt, pinfo = prop_roots(V, spec, rng)
        if len(pt):
            verts.append(pv)
            tris.append(pt + base)
            base += len(pv)
            n_tris += len(pt)
        info.update(pinfo, tris=n_tris)
    if spec.get("buttresses") and len(V):
        bv, bt, binfo = buttresses(V, spec, rng)
        if len(bt):
            verts.append(bv)
            tris.append(bt + base)
            base += len(bv)
            n_tris += len(bt)
        info.update(binfo, tris=n_tris)
    if not verts:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32), info
    return (np.concatenate(verts).astype(np.float32), np.concatenate(tris).astype(np.int32),
            info)


FORMS = {"broadleaf": broadleaf, "shrub": shrub}


def _maker(name):
    def fn(season="summer"):
        form = PARAMS[name].get("form")
        if form in FORMS:
            return FORMS[form](PARAMS[name], season)
        return conifer(PARAMS[name], season)
    fn.__name__ = name
    return fn


def leaf_type_of(name):
    """Infinigen's leaf for a species: its ``leaf`` type if it names one, broadleaf leaves
    for a broadleaf or a shrub, else pine needles."""
    leaf = PARAMS[name].get("leaf")
    if leaf:
        return leaf["type"]
    return LEAF_BROADLEAF if PARAMS[name].get("form") in FORMS else LEAF_PINE


def leaf_genome(genome, draw):
    """A ``leaf`` genome with each (lo, hi) pair drawn by ``draw(lo, hi)``, nested lists of
    control points included; anything else passes through. Pure; the selftest holds it."""
    def one(v):
        if isinstance(v, (tuple, list)) and len(v) == 2 and all(
                isinstance(x, (int, float)) for x in v):
            return float(draw(v[0], v[1]))
        if isinstance(v, (tuple, list)):
            return tuple(one(x) for x in v)
        return v
    out = {}
    for k, v in genome.items():
        if k.endswith("_control_points"):         # a list of (x, y) points: draw inside each
            out[k] = [tuple(one(c) if isinstance(c, (tuple, list)) else c for c in pt)
                      for pt in v]
        else:
            out[k] = one(v)
    return out


def patch_leaf(name):
    """Lay species ``name``'s leaf genome over Infinigen's LeafFactoryV2: its
    ``sample_geo_genome`` runs inside the leaf factory's FixedSeed, so the draws here are
    seeded too. Only leaf_v2 takes a genome this way."""
    leaf = PARAMS.get(name, {}).get("leaf")
    if not leaf or not leaf.get("genome"):
        return None
    if leaf["type"] != "leaf_v2":
        raise ValueError("a leaf genome needs leaf type leaf_v2, not %r" % leaf["type"])
    import numpy as np
    from infinigen.assets.objects.leaves import leaf_v2
    base = leaf_v2.LeafFactoryV2.__dict__["sample_geo_genome"].__func__

    def sample_geo_genome():
        g = base()
        g.update(leaf_genome(leaf["genome"], lambda lo, hi: np.random.uniform(lo, hi)))
        return g

    leaf_v2.LeafFactoryV2.sample_geo_genome = staticmethod(sample_geo_genome)
    return sample_geo_genome


SPECIES = {name: (_maker(name), leaf_type_of(name)) for name in PARAMS}


def build_scale_of(name):
    """How much smaller than life species ``name`` is built (1.0 full size). The engine
    multiplies the reduced mesh by 1 / this before the roots are drawn. Pure."""
    k = float(PARAMS.get(name, {}).get("build_scale", 1.0))
    if not 0.05 <= k <= 1.0:
        raise ValueError("%s: build_scale %r out of [0.05, 1]" % (name, k))
    return k


def patch(generate_module, name):
    """Make ``generate_module.random_species`` (Infinigen's trees.generate) return species
    ``name``: TreeFactory looks the name up at call time, so this reaches it."""
    if name not in SPECIES:
        raise ValueError("unknown species %r (known: %s)" % (name, ", ".join(SPECIES)))
    fn, leaf_type = SPECIES[name]
    patch_leaf(name)
    k = build_scale_of(name)
    if k != 1.0:                       # the skeleton's unit, so the whole tree builds smaller
        generate_module.GenericTreeFactory.scale = UNIT_M * k

    def random_species(season="summer", pine_chance=0.0):
        return fn(season), leaf_type

    random_species.gu_species = name
    generate_module.random_species = random_species
    return random_species
