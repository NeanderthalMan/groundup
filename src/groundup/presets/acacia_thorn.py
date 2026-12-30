# Acacia / thorn tree, two forms from proclib_species.py. ``acacia`` is
# the Old World umbrella thorn (Vachellia tortilis, and the Nile acacia V. nilotica) of
# Giza's valley floor, escarpment and desert margin and a river bank: dark fissured
# bark, a flat crown of dull olive fuzz. ``acacia_thorn`` is the low New World thorn legume
# (V. farnesiana) of the Yucatán Channel: a crooked multi-stemmed
# shrub-tree, brighter green. Both are semi-evergreen with no change of habit, so no season
# (EVERGREEN). Their bare twigs are placed many times, so they are carded, and with leaflets
# this small a twig card stands for twig and leaflets together: ``twigs`` paints those cards
# a dark olive, or the crown reads as brown boxes. Reference photos in
# proclib_refs/acacia*.json. States:
# burnt and regrowth on the Yucatán Channel,
# ash-dusted.
PRESET = {"factory": TREE, "species": "acacia_farnesiana", "budget": 24000,
          "peak_gb": 2.5, "overrides": EVERGREEN,
          "states": ["burnt", "regrowth", "ash-dusted"],
          "colors": {"wood": [0.13, 0.10, 0.08], "foliage": [0.08, 0.17, 0.04],
                     "twigs": [0.08, 0.11, 0.05]}}
