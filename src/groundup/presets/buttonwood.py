# The Caribbean and Yucatán dry-forest set,
# broadleaf forms from proclib_species.py, all New World natives
# (no coconut or other Old World plant here). ``gumbo_limbo`` (Bursera simaruba) is the dry
# forest's red-barked tree, the Yucatán Channel's upland and the karst plain: its copper bark is the
# wood colour. ``sea_grape`` (Coccoloba uvifera) is the beach-ridge thicket at both sites,
# big round leaves on grey stems. ``buttonwood`` (Conocarpus erectus) is the mangrove's
# landward rim, a leaning grey shrub-tree. ``ceiba`` (Ceiba pentandra) is the emergent at
# the cenote lips, a pale grey bole on plank buttresses under a flat umbrella crown, built
# at a fifth of life size as the dipterocarp is; its tallest seed peaks near 14 GB, so bake
# it alone on a quiet host. None changes habit in late autumn (the gumbo-limbo and the
# ceiba are in leaf until the late dry season), so no season (EVERGREEN pins summer).
# Their crowns' twigs sit in the leaf mass, so ``twig_cards: "foliage"`` as the mangrove's:
# the first trials carded them as copper and grey boxes.
# Reference photos in proclib_refs/<key>.json. States:
# burnt on the Yucatán Channel and in the
# Yucatán, ash-dusted.
PRESET = {"factory": TREE, "species": "conocarpus_erectus", "budget": 30000,
          "peak_gb": 7.5, "overrides": EVERGREEN, "twig_cards": "foliage",
          "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.13, 0.11, 0.09], "foliage": [0.08, 0.15, 0.05]}}
