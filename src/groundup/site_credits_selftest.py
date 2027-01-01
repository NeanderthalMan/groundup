#!/usr/bin/env python3
"""Selftest for site_credits: every file accounted for, and a gap found rather than passed over."""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_credits as C  # noqa: E402

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def main():
    with tempfile.TemporaryDirectory() as d:
        for f in ("h.f32", "s.f32", "bark.jpg", "oak.glb", "stray.bin"):
            open(os.path.join(d, f), "w").close()
        with open(os.path.join(d, "oak.json"), "w") as fh:
            json.dump({"name": "oak s1", "licence": "CC0-1.0", "credit": "Oak by A. Person"}, fh)
        rec = {"id": "bark_01", "licence": "CC0-1.0", "credit": "Bark by B. Person", "maps": {"color": {"file": "bark.jpg"}}}
        spec = {"meta": {"place": "t", "commit": "c", "credits": ["Sky by C. Person"]},
                "terrain": {"heights": "h.f32", "source": "GENERATED: test", "dem": {"dataset": "World heights", "licence": "public domain"}},
                "scatter": {"rows": "s.f32", "source": "GENERATED: trees", "kinds": [{"name": "oak", "library": {"files": {"a": ["oak.glb"]}}}]},
                "pbr": {"trunk": rec, "log": dict(rec)}}

        def run():
            with open(os.path.join(d, "spec.json"), "w") as fh:
                json.dump(spec, fh)
            return C.account(d)
        a = run()
        check(not a["problems"], "a whole job has no problems: %s" % a["problems"])
        check([r["name"] for r in a["third_party"]] == ["World heights", "bark_01", "oak s1"], "each asset once: %s" % a["third_party"])
        check(a["third_party"][2]["files"] == ["oak.glb"] and a["third_party"][1]["files"] == ["bark.jpg"], "with its files")
        check({f for r in a["made_here"] for f in r["files"]} == {"h.f32", "s.f32"}, "and what was made here")
        check(a["credits"] == ["Bark by B. Person", "Oak by A. Person", "Sky by C. Person", "World heights (public domain)"], "the credits page: %s" % a["credits"])
        check("PROBLEMS" not in C.table(a), "the table has no problems")
        spec["fill"] = {"rows": "stray.bin"}
        del spec["terrain"]["dem"]["licence"]
        a = run()
        check(len(a["problems"]) == 2 and "stray.bin" in "".join(a["problems"]) and "World heights has no licence" in "".join(a["problems"]),
              "an unexplained file and a missing licence are both found: %s" % a["problems"])
        check(C.main([os.path.join(d, "none")]) == 2, "no job, exit 2")
    # the handoff document names every scope the exporter writes
    here = os.path.dirname(os.path.abspath(C.__file__))
    doc = os.path.join(here, "..", "..", "docs", "handoff.md")
    if os.path.exists(doc):
        text = open(doc, encoding="utf-8").read()
        src = open(os.path.join(here, "site_scene_usd.py"), encoding="utf-8").read()
        for scope in sorted(set(re.findall(r'"(/World/[A-Z][A-Za-z]+)', src))):
            check("`%s`" % scope in text, "docs/handoff.md does not name %s" % scope)
    for m in fails:
        print("FAIL", m)
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
