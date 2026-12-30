#!/usr/bin/env python3
"""Selftest for proclib_grass.py and the three steppe-grass presets.

    python3 proclib_grass_selftest.py

Pure Python: the layouts, budgets, seasons, materials and the reference lists, with no Blender.
Kept apart from proclib_selftest.py and proclib_patch_selftest.py, which sibling
presets edit at the same time.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib as P              # noqa: E402
import proclib_grass as G        # noqa: E402
import proclib_patch as Q        # noqa: E402
import proclib_infinigen as E    # noqa: E402  (stdlib at import time)

FAILS = []
GRASSES = ("feather_grass", "fescue_cushion", "sedge_tussock")


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def test_recipe():
    for name in GRASSES:
        r = P.resolve(name)
        check(r["patch"] == name and r["season"] == "summer" and not r["overrides"],
              "%s is a seasonal patch preset with no TreeFactory override" % name)
        check(r["states"] == ["burnt", "regrowth", "ash-dusted"],
              "%s takes the three states its preset lists" % name)
        check(name in Q.PATCHES and Q.PATCHES[name]["builder"] == "tussock",
              "%s is registered on the patch path, handed to the grass builder" % name)
        check(all(k in G.PATCHES[name] for k in G.REQUIRED), "%s defines every required key" % name)
        for s in P.SEASONS:
            c = P.resolve(name, s)["colors"]
            check(c["foliage"] == G.PATCHES[name]["colors"][s]["foliage"]
                  and sorted(c["accents"]) == sorted(G.PATCHES[name]["accents"]),
                  "%s %s: colours and accents come from the grass module" % (name, s))


def test_materials():
    for name in GRASSES:
        acc = sorted(G.PATCHES[name]["accents"])
        slots = {m: E.slot_of(m, P.FOLIAGE_WORDS, P.DROP_WORDS, acc) for m in G.MATS}
        check(None not in slots.values(), "%s: no grass material is dropped" % name)
        check(slots[G.MAT_LEAF] == 1, "%s: the living leaf is foliage (slot 1)" % name)
        check(slots[G.MAT_DEAD] == 2 + acc.index("dead") and slots[G.MAT_BASE] == 2 + acc.index("base"),
              "%s: dead leaves and the base each get their own accent material" % name)
        for m in G.MATS:            # one accent word per name, or the first one wins silently
            check(sum(w in m for w in acc) <= 1, "%s: material %s names at most one accent" % (name, m))


def test_layout():
    for name in GRASSES:
        budget = P.PRESETS[name]["budget"]
        P0 = G.PATCHES[name]
        for seed in range(1, 7):
            Ls = {s: Q.layout(name, s, seed, budget) for s in P.SEASONS}
            check(all(L["tris"] <= budget for L in Ls.values()),
                  "%s seed %d: every season is under the %d-triangle budget" % (name, seed, budget))
            check(all(len(L["copies"]) == 1 for L in Ls.values()), "%s seed %d: one tussock" % (name, seed))
            leaves = {s: L["templates"]["tussock"][0][:200] for s, L in Ls.items()}   # base + leaves
            check(all(leaves[s] == leaves["summer"] for s in P.SEASONS),
                  "%s seed %d: the leaves are the same plant in every season" % (name, seed))
            V = Ls["summer"]["templates"]["tussock"][0]
            top = max(v[2] for v in V)
            check(min(v[2] for v in V) >= 0.0, "%s seed %d: nothing below the ground" % (name, seed))
            H = Ls["summer"]["params"]["height_m"]
            check(P0["height_m"][0] <= H <= P0["height_m"][1] and 0.5 * H < top < 3.0 * H,
                  "%s seed %d: %.2f m canopy, %.2f m to the highest tip" % (name, seed, H, top))

    def count(name, season, mat):
        L = Q.layout(name, season, 1, P.PRESETS[name]["budget"])
        return sum(1 for f in L["templates"]["tussock"][1] if f[3] == mat)
    check(count("feather_grass", "summer", G.MAT_AWN) > 0
          and all(count("feather_grass", s, G.MAT_AWN) == 0 for s in ("spring", "autumn", "winter")),
          "feather grass carries its awns in summer only")
    check(count("feather_grass", "winter", G.MAT_DEAD) > count("feather_grass", "summer", G.MAT_DEAD),
          "feather grass is mostly dead in winter")
    check(count("sedge_tussock", "spring", G.MAT_SPIKE) > 0 and count("sedge_tussock", "winter", G.MAT_SPIKE) == 0,
          "sedge spikes in spring, none in winter")
    check(count("fescue_cushion", "summer", G.MAT_PANICLE) > 0, "fescue panicles in summer")
    a = Q.layout("sedge_tussock", "summer", 1, 4000)["params"]
    b = Q.layout("sedge_tussock", "summer", 2, 4000)["params"]
    check(a["height_m"] != b["height_m"] and a["lean_deg"] != b["lean_deg"]
          and a["width_m"] != b["width_m"], "seeds vary height, lean and crown width")
    # a starved budget thins the plant rather than going over
    L = Q.layout("feather_grass", "summer", 1, 800)
    check(L["tris"] <= 800 and L["params"]["thin"] < 1.0, "an 800-triangle budget thins the tussock to fit")
    # the gravity bend does not depend on the launch angle: droop 1 turns a leaf ~80 degrees by
    # its last segment, so an 80-degree leaf ends level and a 40-degree one ends falling
    for elev, falls in ((80, False), (40, True)):
        pts = G.curve((0, 0, 0), 0.0, math.radians(elev), 1.0, 1.0, 6, lambda z: (0.0, 0.0))
        rise = pts[-1][2] - pts[-2][2]
        check((rise < 0) == falls and abs(rise) < (0.17 if not falls else 1.0),
              "droop 1: a %d-degree leaf ends %s" % (elev, "falling" if falls else "about level"))


def test_sheet():
    # side-on and wider than tall: the frame must still hold the full height
    ortho, res = P.sheet_frame([[1.2, 1.1, 0.6], [1.0, 0.9, 0.7]])
    aspect = res[0] / float(res[1])
    vert = ortho / aspect if aspect > 1 else ortho
    check(vert >= 0.7, "a wide grass's frame spans its full height (%.2f m >= 0.7 m)" % vert)
    for name in GRASSES:
        refs = P.load_refs(os.path.join(P.REFS_DIR, "%s.json" % name))
        check(len(refs) >= 4 and all(r["licence"].startswith("CC") for r in refs),
              "%s cites at least four CC-licensed reference photos" % name)


def main():
    test_recipe()
    test_materials()
    test_layout()
    test_sheet()
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
