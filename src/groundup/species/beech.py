# Beech, a broadleaf: see BROADLEAF_REQUIRED. Fagus orientalis, the Oriental
# beech of the Black Sea uplands and the Caucasus, and F. sylvatica, which it matches in
# habit. Open-grown: a short smooth grey bole
# splitting into heavy ascending limbs, a broad dome widest low down, foliage in flat
# layered sprays (short, nearly level shoots, not birch's weeping ones), a large oval leaf.
# Forest trees run taller and the woods are coppiced; coppice is the "coppice" state of a
# baked variant, not a skeleton. Houston Durrant, de Rigo & Caudullo 2016, "Fagus
# sylvatica and other beeches in Europe", European Atlas of Forest Tree Species, pp. 94-95
# (paraphrased): beeches reach ~40 m in closed forest, with smooth thin grey bark and
# oval leaves; F. orientalis is the beech of the Black Sea mountains. Tuned by eye against proclib_refs/beech.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (13.0, 17.5), "bole": (0.08, 0.16), "crown_ratio": (0.38, 0.46),
    "crown_peak": (0.10, 0.25), "crown_exp": (0.5, 0.7), "branch_m": (0.38, 0.50),
    "angle": ((0.55, 0.80), (1.20, 1.45)), "arch": ((0.0, 0.03), (0.05, 0.12)),
    "weep_n": (8, 12), "weep_m": (0.7, 1.3), "weep_droop": (0.04, 0.18),
    "lean_deg": (0.0, 5.0), "wander": 0.06, "twig_depth": 9.0,
    "twig_scale": (0.75, 1.0), "leaf_scale": (0.22, 0.30), "leaf_density": (0.9, 1.0),
}
