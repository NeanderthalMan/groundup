# Examples

Each example runs the whole stack on one site: ground, erosion (the native engine), ecosystem,
then a site-kit scene spec. None of them needs Blender unless you ask for a render.

    python3 examples/run_all.py                 # all three, spec only, into examples/out/
    python3 examples/build_site.py cadiz_bay    # one site
    BLENDER=/path/to/blender python3 examples/run_all.py --render   # also a quick still each

    python3 examples/build_site.py upland_valley --near   # eye-height cameras, fine ground, grass
    python3 src/groundup/site_credits.py examples/out/cadiz_bay/scene   # its sources and licences

`examples/out/` is not committed. Each site writes `erosion/`, `ecosystem/`, `scene/` (the job
folder: `spec.json` and its grids) and `sheets/` (erosion and ecosystem sheets, with Pillow).

- `coastal_cove`: a synthetic cove bitten into a coast that rises north out of the sea, with a
  hill and a headland ridge, at 25 m. It shows the sea cut-off, wet ground at the cove's head
  and riparian woods along the gullies the erosion cuts.
- `upland_valley`: a synthetic meandering valley at 400-700 m, its floor falling east, with no
  sea, at 30 m. It shows the sunny and shaded flanks taking different communities, and bare
  rock on the steep upper slopes.
- `cadiz_bay`: the east shore of the Bay of Cadiz, Spain, a 12 km square at 150 m, read from a
  committed ETOPO 2022 fixture (NOAA, public domain), so it runs offline. It shows real
  ground through the same layers; the scene exaggerates its heights four times.

The site contexts are in `sites.py`, and every figure in them carries its source string. The
plant communities are the library's generic forest-steppe set, the same for all three, so the
examples show the layers working rather than any real place's vegetation.

`sheets/` holds stills rendered from these jobs, when there are any.
