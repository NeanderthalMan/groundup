# Fig, two forms from proclib_species.py. ``fig`` is the orchard fig of
# a volcanic Atlantic island, Osirion and a river bank: deciduous, so seasonal (a thin late
# flush in spring, dark green summer, yellow autumn, bare smooth pale-grey limbs in winter, when
# the bare twigs are carded as slot 1 and winter's "foliage" row is the twig colour).
# ``fig_banyan`` is the evergreen tropical fig with its aerial roots, the strangler and
# banyan form. Reference photos in proclib_refs/fig*.json. States: burnt on
# the Yucatán Channel and in the Yucatán, regrowth and windthrown on a tropical reef island,
# ash-dusted.
PRESET = {"factory": TREE, "species": "fig", "season": True, "budget": 50000,
          "peak_gb": 7.0, "overrides": ["TreeFactory.fruit_chance=0.0"],
          "states": ["burnt", "regrowth", "windthrown", "ash-dusted"],
          "colors": {"wood": [0.30, 0.29, 0.26], "foliage": [0.06, 0.15, 0.04]},
          "season_colors": {"autumn": {"foliage": [0.55, 0.45, 0.08]},
                            "spring": {"foliage": [0.17, 0.34, 0.06]},
                            "winter": {"foliage": [0.24, 0.22, 0.19]}}}
