# Holm and cork oak, Quercus ilex and Q. suber: the evergreen oak of
# Iberia around Gadir (the deciduous oak is "oak"). The broadleaf form, but
# evergreen: a dense, rounded, low-branched crown, the leaf small, narrow elliptic and
# entire (jigsaw_depth near 0, as the olive's), dark grey-green. Cork oak's thick pale
# furrowed bark is the preset's wood colour. Habit: holm oak ~8-15 m in the open with a
# broad domed crown, cork oak 10-20 m (paraphrased from general Mediterranean forestry
# accounts). Tuned by eye against proclib_refs/holm_oak.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (8.0, 13.0), "bole": (0.10, 0.20), "crown_ratio": (0.70, 0.86),
    "crown_peak": (0.06, 0.18), "crown_exp": (0.6, 0.9), "branch_m": (0.55, 0.80),
    "angle": ((0.60, 0.85), (1.30, 1.55)), "arch": ((0.0, 0.04), (0.08, 0.14)),
    "weep_n": (10, 15), "weep_m": (1.8, 3.2), "weep_droop": (-0.08, 0.08),
    "lean_deg": (0.0, 6.0), "wander": 0.14, "twig_depth": 11.0,
    "twig_scale": (1.0, 1.4), "leaf_scale": (0.14, 0.20), "leaf_density": (0.95, 1.0),
    "shoot_angle": (0.7, 1.4), "shoot_rng": (0.15, 0.95), "shoot_momentum": 0.45,
    "shoot_std": 0.17, "limb_momentum": 0.6, "limb_std": 0.2, "girth": 3.0,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.05),
        "vein_density": (5.0, 7.0), "vein_angle": (1.2, 1.6), "stem_length": (0.75, 0.85),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.10, 0.13)),
                                      (0.7, (0.09, 0.12)), (1.0, 0.0)]}},
}
