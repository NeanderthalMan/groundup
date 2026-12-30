# presets: one bake preset per file

`proclib.py` loads every `<key>.py` here into its `PRESETS` dict, keyed by the file name and
sorted by key. `python3 proclib.py bake <key>` bakes one, and
`python3 proclib.py preset <key>` prints it as the code resolves it.

Each file has two parts: a comment block saying what the preset draws and what its numbers rest
on (the species, where it grows, its reference photos, its states), then `PRESET = {...}`. The
dict is plain literals: numbers, strings, lists, nested dicts. The loader runs the file with no
builtins and no imports. It sees two names, `TREE` (Infinigen's TreeFactory path) and
`EVERGREEN` (the gin overrides that pin a tree to summer with no fruit), and nothing else, so
a file that computes anything fails to load. Keys a row leaves out get their defaults in
`proclib.py`, just after the loader (`engine`, `overrides`, `season`, `stone`, `colors`,
`species`, `bush`, `season_colors`, `patch`, `coconut`).

A preset that belongs to a set (the fan palms, the crop tiles, the Nile bank set) carries the
set's comment in each member's file, so every file reads on its own. A retune of the shared
text should edit every member.

Why one file each: when every preset sat in one dict inside `proclib.py`, each new species
added its row at the same place and its peak-memory figure to the same comment line, and
branches conflicted there, as `proclib_species.py`'s `PARAMS` had before `species/` split it.
Now two branches working on two presets never touch the same file.

- New preset: add `<key>.py`. Nothing else needs registering. A scatter kind that should
  draw it still goes in `KINDS` in `proclib.py`.
- Retune a preset: edit its file only. Record a new `peak_gb` measurement in that file's
  comment, not in a shared list.
- Never move a preset back into `proclib.py`. A merge conflict that shows a preset row
  inside a `PRESETS = {` in that module comes from a branch older than the split. Resolve it by
  keeping the module's side and putting the branch's row into `presets/<key>.py` as
  `PRESET = {...}`, dedented, with the comment above it.
- Files starting with `_` are skipped. This README is not a `.py` file, so the loader ignores it.

## Peak memory figures before the split

`peak_gb` is the highest of the Infinigen spike's figure and four whole bakes per preset on
the build host, rounded up; the memory cap is twice the peak (`cap_gb_of`). The figures measured up to
the split, which the shared comment above `PRESETS` used to carry:

- 2026-12-26: pine 3.6, broadleaf 5.4 (a 10.7 M-triangle trunk), fern 3.2, tussock 1.2,
  boulder 1.2, reed 1.1, bush 1.1, grass 1.0, grass_tuft 0.5, rock 0.5.
- spruce 4.8, spruce_black 1.8, spruce_norway 8.5 (4 bakes, 2026-12-26); fir 6.8
  (4 bakes); sagebrush 2.0 (16 bakes, 4 a season); birch_dwarf 2.2,
  willow_dwarf 3.2 (32 bakes); larch 6.1 (16 bakes, 4 a season); oak
  10.6 (24 bakes, 4 a season); fig 6.1, fig_banyan 8.1 (trial bakes, then the
  accept matrix); acacia 3.8, acacia_thorn 2.2 (4 bakes each);
  dipterocarp 8.9 at a quarter build scale (it passed 14 at full size).
- gumbo_limbo 4.3, sea_grape 2.7, buttonwood 7.1 (one seed of four; the rest 2.6-3.4), ceiba
  13.5 (seed 4, the tallest, in Infinigen's generation; the rest 6.2-7.8, and build_scale 0.15
  instead of 0.2 did not lower it), 4 bakes each; fig_sycamore 5.8 (4 bakes; trial
  tunings reached 6.7).

`rock` applies Infinigen's Stone surface (`"stone": True`).
