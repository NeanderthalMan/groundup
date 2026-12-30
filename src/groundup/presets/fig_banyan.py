# Fig, two forms from proclib_species.py. ``fig`` is the orchard fig of
# a volcanic Atlantic island, Osirion and a river bank: deciduous, so seasonal (a thin late
# flush in spring, dark green summer, yellow autumn, bare smooth pale-grey limbs in winter, when
# the bare twigs are carded as slot 1 and winter's "foliage" row is the twig colour).
# ``fig_banyan`` is the evergreen tropical fig with its aerial roots, the strangler and
# banyan form. Reference photos in proclib_refs/fig*.json. States: burnt on
# the Yucatán Channel and in the Yucatán, regrowth and windthrown on a tropical reef island,
# ash-dusted.
PRESET = {"factory": TREE, "species": "banyan", "budget": 60000, "peak_gb": 8.5,
          "overrides": EVERGREEN,
          "states": ["burnt", "regrowth", "windthrown", "ash-dusted"],
          "colors": {"wood": [0.20, 0.18, 0.15], "foliage": [0.04, 0.12, 0.03]}}
