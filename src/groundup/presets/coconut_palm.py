# Coconut palm, Cocos nucifera: a tropical reef island's harbour tiers and shore crowns,
# and nowhere in the Americas (an Old World plant). Infinigen's
# CoconutTreeFactory, patched by proclib_coconut.py: a 9-20 m trunk with a drawn lean
# and bow (about a third are shore palms bowed 24-38 degrees), a crown of feather fronds and
# nut clusters. The nuts' material names coconut, a drop word, so the ``coconut`` accent keeps
# them. Evergreen and fruiting all year, so no season (the key stays "coconut_palm").
# Reference photos in proclib_refs/coconut_palm.json. States:
# windthrown in the combed groves inside a wave's reach, salt-killed on the harbour tiers
# below it, ash-dusted.
PRESET = {"factory": "infinigen.assets.objects.tropic_plants.CoconutTreeFactory",
          "coconut": "coconut_palm", "habit": "tree", "budget": 24000, "peak_gb": 3.0,
          "states": ["windthrown", "ash-dusted", "salt-killed"],
          "colors": {"wood": [0.24, 0.21, 0.17], "foliage": [0.10, 0.20, 0.04],
                     "accents": {"coconut": [0.22, 0.26, 0.05]}}}
