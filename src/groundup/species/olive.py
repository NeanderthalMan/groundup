# Olive, an evergreen broadleaf: Olea europaea, the cultivated olive of
# south-facing terraces, the Guadalquivir plain and Greece, and the wild olive or
# oleaster (var. sylvestris) of the hills around Gadir. One preset spans both: a short, thick, crooked bole forking low into
# a few heavy ascending limbs that spread into a broad, low, rounded crown, often wider
# than the tree is tall; dense fine shoots; narrow lance-shaped leaves, grey-green above
# and silvery beneath, so the crown reads grey-green and dull. Old trunks are fluted,
# twisted and hollow; Infinigen's skinning draws a round, solid stem, so the gnarl here is
# path wander, girth and lean, and the hollowing is not modelled. Evergreen, and the habit
# does not change with the season (it flowers small and cream in late spring, fruits in
# autumn), so it takes no season. Fraga, Caudullo & de Rigo 2016 (European Atlas of Forest
# Tree Species, Olea europaea, paraphrased): a long-lived evergreen tree or shrub up to
# ~15 m, usually much less, with a short, thick, gnarled trunk, a broad crown, and
# lanceolate leaves silvery on the underside. Heights here are an orchard or open tree,
# 4.5-7.5 m. Tuned by eye against proclib_refs/olive.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (4.5, 7.5), "bole": (0.08, 0.16), "crown_ratio": (0.75, 0.92),
    "crown_peak": (0.06, 0.18), "crown_exp": (0.7, 1.0), "branch_m": (0.40, 0.55),
    "angle": ((0.75, 1.0), (1.10, 1.35)), "arch": ((0.0, 0.04), (0.08, 0.16)),
    "weep_n": (10, 15), "weep_m": (1.2, 2.2), "weep_droop": (0.02, 0.15),
    "lean_deg": (0.0, 10.0), "wander": 0.16, "twig_depth": 10.0,
    "twig_scale": (0.8, 1.1), "leaf_scale": (0.16, 0.22), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.6, 1.3), "shoot_rng": (0.2, 0.95), "shoot_momentum": 0.45,
    "shoot_std": 0.16, "limb_momentum": 0.55, "limb_std": 0.22, "girth": 4.5,
    "twig_inst": 3,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.05),
        "vein_density": (5.0, 7.0), "vein_angle": (1.4, 1.8), "stem_length": (0.75, 0.85),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.07, 0.09)),
                                      (0.7, (0.06, 0.08)), (1.0, 0.0)]}},
}
