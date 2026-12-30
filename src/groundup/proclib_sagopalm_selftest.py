#!/usr/bin/env python3
"""Selftest for proclib_sagopalm.py: the sago palm, without Blender.

Checks every seed fits its budget, that the clump stands on the ground with a trunk and suckers,
that one seed is one clump every time (the layout is deterministic), that the stage decides the
inflorescence (flowers only on a flowering clump, fruit only on a fruiting one, neither on a
vegetative one), that the stage draw gives every stage over enough seeds, that the materials sort
into the slots the engine expects, and that the patch path dispatches to it and the preset row
resolves with its burn states and no season.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL             # noqa: E402
import proclib_patch as PATCH    # noqa: E402
import proclib_sagopalm as SP    # noqa: E402

FAILS = []
KEY = "sago_palm"


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def mats(F):
    out = {}
    for f in F:
        out[f[3]] = out.get(f[3], 0) + 1
    return out


def main():
    for m in SP.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
    check("bark" in SP.MAT_BARK and not any(w in SP.MAT_BARK for w in PL.FOLIAGE_WORDS),
          "the trunk is not slot 0 wood")
    for m in (SP.MAT_LEAF, SP.MAT_STALK, SP.MAT_DEAD, SP.MAT_FLOWER, SP.MAT_DRUPE):
        check(any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 1 foliage" % m)
    P = SP.PATCHES[KEY]
    for k in SP.REQUIRED:
        check(k in P, "%s misses %s" % (KEY, k))
    for m in SP.MATS:
        check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)
    row = PL.PRESETS[KEY]
    check(row["patch"] == KEY and row["factory"] == "proclib_patch", "%s row" % KEY)
    check(row["states"] == ["ash-dusted", "salt-killed"], "%s states" % KEY)
    check(row["season"] is False, "%s should take no season (the wet tropics are aseasonal)" % KEY)
    budget = row["budget"]
    stages = set()
    for seed in range(1, 21):
        L = PATCH.layout(KEY, "summer", seed, budget)
        d = L["params"]
        stages.add(d["stage"])
        check(L["tris"] <= budget, "s%d: %d over %d" % (seed, L["tris"], budget))
        V, F = L["templates"]["palm"]
        check(min(v[2] for v in V) >= -1e-9, "s%d below ground" % seed)
        check(6.0 <= L["height_m"] <= 25.0, "s%d height %.1f m" % (seed, L["height_m"]))
        m = mats(F)
        check(m.get(SP.MAT_BARK, 0) > 0 and m.get(SP.MAT_LEAF, 0) > 0, "s%d lacks trunk or leaf" % seed)
        check(m.get(SP.MAT_DEAD, 0) > 0, "s%d has no dead fronds" % seed)
        check(bool(m.get(SP.MAT_FLOWER)) == (d["stage"] == "flowering"), "s%d flowers vs stage" % seed)
        check(bool(m.get(SP.MAT_DRUPE)) == (d["stage"] == "fruiting"), "s%d fruit vs stage" % seed)
        feet = []
        V2, F2 = SP.clump(P, d, "summer", seed, KEY, d["pinnae_used"], feet=feet)
        check(len(F2) == len(F) and V2[:50] == V[:50], "s%d is not deterministic" % seed)
        check(len(feet) == d["stems"] + d["suckers"], "s%d stem count" % seed)
        check(sum(1 for b, t in feet if t[2] > 0.5) == d["stems"], "s%d trunked stems" % seed)
    check(stages == {"vegetative", "flowering", "fruiting"}, "stages over 20 seeds: %s" % stages)
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_sagopalm_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
