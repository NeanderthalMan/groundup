# Dipterocarp, the emergent of the Sundaland rainforest: upland and volcanic-flank
# forest, tapped for damar resin.
# Modelled on the big Shorea and Dipterocarpus species: a very tall, straight, cylindrical
# bole clear of branches for half to two-thirds of the height, plank buttresses at its
# foot, and a high crown of a few heavy limbs that climb steeply and fork into rounded
# clumps of leaves, the "cauliflower" crown, flat-topped and much shallower than the bole
# is long. Leaves large, leathery, entire and elliptic. Ashton 1982, Flora Malesiana ser. I
# 9(2), Dipterocarpaceae (paraphrased): mostly large to very large trees, often emergent,
# to 50-70 m; bole straight and cylindrical, frequently buttressed; crown hemispherical
# or umbrella-shaped with few large ascending branches; leaves entire, often coriaceous.
# Heights here are a mature kept-forest emergent, a 34-48 m trunk with the crown above it,
# not the record 90 m yellow meranti. Evergreen, and the mass flowering every few years
# does not change the habit, so no season. Tuned by eye against
# proclib_refs/dipterocarp.json. Buttresses are ``aerial_roots``'
# ``buttresses``, drawn by the engine after the bake; it hangs no pillars or cords.
PARAMS = {
    "form": "broadleaf",
    "height_m": (34.0, 48.0), "bole": (0.64, 0.74), "crown_ratio": (0.24, 0.32),
    "crown_peak": (0.05, 0.15), "crown_exp": (0.9, 1.3), "branch_m": (1.2, 1.8),
    "angle": ((0.60, 0.85), (0.90, 1.15)), "arch": ((0.0, 0.02), (0.02, 0.06)),
    "weep_n": (12, 18), "weep_m": (3.0, 5.0), "weep_droop": (-0.15, -0.03),
    "lean_deg": (0.0, 4.0), "wander": 0.03, "twig_depth": 14.0,
    "twig_scale": (4.5, 6.0), "leaf_scale": (0.30, 0.38), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.5, 1.0), "shoot_rng": (0.3, 0.98), "shoot_momentum": 0.55,
    "shoot_std": 0.12, "limb_momentum": 0.75, "limb_std": 0.12, "girth": 3.2,
    "twig_inst": 3, "build_scale": 0.2,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.02),
        "vein_density": (5.0, 7.0), "vein_angle": (1.0, 1.3), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.18, 0.22)),
                                      (0.7, (0.17, 0.21)), (1.0, 0.0)]}},
    "aerial_roots": {"pillars": (0, 0), "cords": (0, 0), "pillar_r_m": (0.1, 0.1),
                     "cord_r_m": (0.02, 0.02), "reach": (0.5, 0.5), "band": (0.6, 0.9),
                     "inner": 0.3, "pillar_inner": 0.4, "pillar_min_m": 2.0,
                     "spacing_m": 1.0, "sway_m": 0.0, "sides": (6, 4),
                     "segments": (4, 4),
                     "buttresses": {"n": (4, 7), "top_m": (4.0, 7.0),
                                    "reach_m": (0.6, 1.0), "concave": (1.6, 2.4),
                                    "thick_m": (0.10, 0.28), "sway_m": 0.4,
                                    "cols": 10, "rows": 3}},
}
