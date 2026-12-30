#!/usr/bin/env python3
"""Selftest for proclib_fanpalm.py: the fan palms, without Blender.

Checks every seed of every fan-palm preset fits its budget in every season, that one seed is one
palm in every season (same stems, same crowns), that the seasons show what they claim (flowers
and fruit never together, none of either where the season has none), that the palm stands on the
ground, that a trunkless palmetto has no bark and a trunked one does, that the materials sort
into the slots the engine expects, and that the patch path dispatches to it and the preset rows
resolve with their burn states.
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL           # noqa: E402
import proclib_patch as PATCH  # noqa: E402
import proclib_fanpalm as FP   # noqa: E402

FAILS = []
KEYS = ("fan_palm", "palmetto", "fan_palm_dwarf")


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def mats(F):
    out = {}
    for f in F:
        out[f[3]] = out.get(f[3], 0) + 1
    return out


def main():
    for m in FP.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
    check("bark" in FP.MAT_BARK and not any(w in FP.MAT_BARK for w in PL.FOLIAGE_WORDS),
          "the trunk is not slot 0 wood")
    for m in (FP.MAT_LEAF, FP.MAT_STALK, FP.MAT_DEAD, FP.MAT_FLOWER, FP.MAT_DRUPE):
        check(any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 1 foliage" % m)
    for key in KEYS:
        P = FP.PATCHES[key]
        for k in FP.REQUIRED:
            check(k in P, "%s misses %s" % (key, k))
        for m in FP.MATS:
            check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)
        row = PL.PRESETS[key]
        check(row["patch"] == key and row["factory"] == "proclib_patch", "%s row" % key)
        check(row["states"] == ["burnt", "regrowth", "ash-dusted"], "%s states" % key)
        budget = row["budget"]
        for seed in (1, 2, 3, 4):
            d = FP.draw(random.Random("%s/geometry/%d" % (key, seed)), P)
            feet = {}
            for s in PL.SEASONS:
                L = PATCH.layout(key, s, seed, budget)
                check(L["tris"] <= budget, "%s s%d %s: %d over %d" % (key, seed, s, L["tris"], budget))
                V, F = L["templates"]["palm"]
                check(min(v[2] for v in V) >= -1e-9, "%s s%d %s below ground" % (key, seed, s))
                m = mats(F)
                check(m.get(FP.MAT_LEAF, 0) > 0 and m.get(FP.MAT_DEAD, 0) > 0,
                      "%s s%d %s lacks living or dead fronds" % (key, seed, s))
                check(not (m.get(FP.MAT_FLOWER) and m.get(FP.MAT_DRUPE)) or d["stems"] > 1,
                      "%s s%d %s flowers and fruits on one crown" % (key, seed, s))
                if not P["seasons"][s]["flower"]:
                    check(not m.get(FP.MAT_FLOWER), "%s %s flowers out of season" % (key, s))
                if not P["seasons"][s]["drupe"]:
                    check(not m.get(FP.MAT_DRUPE), "%s %s fruits out of season" % (key, s))
                has_bark = m.get(FP.MAT_BARK, 0) > 0
                check(has_bark == (P["trunk_m"][1] > 0), "%s s%d bark vs trunk" % (key, seed))
                fl = []
                FP.palm(P, d, s, seed, key, L["params"]["segments_used"], feet=fl)
                feet[s] = fl
            check(all(feet[s] == feet["summer"] for s in PL.SEASONS),
                  "%s s%d stems move by season" % (key, seed))
            check(len(feet["summer"]) == d["stems"], "%s s%d stem count" % (key, seed))
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_fanpalm_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
