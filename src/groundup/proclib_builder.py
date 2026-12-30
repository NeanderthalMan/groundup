#!/usr/bin/env python3
"""Add a proclib builder module to the patch path without editing proclib_patch.py.

    python3 proclib_builder.py NAME --builders a,b [--like fanpalm] [--write]
    python3 proclib_builder.py --check

Every preset session that adds a plant (seagrass, sago, bamboo...) used to write
``proclib_<x>.py`` and then hand-edit three shared spots in proclib_patch.py (the import,
the PATCHES/ALL_MATS merge and the layout dispatch). Parallel sessions all added lines to the
same hunks, so the second to merge conflicted every time. proclib_patch.py now discovers
builder modules itself: any ``proclib_<x>.py`` beside it with a line ``PROCLIB_BUILDER = True``
is imported, its ``PATCHES`` and ``MATS`` merged, and ``layout`` dispatched by each entry's
``"builder"`` value. So the whole registration is one line inside the new module, and two
branches that each add a builder touch no common line.

NAME is the module's suffix (``sagopalm`` -> proclib_sagopalm.py). Without ``--write``
it prints what it would write. With ``--write`` it creates the stub module and its selftest
(refusing to overwrite either) and prints the preset skeleton for each builder, to save as
presets/<builder>.py: that stays the one hand-edit left, and a new file merges
as a plain addition (one preset per file).
``--like`` takes the colours, accents and seasons of another builder module's first entry as
the starting point (default: a one-season stub).

``--check`` lists every proclib_<x>.py that declares builders (a ``PATCHES`` table with
``"builder"`` keys) and says whether the patch path registers it: by the marker, or by one of
the older direct imports in proclib_patch.py. It also imports the patch path and checks that
every discovered builder name resolves. Exit 1 if any module is unregistered.
Exit codes: 0 ok, 1 unregistered module (--check), 2 bad arguments or a refused overwrite.
"""
import argparse
import importlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
MARK = re.compile(r"^PROCLIB_BUILDER\s*=\s*True\b", re.M)

MODULE = '''#!/usr/bin/env python3
"""Proclib builder: %(builders)s (a scaffold; replace the stub geometry).

Registered on the patch path by the PROCLIB_BUILDER line below; proclib_patch.py
imports it, merges PATCHES and MATS, and hands layout() every entry whose "builder" is
one of BUILDERS. Pure Python: the layout is lists of vertices and triangles.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BUILDERS = %(builders_t)s
MAT_WOOD = "%(base)s_stem"
MAT_LEAF = "%(base)s_leaf"
MATS = (MAT_WOOD, MAT_LEAF)
%(marker)s   # proclib_patch.py finds this module by this line
FILL = 0.95

PATCHES = {
%(entries)s}
REQUIRED = ("builder", "colors", "accents", "seasons")


def layout(name, season, seed, budget):
    """proclib_patch.layout's shape: one template placed once at the origin."""
    P = PATCHES[name]
    if season not in P["seasons"]:
        raise ValueError("patch %%r has no season %%r" %% (name, season))
    V, F = [], []
    for k in range(3):                      # STUB: three leaning blades
        a = 2.0 * math.pi * k / 3
        base = len(V)
        V += [(0.02 * math.cos(a), 0.02 * math.sin(a), 0.0),
              (-0.02 * math.cos(a), -0.02 * math.sin(a), 0.0),
              (0.15 * math.cos(a), 0.15 * math.sin(a), 0.5)]
        F.append((base, base + 1, base + 2, MAT_LEAF))
    if len(F) > FILL * budget:
        raise ValueError("%%s s%%d: %%d triangles over budget" %% (name, seed, len(F)))
    eye = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return {"params": {}, "templates": {"plant": (V, F)}, "copies": [("plant", eye)],
            "tris": len(F), "radius_m": max(math.hypot(v[0], v[1]) for v in V),
            "height_m": max(v[2] for v in V)}
'''

ENTRY = '''    "%(preset)s": {
        "builder": "%(builder)s",
        "colors": %(colors)s,
        "accents": %(accents)s,
        "seasons": %(seasons)s,
    },
'''

SELFTEST = '''#!/usr/bin/env python3
"""Selftest for proclib_%(mod)s.py: registered on the patch path, lays out inside its budget."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib_patch as PATCH  # noqa: E402
import proclib_%(mod)s as M    # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def main():
    for name, P in M.PATCHES.items():
        check(name in PATCH.PATCHES, "%%s not on the patch path" %% name)
        check(PATCH.BUILDER_MODULES.get(P["builder"]) is M, "%%s builder not dispatched" %% name)
        for k in M.REQUIRED:
            check(k in P, "%%s misses %%s" %% (name, k))
        season = next(iter(P["seasons"]))
        lay = PATCH.layout(name, season, 1, 20000)
        check(0 < lay["tris"] <= 20000, "%%s triangle count" %% name)
    for m in M.MATS:
        check(m in PATCH.ALL_MATS, "%%s missing from ALL_MATS" %% m)
    for f in FAILS:
        print("FAIL", f)
    print("ok proclib_%(mod)s_selftest" if not FAILS else "%%d failure(s)" %% len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
'''


def modules():
    for fn in sorted(os.listdir(HERE)):
        if fn.startswith("proclib_") and fn.endswith(".py") and not fn.endswith("_selftest.py"):
            yield fn[:-3], os.path.join(HERE, fn)


def check():
    with open(os.path.join(HERE, "proclib_patch.py"), encoding="utf-8") as fh:
        patch_src = fh.read()
    bad = []
    for mod, path in modules():
        if mod in ("proclib_patch", "proclib_builder"):
            continue
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        if not (re.search(r"^PATCHES\s*=", src, re.M) and '"builder"' in src):
            continue
        marked = bool(MARK.search(src))
        direct = bool(re.search(r"^import %s as " % mod, patch_src, re.M))
        print("%-34s %s" % (mod, "marker" if marked else "direct import" if direct else "NOT REGISTERED"))
        if not (marked or direct):
            bad.append(mod)
    import proclib_patch as P
    for b, m in sorted(P.BUILDER_MODULES.items()):
        print("  builder %-10s -> %s" % (b, m.__name__))
    if bad:
        print("unregistered: %s (add `PROCLIB_BUILDER = True` to each)" % ", ".join(bad))
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("name", nargs="?", help="module suffix: proclib_<name>.py")
    ap.add_argument("--builders", help="comma-separated builder names, one preset each")
    ap.add_argument("--like", help="another builder module's suffix to copy colours from")
    ap.add_argument("--write", action="store_true", help="create the files (default: dry run)")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dir", default=HERE, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.check:
        return check()
    if not a.name or not a.builders or not re.fullmatch(r"[a-z][a-z0-9_]*", a.name):
        ap.error("NAME (lowercase) and --builders are required")
    builders = [b for b in a.builders.split(",") if b]
    colors = {"summer": {"wood": [0.10, 0.08, 0.05], "foliage": [0.08, 0.20, 0.04]}}
    accents, seasons = {}, {"summer": {}}
    if a.like:
        like = importlib.import_module("proclib_" + a.like)
        first = next(iter(like.PATCHES.values()))
        colors, accents, seasons = first["colors"], first["accents"], first["seasons"]
    entries = "".join(ENTRY % {"preset": b, "builder": b, "colors": repr(colors),
                               "accents": repr(accents), "seasons": repr(seasons)}
                      for b in builders)
    mod_path = os.path.join(a.dir, "proclib_%s.py" % a.name)
    st_path = os.path.join(a.dir, "proclib_%s_selftest.py" % a.name)
    text = MODULE % {"builders": ", ".join(builders), "builders_t": repr(tuple(builders)),
                     "base": a.name, "entries": entries,
                     "marker": "PROCLIB_" + "BUILDER = True"}
    print("hook points: none to hand-edit. proclib_patch.py discovers %s by its "
          "PROCLIB_BUILDER line (PATCHES, ALL_MATS and the layout dispatch follow)." % mod_path)
    for p in (mod_path, st_path):
        if a.write and os.path.exists(p):
            print("refusing to overwrite %s" % p, file=sys.stderr)
            return 2
    if a.write:
        for p, t in ((mod_path, text), (st_path, SELFTEST % {"mod": a.name})):
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(t)
            os.chmod(p, 0o755)
        print("wrote %s and %s" % (mod_path, st_path))
    else:
        print("dry run: would write %s and %s (--write to create)" % (mod_path, st_path))
    print("\nPreset files to add (one per builder; fill the comment, habit, budget, states):")
    for b in builders:
        print('\n# presets/%s.py\n'
              'PRESET = {"factory": "proclib_patch", "patch": "%s", "season": %s,\n'
              '          "habit": "tree", "budget": 40000, "peak_gb": 1.0, "states": [],\n'
              '          "licence": "GENERATED by proclib_%s.py in Infinigen\'s "\n'
              '                     "Blender; no Infinigen geometry"}'
              % (b, b, len(seasons) > 1, a.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
