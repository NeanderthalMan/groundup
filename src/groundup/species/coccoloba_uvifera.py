# The Caribbean and Yucatán dry-forest set:
# three broadleaf forms for the Caribbean upland and shore and the Yucatán karst's
# plain, beach and cenote gallery: dry forest, scrub and gallery wood, the species
# chosen on [correa-metrio-2012-rapid]. All three are New World natives. Their habits are paraphrased from Little & Wadsworth 1964,
# Common Trees of Puerto Rico and the Virgin Islands (USDA Agriculture Handbook 249).
#
# ``coccoloba_uvifera``, sea grape (uva de playa): the shrub of the beach ridge, above the
# strand and behind it, and a small tree where it is sheltered. Several crooked, smooth
# grey stems from the ground, spreading and often leaning away from the wind, under a
# dense, low dome much wider than it is tall. The leaves make it: nearly round, thick and
# leathery, a hand or more across, with red veins. Little & Wadsworth: a shrub or small
# tree to about 8 m; heights here are the beach-ridge thicket and the small tree, 2.8-5.5 m.
# Evergreen, so no season. The skeleton has one trunk, so the stems from the ground are a
# very short bole forking into near-level, crooked limbs (as the fig and acacia_farnesiana).
# Tuned by eye against proclib_refs/sea_grape.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (2.2, 4.4), "bole": (0.03, 0.08), "crown_ratio": (0.85, 1.05),
    "crown_peak": (0.08, 0.2), "crown_exp": (0.6, 0.9), "branch_m": (0.30, 0.45),
    "angle": ((0.8, 1.1), (1.25, 1.5)), "arch": ((0.0, 0.03), (0.06, 0.14)),
    "weep_n": (6, 10), "weep_m": (0.8, 1.5), "weep_droop": (-0.06, 0.04),
    "lean_deg": (0.0, 15.0), "wander": 0.18, "twig_depth": 7.0,
    "twig_scale": (1.0, 1.3), "leaf_scale": (0.38, 0.48), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.6, 1.2), "shoot_rng": (0.25, 0.95), "shoot_momentum": 0.4,
    "shoot_std": 0.18, "limb_momentum": 0.5, "limb_std": 0.22, "girth": 2.8,
    "twig_inst": 2,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.02),
        "vein_density": (4.0, 6.0), "vein_angle": (1.0, 1.3), "stem_length": (0.8, 0.88),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.40, 0.46)),
                                      (0.7, (0.38, 0.45)), (1.0, 0.0)]}},
}
