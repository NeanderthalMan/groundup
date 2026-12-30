#!/usr/bin/env python3
"""proclib.py preset: one preset as the code resolves it.

    proclib.py preset KEY [--like FORM|KEY] [--season S] [--lib DIR] [--json]

Every species-preset session used to start by reading the definition across proclib.py
(PRESETS, one file per preset in presets/; KINDS), proclib_species.py (FORMS, the *_REQUIRED tuples; PARAMS is one file
per species in species/) and
proclib_bush.py (PARAMS) with sed line ranges. This joins them and prints:

  the row         factory, season, budget, peak_gb, states, sheet_elevation, and the colour slots
                  as ``resolve`` returns them for each season (a ``twigs`` colour in a season that
                  carries leaf cards is flagged: it turns the summer leaf cards brown)
  the genome      its source file:line and its form's required keys, each present or missing
  the scatter     the site-kit KINDS entries that map here, or none
  the references  which proclib_refs/<key>[-season].json the sheet would cite
  the library     which keys under the library are baked, with their variant counts

``KEY`` unknown plus ``--like FORM`` (broadleaf, shrub, conifer, bush, patch, tree) or
``--like KEY`` prints the nearest existing preset of that form as the template for a new one:
its row and its genome with every required key marked. Read-only; nothing is written, and the
library is scanned, not re-indexed. Stdlib only. Selftest: proclib_preset_selftest.py.
"""
import json
import os
import pprint
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

FORM_NAMES = ("broadleaf", "shrub", "conifer", "bush", "patch", "tree")


def _p():
    import proclib as P
    return P


def form_of(row):
    """The kind of definition a PRESETS row points at: a species form (broadleaf, shrub,
    conifer), a bush skeleton, a carpet patch, or a plain Infinigen factory ("tree" is the
    stock TreeFactory, "factory" anything else)."""
    P = _p()
    if row.get("species"):
        return P.SPECIES.PARAMS[row["species"]].get("form") or "conifer"
    if row.get("bush"):
        return "bush"
    if row.get("patch"):
        return "patch"
    return "tree" if row["factory"] == P.TREE else "factory"


def required_of(form):
    S = _p().SPECIES
    return {"broadleaf": S.BROADLEAF_REQUIRED, "shrub": S.SHRUB_REQUIRED,
            "conifer": S.REQUIRED, "bush": _p().BUSH.REQUIRED}.get(form)


def genome_of(row):
    """(name, params, source path, line) of a row's genome, or None when it has none."""
    P = _p()
    if row.get("species"):
        mod, name, params = P.SPECIES, row["species"], P.SPECIES.PARAMS[row["species"]]
    elif row.get("bush"):
        mod, name, params = P.BUSH, row["bush"], P.BUSH.PARAMS[row["bush"]]
    elif row.get("patch"):
        mod, name, params = P.PATCH, row["patch"], None
    else:
        return None
    path = mod.__file__[:-1] if mod.__file__.endswith(".pyc") else mod.__file__
    pattern = r'^\s*"%s":\s*\{' % re.escape(name)
    if mod is P.SPECIES:               # one file per species: species/<name>.py
        path, pattern = os.path.join(P.SPECIES.SPECIES_DIR, name + ".py"), r"^PARAMS\s*=\s*\{"
    line = None
    with open(path, encoding="utf-8") as fh:
        for i, text in enumerate(fh, 1):
            if re.match(pattern, text) and (i > 40 or mod is P.SPECIES):
                line = i
                break
    return name, params, os.path.relpath(path, P.ROOT), line


def leaf_share(row, params, season):
    """Share of summer leaf cards a season carries (1.0 for an evergreen or a plain factory)."""
    if not row["season"] or season is None:
        return 1.0
    sl = (params or {}).get("season_leaves")
    if sl is None:
        S = _p().SPECIES
        sl = S.SEASON_LEAVES if (params or {}).get("form") in S.FORMS else {}
    return float(sl.get(season, 1.0))


def colours(row, params):
    """{season or None: resolved colours, flag} for each season the preset takes."""
    P = _p()
    out = {}
    for s in (P.SEASONS if row["season"] else (None,)):
        r = P.resolve(row["preset"], s)
        c = r["colors"]
        out[s] = {"colors": c,
                  "twigs_on_leaf_cards": bool(c and "twigs" in c and leaf_share(row, params, s) > 0)}
    return out


def kinds_for(key):
    return sorted(k for k, v in _p().KINDS.items() if v == key)


def refs_state(key, row):
    P = _p()
    keys = [P.key_of(key, s) for s in P.SEASONS] if row["season"] else [key]
    out = []
    for k in keys:
        path = P.refs_for(k, key)
        out.append({"key": k, "file": os.path.relpath(path, P.ROOT),
                    "exists": os.path.exists(path), "own": os.path.basename(path) == k + ".json"})
    return out


def library_state(key, row, lib):
    """Baked variants under ``lib`` for this preset's keys (a scan; library.json is not touched)."""
    P = _p()
    keys = [P.key_of(key, s) for s in P.SEASONS] if row["season"] else [key]
    out = {}
    for k in keys:
        d = os.path.join(lib, k)
        n = len([f for f in os.listdir(d) if f.endswith(".glb")]) if os.path.isdir(d) else 0
        out[k] = n
    return out


def nearest(form, exclude=None):
    """The existing preset of ``form`` to copy from: the first in PRESETS order whose genome
    has every required key (or, for a form with no genome, the first of that form)."""
    P = _p()
    for k, row in P.PRESETS.items():
        r = dict(row, preset=k)
        if k == exclude or form_of(r) != form:
            continue
        g = genome_of(r)
        req = required_of(form)
        if g and g[1] is not None and req and any(x not in g[1] for x in req):
            continue
        return k
    return None


def describe(key, season=None, lib=None):
    P = _p()
    if key not in P.PRESETS:
        raise ValueError("unknown preset %r (known: %s)" % (key, ", ".join(P.PRESETS)))
    row = dict(P.PRESETS[key], preset=key)
    if season and not row["season"]:
        raise ValueError("preset %r takes no season" % key)
    form = form_of(row)
    g = genome_of(row)
    req = required_of(form)
    d = {"key": key, "form": form,
         "row": {k: row[k] for k in ("factory", "season", "budget", "peak_gb", "overrides", "stone",
                                      "states", "sheet_elevation") if k in row},
         "colours": {str(s): v for s, v in colours(row, g[1] if g else None).items()
                     if season in (None, s)},
         "file": os.path.relpath(os.path.join(P.PRESETS_DIR, key + ".py"), os.path.dirname(HERE)),
         "kinds": kinds_for(key), "refs": refs_state(key, row),
         "library": library_state(key, row, lib or P.default_lib())}
    if g:
        name, params, path, line = g
        d["genome"] = {"name": name, "file": path, "line": line,
                       "required": {x: (x in params) for x in req} if (params and req) else None,
                       "params": params}
    else:
        d["genome"] = None
    return d


def template(key, like):
    """A new preset's template: the nearest existing preset of a form, or the named one."""
    P = _p()
    if like in P.PRESETS and like not in FORM_NAMES:
        src = like
    elif like in FORM_NAMES:
        src = nearest(like)
        if not src:
            raise ValueError("no existing preset has form %r" % like)
    else:
        raise ValueError("--like %r is neither a form (%s) nor a preset" % (like, ", ".join(FORM_NAMES)))
    d = describe(src)
    d["template_for"] = key
    d["template_from"] = src
    return d


def render(d):
    L = []
    if d.get("template_for"):
        L.append("template for new preset %r, copied from %r (form %s)" % (
            d["template_for"], d["template_from"], d["form"]))
    r = d["row"]
    L.append("%s  form %s  factory %s  (%s)" % (d["key"], d["form"], r["factory"], d["file"]))
    L.append("  season %s  budget %d  peak_gb %s  stone %s" % (
        "yes" if r["season"] else "no", r["budget"], r["peak_gb"], r["stone"]))
    for k in ("overrides", "states", "sheet_elevation"):
        if r.get(k):
            L.append("  %s: %s" % (k, r[k]))
    L.append("colours (as resolve() gives them):")
    for s, v in d["colours"].items():
        tag = "  [twigs on a season with leaf cards: turns them brown]" if v["twigs_on_leaf_cards"] else ""
        L.append("  %-7s %s%s" % (s if s != "None" else "-", json.dumps(v["colors"]) if v["colors"] else "engine default", tag))
    g = d["genome"]
    if g:
        L.append("genome: %s at %s:%s" % (g["name"], g["file"], g["line"]))
        if g["required"]:
            L.append("  required keys (%s): %s" % (d["form"], "  ".join(
                "%s %s" % (k, "present" if ok else "MISSING") for k, ok in g["required"].items())))
        if d.get("template_for") and g["params"]:
            L.append("  template genome:")
            L.extend("    " + ln for ln in pprint.pformat(g["params"], width=96, sort_dicts=False).splitlines())
    else:
        L.append("genome: none (Infinigen's own factory defaults, or a patch module)")
    L.append("scatter kinds: " + (", ".join(d["kinds"]) + " -> " + d["key"] if d["kinds"]
                                  else "no scatter kind maps here"))
    L.append("references:")
    for x in d["refs"]:
        L.append("  %-18s %s%s" % (x["key"], x["file"], "" if x["exists"] else "  (missing)"))
    L.append("library: " + ", ".join("%s %s" % (k, "%d baked" % n if n else "not baked")
                                     for k, n in d["library"].items()))
    return "\n".join(L)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="proclib.py preset", description=__doc__.split("\n")[0])
    ap.add_argument("key")
    ap.add_argument("--like", help="a form (%s) or a preset to copy as the template" % ", ".join(FORM_NAMES))
    ap.add_argument("--season", choices=_p().SEASONS)
    ap.add_argument("--lib")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    P = _p()
    try:
        if a.key in P.PRESETS:
            d = describe(a.key, a.season, os.path.abspath(a.lib) if a.lib else None)
        elif a.like:
            d = template(a.key, a.like)
        else:
            raise ValueError("unknown preset %r (known: %s); pass --like FORM to print a template"
                             % (a.key, ", ".join(P.PRESETS)))
    except ValueError as ex:
        print("refused: %s" % ex)
        return 2
    print(json.dumps(d, indent=1, default=list) if a.json else render(d))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
