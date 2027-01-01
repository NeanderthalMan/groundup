#!/usr/bin/env python3
"""Selftest for the ground cover and the wind: stable bytes, density from the fields, real motion.

    python3 site_grass_selftest.py

Needs numpy. The USD half needs usd-core and the rendered half Blender ($BLENDER); each prints a
SKIP line without it.
"""
import copy
import json
import math
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import site_grass as S  # noqa: E402
import site_ground as G  # noqa: E402
import site_ground_selftest as T  # noqa: E402
import site_scene_kit as K  # noqa: E402

np = G.np
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def made(d, forage=None, **kw):
    spec, f = T.job(d), T.masks()
    f["arrays"]["rock"][:] = 0
    f["arrays"]["slope"][:] = 3.0
    f["arrays"]["forage"] = np.full((T.N, T.N), 100.0) if forage is None else forage
    herd = [{"points": [[-30, 6], [40, 6]], "width_m": 2.0, "strength": 1.0}]
    spec["rivers"] = [{"name": "brook", "points": [[-60, -18, 4], [60, -18, 4]]}]
    g = G.refine(d, spec, f, paths=herd, finest_m=0.3)
    S.sow(d, spec, g, **dict({"reach_m": 40.0, "per_m2": 30.0}, **kw))
    return spec, g, np.fromfile(os.path.join(d, "grass_rows.f32"), "<f4").reshape(-1, 8).astype(float)


def main():
    R = K.render_rules()
    w = R["wind_config"]({"wind": {"speed_ms": 6}})
    mean, waves = R["wind_waves"](w)
    here = [R["wind_at"](w, 10.0, 5.0, t / 8.0) for t in range(800)]
    check(0.3 < mean < 0.7 and min(here) >= 0 and max(here) <= 1 and max(here) - min(here) > 0.4, "the wind gusts: %s..%s" % (min(here), max(here)))
    check(max(abs(a - b) for a, b in zip(here, here[1:])) < 0.2, "and changes smoothly")
    down = math.radians(w["from_deg"] + 180)
    check(all(x * math.sin(down) + y * math.cos(down) > 0 and o > 0 for x, y, o, _, _ in waves), "every wave travels downwind")
    check(R["wind_at"](R["wind_config"]({"wind": {"speed_ms": 0}}), 1, 2, 3) == 0 and R["wind_config"]({}) is None, "no wind, no lean")
    for bad in ({"speed": 3}, {"gust": 2}, {"from_deg": "west"}, {"speed_ms": -1}):
        check(K.render_problems({"wind": bad}), "the kit refuses wind %s" % bad)
    tip = R["bent"]((0.0, 0.0, 0.5), 0.5, 1.0)
    check(tip[0] > 0.2 and tip[2] < 0.45 and R["bent"]((0.1, 0.2, 0.0), 0.5, 1.0) == (0.1, 0.2, 0.0), "a stem bends from its foot: %s" % (tip,))
    if np is None:
        print("SKIP the rest: no numpy")
        return finish()
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "a")
        spec, g, rows = made(d)
        again, _, _ = made(os.path.join(tmp, "b"))
        check(spec["grass"]["sha256"] == again["grass"]["sha256"] and spec["grass"]["count"] == len(rows) > 3000, "two runs write the same bytes: %d" % len(rows))
        u, v = g.uv(rows[:, 0], rows[:, 1])
        check(np.allclose(rows[:, 2], g.eval(u, v)[0] - 0.01, atol=2e-3), "each clump stands on the refined ground")
        check(g.distance(u, v, rows[:, 2]).max() < 40.5, "and within reach")
        near = lambda n0, half: int(((np.abs(rows[:, 1] - n0) < half) & (rows[:, 0] > -15) & (rows[:, 0] < 25)).sum())
        check(near(6, 0.5) < 0.4 * near(12, 0.5), "the path is thin: %d against %d" % (near(6, 0.5), near(12, 0.5)))
        check((g.near_lines(g.rivers, u, v, 1.0)[0] > 0).all(), "none stands in the river")
        check(len(np.unique(rows[:, 3:], axis=0)) > 0.999 * len(rows), "no two clumps are alike")
        poor = np.full((T.N, T.N), 100.0)
        poor[:, :T.N // 2] = 0.0                                # no forage on one side of the camera
        spec2, g2, rows2 = made(os.path.join(tmp, "c"), forage=poor)
        side = lambda r, s: (s * g2.uv(r[:, 0], r[:, 1])[0] > 12)
        full, thin = side(rows2, 1), side(rows2, -1)
        check(thin.sum() < 0.8 * full.sum() and rows2[thin, 5].mean() < 0.8 * rows2[full, 5].mean(),
              "less and shorter where the forage is less: %d and %d" % (thin.sum(), full.sum()))
        few, _, r3 = made(os.path.join(tmp, "e"), max_clumps=1500)
        check(len(r3) <= 1500 and few["grass"]["params"]["full_m"] < 10, "a cap draws the full cover in: %d" % len(r3))
        for bad in ({"colour": 1}, {"reach_m": 5.0}, {"season": "monsoon"}):
            try:
                S.sow(d, copy.deepcopy(spec), g, **bad)
                check(False, "sow refuses %s" % bad)
            except ValueError:
                pass
        spec["render"]["resolution"] = [160, 90]
        spec["cameras"] = [{"name": "low", "eye": spec["cameras"][0]["eye"], "target": [20, 0, 24], "lens": 28}]
        e = spec["cameras"][0]["eye"]
        e[2] = float(g.eval(*(np.array([x]) for x in g.uv(*e[:2])))[0][0]) + 1.0
        spec["cameras"][0]["target"][2] = e[2] - 4
        spec["wind"]["speed_ms"] = 9.0
        with open(os.path.join(d, "spec.json"), "w") as fh:
            json.dump(spec, fh)
        import site_scene_usd as X
        if X.Usd is None:
            print("SKIP the USD half: no usd-core")
        else:
            st = X.Usd.Stage.Open(X.export(d)["stage"])
            pi = X.UsdGeom.PointInstancer(st.GetPrimAtPath("/World/GroundCover"))
            check(len(pi.GetPositionsAttr().Get()) == len(rows) and len(pi.GetPrototypesRel().GetTargets()) == 20, "the stage carries every clump")
            one = st.GetPrimAtPath(pi.GetPrototypesRel().GetTargets()[0])
            sets = X.UsdGeom.Subset.GetAllGeomSubsets(X.UsdGeom.Mesh(one))
            check(len(sets) >= 3, "a clump's leaves, culms and base keep their materials: %d" % len(sets))
        exe = K.find_blender()
        if not exe:
            print("SKIP the rendered half: no Blender (set $BLENDER)")
        else:
            out = os.path.join(tmp, "r")
            shots = []
            for f in ("1", "9"):
                p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.join(HERE, "site_scene_blender.py"),
                                    "--", d, "--out", out, "--cameras", "low", "--frames", f], capture_output=True, text=True, errors="replace")
                png = os.path.join(out, "render_low.%04d.png" % int(f))
                check(p.returncode == 0 and os.path.exists(png), "the job renders: exit %s %s" % (p.returncode, (p.stdout + p.stderr)[-800:]))
                shots.append(open(png, "rb").read() if os.path.exists(png) else b"")
            check(shots[0] != shots[1], "the grass moves between frames")
            if os.path.exists(os.path.join(out, "result.json")):
                got = json.load(open(os.path.join(out, "result.json")))["grass"]
                check(got["instances"] == len(rows), "result.json has the count: %s" % got)
    return finish()


def finish():
    for m in fails:
        print("FAIL", m[:900])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
