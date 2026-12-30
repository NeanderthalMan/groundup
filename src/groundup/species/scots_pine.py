# Scots pine, Pinus sylvestris, of boreal and upland Eurasia, a roofing timber:
# a long bare bole, a short crown of few, long,
# ascending whorls closing flat or domed with no leader spire, needles tufted at the limb
# ends, often a lean. Houston Durrant, de Rigo & Caudullo 2016, European Atlas of Forest
# Tree Species, Pinus sylvestris (paraphrased): up to ~35 m; the crown conical when young,
# rounded to flat-topped with age; thin orange-red bark on the upper trunk. Shape tuned by
# eye against the photos in proclib_refs/pine_scots.json. The bole range
# spans an edge tree (lower) and a forest-grown one (higher).
PARAMS = {
    "height_m": (14.0, 22.0), "bole": (0.40, 0.62), "crown_ratio": (0.22, 0.28),
    "crown_exp": (0.18, 0.32), "whorl_m": (0.75, 1.0), "per_whorl": 4,
    "angle": ((0.85, 1.05), (1.40, 1.60)), "droop": ((0.0, 0.02), (0.04, 0.10)),
    "tip_up": (0.05, 0.10), "club": (0.60, 1.35), "lean_deg": (0.0, 8.0), "wander": 0.12,
    "twig_depth": 2.0, "twig_scale": (0.7, 0.9), "fill": 0.5,
}
