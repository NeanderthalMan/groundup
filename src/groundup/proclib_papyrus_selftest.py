#!/usr/bin/env python3
"""Selftest for proclib_papyrus.py and the papyrus preset.

    python3 proclib_papyrus_selftest.py

Pure Python: the layouts, budget, seasons, materials and the reference list, with no Blender.
Kept apart from the other proclib selftests, which sibling presets edit at the same time.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib as P              # noqa: E402
import proclib_papyrus as U      # noqa: E402
import proclib_patch as Q        # noqa: E402
import proclib_infinigen as E    # noqa: E402  (stdlib at import time)

FAILS = []
NAME = "papyrus"


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def test_recipe():
    r = P.resolve(NAME)
    check(r["patch"] == NAME and r["season"] == "summer" and not r["overrides"],
          "papyrus is a seasonal patch preset with no TreeFactory override")
    check(r["states"] == ["ash-dusted"], "papyrus takes the one state its preset lists")
    check(Q.PATCHES[NAME]["builder"] == "umbel", "papyrus is registered on the patch path as an umbel")
    check(all(k in U.PATCHES[NAME] for k in U.REQUIRED), "papyrus defines every required key")
    check(all(m in Q.ALL_MATS for m in U.MATS), "the patch builder knows every papyrus material")
    for s in P.SEASONS:
        c = P.resolve(NAME, s)["colors"]
        check(c["foliage"] == U.PATCHES[NAME]["colors"][s]["foliage"]
              and sorted(c["accents"]) == sorted(U.PATCHES[NAME]["accents"]),
              "%s: colours and accents come from the papyrus module" % s)


def test_materials():
    acc = sorted(U.PATCHES[NAME]["accents"])
    slots = {m: E.slot_of(m, P.FOLIAGE_WORDS, P.DROP_WORDS, acc) for m in U.MATS}
    check(None not in slots.values(), "no papyrus material is dropped")
    check(slots[U.MAT_CULM] == 1, "the living culm is foliage (slot 1)")
    for m, w in ((U.MAT_UMBEL, "umbel"), (U.MAT_SHEATH, "sheath"), (U.MAT_SPIKELET, "spikelet"),
                 (U.MAT_DEAD, "dead")):
        check(slots[m] == 2 + acc.index(w), "%s gets its own accent material" % m)
    for m in U.MATS:
        check(sum(w in m for w in acc) <= 1, "material %s names at most one accent" % m)


def test_layout():
    budget = P.PRESETS[NAME]["budget"]
    P0 = U.PATCHES[NAME]
    for seed in range(1, 5):
        Ls = {s: Q.layout(NAME, s, seed, budget) for s in P.SEASONS}
        check(all(L["tris"] <= budget for L in Ls.values()),
              "seed %d: every season under the %d-triangle budget (%s)"
              % (seed, budget, ", ".join(str(L["tris"]) for L in Ls.values())))
        check(all(len(L["copies"]) == 1 for L in Ls.values()), "seed %d: one clump" % seed)
        feet = {}
        for s, L in Ls.items():
            feet[s] = []
            U.clump(P0, L["params"], s, seed, NAME, L["params"]["thin"], feet[s])
        check(len(feet["summer"]) == Ls["summer"]["params"]["culms"]
              and all(feet[s] == feet["summer"] for s in P.SEASONS),
              "seed %d: the culms stand in the same places in every season" % seed)
        V = Ls["summer"]["templates"]["clump"][0]
        top = max(v[2] for v in V)
        H = Ls["summer"]["params"]["height_m"]
        check(min(v[2] for v in V) >= 0.0, "seed %d: nothing below the ground" % seed)
        check(P0["height_m"][0] <= H <= P0["height_m"][1] and 0.7 * H < top < 1.2 * H,
              "seed %d: %.2f m tallest culm, %.2f m to the highest point" % (seed, H, top))

    def count(season, mat, seed=1):
        L = Q.layout(NAME, season, seed, budget)
        return sum(1 for f in L["templates"]["clump"][1] if f[3] == mat)
    check(all(count(s, U.MAT_UMBEL) > 0 and count(s, U.MAT_SHEATH) > 0 for s in P.SEASONS),
          "every season has green heads and brown sheaths (evergreen)")
    check(count("winter", U.MAT_DEAD) > count("summer", U.MAT_DEAD),
          "more dead culms in winter than in summer")
    spk = {s: sum(count(s, U.MAT_SPIKELET, seed) for seed in (1, 2)) for s in P.SEASONS}
    check(spk["autumn"] == max(spk.values()) and spk["spring"] < spk["summer"],
          "spikelets peak in autumn, fewer in spring than summer (%s)" % spk)
    a, b = Q.layout(NAME, "summer", 1, budget)["params"], Q.layout(NAME, "summer", 2, budget)["params"]
    check(a["height_m"] != b["height_m"] and a["lean_deg"] != b["lean_deg"]
          and a["ray_m"] != b["ray_m"], "seeds vary height, lean and crown")
    L = Q.layout(NAME, "autumn", 1, 6000)
    check(L["tris"] <= 6000 and L["params"]["thin"] < 1.0, "a 6,000-triangle budget thins the heads to fit")


def test_refs():
    refs = P.load_refs(os.path.join(P.REFS_DIR, "%s.json" % NAME))
    check(len(refs) >= 4 and all(r["licence"] and r["licence_url"] for r in refs),
          "papyrus cites at least four licensed reference photos (%d)" % len(refs))


def main():
    test_recipe()
    test_materials()
    test_layout()
    test_refs()
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
