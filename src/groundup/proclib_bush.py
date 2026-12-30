"""Bush skeletons for proclib's Infinigen engine: a species built on BushFactory.

Infinigen's ``BushFactory`` draws its whole look from ``treeconfigs.shrub``: one short trunk,
five branches and a space-colonisation cloud (a ball or a cone ~1 m across), then flowers or
broad leaves at random, half and half. None of it is gin-configurable. So a bush species is a
parameter dict here, and ``patch(generate_module, name, season)`` replaces
``BushFactory.__init__`` with one that builds that species: several stems from one root crown,
a squat attractor cloud for the crown, the species' leaf type (never the flower), and leaf
density by season. Everything after the skeleton (twigs, leaves, bark, skinning) is
Infinigen's own, exactly as BushFactory would make it.

A preset names one with ``"bush": "<name>"``; proclib.py passes ``bush`` and ``season``
in the job and the engine calls ``patch`` right after importing Infinigen's trees module.

Importable without numpy or bpy (proclib.py validates presets and records the parameters
in the sidecar in the system Python); numpy and Infinigen are imported inside ``bush``.

Units: Infinigen's skeleton unit is 0.35 m (GenericTreeFactory.scale). Parameters are in
metres and radians and are converted here. Every range is (lo, hi), drawn uniformly per
variant from ``np.random``, which BushFactory has already seeded (FixedSeed), so a seed gives
the same bush every time.

  height_m      height of the crown cloud's top, metres (twigs and leaves add a little)
  width         crown width as a multiple of the height (above 1: wider than tall)
  crown_base    where the crown cloud starts, as a share of the height: below it the stems
                are bare, the sagebrush's short woody base
  flat          vertical squash of the cloud's upper half: 0 a dome, 1 a flat top
  stems         stems from the root crown
  stem_angle    a stem's angle from vertical, radians
  lean_deg      how far the crown leans off the root crown, degrees, at a random azimuth
                (wind-cut, or grown out from a slope)
  wander        stem path noise
  twig_scale    size of Infinigen's leafy twigs on the crown
  leaf_scale    leaf size on a twig
  leaf_density  leaves per twig position in summer; each species gives its own share for the
                other seasons (``season_leaves``)
  bark          "simple": Infinigen's plain SimpleBrownish surface; "random": BushFactory's own
                draw (BarkRandom, which displaces the skin by a fixed amount: on a stem a
                centimetre thick it doubles the girth, the subshrub reads as a little tree)

Optional (each defaults to what the sagebrush was tuned with, so its bakes do not change):

  leaf_width    (lo, hi) the leaf's width for Infinigen's leaf factory; default (0.1, 0.2)
  stem_r_m      (lo, hi) the thickest a stem gets, metres, at its foot (Infinigen's skinning
                "Max radius"); default 0.004 + 0.001 x height in units, a subshrub's twigs
  taper         (scaling, exponent) of Infinigen's radius curve, radius = (rev. depth x
                scaling x 0.1) ^ exponent clamped to the max; default (0.1, 2)
  twig_depth    how far down from the tips the leafy twigs reach (skeleton nodes); default 2.2
  twig_density  the chance a skeleton node there carries a leafy twig; default 0.8. Infinigen
                tests it against a random number per node, so 1 is every node and anything
                above 1 bakes exactly as 1 does
  foot          (lo, hi) radians from vertical of a stem's first step, so the stems leave the
                root crown splayed out and bend up to their ``stem_angle``: a broad stool
                rather than one point (hazel). Unset: stems start along ``stem_angle`` (the
                sagebrush), with Infinigen's own path momentum
  foot_pull     how hard a footed stem is drawn back to its ``stem_angle`` (rand_path's
                pull_factor); default 1.0. It also keeps the rod straight against ``wander``
  dome          True: the crown cloud is the upper half of the ellipsoid, standing on
                ``crown_base`` and widest there, so the crown comes down to the ground as a
                mound (the coastal juniper). Default False, a whole ellipsoid
                that narrows to the stems at its foot
"""
import math

UNIT_M = 0.35                     # GenericTreeFactory.scale: one skeleton unit in metres
LEAF_PINE = "leaf_pine"           # Infinigen's needle: fine linear blades, the nearest it has
LEAF_TYPES = (LEAF_PINE, "leaf_v2", "leaf_broadleaf")

REQUIRED = ("height_m", "width", "crown_base", "flat", "stems", "stem_angle", "lean_deg",
            "wander", "twig_scale", "leaf_scale", "leaf_density", "leaf", "season_leaves",
            "bark")
BARKS = ("simple", "random")

PARAMS = {
    # Wormwood / sagebrush, Artemisia: the mammoth steppe's Artemisia
    # (wormwood/sage), on the Pontic steppe and the wider
    # steppe. One preset spans the steppe sages of the pollen record: fringed sage A. frigida,
    # wormwood A. absinthium and the like. A low, rounded semi-shrub, woody only at the base,
    # many stems from one crown, finely dissected grey-green to silver leaves. Flora of North
    # America vol. 19 (2006), Artemisia frigida: a subshrub 10-40(-50) cm, leaves 1-3 times
    # divided into linear lobes, densely silky-hairy; A. absinthium 40-100(-150) cm. Plants of
    # the World Online / Flora of China vol. 20-21 (2011) give the same habit for the Eurasian
    # steppe species (A. frigida, A. austriaca). The leaf is Infinigen's needle, which at
    # scatter distance reads as the feathery lobes; the colour is the preset's. Late in the
    # season the plant puts up its flowering panicles and the leaves fade (autumn: thinner and
    # strawish), and the steppe sages winter as grey stems holding a few dead leaves. Tuned by
    # eye against proclib_refs/sagebrush.json.
    "sagebrush": {
        "height_m": (0.30, 0.75), "width": (1.4, 2.1), "crown_base": (0.08, 0.2),
        "flat": (0.3, 0.7), "stems": (8, 14), "stem_angle": (0.2, 0.7),
        "lean_deg": (0.0, 12.0), "wander": 0.25, "twig_scale": (0.10, 0.15),
        "leaf_scale": (0.30, 0.45), "leaf_density": (0.85, 1.0), "leaf": LEAF_PINE,
        "season_leaves": {"summer": 1.0, "spring": 0.8, "autumn": 0.6, "winter": 0.2},
        "bark": "simple",
    },
    # Mediterranean evergreen scrub: the four shrubs of the slope band around Gadir
    # (on fletcher-2008-orbital and combourieu-nebout-2009-rapid),
    # also usable for Greek maquis. All four are evergreen and late autumn is the end of the
    # summer drought, so each has one state, dry-season grey-green, and ``season_leaves`` is the
    # same in every season. Heights and habits are the usual flora figures, not checked against a
    # page here; each was tuned by eye against proclib_refs/<preset>.json. All
    # four are mounds leafy to the ground (``dome``), not little trees on one foot, which is how
    # the whole ellipsoid first read on every one of them.
    #
    # Lentisk, Pistacia lentiscus: a dense, rounded evergreen shrub, mostly 1-3 m and wider than
    # tall, its leafy branches down to the ground; leathery, dark, glossy pinnate leaves. Many
    # stems leave a broad stool almost level (``foot``) and bend up into the mound.
    "lentisk": {
        "height_m": (1.0, 2.6), "width": (1.3, 1.8), "crown_base": (0.0, 0.05),
        "flat": (0.25, 0.55), "stems": (10, 16), "stem_angle": (0.35, 0.85),
        "lean_deg": (0.0, 10.0), "wander": 0.2, "twig_scale": (0.26, 0.36),
        "leaf_scale": (0.30, 0.40), "leaf_density": (0.95, 1.0), "leaf": "leaf_broadleaf",
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.25, 0.35), "stem_r_m": (0.02, 0.04),
        "taper": (0.08, 1.6), "twig_depth": 4.5, "twig_density": 1.4,
        "foot": (1.0, 1.3), "foot_pull": 0.8, "dome": True,
    },
    # Kermes oak, Quercus coccifera: the garrigue oak, a stiff, intricately branched shrub
    # 0.5-2 m (rarely a small tree), forming low dense cushions and thickets; small, leathery,
    # spiny-toothed holly-like leaves, a dull yellowish to greyish green. More, thinner, more
    # crooked stems than the lentisk (``wander``), smaller leaves, a lower, flatter cushion.
    "kermes_oak": {
        "height_m": (0.6, 1.6), "width": (1.4, 2.1), "crown_base": (0.0, 0.04),
        "flat": (0.4, 0.75), "stems": (12, 20), "stem_angle": (0.4, 0.95),
        "lean_deg": (0.0, 8.0), "wander": 0.32, "twig_scale": (0.16, 0.24),
        "leaf_scale": (0.18, 0.26), "leaf_density": (0.95, 1.0), "leaf": "leaf_broadleaf",
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.3, 0.4), "stem_r_m": (0.012, 0.025),
        "taper": (0.08, 1.6), "twig_depth": 4.5, "twig_density": 1.7,
        "foot": (1.05, 1.35), "foot_pull": 0.7, "dome": True,
    },
    # Cistus, the grey-leaved rockroses of the plain, Cistus albidus and C. salviifolius: a low,
    # rounded shrub 0.4-1.2 m of many thin stems from a short woody base, soft grey felted
    # leaves. At the drought's end the leaves are the small, folded summer leaves, greyer and
    # sparser than in spring (``leaf_density`` below 1), and the flowers are long over.
    "cistus": {
        "height_m": (0.4, 1.1), "width": (1.1, 1.5), "crown_base": (0.03, 0.1),
        "flat": (0.1, 0.4), "stems": (8, 14), "stem_angle": (0.25, 0.65),
        "lean_deg": (0.0, 8.0), "wander": 0.25, "twig_scale": (0.12, 0.18),
        "leaf_scale": (0.26, 0.36), "leaf_density": (0.7, 0.85), "leaf": "leaf_broadleaf",
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.3, 0.4), "stem_r_m": (0.005, 0.009),
        "taper": (0.1, 1.8), "twig_depth": 3.5, "twig_density": 1.2,
        "foot": (0.7, 1.0), "foot_pull": 0.9, "dome": True,
    },
    # Rosemary, Salvia rosmarinus (Rosmarinus officinalis): a dense shrub 0.5-1.5 m of stiff,
    # ascending woody stems, irregularly rounded; narrow linear leaves, dark above and white
    # beneath, so grey-green at a distance. Infinigen's needle is the leaf. The stems leave a
    # spreading base (``foot``) and turn up steeply (a narrow ``stem_angle``): the most upright
    # of the four, a taller dome.
    "rosemary": {
        "height_m": (0.5, 1.4), "width": (0.95, 1.35), "crown_base": (0.03, 0.1),
        "flat": (0.0, 0.25), "stems": (10, 18), "stem_angle": (0.12, 0.4),
        "lean_deg": (0.0, 10.0), "wander": 0.18, "twig_scale": (0.11, 0.18),
        "leaf_scale": (0.30, 0.42), "leaf_density": (0.9, 1.0), "leaf": LEAF_PINE,
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.1, 0.18), "stem_r_m": (0.006, 0.012),
        "taper": (0.1, 1.8), "twig_depth": 3.5, "twig_density": 1.3,
        "foot": (0.6, 0.9), "foot_pull": 1.0, "dome": True,
    },
    # Hazel, Corylus avellana: with oak and lime, and the hazelnut the archetypal
    # storable staple of temperate Europe, and the
    # coppiced hazel groves of managed wild land, for nuts and rods.
    # A multi-stemmed shrub: many straight
    # grey-brown rods rise from a broad stool and fan out into a rounded crown that comes
    # down nearly to the ground, 3-6 m tall (taller left uncut), often wider than tall; leaves
    # broad, rounded, soft. Stace, New Flora of the British Isles (4th ed., 2019): a shrub to
    # about 6 m, leaves suborbicular. Deciduous: bare in winter (the catkins are too small to
    # read at scatter distance), leafing thinly in spring, full in summer, a thinning
    # butter-yellow in autumn. The stool is the plant here; the cut stool with its ring of new
    # rods is the coppice state (proclib_states.py). The ``foot`` splays the rods from the
    # stool, which the reference photos show and a single root point does not. Tuned by eye
    # against proclib_refs/hazel*.json.
    "hazel": {
        "height_m": (3.0, 5.8), "width": (1.0, 1.35), "crown_base": (0.2, 0.32),
        "flat": (0.1, 0.4), "stems": (14, 22), "stem_angle": (0.15, 0.62),
        "lean_deg": (0.0, 8.0), "wander": 0.06, "twig_scale": (0.5, 0.75),
        "leaf_scale": (0.55, 0.8), "leaf_density": (0.9, 1.0), "leaf": "leaf_broadleaf",
        "season_leaves": {"summer": 1.0, "spring": 0.55, "autumn": 0.6, "winter": 0.0},
        "bark": "simple", "leaf_width": (0.45, 0.6), "stem_r_m": (0.015, 0.025),
        "taper": (0.05, 1.5), "twig_depth": 4.0, "twig_density": 1.2,
        "foot": (0.95, 1.3), "foot_pull": 1.0,
    },
    # Juniper, two forms; both are evergreen, so ``season_leaves`` is 1.0 all
    # year. Infinigen's needle is the leaf: at scatter distance it reads as either species'
    # foliage, the short needles of J. oxycedrus and J. brevifolia or the cord-like scale-leaf
    # shoots of J. phoenicea. Farjon 2005, A Monograph of Cupressaceae and Sciadopitys (Kew;
    # paraphrased): all three are shrubs or small trees, J. brevifolia to about 6 m with short
    # needle leaves (hence the name), J. phoenicea with adult leaves scale-like, and J.
    # oxycedrus subsp. macrocarpa a plant of coastal sands.
    #
    # ``juniper_phoenicea`` is the Mediterranean coastal juniper of Gadir's dune spit
    # (carrion-2010-expected): J. phoenicea subsp.
    # turbinata and the large-fruited J. oxycedrus subsp. macrocarpa, which share the dune form.
    # A low, dense mound holding the sand, wider than tall, crown to the ground with no trunk
    # showing, the top shorn flat and the whole leaning off the sea wind. The stems leave the
    # stool almost level (``foot``) and bend up. Tuned by eye against
    # proclib_refs/juniper.json.
    "juniper_phoenicea": {
        "height_m": (0.9, 2.4), "width": (1.4, 2.1), "crown_base": (0.0, 0.06),
        "flat": (0.45, 0.85), "stems": (7, 12), "stem_angle": (0.45, 0.95),
        "lean_deg": (0.0, 16.0), "wander": 0.22, "twig_scale": (0.22, 0.32),
        "leaf_scale": (0.30, 0.42), "leaf_density": (0.95, 1.0), "leaf": LEAF_PINE,
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.1, 0.18), "stem_r_m": (0.025, 0.05),
        "taper": (0.08, 1.6), "twig_depth": 4.5, "twig_density": 1.3,
        "foot": (1.05, 1.35), "foot_pull": 0.8, "dome": True,
    },
    # ``juniper_brevifolia`` is the Azores juniper, of a volcanic Atlantic island's upland
    # near the crest and its cliff-tops (beyer-2020).
    # A small tree: a few crooked, leaning stems from the base, bare below, under a dense,
    # flat-topped crown of foliage cushions that is wider than the tree is tall, the whole
    # wind-swept to one side near the crest. Tuned by eye against
    # proclib_refs/juniper_azores.json.
    "juniper_brevifolia": {
        "height_m": (2.2, 4.8), "width": (1.2, 1.7), "crown_base": (0.32, 0.5),
        "flat": (0.7, 1.0), "stems": (2, 5), "stem_angle": (0.2, 0.6),
        "lean_deg": (10.0, 38.0), "wander": 0.3, "twig_scale": (0.5, 0.7),
        "leaf_scale": (0.30, 0.42), "leaf_density": (0.95, 1.0), "leaf": LEAF_PINE,
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.1, 0.18), "stem_r_m": (0.04, 0.075),
        "taper": (0.1, 1.4), "twig_depth": 5.0, "twig_density": 2.0,
        "foot": (0.45, 0.85), "foot_pull": 0.6,
    },
    # Tamarisk, the Nile bank set's shrub: Tamarix nilotica on Giza's banks and
    # gezira islands and the Iberian T. africana and
    # T. gallica at the brackish end of Gadir's river. Baum 1978, The Genus
    # Tamarix (Israel Academy of Sciences and Humanities): shrubs or small trees with slender,
    # whip-like branches; leaves tiny scales clasping the twigs, so the foliage reads as grey-green
    # feathery sprays, not leaves; T. nilotica a shrub or tree to about 5 m, glaucous; flowers in
    # short white to pink racemes. Boulos 2000, Flora of Egypt vol. 2, has T. nilotica along the
    # Nile and its canals. A loose crown on several leaning stems from one stool, rounded and
    # open, the sprays arching over at the tips. Infinigen's needle at a fine width stands in for
    # the scale-leaved sprays, as it does for the juniper's scale leaves. Evergreen in Egypt, and
    # the Iberian trees hold their leaves until the frosts, so ``season_leaves`` is 1.0 all year
    # (the flowers, white-pink and small, are too fine to read at scatter distance). Tuned by eye
    # against proclib_refs/tamarisk.json.
    "tamarix": {
        "height_m": (2.6, 5.4), "width": (1.0, 1.45), "crown_base": (0.14, 0.3),
        "flat": (0.0, 0.25), "stems": (5, 10), "stem_angle": (0.35, 0.85),
        "lean_deg": (0.0, 12.0), "wander": 0.2, "twig_scale": (0.34, 0.52),
        "leaf_scale": (0.38, 0.52), "leaf_density": (0.9, 1.0), "leaf": LEAF_PINE,
        "season_leaves": {"summer": 1.0, "spring": 1.0, "autumn": 1.0, "winter": 1.0},
        "bark": "simple", "leaf_width": (0.04, 0.08), "stem_r_m": (0.035, 0.07),
        "taper": (0.08, 1.5), "twig_depth": 4.5, "twig_density": 0.65,
        "foot": (0.6, 1.0), "foot_pull": 0.7,
    },
}


def check(params):
    """Problems with a parameter dict, as strings; empty when it is sound. Pure."""
    bad = ["missing %s" % k for k in REQUIRED if k not in params]
    for k in ("height_m", "width", "crown_base", "flat", "stems", "stem_angle", "lean_deg",
              "twig_scale", "leaf_scale", "leaf_density"):
        v = params.get(k)
        if v is not None and not (isinstance(v, (tuple, list)) and len(v) == 2 and v[0] <= v[1]):
            bad.append("%s is not a (lo, hi) pair" % k)
    for k in ("leaf_width", "stem_r_m", "taper", "foot"):
        v = params.get(k)
        if v is not None and not (isinstance(v, (tuple, list)) and len(v) == 2
                                  and (k == "taper" or v[0] <= v[1])):
            bad.append("%s is not a pair" % k)
    if params.get("foot") and not 0 <= params["foot"][0] <= params["foot"][1] < math.pi / 2:
        bad.append("foot out of [0, pi/2)")
    if params.get("crown_base") and not 0 <= params["crown_base"][1] < 0.8:
        bad.append("crown_base out of [0, 0.8)")
    if params.get("flat") and not 0 <= params["flat"][0] <= params["flat"][1] <= 1:
        bad.append("flat out of [0, 1]")
    if params.get("leaf") and params["leaf"] not in LEAF_TYPES:
        bad.append("leaf %r is not one of %s" % (params["leaf"], ", ".join(LEAF_TYPES)))
    if "dome" in params and not isinstance(params["dome"], bool):
        bad.append("dome is not True or False")
    if params.get("bark") and params["bark"] not in BARKS:
        bad.append("bark %r is not one of %s" % (params["bark"], ", ".join(BARKS)))
    sl = params.get("season_leaves") or {}
    for s in ("summer", "autumn", "winter", "spring"):
        if s not in sl:
            bad.append("season_leaves has no %s" % s)
    return bad


for _name, _p in PARAMS.items():
    _bad = check(_p)
    if _bad:
        raise ValueError("bush %s: %s" % (_name, "; ".join(_bad)))


def crown_points(rng, n, height, width, base, flat, offset, dome=False):
    """``n`` attractor points (units) filling the crown: an ellipsoid from ``base`` to
    ``height``, ``width`` across, its upper half squashed by ``flat``, its centre shifted
    sideways by ``offset`` (x, y). With ``dome`` it is the upper half-ellipsoid standing on
    ``base``, widest there: a mound with its crown to the ground (the coastal juniper). The
    draws are the same either way. ``rng`` is np.random. Pure apart from the draws."""
    import numpy as np
    pts = rng.uniform(-1.0, 1.0, size=(n * 3, 3))
    pts = pts[(pts ** 2).sum(1) <= 1.0][:n]
    if dome:
        pts[:, 2] = np.abs(pts[:, 2])
        half_h, cz = height - base, base
    else:
        half_h = (height - base) / 2.0
        cz = base + half_h
    up = pts[:, 2] > 0
    pts[up, 2] *= (1.0 - 0.5 * flat)
    out = np.empty_like(pts)
    out[:, 0] = pts[:, 0] * width / 2.0 + offset[0]
    out[:, 1] = pts[:, 1] * width / 2.0 + offset[1]
    out[:, 2] = pts[:, 2] * half_h + cz
    # Scale back so the squashed top still reaches ``height``.
    top = out[:, 2].max() if len(out) else height
    if top > cz:
        hi = out[:, 2] > cz
        out[hi, 2] = cz + (out[hi, 2] - cz) * (height - cz) / (top - cz)
    return out


def bush(params, season="summer"):
    """(tree_kargs, twig_kargs, leaf_kargs, leaf_type) for one variant, from ``np.random``."""
    import numpy as np
    from infinigen.assets.objects.trees import treeconfigs
    from infinigen.assets.objects.trees.tree import TreeParams

    u = lambda r: float(np.random.uniform(r[0], r[1]))          # noqa: E731
    height = u(params["height_m"]) / UNIT_M
    width = u(params["width"]) * height
    base = u(params["crown_base"]) * height
    flat = u(params["flat"])
    n_stems = int(np.random.randint(params["stems"][0], params["stems"][1] + 1))
    lean = math.radians(u(params["lean_deg"]))
    lean_az = float(np.random.uniform(0, 2 * math.pi))
    shift = math.tan(lean) * height * 0.5
    offset = (shift * math.cos(lean_az), shift * math.sin(lean_az))

    stems = []
    az0 = float(np.random.uniform(0, 2 * math.pi))
    for i in range(n_stems):
        az = az0 + 2 * math.pi * i / n_stems + float(np.random.normal(0, 0.35))
        a = u(params["stem_angle"])
        vec = [math.sin(a) * math.cos(az) + offset[0] / max(height, 1e-6),
               math.sin(a) * math.sin(az) + offset[1] / max(height, 1e-6), math.cos(a)]
        # Drawn only when the species sets a foot, so the sagebrush draws what it always drew.
        foot = None
        if params.get("foot"):
            f = max(u(params["foot"]), a)
            foot = [math.sin(f) * math.cos(az), math.sin(f) * math.sin(az), math.cos(f)]
        stems.append((vec, max(2, int(round(base / 0.25))) + 1, foot))

    def stem_path(idx):
        vec, n_pts, foot = stems[idx]
        if foot is None:
            return {"n_pts": n_pts, "sz": 0.25, "std": params["wander"], "momentum": 0.75}
        # Leave the stool along the foot, then bend up to the stem's own direction: the pull
        # draws every step back to ``vec`` (pull_init 0 keeps the first step on the foot).
        return {"n_pts": n_pts, "sz": 0.25, "std": params["wander"], "momentum": 0.6,
                "decay_mom": False, "pull_dir": vec, "pull_init": 0,
                "pull_factor": float(params.get("foot_pull", 1.0))}

    def stem_spawn(idx):
        vec, _, foot = stems[idx]
        return {"init_vec": foot if foot is not None else vec}

    skeleton = {"n": n_stems, "path_kargs": stem_path, "spawn_kargs": stem_spawn,
                "children": []}
    atts = crown_points(np.random, 1500, height, width, base, flat, offset,
                        dome=bool(params.get("dome")))
    step = max(0.12, height / 14.0)
    trunk_spacecol = {"atts": lambda nodes: atts, "D": step, "s": step * 1.4, "d": 10}

    dens = u(params["leaf_density"]) * float(params["season_leaves"].get(season, 1.0))
    # Drawn only when the species sets it, so a species without it draws what it always drew.
    max_r = (u(params["stem_r_m"]) / UNIT_M if params.get("stem_r_m")
             else 0.004 + 0.001 * height)
    taper = tuple(params.get("taper", (0.1, 2)))
    llo, lhi = params["leaf_scale"]
    twig_kargs = TreeParams(
        skeleton=treeconfigs.shrubtwig_config, trunk_spacecol=None, roots_spacecol=None,
        child_placement={"Density": dens, "Min scale": llo, "Max scale": lhi,
                         "Multi inst": 2 if dens > 0 else 1},
        skinning={"Max radius": 0.06},
    )
    lo, hi = params["twig_scale"]
    tree_kargs = TreeParams(
        skeleton=skeleton, trunk_spacecol=trunk_spacecol, roots_spacecol=None,
        child_placement={"depth_range": (0, params.get("twig_depth", 2.2)),
                         "Density": params.get("twig_density", 0.8), "Min scale": lo,
                         "Max scale": hi, "Multi inst": 3, "Pitch offset": 1.0,
                         "Pitch variance": 2.0, "Yaw variance": 2.0},
        skinning={"Min radius": 0.0015, "Max radius": max_r,
                  "Scaling": taper[0], "Exponent": taper[1]},
    )
    lw = params.get("leaf_width", (0.1, 0.2))
    leaf_kargs = {"leaf_width": float(np.random.uniform(lw[0], lw[1])), "alpha": 0.0}
    return tree_kargs, twig_kargs, leaf_kargs, params["leaf"]


def patch(generate_module, name, season="summer"):
    """Make ``generate_module.BushFactory`` (Infinigen's trees.generate) build bush ``name``
    in ``season``. The class is patched in place, so every lookup of it reaches the patch."""
    if name not in PARAMS:
        raise ValueError("unknown bush %r (known: %s)" % (name, ", ".join(PARAMS)))
    params = PARAMS[name]
    season = season or "summer"
    import bpy
    FixedSeed = generate_module.FixedSeed
    weighted_sample = generate_module.weighted_sample
    material_assignments = generate_module.material_assignments

    cls = generate_module.BushFactory
    generic = generate_module.GenericTreeFactory

    def __init__(self, seed, coarse=False, **kwargs):
        with FixedSeed(seed):
            trunk_surface = weighted_sample(material_assignments.bark)
            if params["bark"] == "simple":
                from infinigen.assets.materials import plant
                trunk_surface = plant.SimpleBrownish
            tree_params, twig_params, leaf_params, leaf_type = bush(params, season)
        generic.__init__(self, seed, tree_params, child_col=None, trunk_surface=trunk_surface,
                         coarse=coarse, **kwargs)
        with FixedSeed(seed):
            colname = "assets:%s.twigs" % self
            if colname not in bpy.data.collections:
                self.child_col = generate_module.make_twig_collection(
                    seed, twig_params, leaf_params, trunk_surface, cls.n_leaf, cls.n_twig,
                    leaf_type, season=season)
                self.child_col.name = colname
            else:
                self.child_col = bpy.data.collections[colname]

    __init__.gu_bush = name
    cls.__init__ = __init__
    return __init__
