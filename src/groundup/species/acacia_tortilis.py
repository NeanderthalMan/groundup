# Acacia, two broadleaf forms. ``acacia_tortilis`` is the umbrella thorn
# of the Old World dry country: Vachellia tortilis (subsp. raddiana in North Africa) on
# the Giza escarpment gullies and the Western Desert margin, the Nile acacia V. nilotica
# between the valley-floor fields, and the thorn
# scrub of dry river banks. A short dark bole forks low into a few
# long limbs that climb steeply and then level out, so every limb ends at about the same
# height under one flat, layered crown much wider than it is deep; foliage only in the
# crown's outer skin, the inside bare limbs. The leaves are bipinnate with leaflets a few
# millimetres long, which reads at any scene distance as a fine, dull olive fuzz, so the
# leaf is a tiny narrow leaf_v2 set densely, not a modelled pinna; the paired spines are
# far below a baked variant's triangle budget and are not modelled. Kyalangalilwa,
# Boatwright, Daru, Maurin & van der Bank 2013 (Bot. J. Linn. Soc. 172:500-523, the
# Vachellia/Senegalia split; habit paraphrased from the species accounts it cites): a
# tree 4-15 m, crown flat-topped and spreading, leaves bipinnate with minute leaflets,
# paired straight and hooked spines. Semi-evergreen: in drought it sheds some leaflets
# but the habit is the same all year, so it takes no season. Heights here are an open
# tree, 4.5-8 m. Tuned by eye against proclib_refs/acacia.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (4.5, 8.0), "bole": (0.30, 0.42), "crown_ratio": (1.0, 1.2),
    "crown_peak": (0.03, 0.10), "crown_exp": (1.0, 1.4), "branch_m": (0.40, 0.60),
    "angle": ((1.40, 1.60), (0.60, 0.80)), "arch": ((0.0, 0.03), (0.20, 0.30)),
    "weep_n": (10, 15), "weep_m": (0.6, 1.1), "weep_droop": (-0.06, 0.02),
    "lean_deg": (0.0, 12.0), "wander": 0.24, "twig_depth": 3.5,
    "twig_scale": (0.7, 0.95), "leaf_scale": (0.08, 0.11), "leaf_density": (0.95, 1.0),
    "shoot_angle": (1.3, 1.7), "shoot_rng": (0.6, 0.98), "shoot_momentum": 0.4,
    "shoot_std": 0.2, "limb_momentum": 0.5, "limb_std": 0.2, "girth": 1.6,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.03),
        "vein_density": (4.0, 6.0), "vein_angle": (1.4, 1.8), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.10, 0.13)),
                                      (0.7, (0.09, 0.12)), (1.0, 0.0)]}},
}
