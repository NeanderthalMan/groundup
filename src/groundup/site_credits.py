#!/usr/bin/env python3
"""Everything a scene job was made from, with its licence and its credit.

    python3 site_credits.py JOB_DIR            # a table to read
    python3 site_credits.py JOB_DIR --json     # the same as JSON
    python3 site_credits.py JOB_DIR --credits  # only the lines a credits page needs

Two lists come out. THIRD PARTY is what somebody else made: terrain data, skies, textures, meshes,
library plants, each with the licence its entry (or its bake record) carries. MADE HERE is what
groundup generated, with the source string that says how. Nothing is guessed: each string is read
from spec.json, or from the .json beside a library's .glb.

It exits 1, and says which, when a third-party entry has no licence or when a file the spec names
has no entry that says where it came from. A job that exits 0 has an account of every file.

Plain Python.
"""
import argparse
import json
import os
import sys

OURS = ("source", "generated", "note")
THEIRS = ("licence", "license", "dataset", "credit", "attribution", "author", "page", "doi", "citation")
CREDIT = ("credit", "attribution", "citation", "author")


def _records(spec, job):
    """(path in the spec, its dict) for every dict, and (path, file, chain of dicts above it)."""
    dicts, files = [], []

    def walk(x, at, chain):
        if isinstance(x, dict):
            dicts.append((at, x))
            for k, v in x.items():
                walk(v, at + "/" + str(k), chain + [x])
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if not isinstance(v, (int, float)):
                    walk(v, "%s/%d" % (at, i), chain)
        elif isinstance(x, str) and "." in x and len(x) < 1024 and "\n" not in x:
            p = x if os.path.isabs(x) else os.path.join(job, x)
            if os.path.isfile(p):
                files.append((at, p, chain))
    walk(spec, "", [])
    return dicts, files


def _first(d, keys):
    for k in keys:
        if isinstance(d.get(k), str) and d[k].strip():
            return d[k].strip()


def _row(at, d):
    return {"where": at or "/", "name": _first(d, ("dataset", "id", "asset", "name", "title", "preset")) or at.strip("/"),
            "licence": _first(d, ("licence", "license")), "credit": _first(d, CREDIT),
            "page": _first(d, ("page", "url", "doi")), "files": []}


def account(job):
    """{"third_party": [...], "made_here": [...], "credits": [...], "problems": [...]} for a job."""
    job = os.path.abspath(job)
    with open(os.path.join(job, "spec.json"), encoding="utf-8") as fh:
        spec = json.load(fh)
    dicts, files = _records(spec, job)
    theirs, ours, problems = {}, {}, []
    for at, d in dicts:                                       # an entry may cite data that left no file of its own
        if any(_first(d, (k,)) for k in THEIRS) and at != "/meta":
            theirs[id(d)] = _row(at, d)
    for at, path, chain in files:
        rel = os.path.relpath(path, job)
        rel = path if rel.startswith("..") else rel
        side = os.path.splitext(path)[0] + ".json"
        if path.endswith(".glb") and os.path.isfile(side):
            with open(side, encoding="utf-8") as fh:
                rec = json.load(fh)
            row = theirs.setdefault(side, dict(_row(at, rec), name=rec.get("name") or os.path.basename(path)))
            row["files"].append(rel)
            continue
        for d in reversed(chain):
            if id(d) in theirs:
                theirs[id(d)]["files"].append(rel)
                break
            if _first(d, ("source",)):
                row = ours.setdefault(id(d), {"where": "", "source": d["source"], "files": []})
                row["files"].append(rel)
                break
        else:
            problems.append("%s: nothing says where %s came from" % (at, rel))
    for at, d in dicts:
        if id(d) in ours:
            ours[id(d)]["where"] = at or "/"
        elif _first(d, ("source",)) and id(d) not in theirs:
            ours[id(d)] = {"where": at or "/", "source": d["source"], "files": []}
    for r in theirs.values():
        r["files"] = sorted(set(r["files"]))
        if not r["licence"]:
            problems.append("%s: %s has no licence" % (r["where"], r["name"]))
    # the same thing used twice (one texture on two materials) is one line
    rows, seen = [], {}
    for r in sorted(theirs.values(), key=lambda r: (r["name"], r["where"])):
        key = (r["name"], r["licence"], r["credit"], r["page"])
        if key in seen:
            seen[key]["files"] = sorted(set(seen[key]["files"]) | set(r["files"]))
        else:
            seen[key] = r
            rows.append(r)
    made = sorted(ours.values(), key=lambda r: r["where"])
    for r in made:
        r["files"] = sorted(set(r["files"]))
    lines = {r["credit"] or "%s (%s)" % (r["name"], r["licence"]) for r in rows}
    lines |= {c for c in (spec.get("meta") or {}).get("credits", []) if isinstance(c, str)}
    return {"job": (spec.get("meta") or {}).get("place"), "commit": (spec.get("meta") or {}).get("commit"),
            "third_party": rows, "made_here": made, "credits": sorted(lines), "problems": sorted(set(problems))}


def table(a):
    out = ["%s (%s)" % (a["job"], a["commit"]), "", "THIRD PARTY"]
    for r in a["third_party"]:
        out.append("  %s" % r["name"])
        for k in ("licence", "credit", "page"):
            if r[k]:
                out.append("    %-8s %s" % (k, r[k]))
        if r["files"]:
            out.append("    %-8s %s" % ("files", ", ".join(r["files"])))
    out += [] if a["third_party"] else ["  nothing"]
    out += ["", "MADE HERE"]
    for r in a["made_here"]:
        out.append("  %s: %s" % (r["where"], r["source"]))
        if r["files"]:
            out.append("    %-8s %s" % ("files", ", ".join(r["files"])))
    if a["problems"]:
        out += ["", "PROBLEMS"] + ["  " + p for p in a["problems"]]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="List a scene job's sources, licences and credits.")
    ap.add_argument("job", help="the job folder (the one that holds spec.json)")
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--json", action="store_true")
    how.add_argument("--credits", action="store_true")
    a = ap.parse_args(argv)
    try:
        got = account(a.job)
    except (OSError, ValueError) as exc:
        print("site_credits: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(got, indent=2, ensure_ascii=False) if a.json else "\n".join(got["credits"]) if a.credits else table(got))
    if got["problems"] and (a.json or a.credits):
        print("\n".join(got["problems"]), file=sys.stderr)
    return 1 if got["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
