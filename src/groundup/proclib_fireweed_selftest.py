#!/usr/bin/env python3
"""Selftest for proclib_fireweed.py: the fireweed stand, without Blender.

Checks every seed fits the preset's budget in every season, and that one seed is one stand in
every season (same stem feet). It checks the seasons show what they claim: flowers only in
summer, with the petals above the leaves; red leaves, split pods and seed fluff in autumn, the
dead leaves below the living ones; leafless grey-brown stalks in winter; new shoots through last
year's stalks in spring. It checks that stems stay on the ground and within the drawn height,
that every material lands in the slot it should, and that the patch path dispatches to the
module and the preset row resolves.
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL           # noqa: E402
import proclib_patch as PATCH  # noqa: E402
import proclib_fireweed as FW  # noqa: E402

FAILS = []
LEAVES = (FW.MAT_LEAF, FW.MAT_CRIMSON, FW.MAT_AMBER)


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def by_mat(V, F):
    """{material: (face count, mean centroid height)}."""
    acc = {}
    for f in F:
        z = (V[f[0]][2] + V[f[1]][2] + V[f[2]][2]) / 3.0
        n, s = acc.get(f[3], (0, 0.0))
        acc[f[3]] = (n + 1, s + z)
    return {m: (n, s / n) for m, (n, s) in acc.items()}


def count(m, *names):
    return sum(m.get(n, (0, 0.0))[0] for n in names)


def mean_z(m, *names):
    n = count(m, *names)
    return sum(m[x][0] * m[x][1] for x in names if x in m) / n if n else 0.0


def main():
    P = FW.PATCHES["fireweed"]
    for k in FW.REQUIRED:
        check(k in P, "fireweed misses %s" % k)
    for s in PL.SEASONS:
        check(s in P["seasons"] and s in P["colors"], "no season %s" % s)
        for k in FW.SEASON_KEYS:
            check(k in P["seasons"].get(s, {}), "%s misses season key %s" % (s, k))
    row = PL.PRESETS["fireweed"]
    check(row["patch"] == "fireweed" and row["factory"] == "proclib_patch", "preset row")
    check(row["habit"] == "herb" and row["season"] is True, "fireweed is a seasonal herb")
    check(row["states"] == ["burnt", "regrowth", "ash-dusted"], "the three states are burnt, regrowth, ash-dusted")
    check(PATCH.BUILDER_MODULES.get("fireweed") is FW, "patch path does not dispatch to it")
    budget = row["budget"]

    # slots: the living stem is wood (slot 0), every other face foliage or an accent of its own
    accents = list(P["accents"])
    for m in FW.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
        check(sum(1 for a in accents if a in m) <= 1, "%s holds two accent words" % m)
        foliage = any(w in m for w in PL.FOLIAGE_WORDS) or any(a in m for a in accents)
        check(foliage == (m != FW.MAT_STEM), "%s in the wrong slot" % m)
    for a in accents:
        check(any(a in m for m in FW.MATS), "accent %s names no material" % a)

    # colours: green summer, red autumn
    su, au = P["colors"]["summer"]["foliage"], P["colors"]["autumn"]["foliage"]
    check(su[1] > su[0] and su[1] > su[2], "summer leaves are not green")
    check(au[0] > 3 * au[1] and au[0] > 3 * au[2], "autumn leaves are not red")

    for seed in (1, 2, 3, 4):
        d = FW.draw(random.Random("fireweed/geometry/%d" % seed), P)
        feet = {}
        for s in PL.SEASONS:
            L = PATCH.layout("fireweed", s, seed, budget)
            check(L["tris"] <= budget, "s%d %s: %d tris over %d" % (seed, s, L["tris"], budget))
            V, F = L["templates"]["fireweed"]
            check(min(v[2] for v in V) >= -1e-9, "s%d %s below ground" % (seed, s))
            check(max(v[2] for v in V) <= d["height_m"] + 0.08,
                  "s%d %s taller than the stem and its tip" % (seed, s))
            fl = []
            FW.tile(P, d, s, seed, "fireweed", L["params"]["thin"], feet=fl)
            feet[s] = [f[0] for f in fl]
            check(len(fl) == d["stems"], "s%d %s stem count" % (seed, s))
            m = by_mat(V, F)
            if s == "summer":
                check(count(m, FW.MAT_PETAL) > 0, "s%d summer has no flowers" % seed)
                check(count(m, FW.MAT_FLUFF, FW.MAT_HUSK, FW.MAT_STALK) == 0,
                      "s%d summer has seed fluff, husks or stalks" % seed)
                check(count(m, FW.MAT_LEAF) > count(m, FW.MAT_CRIMSON, FW.MAT_DEAD),
                      "s%d summer is not mostly green" % seed)
                check(mean_z(m, FW.MAT_PETAL) > mean_z(m, *LEAVES),
                      "s%d summer flowers sit below the leaves" % seed)
            if s == "autumn":
                check(count(m, FW.MAT_PETAL) == 0, "s%d autumn has flowers" % seed)
                check(count(m, FW.MAT_FLUFF) > 0 and count(m, FW.MAT_POD) > 0,
                      "s%d autumn has no split pods and fluff" % seed)
                check(count(m, FW.MAT_HUSK) == 0, "s%d autumn pods are bleached" % seed)
                check(count(m, *LEAVES) > 0 and count(m, FW.MAT_DEAD) > 0,
                      "s%d autumn lacks living or dead leaves" % seed)
                check(mean_z(m, FW.MAT_DEAD) < mean_z(m, *LEAVES),
                      "s%d autumn's dead leaves are not the lowest" % seed)
                check(mean_z(m, FW.MAT_CRIMSON) < mean_z(m, FW.MAT_AMBER),
                      "s%d autumn crimson is not below amber" % seed)
                check(count(m, FW.MAT_STEM) > 0 and count(m, FW.MAT_STALK) == 0,
                      "s%d autumn stems are not living" % seed)
            if s == "winter":
                check(count(m, *LEAVES) == 0 and count(m, FW.MAT_STEM) == 0,
                      "s%d winter has living faces" % seed)
                check(count(m, FW.MAT_STALK) > 0 and count(m, FW.MAT_PETAL) == 0,
                      "s%d winter has no stalks, or has flowers" % seed)
                check(count(m, FW.MAT_HUSK) > 0 and count(m, FW.MAT_POD) == 0,
                      "s%d winter pods are not bleached husks" % seed)
            if s == "spring":
                check(count(m, FW.MAT_STALK) > 0 and count(m, FW.MAT_STEM) > 0,
                      "s%d spring lacks shoots through last year's stalks" % seed)
                check(count(m, FW.MAT_LEAF) > 0 and count(m, FW.MAT_PETAL, FW.MAT_FLUFF) == 0,
                      "s%d spring shoots are leafless, or the stand flowers or seeds" % seed)
                check(mean_z(m, *LEAVES) < 0.5 * d["height_m"],
                      "s%d spring shoots are as tall as the stand" % seed)
        check(all(feet[s] == feet["summer"] for s in PL.SEASONS), "s%d feet move by season" % seed)
    for s in PL.SEASONS:
        sc = P["seasons"][s]
        check(sc["broken"] == 0.0 or sc["stalk"], "%s breaks living stems" % s)
        check(sc["pod"] <= sc["flower"] <= 1.0, "%s raceme shares out of order" % s)
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_fireweed_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
