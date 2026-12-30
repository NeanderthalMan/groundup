# Holm and cork oak: the broadleaf form in proclib_species.py, Gadir's
# evergreen oak, separate from the deciduous "oak". Evergreen, so the season is pinned
# (EVERGREEN). Cork oak's thick pale furrowed bark; small dark grey-green entire leaves
# (linear RGB; reference photos in proclib_refs/holm_oak.json). The
# crown's twigs sit inside the leaf mass, so ``twig_cards: "foliage"``. States: burnt, and
# ash-dusted.
PRESET = {"factory": TREE, "species": "holm_oak", "budget": 45000, "peak_gb": 6.0,
          "overrides": EVERGREEN, "twig_cards": "foliage",
          "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.26, 0.21, 0.16], "foliage": [0.07, 0.11, 0.06]}}
