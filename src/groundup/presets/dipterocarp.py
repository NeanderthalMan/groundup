# Dipterocarp: the emergent of a Sundaland island's kept forest, the
# broadleaf form in proclib_species.py: a 34-48 m straight bole on plank buttresses
# (aerial_roots' ``buttresses``, fins the engine draws after the bake) under a high, flat
# cauliflower crown. Evergreen, so no season (EVERGREEN). Pale grey-brown bark; dark green
# leathery leaves (linear RGB; reference photos in proclib_refs/
# dipterocarp.json). Its one state: ash-dusted. The crown's twigs sit in
# the leaf clumps, so ``twig_cards: "foliage"`` as the mangrove's.
PRESET = {"factory": TREE, "species": "dipterocarp", "budget": 60000, "peak_gb": 9.0,
          "overrides": EVERGREEN, "twig_cards": "foliage", "states": ["ash-dusted"],
          "colors": {"wood": [0.26, 0.23, 0.19], "foliage": [0.05, 0.13, 0.035]}}
