# ``ceiba_pentandra``, ceiba or silk-cotton tree (the Maya yaxche): the emergent at the
# Yucatán's cenote lips, over the gallery wood along the cenote chains, and on
# Caribbean run-off gullies. A very tall, straight, smooth grey trunk standing on great plank
# buttresses, clear of limbs for well over half its height, then a few huge limbs set out
# almost level in tiers under a broad, flattened, umbrella crown much wider than it is
# deep. Leaves palmately compound, five to nine lance-shaped leaflets; the young trunk's
# conical spines are far below a variant's triangle budget and are not modelled. Little &
# Wadsworth: a very large deciduous tree, 30-40 m and more, its straight trunk over large
# plank buttresses, its crown broad and flattened on nearly horizontal branches. Heights
# here are a cenote-lip emergent, a 26-38 m trunk with the crown on it. Dry-season
# deciduous (bare when it flowers, January to March) and in leaf through late autumn, so no
# season. Built at a fifth of life size and scaled back (``build_scale``, the dipterocarp's); the buttresses are ``aerial_roots``' ``buttresses``, drawn after the bake,
# and it hangs no pillars or cords. Tuned by eye against
# proclib_refs/ceiba.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (26.0, 38.0), "bole": (0.60, 0.70), "crown_ratio": (0.45, 0.55),
    "crown_peak": (0.03, 0.10), "crown_exp": (1.0, 1.3), "branch_m": (0.9, 1.3),
    "angle": ((1.4, 1.6), (0.85, 1.05)), "arch": ((0.0, 0.03), (0.12, 0.2)),
    "weep_n": (12, 18), "weep_m": (3.0, 5.0), "weep_droop": (-0.06, 0.03),
    "lean_deg": (0.0, 4.0), "wander": 0.04, "twig_depth": 14.0,
    "twig_scale": (4.5, 6.0), "leaf_scale": (0.28, 0.36), "leaf_density": (0.8, 0.95),
    "shoot_angle": (0.8, 1.3), "shoot_rng": (0.4, 0.98), "shoot_momentum": 0.55,
    "shoot_std": 0.12, "limb_momentum": 0.75, "limb_std": 0.12, "girth": 5.0,
    "twig_inst": 3, "build_scale": 0.2,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.02),
        "vein_density": (5.0, 7.0), "vein_angle": (1.2, 1.5), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.10, 0.13)),
                                      (0.7, (0.09, 0.12)), (1.0, 0.0)]}},
    "aerial_roots": {"pillars": (0, 0), "cords": (0, 0), "pillar_r_m": (0.1, 0.1),
                     "cord_r_m": (0.02, 0.02), "reach": (0.5, 0.5), "band": (0.6, 0.9),
                     "inner": 0.3, "pillar_inner": 0.4, "pillar_min_m": 2.0,
                     "spacing_m": 1.0, "sway_m": 0.0, "sides": (6, 4),
                     "segments": (4, 4),
                     "buttresses": {"n": (5, 8), "top_m": (4.5, 7.5),
                                    "reach_m": (1.0, 1.6), "concave": (1.8, 2.6),
                                    "thick_m": (0.25, 0.6), "sway_m": 0.5,
                                    "cols": 10, "rows": 3}},
}
