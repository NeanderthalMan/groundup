#!/usr/bin/env python3
"""Selftest for the fauna layer's guides: outlines, a small run as geometry, and the USD prims.

    python3 ecosystem_fauna_selftest.py

Needs numpy; the USD half needs usd-core. Each prints a SKIP line without it.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ecosystem_fauna as F  # noqa: E402

np = F.np
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def area(ring):
    """Signed area of a (row, col) ring, col as x and row as y."""
    return sum(a[1] * b[0] - b[1] * a[0] for a, b in zip(ring, ring[1:] + ring[:1])) / 2.0


def outline_checks():
    m = np.zeros((6, 7), bool)
    m[1:5, 1:5] = True
    m[2, 2] = False                                          # a hole
    m[5, 5] = True                                           # touches the block at a corner only
    m[0, 6] = True                                           # on the grid's edge
    rings = F.outlines(m)
    check(sorted(area(r) for r in rings) == [-1, 1, 1, 16], "rings: %s" % rings)
    check(all(len(r) == 4 for r in rings), "straight runs keep their ends only: %s" % rings)
    rs = np.random.RandomState(3)
    for _ in range(40):
        m = rs.rand(9, 11) < 0.5
        rings = F.outlines(m)
        check(sum(area(r) for r in rings) == m.sum(), "the rings enclose the mask's own area")
        ends = [(a, b) for r in rings for a, b in zip(r, r[1:] + r[:1])]
        check(len(set(ends)) == len(ends) and all((a[0] == b[0]) != (a[1] == b[1]) for a, b in ends),
              "every run is square to the grid and walked once")
    check(F.outlines(np.zeros((3, 3), bool)) == [], "nothing has no outline")


def small_run():
    """A grass slope with a stream down its middle and a wood on one side."""
    ny = nx = 40
    table = [{"code": 1, "key": "steppe"}, {"code": 2, "key": "oakwood"}]
    er = {"slope": np.full((ny, nx), 4.0), "area": np.full((ny, nx), 1e4)}
    er["area"][:, 20] = 3e6
    eco = {"community": np.ones((ny, nx)), "cover": np.zeros((ny, nx)), "aet": np.full((ny, nx), 300.0),
           "saturated": np.zeros((ny, nx))}
    eco["community"][:, 30:], eco["cover"][:, 30:] = 2, 0.7
    return F.run(er, eco, 50.0, table)


def main():
    if np is None:
        print("SKIP: no numpy")
        return 0
    outline_checks()
    res = small_run()
    g = F.guides(res, 50.0, -1000.0, -1000.0, to_en=lambda u, v: (u + 5, v), height=lambda u, v: u * 0.1)
    f = res["figures"]
    check(g["counts"]["paths"] == f["paths"] > 3 and g["counts"]["water_points"] == f["water_points"] > 2
          and g["counts"]["horse_range"] >= 1 and g["counts"]["wolf_ground"] >= 1, "counts match the run: %s" % g["counts"])
    check(all(p["points"][-1] in g["water"] for p in g["paths"]), "every path ends at a watering point")
    check(all(abs(p[0] - 5) < 1e-6 and abs(p[2]) < 1e-6 for p in g["water"]), "the stream's points are on it, on the ground")
    with tempfile.TemporaryDirectory() as tmp:
        import site_scene_render_selftest as R
        import site_scene_usd as X
        R.write_job(tmp)
        with open(os.path.join(tmp, "spec.json")) as fh:
            spec = json.load(fh)
        F.write_guides(tmp, spec, g, "GENERATED: test")
        with open(os.path.join(tmp, "spec.json"), "w") as fh:
            json.dump(spec, fh)
        if X.Usd is None:
            print("SKIP the USD half: no usd-core")
        else:
            usd_checks(X, tmp, f, g)
    for m in fails:
        print("FAIL", m[:600])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


def usd_checks(X, job, figures, g):
    st = X.Usd.Stage.Open(X.export(job)["stage"])
    trails = X.UsdGeom.BasisCurves(st.GetPrimAtPath("/World/Guides/Trails"))
    check(len(trails.GetCurveVertexCountsAttr().Get()) == figures["paths"], "a curve a path")
    water = st.GetPrimAtPath("/World/Guides/Water").GetChildren()
    check(len(water) == figures["water_points"], "a locator a watering point")
    check([tuple(round(c, 3) for c in w.GetAttribute("xformOp:translate").Get()) for w in water]
          == [tuple(p) for p in g["water"]], "the locators stand at the water")
    for name in ("horse_range", "wolf_ground"):
        c = X.UsdGeom.BasisCurves(st.GetPrimAtPath("/World/Guides/" + name))
        check(c.GetWrapAttr().Get() == "periodic" and len(c.GetCurveVertexCountsAttr().Get()) == g["counts"][name],
              "%s is its rings" % name)
    under = [p for p in st.Traverse() if str(p.GetPath()).startswith("/World/Guides") and p.IsA(X.UsdGeom.Imageable)]
    check(under and all(X.UsdGeom.Imageable(p).ComputePurpose() == "guide" for p in under), "none of them renders")
    check(st.GetPrimAtPath("/World/Guides").GetCustomDataByKey("groundup:source") == "GENERATED: test", "the source travels")


if __name__ == "__main__":
    sys.exit(main())
