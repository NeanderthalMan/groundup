# What a groundup scene contains

This is for someone receiving a scene built with groundup who will work on it in other tools. It
covers the files, the USD stage, units and colour, the rendered images, how to check that nothing
changed on the way, and where the sources and licences are.

groundup makes the environment: ground, water, plants, buildings, sky, smoke and light. It does not
make characters, animation or edits.

## What arrives

| Item | Where | Made by |
|---|---|---|
| The job | a folder with `spec.json` and the binary files it names | the site's own build script, through `site_scene_kit` |
| The USD stage | `<job>/usd/scene.usdc`, and `models/` beside it | `python3 site_scene_usd.py <job>` |
| Rendered frames | `render_<camera>.<frame>.exr` or `.png`, and `result.json` | `blender -b -P site_scene_blender.py -- <job> --out <dir>` |
| The Blender scene | `<place>.blend` beside the frames | the same command |
| Sources and licences | printed, or as JSON | `python3 site_credits.py <job>` |

The job is the original. The stage, the frames and the .blend can all be rebuilt from it. Its format
is in [SPEC.md](../src/groundup/render_kit/SPEC.md), key by key.

## Layers

Each layer reads what the ones before it wrote.

| Layer | What it adds to the scene |
|---|---|
| Ground | measured terrain (ETOPO 2022, Copernicus GLO-30) or a synthetic surface |
| Erosion | valleys, gullies, scree, silt and bare rock, as height and masks |
| Ecosystem | plant communities, tree cover, forage and wet ground, as masks, and where animals range |
| Scene | buildings, walls, trees, tracks, people, cameras and the sun |
| Near ground | the terrain refined to centimetres around the cameras' paths, with worn paths and rivers |
| Ground cover | grass, sedge and herbs near the cameras, and the wind |
| Air | smoke, haze and fires |
| Overrides | a person's changes to any of the masks, each with a name and a reason |

Detail finer than the source terrain is generated. ETOPO 2022 is about 450 m a cell and GLO-30 about
30 m, so gullies, footpaths and boulders are plausible, not surveyed. Entries whose `source` starts
with `GENERATED` say so.

## Units and frame

- Metres. Z is up, +X is east, +Y is north. Both the job and the stage use this frame.
- `meta.frame` in `spec.json` says where the origin is. Positions are float32.
- The sea, where there is one, is at z = 0.
- Azimuths are compass bearings: degrees clockwise from north. The wind's `from_deg` is the bearing
  it blows from.
- Frame numbers are the same in the job, the stage and the image names. `render.fps` sets the rate.
  It is 24 unless the job says otherwise.

## The USD stage

The default prim is `/World`. Metres per unit is 1 and the up axis is Z. A scope is written only when
the job has something for it.

| Prim | Contents |
|---|---|
| `/World/Ground` | `Terrain`, the sea, and one mesh per river. `Terrain` carries `displayColor` and `zone`. When the near ground was built it also carries `ground_soil`, `ground_grass`, `ground_scree`, `ground_rock`, `ground_wet`, `ground_silt`, `ground_wear` and `ground_near`, each a share from 0 to 1 at every vertex |
| `/World/Walls` | walls, terraces and parapets |
| `/World/Stonework` | the stones laid on walls, gates, towers and streets near the camera, a mesh for each, with `stone_tone` (a share of the material's colour) per vertex |
| `/World/Features` | lines, footprints, points and the parts of the main building |
| `/World/Fill` | one mesh per class of ordinary building |
| `/World/Scatter` | a PointInstancer per layer: trees, reeds, hulls, clutter |
| `/World/Economy` | track ribbons, and a PointInstancer per layer of work yards, people and beasts |
| `/World/Banks` | a PointInstancer of river-bank tangles |
| `/World/GroundCover` | a PointInstancer of grass, sedge and herb clumps |
| `/World/Air` | smoke and haze as Volumes over `.vdb` files, and fires as SphereLights |
| `/World/Guides` | where animals walk, range and drink, with purpose `guide` so nothing renders them |
| `/World/Cameras` | a Camera for each one in the job, time-sampled when it moves |
| `/World/Lights` | `Sun`, a DistantLight, and `Sky`, a DomeLight |
| `/World/Materials` | UsdPreviewSurface materials |

Library plants are referenced from `models/` and have up to three variant sets: `lod` (`full` and
`massing`, or `hero`, `mid` and `far` for a bank), `season` and `state`.

### What the stage leaves out

- **Shading.** Materials carry a flat colour and a roughness. Coursed stone, box-projected textures
  and the near ground's patterns are Blender shader graphs. A material that had one says so in its
  custom data. The `ground_*` shares are there to rebuild the ground's look.
- **Distance cuts.** An instancer holds every point. The distances Blender cuts at are recorded as
  `show_m`, `near_m` and `mid_m`.
- **Gusts.** Grass leans as the mean wind has it and does not move. The wind's settings are in the
  custom data of `/World/GroundCover`.
- **Hero trees.** The detailed trees drawn near the camera are `.glb` files in the job's
  `proclib/hero/`, with their textures. The stage has the ordinary tree at every point, and lists the
  kinds and distances under `heroes` in the layer's custom data.
- **The physical sky.** The dome is one even colour, the clear sky's average. Replace it with your
  own sky and keep the sun.

For the gusts, hero trees and sky, the prim's custom data has a `not_carried` entry that says the same.

## Images and colour

A film job writes one multilayer EXR per camera per frame. It holds the picture, the render passes
the job asked for, and Cryptomatte by object, material and asset.

- The colour passes are ACEScg unless `render.output.colorspace` says `Linear Rec.709`.
- On Blender 4.2 the light is computed in linear Rec.709 and converted to ACEScg when the file is
  written. On 5.x it is computed in ACEScg. `output.working_space` in `result.json` says which.
- Depth, normal, position and Cryptomatte are 32-bit float. The colour passes are 16-bit unless the
  job asks for `float`.
- An EXR holds the scene's light as it is. `render.exposure` changes only the PNG.
- A whole class of building or kind of tree is one object, so its members share one matte.
- Colours in `spec.json` written as `#rrggbb` are sRGB. Colours written as lists are linear Rec.709.

## Checking that nothing changed

The same inputs and seeds write the same bytes.

- Rebuild the job with the command in `meta.rebuild`, at the commit in `meta.commit`, and compare
  `spec.json`. It should match byte for byte.
- `terrain.near`, `grass` and `guides` list the sha256 of their files. Downloaded skies, textures
  and meshes are pinned by sha256, and a file that does not match its pin is refused.
- `overrides` lists each change a person made, with its reason, its file's sha256 and how much it
  changed.

Rendered pixels are not part of this. They can differ between Blender versions and between
processors. The numbers behind the terrain can also differ in their last digits on another
processor or numpy version, so compare hashes on the same setup.

## Sources and licences

    python3 src/groundup/site_credits.py <job>

It prints two lists. THIRD PARTY is everything somebody else made, with its licence, credit line,
web page and files. MADE HERE is what groundup generated, with the source string that says how.
`--json` gives the same as data, and `--credits` only the lines for a credits page.

It exits 1 if a third-party entry has no licence, or if a file the job names has no stated origin.

The same strings are in three places:

- `spec.json`, on the entry that uses the asset. `meta.credits` holds the credit lines already
  gathered during the build.
- The `.json` beside a library plant's `.glb`, which is its bake record.
- The stage, in each prim's custom data under `groundup`, and in the layer's custom data for the job
  as a whole.

groundup itself is MIT. Its output carries no licence of its own: what applies is the licences in
the THIRD PARTY list and whatever the scene's owner decides for the rest.
