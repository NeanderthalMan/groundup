# The Caribbean and Yucatán dry-forest set:
# three broadleaf forms for the Caribbean upland and shore and the Yucatán karst's
# plain, beach and cenote gallery: dry forest, scrub and gallery wood, the species
# chosen on [correa-metrio-2012-rapid]. All three are New World natives. Their habits are paraphrased from Little & Wadsworth 1964,
# Common Trees of Puerto Rico and the Virgin Islands (USDA Agriculture Handbook 249).
#
# ``bursera_simaruba``, gumbo-limbo (almácigo): a stout, short trunk forking at head
# height into a few thick, crooked, ascending limbs under a broad, irregular, open crown
# about as wide as the tree is tall. The bark is the tree's mark: smooth, shiny, copper
# to red-brown, peeling in thin papery flakes. Leaves pinnate, three to nine ovate
# leaflets with drawn-out tips, crowded near the shoot tips, so the crown is thin and the
# limbs show through it. A tree of 8-18 m in the forest; heights here are a dry-forest or
# garden-edge tree, 7-12 m. Dry-season deciduous (bare in the late dry season, February to
# April), and in leaf through October and November, the end of the rains at
# 21-22°N; so it takes no season and is built in leaf. A leaflet is a leaf_v2 here, so a
# leafy twig stands for a compound leaf. Tuned by eye against
# proclib_refs/gumbo_limbo.json.
PARAMS = {
    "form": "broadleaf",
    "height_m": (7.0, 12.0), "bole": (0.08, 0.16), "crown_ratio": (0.72, 0.88),
    "crown_peak": (0.1, 0.25), "crown_exp": (0.7, 1.0), "branch_m": (0.55, 0.8),
    "angle": ((0.6, 0.85), (1.05, 1.3)), "arch": ((0.0, 0.03), (0.05, 0.12)),
    "weep_n": (6, 10), "weep_m": (1.2, 2.2), "weep_droop": (-0.06, 0.04),
    "lean_deg": (0.0, 12.0), "wander": 0.18, "twig_depth": 5.0,
    "twig_scale": (1.1, 1.4), "leaf_scale": (0.30, 0.38), "leaf_density": (0.8, 0.95),
    "shoot_angle": (0.6, 1.2), "shoot_rng": (0.35, 0.95), "shoot_momentum": 0.4,
    "shoot_std": 0.18, "limb_momentum": 0.5, "limb_std": 0.22, "girth": 2.6,
    "twig_inst": 2,
    "leaf": {"type": "leaf_v2", "genome": {
        "jigsaw_scale": (5.0, 8.0), "jigsaw_depth": (0.0, 0.02),
        "vein_density": (5.0, 7.0), "vein_angle": (1.2, 1.5), "stem_length": (0.7, 0.8),
        "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.17, 0.21)),
                                      (0.7, (0.11, 0.14)), (1.0, 0.0)]}},
}
