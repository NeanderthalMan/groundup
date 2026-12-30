# The Caribbean and Yucatán dry-forest set:
# three broadleaf forms for the Caribbean upland and shore and the Yucatán karst's
# plain, beach and cenote gallery: dry forest, scrub and gallery wood, the species
# chosen on [correa-metrio-2012-rapid]. All three are New World natives. Their habits are paraphrased from Little & Wadsworth 1964,
# Common Trees of Puerto Rico and the Virgin Islands (USDA Agriculture Handbook 249).
#
# ``conocarpus_erectus``, buttonwood (mangle botón): the landward rim of the mangrove,
# where the red mangrove's lagoon edge gives way to dry ground, and the rocky shore.
# Often several stems, leaning and twisted, sprawling sideways where the wind works on it,
# under a dense, low, irregular crown usually wider than it is tall; leaves alternate,
# elliptic to lance-shaped, a few centimetres long, leathery and dull green (the silver
# form, var. sericeus, grey-green); the fruit the small brown "buttons". Bark grey-brown,
# furrowed and flaking. Little & Wadsworth: a shrub or tree to about 12 m; heights here
# are the mangrove-margin shrub-tree, 3-6 m to the leader, leaning 8-30 degrees.
# Evergreen, so no season. Tuned by eye against proclib_refs/buttonwood.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (3.0, 6.0), "bole": (0.06, 0.14), "crown_ratio": (0.68, 0.88),
    "crown_peak": (0.12, 0.3), "crown_exp": (0.6, 0.9), "branch_m": (0.30, 0.45),
    "angle": ((0.75, 1.0), (1.15, 1.45)), "arch": ((0.0, 0.03), (0.06, 0.14)),
    "weep_n": (7, 11), "weep_m": (0.8, 1.5), "weep_droop": (-0.04, 0.06),
    "lean_deg": (8.0, 30.0), "wander": 0.22, "twig_depth": 7.0,
    "twig_scale": (0.8, 1.05), "leaf_scale": (0.14, 0.19), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.6, 1.2), "shoot_rng": (0.3, 0.97), "shoot_momentum": 0.4,
    "shoot_std": 0.2, "limb_momentum": 0.5, "limb_std": 0.24, "girth": 1.8,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.02),
        "vein_density": (4.0, 6.0), "vein_angle": (1.3, 1.6), "stem_length": (0.75, 0.85),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.11, 0.14)),
                                      (0.7, (0.09, 0.12)), (1.0, 0.0)]}},
}
