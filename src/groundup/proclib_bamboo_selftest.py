#!/usr/bin/env python3
"""Selftest for proclib_bamboo.py: bamboo and rattan, without Blender.

Checks every seed of both presets fits its budget and stands on the ground, that one seed is one
plant every time (the layout is deterministic), that a bamboo clump has living culms with leaves,
dead culms and shoots, and a narrow foot, that a rattan's climbing stems stay close round the host
column they climb and never pass through it above the clump, that the materials sort into the
slots the engine expects, and that the patch path dispatches to it and the preset rows resolve
with their burn states and no season.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL             # noqa: E402
import proclib_patch as PATCH    # noqa: E402
import proclib_bamboo as BB      # noqa: E402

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
    for m in BB.MATS:
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
    for m in (BB.MAT_CULM, BB.MAT_BRANCH, BB.MAT_CANE):
        check(not any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 0 wood" % m)
    for m in (BB.MAT_BLEAF, BB.MAT_RLEAF, BB.MAT_RSTALK, BB.MAT_RDEAD):
        check(any(w in m for w in PL.FOLIAGE_WORDS), "%s is not slot 1 foliage" % m)
    states = {"bamboo": ["regrowth", "ash-dusted"], "rattan": ["ash-dusted"]}
    for key in ("bamboo", "rattan"):
        P = BB.PATCHES[key]
        for k in BB.REQUIRED + BB.RANGES[key]:
            check(k in P, "%s misses %s" % (key, k))
        for m in BB.MATS:
            check(sum(1 for a in P["accents"] if a in m) <= 1, "%s holds two accent words" % m)
        row = PL.PRESETS[key]
        check(row["patch"] == key and row["factory"] == "proclib_patch", "%s row" % key)
        check(row["states"] == states[key], "%s states %s" % (key, row["states"]))
        check(row["season"] is False, "%s should take no season (the wet tropics are aseasonal)" % key)
    for seed in range(1, 13):
        b = PL.PRESETS["bamboo"]["budget"]
        L = PATCH.layout("bamboo", "summer", seed, b)
        d = L["params"]
        V, F = L["templates"]["plant"]
        check(L["tris"] <= b, "bamboo s%d: %d over %d" % (seed, L["tris"], b))
        check(min(v[2] for v in V) >= -1e-9, "bamboo s%d below ground" % seed)
        check(8.0 <= L["height_m"] <= 20.0, "bamboo s%d height %.1f m" % (seed, L["height_m"]))
        m = mats(F)
        for mat in (BB.MAT_CULM, BB.MAT_BRANCH, BB.MAT_BLEAF, BB.MAT_BDEAD, BB.MAT_SHEATH):
            check(m.get(mat, 0) > 0, "bamboo s%d lacks %s" % (seed, mat))
        check(m[BB.MAT_BLEAF] > 0.25 * len(F), "bamboo s%d: leaves are %d of %d triangles"
              % (seed, m[BB.MAT_BLEAF], len(F)))
        feet = []
        V2, F2 = BB.bamboo(BB.PATCHES["bamboo"], d, "summer", seed, "bamboo", d["leaves_used"],
                           feet=feet)
        check(len(F2) == len(F) and V2[:50] == V[:50], "bamboo s%d is not deterministic" % seed)
        check(len(feet) == d["culms"], "bamboo s%d culm count" % seed)
        foot = max(math.hypot(f[0][0], f[0][1]) for f in feet)
        check(foot <= 1.1 * BB.PATCHES["bamboo"]["clump_r_m"][1],
              "bamboo s%d foot %.2f m wide" % (seed, foot))
        b = PL.PRESETS["rattan"]["budget"]
        L = PATCH.layout("rattan", "summer", seed, b)
        d = L["params"]
        V, F = L["templates"]["plant"]
        check(L["tris"] <= b, "rattan s%d: %d over %d" % (seed, L["tris"], b))
        check(min(v[2] for v in V) >= -1e-9, "rattan s%d below ground" % seed)
        m = mats(F)
        for mat in (BB.MAT_CANE, BB.MAT_RLEAF, BB.MAT_RSTALK, BB.MAT_RDEAD):
            check(m.get(mat, 0) > 0, "rattan s%d lacks %s" % (seed, mat))
        feet = []
        V2, F2 = BB.rattan(BB.PATCHES["rattan"], d, "summer", seed, "rattan", d["pinnae_used"],
                           feet=feet)
        check(len(F2) == len(F) and V2[:50] == V[:50], "rattan s%d is not deterministic" % seed)
        check(len(feet) == d["stems"], "rattan s%d stem count" % seed)
        check(max(t[2] for f, t in feet) >= 0.9 * d["climb_m"], "rattan s%d never climbs" % seed)
        # The cane above the clump hugs the host column: never inside it, never far off it.
        rh = d["host_r_m"]
        lean = math.tan(math.radians(d["lean_deg"]))
        for f in F:
            if f[3] != BB.MAT_CANE:
                continue
            for i in f[:3]:
                x, y, z = V[i]
                if z < 3.5:
                    continue
                r = math.hypot(x, y)
                check(r >= rh - lean * z - 0.02 and r <= rh + lean * z + 0.3,
                      "rattan s%d cane at %.2f m off the axis, %.1f m up (host %.2f m)"
                      % (seed, r, z, rh))
                break
    if FAILS:
        for f in FAILS[:40]:
            print("FAIL", f)
        return 1
    print("ok proclib_bamboo_selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
