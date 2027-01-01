#!/usr/bin/env python3
"""Selftest for site_masonry.py: stones on walls, gates, towers and streets.

    python3 site_masonry_selftest.py [--keep DIR]

Needs numpy, or it says SKIP. The USD half needs usd-core and the rendered half Blender ($BLENDER);
each prints a SKIP line without it. --keep writes the jobs to DIR and leaves them.
"""
import array
import copy
import json
import math
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "render_kit"))
import site_credits  # noqa: E402
import site_masonry as M  # noqa: E402
import site_scene_kit as K  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def job(path, **more):
    """A level plain at z = 10 with one camera at (0, -8), and whatever ``more`` asks for."""
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "h.f32"), "wb") as fh:
        array.array("f", [10.0] * 9).tofile(fh)
    with open(os.path.join(path, "z.u8"), "wb") as fh:
        fh.write(bytes(9))
    return dict({"meta": {"place": "masonry", "commit": "t", "rebuild": "", "frame": ""}, "sea": False, "sun": {"azimuth_deg": 200, "elevation_deg": 40},
                 "terrain": {"nu": 3, "nv": 3, "u0": -200, "v0": -200, "step": 200, "u_axis_en": [1, 0], "v_axis_en": [0, 1],
                             "heights": "h.f32", "zones": "z.u8", "source": "t"},
                 "cameras": [{"name": "eye", "eye": [0, -8, 11.6], "target": [0, 0, 12], "lens": 24}]}, **more)


def read(path, sw, part=None):
    V = np.fromfile(os.path.join(path, sw["verts"]), "<f4").reshape(-1, 3)
    L, S = np.fromfile(os.path.join(path, sw["loops"]), "<i4"), np.fromfile(os.path.join(path, sw["sizes"]), "u1")
    if part is None:
        return V, L, S
    (v0, vn), (l0, ln), (f0, fn) = part["verts"], part["loops"], part["faces"]
    return V[v0:v0 + vn], L[l0:l0 + ln], S[f0:f0 + fn]


def open_edges(faces):
    """Edges of these corner lists not met by one edge the other way, by position."""
    seen = {}
    for f in faces:
        p = [tuple(int(round(c * 2000)) for c in q) for q in f]
        p = [a for a, b in zip(p, p[1:] + p[:1]) if a != b]
        for a, b in zip(p, p[1:] + p[:1]):
            seen[(a, b)] = seen.get((a, b), 0) + 1
    return [e for e, n in seen.items() if seen.get((e[1], e[0]), 0) != n]


WALL = {"rows": [[x, 1, x, -1, 15, 8] for x in range(-100, 101, 10)], "material": "grey_block", "props": {"name": "Wall", "type": "defence"}}
GATE = {"name": "Gate", "at": [0, 0], "base": 10.0}
TOWER = {"name": "Keep", "at": [0, 4], "base": 9.0, "loops": [{"az_deg": 180}, {"az_deg": 90, "z": 6}]}
STREET = {"rows": [[-3, n, 3, n, 10.2, 9] for n in range(-40, 41, 10)], "material": "paving", "props": {"name": "Street"}}


def main():
    if np is None:
        print("SKIP: no numpy")
        return 0
    keep = sys.argv[sys.argv.index("--keep") + 1] if "--keep" in sys.argv else None
    with tempfile.TemporaryDirectory() as tmp:
        root = keep or tmp
        at = lambda n: os.path.join(root, n)
        # nothing asked for, nothing laid
        s = job(at("none"), walls=[copy.deepcopy(WALL)])
        check(M.lay(at("none"), s) is None and "stonework" not in s, "a job that asks for no stonework gets none")

        # a wall: its strip is not touched, its stones are near the camera and out of its face
        s = job(at("wall"), walls=[dict(copy.deepcopy(WALL), masonry={"sides": ["right"], "coping": False})])
        sw = M.lay(at("wall"), s, reach_m=30)
        check(s["walls"][0]["rows"] == WALL["rows"], "a wall's own rows are left alone")
        V, L, S = read(at("wall"), sw)
        check(S.sum() == len(L) and L.max() < len(V) and len(V) == sw["counts"]["verts"], "the files agree with their counts")
        check(np.abs(V[:, 0]).max() < 35, "no stone beyond the reach: %.1f" % np.abs(V[:, 0]).max())
        check(-1.12 < V[:, 1].min() < -1.04 and V[:, 1].max() <= -0.98, "the stones stand out of the face: %.3f to %.3f" % (V[:, 1].min(), V[:, 1].max()))
        check(V[:, 2].max() <= 15.03 and V[:, 2].min() > 8.9, "from a little under the ground to the top: %.2f to %.2f" % (V[:, 2].min(), V[:, 2].max()))
        near = np.abs(V[:, 0]) < 3
        check(near.sum() / 6 > 3 * (np.abs(V[:, 0]) > 24).sum() / 12, "finer near the camera")
        front = np.zeros((60, 50), bool)                        # how much of a 6 x 5 m stretch stands proud of the joints
        k = near & (V[:, 1] < -1.02) & (V[:, 2] > 10)
        front[np.clip(((V[k, 0] + 3) * 10).astype(int), 0, 59), np.clip(((V[k, 2] - 10) * 10).astype(int), 0, 49)] = True
        check(front.mean() > 0.8, "the face is laid all over: %.2f" % front.mean())
        again = M.lay(at("wall"), s, reach_m=30)
        check(again["sha256"] == sw["sha256"], "the same wall is laid the same")
        check(M.lay(at("wall"), s, reach_m=30, seed=2)["sha256"] != sw["sha256"], "and another seed lays another")
        few = M.lay(at("wall"), s, reach_m=30, max_faces=40000)
        check(few["counts"]["faces"] <= 40000 and few.get("coarsened", 0) > 1, "a budget coarsens the stones: %s" % few["counts"])

        # the faults it must refuse
        for what, bad in (("key", dict(gates=[dict(GATE, hieght=3)])), ("choice", dict(gates=[dict(GATE, head="round")])),
                          ("opening", dict(gates=[dict(GATE, opening_w=12)])), ("missing", dict(towers=[{"name": "T", "at": [0, 0]}])),
                          ("loop", dict(towers=[dict(TOWER, loops=[{"z": 20}])])), ("paving", dict(lines=[dict(STREET, paving={"kind": "tarmac"})])),
                          ("side", dict(walls=[dict(WALL, masonry={"sides": ["up"]})]))):
            try:
                M.lay(at("bad"), job(at("bad"), **bad))
                check(False, "a bad %s is refused" % what)
            except ValueError:
                pass

        # a gate and a tower: solids behind the stones, and a passage you can walk through
        for head in ("arch", "lintel"):
            s = job(at(head), gates=[dict(GATE, head=head, leaves=False, crenels=False)])
            sw = M.lay(at(head), s)
            V, L, S = read(at(head), sw)
            n = len(V)
            w = M.Work(at(head), s)
            M.lay_gate(w, s["gates"][0], 0)
            bad = open_edges([f[0] for f in w.parts[-1]["plain"]])
            check(not bad, "the %s gate's solid is closed: %d open edges %s" % (head, len(bad), bad[:3]))
            x, y, z = V[:, 0], V[:, 1], V[:, 2] - 10
            inside = (np.hypot(x, np.maximum(z - 2.6, 0) if head == "arch" else 0 * z) < 1.7) & (z > 0) & (z < 4.3)
            check(not inside.any(), "the %s is clear: %d of %d points in it" % (head, inside.sum(), n))
            check((z > 7.3).any() and np.abs(x).max() < 5.2, "the gate is its own size")
        for shape in ("round", "square"):
            for top in ("crenels", "cone", "flat"):
                s = job(at("tower"), towers=[dict(TOWER, shape=shape, top=top)])
                w = M.Work(at("tower"), s)
                M.lay_tower(w, s["towers"][0], 0)
                bad = open_edges([f[0] for f in w.parts[-1]["plain"]])
                check(not bad, "the %s %s tower's solid is closed: %d open edges %s" % (shape, top, len(bad), bad[:3]))
                M.lay(at("tower"), s)
                V = read(at("tower"), s["stonework"])[0]
                slit = (np.abs(V[:, 0]) < 0.05) & (V[:, 2] > 12.1) & (V[:, 2] < 13.0) & (V[:, 1] < 0.9)
                check(shape == "square" or not (slit & (V[:, 1] < 0.02)).any(), "nothing is laid across a loop (%s)" % shape)
        s = job(at("tower"), walls=[copy.deepcopy(WALL)], towers=[dict(TOWER, r=2.0, at=[0, 0])])
        check(K.wall_tower_problems(s) and not K.wall_tower_problems(dict(s, towers=[dict(TOWER, r=3.0, at=[0, 0])])),
              "the kit's check knows a laid tower no wider than its wall")

        # streets
        for kind in M.PAVING_KINDS:
            for drain in ("centre", "sides", None):
                s = job(at("street"), lines=[dict(copy.deepcopy(STREET), paving={"kind": kind, "drain": drain})])
                sw = M.lay(at("street"), s)
                V, L, S = read(at("street"), sw)
                check(V[:, 2].min() > 10.18 and V[:, 2].max() < 10.55, "%s, drain %s: over the street and no step in it: %.3f to %.3f" % (kind, drain, V[:, 2].min(), V[:, 2].max()))
                mid, side = (V[(np.abs(V[:, 0]) > a) & (np.abs(V[:, 0]) < b), 2].mean() for a, b in ((0, .15), (1.2, 1.8)))
                check((mid < side - 0.02) == (drain == "centre"), "%s, drain %s: the middle is at %.3f and the side at %.3f" % (kind, drain, mid, side))

        # the example, whole
        ex = at("town")
        import contextlib
        import io
        import make_example_job
        with contextlib.redirect_stdout(io.StringIO()):
            make_example_job.main(ex, near=True)
        with open(os.path.join(ex, "spec.json"), encoding="utf-8") as fh:
            s = json.load(fh)
        check(len(s["stonework"]["parts"]) == 6, "the example lays its walls, gate, towers and street")
        check(not K.scene_fault_problems(s, ex), "and its wall runs through nothing: %s" % K.scene_fault_problems(s, ex)[:3])
        check(not [p for p in site_credits.account(ex)["problems"] if "stonework" in p], "its files say where they came from")
        import site_scene_usd as X
        s = job(at("both"), walls=[dict(copy.deepcopy(WALL), masonry=True)], gates=[dict(GATE, at=[0, 30])], lines=[dict(copy.deepcopy(STREET), paving=True)],
                render={"engine": "CYCLES", "samples": 2, "resolution": [160, 90]})
        sw = M.lay(at("both"), s, reach_m=12)
        with open(os.path.join(at("both"), "spec.json"), "w") as fh:
            json.dump(s, fh)
        if X.Usd is None:
            print("SKIP the USD half: no usd-core")
        else:
            st = X.Usd.Stage.Open(X.export(at("both"))["stage"])
            got = [X.UsdGeom.Mesh(p) for p in st.Traverse() if str(p.GetPath()).startswith("/World/Stonework/") and p.IsA(X.UsdGeom.Mesh)]
            check(sorted(len(m.GetFaceVertexCountsAttr().Get()) for m in got) == sorted(p["faces"][1] for p in sw["parts"]), "the stage has every stone")
        exe = K.find_blender()
        if not exe:
            print("SKIP the rendered half: no Blender (set $BLENDER)")
        else:
            def render(path):
                p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.join(HERE, "site_scene_blender.py"),
                                    "--", path, "--out", os.path.join(tmp, "r")], capture_output=True, text=True, errors="replace")
                return p.returncode, (p.stdout + p.stderr)
            rc, log = render(at("both"))
            check(rc == 0, "it renders: %s" % log[-900:])
            s.pop("stonework")
            with open(os.path.join(at("both"), "spec.json"), "w") as fh:
                json.dump(s, fh)
            rc, log = render(at("both"))
            check(rc == 2 and "site_masonry.py" in log, "a job not laid yet is refused, and told what to run: %d" % rc)
    for m in fails:
        print("FAIL", m[:1100])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
