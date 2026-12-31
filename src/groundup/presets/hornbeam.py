# Hornbeam: the broadleaf form in proclib_species.py, the third tree, with oak and beech,
# of a Black Sea upland vale's coppiced charcoal woods. Smooth grey bark (fluted on the tree;
# one colour in the .glb); dark green in summer, a bright fresh green in spring, yellow going
# orange-brown in autumn. Winter is bare twigs, which the engine cards as slot 1 (see the dwarf
# shrubs), so winter's "foliage" row is the twig colour, as for beech. Reference photos in
# proclib_refs/hornbeam.json. States: coppice for the charcoal woods, stump for the shaft-head
# stump field, ash-dusted. Every seed tried drew Infinigen's shader_random_bark_mat, which sends
# the carded leafy twigs to slot 0, so the crown filled with grey boards; ``twig_cards:
# "foliage"`` puts them in the leaf mass, as for the holm oak. peak_gb: the bakes peaked at
# 3.6-7.1 GB, so 8.0 as for beech.
PRESET = {"factory": TREE, "species": "hornbeam", "season": True, "budget": 60000,
          "peak_gb": 8.0, "overrides": ["TreeFactory.fruit_chance=0.0"], "twig_cards": "foliage",
          "states": ["coppice", "stump", "ash-dusted"],
          "colors": {"wood": [0.20, 0.20, 0.19], "foliage": [0.05, 0.13, 0.03]},
          "season_colors": {"autumn": {"foliage": [0.52, 0.30, 0.04]},
                            "spring": {"foliage": [0.19, 0.40, 0.05]},
                            "winter": {"foliage": [0.14, 0.12, 0.10]}}}
