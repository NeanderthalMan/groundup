#!/usr/bin/env python3
"""proclib: a baked library of procedural models (plants, rocks) that the site-kit scatter instances.

    python3 proclib.py presets [--json]
    python3 proclib.py bake PRESET [PRESET ...] [--n 4] [--seed 1] [--season summer]
            [--budget TRIS] [--jobs auto|N] [--mem-cap GB] [--lib DIR] [--force] [--keep-work]
            [--simplifier blender|meshopt] [--dry-run] [--json]
    python3 proclib.py index [--lib DIR]      # rebuild library.json from the sidecars
    python3 proclib.py show [--lib DIR] [--json]
    python3 proclib.py demo PLACE [--season S] [--lib DIR] [--render-cmd CMD] [-- render args ...]
    python3 proclib.py sheet KEY [--refs FILE] [--lib DIR] [--out PNG] [--samples N]

``sheet`` renders a preset key's baked variants side-on at one scale in Blender (Cycles CPU,
proclib_sheet_blender.py), with a 1.7 m figure and the ground line, and sets them
above the reference photos the preset was tuned against, each captioned with what it shows,
author, licence and its page. The photos are listed in <refs dir>/<preset>.json, the refs dir
being $GROUNDUP_PROCLIB_REFS or the library's data/proclib_refs/ (every key required, so a photo cannot go uncited) and cached in <lib>/_refs/. The sheet lands in
<lib>/_sheets/<key>.png unless ``--out`` says otherwise.

Each preset is its own file, presets/<key>.py (``PRESET = {...}``; the
directory's README says how to add or retune one). A preset may carry ``colors``: wood, foliage and optionally ``upper`` with ``upper_from``, the
bark above that share of the height (the Scots pine's orange upper trunk). The engine moves those
faces to a third material, ``d5a_slot0_upper``, which the site kit still reads as slot 0, and
``twigs`` colours bare twig cards (a winter birch's dark fine twigs) in ``d5a_slot0_twig``. The
colours are what a .glb viewer and the sheet show; a scene paints with the kind's own materials.
``"twig_cards": "foliage"`` puts every carded twig source in slot 1 even when its material says
bark: an evergreen crown's twigs sit inside the leaf mass (the red mangrove).

Infinigen's spike found a tree costs 2-3 min,
up to 3.5 GB and about a million triangles, so no scene can make trees per instance. This
makes N seeded variants of a preset once, each realised into one mesh, decimated under a
triangle budget, and exported as a .glb in metres (base on z = 0, centred), with a sidecar
JSON recording how it was made: engine and its commit, factory, seed, overrides, wall time,
peak memory, triangles before and after. The library lives in ``paths.cache_dir("proclib")``
($GROUNDUP_CACHE_PROCLIB, else $GROUNDUP_CACHE/proclib, else ~/.cache/groundup/proclib) unless
``--lib`` names another, shared by every checkout on the host, like the DEM cache.

An engine is a module that runs in its own Python. Only ``infinigen`` exists
(proclib_infinigen.py, in ~/tools/venv-infinigen). The first presets are generic:
which species grow at which site is the caller's to decide, and the per-species
presets came after them. A species preset names a skeleton in
proclib_species.py with ``"species"`` (Infinigen ships one conifer config and it is
not gin-configurable); the sidecar records the species and its parameters. A shrub species on
Infinigen's BushFactory names a skeleton in proclib_bush.py with ``"bush"``
(the sagebrush): the engine patches BushFactory to build it in the job's season,
and the sidecar records ``bush`` and ``bush_params``. The coconut palm names a parameter set in
proclib_coconut.py with ``"coconut"``: the engine patches Infinigen's
CoconutTreeFactory with the variant's drawn height, lean and crown, and the sidecar records
``coconut`` and the drawn ``coconut_params`` (frond and nut counts included). A ground-cover
preset names a carpet patch in proclib_patch.py with ``"patch"`` (crowberry heath
and lichen): the engine builds the mat itself and bakes it like an asset, its
colours come per season from the patch module, ``colors["accents"]`` keep the lichen, drupes,
flowers and dead tips in materials of their own (``d5a_slot1.<word>``), and the sidecar
records the drawn ``patch_params``. The steppe grasses and sedge tussock (feather_grass,
fescue_cushion, sedge_tussock) ride the same path, one tussock a variant, drawn
blade by blade in proclib_grass.py. ``sheet`` looks down at a preset's ``sheet_elevation`` (or
``--elevation DEG``), since a mat seen side-on is a line.

``bake`` runs one variant per process, under a memory cap (``--mem-cap``, default twice the
preset's ``peak_gb`` and never under 3 GB) through ``systemd-run --user --scope``, so a runaway
kills only itself: on 2026-12-25 one pine, realised whole, reached 16 GB and the kernel's OOM
killer on a host other sessions share. The engine no longer realises it whole (see
proclib_infinigen.py); the cap is the net. ``--jobs auto`` starts another variant only
while MemAvailable stays above the cap plus 2 GB, and never more than cores / 4.

The site kit picks the library up from the environment: set ``GROUNDUP_PROCLIB`` to a
library.json (``demo`` does it for you) and ``ScatterOut.write`` attaches, for each scatter
kind the library's ``kinds`` table maps to a preset, that preset's variants (season
``GROUNDUP_PROCLIB_SEASON``, default summer). It copies them into the job folder, so a farm render
gets them too. site_scene_blender.py then instances the variants instead of the kind's
archetype, cycling through them by point. A kind with no mapping keeps its archetype.

States: burnt, regrowth, coppice, stump, windthrown,
ash-dusted and salt-killed, one shared modifier each on a baked variant's .glb
(proclib_states.py), written to ``<key>@<state>/``, kept out of library.json's
``presets`` and listed under its ``states``:

    python3 proclib.py states [--json]       # which presets take which state
    python3 proclib.py state STATE [STATE ...] KEY [KEY ...] [--form F] [--seed N]
            [--lib DIR] [--force]
    python3 proclib.py state-sheet STATE KEY [KEY ...] [--form F] [--seed N] [--out PNG]
            # default PNG: <lib>/_sheets/states/<key>[+<key>]@<state>.png

The look: a caller may plug its own painted look of a baked variant in as ``look``. The library
ships none. ``$GROUNDUP_PROCLIB_LOOK`` names the module (on sys.path, or a path to its .py file),
which must have ``main(argv, prog=...)``; every flag after ``look`` is that module's:

    python3 proclib.py look VARIANT [VARIANT ...] [...]

Tangled banks: mixed patches of several baked members, ground cover, deadfall, ivy,
moss and a fauna cluster, laid out by ecological rules and baked at three levels of detail, which
a scene instances in place of one plant per point. Every flag after ``bank`` is
proclib_bank.py's:

    python3 proclib.py bank list|layout|bake|sheet|compare|cost ...

Exit 0 done, 1 a variant failed or ended over budget, 2 refused (bad arguments, no engine).

Quick reference: bake writes <lib>/<preset[-season]>/*.glb plus a provenance sidecar, each
decimated under its triangle budget; `presets` and `show` list them. `demo PLACE` runs the
caller's render command ($GROUNDUP_RENDER_CMD or --render-cmd, given PLACE and the args after
``--``) with GROUNDUP_PROCLIB set, so site_scene_kit.proclib_attach
swaps every mapped scatter kind's archetype for the library's variants (the render kit's
scatter `library`). The engine is proclib_infinigen.py in ~/tools/venv-infinigen
(the build host); its memory rules (what is kept, decimated in slabs, carded) are in its own docstring,
and the sidecar's `reduction` and `stages` record them. A pine realised whole is 124 M
triangles, which took 16 GB. Sheet photos: each is cited from
<refs dir>/<preset>.json with url, thumb, title, author, licence, licence_url
and what; a photo missing any of them is refused. No scene draws a state yet, since the site kit
reads only `presets`. Selftests: proclib_selftest.py, proclib_states_selftest.py.
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_species as SPECIES   # noqa: E402  (stdlib-only at import time)
import proclib_bush as BUSH         # noqa: E402  (stdlib-only at import time)
import proclib_patch as PATCH       # noqa: E402  (stdlib-only at import time)

import paths                            # noqa: E402

# The library's own directory: its engine scripts, and the work tree whose commit a bake records.
ROOT = os.path.dirname(os.path.abspath(__file__))
# Where Infinigen is installed: $INFINIGEN_PY (its venv's python) and $INFINIGEN_SRC (its
# checkout), else the ~/tools layout the spike set up.
ENGINE_PY = {"infinigen": os.environ.get("INFINIGEN_PY")
             or os.path.expanduser("~/tools/venv-infinigen/bin/python")}
ENGINE_SRC = {"infinigen": os.environ.get("INFINIGEN_SRC") or os.path.expanduser("~/tools/infinigen")}
ENGINE_SCRIPT = {"infinigen": os.path.join(ROOT, "proclib_infinigen.py")}
ENGINE_LICENCE = {"infinigen": "Infinigen BSD-3-Clause (princeton-vl/infinigen); the mesh is generated"}

TREE = "infinigen.assets.objects.trees.TreeFactory"
SEASONS = ("summer", "autumn", "winter", "spring")

# Words in a material's name that put its faces in slot 1 (foliage) or drop them (fruit).
FOLIAGE_WORDS = ("needle", "leaf", "leaves", "twig", "grass", "fern", "reed", "monocot",
                 "flower", "petal", "moss", "lichen", "tussock", "foliage")
DROP_WORDS = ("fruit", "durian", "apple", "coconut", "berry", "starfruit", "pineapple")

# The presets live one per file in presets/<key>.py, each a
# ``PRESET = {...}`` dict under its comment block: engine, factory, gin overrides, whether it
# takes a season, default triangle budget, peak GB (the memory cap is twice the peak,
# cap_gb_of), and the species, bush, patch, colours and states it builds. They were one dict
# here, and every branch that added or retuned a preset edited the same lines: four conflicted
# merges on 2026-12-26, as proclib_species.py's PARAMS had before it was split. **To
# add a preset, add a file; to retune one, edit its file; never put a preset back in this
# module.** A merge conflict that shows a preset row inside a ``PRESETS = {`` here comes from a
# branch older than the split: move the row into its own file instead. See
# presets/README.md.
EVERGREEN = ['TreeFactory.season="summer"', "TreeFactory.fruit_chance=0.0"]
PRESETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presets")


def _load_presets(directory=PRESETS_DIR):
    """``{key: row}`` from every ``<key>.py`` in ``directory`` (``_``-prefixed files skipped),
    in key order. Each file is plain literals defining ``PRESET``; it runs with no builtins
    and sees only ``TREE`` and ``EVERGREEN``, so this stays stdlib-only."""
    out = {}
    for fn in sorted(os.listdir(directory)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        path = os.path.join(directory, fn)
        ns = {"__builtins__": {}, "TREE": TREE, "EVERGREEN": EVERGREEN}
        with open(path) as f:
            text = f.read()
        try:
            exec(compile(text, path, "exec"), ns)
        except (NameError, SyntaxError, TypeError) as ex:
            raise ValueError("%s: %s (a preset file is plain literals; it sees only TREE and "
                             "EVERGREEN)" % (path, ex)) from ex
        row = ns.get("PRESET")
        if not isinstance(row, dict):
            raise ValueError("%s defines no PRESET dict" % path)
        out[fn[:-3]] = row
    return out


PRESETS = _load_presets()
for _p in PRESETS.values():
    _p.setdefault("engine", "infinigen")
    _p.setdefault("overrides", [])
    _p.setdefault("season", False)
    _p.setdefault("stone", False)
    _p.setdefault("colors", None)
    _p.setdefault("species", None)
    _p.setdefault("bush", None)
    _p.setdefault("season_colors", None)
    _p.setdefault("patch", None)
    _p.setdefault("coconut", None)

# Which site-kit scatter kind (site_scene_kit.SCATTER_KINDS) draws from which preset. A
# rendering stand-in, not a species claim: the kit's kinds were chosen by each scene; this only
# swaps the archetype mesh for a generic Infinigen one of the same habit. Palms and clutter
# keep their archetype: the fan palms (fan_palm, palmetto, fan_palm_dwarf) have
# presets, but which kind draws them is placement, the caller's.
KINDS = {
    "spruce": "spruce", "fir": "fir", "white_pine": "pine", "stone_pine": "pine",
    "birch": "birch", "oak": "oak", "ash_tree": "broadleaf", "olive": "olive",
    "fig": "fig", "holm_oak": "holm_oak", "acacia": "acacia", "guava": "broadleaf",
    "tamarisk": "tamarisk", "shade_tree": "broadleaf", "mangrove": "mangrove",
    "scrub": "bush", "reeds": "reed",
    # The kit's own date_palm and doum_palm kinds (Giza's levees and worked groves) name the
    # species already, so their presets are a like-for-like swap, not a placement.
    "date_palm": "date_palm", "doum_palm": "doum_palm",
}


def default_lib():
    """The bake library when no --lib is given: paths.cache_dir("proclib")."""
    return paths.cache_dir("proclib", create=False)


def git_short(path):
    try:
        return subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def mem_available_gb():
    try:
        with open("/proc/meminfo") as fh:
            for ln in fh:
                if ln.startswith("MemAvailable:"):
                    return int(ln.split()[1]) / 1048576.0
    except OSError:
        pass
    return None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ── presets and variants (pure; the selftest holds these) ──────────────────────────────────
def resolve(preset, season=None, budget=None):
    """The full recipe for a preset: factory, overrides with the season bound, budget."""
    if preset not in PRESETS:
        raise ValueError("unknown preset %r (known: %s)" % (preset, ", ".join(PRESETS)))
    p = dict(PRESETS[preset])
    ov = list(p["overrides"])
    if p["season"]:
        season = season or "summer"
        if season not in SEASONS:
            raise ValueError("unknown season %r (known: %s)" % (season, ", ".join(SEASONS)))
        if not p["bush"] and not p["patch"]:  # a bush or patch takes its season in the job
            ov.append('TreeFactory.season="%s"' % season)
    elif season:
        raise ValueError("preset %r takes no season" % preset)
    if p["species"] and p["species"] not in SPECIES.PARAMS:
        raise ValueError("preset %r names unknown species %r" % (preset, p["species"]))
    if p["bush"] and p["bush"] not in BUSH.PARAMS:
        raise ValueError("preset %r names unknown bush %r" % (preset, p["bush"]))
    p.update(preset=preset, season=season if p["season"] else None, overrides=ov,
             budget=int(budget or p["budget"]))
    if p["budget"] < 100:
        raise ValueError("budget %d is below 100 triangles" % p["budget"])
    if p["patch"]:
        if p["patch"] not in PATCH.PATCHES:
            raise ValueError("preset %r names unknown patch %r" % (preset, p["patch"]))
        p["colors"] = PATCH.colors_for(p["patch"], season or "summer")
    p["colors"] = check_colors(season_colored(p, p["season"]))
    return p


def season_colored(p, season):
    """A preset's ``colors`` with its ``season_colors`` row for ``season`` laid over them: a
    deciduous species' leaf turns with the season (the sagebrush's autumn straw, the larch's
    gold)."""
    sc = p.get("season_colors")
    if not sc:
        return p.get("colors")
    if not p.get("season") or not p.get("colors"):
        raise ValueError("season_colors needs a seasonal preset with colors")
    bad = [s for s in sc if s not in SEASONS]
    if bad:
        raise ValueError("season_colors names unknown season(s) %s" % ", ".join(bad))
    return dict(p["colors"], **sc.get(season, {}))


COLOR_KEYS = ("wood", "foliage", "upper", "twigs")


def check_colors(colors):
    """A preset's ``colors``: linear RGB 0-1 for ``wood`` (slot 0), ``foliage`` (slot 1) and,
    optionally, ``upper``: the bark above ``upper_from`` (a share of the height, 0-1), which the
    engine moves to a third material, ``d5a_slot0_upper``; and optionally ``twigs``: bare twigs
    with no leaf or needle on them (a winter birch), carded into ``d5a_slot0_twig`` and kept
    out of ``upper``, since a birch's white bark stops short of its dark fine twigs. The site
    kit reads any material not named d5a_slot1* as slot 0, so a scene still sees two slots and
    paints them with the kind's own materials; these colours are what a .glb viewer and
    ``sheet`` show. None keeps the engine's two default colours."""
    if colors is None:
        return None
    c = dict(colors)
    for k in c:
        if k not in COLOR_KEYS + ("upper_from", "accents"):
            raise ValueError("unknown colour key %r (known: %s, upper_from, accents)"
                             % (k, ", ".join(COLOR_KEYS)))
    if "accents" in c:                       # {word: rgb}: faces whose material names the word
        acc = {}
        for w, rgb in sorted(dict(c["accents"]).items()):
            v = [float(x) for x in rgb]
            if not w or len(v) != 3 or not all(0.0 <= x <= 1.0 for x in v):
                raise ValueError("accent %r must be a word and three numbers in 0-1" % w)
            acc[w] = v
        c["accents"] = acc
    for k in COLOR_KEYS:
        if k in c:
            v = [float(x) for x in c[k]]
            if len(v) != 3 or not all(0.0 <= x <= 1.0 for x in v):
                raise ValueError("colour %r must be three numbers in 0-1, got %r" % (k, c[k]))
            c[k] = v
    if ("upper" in c) != ("upper_from" in c):
        raise ValueError("upper and upper_from go together")
    if "upper_from" in c:
        c["upper_from"] = float(c["upper_from"])
        if not 0.0 < c["upper_from"] < 1.0:
            raise ValueError("upper_from must be between 0 and 1, got %r" % c["upper_from"])
    return c


def key_of(preset, season):
    return "%s-%s" % (preset, season) if season else preset


def variant_name(preset, season, seed):
    return "%s-s%d" % (key_of(preset, season), seed)


def job_for(recipe, seed, lib):
    """The engine's job: everything it needs to make and bake one variant."""
    name = variant_name(recipe["preset"], recipe["season"], seed)
    key = key_of(recipe["preset"], recipe["season"])
    work = os.path.join(lib, "_work", name)
    return {"name": name, "factory": recipe["factory"], "seed": seed,
            "overrides": recipe["overrides"], "budget": recipe["budget"],
            "stone": recipe["stone"], "species": recipe["species"],
            "bush": recipe.get("bush"), "season": recipe["season"],
            "coconut": recipe.get("coconut"),
            "colors": recipe.get("colors"),
            "twig_cards": recipe.get("twig_cards"),
            "patch": recipe.get("patch"),
            "accents": sorted((recipe.get("colors") or {}).get("accents") or {}),
            "work_dir": os.path.join(work, "ig"),
            "out_glb": os.path.join(lib, key, name + ".glb"),
            "result": os.path.join(work, "result.json"),
            "simplifier": recipe.get("simplifier") or "blender",
            "foliage_words": list(FOLIAGE_WORDS), "drop_words": list(DROP_WORDS)}


def sidecar(recipe, job, result, wall_s, peak_mb, engine_commit, tool_commit):
    """The provenance a variant carries next to its .glb."""
    return {"name": job["name"], "preset": recipe["preset"], "season": recipe["season"],
            "engine": recipe["engine"], "engine_commit": engine_commit,
            "factory": recipe["factory"], "seed": job["seed"], "overrides": job["overrides"],
            "species": recipe["species"],
            "species_params": SPECIES.PARAMS.get(recipe["species"]) if recipe["species"] else None,
            "bush": recipe.get("bush"),
            "bush_params": BUSH.PARAMS.get(recipe["bush"]) if recipe.get("bush") else None,
            "patch": recipe.get("patch"), "patch_params": result.get("patch_params"),
            "coconut": recipe.get("coconut"), "coconut_params": result.get("coconut_params"),
            "stone": bool(recipe["stone"]), "colors": job.get("colors"), "budget": job["budget"],
            "simplifier": job.get("simplifier") or "blender",
            "tris_before": result.get("tris_before"), "tris_after": result.get("tris_after"),
            "under_budget": (result.get("tris_after") or 0) <= job["budget"],
            "size_m": result.get("size_m"), "foliage_share": result.get("foliage_share"),
            "materials": result.get("materials"), "faces_dropped": result.get("faces_dropped"),
            "reduction": result.get("reduction"), "stages": result.get("stages"),
            "mem_cap_mb": result.get("mem_cap_mb"),
            "wall_s": round(wall_s, 1), "generate_s": result.get("generate_s"),
            "bake_s": result.get("bake_s"), "peak_rss_mb": peak_mb,
            "glb": os.path.basename(job["out_glb"]),
            "glb_sha256": sha256(job["out_glb"]) if os.path.exists(job["out_glb"]) else None,
            "licence": recipe.get("licence") or ENGINE_LICENCE[recipe["engine"]],
            "generated": True,
            "host": socket.gethostname(), "tool": "proclib.py@" + tool_commit,
            "made": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}


SIDECAR_KEYS = ("name", "preset", "season", "engine", "engine_commit", "factory", "seed",
                "overrides", "budget", "tris_before", "tris_after", "under_budget", "size_m",
                "wall_s", "peak_rss_mb", "glb", "glb_sha256", "licence", "generated")


def build_index(lib):
    """library.json from every sidecar under ``lib``: variants per preset key, and KINDS."""
    presets = {}
    for key in sorted(os.listdir(lib)) if os.path.isdir(lib) else []:
        d = os.path.join(lib, key)
        if key.startswith("_") or "@" in key or not os.path.isdir(d):   # @: a state, below
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                sc = json.load(fh)
            if "glb" not in sc or not os.path.exists(os.path.join(d, sc["glb"])):
                continue                              # not a sidecar (a look's .ref.json)
            presets.setdefault(key, []).append(
                {"name": sc["name"], "glb": key + "/" + sc["glb"], "glb_sha256": sc["glb_sha256"],
                 "size_m": sc["size_m"], "tris": sc["tris_after"], "seed": sc["seed"],
                 "under_budget": sc["under_budget"]})
    states = _states()
    import proclib_bank as BANK
    idx = {"version": 1, "presets": presets, "kinds": dict(KINDS),
           "states": states.states_index(lib), "banks": BANK.banks_index(lib),
           "source": "proclib.py (GENERATED models; Infinigen BSD-3-Clause)"}
    with open(os.path.join(lib, "library.json"), "w", encoding="utf-8") as fh:
        json.dump(idx, fh, indent=1)
    return idx


# ── running the engine ─────────────────────────────────────────────────────────────────────
def cap_gb_of(recipe, mem_cap=None):
    """The memory cap one variant of ``recipe`` runs under: ``--mem-cap``, else twice the
    preset's measured peak, never under 3 GB."""
    return float(mem_cap) if mem_cap else max(3.0, 2.0 * recipe["peak_gb"])


def capped(cmd, cap_gb, runner=None):
    """``cmd`` under a memory cap, so a runaway bake kills only itself. On 2026-12-25 one pine
    reached 16 GB and the kernel's OOM killer, which on a shared host may take any process.
    systemd-run --user --scope execs the command in a scope with MemoryMax; where it is missing
    or refuses (the Mac, a host with no user systemd) the command runs uncapped and the second
    value says so."""
    sr = runner if runner is not None else shutil.which("systemd-run")
    if not sr or not cap_gb:
        return list(cmd), False
    try:
        probe = subprocess.run([sr, "--user", "--scope", "--quiet", "true"],
                               capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return list(cmd), False
    if probe.returncode != 0:
        return list(cmd), False
    return [sr, "--user", "--scope", "--quiet", "-p", "MemoryMax=%dM" % int(cap_gb * 1024),
            "-p", "MemorySwapMax=0", "--"] + list(cmd), True


def run_job(recipe, job, keep_work=False, cap_gb=None):
    """One variant in its own process, under ``cap_gb``. Returns (result, wall s, peak RSS MB)."""
    os.makedirs(os.path.dirname(job["result"]), exist_ok=True)
    jp = os.path.join(os.path.dirname(job["result"]), "job.json")
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=1)
    log = os.path.join(os.path.dirname(job["result"]), "engine.log")
    eng = recipe["engine"]
    cwd = os.path.join(ENGINE_SRC[eng], "src")
    cmd, is_capped = capped([ENGINE_PY[eng], ENGINE_SCRIPT[eng], jp], cap_gb)
    t = time.time()
    with open(log, "w") as lf:
        p = subprocess.Popen(cmd, stdout=lf, stderr=lf, cwd=cwd if os.path.isdir(cwd) else None)
        _pid, status, ru = os.wait4(p.pid, 0)
    wall = time.time() - t
    peak_mb = int(ru.ru_maxrss / 1024)
    try:
        with open(job["result"], encoding="utf-8") as fh:
            res = json.load(fh)
    except (OSError, ValueError):
        if os.WIFSIGNALED(status) and os.WTERMSIG(status) == 9 and is_capped:
            why = "killed at its %.1f GB memory cap (peak %d MB)" % (cap_gb, peak_mb)
        else:
            why = "no result (engine crashed)"
        res = {"ok": False, "error": "%s; see %s" % (why, log)}
    # the engine resets VmHWM per stage (its stages' peak_mb), which resets ru_maxrss too, so
    # its own running peak is the true one when it wrote a result
    peak_mb = max(peak_mb, int(res.get("peak_rss_mb") or 0))
    res["log"] = log
    res["mem_cap_mb"] = int(cap_gb * 1024) if is_capped else None
    if res.get("ok") and not keep_work:
        shutil.rmtree(job["work_dir"], ignore_errors=True)
    return res, wall, peak_mb


def plan_jobs(arg, cap_gb, n):
    """How many variants may run at once: an int, or "auto" from free memory and cores. Each
    one is counted at its memory cap, which is what it may reach before it is stopped."""
    if arg != "auto":
        return max(1, min(int(arg), n))
    free = mem_available_gb()
    if free is None:
        return 1
    by_mem = int((free - 2.0) // cap_gb)
    return max(1, min(n, by_mem, max(1, (os.cpu_count() or 4) // 4)))


def bake(a):
    lib = os.path.abspath(a.lib or default_lib())
    recipes = [resolve(p, a.season if PRESETS.get(p, {}).get("season") else None, a.budget)
               for p in a.presets]
    for r in recipes:
        r["simplifier"] = getattr(a, "simplifier", None) or "blender"
        if not os.path.exists(ENGINE_PY[r["engine"]]) and not a.dry_run:
            print("no %s engine at %s (install Infinigen there, or set INFINIGEN_PY and INFINIGEN_SRC)"
                  % (r["engine"], ENGINE_PY[r["engine"]]))
            return 2
    todo = []
    for r in recipes:
        for seed in range(a.seed, a.seed + a.n):
            job = job_for(r, seed, lib)
            if os.path.exists(job["out_glb"]) and not a.force:
                print("[bake] skipped-exists %s" % job["out_glb"])
                continue
            todo.append((r, job))
    if a.dry_run:
        for r, job in todo:
            print("[bake] would-make %s %s seed %d budget %d overrides %s"
                  % (job["out_glb"], r["factory"], job["seed"], job["budget"], job["overrides"]))
        print("[verdict] dry-run %d variant(s)" % len(todo))
        return 0
    if not todo:
        build_index(lib)
        print("[verdict] done 0/0 (all exist)")
        return 0
    cap = max(cap_gb_of(r, a.mem_cap) for r, _ in todo)
    width = plan_jobs(a.jobs, cap, len(todo))
    eng_commit = {r["engine"]: git_short(ENGINE_SRC[r["engine"]]) for r, _ in todo}
    tool_commit = git_short(ROOT)
    print("[bake] %d variant(s), %d at a time, each capped at %.1f GB, into %s"
          % (len(todo), width, cap, lib), flush=True)
    lock, out, queue = threading.Lock(), [], list(todo)

    def worker():
        while True:
            with lock:
                if not queue:
                    return
                r, job = queue.pop(0)
            res, wall, peak_mb = run_job(r, job, a.keep_work, cap_gb_of(r, a.mem_cap))
            with lock:
                if res.get("ok"):
                    sc = sidecar(r, job, res, wall, peak_mb, eng_commit[r["engine"]], tool_commit)
                    with open(job["out_glb"][:-4] + ".json", "w", encoding="utf-8") as fh:
                        json.dump(sc, fh, indent=1)
                    state = "landed" if sc["under_budget"] else "over-budget"
                    print("[bake] %s %s tris %d->%d (budget %d) size %s m %ds peak %d MB"
                          % (state, job["out_glb"], sc["tris_before"], sc["tris_after"],
                             job["budget"], "x".join("%.1f" % s for s in sc["size_m"]),
                             wall, peak_mb), flush=True)
                    out.append((job, sc, state))
                else:
                    print("[bake] miss %s %s (%s)" % (job["name"], res.get("error", "?"),
                                                     res.get("log")), flush=True)
                    out.append((job, None, "miss"))

    threads = [threading.Thread(target=worker) for _ in range(width)]
    for i, th in enumerate(threads):
        if i and a.jobs == "auto":                      # stagger: let the first one's peak show
            time.sleep(20)
            free = mem_available_gb()
            if free is not None and free < cap + 2.0:
                print("[bake] %.1f GB free, not starting runner %d" % (free, i + 1), flush=True)
                continue
        th.start()
    for th in threads:
        if th.is_alive() or th.ident:
            th.join()
    build_index(lib)
    good = sum(1 for _, _, s in out if s == "landed")
    print("[verdict] done %d/%d%s" % (good, len(todo), "" if good == len(todo) else
                                       " (%d over budget, %d missed)" % (
                                           sum(1 for *_, s in out if s == "over-budget"),
                                           sum(1 for *_, s in out if s == "miss"))))
    if a.json:
        print(json.dumps([sc for _, sc, _ in out if sc], indent=1))
    return 0 if good == len(todo) else 1


def show(a):
    lib = os.path.abspath(a.lib or default_lib())
    idx = build_index(lib) if os.path.isdir(lib) else {"presets": {}}
    if a.json:
        print(json.dumps(idx, indent=1))
        return 0
    if not idx["presets"]:
        print("no library at %s (bake one: proclib.py bake pine)" % lib)
        return 0
    for key, vs in idx["presets"].items():
        print("%-18s %d variant(s): %s" % (key, len(vs), ", ".join(
            "%s %dk tris %.1fm" % (v["name"], (v["tris"] or 0) // 1000, v["size_m"][2]) for v in vs)))
    print("library: %s" % os.path.join(lib, "library.json"))
    return 0


# ── sheet: the variants beside the reference photos they were tuned against ────────────────
REF_KEYS = ("url", "thumb", "title", "author", "licence", "licence_url", "what")
# The reference-photo lists (Commons metadata only) for the library presets ship in
# data/proclib_refs/; $GROUNDUP_PROCLIB_REFS points at a caller's own folder instead.
REFS_DIR = paths.getenv("GROUNDUP_PROCLIB_REFS") or paths.data_dir("proclib_refs")
SHEET_H = 900            # render height of one variant, px
REF_H = 420              # a reference photo's height on the sheet, px


def refs_for(key, preset, refs_dir=None):
    """The reference list a library key's sheet cites: ``<key>.json`` when there is one (a
    season's own photos: the larch's gold autumn, its bare winter), else ``<preset>.json``."""
    d = refs_dir or REFS_DIR
    own = os.path.join(d, key + ".json")
    return own if os.path.exists(own) else os.path.join(d, preset + ".json")


def load_refs(path):
    """A preset's reference photos: a JSON list of {url (the file's page), thumb (the image
    to fetch), title, author, licence, licence_url, what (what it shows)}. Every photo is cited
    on the sheet, so every key is required and an entry without a licence is refused."""
    with open(path, encoding="utf-8") as fh:
        refs = json.load(fh)
    if not isinstance(refs, list) or not refs:
        raise ValueError("%s: expected a non-empty list of photos" % path)
    for i, r in enumerate(refs):
        missing = [k for k in REF_KEYS if not str(r.get(k) or "").strip()]
        if missing:
            raise ValueError("%s: photo %d lacks %s" % (path, i + 1, ", ".join(missing)))
    return refs


def ref_cache_path(lib, ref):
    """Where a reference photo is cached: lib/_refs/<sha1 of its thumb URL>.<ext>."""
    ext = os.path.splitext(ref["thumb"].split("?")[0])[1].lower() or ".jpg"
    return os.path.join(lib, "_refs", hashlib.sha1(ref["thumb"].encode()).hexdigest()[:16] + ext)


def fetch_ref(lib, ref):
    """The cached copy of a reference photo, fetched once. Goes through clips.http_get, so
    a Commons 429 or 503 is retried with backoff instead of stopping the sheet."""
    import clips
    path = ref_cache_path(lib, ref)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = clips.http_get(ref["thumb"], binary=True, tries=8)
        with open(path + ".part", "wb") as fh:
            fh.write(data)
        os.replace(path + ".part", path)
    return path


def sheet_frame(sizes, height=SHEET_H, elevation_deg=0.0):
    """One camera for every variant: (ortho scale, (res x, res y)) from their (x, y, z) sizes,
    so the tallest fills ~90% of the frame and the widest fits across it. Looking down at
    ``elevation_deg``, the frame's height is the projected depth and height instead. Side-on,
    a plant wider than 1.6 times its frame height (a prostrate shrub) gets a taller
    frame instead of being cropped. Blender's ortho scale spans the frame's longer side, so a
    landscape frame passes the width."""
    tall = max(s[2] for s in sizes)
    wide = max(max(s[0], s[1]) for s in sizes)
    if elevation_deg:
        el = math.radians(elevation_deg)
        vert = 1.15 * (wide * math.sin(el) + tall * math.cos(el))
        aspect = max(0.6, min(2.5, wide * 1.1 / vert))
        res_x = int(round(height * aspect))
        # Blender's ortho scale spans the frame's longer side
        ortho = max(vert * aspect, wide * 1.1) if aspect >= 1 else max(vert, wide * 1.1 / aspect)
        return ortho, (res_x + res_x % 2, height)
    frame_h = max(tall / 0.9, wide * 1.1 / 1.6)
    res_x = int(round(height * max(0.35, min(1.6, wide * 1.1 / frame_h))))
    res_x += res_x % 2
    ortho = frame_h * res_x / float(height) if res_x > height else frame_h
    return ortho, (res_x, height)


def _font(size):
    from PIL import ImageFont
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(draw, text, font, width):
    lines, line = [], ""
    words = []
    for word in text.split():                          # break a word wider than the column
        while draw.textlength(word, font=font) > width and len(word) > 1:
            cut = len(word)
            while cut > 1 and draw.textlength(word[:cut], font=font) > width:
                cut -= 1
            words.append(word[:cut])
            word = word[cut:]
        words.append(word)
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def compose_sheet(title, renders, frame, refs, out):
    """Variants on the top row at one scale (with a 1.7 m figure and the ground line),
    reference photos below, each captioned with title, author and licence."""
    from PIL import Image, ImageDraw
    pad, f_t, f_l, f_s = 24, _font(30), _font(19), _font(15)
    ims = [(Image.open(p).convert("RGB"), label) for p, label in renders]
    photos = []
    for path, ref in refs:
        im = Image.open(path).convert("RGB")
        photos.append((im.resize((max(1, int(im.width * REF_H / im.height)), REF_H)), ref))
    row1 = sum(im.width for im, _ in ims) + pad * (len(ims) + 1) + 90
    row2 = sum(max(im.width, 220) for im, _ in photos) + pad * (len(photos) + 1)
    width = max(row1, row2, 900)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    from urllib.parse import unquote
    caps = [_wrap(probe, "%s. %s, %s. %s" % (r["what"], r["author"], r["licence"],
                                             unquote(r["url"])), f_s, max(im.width, 220))
            for im, r in photos]
    cap_h = (max(len(c) for c in caps) if caps else 0) * 19 + 8
    gap = 90                                           # the variants' labels, then the heading
    height = pad + 44 + frame["res"][1] + gap + 40 + REF_H + cap_h + pad
    sheet = Image.new("RGB", (width, height), (250, 250, 247))
    d = ImageDraw.Draw(sheet)
    d.text((pad, pad), title, font=f_t, fill=(20, 20, 20))
    y0 = pad + 44
    ppm, base = frame["px_per_m"], y0 + frame["base_px"]
    oblique = bool(frame.get("elevation_deg"))
    if oblique:     # seen from above: a horizontal bar, drawn over the first render below
        pass
    else:           # a 1.7 m figure at the left for scale, standing on the same base line
        fig_h = 1.7 * ppm
        d.rectangle([pad + 30, base - fig_h, pad + 38, base], fill=(60, 60, 60))
        d.text((pad + 4, base + 6), "1.7 m", font=f_s, fill=(60, 60, 60))
        for m in range(0, int(frame["res"][1] / ppm) + 1, 5):
            yy = base - m * ppm
            d.line([pad + 50, yy, pad + 62, yy], fill=(120, 120, 120))
            d.text((pad + 64, yy - 8), "%d" % m, font=f_s, fill=(120, 120, 120))
    x = pad + 90
    for im, label in ims:
        sheet.paste(im, (x, y0))
        for i, ln in enumerate(label.split("\n")):
            d.text((x + 4, y0 + im.height + 6 + 20 * i), ln, font=f_l if i == 0 else f_s,
                   fill=(30, 30, 30))
        x += im.width + pad
    if oblique:     # heights foreshorten from above, so the scale is a horizontal bar
        bar_m = next((m for m in (1.0, 0.5, 0.25, 0.1) if m * ppm <= 0.45 * frame["res"][0]), 0.1)
        yy = y0 + frame["res"][1] - 24
        d.line([pad + 100, yy, pad + 100 + bar_m * ppm, yy], fill=(40, 40, 40), width=5)
        d.text((pad + 100, yy - 24), "%g m (horizontal)" % bar_m, font=f_s, fill=(40, 40, 40))
    if not oblique:
        d.line([pad, base, width - pad, base], fill=(140, 120, 100), width=2)
    y1 = y0 + frame["res"][1] + gap
    d.text((pad, y1), "Reference photographs (tuned against by eye)", font=f_l, fill=(30, 30, 30))
    x, y1 = pad, y1 + 36
    for (im, ref), cap in zip(photos, caps):
        sheet.paste(im, (x, y1))
        for i, ln in enumerate(cap):
            d.text((x, y1 + REF_H + 4 + 19 * i), ln, font=f_s, fill=(50, 50, 50))
        x += max(im.width, 220) + pad
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    sheet.save(out)
    return sheet.size


def sheet(a):
    """Render a preset key's variants and set them beside its cited reference photos."""
    lib = os.path.abspath(a.lib or default_lib())
    d = os.path.join(lib, a.key)
    scs = []
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if fn.endswith(".json"):
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                sc = json.load(fh)
            if isinstance(sc, dict) and sc.get("glb") and os.path.exists(os.path.join(d, sc["glb"])):
                scs.append(sc)
    if not scs:
        raise ValueError("no baked variants under %s (bake first)" % d)
    preset = scs[0]["preset"]
    refs_path = a.refs or refs_for(a.key, preset)
    if not os.path.exists(refs_path):
        raise ValueError("no reference list at %s (pass --refs)" % refs_path)
    refs = load_refs(refs_path)
    import site_scene_kit
    exe = a.blender or site_scene_kit.find_blender()
    if not exe:
        print("no Blender found (set BLENDER= or pass --blender)")
        return 2
    el = a.elevation if getattr(a, "elevation", None) is not None else \
        PRESETS.get(preset, {}).get("sheet_elevation", 0.0)
    ortho, res = sheet_frame([sc["size_m"] for sc in scs], elevation_deg=el)
    work = os.path.join(lib, "_work", "sheet-" + a.key)
    os.makedirs(work, exist_ok=True)
    spec = {"glbs": [os.path.join(d, sc["glb"]) for sc in scs], "out": work, "ortho": ortho,
            "res": list(res), "samples": a.samples, "elevation_deg": el,
            "target_z": max(sc["size_m"][2] for sc in scs) / 2.0}
    spec_path = os.path.join(work, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    env = dict(os.environ)
    if sys.platform.startswith("linux"):
        env.setdefault("CYCLES_DEVICE", "CPU")
    cmd = [exe, "-b", "--factory-startup", "-P",
           os.path.join(ROOT, "proclib_sheet_blender.py"), "--", spec_path]
    print("[sheet] rendering %d variant(s) at %dx%d" % (len(scs), res[0], res[1]), flush=True)
    rc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    frame_path = os.path.join(work, "frame.json")
    if rc.returncode != 0 or not os.path.exists(frame_path):
        print((rc.stdout + rc.stderr)[-3000:])
        print("[sheet] Blender failed (exit %d)" % rc.returncode)
        return 1
    with open(frame_path, encoding="utf-8") as fh:
        frame = json.load(fh)
    renders = []
    for sc in scs:
        png = os.path.join(work, os.path.splitext(sc["glb"])[0] + ".png")
        renders.append((png, "seed %d\n%.*f m tall, %.1f m across\n%s tris (budget %s)" % (
            sc["seed"], 2 if sc["size_m"][2] < 1 else 1, sc["size_m"][2],
            max(sc["size_m"][0], sc["size_m"][1]),
            format(sc["tris_after"] or 0, ","), format(sc["budget"], ","))))
    photos = [(fetch_ref(lib, r), r) for r in refs]
    made = "proclib_patch.py" if scs[0].get("patch") else "Infinigen, BSD-3-Clause"
    title = "%s: %d seeded variants (GENERATED: %s)%s%s" % (
        a.key, len(scs), made,
        ", species %s" % scs[0]["species"] if scs[0].get("species") else "",
        ", seen from %d deg up" % el if el else "")
    out = os.path.abspath(a.out or os.path.join(lib, "_sheets", a.key + ".png"))
    size = compose_sheet(title, renders, frame, photos, out)
    print("[sheet] %s %dx%d, %d variant(s), %d reference photo(s)" % (out, size[0], size[1],
                                                                     len(scs), len(refs)))
    return 0


def demo(a, rest):
    lib = os.path.abspath(a.lib or default_lib())
    path = os.path.join(lib, "library.json")
    if not os.path.exists(path):
        print("no library.json in %s; bake first" % lib)
        return 2
    render = getattr(a, "render_cmd", None) or os.environ.get("GROUNDUP_RENDER_CMD")
    if not render:
        raise ValueError("demo needs the caller's render command: pass --render-cmd CMD or set "
                         "GROUNDUP_RENDER_CMD (it is run as CMD PLACE [args after --])")
    env = dict(os.environ, GROUNDUP_PROCLIB=path, GROUNDUP_PROCLIB_SEASON=a.season or "summer")
    cmd = shlex.split(render) + [a.place] + rest
    print("[demo] GROUNDUP_PROCLIB=%s %s" % (path, " ".join(cmd)), flush=True)
    return subprocess.call(cmd, env=env)


# ── states: burnt, regrowth, coppice, stump, windthrown, ash-dusted, salt-killed ───────────
def _states():
    """proclib_states.py, the shared state modifiers."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import proclib_states
    return proclib_states


def recipe_of_key(key):
    """The preset recipe behind a library key (``pine-summer`` -> pine in summer, ``bush``)."""
    if key in PRESETS:
        return resolve(key)
    head, _, season = key.rpartition("-")
    if head in PRESETS and season in SEASONS:
        return resolve(head, season)
    raise ValueError("no preset behind library key %r (keys are PRESET or PRESET-SEASON)" % key)


def states_cmd(a):
    st = _states()
    rows = {k: st.takes(resolve(k)) for k in PRESETS}
    if a.json:
        print(json.dumps({"states": st.STATES, "takes": rows}, indent=1))
        return 0
    for s, d in st.STATES.items():
        on = [k for k, v in rows.items() if s in v]
        print("%-12s forms %-26s on %s" % (s, "/".join(d["forms"]), ", ".join(on) or "none"))
        print("%12s %s" % ("", d["what"]))
    return 0


def state_cmd(a):
    st = _states()
    lib = os.path.abspath(a.lib or default_lib())
    made = bad = 0
    for state in a.state:
        for key in a.keys:
            r = recipe_of_key(key)
            for status, path, sc in st.make(lib, key, state, r, a.form, a.force, a.seed):
                if sc:
                    made += 1
                    bad += 0 if sc["under_budget"] else 1
                    print("[state] %s %s tris %d (source %d) size %s m%s" % (
                        status, path, sc["tris"], sc["source"]["tris"] or 0,
                        "x".join("%.1f" % s for s in sc["size_m"]),
                        "" if sc["under_budget"] else " OVER BUDGET %d" % sc["budget"]))
                else:
                    print("[state] %s %s" % (status, path))
    build_index(lib)
    print("[verdict] made %d%s" % (made, "" if not bad else ", %d over budget" % bad))
    return 1 if bad else 0


def state_sheet_name(keys, label):
    """The default file stem of a state sheet: <key>[+<key>...]@<label>, so two presets' sheets
    of one state sit side by side instead of replacing each other."""
    return "+".join(keys) + "@" + label


def state_sheet_cmd(a):
    """Before and after renders of one variant per key in a state, as one labelled PNG, in
    <lib>/_sheets/states/<key>@<state>.png unless --out says otherwise."""
    st = _states()
    lib = os.path.abspath(a.lib or default_lib())
    label = st.dir_key("x", a.state, a.form).split("@", 1)[1]
    work = os.path.join(lib, "_sheets", "_work", "states-" + state_sheet_name(a.keys, label))
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    pairs = []
    for key in a.keys:
        r = recipe_of_key(key)
        list(st.make(lib, key, a.state, r, a.form, False, None))
        d = os.path.join(lib, st.dir_key(key, a.state, a.form))
        sides = sorted(f for f in os.listdir(d) if f.endswith(".json"))
        pick = None
        for f in sides:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                sc = json.load(fh)
            seed = int(sc["source"]["name"].rsplit("-s", 1)[1])
            if a.seed is None or seed == a.seed:
                pick = sc
                break
        if pick is None:
            raise ValueError("no %s variant of %s with seed %s" % (label, key, a.seed))
        before = os.path.join(lib, pick["source"]["glb"])
        V = st.read_glb(before)[0]
        pairs.append({"before": before, "after": os.path.join(d, pick["glb"]),
                      "before_bbox": [V.min(0).tolist(), V.max(0).tolist()],
                      "after_bbox": pick["bbox_m"], "before_name": pick["source"]["name"],
                      "after_name": pick["name"], "before_h": float(V[:, 2].max()),
                      "after_h": float(pick["bbox_m"][1][2]), "after_tris": pick["tris"]})
    job = st.render_job(pairs, work, a.size, a.samples)
    jp = os.path.join(work, "job.json")
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=1)
    blender = st.find_blender()
    if not blender:
        print("no Blender found (set BLENDER=)")
        return 2
    t = time.time()
    log = os.path.join(work, "blender.log")
    with open(log, "w") as lf:
        code = subprocess.call([blender, "-b", "--factory-startup", "--python",
                                os.path.abspath(st.__file__), "--", "render", jp],
                               stdout=lf, stderr=lf)
    missing = [s["out"] for s in job["shots"] if not os.path.exists(s["out"])]
    if missing:
        print("[sheet] render failed (exit %d, %d shot(s) missing); see %s" % (code, len(missing), log))
        return 1
    out = a.out or os.path.join(lib, "_sheets", "states", state_sheet_name(a.keys, label) + ".png")
    try:
        st.compose(pairs, work, out, a.state, a.form)
    except ImportError:
        print("[sheet] PIL is missing; the renders are in %s" % work)
        return 1
    print("[sheet] %s (%d pair(s), %ds)" % (out, len(pairs), time.time() - t))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["look"]:
        # The caller's look stage keeps its own flags; this is the same command under our name.
        name = paths.getenv("GROUNDUP_PROCLIB_LOOK")
        if not name:
            print("refused: no look plugin: set GROUNDUP_PROCLIB_LOOK to a module name or a .py path")
            return 2
        if name.endswith(".py"):
            import importlib.util
            spec = importlib.util.spec_from_file_location("proclib_look_plugin", name)
            look = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(look)
        else:
            import importlib
            look = importlib.import_module(name)
        return look.main(argv[1:], prog="proclib.py look")
    if argv[:1] == ["accept"]:
        # Whole season-by-seed matrix, sheets and budget in one call.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import proclib_accept
        return proclib_accept.main(argv[1:])
    if argv[:1] == ["refs"]:
        # Reference-photo finder: its own flags, same command under our name.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import proclib_refs
        return proclib_refs.main(argv[1:])
    if argv[:1] == ["bank"]:
        # Tangled banks: mixed patches baked from the library's members; own flags.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import proclib_bank
        return proclib_bank.main(argv[1:])
    if argv[:1] == ["preset"]:
        # One preset as the code resolves it: its own flags, same command.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import proclib_preset
        return proclib_preset.main(argv[1:])
    rest = []
    if "--" in argv:
        i = argv.index("--")
        argv, rest = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="proclib.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("presets")
    sp.add_argument("--json", action="store_true")
    sb = sub.add_parser("bake")
    sb.add_argument("presets", nargs="+")
    sb.add_argument("--n", type=int, default=4)
    sb.add_argument("--seed", type=int, default=1)
    sb.add_argument("--season", choices=SEASONS)
    sb.add_argument("--budget", type=int)
    sb.add_argument("--jobs", default="auto")
    sb.add_argument("--lib")
    sb.add_argument("--force", action="store_true")
    sb.add_argument("--keep-work", action="store_true")
    sb.add_argument("--dry-run", action="store_true")
    sb.add_argument("--json", action="store_true")
    sb.add_argument("--mem-cap", type=float, metavar="GB",
                    help="memory cap per variant (default: twice the preset's peak, >= 3 GB)")
    sb.add_argument("--simplifier", choices=("blender", "meshopt"), default="blender",
                    help="what collapse-decimates: Blender's modifier in 1 M slabs (default) or "
                         "meshoptimizer, which the engine's Python must import")
    si = sub.add_parser("index")
    si.add_argument("--lib")
    ss = sub.add_parser("show")
    ss.add_argument("--lib")
    ss.add_argument("--json", action="store_true")
    sh = sub.add_parser("sheet")
    sh.add_argument("key", help="a preset key in the library, e.g. pine_scots or pine-summer")
    sh.add_argument("--refs", help="reference photo list (default <refs dir>/<preset>.json)")
    sh.add_argument("--lib")
    sh.add_argument("--out", help="PNG to write (default <lib>/_sheets/<key>.png)")
    sh.add_argument("--blender")
    sh.add_argument("--samples", type=int, default=24)
    sh.add_argument("--elevation", type=float, metavar="DEG",
                    help="look down at this angle (default the preset's sheet_elevation, else 0: side-on)")
    sd = sub.add_parser("demo")
    sd.add_argument("place")
    sd.add_argument("--season", choices=SEASONS)
    sd.add_argument("--lib")
    sd.add_argument("--render-cmd", help="the caller's render command, run as CMD PLACE [args "
                    "after --] (default $GROUNDUP_RENDER_CMD)")
    sx = sub.add_parser("states")
    sx.add_argument("--json", action="store_true")
    sy = sub.add_parser("state")
    sy.add_argument("state", nargs="+", help="a state, then the library keys (pine-summer, bush)")
    sy.add_argument("--form")
    sy.add_argument("--seed", type=int, help="only the variant of this seed")
    sy.add_argument("--lib")
    sy.add_argument("--force", action="store_true")
    sz = sub.add_parser("state-sheet")
    sz.add_argument("state")
    sz.add_argument("keys", nargs="+")
    sz.add_argument("--form")
    sz.add_argument("--seed", type=int, help="the source variant's seed (default: the first)")
    sz.add_argument("--size", type=int, default=420)
    sz.add_argument("--samples", type=int, default=24)
    sz.add_argument("--out")
    sz.add_argument("--lib")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "presets":
            rows = {k: resolve(k) for k in PRESETS}
            if a.json:
                print(json.dumps(rows, indent=1))
            else:
                for k, r in rows.items():
                    print("%-10s %-44s budget %6d  ~%.1f GB%s%s" % (
                        k, r["factory"], r["budget"], r["peak_gb"],
                        "  season" if PRESETS[k]["season"] else "", "  stone" if r["stone"] else ""))
                print("kinds: " + ", ".join("%s->%s" % kv for kv in KINDS.items()))
            return 0
        if a.cmd == "bake":
            if a.n < 1:
                raise ValueError("--n must be at least 1")
            if a.jobs != "auto" and not a.jobs.isdigit():
                raise ValueError("--jobs is auto or a number")
            return bake(a)
        if a.cmd == "index":
            lib = os.path.abspath(a.lib or default_lib())
            idx = build_index(lib)
            print("wrote %s (%d preset key(s))" % (os.path.join(lib, "library.json"), len(idx["presets"])))
            return 0
        if a.cmd == "show":
            return show(a)
        if a.cmd == "sheet":
            return sheet(a)
        if a.cmd == "demo":
            return demo(a, rest)
        if a.cmd == "states":
            return states_cmd(a)
        if a.cmd == "state":
            st = _states()
            a.keys = [k for k in a.state if k not in st.STATES]
            a.state = [k for k in a.state if k in st.STATES]
            if not a.state or not a.keys:
                raise ValueError("give at least one state (%s) and one library key"
                                 % ", ".join(st.STATES))
            return state_cmd(a)
        if a.cmd == "state-sheet":
            return state_sheet_cmd(a)
    except ValueError as ex:
        print("refused: %s" % ex)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
