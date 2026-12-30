# ``acacia_farnesiana`` is the New World thorn scrub of the Caribbean and Yucatán dry coasts
# (Caribbean thorn scrub is not African acacia): Vachellia farnesiana, the sweet acacia.
# A multi-stemmed shrub or
# small tree 2-4 m, forking at the ground into crooked, zigzag stems that spread into a
# rounded, open, irregular crown about as wide as tall, with fine feathery bipinnate
# foliage, darker and brighter green than the tortilis. Flora of North America vol. 11
# (2014+), Vachellia farnesiana (paraphrased): shrubs or trees to 4 (-10) m, multi-trunked,
# bark gray to brown, stipular spines paired, leaves bipinnate with 2-8 pairs of pinnae,
# leaflets 2-6 mm. The skeleton has one trunk, so the stems from the ground are a very
# short bole forking into steep crooked limbs (high wander and limb noise). Evergreen
# through the dry season in effect (it drops leaves only in hard drought), so no
# season. Tuned by eye against proclib_refs/acacia_thorn.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (2.2, 3.8), "bole": (0.03, 0.08), "crown_ratio": (0.62, 0.8),
    "crown_peak": (0.25, 0.45), "crown_exp": (0.7, 1.0), "branch_m": (0.25, 0.40),
    "angle": ((0.9, 1.2), (0.55, 0.85)), "arch": ((0.0, 0.04), (0.08, 0.16)),
    "weep_n": (6, 10), "weep_m": (0.5, 0.9), "weep_droop": (-0.04, 0.06),
    "lean_deg": (0.0, 12.0), "wander": 0.24, "twig_depth": 6.0,
    "twig_scale": (0.45, 0.6), "leaf_scale": (0.11, 0.14), "leaf_density": (0.95, 1.0),
    "shoot_angle": (0.8, 1.5), "shoot_rng": (0.3, 0.98), "shoot_momentum": 0.3,
    "shoot_std": 0.26, "limb_momentum": 0.4, "limb_std": 0.28, "girth": 1.4,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.03),
        "vein_density": (4.0, 6.0), "vein_angle": (1.4, 1.8), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.10, 0.13)),
                                      (0.7, (0.09, 0.12)), (1.0, 0.0)]}},
}
