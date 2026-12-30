# Dwarf birch and dwarf willow: prostrate shrubs, the "shrub" form in
# proclib_species.py, knee-high at most. Deciduous, so seasonal: winter is bare
# stems, the dwarf birch turns red in autumn and the willow yellow. Reference photos in
# proclib_refs/{birch_dwarf,willow_dwarf}.json. States:
# burnt on a Gulf of Maine coast below the snow line, ash-dusted.
# No site-kit kind draws them yet: placement is the caller's.
# Winter's "foliage" row is the bark colour: with no leaves, the bare twigs are the
# source placed many times, so the engine cards them as slot 1 and would paint them green.
PRESET = {"factory": TREE, "species": "dwarf_willow", "season": True,
          "budget": 16000, "peak_gb": 3.5,
          "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.17, 0.11, 0.07], "foliage": [0.09, 0.19, 0.06]},
          "season_colors": {"autumn": {"foliage": [0.60, 0.47, 0.07]},
                            "spring": {"foliage": [0.18, 0.32, 0.08]},
                            "winter": {"foliage": [0.20, 0.13, 0.08]}}}
