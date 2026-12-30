# Red mangrove, Rhizophora: R. mangle at the lagoon edge and creek mouths of
# the Caribbean and on the Yucatán's mangrove flat, and its Old World twins R. apiculata
# and R. mucronata on tropical island rivers and the Sunda coasts. One
# species serves both shores: the genus has the same habit on each, and the scatter shows a
# habit, not a species. A fringe tree of 5-10 m with a slender trunk standing on a skirt of
# arching stilt roots, a rounded, dense evergreen crown about as wide as the tree is tall on
# ascending then spreading limbs, the leaves clustered at the shoot tips, and a few thin
# roots dropping from the lower limbs to the mud (``aerial_roots``: ``props`` for the stilt
# roots, pillars and cords for the drop roots, drawn by the engine after the bake). Tomlinson
# 2016, The Botany of Mangroves, 2nd ed., ch. on Rhizophora (paraphrased): trees to 30 m but
# mostly much less at the fringe, the trunk supported by much-branched, arching stilt roots
# from as high as several metres, aerial roots also descending from the branches; leaves
# opposite, leathery, glossy, elliptic, 6-15 cm, entire, crowded at the shoot tips. Duke &
# Allen 2006 (Species Profiles for Pacific Island Agroforestry: Rhizophora apiculata, R.
# mucronata, R. stylosa): stilt roots arch out 1-3 m from the trunk, branching as they go.
# The roots are tubes, not Infinigen's roots_spacecol: a root in the skeleton ends in twigs
# and leaves wherever a vertex is near a tip (see the banyan). Evergreen, flowering and
# fruiting the year round, so no season. Tuned by eye against
# proclib_refs/mangrove.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (5.0, 9.0), "bole": (0.26, 0.36), "crown_ratio": (0.55, 0.72),
    "crown_peak": (0.15, 0.3), "crown_exp": (0.6, 0.85), "branch_m": (0.45, 0.65),
    "angle": ((0.7, 0.95), (1.05, 1.3)), "arch": ((0.0, 0.03), (0.04, 0.1)),
    "weep_n": (8, 13), "weep_m": (1.0, 1.8), "weep_droop": (-0.05, 0.06),
    "lean_deg": (0.0, 14.0), "wander": 0.14, "twig_depth": 8.0,
    "twig_scale": (1.0, 1.3), "leaf_scale": (0.22, 0.28), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.5, 1.1), "shoot_rng": (0.35, 0.98), "shoot_momentum": 0.5,
    "shoot_std": 0.14, "limb_momentum": 0.65, "limb_std": 0.16, "girth": 1.6,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.03),
        "vein_density": (3.0, 5.0), "vein_angle": (1.2, 1.5), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.16, 0.19)),
                                      (0.7, (0.15, 0.18)), (1.0, 0.0)]}},
    "aerial_roots": {"pillars": (1, 3), "cords": (0, 3), "pillar_r_m": (0.035, 0.06),
                     "cord_r_m": (0.012, 0.02), "reach": (0.3, 0.8),
                     "band": (0.3, 0.6), "inner": 0.3, "pillar_inner": 0.4,
                     "pillar_min_m": 1.5, "spacing_m": 0.6, "sway_m": 0.06,
                     "sides": (6, 4), "segments": (5, 4),
                     "props": {"n": (14, 22), "top_m": (1.6, 2.8), "low_m": 0.3,
                               "reach_m": (1.0, 1.6), "reach_k": (0.6, 0.95),
                               "r_m": (0.045, 0.075), "exit": (-0.3, 0.12),
                               "sway_m": 0.07, "branch": 0.7,
                               "sides": 6, "segments": 9}},
}
