# Larch, Larix sibirica / L. decidua. The mammoth steppe's "patchy larch"
# of Siberia and the Alps. A deciduous conifer: soft
# needles in tufts on short spurs, light green in summer, gold in autumn, shed in winter
# to a grey-brown twiggy cone, bright green tufts in spring (``needles``). An open,
# irregular cone on a straight leader; limbs widely spaced, level to slightly ascending
# above, sweeping down below with the tips turned up; the crown open enough to see the
# sky through. Da Ronch, Caudullo, Tinner & de Rigo 2016, European Atlas of Forest Tree
# Species, Larix decidua and other larches (paraphrased): 25-45 m in forest, the crown
# conical when young and broader and irregular with age, the only European conifer to
# shed its needles. A steppe tree stands open and lower, so the heights run 10-20 m.
# Tuned by eye against proclib_refs/larch-<season>.json.
PARAMS = {
    "height_m": (10.0, 20.0), "bole": (0.06, 0.2), "crown_ratio": (0.21, 0.27),
    "crown_exp": (0.8, 1.0), "whorl_m": (0.45, 0.65), "per_whorl": 4,
    "angle": ((1.0, 1.2), (1.55, 1.75)), "droop": ((0.0, 0.03), (0.08, 0.16)),
    "tip_up": (0.06, 0.12), "club": (1.0, 1.0), "lean_deg": (0.0, 6.0), "wander": 0.1,
    "twig_depth": 7.0, "twig_scale": (0.55, 0.75), "fill": 0.3, "radius": (0.05, 0.0025),
    "needles": {"summer": 1.0, "autumn": 0.9, "winter": 0.0, "spring": 0.7},
}
