#!/usr/bin/env python3
"""Selftest for ecosystem_pressure.py.

Offline. A synthetic valley (woods on its shaded flank, steppe on its sunny one, a wet floor,
the same ground as ecosystem_kit_selftest.py), with a test plan: a settlement at the floor's west end, a
road along the floor, a winter-pasture square and an exempt square. Checks that the walk is
Tobler's (flat ground near the crow's line, a climb dearer), that the states fall in order of the
walk, that only woodland changes, that pine is never coppiced and steep ground never pasture, that
the plan's pasture and exempt ground win, that it is deterministic and round-trips through
EcoField and state_at, that the falloffs are marked GENERATED, that adding the pressure fields to
a written run leaves its other fields byte for byte as they were, and that the kinds it draws are
the site kit's tree-layer scatter kinds.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


X0 = Y0 = -1000.0                     # the valley's grid origin in its own metres (101 cells of 20 m)


def test_plan():
    return {"settlement": [[(-1000, -60), (-700, -60), (-700, 60), (-1000, 60)]],
            "paths": [[(-700, 0), (1000, 0)]],
            "camps": [],
            "pasture": [[(500, -700), (700, -700), (700, -500), (500, -500)]],
            "exempt": [[(-500, -500), (-300, -500), (-300, -300), (-500, -300)]],
            "sources": {"settlement": "test"}}


def valley(step=20.0):
    """A 101 x 101 valley at 20 m running east, its floor tilted down to the east."""
    import erosion_kit as EK
    np = EK.np
    n = 101
    y, x = (np.mgrid[0:n, 0:n] - n // 2) * step          # x east, y north, metres
    z = 260.0 * (np.abs(y) / 1000.0) ** 1.6 - 0.004 * x + 30.0
    area = EK.NativeEngine(z.shape, step, dict(EK.DEFAULTS)).routes(z)
    sl = EK.slope_deg(z, step)
    er = {"z": z, "slope": sl, "curvature": EK.laplacian(z, step), "area": area,
          "wetness": EK.wetness(area, sl, step), "deposition": np.zeros_like(z),
          "params": {"kd": EK.DEFAULTS["kd"]}}
    return er, y, step


def main():
    import ecosystem_kit as X
    import ecosystem_pressure as EP
    if X.np is None:
        print("SKIP: numpy is not installed")
        return 0
    np = X.np
    er, y, step = valley()
    table = X.communities_of("bench")
    res = X.run(er, step, "bench", (1.0, 0.0))
    code = {c["key"]: c["code"] for c in table}

    # 1. the walk
    flat = np.zeros((61, 61))
    start = np.full(flat.shape, np.inf)
    start[30, 30] = 0.0
    w = EP.walk_distance(flat, 20.0, start)
    crow = 20.0 * np.hypot(*(np.mgrid[0:61, 0:61] - 30))
    check(float((w / np.maximum(crow, 1))[crow > 200].max()) < 1.09 and float((w - crow).min()) > -1e-6,
          "on flat ground the walk is the crow's line, at most 8%% more on an 8-way grid (%.3f)"
          % float((w / np.maximum(crow, 1))[crow > 200].max()))
    ramp = np.tile(np.arange(61) * 20.0 * 0.2, (61, 1))           # a 20% grade along x
    w2 = EP.walk_distance(ramp, 20.0, start)
    check(w2[30, 60] > 1.5 * w[30, 60] and abs(w2[30, 60] - w2[30, 0]) < 1e-6,
          "a 20%% grade costs far more than the flat (%.0f / %.0f m), the same up as down, out and back"
          % (w2[30, 60], w[30, 60]))

    # 2. the states
    over = {"pasture_m": 300.0, "coppice_m": 600.0, "cut_m": 900.0, "edge_noise_m": 0.0}
    pr = EP.apply(res, er, X0, Y0, step, table, test_plan(), over)
    st, walk = pr["state"], pr["walk"]
    keys = np.vectorize(lambda c: {v: k for k, v in code.items()}.get(int(c), ""), otypes=[object])(res["community"])
    wood = np.isin(keys, EP.WOODLAND)
    check(((st > 0) == wood).all(), "every woodland cell has a state and nothing else does")
    yy, xx = np.mgrid[0:101, 0:101]
    gx, gy = X0 + xx * step, Y0 + yy * step
    plan_m = EP._fill(gx, gy, test_plan()["pasture"]) | EP._fill(gx, gy, test_plan()["exempt"])
    free = wood & ~plan_m
    means = [float(walk[free & (st == k)].mean()) for k in (EP.PASTURE, EP.COPPICED, EP.CUT, EP.STANDING)]
    check(all(np.isfinite(means)) and means == sorted(means),
          "pasture, coppice, cut and standing fall in order of the walk (%s)" % ", ".join("%.0f" % m for m in means))
    check(float(walk[free & (st == EP.STANDING)].min()) >= over["cut_m"] - 1e-6,
          "nothing within the cut distance is left standing")
    check(not ((st == EP.COPPICED) & np.isin(keys, EP.CONIFER)).any(), "pine is never coppiced")
    check(not ((st == EP.PASTURE) & ~plan_m & (er["slope"] >= pr["params"]["pasture_slope_deg"])).any(),
          "no steep ground is pasture, outside the plan's own tracts")
    pm = EP._fill(gx, gy, test_plan()["pasture"]) & wood
    em = EP._fill(gx, gy, test_plan()["exempt"]) & wood
    check(pm.any() and (st[pm] == EP.PASTURE).all(), "the plan's winter pasture is pasture")
    check(em.any() and (st[em] == EP.STANDING).all(), "the plan's exempt forest stands")
    check(all((st == k).any() for k in (EP.STANDING, EP.COPPICED, EP.CUT, EP.PASTURE)), "all four states occur")
    a = EP.apply(res, er, X0, Y0, step, table, test_plan())
    b = EP.apply(res, er, X0, Y0, step, table, test_plan())
    check(np.array_equal(a["state"], b["state"]), "with the edge noise on, two runs are identical")
    check(not np.array_equal(a["state"], EP.apply(res, er, X0, Y0, step, table, test_plan(),
                                                  {"edge_noise_m": 0.0})["state"]),
          "the edge noise moves the bands' edges")

    # 3. on disk: the pressure fields join a written run and leave the rest alone
    with tempfile.TemporaryDirectory() as t:
        d1, d2 = (os.path.join(t, n) for n in ("plain", "pressed"))
        prov = {"erosion": None, "tool": "ecosystem_pressure_selftest.py"}
        X.write(d1, res, X0, Y0, step, "bench", prov)
        X.write(d2, res, X0, Y0, step, "bench", prov)
        m1 = json.load(open(os.path.join(d1, "ecosystem.json")))
        ha_state, ha_comm = EP.areas(a, res, step, table)
        EP.write(d2, a, ha_state, ha_comm, "bench")
        m2 = json.load(open(os.path.join(d2, "ecosystem.json")))
        check("pressure" not in m1 and "state" not in m1["fields"] and not os.path.exists(os.path.join(d1, "state.f32")),
              "without pressure there is no state and no pressure block")
        p = m2.pop("pressure")
        f2 = m2["fields"]
        f2.pop("state"), f2.pop("walk")
        check(m1 == m2, "with pressure everything else in ecosystem.json is as without it")
        check(all(open(os.path.join(d1, f["file"]), "rb").read() == open(os.path.join(d2, f["file"]), "rb").read()
                  for f in m1["fields"].values()), "and every other field's bytes are the same")
        check(all(v["status"] == "GENERATED" and v["why"] for v in p["params"].values())
              and "GENERATED" in p["status"], "every falloff is recorded as GENERATED, with its reason")
        check(set(p["areas_ha_scene_box"]) == {"standing", "coppiced", "cut", "pasture"}
              and p["proclib_states"] == {"coppiced": "coppice", "cut": "stump"},
              "the block carries hectares by state and the proclib states")
        try:
            EP.sheet(os.path.join(d2, "pressure_sheet.png"), er["z"], res, a, step, table, title="test")
            check(os.path.exists(os.path.join(d2, "pressure_sheet.png")), "the pressure sheet is drawn")
        except ImportError as e:
            print("SKIP pressure sheet: %s" % e)
        f = X.EcoField(d2, fields=("community", "cover", "state"))
        ok = all(EP.state_at(f, X0 + i * step, Y0 + j * step) == int(a["state"][j, i])
                 for j in range(0, 101, 7) for i in range(0, 101, 7))
        check(ok, "state_at reads the state back at each cell")
        check(EP.state_at(X.EcoField(d1), 0.0, 0.0) == 0, "an unpressured run reads as state 0")

    # 4. how the scene draws it
    tbl = [("oak", 0.8, (11, 18)), ("scrub", 0.2, (2, 4))]
    t_c, c_c = EP.trees(EP.COPPICED, tbl, 0.6)
    check(c_c < 0.6 and all(h == EP.COPPICE_H for k, _, h in t_c if k != "scrub"), "coppice is thinner and low")
    check(EP.trees(EP.CUT, tbl, 0.6) == (EP.CUT_TABLE, 0.6 * EP.CUT_COVER) and EP.trees(EP.PASTURE, tbl, 0.6) is None
          and EP.trees(EP.STANDING, tbl, 0.6) == (tbl, 0.6), "cut-over regrows, pasture has no trees, standing is as grown")
    import site_scene_kit as K
    kinds = {k for k, _, _ in EP.CUT_TABLE + EP.PASTURE_BUSH[0]}
    check(kinds <= set(K.SCATTER_KINDS) and all(K.SCATTER_KINDS[k][0] == "trees" for k in kinds),
          "every kind it draws is a tree-layer scatter kind")
    names = {c["key"] for c in table}
    check(set(EP.WOODLAND) <= names, "every woodland community is in the bench's community table")

    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
