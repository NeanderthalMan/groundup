# The Nile bank set. ``date_palm`` (Phoenix dactylifera)
# and ``doum_palm`` (Hyphaene thebaica) are drawn frond by frond in proclib_nilepalm.py on
# the patch path: Infinigen's palms have one trunk and one crown, and no fan leaf. The date
# palm is a tall trunk clothed in leaf bases under a round crown of stiff grey-green feather
# fronds, with offshoots at its foot; the doum palm's trunk forks in a Y one to three times,
# each tip a small crown of fans. Half the seeds of each are female trees hanging fruit; both
# are evergreen, so no season. ``tamarisk`` (Tamarix nilotica, with T. africana and T. gallica
# in mind for Gadir) is a proclib_bush.py skeleton on BushFactory, a loose multi-stemmed
# shrub of feathery grey-green sprays, Infinigen's needle standing in for the scale leaves.
# Placement is the caller's: the date palm on a river bank and Giza's valley floor, the doum
# palm on Giza's valley floor, the tamarisk on Giza's banks and at the brackish end of Gadir's
# river. States: ash-dusted for all three, and burnt for the tamarisk,
# which is the one Gadir places. Reference photos in proclib_refs/<preset>.json.
PRESET = {"factory": "BushFactory", "bush": "tamarix", "budget": 24000, "peak_gb": 3.0,
          "twig_cards": "foliage", "habit": "shrub", "states": ["burnt", "ash-dusted"],
          "colors": {"wood": [0.12, 0.09, 0.07], "foliage": [0.17, 0.22, 0.12]}}
