#!/usr/bin/env python3
"""Selftest for proclib_nilepalm.py and the Nile bank set's rows, without Blender.

The palms: every seed fits its budget and stands on the ground; one seed is one palm every time;
the materials sort into the slots the engine expects and none holds a drop word; a female seed
hangs fruit and a male seed none, and both sexes turn up over a dozen seeds. The date palm: its
first stems carry trunks and its suckers do not. The doum palm: the tallest stem forks into 2 to
2^forks crowns, some seed forks more than once, and the crowns stand apart. The rows: both palms
ride the patch path with no season and the ash-dusted state; the tamarisk is a sound
proclib_bush.py skeleton with the burnt and ash-dusted states; the site kit's date_palm,
doum_palm and tamarisk kinds draw from these presets.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL             # noqa: E402
import proclib_bush as BUSH      # noqa: E402
import proclib_patch as PATCH    # noqa: E402
import proclib_nilepalm as N     # noqa: E402

FAILS = []
SEEDS = range(1, 13)


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def mats(F):
    out = {}
    for f in F:
        out[f[3]] = out.get(f[3], 0) + 1
    return out


def materials():
    for m in N.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
    for m in (N.MAT_D_BARK, N.MAT_H_BARK):
        check("bark" in m and not any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 0 wood" % m)
    for m in (N.MAT_D_LEAF, N.MAT_D_STALK, N.MAT_D_DEAD, N.MAT_D_DRUPE,
              N.MAT_H_LEAF, N.MAT_H_STALK, N.MAT_H_DEAD, N.MAT_H_DRUPE):
        check(any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 1 foliage" % m)
    for key, P in N.PATCHES.items():
        for k in N.RANGES[P["builder"]] + N.REQUIRED_COMMON:
            check(k in P, "%s misses %s" % (key, k))
        check(PATCH.BUILDER_MODULES.get(P["builder"]) is N, "%s: builder not registered" % key)
        for m in N.MATS:
            check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)


def rows():
    for key in ("date_palm", "doum_palm"):
        row = PL.PRESETS[key]
        check(row["patch"] == key and row["factory"] == "proclib_patch", "%s row" % key)
        check(row["season"] is False, "%s should take no season" % key)
        check(row["states"] == ["ash-dusted"], "%s states %r" % (key, row["states"]))
        check(PL.resolve(key)["colors"]["accents"].get("drupe"), "%s has no drupe accent" % key)
    tam = PL.PRESETS["tamarisk"]
    check(tam["factory"] == "BushFactory" and tam["bush"] == "tamarix", "tamarisk row")
    check(tam["states"] == ["burnt", "ash-dusted"], "tamarisk states %r" % tam["states"])
    check(not BUSH.check(BUSH.PARAMS["tamarix"]), "tamarix skeleton: %s" % BUSH.check(BUSH.PARAMS["tamarix"]))
    check(PL.resolve("tamarisk")["season"] is None, "tamarisk should take no season")
    for kind in ("date_palm", "doum_palm", "tamarisk"):
        check(PL.KINDS.get(kind) == kind, "kind %s draws %r" % (kind, PL.KINDS.get(kind)))


def date_palms():
    key, P = "date_palm", N.PATCHES["date_palm"]
    budget = PL.PRESETS[key]["budget"]
    sexes = set()
    for seed in SEEDS:
        L = PATCH.layout(key, "summer", seed, budget)
        d = L["params"]
        sexes.add(d["sex"])
        check(L["tris"] <= budget, "date s%d: %d over %d" % (seed, L["tris"], budget))
        V, F = L["templates"]["palm"]
        check(min(v[2] for v in V) >= -1e-9, "date s%d below ground" % seed)
        check(8.0 <= L["height_m"] <= 24.0, "date s%d height %.1f m" % (seed, L["height_m"]))
        m = mats(F)
        check(m.get(N.MAT_D_BARK, 0) > 0 and m.get(N.MAT_D_LEAF, 0) > 0, "date s%d lacks trunk or leaf" % seed)
        check(bool(m.get(N.MAT_D_DRUPE)) == (d["sex"] == "female"), "date s%d fruit vs sex" % seed)
        feet = []
        V2, F2 = N.date_palm(P, d, "summer", seed, key, d["pinnae_used"], feet=feet)
        check(len(F2) == len(F) and V2[:50] == V[:50], "date s%d is not deterministic" % seed)
        check(len(feet) == d["stems"] + d["suckers"], "date s%d stem count" % seed)
        check(sum(1 for b, t in feet if t[2] > 0.5) == d["stems"], "date s%d trunked stems" % seed)
    check(sexes == {"female", "male"}, "date palm sexes over %d seeds: %s" % (len(SEEDS), sexes))


def doum_palms():
    key, P = "doum_palm", N.PATCHES["doum_palm"]
    budget = PL.PRESETS[key]["budget"]
    sexes, most = set(), 0
    for seed in SEEDS:
        L = PATCH.layout(key, "summer", seed, budget)
        d = L["params"]
        sexes.add(d["sex"])
        check(L["tris"] <= budget, "doum s%d: %d over %d" % (seed, L["tris"], budget))
        V, F = L["templates"]["palm"]
        check(min(v[2] for v in V) >= -1e-9, "doum s%d below ground" % seed)
        check(7.0 <= L["height_m"] <= 20.0, "doum s%d height %.1f m" % (seed, L["height_m"]))
        m = mats(F)
        check(m.get(N.MAT_H_BARK, 0) > 0 and m.get(N.MAT_H_LEAF, 0) > 0, "doum s%d lacks trunk or leaf" % seed)
        check(bool(m.get(N.MAT_H_DRUPE)) == (d["sex"] == "female"), "doum s%d fruit vs sex" % seed)
        feet = []
        V2, F2 = N.doum_palm(P, d, "summer", seed, key, d["segments_used"], feet=feet)
        check(len(F2) == len(F) and V2[:50] == V[:50], "doum s%d is not deterministic" % seed)
        check(len(feet) == d["stems"] + d["suckers"], "doum s%d stem count" % seed)
        base, tip, n = feet[0]
        check(2 <= n <= 2 ** d["forks"], "doum s%d: %d crowns from %d forks" % (seed, n, d["forks"]))
        most = max(most, n)
        check(all(c == 0 for _, _, c in feet[d["stems"]:]), "doum s%d: a sucker has a crown" % seed)
    check(most >= 3, "no doum seed forked more than once (most crowns %d)" % most)
    check(sexes == {"female", "male"}, "doum palm sexes over %d seeds: %s" % (len(SEEDS), sexes))
    # The crowns of one forked stem stand apart: a fork that folded back on itself would put two
    # crowns on one spot.
    crowns = []
    d = N.draw(N.random.Random("doum_palm/geometry/1"), P)
    N.doum_branch([], [], (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 4.0, 3.0, 0.3, 2, 0, (1.0, 0.0, 0.0),
                  28.0, N.random.Random(7), crowns)
    tips = [c[0] for c in crowns]
    check(len(tips) >= 2, "doum_branch with 2 forks made %d crowns" % len(tips))
    gap = min(math.dist(a, b) for i, a in enumerate(tips) for b in tips[i + 1:]) if len(tips) > 1 else 0
    check(gap > 0.8, "two doum crowns %.2f m apart" % gap)
    check(all(t[2] > 5.0 for t in tips), "a doum crown below its first fork")
    check(d["forks"] >= 1, "drawn forks %r" % d["forks"])


def main():
    materials()
    rows()
    date_palms()
    doum_palms()
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_nilepalm_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
