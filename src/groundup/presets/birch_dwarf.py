# Dwarf birch and dwarf willow: prostrate shrubs, the "shrub" form in
# proclib_species.py, knee-high at most. Deciduous, so seasonal: winter is bare
# stems, the dwarf birch turns red in autumn and the willow yellow. Reference photos in
# proclib_refs/{birch_dwarf,willow_dwarf}.json. States:
# burnt on a Gulf of Maine coast below the snow line, ash-dusted.
# No site-kit kind draws them yet: placement is the caller's.
# Winter's "foliage" row is the bark colour: with no leaves, the bare twigs are the
# source placed many times, so the engine cards them as slot 1 and would paint them green.
PRESET = {"factory": TREE, "species": "dwarf_birch", "season": True, "budget": 16000,
          "peak_gb": 3.5, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.12, 0.06, 0.04], "foliage": [0.07, 0.16, 0.04]},
          "season_colors": {"autumn": {"foliage": [0.55, 0.11, 0.03]},
                            "spring": {"foliage": [0.15, 0.30, 0.05]},
                            "winter": {"foliage": [0.15, 0.08, 0.05]}}}
