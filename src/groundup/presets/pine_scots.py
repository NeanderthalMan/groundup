# Scots pine: grey-brown furrowed bark low on the bole, thin orange bark from about
# halfway up, blue-green needles (linear RGB; reference photos in
# proclib_refs/pine_scots.json).
PRESET = {"factory": TREE, "species": "scots_pine", "budget": 50000, "peak_gb": 5.5,
          "overrides": EVERGREEN,
          "colors": {"wood": [0.16, 0.12, 0.09], "upper": [0.45, 0.18, 0.07],
                     "upper_from": 0.45, "foliage": [0.09, 0.16, 0.11]}}
