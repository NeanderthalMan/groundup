# Red mangrove, Rhizophora: the broadleaf form in proclib_species.py on a
# skirt of arching stilt roots (aerial_roots' ``props``, tubes the engine draws after the
# bake) with a few drop roots from the lower limbs. A Yucatán Channel lagoon edge, the
# Yucatán's mangrove flat and a tropical island's river approach. Evergreen, so no season (EVERGREEN). Grey-brown
# bark, the roots paler; dark glossy green leaves (linear RGB; reference photos in
# proclib_refs/mangrove.json). Its base is the mud the roots stand in: the
# tide line and where it grows are the caller's placement, not this preset's. States:
# burnt on the Yucatán Channel and in the
# Yucatán, regrowth on the lagoon edge, ash-dusted, salt-killed below a
# wave's reach. ``twig_cards: "foliage"`` puts the carded twigs in slot 1 whatever bark Infinigen
# drew: in a dense evergreen crown with the leaves crowded at the tips they sit inside the
# leaf mass, and a seed that drew "random_bark" otherwise carded them as brown wood boards
# (card_slot reads a bark-named twig source as bare wood, right for a winter larch).
PRESET = {"factory": TREE, "species": "mangrove", "budget": 45000, "peak_gb": 4.0,
          "overrides": EVERGREEN, "twig_cards": "foliage",
          "states": ["burnt", "regrowth", "ash-dusted", "salt-killed"],
          "colors": {"wood": [0.17, 0.14, 0.11], "foliage": [0.04, 0.12, 0.03]}}
