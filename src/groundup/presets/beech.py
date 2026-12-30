# Beech: the broadleaf form in proclib_species.py, the Pontic beech of
# a Black Sea upland vale's charcoal woods. Smooth grey bark all the way up, so one wood
# colour; dark glossy green in summer, bright lime in spring, copper in autumn. Winter is bare
# twigs, which the engine cards as slot 1 (see the dwarf shrubs), so winter's "foliage"
# row is the twig colour. Reference photos in proclib_refs/beech.json.
# States: coppice for the charcoal woods,
# stump for the shaft-head stump field, ash-dusted.
PRESET = {"factory": TREE, "species": "beech", "season": True, "budget": 60000,
          "peak_gb": 8.0, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["coppice", "stump", "ash-dusted"],
          "colors": {"wood": [0.24, 0.24, 0.22], "foliage": [0.05, 0.14, 0.03]},
          "season_colors": {"autumn": {"foliage": [0.50, 0.19, 0.03]},
                            "spring": {"foliage": [0.20, 0.42, 0.05]},
                            "winter": {"foliage": [0.13, 0.11, 0.09]}}}
