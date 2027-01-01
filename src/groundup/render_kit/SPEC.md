# Job format

A job is a folder holding `spec.json` and the binary files it names. Every file name in the spec
is relative to the job folder and must resolve inside it.

**Units and frame.** Metres. X is east, Y is north, Z is up. The sea, when there is one, is the
plane z = 0. Points are written `[e, n]` (east, north) or `[e, n, z]`.

Only `meta`, `terrain`, `sun` and `cameras` are required.

## meta

| Key | Meaning |
|---|---|
| `place` | short id; the default for the title and the .blend name |
| `title` | name of the root collection |
| `blend` | .blend file name (default `<place>.blend`) |
| `commit`, `rebuild`, `frame` | provenance strings, written into the scene's text block |
| `notes` | list of extra lines for that text block |
| `readme_text`, `readme_name`, `commit_key` | replace the generated text block with your own, named `readme_name`; the commit goes in the scene property `commit_key` (default `site_commit`) |
| `walls_collection` | name of the walls-and-terraces collection |
| `sea_name` | name of the sea object (default `Sea (z = 0)`) |

## kit

`{"version": N}`. Optional. When present it must equal the script's `KIT_VERSION`, or the run
exits 3 before building anything.

## terrain

A regular grid of `nu × nv` heights.

| Key | Meaning |
|---|---|
| `nu`, `nv` | grid size |
| `u0`, `v0`, `step` | grid origin and spacing in the grid's own (u, v) frame, metres |
| `u_axis_en`, `v_axis_en` | the u and v axes as unit `[e, n]` vectors, so the grid can be rotated |
| `heights` | file of `nu*nv` little-endian float32, u-major (index `i*nv + j`) |
| `zones` | file of `nu*nv` uint8 zone ids: 0 land, 1 under a terrace, 2 shelf or beach, 3 river floor |
| `source` | provenance string tagged on the terrain object |
| `shading` | optional overrides of the land colouring, below |

`shading` keys, all optional: `zones` (four hex colours, one per zone id), `mid` and `top`
(`[start_m, ramp_m]`: where land blends to `scrub`, then to `rock`), `steep` (`[slope, ramp]`
where ground turns to `cliff_rock`), `plot` (`[w, d]` of a field plot in metres), `tones` (hex
colours for field plots), `fields` (`[low_m, high_m]` band where plots appear, or `null` for no
fields), `land_zones` (zone ids the height colouring applies to).

`near` (optional, kit v8) is the same ground refined toward the cameras, written by
`site_ground.refine`. It replaces the grid's mesh; the grid stays in the job, since the land
colouring is read from it. One mesh with no seams: cells split in four toward the camera's path, and
a cell beside a smaller one has that one's corner in its outline.

| Key | Meaning |
|---|---|
| `verts`, `loops`, `sizes` | files: float32 `[e, n, z]` a vertex; int32 vertex indices, face after face; uint8 corners a face (4 to 8) |
| `layers`, `layer_names` | file of uint8 shares, 255 being all, one row a vertex: `soil`, `grass`, `scree`, `rock`, `wet`, `silt`, `wear` (over the rest), and `near`, which fades the ground's materials into the land colouring with distance |
| `materials` | optional `{layer: key}`: paint a layer with a `pbr` or `palette` material instead of the built-in look |
| `params`, `counts`, `moved`, `cameras`, `sha256`, `source` | how it was made: the finest cell and its share of the distance, how many scattered things were moved onto it, and each camera's least height over it |

Two optional keys elsewhere in the spec shape this ground, and only with `near`:

- An economy track with `"worn": true` is trodden into the ground. Its ribbons are not drawn.
- `rivers`: `[{"name", "points": [[e, n, width_m], ...], "speed_ms"?, "source"?, "rows"}]`, points in
  order downstream. `site_ground.refine` cuts the bed and banks and adds `rows`, the water surface,
  `[e, n, z, half_width, metres downstream]`, which never rises. It is empty for a river more than
  700 m from every camera. Ripples run downstream at `speed_ms`, or at a speed set by the fall. The
  water is the palette's `river`.

Relief down to the finest cell (0.1 m by default) is in the mesh. Finer grain, a few centimetres
high at most, is bump shading. With `near` a camera sees from 5 cm; without it, from 1 m.

## grass, wind

Added in kit v8. Ground cover by the clump near the cameras, written by `site_grass.sow` after
`site_ground.refine`. The script instances the clumps and never realises them.

| Key | Meaning |
|---|---|
| `rows`, `count`, `stride` 8 | file of float32 `[e, n, z, yaw, width, height, variant, phase]`; yaw is a small turn either side of downwind |
| `variants` | `[{"kind", "h", "verts": [first, count], "tris": [first, count]}]`, slices of the three files below |
| `verts`, `tris`, `mats`, `materials` | files: float32 points of each clump upright, int32 corners, uint8 index into `materials` for each triangle |
| `colors` | `{kind: [[r, g, b], ...]}`, linear, one for each of `materials` |
| `params`, `sha256`, `source` | how it was made. Cover is full to `full_m` from the camera's path, thinner with wider blades beyond, and gone at `reach_m` |

`wind` is `{"from_deg", "speed_ms", "gust", "seed"}`: the compass bearing it blows from, its mean
speed (0 to 60 m/s), how gusty it is (0 to 1) and which gusts. Without it the grass stands still.
Each clump is built in 12 poses, upright to fully bent. At every frame it takes the pose the wind
there calls for. The gusts are six waves travelling downwind (`wind_waves` and `wind_at` in the
script's render rules), so anything else that should bend can read the same wind.

`result.json` reports `grass`: `{"instances", "triangles_drawn", "reach_m"}`.

## palette, metallic

`palette`: `{"name": ["#rrggbb", roughness]}`, added to or replacing the built-in materials.
`metallic`: `{"name": 0..1}`. Materials are referenced by name everywhere below. The built-in
names are listed at the top of `site_scene_blender.py`. `water` is the sea's material.

`stone` (optional): `{"name": {"scale": 1.6, "vary": 0.22, "joint": ..., "mortar": ..., "bump": ...}}`.
A material named here is drawn as coursed stone instead of a flat colour: Voronoi cells on world
position give each stone its own shade of the palette colour (`vary` either way), darker joints
run between them (`joint` is their width in metres, `mortar` their shade from 0, black, to 1, the stone's own), and `bump` sets how deep
the joints read. `scale` is cells per metre. A name not in `stone` stays flat.

## walls, lines

Swept solids. Each is `{"rows": ROWS, "material": ...,
"props": {"name": ..., ...}}`, where ROWS is a list of `[le, ln, re, rn, z_top, z_bottom]`. A row is a cross-section: the left and right edges in plan and the
top and bottom heights. A line with `"props": {"generated": true}` goes in the fill collection,
and a line with material `water` gets the sea's material.

## masonry, paving, gates, towers

Stonework near the camera, added in kit v8. A wall or a line is a smooth strip; these keys ask for
stones to be laid on it. `python3 site_masonry.py JOB` lays them and adds `stonework` to the spec,
and `render_kit/make_example_job.py OUT_DIR --near` makes a job that uses them all. A job that asks
for stonework and has not been laid exits 2. An unknown key or choice is refused.

Stones are made within 60 m of a perspective camera's path and get finer toward it, to 2 cm cells.
If they come to more than 2.5 million faces, all of them are made coarser and `coarsened` says by
how much. `lay(job_dir, spec, reach_m=, finest_m=, ratio=, max_faces=, seed=)` changes those
numbers. Gates and towers are built at any distance, without stones beyond the reach. Lengths are in
metres.

**`walls[i].masonry`** (`true` for the defaults). The wall's `rows` are not changed, so leave a gap
between two walls where a gate stands.

| Key | Default | Meaning |
|---|---|---|
| `kind` | `"coursed"` | level courses, or `"rubble"`: uneven stones, some in pairs |
| `course_m` | 0.34 | height of a course |
| `depth_m` | 0.05 | how far a stone stands out from its joints |
| `sides` | `["left", "right"]` | which faces to lay, by the rows' left and right |
| `coping` | true | slabs along the top |
| `crenels` | null | a parapet: `{"side": "left", "merlon_m": 1.3, "gap_m": 0.8, "height_m": 0.9, "parapet_m": 0.9, "thick_m": 0.5}` |

**`lines[i].paving`** (`true` for the defaults)

| Key | Default | Meaning |
|---|---|---|
| `kind` | `"cobble"` | or `"flagstone"`, or `"earth"`: trodden ground with two wheel ruts |
| `size_m` | 0.17, 0.75 | size of a cobble, a flagstone |
| `kerb` | true | kerbstones along both edges, inside the line's width |
| `drain` | `"centre"` | a laid channel, the street falling toward it; `"sides"`, or null for none |
| `material`, `kerb_material` | the line's | materials |

**`gates`** is a list of gatehouses:

| Key | Default | Meaning |
|---|---|---|
| `name`, `at`, `base` | required | `at` is its centre `[e, n]`; `base` the height of the passage floor |
| `axis` | `[1, 0]` | direction of its width, along the wall. Its front is to the right of that |
| `w`, `d`, `h` | 10, 6, 7.5 | width, depth and height to the foot of the parapet |
| `foot_m` | 1.5 | how far it goes down past `base`, for ground that falls away |
| `opening_w`, `opening_h` | 3.6, 4.4 | the passage, to the underside of its head |
| `head`, `rise_m` | `"arch"`, null | an arch and how far it rises (half the opening's width), or `"lintel"` |
| `leaves`, `open_deg` | true, 78 | two planked leaves, as high as the arch's springing, and how far they stand open |
| `crenels` | true | a parapet front and back |
| `kind`, `course_m`, `depth_m` | | as for a wall |
| `material`, `leaf_material`, `iron_material` | `grey_block`, `timber`, `slag` | materials |

**`towers`** is a list:

| Key | Default | Meaning |
|---|---|---|
| `name`, `at`, `base` | required | as for a gate; `base` is its foot |
| `shape` | `"round"` | `r` 4; or `"square"`, `w` 8, `d` 8 and `axis` |
| `h` | 10 | height to the foot of the parapet or roof |
| `strings` | one near the top | heights above `base` of the string courses |
| `loops` | none | arrow loops, `[{"az_deg": 0, "z": 3, "w": 0.14, "h": 1.1}]`: compass bearing, sill height, size |
| `top`, `roof_h` | `"crenels"` | or `"cone"`, a shingled roof `roof_h` high (a pyramid on a square tower), or `"flat"` |
| `kind`, `course_m`, `depth_m` | | as for a wall |
| `material`, `roof_material` | `grey_block`, `shingle` | materials |

`stonework` is what the baker writes: `verts` (float32 x y z), `loops` (int32, counted from a part's
first vertex), `sizes` (uint8, corners of each face), `slots` (uint8, a face's index in `materials`)
and `tones` (uint8 per vertex, 128 leaves the material's colour as it is). `parts` is
`[{"name", "materials", "props", "stones", "verts", "loops", "faces"}]`, the last three each
`[first, count]`. Stones are open at the back, where they sit in the wall. Each material's colour
is multiplied by the tone; its `stone` pattern is not used here.

## terraces

A level band with a riser, for stepped ground.

| Key | Meaning |
|---|---|
| `rows` | a list of `[outer_e, outer_n, inner_e, inner_n]` along the terrace |
| `level`, `foot` | top height and riser foot height |
| `closed` | true for a full ring (no end caps) |
| `parapet` | sweep rows for the wall on its edge; a metal cap is added on top |
| `repair` | 0..1, how far the riser's banded stone is mixed toward grey repair block |
| `band_lo`, `band_hi` | heights the riser's colour banding runs between |
| `drowned` | true: kelp-dark, no banding; `dry_wall` lists sweep rows for its dry stretches |
| `props` | `{"name": ...}` and anything else to tag |

## fill

Many simple buildings in one mesh per class.

| Key | Meaning |
|---|---|
| `rows` | file of float32 rows, `stride` 8: `e n z0 h w d ax ay` (centre, base height, height, width along the axis, depth, unit axis) |
| `classes_file` | file of one uint8 class index per row |
| `classes` | `[{"name": ..., "shape": ..., "material": ..., "material2"?: ..., "params"?: {...}}]` |
| `count` | number of rows (0 skips the fill) |
| `source` | provenance string |

A class's `shape` is one of the archetypes below; an unknown shape exits 2. Every archetype is
fitted to its row: `w` along the axis, `d` across it, `h` from `z0` up to its highest point.
`material2` (default: `material`) colours the faces listed for it. `params` are optional, and
the defaults are given. A length "in m" stays the same whatever the row's size, and a share
scales with it.

| Shape | What it is | `material2` | `params` |
|---|---|---|---|
| `box` | a block, open underneath | the top | none |
| `pyramid` | a square pyramid | none | none |
| `pitched` | walls up to the eave, a gable roof whose ridge runs along `w` | the roof | `eave` 0.6 (the walls' share of `h`) |
| `hipped` | walls up to the eave, a hip roof | the roof | `eave` 0.6; `ridge` 0.4 (the ridge's share of `w`) |
| `parapet` | a flat roof sunk behind a parapet; the parapet's top is `h` | the roof | `thick` 0.4 m (wall); `parapet` 0.9 m (its height above the roof) |
| `courtyard` | four ranges round an open court, flat roofs | the roofs | `wing` in m (one number, or `[along w, along d]`), or `court` `[0.5, 0.5]` (the court's share of `w` and `d`) |
| `stepped` | tiers of equal height, each inset on every side | the treads and top | `steps` 3; `inset` 0.12 (share of `w` and `d` per tier and side); `front_only` false (step back from the front, the −`d` side, only) |
| `roundhouse` | a round wall (an ellipse when `w` ≠ `d`) under a conical roof that overhangs it | the roof | `seg` 12 (sides); `eave` 0.45; `overhang` 0.6 m |
| `leanto` | a shed roof, low at the front (−`d`) and high at the back | the roof | `low` 0.55 (the front wall's share of `h`) |
| `awning` | a canopy on four corner posts, sloping up to the back | the canopy | `low` 0.75; `thick` 0.12 m; `post` 0.18 m; `inset` 0.15 m |
| `dock` | a deck on two rows of piles: `z0` is the piles' foot, `h` the deck's top | the piles | `piles` 6 (per row); `deck` 0.5 m; `pile` 0.35 m; `inset` 0.3 m |
| `bridge` | a stone arch over `w`: closed abutments at each end, a segmental arch between, the deck at `h` | the parapets | `rise` 0.62 (the crown's share of `h`); `par` 0.3 (parapet height, share of `h`); `pt` 0.09 (parapet thickness, share of `d`); `abut` 0.16 (each abutment's share of `w`); `seg` 10 |

Buildings are open underneath, so set `z0` a little below the ground on a slope. The awning and
the dock are closed solids, and so is the bridge apart from its foot. The prototype `puff`
(a squat rounded ball, `seg` 10) is for smoke and steam: a plume is several, growing and drifting.

## scatter

Small things that are all alike: trees and scrub, reed beds, hulls, and yard clutter. The fill
bakes every building into one mesh per class. A scatter kind instead builds one prototype and
instances it onto its points with Geometry Nodes, so a hundred thousand trees cost the .blend a
hundred thousand points, not a hundred thousand meshes. Added in kit v3.

| Key | Meaning |
|---|---|
| `rows` | file of float32 rows, `stride` 8: `e n z w d h yaw roll` (where it stands, its length along its heading, its width, its height, the heading in radians anticlockwise from east, and a heel about its own length) |
| `kinds_file` | file of one uint8 kind index per row |
| `kinds` | `[{"name", "layer", "shape", "material", "material2"?, "params"?, "library"?}]` |
| `layers` | `{"trees": true, "reeds": true, "hulls": true, "clutter": true}`: a layer set to `false` is not built |
| `count` | number of rows (0 skips the scatter) |
| `source`, `band` | provenance strings, tagged on each scatter object |

A kind's `shape` is any shape in the fill table above or one of the prototypes below; an unknown
shape exits 2. A prototype is built once at 1 × 1 × 1 and each point scales it to its own `w`,
`d` and `h`, so a prototype's `params` are shares only. Each layer is its own collection in the
.blend and the prototypes are kept hidden in another. Every prototype is a closed solid.

A kind may carry `library`: `{"preset", "files", "source"}`, where `files` are `.glb` models
inside the job folder (`proclib/…`), baked by `proclib.py` and attached by
`site_scene_kit.proclib_attach` when `$GROUNDUP_PROCLIB` names a library. The kind's points then
instance those models instead of its `shape`, cycling through them by point index. Each model
is scaled into the same 1 × 1 × 1 box standing on its origin, so `w`, `d` and `h` size it as
they size an archetype. Faces in the model's `d5a_slot1` material take `material2` (the
foliage), all others `material`. Optional: a spec without it renders as before, and an older
render half ignores it and draws the archetype.

| Shape | What it is | `material2` | `params` |
|---|---|---|---|
| `conifer` | a trunk under stacked cones | the foliage | `tiers` 3; `crown` 0.15 (where the lowest tier starts, as a share of `h`); `taper` 0.22 (how much narrower each tier is); `trunk` 0.16; `seg` 8 |
| `broadleaf` | a trunk under a rounded crown | the crown | `crown` 0.35; `flat` false (a wide low dome instead); `trunk` 0.14; `seg` 9 |
| `palm` | a slim trunk and drooping fronds | the fronds | `fronds` 7 |
| `shrub` | a low rounded bush | all of it | `seg` 8 |
| `reeds` | a clump of thin stalks | none | `blades` 9 |
| `hull` | a decked hull with a little sheer, its length along `w` | the deck | `mast` false (a mast amidships to `h`, the hull then `hull` 0.24 of `h`); `sheer` 0.2; `open` false (an open boat: a gunwale band over a sunk floor, no deck) |
| `rack` | a drying rack: four posts, two rails, hides hanging between | the hides | none |
| `stone_stack` | three courses of stacked stone | none | none |
| `fire_pit` | a ring of hearth stones round a bed of ash | the ash | `ring` 0.3; `seg` 10 |

### street props and premade meshes

Added in kit v8, all on the `clutter` layer. New prototypes, each scaled by its row like the others:

| Shape | What it is | `material2` | `params` |
|---|---|---|---|
| `anvil` | an anvil on a stump, its horn along `w` | the anvil | none |
| `bellows` | a forge bellows on a frame, its nozzle along `w` | the hide | `pleats` 4 |
| `trough` | a hewn trough on two blocks | what it holds | `full` 0.85 |
| `barrel` | a staved barrel | the hoops | `seg` 14 |
| `basket` | a woven basket, heaped | what is in it | `seg` 12 |
| `pot` | a thrown pot | its dark mouth | `seg` 14 |
| `bench` | a plank on two trestles | none | none |
| `hanging_cloth` | cloths on a line between two posts | the cloth | `n` 3 |
| `heap` | a heap of lumps: charcoal, ore, slag | the lumps | `lumps` 60, `size` 1, `seed` 1 |

A kind can be a premade mesh. `ScatterOut.mesh_kind` takes a `.glb` or `.obj` through the licence
gate in `meshes.py` and copies it into `meshes/`. Its `library` then has `paint: "own"`, which keeps
the mesh's own materials (without it a library model takes the kind's), and its `sha256`,
`licence`, `credit` and `page`.

### hero trees

Added in kit v8. A kind may carry `hero`, written by `site_scene_kit.hero_attach` from trees baked
with `proclib_hero.py`. Nearer than `near_m` to the camera the hero is drawn. Farther off the kind is
drawn as it would be without one. Each hero is scaled by the row's height and keeps its own
proportions.

| `hero` key | Meaning |
|---|---|
| `files` | `[{"file", "height_m", "sha256"}]`, one `.glb` a seed, its materials `hero_bark` and `hero_leaf` |
| `near_m` | the distance, 40 by default |
| `bark`, `leaf` | each texture's `id`, `licence`, `page`, `credit` and `maps`, `{role: {"file", "sha256"}}` |
| `preset`, `triangles`, `source` | what was baked, and how many triangles each file has |

## economy

What a place's trades leave on the ground: worked land, tracks, work yards, people, beasts and
smoke. Added in kit v5. Every part is optional.

| Key | Meaning |
|---|---|
| `ground` | `[{"ring", "tones", "pattern", "mix", "axis"?, "strip_m"?, "band_m"?, "plot_m"?}]`: zones painted over the terrain's colouring, no new mesh. `ring` is `[[e, n], ...]`; `pattern` is `plain`, `plots` (a tone per `plot_m` square), `strips` (a tone per `strip_m` band across `axis`, a unit `[e, n]`) or `bands` (a tone per `band_m` of height); `mix` is how much of the zone's tone covers the land colour |
| `tracks` | `[{"name", "mode", "ribbons": [{"material", "rows"}]}]`: each ribbon is a swept strip, `rows` as for `walls` (`[le, ln, re, rn, ztop, zbot]`), and the material `water` uses the sea's material |
| `instances` | as `scatter` (`rows`, `kinds_file`, `stride` 8, `count`, `kinds`), and each kind also carries `show_m`: it is drawn only within that many metres of the camera that is rendering |
| `layers` | `{"production": true, "port": true, "life": true, "wear": true, ...}`: a kind on a layer set to `false` is not built |
| `source`, `manifest`, `results`, `problems` | provenance, tagged on each object or ignored by the script |

The distance cut is made per camera: each instanced kind's Geometry Nodes group takes an `Eye`
input, which the script sets to each camera's position before it renders that camera (and to
the first camera's in the saved .blend). A material listed in the top-level `alpha` map
(`{"smoke": 0.35}` by default) is see-through.

The work-yard prototypes, built and instanced exactly like the scatter prototypes:

| Shape | What it is | `material2` | `params` |
|---|---|---|---|
| `fence_run` | one fence panel along `w`: posts and two rails; a long fence is a row of panels | the rails | `posts` 2; `post` 0.04 |
| `cargo_stack` | stacked goods | the top course of bales | `kind` bale, jar, ingot or basket; `nx` 3, `ny` 2 for jars and baskets |
| `log_pile` | logs along `w`, stacked three, two, one | none | none |
| `sledge` | two runners, a deck and a lashed load | the load | none |
| `mound` | a heap: spoil, slag, a charcoal clamp, a midden | none | `seg` 10 |
| `kiln` | a round body narrowing to an open flue: a kiln or a furnace | none | `seg` 12 |
| `slipway` | a ramp rising along `w` from `low` of `h` | the top | `low` 0.1 |
| `figure` | a standing person | the head | none |
| `smoke` | a column widening as it rises | none | `seg` 10 |
| `post` | a bollard, stump or marker post | none | `seg` 8 |
| `sheerlegs` | two legs splayed along `w`, meeting at the top | none | none |
| `beast` | a four-legged animal facing `+w` | a pack load | `pack` false |
| `cart` | a two-wheeled cart facing `+w` | the load | none |
| `scaffold` | corner poles, ledgers and plank decks | the decks | `levels` 3 |

## hero

One landmark built from parts (`temple` is accepted as an older name for this key).
`{"collection": ..., "props": {...}, "parts": [...]}`. Each part has `name`, `material`,
optional `props` and `kind`:

- `box`: `at [e, n]`, `axis [ax, ay]`, `w`, `d`, `z0`, `h`
- `pyramid`: the same keys; a square pyramid on that footprint
- `lathe`: `at`, `seg` (sides), `z0`, `profile`, a list of `[radius, z]` from bottom to top; a radius
  of 0 closes to a point; `cap_top` closes the top

## polys, points

`polys`: footprints extruded upward. `{"ring": RING, "base": z, "height": h,
"material": ..., "props": {"name": ..., "generated"?: true}}`, where RING is a list of `[e, n]` corners.

`points`: single primitives. `{"at": [e, n], "base": z, "shape": "cyl", "dims": [radius, h]}`
or `"shape": "box"` with `"dims": [w, d, h]` and `"rot_deg"`, plus `material` and `props`.

## sun, world

`sun`: `azimuth_deg` (clockwise from north), `elevation_deg`, optional `energy` and `color`. It may
carry `keys` and `interp` as a camera does, each key setting any of `azimuth_deg`, `elevation_deg`
and `energy`. Azimuth is read as a plain number, so a sun that crosses north goes past 360.
`world`: optional background `color` and `strength`, or an `hdri`, or a `sky`.

`world.sky` is Blender's physical sky, and it follows the sun's direction, keys included. Every
field is optional and `{}` is a clear day: `air`, `aerosol` (haze and dust) and `ozone`, each 1 for
a clear day and up to 10; `altitude_m`; `strength`, which defaults to the value that matches a sun
lamp of energy 7. The sun is still the lamp: the sky draws no disc.

A builder can name a time instead of a direction: `"sun": {"date": "06-21", "hour": 9.5}`, in local
solar time. `site_scene_kit.resolve_sun(spec, ctx)` turns that into the numbers above from the site
context's latitude and orbit, adds the energy and colour a clear sky leaves the sun and a
`world.sky`, and records where they came from in `sun.derived`. A job that still has only a date
when it reaches Blender is refused (exit 2). A sun with its own azimuth and elevation is left alone.

## volumes, fires

Smoke, haze and firelight. Added in kit v8.

`volumes` is a list of `{"name", "kind", ...}`. `python3 site_volumes.py JOB_DIR` bakes each one to
OpenVDB in `volumes/` and writes its `file` (with `####` for the frame number when it moves) and
`sha256` into the spec. A job whose volumes are not baked is refused (exit 2). Smoke moves only when
the job has `render.frames`; each frame is a function of its time, so a part of a shot matches the
whole.

| `plume` key | Meaning |
|---|---|
| `at` | `[e, n, z]`, where the smoke leaves the vent (required) |
| `radius_m` 0.6, `spread` 0.18 | its radius there, and how much it gains per metre travelled |
| `height_m` 40, `rise_ms` 2.5 | the height it levels off at, and its speed leaving the vent |
| `wind_ms` `[1.5, 0]` | the wind it drifts with, `[e, n]` |
| `density` 1.2 | extinction at the vent, 1/m; it thins as the plume widens |
| `turbulence` 0.7 | 0 (smooth) up to 1: how far the edges break up |
| `voxel_m` | grid cell, default a third of `radius_m` |

| `haze` key | Meaning |
|---|---|
| `bounds` | `[e0, n0, e1, n1]` (required) |
| `base` 0, `falloff_m` 60 | the height it lies at, and the height over which it thins to 1/e |
| `visibility_m` 8000 | how far one sees through it at the base |
| `patchy` 0.35 | 0 (even) up to 1 |

Both take `color` (what the smoke scatters), `seed` and `source`.

`fires` is a list of `{"name", "at", "lumens", ...}`: a lamp at a temperature, in the same units as
the sun, where energy 7 is a 100,000 lux noon. A candle is about 12 lumens, an oil lamp 20 to 50, a
hearth a few thousand, a large forge fire tens of thousands, so a fire barely shows by day and needs
`render.exposure` raised by night, as it would in a camera.

| `fires` key | Meaning |
|---|---|
| `temperature_k` 1900 | the light's colour; charcoal about 1500, tallow and oil 1900 |
| `size_m` 0.3 | the flame's width: a wider one throws softer shadows |
| `flicker` 0.25, `seed` 1 | how far it wavers over the frames, 0 up to 1 |
| `ember_m` 0 | the width of a heap of glowing coals drawn under the lamp; 0 draws none |

## cameras

`[{"name": ..., "eye": [e, n, z], "target": [e, n, z], "lens": mm}]`, or `ortho_scale` in place
of `lens` for a straight-down orthographic plan. `hide` lists object-name prefixes left out of
that camera's render only, for a cutaway.

A camera moves when it has `keys` and the job has `render.frames`. Added in kit v7.

```json
{"name": "dolly", "eye": [0, -40, 1.7], "target": [0, 0, 3], "lens": 35, "interp": "smooth",
 "keys": [{"frame": 1}, {"frame": 72, "eye": [12, -30, 1.7]}, {"frame": 120, "lens": 50}]}
```

| Key | Meaning |
|---|---|
| `keys` | `[{"frame", "eye"?, "target"?, "lens"?}]` in rising frame order (`ortho_scale` instead of `lens` for a plan). What a key leaves out is the camera's own value, not the previous key's |
| `interp` | `smooth` (default: a curve through every key, at rest at both ends), `linear`, or `hold` (a cut at each key) |

Before the first key and after the last, the camera stands still. Without `render.frames`, a keyed
camera renders one still from its first key. For a moving camera the economy's `show_m` and the
banks' distances are measured from the middle of its path and widened by the path's radius, so
nothing appears or changes detail during a shot. A long move therefore draws more than a still.

## render, sea

`render`: `engine` (`EEVEE` or `CYCLES`), `samples`, `resolution` `[w, h]`, `stamp` (burn the
camera name into the image), `contact_sheet` (all renders on one page). Command-line options
override these.

Added in kit v7, all optional:

| Key | Meaning |
|---|---|
| `output` | the file format, below; without it, 8-bit PNG |
| `frames` | `[first, last]`, both included: every camera, keyed or not, renders each frame. `--frames a-b` renders part of the range, with the same bytes as the whole |
| `exposure` | stops added to the PNG's view, default 0. An EXR keeps the scene's own light. Added in kit v8 |
| `fps` | default 24; 23.976 and the like are kept exactly |
| `motion_blur` | `true`, or `{"shutter": 0.5}`: how much of a frame the shutter is open, above 0 and at most 1, centred on the frame |

`output` is `{"format": "PNG"}` or a multilayer EXR, which needs the `CYCLES` engine:

| Key | Meaning |
|---|---|
| `format` | `EXR` (the default once the block is there) or `PNG` |
| `depth` | `half` (default) or `float`, for the colour passes. Depth, normal, position and Cryptomatte are always full float |
| `codec` | `ZIP` (default), `ZIPS`, `PIZ`, `DWAA`, `DWAB` (the last two lose detail), `RLE` or `NONE` |
| `colorspace` | `ACEScg` (default) or `Linear Rec.709` |
| `passes` | any of `depth`, `normal`, `position`, `uv`, `vector`, `mist`, `diffuse`, `glossy`, `transmission`, `volume`, `emission`, `environment`, `ao`. Default: `depth`, `normal`, `position`, `diffuse`, `glossy`, `emission`, `mist`. `diffuse`, `glossy` and `transmission` each give direct, indirect and colour; `volume` gives direct and indirect. `vector` can't be combined with `motion_blur` |
| `cryptomatte` | any of `object`, `material`, `asset`; default all three, `[]` for none |
| `preview` | `true` also writes each image as a PNG through the view transform. `contact_sheet` turns it on. `stamp` is ignored with an EXR, so neither file has the camera name burned in |

Blender names the passes, and the names differ by version (`DiffCol` in 4.2, `Diffuse Color` in
5.x). On Blender 5.x an ACEScg job is also lit in ACEScg. Blender 4.2's working space is fixed at
linear Rec.709, so there the light is computed in Rec.709 and the file converted to ACEScg as it is
written; `output.working_space` in `result.json` says which happened. The asset Cryptomatte groups
by parent object, and the kit parents nothing, so today it names the same things as the object one.
A fill class or scatter kind is one object, so its houses or trees share one matte.
: `false` for an inland place, with no sea plane. Default true.

## guides

`{"file": "guides.json", "sha256", "counts", "source"}`: where the site's animals range, walk and
drink, written by `ecosystem_fauna.write_guides`. Nothing renders them. The USD export writes them
under `/World/Guides` with purpose `guide`, for whoever animates the animals.

## overrides

The art-direction notes a build applied, in order: `[{"name", "quantity", "mode", "value", "by",
"why", "file", "file_sha256", "changed"}]`, from `site_overrides.py`, whose docstring is the format
of the files themselves. It is a record: the changes are already in the job's grids and rows, and
Blender does not read it. An empty `changed` means nothing in that build used the note.

## Outputs

In `--out` (or the job folder): the .blend, `render_<camera>.png` per camera (camera names
reduced to letters, digits, `.`, `_` and `-`), or `.exr` when `render.output` asks for it, with the
frame number before the extension in a frame range (`render_dolly.0001.exr`), `contact_sheet.png` when asked for, and
`result.json`, written last.
