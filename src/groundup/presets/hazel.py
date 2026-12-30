# Hazel, Corylus avellana: the multi-stemmed shrub of temperate Europe and
# Doggerland's coppiced groves, a proclib_bush.py skeleton on BushFactory (many straight
# rods from one stool, a broad rounded crown, 3-6 m). Deciduous, so seasonal: fresh
# yellow-green in spring, mid green in summer, butter yellow in autumn, bare in winter,
# when the bare twigs are carded as slot 1 and winter's "foliage" row is the twig colour.
# Smooth, glossy grey-brown bark. Reference photos in proclib_refs/hazel.json.
# States: coppice for the Doggerland groves,
# ash-dusted. Placement is the caller's.
PRESET = {"factory": "BushFactory", "bush": "hazel", "season": True,
          "budget": 24000, "peak_gb": 3.0, "states": ["coppice", "ash-dusted"],
          "colors": {"wood": [0.13, 0.09, 0.06], "foliage": [0.11, 0.22, 0.04]},
          "season_colors": {"spring": {"foliage": [0.20, 0.38, 0.06]},
                            "autumn": {"foliage": [0.55, 0.42, 0.08]},
                            "winter": {"foliage": [0.15, 0.10, 0.07]}}}
