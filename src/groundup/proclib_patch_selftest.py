#!/usr/bin/env python3
"""Selftest for proclib_patch.py and the crowberry_heath preset.

    python3 proclib_patch_selftest.py

Pure Python: no Blender, no Infinigen. It holds the preset's recipe and job, the layout's
budget and season behaviour, the material names against the engine's slot rules (the first
trial bake dropped the whole mat because "crowberry_leaf" contains the drop word "berry"),
the accent colours, the oblique sheet frame, the states and the cited reference photos.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib as P              # noqa: E402
import proclib_infinigen as W    # noqa: E402
import proclib_patch as Q        # noqa: E402
import proclib_states as ST      # noqa: E402

FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


def test_recipe():
    r = P.resolve("crowberry_heath")
    check(r["season"] == "summer" and r["patch"] == "crowberry_heath",
          "crowberry_heath is a seasonal patch preset, summer by default")
    check(not any("TreeFactory" in o for o in r["overrides"]),
          "a patch carries no TreeFactory season override")
    for s in P.SEASONS:
        c = P.resolve("crowberry_heath", s)["colors"]
        check(sorted(c["accents"]) == ["dead", "drupe", "flower", "lichen"]
              and c["foliage"] == Q.PATCHES["crowberry_heath"]["colors"][s]["foliage"],
              "the %s colours come from the patch module, accents included" % s)
    w, s_ = (P.resolve("crowberry_heath", x)["colors"]["foliage"] for x in ("winter", "summer"))
    check(w[0] > w[1] and s_[1] > s_[0], "winter leaves are bronze, summer leaves green")
    j = P.job_for(P.resolve("crowberry_heath", "autumn"), 3, "/L")
    check(j["patch"] == "crowberry_heath" and j["season"] == "autumn"
          and j["accents"] == ["dead", "drupe", "flower", "lichen"]
          and j["out_glb"] == "/L/crowberry_heath-autumn/crowberry_heath-autumn-s3.glb",
          "the job carries the patch, its season and the accent words")
    check(P.job_for(P.resolve("pine"), 1, "/L")["patch"] is None, "a tree's job carries no patch")
    P.PRESETS["_bogus"] = dict(P.PRESETS["crowberry_heath"], patch="nope")
    check(refused(P.resolve, "_bogus"), "a preset naming an unknown patch is refused")
    del P.PRESETS["_bogus"]
    check(refused(P.check_colors, {"accents": {"lichen": [2, 0, 0]}}), "an accent outside 0-1 is refused")
    check(ST.takes(P.PRESETS["crowberry_heath"]) == ["burnt", "regrowth", "ash-dusted"],
          "its states are §5.5's burnt, regrowth and ash-dusted")
    check(ST.habit_of(P.PRESETS["crowberry_heath"]) == "herb", "a heath mat is a herb to the states")
    check("crowberry_heath" not in P.KINDS.values(), "no scatter kind is mapped to it (placement is the caller's)")


def test_materials():
    fw, dw = P.FOLIAGE_WORDS, P.DROP_WORDS
    acc = sorted(Q.PATCHES["crowberry_heath"]["accents"])
    slots = {m: W.slot_of(m, fw, dw, acc) for m in Q.MATS}
    check(None not in slots.values(), "no patch material is dropped (no 'berry' in a name)")
    check(slots[Q.MAT_STEM] == 0 and slots[Q.MAT_LEAF] == 1, "stems are wood, leaves foliage")
    check(all(slots[m] == 2 + acc.index(w) for m, w in ((Q.MAT_LICHEN, "lichen"),
              (Q.MAT_DRUPE, "drupe"), (Q.MAT_FLOWER, "flower"), (Q.MAT_DEAD, "dead"))),
          "lichen, drupes, flowers and dead tips are accents, slot 2 + their index")
    check(W.slot_of("shader_durian", fw, dw, acc) is None, "fruit is still dropped with accents on")


def test_layout():
    budget = P.PRESETS["crowberry_heath"]["budget"]
    for seed in range(1, 9):
        Ls = {s: Q.layout("crowberry_heath", s, seed, budget) for s in P.SEASONS}
        check(all(L["tris"] <= budget for L in Ls.values()),
              "seed %d: every season's layout is under the %d-triangle budget" % (seed, budget))
        mats = {s: [M for _t, M in L["copies"]] for s, L in Ls.items()}
        check(all(mats[s] == mats["summer"] for s in P.SEASONS),
              "seed %d: one seed is the same mat in every season" % seed)
        L = Ls["summer"]
        p = L["params"]
        P0 = Q.PATCHES["crowberry_heath"]
        check(P0["radius_m"][0] <= p["radius_m"] <= P0["radius_m"][1]
              and len(L["copies"]) >= 30, "seed %d: radius in range and at least 30 copies" % seed)
        top = max(M[2][2] * Q.TEMPLATE_H for _t, M in L["copies"])
        check(0.05 < top < 0.3, "seed %d: the mat stands %.2f m, a low carpet" % (seed, top))
        n_lichen = sum(1 for t, _M in L["copies"] if t.startswith("cushion"))
        check(n_lichen > 0, "seed %d: lichen cushions in the gaps (%d)" % (seed, n_lichen))

    def count(season, mat):
        L = Q.layout("crowberry_heath", season, 1, budget)
        return sum(1 for V, F in L["templates"].values() for f in F if f[3] == mat)
    check(count("summer", Q.MAT_DRUPE) == 0 and count("autumn", Q.MAT_DRUPE) > count("winter", Q.MAT_DRUPE) > 0,
          "drupes in autumn, fewer through winter, none in summer")
    check(count("spring", Q.MAT_FLOWER) > 0 and count("summer", Q.MAT_FLOWER) == 0, "flowers in spring only")
    a = Q.layout("crowberry_heath", "summer", 1, budget)["params"]
    b = Q.layout("crowberry_heath", "summer", 2, budget)["params"]
    check(a["radius_m"] != b["radius_m"] and a["lean_deg"] != b["lean_deg"],
          "seeds vary the mat's size and lean")
    # the matrix is a rotation times a diagonal scale: Blender stores it exactly
    M = Q._matrix((1, 2, 0), 0.7, (0, 1, 0), 0.3, 1.2, 0.8)
    cols = [[M[i][j] for i in range(3)] for j in range(3)]
    norms = [math.sqrt(sum(c * c for c in col)) for col in cols]
    check(all(abs(n - e) < 1e-9 for n, e in zip(norms, (1.2, 1.2, 0.8))) and M[0][3] == 1,
          "a copy's matrix keeps its scale and location")


def test_sheet():
    ortho, res = P.sheet_frame([[2.0, 1.9, 0.2], [1.5, 1.4, 0.18]], elevation_deg=35)
    w_px = res[0] * (2.0 / ortho) if res[0] >= res[1] else res[1] * (2.0 / ortho)
    check(w_px <= res[0], "from 35 degrees up, the widest mat fits the frame")
    check(P.PRESETS["crowberry_heath"].get("sheet_elevation") == 35, "the preset's sheet looks down")
    refs = P.load_refs(os.path.join(P.REFS_DIR, "crowberry_heath.json"))
    check(len(refs) >= 4 and all(r["licence"].startswith("CC") for r in refs),
          "crowberry_heath cites at least four CC-licensed reference photos")


def main():
    test_recipe()
    test_materials()
    test_layout()
    test_sheet()
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
