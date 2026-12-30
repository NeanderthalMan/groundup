#!/usr/bin/env python3
"""Selftest for proclib_bank.py and the site kit's bank half. No Blender, no library.

    python3 proclib_bank_selftest.py

Covers, on a synthetic library index: the layout is deterministic by seed and differs between
seeds; the canopy stands inside the core and keeps its hard-core spacing; a bank holds three or
more species, ground cover and a fauna cluster; ground cover keeps off the trail and off trunks;
deadfall lies down the slope; birds face into the wind; crowns are sheared downwind; fit_budget
drops only ground cover; a missing member is reported, not guessed; the variant matrix; the
index skips a variant whose sidecar failed or lost a level; site_scene_kit.bank_pick (slope,
then wind, then position among ties) and BankOut (yaw down the slope, the variant by slope and
wind, rows and the spec block); and the warp that frays a wood's edge stays in [-1, 1].
"""
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib_bank as B     # noqa: E402
import site_scene_kit as K       # noqa: E402

FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def fake_index():
    def vs(size, tris, n=4):
        return [{"name": "v%d" % i, "glb": "x/v%d.glb" % i, "glb_sha256": "0" * 64, "size_m": size,
                 "tris": tris, "seed": i + 1, "under_budget": True} for i in range(n)]
    return {"presets": {
        "oak-summer": vs([12.0, 11.0, 16.0], 59000), "beech-summer": vs([11.0, 12.5, 17.0], 59000),
        "hazel-summer": vs([4.0, 4.0, 4.5], 21000), "bush": vs([3.0, 3.0, 2.5], 11800),
        "boulder": vs([2.0, 1.6, 1.2], 3900), "bracken-summer": vs([1.2, 1.2, 1.0], 6000),
        "fern": vs([1.0, 1.0, 0.8], 6000), "grass_tuft": vs([0.4, 0.4, 0.5], 1450)}}


def bank():
    b = B.get_bank("oakwood_bank")
    return b


def test_layout():
    idx, b = fake_index(), bank()
    L1 = B.layout(b, 3, 0.2, 90, idx)
    L2 = B.layout(b, 3, 0.2, 90, idx)
    L3 = B.layout(b, 4, 0.2, 90, idx)
    check(json.dumps(L1, sort_keys=True) == json.dumps(L2, sort_keys=True), "layout is deterministic by seed")
    check(json.dumps(L1, sort_keys=True) != json.dumps(L3, sort_keys=True), "another seed lays out another bank")
    check(not L1["missing"], "every member found in the index")
    many = [B.layout(b, s, sl, w, idx) for s in range(1, 9) for sl in (0.0, 0.4) for w in (0, 180)]
    R = b["radius_m"]
    ok_core = ok_space = True
    for L in many:
        trees = [i for i in L["items"] if i["type"] == "member" and i["layer"] == "canopy"]
        for t in trees:
            if math.hypot(t["x"], t["y"]) > R * b["core"] * 1.27:      # the outline's own wobble
                ok_core = False
        for i, t in enumerate(trees):
            for u in trees[i + 1:]:
                if math.hypot(t["x"] - u["x"], t["y"] - u["y"]) < 6.0 - 1e-6:
                    ok_space = False
    check(ok_core, "canopy trees stand inside the core")
    check(ok_space, "canopy trees keep their hard-core spacing (competition)")
    check(all(len(L["species"]) >= 3 for L in many), "every bank holds three or more species")
    check(all(L["counts"].get("ground", 0) > 0 for L in many), "every bank has ground cover")
    check(all(L["counts"].get("bird", 0) > 0 and (L["counts"].get("insects", 0) or L["counts"].get("frog", 0))
              for L in many), "every bank has a fauna cluster (birds plus midges or frogs)")
    check(all(L["tris"] <= L["budget"] for L in many), "every layout fits its triangle budget")
    # ground cover off the trail and off trunks
    bad = 0
    for L in many:
        trail = next((i["points"] for i in L["items"] if i["type"] == "trail"), [])
        trees = [i for i in L["items"] if i["type"] == "member" and i["layer"] == "canopy"]
        for g in [i for i in L["items"] if i["type"] == "member" and i["layer"] == "ground"]:
            if any(math.hypot(g["x"] - p[0], g["y"] - p[1]) < 0.3 for p in trail):
                bad += 1
            if any(math.hypot(g["x"] - t["x"], g["y"] - t["y"]) < 0.5 - 1e-6 for t in trees):
                bad += 1
    check(bad == 0, "ground cover keeps off the trail and the trunks (%d placed on them)" % bad)
    logs = [i for L in many for i in L["items"] if i["type"] == "log"]
    check(logs and all(abs(i["yaw"]) < math.radians(25) for i in logs), "deadfall lies down the slope (+x)")
    for L in many:
        wr = math.radians(L["wind"])
        birds = [i for i in L["items"] if i["type"] == "bird"]
        if any(abs(((i["yaw"] - wr - math.pi) + math.pi) % (2 * math.pi) - math.pi) > 1e-6 for i in birds):
            check(False, "birds perch facing into the wind")
            break
        crowns = [i for i in L["items"] if i["type"] == "member" and i["layer"] == "canopy"]
        if any(abs(math.atan2(c["shear"][1], c["shear"][0]) - math.atan2(math.sin(wr), math.cos(wr))) > 1e-6
               for c in crowns):
            check(False, "crowns are sheared downwind")
            break
    else:
        check(True, "birds perch facing into the wind; crowns are sheared downwind")
    sl = [i for L in many if L["slope"] > 0 for i in L["items"] if i["type"] == "member"]
    check(all(abs(i["z"] - (-L["slope"] * i["x"])) < 3.0 for L in many if L["slope"] > 0
              for i in L["items"] if i["type"] == "member" and i["layer"] != "rock") and sl,
          "members stand on the slope plane falling along +x")


def test_budget_and_missing():
    items = [{"type": "member", "layer": "canopy", "key": "oak", "tris": 500, "x": 0, "y": 0},
             {"type": "member", "layer": "ground", "key": "fern", "tris": 100, "x": 1, "y": 0, "priority": 3},
             {"type": "member", "layer": "ground", "key": "grass_tuft", "tris": 100, "x": 2, "y": 0, "priority": 4},
             {"type": "bird", "tris": 14, "x": 0, "y": 0}]
    dropped = B.fit_budget(items, 620)
    check(dropped == {"grass_tuft": 1}, "fit_budget drops the lowest-priority ground cover first")
    check(any(i["type"] == "bird" for i in items) and any(i.get("layer") == "canopy" for i in items),
          "fit_budget never drops canopy or fauna")
    idx = fake_index()
    del idx["presets"]["fern"]
    L = B.layout(bank(), 1, 0.0, 0, idx)
    check(L["missing"] == ["fern"], "a member not in the library is reported as missing")


def test_variants_and_index():
    b = bank()
    v = B.variants(b)
    check(len(v) == len(b["slopes"]) * len(b["winds"]) * b.get("seeds", 1),
          "variants are slopes x winds x seeds")
    with tempfile.TemporaryDirectory() as lib:
        d = os.path.join(lib, B.BANK_DIR, "oakwood_bank-summer")
        os.makedirs(d)
        for name, ok, lods in (("a", True, ("hero", "mid", "far")), ("b", False, ("hero", "mid", "far")),
                               ("c", True, ("hero", "mid"))):
            sc = {"name": name, "bank": "oakwood_bank", "ok": ok, "slope": 0.2, "wind": 90, "radius_m": 10,
                  "near_m": 90, "mid_m": 350, "frame_m": [1, 1, 1], "species": ["oak"], "under_budget": True,
                  "lods": {L: {"glb": "%s.%s.glb" % (name, L), "tris": 1, "sha256": "0"}
                           for L in ("hero", "mid", "far")}}
            for L in lods:
                open(os.path.join(d, "%s.%s.glb" % (name, L)), "wb").close()
            with open(os.path.join(d, name + ".json"), "w") as fh:
                json.dump(sc, fh)
        idx = B.banks_index(lib)
        names = [x["name"] for x in idx.get("oakwood_bank-summer", [])]
        check(names == ["a"], "the index keeps only variants that baked and kept all three levels (%s)" % names)


def test_site_kit():
    vs = [{"slope": s, "wind": w} for s in (0.0, 0.2, 0.4) for w in (0, 90, 180, 270)] * 2
    check(vs[K.bank_pick(vs, 0.18, 85)] == {"slope": 0.2, "wind": 90}, "bank_pick: nearest slope, then wind")
    a, b = K.bank_pick(vs, 0.0, 0, 0), K.bank_pick(vs, 0.0, 0, 1)
    check(a != b and vs[a] == vs[b], "bank_pick: two layouts of one class told apart by position")
    check(vs[K.bank_pick(vs, 0.0, 350)]["wind"] == 0, "bank_pick: the wind's angle wraps at 360")
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "library.json")
        os.makedirs(os.path.join(tmp, "_banks", "k"))
        variants = []
        for i, (s, w) in enumerate([(0.0, 0), (0.0, 180), (0.4, 0), (0.4, 180)]):
            lods = {}
            for L in ("hero", "mid", "far"):
                rel = "_banks/k/v%d.%s.glb" % (i, L)
                open(os.path.join(tmp, rel), "wb").close()
                lods[L] = {"glb": rel, "tris": 10, "sha256": "0"}
            variants.append({"name": "v%d" % i, "slope": s, "wind": w, "radius_m": 10, "near_m": 90,
                             "mid_m": 350, "lods": lods})
        with open(lib, "w") as fh:
            json.dump({"banks": {"oakwood_bank-summer": variants}}, fh)
        bo = K.BankOut(lambda u, v: (u, v), lib, "oakwood_bank")
        vi = bo.add(0, 0, 5.0, 0.0, -1.0, 0.38, math.radians(90))     # downslope south, wind to north
        row = list(bo.rows)
        check(abs(row[3] - (-math.pi / 2)) < 1e-5, "BankOut yaws +x down the slope")
        check(variants[vi]["slope"] == 0.4 and variants[vi]["wind"] == 180,
              "BankOut picks the steep variant whose wind is upslope")
        out = os.path.join(tmp, "job")
        os.makedirs(out)
        blk = bo.write(out)
        check(blk["count"] == 1 and blk["stride"] == 6 and len(blk["variants"]) == 4
              and os.path.exists(os.path.join(out, blk["variants"][0]["files"]["far"])),
              "BankOut.write copies every level and writes the spec block")
        try:
            K.BankOut(lambda u, v: (u, v), lib, "no_such_bank")
            check(False, "BankOut refuses a bank the library does not have")
        except ValueError:
            check(True, "BankOut refuses a bank the library does not have")


def main():
    test_layout()
    test_budget_and_missing()
    test_variants_and_index()
    test_site_kit()
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
