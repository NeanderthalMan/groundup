# Tree birch, the first broadleaf species: deciduous, so it takes a season
# (winter bare twigs, autumn yellow, spring a paler green than summer). Bark nearly black
# and fissured at the foot, chalk white above; the leaf colour changes with the season
# (season_colors). The fine twigs are dark red-brown, not white (``twigs``): a winter
# birch's bare crown is a purple-brown haze over the white limbs. Reference photos in
# proclib_refs/birch.json, and each season's own in birch-<season>.json,
# which that season's sheet cites.
PRESET = {"factory": TREE, "species": "birch", "season": True, "budget": 60000,
          "peak_gb": 7.0, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["burnt", "regrowth", "ash-dusted"],
          "colors": {"wood": [0.07, 0.06, 0.05], "upper": [0.62, 0.60, 0.55],
                     "upper_from": 0.12, "foliage": [0.10, 0.22, 0.04],
                     "twigs": [0.13, 0.05, 0.035]},
          "season_colors": {"autumn": {"foliage": [0.70, 0.48, 0.05]},
                            "spring": {"foliage": [0.22, 0.40, 0.06]}}}
