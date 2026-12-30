# Banyan, the tropical fig: the strangler and banyan form of Sundaland and tropical Asia,
# a keystone fruit tree, and the stand-in for the New World strangler figs
# of the Yucatán and the Caribbean until one of their own is modelled. A thick, fluted trunk, a
# vast flat-topped crown far wider than tall on long, near-level limbs, a dense dark
# evergreen canopy of large leathery entire leaves, and aerial roots: many thin cords
# hanging from the limbs and a few that reached the ground and thickened into pillar
# trunks under the outer limbs (``aerial_roots``, drawn by the engine after the bake).
# Flora of China vol. 5 (2003), Ficus benghalensis (paraphrased): an evergreen tree to
# 30 m, its crown spreading widely, with many aerial roots that become pillar trunks;
# leaves leathery, broadly ovate, 10-30 cm, margin entire. Heights here are a village or
# riverside tree, 10-15 m to the crown top, spread about twice the height; the colonies of hundreds of
# pillars are many such trees, not one variant. Tuned by eye against
# proclib_refs/fig_banyan.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (8.0, 12.0), "bole": (0.24, 0.34), "crown_ratio": (1.0, 1.2),
    "crown_peak": (0.05, 0.15), "crown_exp": (0.4, 0.6), "branch_m": (0.8, 1.1),
    "angle": ((1.0, 1.25), (1.45, 1.62)), "arch": ((0.0, 0.03), (0.03, 0.07)),
    "weep_n": (12, 16), "weep_m": (2.5, 4.0), "weep_droop": (-0.15, 0.0),
    "lean_deg": (0.0, 5.0), "wander": 0.1, "twig_depth": 14.0,
    "twig_scale": (1.7, 2.1), "leaf_scale": (0.30, 0.38), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.7, 1.3), "shoot_rng": (0.2, 0.95), "shoot_momentum": 0.5,
    "shoot_std": 0.14, "limb_momentum": 0.75, "limb_std": 0.1, "girth": 2.8,
    "twig_inst": 3,
    "aerial_roots": {"pillars": (4, 8), "cords": (40, 70), "pillar_r_m": (0.12, 0.28),
                     "cord_r_m": (0.015, 0.035), "reach": (0.25, 0.85),
                     "band": (0.35, 0.9), "inner": 0.25, "pillar_inner": 0.35, "pillar_min_m": 2.0,
                     "spacing_m": 0.7, "sway_m": 0.12, "sides": (8, 5),
                     "segments": (5, 5)},
}
