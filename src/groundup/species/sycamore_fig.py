# Sycamore fig, Ficus sycomorus: the Nile's fig, by the channels on Giza's
# riverside band. A broad shade tree, unlike the orchard
# "fig" and the "banyan": a short, thick, often fluted trunk that soon forks into a few heavy
# spreading limbs under a dense, rounded, evergreen dome wider than it is tall, and no aerial
# roots. Its crown is smaller than the banyan's and rounder on top, its leaves smaller and
# entire (Infinigen's broadleaf leaf), its bark yellowish grey. Orwa et al. 2009,
# Agroforestree Database 4.0, Ficus sycomorus (paraphrased): a semi-deciduous tree to about
# 20 m that soon branches into a large crown, often buttressed; leaves broadly ovate to
# elliptic, 2.5-21 cm. Heights here are a planted or riverside shade tree, about 10-14 m to
# the crown top and 1.3-1.7 times as wide. The fluted foot is low ``buttresses`` (the
# ceiba's, drawn after the bake), with no pillars or cords. Keep the fins under the lowest
# limb: a fin finds the bark by slicing all the wood at its own height, so one that reaches a
# limb (a bole under 0.28 put limbs at 1.2 m) reads the limb as bark and stands off the trunk.
# Tuned by eye against proclib_refs/fig_sycamore.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (6.0, 8.5), "bole": (0.28, 0.36), "crown_ratio": (1.05, 1.2),
    "crown_peak": (0.05, 0.18), "crown_exp": (0.5, 0.75), "branch_m": (0.6, 0.9),
    "angle": ((1.05, 1.3), (1.22, 1.4)), "arch": ((0.0, 0.03), (0.03, 0.07)),
    "weep_n": (12, 16), "weep_m": (2.0, 3.2), "weep_droop": (-0.10, 0.03),
    "lean_deg": (0.0, 8.0), "wander": 0.12, "twig_depth": 14.0,
    "twig_scale": (1.7, 2.1), "leaf_scale": (0.26, 0.32), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.7, 1.3), "shoot_rng": (0.2, 0.95), "shoot_momentum": 0.5,
    "shoot_std": 0.14, "limb_momentum": 0.65, "limb_std": 0.14, "girth": 3.6,
    "twig_inst": 3,
    "aerial_roots": {"pillars": (0, 0), "cords": (0, 0), "pillar_r_m": (0.1, 0.1),
                     "cord_r_m": (0.02, 0.02), "reach": (0.5, 0.5), "band": (0.6, 0.9),
                     "inner": 0.3, "pillar_inner": 0.4, "pillar_min_m": 2.0,
                     "spacing_m": 1.0, "sway_m": 0.0, "sides": (6, 4),
                     "segments": (4, 4),
                     "buttresses": {"n": (4, 6), "top_m": (0.5, 0.9),
                                    "reach_m": (0.5, 0.9), "concave": (1.6, 2.2),
                                    "thick_m": (0.18, 0.35), "sway_m": 0.3,
                                    "cols": 8, "rows": 3}},
}
