# Larch, a deciduous conifer, so it takes a season: the species' ``needles``
# thin the tufts (winter none, a bare grey-brown cone), and season_colors turns them
# (light green summer, gold autumn, fresh bright green spring). Grey-brown, reddish
# fissured bark (linear RGB; reference photos per season in
# proclib_refs/larch-<season>.json).
# Its one state is ash-dusted.
PRESET = {"factory": TREE, "species": "larch", "season": True, "budget": 50000,
          "peak_gb": 6.5, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["ash-dusted"],
          "colors": {"wood": [0.13, 0.08, 0.06], "foliage": [0.15, 0.24, 0.04]},
          "season_colors": {"autumn": {"foliage": [0.60, 0.34, 0.03]},
                            "spring": {"foliage": [0.22, 0.42, 0.05]}}}
