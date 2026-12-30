#!/usr/bin/env python3
"""Selftest for proclib_crop.py: the four crop plots, without Blender.

Checks every plot's seeds fit its preset's budget in every season; one seed is one plot in every
season (the same plant feet); the plot sits on z = 0; the seasons show what the module says
(ears only on the ripe cereal and no ears in the autumn stubble, the paddy drained and partly cut
in autumn and flooded in winter, the New World garden's red chillies, gourds and open cotton in
autumn, the spice garden's red spikes and dying tops in autumn); every material is a slot
material or one of its entry's accents, with one accent word and no drop word; the
biogeography rules hold (no Old World crop in the Americas, no New World crop in Sundaland); and
the patch path dispatches here and every preset row resolves.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL           # noqa: E402
import proclib_patch as PATCH  # noqa: E402
import proclib_crop as C       # noqa: E402

FAILS = []
SEEDS = (1, 2, 3)


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def mats(F):
    out = {}
    for f in F:
        out[f[3]] = out.get(f[3], 0) + 1
    return out


def main():
    check(set(C.PATCHES) == {"cereal_terrace", "rice_paddy", "nw_garden", "spice_garden"},
          "the four crop plots")
    for m in C.MATS:
        check(not any(w in m for w in PL.DROP_WORDS), "%s holds a drop word" % m)
        check(m in PATCH.ALL_MATS, "%s missing from the patch path's ALL_MATS" % m)
    # the biogeography rules
    check(not C.allowed("barley", "americas") and not C.allowed("chili", "sundaland")
          and not C.allowed("papaya", "sundaland") and C.allowed("bean", "americas"),
          "allowed() keeps each crop to the regions it grew in")
    for name, P in C.PATCHES.items():
        for k in C.REQUIRED:
            check(k in P, "%s misses %s" % (name, k))
        check(P["region"] in C.REGIONS, "%s region" % name)
        bad = [c for c in P["crops"] if not C.allowed(c, P["region"])]
        check(not bad, "%s grows %s, not allowed in %s" % (name, bad, P["region"]))
        check(set(P["seasons"]) == set(PL.SEASONS), "%s has a state for every season" % name)
        check(all(s["stage"] in C.STAGES[P["plot"]] for s in P["seasons"].values()),
              "%s names an unknown stage" % name)
        for w in P["accents"]:
            check(sum(1 for a in P["accents"] if a in w) == 1, "%s accent %s overlaps" % (name, w))
        row = PL.PRESETS[name]
        check(row["patch"] == name and row["factory"] == "proclib_patch" and row["season"],
              "%s preset row" % name)
        for s in PL.SEASONS:
            r = PL.resolve(name, s)
            check(set(r["colors"]["accents"]) == set(P["accents"]), "%s %s accents" % (name, s))
        budget = row["budget"]
        for seed in SEEDS:
            feet = {}
            for s in PL.SEASONS:
                L = PATCH.layout(name, s, seed, budget)
                check(L["tris"] <= budget, "%s s%d %s: %d tris over %d" % (name, seed, s, L["tris"], budget))
                V, F = L["templates"]["plot"]
                check(min(v[2] for v in V) >= -1e-9, "%s s%d %s below ground" % (name, seed, s))
                check(max(abs(v[0]) for v in V) <= L["params"]["length_m"] / 2 + 1.5
                      and max(abs(v[1]) for v in V) <= L["params"]["depth_m"] / 2 + 1.5,
                      "%s s%d %s spills off its tile" % (name, seed, s))
                m = mats(F)
                for mat in m:
                    word = [a for a in P["accents"] if a in mat]
                    check(mat in C.UNACCENTED or len(word) == 1,
                          "%s uses %s, neither a slot material nor one accent" % (name, mat))
                fl = []
                C.plot(name, s, seed, L["params"]["thin"], feet=fl)
                feet[s] = fl and [(round(x, 6), round(y, 6)) for x, y, _z in fl]
                stage_checks(name, s, seed, m, L)
            check(all(feet[s] == feet["summer"] for s in PL.SEASONS),
                  "%s s%d: the plants move with the season" % (name, seed))
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        return 1
    print("ok proclib_crop_selftest")
    return 0


def stage_checks(name, s, seed, m, L):
    tag = "%s s%d %s" % (name, seed, s)
    if name == "cereal_terrace":
        if s == "summer":
            check(m.get(C.MAT_EARS, 0) > 0, tag + ": the ripe crop has no ears")
        if s == "autumn":
            check(m.get(C.MAT_EARS, 0) == 0, tag + ": late-autumn stubble has ears")
            check(m.get(C.MAT_STRAW, 0) > 0, tag + ": no stubble")
        if s == "winter":
            check(m.get(C.MAT_SOIL, 0) <= 4,     # the step's two end skirts only
                  tag + ": the sown bench is not all tilled")
        check(m.get(C.MAT_STONE, 0) > 0, tag + ": no terrace wall")
    if name == "rice_paddy":
        if s == "autumn":
            check(m.get(C.MAT_WATER, 0) == 0, tag + ": the harvest bay is still flooded")
            check(m.get(C.MAT_STRAW, 0) > 0 and m.get(C.MAT_EARS, 0) > 0,
                  tag + ": no cut stubble beside standing ripe rice")
        if s == "winter":
            check(m.get(C.MAT_WATER, 0) > 0 and m.get(C.MAT_EARS, 0) == 0,
                  tag + ": the planting bay is not flooded seedlings")
    if name == "nw_garden" and s == "autumn":
        check(m.get(C.MAT_GOURD, 0) > 0 and m.get(C.MAT_CHILI, 0) + m.get(C.MAT_POD, 0) > 0,
              tag + ": no ripe gourds, chillies or pods at harvest")
        if L["params"]["cotton"] >= 0.4:
            check(m.get(C.MAT_COTTON, 0) > 0, tag + ": a cotton row with no open bolls")
        check(m.get(C.MAT_WITHERED, 0) > 0, tag + ": the dry season's end withers nothing")
    if name == "spice_garden":
        if s == "autumn":
            check(m.get(C.MAT_SPIKE, 0) > 0, tag + ": no pepper spikes turning red")
            check(m.get(C.MAT_WITHERED, 0) > m.get(C.MAT_LEAF, 0) * 0.2,
                  tag + ": ginger and turmeric tops are not dying back")
        if s == "winter":
            check(m.get(C.MAT_SPIKE, 0) == 0, tag + ": red spikes in the flush")
        check(m.get(C.MAT_POLE, 0) > 0, tag + ": no pepper poles")


if __name__ == "__main__":
    sys.exit(main())
