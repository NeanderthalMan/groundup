#!/usr/bin/env python3
"""Selftest for proclib.py preset: pins the join against the live tables.
Offline, stdlib only; the library is a throwaway directory."""
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as P            # noqa: E402
import proclib_preset as R     # noqa: E402

FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        rc = P.main(["preset"] + list(argv))
    return rc, out.getvalue()


def main():
    S = P.SPECIES
    with tempfile.TemporaryDirectory() as lib:
        os.makedirs(os.path.join(lib, "oak-summer"))
        open(os.path.join(lib, "oak-summer", "oak-summer_s1.glb"), "w").close()

        rc, txt = run("oak", "--lib", lib)
        d = R.describe("oak", lib=lib)
        check(rc == 0 and d["form"] == "broadleaf", "oak is a broadleaf species preset")
        check(d["kinds"] == ["oak"] and P.KINDS["oak"] == "oak", "KINDS entry oak -> oak")
        check("oak -> oak" in txt, "text names the scatter kind")
        g = d["genome"]
        check(g["name"] == "oak" and g["file"].endswith("species/oak.py") and g["line"],
              "genome has file and line")
        with open(os.path.join(HERE, "species", "oak.py"), encoding="utf-8") as fh:
            check(fh.read().splitlines()[g["line"] - 1].startswith("PARAMS = {"),
                  "the line is the oak definition")
        check(list(g["required"]) == list(S.BROADLEAF_REQUIRED) and all(g["required"].values()),
              "required keys are BROADLEAF_REQUIRED, all present")
        check(set(d["colours"]) == set(P.SEASONS), "one colour row per season")
        check(d["library"]["oak-summer"] == 1 and d["library"]["oak-winter"] == 0,
              "library state counts baked .glb per key")
        check(all(r["exists"] for r in d["refs"]), "oak reference files exist")

    d = R.describe("hazel")
    check(d["form"] == "bush" and list(d["genome"]["required"]) == list(P.BUSH.REQUIRED),
          "hazel is a bush with BUSH.REQUIRED")
    check(d["kinds"] == [], "no scatter kind maps to hazel")
    check("no scatter kind maps here" in run("hazel")[1], "text says so")

    rc, txt = run("willow", "--like", "broadleaf")
    t = R.template("willow", "broadleaf")
    check(rc == 0 and t["form"] == "broadleaf" and t["template_for"] == "willow",
          "willow --like broadleaf")
    check(list(t["genome"]["required"]) == list(S.BROADLEAF_REQUIRED)
          and all(t["genome"]["required"].values()),
          "template required keys match BROADLEAF_REQUIRED")
    check(all(k in txt for k in S.BROADLEAF_REQUIRED), "template text lists every key")
    check(R.template("x", "shrub")["form"] == "shrub", "--like shrub")
    check(R.template("x", "oak")["template_from"] == "oak", "--like KEY")

    rc, txt = run("nosuch")
    check(rc == 2 and "refused" in txt, "unknown key refused")
    check(run("boulder", "--season", "winter")[0] == 2, "season on a seasonless preset refused")
    check(json.loads(run("oak", "--json")[1])["key"] == "oak", "--json parses")

    row = {"season": True}
    check(R.leaf_share(row, {"form": "broadleaf"}, "winter") == 0.0
          and R.leaf_share(row, {"form": "broadleaf"}, "summer") == 1.0, "leaf share per season")
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
