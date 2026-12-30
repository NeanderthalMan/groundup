# Mediterranean evergreen scrub: lentisk, kermes oak, cistus and rosemary, one
# proclib_bush.py skeleton each on BushFactory, for Gadir's plain and Greek maquis.
# One preset per shrub, so a scene or a tangled bank mixes them by key; which kind draws
# them, and in what share, is placement, the caller's.
# Evergreen, so no season: each is its dry-season grey-green (autumn, at the end of
# the summer drought). Linear RGB: the lentisk a dark olive, the kermes oak a dull yellowish
# green, the cistus a felted grey, the rosemary grey-green. Reference photos in
# proclib_refs/<preset>.json. States: burnt at Gadir, ash-dusted.
# peak_gb from 8 bakes each on the build host (2026-12-28, a trial and the accept run): lentisk
# 1.8-2.4 GB, kermes oak 1.9-2.8, cistus 1.2-2.0, rosemary 1.3-1.7, rounded up.
PRESET = {"factory": "BushFactory", "bush": "kermes_oak", "budget": 20000,
          "peak_gb": 3.0, "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.17, 0.15, 0.13], "foliage": [0.14, 0.19, 0.06]}}
