#!/usr/bin/env python3
"""Selftest for proclib_reed.py: the reedbed tile, without Blender.

Checks every seed fits the preset's budget in every season, that one seed is one stand in every
season (same culm feet), that the seasons show what they claim (bloom plumes only in summer, straw
culms and no living leaves in winter, new green shoots only in spring, snapped culms only on
straw), that culms stay within the drawn height and on the ground, and that the patch path
dispatches to it and the preset row resolves.
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL           # noqa: E402
import proclib_patch as PATCH  # noqa: E402
import proclib_reed as R       # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def mats(F):
    out = {}
    for f in F:
        out[f[3]] = out.get(f[3], 0) + 1
    return out


def main():
    P = R.PATCHES["reedbed"]
    for k in R.REQUIRED:
        check(k in P, "reedbed misses %s" % k)
    row = PL.PRESETS["reedbed"]
    check(row["patch"] == "reedbed" and row["factory"] == "proclib_patch", "preset row")
    check(row["states"] == ["burnt", "regrowth", "ash-dusted"], "the three states are burnt, regrowth, ash-dusted")
    budget = row["budget"]
    for m in R.MATS:
        check("reed" in m and any(w in m for w in PL.FOLIAGE_WORDS), "%s is not foliage" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)
    for seed in (1, 2, 3, 4):
        d = R.draw(random.Random("reedbed/geometry/%d" % seed), P)
        feet = {}
        for s in PL.SEASONS:
            L = PATCH.layout("reedbed", s, seed, budget)
            check(L["tris"] <= budget, "s%d %s: %d tris over %d" % (seed, s, L["tris"], budget))
            V, F = L["templates"]["reedbed"]
            check(min(v[2] for v in V) >= -1e-9, "s%d %s below ground" % (seed, s))
            check(max(v[2] for v in V) <= d["height_m"] + d["plume_m"] + 0.05,
                  "s%d %s taller than culm and plume" % (seed, s))
            fl = []
            R.tile(P, d, s, seed, "reedbed", L["params"]["thin"], feet=fl)
            feet[s] = [f[0] for f in fl]
            m = mats(F)
            if s == "summer":
                check(m.get(R.MAT_BLOOM, 0) > 0 and m.get(R.MAT_PLUME, 0) == 0, "summer plumes")
                check(m.get(R.MAT_STRAW, 0) == 0, "summer has straw culms")
            else:
                check(m.get(R.MAT_BLOOM, 0) == 0 and m.get(R.MAT_PLUME, 0) > 0, "%s plumes" % s)
            if s == "winter":
                check(m.get(R.MAT_LIVE, 0) == 0, "winter has living faces")
                check(m.get(R.MAT_STRAW, 0) > 0, "winter has no straw")
            if s == "spring":
                check(m.get(R.MAT_LIVE, 0) > 0 and m.get(R.MAT_STRAW, 0) > 0,
                      "spring lacks shoots through straw")
        check(all(feet[s] == feet["summer"] for s in PL.SEASONS), "s%d feet move by season" % seed)
    # snapped culms only where the season makes straw
    for s in PL.SEASONS:
        sc = P["seasons"][s]
        check(sc["broken"] == 0.0 or sc["straw"], "%s breaks living culms" % s)
        check(sc["plume"] in R.PLUMES, "%s plume kind" % s)
    # a culm cures from the bottom up: the dead leaves of one culm sit lower than the living
    # (the order once ran the other way and the top leaves died first)
    import random as _r
    pts = [(0.0, 0.0, 2.0 * i / 8) for i in range(9)]
    zs = {True: [], False: []}
    for sd in range(20):
        V, F = [], []
        R.leaves(V, F, _r.Random(sd), pts, 12, 0.4, 0.02, 0.0, 0.3, 0.55, 1.0, "reed_live")
        for f in F:
            zs[f[3] == R.MAT_DEAD].append(V[f[0]][2])
    check(zs[True] and zs[False], "dying-order case drew no dead or no living leaves")
    if zs[True] and zs[False]:
        md, ml = sum(zs[True]) / len(zs[True]), sum(zs[False]) / len(zs[False])
        check(md < ml, "dead leaves average %.2f m, above the living %.2f m" % (md, ml))
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_reed_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
