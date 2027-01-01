#!/usr/bin/env python3
"""Selftest for the near-camera ground: a watertight mesh, stable bytes, built ground left alone.

    python3 site_ground_selftest.py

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
import site_ground as G  # noqa: E402
import site_overrides as O  # noqa: E402
import site_scene_kit as K  # noqa: E402

np = G.np
fails = []
N, STEP = 33, 10.0
C, S = math.cos(0.3), math.sin(0.3)                             # a turned frame, so axes are not taken for granted


def check(cond, msg):
    if not cond:
        fails.append(msg)


def heights(n=N):
    i, j = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    return (20 + 6 * np.sin(i / 3.0) + 4 * np.cos(j / 4.0) + 0.3 * i).astype("<f4")


def job(d, axes=((C, S), (-S, C))):
    os.makedirs(d, exist_ok=True)
    H = heights()
    H.tofile(os.path.join(d, "h.f32"))
    np.zeros(N * N, "u1").tofile(os.path.join(d, "z.u8"))
    spec = {"meta": {"place": "t", "commit": "t", "rebuild": "", "frame": ""}, "sea": False,
            "terrain": {"nu": N, "nv": N, "u0": -160.0, "v0": -160.0, "step": STEP, "u_axis_en": list(axes[0]),
                        "v_axis_en": list(axes[1]), "heights": "h.f32", "zones": "z.u8", "source": "test"},
            "sun": {"azimuth_deg": 200, "elevation_deg": 25},
            "cameras": [{"name": "walk", "eye": [0, 0, 30], "target": [40, 0, 26], "lens": 28, "keys": [
                            {"frame": 1}, {"frame": 9, "eye": [12, 4, 30]}]},
                        {"name": "plan", "eye": [0, 0, 500], "target": [0, 0, 0], "ortho_scale": 300}],
            "render": {"engine": "CYCLES", "samples": 4, "resolution": [96, 54], "frames": [1, 9]}}
    rs = np.random.RandomState(2)
    en = rs.uniform(-100, 100, (200, 2))
    R = np.zeros((200, 8), "<f4")
    R[:, :2], R[:, 3:6] = en, 1.0
    R.tofile(os.path.join(d, "s.f32"))
    np.zeros(200, "u1").tofile(os.path.join(d, "sk.u8"))
    spec["scatter"] = {"rows": "s.f32", "kinds_file": "sk.u8", "stride": 8, "count": 200, "source": "test", "layers": {"trees": True},
                       "kinds": [{"name": "oak", "layer": "trees", "shape": "broadleaf", "material": "tree", "material2": "timber"}]}
    return spec


def masks():
    f = {k: np.zeros((N, N)) for k in ("slope", "wetness", "curvature", "rock", "riparian")}
    f["slope"][:], f["wetness"][:] = 6.0, 6.0
    f["rock"][:, :8], f["slope"][:, :8] = 1.0, 25.0
    f["riparian"][20:24, :], f["slope"][20:24, :] = 1.0, 1.0
    return {"arrays": f, "x0": -160.0, "y0": -160.0, "step": STEP}


def watertight(m, rim):
    """Every edge is walked once each way, apart from the grid's rim; every face turns upward."""
    at, sizes, loops = np.concatenate([[0], np.cumsum(m["sizes"].astype(np.int64))]), m["sizes"], m["loops"]
    nxt = np.arange(len(loops)) + 1
    nxt[at[1:] - 1] = at[:-1]
    a, b = loops.astype(np.int64), loops[nxt].astype(np.int64)
    n = len(m["verts"])
    there, back = a * n + b, b * n + a
    check(len(np.unique(there)) == len(there), "no edge is walked twice the same way")
    alone = ~np.isin(back, there)
    V = m["verts"].astype(float)
    check(all(rim(*V[i, :2]) for i in np.unique(np.concatenate([a[alone], b[alone]]))), "open edges lie on the rim only")
    x, y = V[loops, 0], V[loops, 1]
    area = np.add.reduceat(x * V[loops[nxt], 1] - V[loops[nxt], 0] * y, at[:-1]) / 2
    check((area > 0).all(), "every face turns upward")
    check(abs(area.sum() - ((N - 1) * STEP) ** 2) < 0.5, "the faces cover the grid once: %s" % area.sum())
    check(set(np.unique(sizes)) <= set(range(4, 9)), "faces have 4 to 8 corners")


def main():
    if np is None:
        print("SKIP: no numpy")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, axes in (("turned", ((C, S), (-S, C))), ("mirrored", ((C, S), (S, -C)))):
            d = os.path.join(tmp, name)
            spec = job(d, axes)
            g = G.Ground(d, spec, masks())
            m = g.mesh()

            def rim(e, n):
                u, v = g.uv(e, n)
                return min(abs(abs(u) - 160), abs(abs(v) - 160)) < 1e-2
            watertight(m, rim)
        e = np.hypot(m["verts"][:, 0], m["verts"][:, 1])
        check((e < 8).sum() > 8000, "the ground is fine by the camera: %d vertices within 8 m" % (e < 8).sum())

        # the same bytes twice, and the grid's own points where the cells are still its own
        d = os.path.join(tmp, "a")
        spec = job(d)
        again = copy.deepcopy(spec)
        before = np.fromfile(os.path.join(d, "s.f32"), "<f4").reshape(-1, 8)
        g = G.refine(d, spec, masks())
        near = spec["terrain"]["near"]
        job(os.path.join(tmp, "b"))
        G.refine(os.path.join(tmp, "b"), again, masks())
        check(again["terrain"]["near"]["sha256"] == near["sha256"], "two runs write the same bytes")
        R = np.fromfile(os.path.join(d, "s.f32"), "<f4").reshape(-1, 8)
        u, v = g.uv(R[:, 0].astype(float), R[:, 1].astype(float))
        check(np.allclose(R[:, 2] - before[:, 2], g.eval(u, v)[0] - g.base(u, v), atol=1e-3) and near["moved"]["scatter"] > 20,
              "scattered things stand on the refined ground: %s" % near["moved"])
        check((R[:, [0, 1, 3, 4, 5, 6, 7]] == before[:, [0, 1, 3, 4, 5, 6, 7]]).all(), "and nothing else about them changes")
        check(0 < near["cameras"]["walk"] < 20 and "plan" not in near["cameras"], "the eye's clearance is reported: %s" % near["cameras"])
        try:
            G.refine(d, spec, masks())
            check(False, "a refined job is not refined twice")
        except ValueError:
            pass

        # materials follow the masks, an override changes them, and a building's ground stays put
        x, y = np.full(50, -150.0), np.linspace(-100, 30, 50)
        check(g.layers(x, y)["rock"].mean() > 0.6 and g.layers(x + 150, y)["rock"].max() < 0.1, "rock where the mask says")
        bank = g.layers(np.linspace(-60, 100, 80), np.full(80, 58.0))["wet"].mean()
        check(bank > 0.6, "the riparian strip is wet: %s" % bank)
        L = g.layers(np.linspace(-60, 100, 400), np.linspace(-60, 40, 400))
        check(np.allclose(sum(L[k] for k in G.LAYERS[:-1]), 1.0), "the shares add up to 1")
        note = os.path.join(tmp, "o.json")
        with open(note, "w") as fh:
            json.dump({"overrides": [{"name": "stones", "quantity": "ground.scree", "mode": "set", "value": 1, "by": "t", "why": "t",
                                      "where": {"polygon": [[-20, -20], [20, -20], [20, 20], [-20, 20]]}}]}, fh)
        ov = O.load(note)
        L = G.Ground(d, again, masks(), ov).layers(*g.uv(np.array([0.0, 60.0]), np.array([0.0, 0.0])))
        check(L["scree"][0] > 0.45 and L["scree"][1] < 0.05 and ov.manifest()[0]["changed"]["cells"], "an override lays scree: %s" % L["scree"])
        built = dict(job(os.path.join(tmp, "c")), polys=[{"ring": [[5, 5], [15, 5], [15, 15], [5, 15]], "base": 0, "height": 5, "material": "timber"}])
        h = G.Ground(os.path.join(tmp, "c"), built, masks())
        u, v = h.uv(np.linspace(5, 15, 30), np.linspace(5, 15, 30))
        check(np.allclose(h.eval(u, v)[0], h.base(u, v)) and not np.allclose(g.eval(u, v)[0], g.base(u, v), atol=0.02),
              "the ground under a building is the grid's own")
        few = G.Ground(d, again, masks(), max_cells=40000)
        check(len(few.mesh()["sizes"]) <= 42000 and few.p["ratio"] > 0.012, "too many cells coarsen the whole evenly")
        for bad in (dict(finest_m=0), dict(finest_m=99), dict(colour=1)):
            try:
                G.Ground(d, again, masks(), **bad)
                check(False, "refine refuses %s" % bad)
            except ValueError:
                pass

        # wear: a worn track and a herd's path are lower, barer ground; the wear override adds more
        d = os.path.join(tmp, "w")
        spec = job(d)
        plain = G.Ground(d, copy.deepcopy(spec), masks())
        spec["economy"] = {"tracks": [{"name": "lane", "mode": "foot", "worn": True, "ribbons": [
            {"material": "timber", "rows": [[x, -6, x, -3, 30, 20] for x in range(-20, 41, 10)]}]}]}
        herd = G.herd_paths({"paths": [{"points": [[-20, 10, 0], [0, 10, 0], [30, 10, 0]], "traffic": [8, 2]},
                                       {"points": [[-20, 10, 0], [0, 10, 0]], "traffic": [8]}]})
        check(len(herd) == 2 and herd[0]["strength"] > herd[1]["strength"], "shared stretches are laid once: %s" % herd)
        g = G.Ground(d, spec, masks(), paths=herd)

        def over(gr, n_, a=-15, b=-2):
            return gr.eval(*gr.uv(np.linspace(a, b, 60), np.full(60, float(n_))))
        # a path fills hollows as well as cutting humps, so how far it sinks is read without relief
        smooth = [G.Ground(d, s, masks(), relief=0.0, **kw) for s, kw in ((spec, {"paths": herd}), (dict(spec, economy={}), {}))]
        for n_ in (-4.5, 10):
            L = over(g, n_)[1]
            sunk = (over(smooth[1], n_)[0] - over(smooth[0], n_)[0]).mean()
            check(0.08 < sunk < 0.121 and np.std(over(g, n_)[0] - over(smooth[0], n_)[0]) < 0.6 * np.std(over(plain, n_)[0] - over(smooth[1], n_)[0])
                  and L["wear"].mean() > 0.7 and L["grass"].mean() < 0.1, "trodden ground at %s: %s" % (n_, L["wear"].mean()))
        check(np.allclose(over(g, 25)[0], over(plain, 25)[0]), "and the ground beside it is as it was")
        damp = masks()
        damp["arrays"]["wetness"][:] = 14.0
        check(over(G.Ground(d, spec, damp, paths=herd), 10)[1]["wet"].mean() > 0.6, "a path over damp ground is mud")

        # rivers: the surface only falls, the bed lies under it, the mesh stays whole, the channel is clear
        spec["rivers"] = [{"name": "brook", "points": [[-110, -40, 4], [0, -42, 5], [110, -30, 6]]}]
        g = G.refine(d, spec, masks(), paths=herd, finest_m=0.2)
        R = np.array(spec["rivers"][0]["rows"])
        check(len(R) > 50 and (np.diff(R[:, 2]) <= 0).all() and (np.diff(R[:, 4]) > 0).all(), "the river only falls")
        bed = g.eval(*g.uv(R[:, 0], R[:, 1]))[0]
        check((bed < R[:, 2] - 0.2).all(), "its bed lies under it")
        dn = np.gradient(R[:, :2], axis=0)
        dn /= np.hypot(*dn.T)[:, None]
        for s in (-1, 1):
            e, n_ = R[:, 0] - s * dn[:, 1] * (R[:, 3] + 0.5), R[:, 1] + s * dn[:, 0] * (R[:, 3] + 0.5)
            check((g.eval(*g.uv(e, n_))[0] > R[:, 2] - 0.02)[5:-5].all(), "its banks hold it")
        watertight(g.mesh(), lambda e, n_: min(abs(abs(c) - 160) for c in g.uv(e, n_)) < 1e-2)
        S_ = np.fromfile(os.path.join(d, "s.f32"), "<f4").reshape(-1, 8).astype(float)
        foot, _ = g.near_lines(g.rivers, *g.uv(S_[:, 0], S_[:, 1]), 5.0)
        cleared = spec["terrain"]["near"]["cleared"]
        check(cleared > 0 and foot.min() >= 0.3 and len(S_) == spec["scatter"]["count"] == 200 - cleared
              == os.path.getsize(os.path.join(d, "sk.u8")), "nothing grows in the channel: %s cleared" % cleared)
        y = np.arange(40)[:, None] * np.ones(40)
        area = np.where(np.arange(40) == 20, 1e6 + y * 1e5, 900.0)
        got = G.trace_rivers({"z": 100 - y, "area": area}, 0.0, 0.0, 10.0)
        check(len(got) == 1 and len(got[0]["points"]) == 40 and got[0]["points"][0] == [200.0, 0.0, 2.5], "a channel is traced downstream")

        with open(os.path.join(d, "spec.json"), "w") as fh:
            json.dump(spec, fh)
        import site_scene_usd as X
        if X.Usd is None:
            print("SKIP the USD half: no usd-core")
        else:
            st = X.Usd.Stage.Open(X.export(d)["stage"])
            t = X.UsdGeom.Mesh(st.GetPrimAtPath("/World/Ground/Terrain"))
            wet = X.UsdGeom.PrimvarsAPI(t).GetPrimvar("ground_wet").Get()
            check(len(t.GetPointsAttr().Get()) == spec["terrain"]["near"]["counts"]["verts"] == len(wet) and 0.9 < max(wet) <= 1.0,
                  "the stage carries the refined mesh and its materials")
            check(st.GetPrimAtPath("/World/Ground/brook") and not st.GetPrimAtPath("/World/Economy/Tracks/lane"),
                  "the stage has the river, and no ribbon for a worn track")
        exe = K.find_blender()
        if not exe:
            print("SKIP the rendered half: no Blender (set $BLENDER)")
        else:
            out = os.path.join(tmp, "r")
            p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.join(HERE, "site_scene_blender.py"),
                                "--", d, "--out", out, "--cameras", "walk", "--frames", "1"], capture_output=True, text=True, errors="replace")
            check(p.returncode == 0 and os.path.exists(os.path.join(out, "render_walk.0001.png")),
                  "the refined job renders: exit %s %s" % (p.returncode, (p.stdout + p.stderr)[-800:]))
    for m_ in fails:
        print("FAIL", m_[:900])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
