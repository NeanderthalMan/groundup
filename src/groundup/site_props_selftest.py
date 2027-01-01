#!/usr/bin/env python3
"""Selftest for street props and pinned premade meshes as scatter kinds.

    python3 site_props_selftest.py [--keep DIR]

A stand-in media vault and a mesh written here keep it offline. The USD half needs usd-core and the
rendered half Blender ($BLENDER); each prints a SKIP line without it. --keep leaves the job there.
"""
import array
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import meshes  # noqa: E402
import site_credits  # noqa: E402
import site_scene_kit as K  # noqa: E402

fails = []
OBJ = "".join("v %s %s %s\n" % p for p in ((0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0), (1, .5, 3))) \
    + "f 4 3 2 1\nf 1 2 5\nf 2 3 5\nf 3 4 5\nf 4 1 5\n"


def check(cond, msg):
    if not cond:
        fails.append(msg)


def vault():
    """The least of a caller's media_vault module: front matter beside a file already on disk."""
    m = types.ModuleType("media_vault")
    m.SIDECAR_SUFFIX = ".md"
    m.MediaVaultError = type("MediaVaultError", (RuntimeError,), {})
    m.read_sidecar = lambda p: dict(line.split(": ", 1) for line in open(p).read().splitlines() if ": " in line)
    m.is_lfs_pointer = lambda p: False
    m.fetch = lambda p, root=None: p
    m.sha256 = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
    return m


def main():
    sys.modules["media_vault"] = vault()
    keep = sys.argv[sys.argv.index("--keep") + 1] if "--keep" in sys.argv else None
    with tempfile.TemporaryDirectory() as tmp:
        root, job = os.path.join(tmp, "root"), keep or os.path.join(tmp, "job")
        os.makedirs(root)
        os.makedirs(job, exist_ok=True)

        def pin(name, licence="CC-BY-4.0", sha=None, extra="attribution: Urn by A. Person\nsource_url: https://example.org/urn\n"):
            with open(os.path.join(root, name), "w") as fh:
                fh.write(OBJ)
            with open(os.path.join(root, name + ".md"), "w") as fh:
                fh.write("licence: %s\nsha256: %s\n%s" % (licence, sha or hashlib.sha256(OBJ.encode()).hexdigest(), extra))
        new = lambda: K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), layers=("clutter",))
        pin("urn.obj")
        sc, rnd = new(), random.Random(4)
        size = sc.mesh_kind("urn", {"path": "urn.obj", "licence": "CC-BY-4.0"}, job, root=root)
        check(all(abs(a - b) < 1e-5 for a, b in zip(size, (2, 1, 3))), "a mesh's own size: %s" % (size,))
        for bad, why in ((dict(licence="CC-BY-NC-4.0"), "commercial"), (dict(sha="0" * 64), "sha256"), (dict(extra=""), "attribution"),
                         (dict(licence="CC0-1.0"), "one of them is wrong")):
            pin("bad.obj", **bad)
            try:
                new().mesh_kind("bad", {"path": "bad.obj", "licence": "CC-BY-NC-4.0" if why == "commercial" else "CC-BY-4.0"}, job, root=root)
                check(False, "a mesh with a bad %s is refused" % why)
            except meshes.MeshError as exc:
                check(why in str(exc), "and says why (%s): %s" % (why, exc))
        for args in (("anvil", "clutter"), ("urn2", "sky")):
            try:
                sc.mesh_kind(args[0], {"path": "urn.obj", "licence": "CC-BY-4.0"}, job, layer=args[1], root=root)
                check(False, "mesh_kind refuses %s" % (args,))
            except ValueError:
                pass
        row = {}
        for i, k in enumerate(K.PROP_SIZES):                       # every prop in two ranks, the mesh at the end
            x, y = (i % 7) * 2.7 - 8.1, (i // 7) * 3.2
            check(sc.prop(k, x, y, 0.0, rnd, math.cos(.5), math.sin(.5)), "%s is placed" % k)
            row[k] = list(sc.rows[-8:])
        check(sc.place("urn", 10.2, 1.5, 0, height=1.5), "the mesh is placed")
        check([round(c, 4) for c in sc.rows[-5:-2]] == [1.0, 0.5, 1.5], "in its own proportions: %s" % sc.rows[-5:-2])
        for k, (lo, hi) in K.PROP_SIZES.items():
            check(all(a - 1e-4 <= c <= b + 0.03 for a, c, b in zip(lo, row[k][3:6], hi)), "%s is its real size: %s" % (k, row[k][3:6]))
            vs, faces, _ = K.archetype_mesh(K.SCATTER_KINDS[k][1], K.SCATTER_KINDS[k][4], 1.0, 1.0, 1.0)
            check(all(-.55 <= x <= .55 and -.55 <= y <= .55 and -1e-6 <= z <= 1.001 for x, y, z in vs), "%s stays in its box" % k)
            edges = {}
            for f in faces:
                for a, b in zip(f, f[1:] + f[:1]):
                    edges[(a, b)] = edges.get((a, b), 0) + 1
            check(all(edges.get((b, a)) == n == 1 for (a, b), n in edges.items()), "%s is closed, its faces all one way out" % k)
        block = sc.write(job, 4, "GENERATED: a test street")
        urn = block["kinds"][-1]
        check(urn["library"]["licence"] == "CC-BY-4.0" and urn["library"]["credit"] == "Urn by A. Person" and len(urn["library"]["sha256"]) == 64,
              "the kind has the mesh's licence, credit and sha256: %s" % urn)
        array.array("f", [0.0] * 9).tofile(open(os.path.join(job, "h.f32"), "wb"))
        open(os.path.join(job, "z.u8"), "wb").write(bytes(9))
        spec = {"meta": {"place": "street", "commit": "t", "rebuild": "", "frame": ""}, "sea": False, "sun": {"azimuth_deg": 210, "elevation_deg": 40},
                "world": {"sky": {}}, "scatter": block,
                "terrain": {"nu": 3, "nv": 3, "u0": -200, "v0": -200, "step": 200, "u_axis_en": [1, 0], "v_axis_en": [0, 1],
                            "heights": "h.f32", "zones": "z.u8", "source": "t"},
                "render": {"engine": "CYCLES", "samples": 4, "resolution": [160, 90]},
                "cameras": [{"name": "props", "eye": [0.5, -9.0, 3.4], "target": [0.5, 2, 0.2], "lens": 18}]}
        with open(os.path.join(job, "spec.json"), "w") as fh:
            json.dump(spec, fh)
        acc = site_credits.account(job)
        check(not acc["problems"] and acc["credits"] == ["Urn by A. Person"], "the credits name the mesh: %s %s" % (acc["credits"], acc["problems"]))
        import site_scene_usd as X
        if X.Usd is None:
            print("SKIP the USD half: no usd-core")
        else:
            st = X.Usd.Stage.Open(X.export(job)["stage"])
            p = [p for p in st.Traverse(X.Usd.PrimAllPrimsPredicate) if p.GetName().startswith("urn")]
            check(p and p[0].GetCustomDataByKey("groundup").get("licence") == "CC-BY-4.0", "the stage has the mesh and its licence")
        exe = K.find_blender()
        if not exe:
            print("SKIP the rendered half: no Blender (set $BLENDER)")
        else:
            out = os.path.join(tmp, "r")
            p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.join(HERE, "site_scene_blender.py"),
                                "--", job, "--out", out], capture_output=True, text=True, errors="replace")
            check(p.returncode == 0, "the street renders: %s" % (p.stdout + p.stderr)[-900:])
            if p.returncode == 0:
                got = json.load(open(os.path.join(out, "result.json")))["scatter"]
                check(got.get("urn") == 1 and got.get("anvil") == 1, "every prop is drawn: %s" % got)
    for m in fails:
        print("FAIL", m[:1100])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
