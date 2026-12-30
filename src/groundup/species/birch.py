# Tree birch, a broadleaf: see BROADLEAF_REQUIRED for the keys. One preset
# spans two tree birches: paper birch, Betula papyrifera, on North American cut-over and
# riverside, and silver and downy birch, B. pendula / B. pubescens, across Eurasia from
# the Black Sea uplands and Doggerland to the steppe.
# Both are slender, with a narrow ovoid crown on a single leader, limbs ascending then
# arching out, and fine shoots hanging from them: strongly in silver birch, little in paper
# and downy birch, which is why ``weep_droop`` spans so wide. Beck, Caudullo, de Rigo &
# Tinner 2016, European Atlas of Forest Tree Species, Betula pendula and B. pubescens
# (paraphrased): up to ~25-30 m, crown narrow and conical when young, more open and
# rounded with age, branchlets pendulous in B. pendula; Silvics of North America vol. 2
# (USDA Agric. Handb. 654, 1990), Betula papyrifera: 15-21 m, crown narrow, oval to
# irregular. Tuned by eye against proclib_refs/birch.json; each season's
# sheet cites its own photos, birch-<season>.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (12.0, 19.0), "bole": (0.16, 0.32), "crown_ratio": (0.13, 0.19),
    "crown_peak": (0.25, 0.42), "crown_exp": (0.8, 1.2), "branch_m": (0.30, 0.42),
    "angle": ((0.40, 0.60), (0.85, 1.10)), "arch": ((0.0, 0.04), (0.10, 0.22)),
    "weep_n": (4, 8), "weep_m": (1.2, 2.6), "weep_droop": (0.25, 0.9),
    "lean_deg": (0.0, 7.0), "wander": 0.07, "twig_depth": 9.0,
    "twig_scale": (0.7, 0.95), "leaf_scale": (0.18, 0.24), "leaf_density": (0.85, 1.0),
}
