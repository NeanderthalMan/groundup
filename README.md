# groundup

groundup builds a place from the ground up, deterministically and in layers: real or synthetic
terrain, then erosion, then an ecosystem (insolation, soil, water, plant communities, grazing
pressure, fauna, shade), then a library of procedural plants, then a Blender scene with a
pluggable look. The same inputs and seeds give the same bytes, and every figure a caller hands
in carries a source string that the layers copy into their manifests unread.

MIT licence. Python 3.10 or newer.

## The layers

| Layer | Modules | Needs |
|---|---|---|
| Ground | `site_scene_kit` (`dem_box`, `DemGround`, `glo30_box`: ETOPO 2022 and Copernicus GLO-30 with a sha256 cache) | plain Python |
| Erosion | `erosion_kit`: stream-power incision and hillslope diffusion with spectral nudging, rock units, strata, scree, coasts, dunes, karst, volcanic stamps; engines `native`, `fastscape`, `landlab` | numpy |
| Ecosystem | `ecosystem_kit` (insolation, soil depth, water balance, plant communities), `ecosystem_pressure` (woodland cut, coppiced and grazed around a settlement), `ecosystem_fauna`, `ecosystem_shadow`, `beyer2020` (a past-climate reader) | numpy |
| Site context | `site_context`: the one object a caller hands every layer (latitude, orbit, climate, communities), and the sun's place in the sky on a date at that latitude | plain Python |
| Plant library | `proclib*.py`, `species/`, `presets/`: Infinigen-based bakes, seasonal variants, states (burnt, coppice, stump, windthrown, ash-dusted, salt-killed), tangled banks, reference-photo sheets | Infinigen to bake; plain Python to plan |
| Stonework | `site_masonry` (coursed and rubble walls, gatehouses, towers, and cobbled, flagged or earth streets, laid stone by stone near the cameras) | numpy |
| Street props | `site_scene_kit` (`ScatterOut.prop`: anvil, bellows, trough, barrel, basket, pot, bench, cloth, heaps, cart, fence, woodpile; `ScatterOut.mesh_kind`: a premade mesh, through the licence gate) | plain Python |
| Hero trees | `proclib_hero`: a tree for beside the camera, with bark furrows in the mesh, photographed CC0 bark and leaves, and light through the leaves. One preset so far, `oak` | Blender and numpy; network once, for the textures |
| Scene | `site_scene_kit` (the spec side: terrain, fill, scatter, economy, cameras, parameters) and `site_scene_blender` (the Blender side); `interior_scene_kit` / `interior_scene_blender` and `data/interior_viewer.html` for walkable interiors; `site_look` for look plugins | plain Python, then Blender |
| Assets | `polyhaven`, `ambientcg` (CC0 skies and PBR materials, pinned by sha256), `clips` (licensed Commons video), `meshes` (the licence gate for pinned meshes) | network to fetch |
| USD export | `site_scene_usd`: a scene job as an OpenUSD stage, with instancers, model variants and provenance | `usd-core` (`pip install "groundup[usd]"`) |
| Near the camera | `site_ground` (terrain refined to centimetres around the cameras, ground materials, worn paths, rivers), `site_grass` (ground cover by the clump, bent by the wind), `site_volumes` (smoke and haze as OpenVDB) | numpy; Blender's Python or pyopenvdb for volumes |
| Art direction | `site_overrides`: notes that change a layer's masks and survive a rebuild | plain Python; numpy for grids |
| Handing over | `site_credits` (every source, licence and credit in a job); [docs/handoff.md](docs/handoff.md) says what a scene contains | plain Python |
| Render kit | `render_kit/`: the standalone job format (`SPEC.md`) and an example job for `site_scene_blender.py` | Blender |

The modules sit flat in `src/groundup/` and import each other by bare name, because Blender runs
several of them as scripts. `import groundup` puts that folder on `sys.path`.

## Install

    pip install -e ".[numpy,images]"          # from a checkout
    pip install "git+https://github.com/NeanderthalMan/groundup@<commit>"

Optional extras: `fastscape` (fastscapelib, GPL-3.0, so it stays optional), `landlab`,
`climate` (netCDF4, to build Beyer 2020 fixtures). Blender (4.2 LTS or 5.x) renders scenes and
is found through `$BLENDER` or `blender` on `PATH`. Infinigen bakes plants and is found through
`$INFINIGEN_PY` (its venv's python) and `$INFINIGEN_SRC` (its checkout).

## Quickstart

```python
import groundup                      # puts the modules on sys.path
import erosion_kit as EK
import ecosystem_kit as X
import site_context as SC
import numpy as np

y, x = np.mgrid[0:64, 0:64] * 30.0
z0 = 0.05 * x + 200.0 * np.exp(-((y - 960.0) / 300.0) ** 2)
er = EK.erode(z0, 30.0, {"years": 20000.0, "cutoff_m": 600.0, "defacet_m": 0.0}, engine="native")
res = X.run(er, 30.0, SC.BENCH, (1.0, 0.0))       # the bench context ships with the library
X.write("out/ecosystem", res, 0.0, 0.0, 30.0, SC.BENCH, {"tool": "quickstart"})
```

A real site builds its own `SiteContext` (see `site_context.py` and `examples/sites.py`) and
either passes it to the layers or `register`s it so they can find it by name.

## Examples

`examples/` has three sites that run end to end with no Blender: a synthetic coastal cove, a
synthetic upland valley, and the east shore of the Bay of Cadiz from a committed ETOPO 2022
fixture. `python3 examples/run_all.py` writes them to `examples/out/`. See
`examples/README.md`.

![The coastal cove](examples/sheets/coastal_cove.png)
![The upland valley](examples/sheets/upland_valley.png)
![The Bay of Cadiz, heights x4](examples/sheets/cadiz_bay.png)

Quick Cycles stills (12 samples) of the three example jobs, rendered with Blender 5.1.

![Eye height in the upland valley](examples/sheets/near_ground.jpg)

![The valley's stream](examples/sheets/near_stream.jpg)

`build_site.py upland_valley --near` at eye height (48 samples, Blender 4.2). The plain trees are
the scene's stand-ins, drawn when no baked plant library is set.

![A gate, two towers and a cobbled street](examples/sheets/near_gate.jpg)
![A rubble wall at eye height](examples/sheets/near_wall.jpg)

`render_kit/make_example_job.py OUT_DIR --near`: every stone is modelled (64 samples, Blender 4.2).

![A hero oak](examples/sheets/hero_oak_whole.jpg)

The `oak` hero tree from `proclib_hero`, with photographed bark and leaves.

## Selftests

    python3 tools/run_selftests.py

runs every `*_selftest.py` in the package, one process each, and exits 1 on any failure. None
of them uses the network. A test that needs something the host lacks (Blender, Infinigen, GDAL,
netCDF4, a caller's pin table) prints a `SKIP` line and passes. CI runs them on Python 3.11
with the native erosion engine.

## Where things are kept

`paths.py` decides every location, so the library assumes nothing about the repository it is
used from.

- Library data (presets, species, reference-photo lists, fixtures, the interior viewer) sits
  in the package.
- Caller data (pin tables, the caller's own climate fixtures) resolves from the project root:
  `$GROUNDUP_PROJECT_ROOT`, else the git top level of the current directory, else the current
  directory.
- Caches (DEM tiles, Poly Haven and ambientCG downloads, video clips, Commons thumbnails, baked
  plants) go to `$GROUNDUP_CACHE_<NAME>`, else `$GROUNDUP_CACHE/<name>`, else
  `~/.cache/groundup/<name>`.

## Environment variables

| Variable | What it sets |
|---|---|
| `GROUNDUP_PROJECT_ROOT` | the caller's project root |
| `GROUNDUP_CACHE`, `GROUNDUP_CACHE_<NAME>` | the cache root, or one cache (`DEM`, `PROCLIB`, `CLIPS`, `PROCLIB_REFS`, `BEYER2020`, `POLYHAVEN`, `AMBIENTCG`) |
| `GROUNDUP_POLYHAVEN_PINS`, `GROUNDUP_AMBIENTCG_PINS` | the caller's pin tables (default `polyhaven_pins.json` / `ambientcg_pins.json` at the project root) |
| `GROUNDUP_POLYHAVEN_CACHE`, `GROUNDUP_AMBIENTCG_CACHE` | those two caches, by their older names |
| `GROUNDUP_CLIMATE_FIXTURES` | the folder of the caller's Beyer 2020 fixtures (default `climate_fixtures/` at the project root) |
| `GROUNDUP_PROCLIB` | a baked library's `library.json`, which the scene kit's scatter then draws from |
| `GROUNDUP_PROCLIB_SEASON`, `GROUNDUP_PROCLIB_STATE`, `GROUNDUP_PROCLIB_BEARING` | which season, state and wind bearing the scatter takes from it |
| `GROUNDUP_PROCLIB_REFS` | a folder of reference-photo lists to use instead of the library's |
| `GROUNDUP_PROCLIB_LOOK` | the module behind `proclib.py look` (a caller's painted look) |
| `GROUNDUP_SITE_LOOK` | the scene look plugin: a `.py` path, or NAME for `site_look_NAME` on `sys.path` |
| `GROUNDUP_RENDER_CMD` | the caller's scene renderer, which `proclib.py demo` runs |
| `GROUNDUP_MEDIA_VAULT` | a folder holding the caller's `media_vault` module, for `meshes.fetch` |
| `BLENDER`, `SITE_SCENE_ENGINE` | the Blender binary; EEVEE or CYCLES |
| `INFINIGEN_PY`, `INFINIGEN_SRC` | Infinigen's python and checkout |
| `SITE_DEM_CACHE`, `BEYER2020_CACHE`, `PROCLIB_REFS_CACHE` | older per-cache overrides, still read |
| `WHITEBOX_TOOLS`, `GLTF_TRANSFORM` | optional binaries for shadows and glTF compression |

Each `GROUNDUP_*` variable also reads its older `D5A_*` spelling when unset.

## Data and licences

- ETOPO 2022 15 arc-second relief (NOAA NCEI, doi:10.25921/fd45-gt74) is US public domain. The
  fixtures in `src/groundup/data/dem_fixtures/` are NOAA's own responses with their sha256.
- `data/climate_fixtures/beyer2020_bench.json` is read from Beyer, Krapp and Manica 2020,
  Scientific Data 7:236 (doi:10.1038/s41597-020-0552-1), CC BY 4.0, via pastclim's
  repackaging (figshare 19723405).
- `data/fixtures/ambientcg_rock030.json` is a trimmed answer from the ambientCG API (CC0).
- `data/proclib_refs/` lists Wikimedia Commons photos by URL, author and licence. Only that
  metadata ships; the photos are fetched and cached, never committed.
- fastscapelib is GPL-3.0 and Infinigen's `infinigen_gpl` extras are GPL. Neither ships, and
  the plant library never imports the GPL extras. Blender is GPL; the Blender-side modules are
  scripts it runs.
