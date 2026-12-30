# Oak, a broadleaf: the deciduous oak of the Black Sea upland woods (coppice and timber)
# and temperate Europe, modelled on pedunculate oak, Quercus robur. An open-grown oak: a short,
# stout bole forking low into a few heavy, crooked limbs, the lowest spreading near level
# and longest, so the crown is a broad dome about as wide as the tree is tall; secondary
# limbs (the ``weep`` shoots, held out or turned up rather than hanging) zig-zag off them.
# Eaton, Caudullo, Oliveira & de Rigo 2016, European Atlas of Forest Tree Species, Quercus
# robur and Q. petraea (paraphrased): up to ~40 m, usually 25-35 m; open-grown trees have a
# short trunk and a broad, irregular crown of heavy, twisted limbs; leaves 7-14 cm, with
# 4-5 pairs of rounded lobes and two small auricles at a very short stalk. The heights
# here are a mature field or edge tree, not a forest giant. The leaf is LeafFactoryV2 with
# a deep, few-lobed obovate genome: Infinigen's jigsaw draws forward-pointing lobes, not
# rounded ones, which is as close as its leaf gets. Tuned by eye against
# proclib_refs/oak.json (oak-<season>.json per season). The coppiced form is the ``coppice`` state
# (proclib.py state coppice oak-<season>), many stems from a stool.
PARAMS = {
    "form": "broadleaf",
    "height_m": (12.0, 17.0), "bole": (0.12, 0.22), "crown_ratio": (0.56, 0.70),
    "crown_peak": (0.08, 0.22), "crown_exp": (0.6, 0.9), "branch_m": (0.7, 1.0),
    "angle": ((0.55, 0.80), (1.40, 1.60)), "arch": ((0.0, 0.04), (0.08, 0.14)),
    "weep_n": (10, 15), "weep_m": (2.5, 4.5), "weep_droop": (-0.12, 0.04),
    "lean_deg": (0.0, 6.0), "wander": 0.12, "twig_depth": 11.0,
    "twig_scale": (1.3, 1.7), "leaf_scale": (0.28, 0.36), "leaf_density": (0.9, 1.0),
    "shoot_angle": (0.7, 1.4), "shoot_rng": (0.15, 0.95), "shoot_momentum": 0.4,
    "shoot_std": 0.18, "limb_momentum": 0.6, "limb_std": 0.2, "girth": 2.2,
    "twig_inst": 3,
    "season_leaves": {"spring": 0.6, "autumn": 0.85},
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (4.5, 6.0), "jigsaw_depth": (3.5, 5.0),
        "vein_density": (5.0, 7.0), "vein_angle": (0.8, 1.2),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.16, 0.22)),
                                      (0.72, (0.28, 0.34)), (1.0, 0.0)]}},
}
