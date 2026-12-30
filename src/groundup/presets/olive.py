# Olive: the broadleaf form in proclib_species.py, cultivated olive and
# wild olive. Evergreen with no seasonal change in habit, so no season and the season is
# pinned (EVERGREEN). Smooth to fissured pale grey bark; dull grey-green foliage, the
# silvery leaf undersides averaged in (linear RGB; reference photos in
# proclib_refs/olive.json). States:
# burnt at Gadir, ash-dusted.
PRESET = {"factory": TREE, "species": "olive", "budget": 40000, "peak_gb": 6.0,
          "overrides": EVERGREEN, "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.20, 0.19, 0.16], "foliage": [0.21, 0.24, 0.16]}}
