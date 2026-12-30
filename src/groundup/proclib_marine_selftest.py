#!/usr/bin/env python3
"""Selftest for proclib_marine.py: the seagrass and kelp tiles, without Blender.

Checks both preset rows resolve through the patch path, every seed fits its budget in every
season it has, one seed is one stand in every season (same feet), nothing goes below the sea
floor, the seasons show what they claim (spring collars of last year's blade, autumn fouling,
winter storm stubs, no fouling in spring), the seagrass carries both its species and its crusted
tips, the material names sort into the slots the engine expects, and neither preset has a state.
"""
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL           # noqa: E402
import proclib_patch as PATCH  # noqa: E402
import proclib_marine as M     # noqa: E402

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
    t0 = time.time()
    for m in M.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
    for m in (M.KP_STIPE, M.KP_HAPTERA):
        check(not any(w in m for w in PL.FOLIAGE_WORDS), "%s should be slot 0 (wood)" % m)
    for m in M.SG_MATS + (M.KP_LEAF, M.KP_OLD, M.KP_FOULED, M.KP_EPI):
        check(any(w in m for w in PL.FOLIAGE_WORDS), "%s is not foliage" % m)
    for name, seasons in (("seagrass_meadow", ("summer",)), ("kelp_forest", PL.SEASONS),
                          ("rockweed_low", ("summer",)), ("rockweed_high", ("summer",))):
        P = M.PATCHES[name]
        for k in M.REQUIRED + M.RANGES[P["builder"]]:
            check(k in P, "%s misses %s" % (name, k))
        check(tuple(P["seasons"]) == tuple(seasons), "%s seasons" % name)
        for m in M.MATS:
            check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)
        row = PL.PRESETS[name]
        check(row["patch"] == name and row["factory"] == "proclib_patch", "%s row" % name)
        check(row["states"] == [], "%s: the burn leaves it untouched, so no states" % name)
        check(bool(row.get("season")) == (len(seasons) > 1), "%s season flag" % name)
        budget = row["budget"]
        for seed in (1, 2, 3, 4):
            d = M.draw(random.Random("%s/geometry/%d" % (P.get("family", name), seed)), P)
            feet = {}
            for s in seasons:
                L = PATCH.layout(name, s, seed, budget)
                check(L["tris"] <= budget, "%s s%d %s: %d tris over %d"
                      % (name, seed, s, L["tris"], budget))
                check(L["tris"] >= 0.4 * budget, "%s s%d %s: %d tris, under 40%% of the budget"
                      % (name, seed, s, L["tris"]))
                V, F = L["templates"][name]
                check(min(v[2] for v in V) >= -1e-9, "%s s%d %s below the floor" % (name, seed, s))
                fl = []
                M.tile(P, d, s, seed, name, L["params"]["thin"], fl)
                feet[s] = fl
                m = mats(F)
                if name == "seagrass_meadow":
                    check(m.get(M.SG_LEAF, 0) > 0 and m.get(M.SG_TIP, 0) > 0,
                          "s%d: turtle grass without leaves or crusted tips" % seed)
                    check(L["height_m"] <= 1.4 * d["leaf_m"] * 1.25 * 1.15,
                          "s%d meadow taller than its longest leaf" % seed)
                    continue
                if P["builder"] == "weed":
                    check(all(m.get(x, 0) > 0 for x in (M.RW_LEAF, M.RW_BLADDER, M.RW_DISC)),
                          "%s s%d: no straps, bladders or holdfasts" % (name, seed))
                    check(m.get(M.RW_TIP, 0) > 0, "%s s%d: no receptacles" % (name, seed))
                    if P["tide"] == "low":
                        check(L["height_m"] <= 0.2, "%s s%d: low tide stands %.2f m"
                              % (name, seed, L["height_m"]))
                    else:
                        check(L["height_m"] >= 0.25, "%s s%d: high tide only %.2f m"
                              % (name, seed, L["height_m"]))
                    continue
                if s == "spring":
                    check(m.get(M.KP_OLD, 0) > 0, "s%d spring has no collar of last year's" % seed)
                    check(m.get(M.KP_FOULED, 0) == 0, "s%d spring is fouled" % seed)
                if s == "summer":
                    check(m.get(M.KP_LEAF, 0) > m.get(M.KP_OLD, 0), "s%d summer mostly old" % seed)
                check(m.get(M.KP_STIPE, 0) > 0 and m.get(M.KP_HAPTERA, 0) > 0,
                      "s%d %s no stipes or holdfasts" % (seed, s))
            check(all(feet[s] == feet[seasons[0]] for s in seasons),
                  "%s s%d feet move by season" % (name, seed))
    # one seed is one stand in both tides: the same plants at the same feet
    for seed in (1, 2, 3, 4):
        ft = []
        for tide in ("rockweed_low", "rockweed_high"):
            P = M.PATCHES[tide]
            d = M.draw(random.Random("rockweed/geometry/%d" % seed), P)
            f = []
            M.tile(P, d, "summer", seed, tide, 1.0, f)
            ft.append(f)
        check(ft[0] == ft[1], "rockweed s%d: the tides are different stands" % seed)
    # over the four seeds the autumn stand is fouled and the winter one torn somewhere
    au = sum(mats(PATCH.layout("kelp_forest", "autumn", s, PL.PRESETS["kelp_forest"]["budget"])["templates"]["kelp_forest"][1])
             .get(M.KP_FOULED, 0) for s in (1, 2, 3, 4))
    check(au > 0, "no autumn fouling in four seeds")
    P = M.PATCHES["kelp_forest"]
    check(P["seasons"]["winter"]["torn"] > P["seasons"]["summer"]["torn"], "winter tears most")
    check(all(not P["seasons"][s]["collar"] for s in ("summer", "autumn", "winter")),
          "a collar outside spring")
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_marine_selftest (%.1f s)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
