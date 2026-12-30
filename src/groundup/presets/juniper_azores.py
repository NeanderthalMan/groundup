# Juniper, two proclib_bush.py skeletons on BushFactory with Infinigen's
# needle. ``juniper`` is the low, dense Mediterranean coastal juniper of Gadir's dunes (J.
# phoenicea subsp. turbinata and J. oxycedrus subsp. macrocarpa); ``juniper_azores`` is the
# Azores juniper, J. brevifolia, a small wind-swept tree for a volcanic Atlantic island's
# upland and cliff-tops. Both evergreen, so no season. Placement is the caller's, not this
# table's. Grey-brown bark, redder on the Azores trees; dull dark green foliage on the coast,
# a brighter green on the Azores trees (linear RGB; reference photos in
# proclib_refs/juniper*.json). ``twig_cards: "foliage"``: an evergreen
# crown's twigs sit inside the needle mass (the mangrove). States,
# split by where each form
# grows: burnt at Gadir, salt-killed below the island's wave run-up, ash-dusted
# for both. peak_gb from 4 bakes each on the build host (2026-12-28): juniper
# 1.8-2.6 GB, juniper_azores 1.6-2.3 GB, rounded up.
PRESET = {"factory": "BushFactory", "bush": "juniper_brevifolia", "budget": 28000,
          "peak_gb": 3.0, "twig_cards": "foliage",
          "states": ["salt-killed", "ash-dusted"],
          "colors": {"wood": [0.18, 0.13, 0.10], "foliage": [0.05, 0.13, 0.03]}}
