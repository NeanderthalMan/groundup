# Hornbeam, a broadleaf: see BROADLEAF_REQUIRED. Carpinus betulus, the hornbeam of the
# coppiced charcoal woods of the Black Sea uplands (with oak and beech) and of the Anatolian
# Black Sea forest. Open-grown: a short grey bole, fluted with muscle-like ridges, forking low
# into many steeply ascending limbs, so the crown is a fan or broad oval rather than beech's
# low dome, nearly as wide as tall; dense fine twigs; the leaf a pointed oval, finely
# double-toothed, ribbed by 10-15 pairs of straight parallel veins. Sikkema, Caudullo & de Rigo
# 2016, "Carpinus betulus in Europe", European Atlas of Forest Tree Species, pp. 74-75
# (paraphrased): a medium tree to ~25-30 m, usually less, with a fluted trunk, smooth grey
# bark, oval double-serrate leaves 5-10 cm, yellow to orange-brown in autumn; it coppices
# readily and was long cut for fuel and charcoal. Fluting is a bark-shading matter the .glb
# does not carry (its wood is one grey). The coppiced form is the "coppice" state of a baked
# variant, as for oak and beech. The leaf is LeafFactoryV2 with a narrow ovate genome, many
# veins and fine shallow teeth. A first tune (crown_ratio 0.28-0.36, height 11-16 m) baked
# columns twice as tall as wide, so the crown and the base limb angle were widened; the twigs
# were then set deeper from the tips (twig_depth 9.5, from 8.5) and larger, with larger leaves,
# because the crowns still read thin beside the photos. Tuned by eye against
# proclib_refs/hornbeam.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (10.5, 15.0), "bole": (0.08, 0.16), "crown_ratio": (0.42, 0.50),
    "crown_peak": (0.30, 0.50), "crown_exp": (0.6, 0.85), "branch_m": (0.40, 0.55),
    "angle": ((0.40, 0.60), (0.90, 1.15)), "arch": ((0.0, 0.03), (0.03, 0.08)),
    "weep_n": (8, 12), "weep_m": (0.7, 1.2), "weep_droop": (0.02, 0.12),
    "lean_deg": (0.0, 6.0), "wander": 0.07, "twig_depth": 9.5,
    "twig_scale": (0.8, 1.0), "leaf_scale": (0.24, 0.30), "leaf_density": (0.9, 1.0),
    "girth": 1.1,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (16.0, 20.0), "jigsaw_depth": (0.3, 0.7),
        "vein_density": (14.0, 18.0), "vein_angle": (0.6, 0.9),
        "leaf_shape_control_points": [(0.0, 0.0), (0.32, (0.21, 0.25)),
                                      (0.72, (0.15, 0.19)), (1.0, 0.0)]}},
}
