# Wormwood / sagebrush, Artemisia: a low silver-grey semi-shrub on the Pontic
# steppe and the mammoth steppe, a proclib_bush.py skeleton on Infinigen's BushFactory.
# It changes with the season, so it takes one: silver-green in summer, greener in spring,
# strawish and thinner in autumn when it flowers, grey stems with a few dead leaves in
# winter (season_colors; leaf density per season is the bush's own). Reference photos in
# proclib_refs/sagebrush.json. No site-kit kind draws it yet: placement
# is the caller's.
PRESET = {"factory": "BushFactory", "bush": "sagebrush", "season": True,
          "budget": 16000, "peak_gb": 2.5, "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.16, 0.14, 0.11], "foliage": [0.42, 0.47, 0.38]},
          "season_colors": {"spring": {"foliage": [0.32, 0.42, 0.27]},
                            "autumn": {"foliage": [0.46, 0.40, 0.24]},
                            "winter": {"foliage": [0.30, 0.27, 0.22]}}}
