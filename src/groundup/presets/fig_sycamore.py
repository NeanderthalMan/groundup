# ``fig_sycamore`` is the Nile's sycamore fig, Ficus sycomorus, by Giza's
# channels: the "sycamore_fig" species, a broad
# evergreen dome on a short fluted trunk with no aerial roots. Yellowish-grey bark, a dull
# mid-green crown whose twigs sit inside the leaf mass (``twig_cards: "foliage"``). Reference
# photos in proclib_refs/fig_sycamore.json. Its one state is ash-dusted.
PRESET = {"factory": TREE, "species": "sycamore_fig", "budget": 60000,
          "peak_gb": 6.0, "overrides": EVERGREEN, "twig_cards": "foliage",
          "states": ["ash-dusted"],
          "colors": {"wood": [0.30, 0.25, 0.15], "foliage": [0.07, 0.14, 0.04]}}
