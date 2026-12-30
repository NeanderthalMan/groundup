# Oak, deciduous: winter bare, spring a thin yellow-green flush, summer a
# dense dark green, autumn russet-brown. Grey-brown, deeply fissured bark. Reference photos
# in proclib_refs/oak.json, and each season's own in oak-<season>.json,
# which that season's sheet cites. The coppiced form of the Pontic charcoal woods is the
# coppice state.
PRESET = {"factory": TREE, "species": "oak", "season": True, "budget": 60000,
          "peak_gb": 11.0, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["burnt", "coppice", "stump", "windthrown", "ash-dusted"],
          "colors": {"wood": [0.11, 0.10, 0.08], "foliage": [0.05, 0.12, 0.03]},
          "season_colors": {"autumn": {"foliage": [0.36, 0.19, 0.05]},
                            "spring": {"foliage": [0.20, 0.32, 0.05]}}}
