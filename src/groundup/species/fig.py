# Fig, two broadleaf forms. The orchard fig, Ficus carica, of Mediterranean
# south-facing slopes, terraces and river banks: a low, broad shrub-tree that forks near the ground into a few
# thick, smooth grey limbs, ascending then spreading, so the crown is a wide low dome,
# usually wider than the tree is tall; big palmate leaves, three to five deep lobes, in
# clusters at the shoot tips, which are stout and few. Deciduous: bare grey limbs in
# winter, a late, thin spring flush, yellow in autumn. Flora of China vol. 5 (2003), Ficus
# carica (paraphrased): a deciduous shrub or small tree 3-10 m, much branched, bark grey
# and smooth, leaf blade broadly ovate and palmately 3-5-lobed, 10-20 cm. Heights here are
# an orchard or garden tree, 3-5.5 m to the leader and wider than tall. The leaf is
# Infinigen's maple, the only palmately lobed leaf it ships. Tuned by eye against proclib_refs/fig.json
# (fig-<season>.json per season). The skeleton has one trunk: a fig's several stems from
# the ground are approximated by a very short bole forking into near-level limbs.
PARAMS = {
    "form": "broadleaf",
    "height_m": (3.0, 5.5), "bole": (0.04, 0.10), "crown_ratio": (0.78, 0.98),
    "crown_peak": (0.08, 0.22), "crown_exp": (0.6, 0.9), "branch_m": (0.35, 0.55),
    "angle": ((0.65, 0.95), (1.2, 1.45)), "arch": ((0.0, 0.03), (0.06, 0.14)),
    "weep_n": (5, 9), "weep_m": (1.0, 2.0), "weep_droop": (-0.12, 0.03),
    "lean_deg": (0.0, 10.0), "wander": 0.12, "twig_depth": 5.0,
    "twig_scale": (0.9, 1.2), "leaf_scale": (0.34, 0.44), "leaf_density": (0.75, 0.9),
    "shoot_angle": (0.6, 1.2), "shoot_rng": (0.3, 0.95), "shoot_momentum": 0.45,
    "shoot_std": 0.15, "limb_momentum": 0.6, "limb_std": 0.16, "girth": 1.7,
    "twig_inst": 2,
    "season_leaves": {"spring": 0.45, "autumn": 0.7},
    "leaf": {"type": "leaf_maple"},
}
