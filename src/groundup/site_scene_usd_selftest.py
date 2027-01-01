#!/usr/bin/env python3
"""Selftest for site_scene_usd.py: a job written as OpenUSD.

    python3 site_scene_usd_selftest.py

Needs the ``usd-core`` package and prints a SKIP line without it. A small job with one of
everything (walls, a terrace, fill, a hero, footprints, library models with seasons and states,
a bank, a moving camera and sun) and the render kit's example job are exported, passed through
USD's own compliance checker (what ``usdchecker`` runs) and read back. When Blender is found
($BLENDER) it builds the same two jobs, and its result.json counts, every object's bounds and
the cameras must agree with the stage.
"""
import array
import json
import math
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, "render_kit"))
import site_scene_kit as K  # noqa: E402
import site_scene_usd as X  # noqa: E402

fails, ran = [], []


def check(cond, msg):
    ran.append(msg)
    if not cond:
        fails.append(msg)


def write_glb(path, wide, tall, names):
    """A tree-like .glb, Y up as glTF is: a trunk box and a wider crown box, a material each."""
    blob, views, accs, prims = b"", [], [], []
    for i, (w, y0, y1) in enumerate(((wide / 4, 0, tall / 2), (wide, tall / 2, tall))):
        pts, faces = X.block(0.5, 0, y0, y1 - y0, w, w / 2)
        pos = b"".join(struct.pack("<3f", x, z, -y) for x, y, z in pts)
        ix = b"".join(struct.pack("<3H", f[0], f[k], f[k + 1]) for f in faces for k in (1, 2))
        for data, comp, typ, n in ((pos, 5126, "VEC3", 8), (ix, 5123, "SCALAR", 36)):
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
            a = {"bufferView": len(views) - 1, "componentType": comp, "type": typ, "count": n}
            if typ == "VEC3":
                a.update(min=[0.5 - w / 2, y0, -w / 4], max=[0.5 + w / 2, y1, w / 4])
            accs.append(a)
            blob += data
        prims.append({"attributes": {"POSITION": len(accs) - 2}, "indices": len(accs) - 1, "material": i})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0, "scale": [2, 2, 2]}], "meshes": [{"primitives": prims}],
           "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [.2, .1, .05, 1]}} for n in names],
           "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accs}
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(blob)) + struct.pack("<I4s", len(js), b"JSON")
                 + js + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def write_library(d):
    """A library of one seasonal preset (two models a season), a burnt state, a sidecar licence."""
    lib = {"source": "test library", "kinds": {"oak": "oak"}, "presets": {}, "states": {}}
    for s, tall in (("summer", 6.0), ("winter", 5.0)):
        for state in ("", "@burnt"):
            key, recs = "oak-" + s, []
            os.makedirs(os.path.join(d, key + state))
            for i in range(2):
                rel = "%s%s/%s_%d%s.glb" % (key, state, key, i, state.replace("@", "_"))
                names = ["char", "ash"] if state else ["d5a_slot0", "d5a_slot1"]
                write_glb(os.path.join(d, rel), 2.0 + i, tall / (2 if state else 1), names)
                with open(os.path.join(d, rel[:-4] + ".json"), "w") as fh:
                    json.dump({"licence": "BSD-3-Clause"}, fh)
                recs.append({"name": rel, "glb": rel, "glb_sha256": "%064d" % i, "frame_m": [4, 4, 2 * tall]})
            if state:
                lib["states"][key] = {"burnt": recs}
            else:
                lib["presets"][key] = recs
    with open(os.path.join(d, "library.json"), "w") as fh:
        json.dump(lib, fh)
    return os.path.join(d, "library.json")


def rows_file(d, name, rows):
    with open(os.path.join(d, name), "wb") as fh:
        array.array("f", [v for r in rows for v in r]).tofile(fh)


def write_job(d, lib):
    n = 9
    rows_file(d, "h.f32", [[3.0 * math.sin(i / 2.0) + j for j in range(n)] for i in range(n)])
    for name, data in (("z.u8", [k % 4 for k in range(n * n)]), ("c.u8", [0, 1, 0]), ("k.u8", [0, 0, 1, 0, 2]),
                       ("ek.u8", [0, 0])):
        with open(os.path.join(d, name), "wb") as fh:
            fh.write(bytes(data))
    rows_file(d, "fill.f32", [[10, 20, 1, 6, 12, 8, 1, 0], [-20, 5, 0, 9, 10, 10, .6, .8], [30, -10, 2, 5, 9, 7, 0, 1]])
    rows_file(d, "sc.f32", [[5, 5, 1, 4, 3, 7, .4, 0], [9, 5, 1, 4, 4, 8, 1.4, 0], [15, 8, 0, 9, 3, 2, 2.0, .2],
                            [-9, 5, 1, 5, 4, 9, 3.0, 0], [0, -9, 0, 2, 2, 1, 0, 0]])
    rows_file(d, "ec.f32", [[0, 12, 0, .6, .6, 1.8, 0, 0], [3, 12, 0, .6, .6, 1.8, 1, 0]])
    rows_file(d, "b.f32", [[40, 40, 2, .5, 1, 0], [50, 40, 2, 1.5, 1, 0]])
    write_glb(os.path.join(d, "bank.glb"), 3.0, 2.0, ["leaf", "rock"])
    kinds = [{"name": "oak", "layer": "trees", "shape": "broadleaf", "material": "bark", "material2": "broadleaf",
              "count": 3}, {"name": "boat", "layer": "hulls", "shape": "hull", "material": "timber", "count": 1},
             {"name": "heap", "layer": "off", "shape": "mound", "material": "timber", "count": 1}]
    K.proclib_attach(kinds, d, library=lib, season="summer", state="")
    ring = [[30 * math.cos(a / 8 * math.pi), 30 * math.sin(a / 8 * math.pi)] for a in range(17)]
    spec = {
        "kit": {"version": K.KIT_VERSION},
        "meta": {"place": "t", "title": "Test", "commit": "abc", "rebuild": "x", "frame": "f", "notes": ["n"]},
        "terrain": {"nu": n, "nv": n, "u0": -80.0, "v0": -80.0, "step": 20.0, "u_axis_en": [1, 0], "v_axis_en": [0, 1],
                    "heights": "h.f32", "zones": "z.u8", "source": "test ground", "dem": {"licence": "public domain"}},
        "walls": [{"rows": [[0, 0, 2, 0, 5, 0], [0, 9, 2, 9, 6, 0], [3, 18, 5, 17, 6, 0]], "material": "basalt",
                   "props": {"name": "Wall", "source": "survey 1"}}],
        "terraces": [{"rows": [[*p, p[0] * .8, p[1] * .8] for p in ring], "level": 9.0, "foot": 2.0, "closed": True,
                      "parapet": [[*p, p[0] * .97, p[1] * .97, 10.0, 9.0] for p in ring], "repair": .2,
                      "band_lo": 2.0, "band_hi": 9.0, "props": {"name": "Terrace"}}],
        "fill": {"rows": "fill.f32", "classes_file": "c.u8", "stride": 8, "count": 3, "source": "made up",
                 "classes": [{"name": "house", "shape": "pitched", "material": "timber", "material2": "basalt"},
                             {"name": "hut", "shape": "roundhouse", "material": "timber"}]},
        "scatter": {"rows": "sc.f32", "kinds_file": "k.u8", "stride": 8, "count": 5, "kinds": kinds,
                    "layers": {"trees": True, "hulls": True, "off": False}, "source": "seed 1"},
        "economy": {"source": "manifest", "layers": {"life": True},
                    "tracks": [{"name": "path", "mode": "foot", "ribbons": [
                        {"material": "timber", "rows": [[0, 0, 3, 0, 1, 1.2, 1, 0], [0, 9, 3, 9, 2, 2.2, 2, 1]]}]}],
                    "instances": {"rows": "ec.f32", "kinds_file": "ek.u8", "stride": 8, "count": 2, "kinds": [
                        {"name": "person", "layer": "life", "shape": "figure", "material": "timber", "show_m": 300}]}},
        "banks": {"rows": "b.f32", "stride": 6, "count": 2, "key": "hedge", "near_m": 20, "mid_m": 90, "source": "bake",
                  "variants": [{"name": "hedge_0", "files": {k: "bank.glb" for k in ("hero", "mid", "far")}}]},
        "hero": {"collection": "Hall", "props": {"source": "plan", "licence": "CC0-1.0"}, "parts": [
            {"name": "drum", "kind": "lathe", "at": [60, 0], "seg": 12, "z0": 1, "profile": [[5, 0], [5, 8], [0, 12]],
             "material": "basalt"},
            {"name": "base", "kind": "box", "at": [60, 0], "axis": [.8, .6], "w": 20, "d": 14, "z0": 0, "h": 1,
             "material": "basalt", "props": {"source": "its own"}},
            {"name": "cap", "kind": "pyramid", "at": [60, 30], "axis": [1, 0], "w": 6, "d": 6, "z0": 0, "h": 5,
             "material": "gold"}]},
        "lines": [{"rows": [[-50, 0, -47, 0, 1, 0], [-50, 30, -47, 30, 1, 0]], "material": "water",
                   "props": {"name": "Channel"}}],
        "polys": [{"ring": [[-30, -30], [-30, -20], [-20, -20], [-22, -30]], "base": 2, "height": 7,
                   "material": "timber", "props": {"name": "Block"}}],
        "points": [{"at": [-60, 10], "base": 1, "shape": "cyl", "dims": [3, 9], "material": "timber",
                    "props": {"name": "Silo"}},
                   {"at": [-60, 30], "base": 1, "shape": "box", "dims": [8, 4, 6], "rot_deg": 30, "material": "timber",
                    "props": {"name": "Shed"}},
                   {"at": [-60, 50], "base": 1, "shape": "hipped", "dims": [8, 5, 6], "rot_deg": 70,
                    "material": "timber", "material2": "basalt", "props": {"name": "Barn"}}],
        "sun": {"azimuth_deg": 200, "elevation_deg": 40, "energy": 5,
                "keys": [{"frame": 1}, {"frame": 9, "elevation_deg": 30}]},
        "world": {"color": "#8090a0", "strength": .4},
        "cameras": [{"name": "dolly", "eye": [0, -90, 20], "target": [0, 0, 5], "lens": 35,
                     "keys": [{"frame": 1}, {"frame": 9, "eye": [30, -80, 25], "lens": 50}]},
                    {"name": "cut", "eye": [0, -90, 20], "target": [0, 0, 5], "lens": 35, "interp": "hold",
                     "keys": [{"frame": 1}, {"frame": 5, "eye": [60, 60, 30]}]},
                    {"name": "plan", "eye": [0, 0, 300], "target": [0, 0, 0], "ortho_scale": 200}],
        "render": {"engine": "CYCLES", "resolution": [1600, 900], "frames": [1, 9], "fps": 25}}
    with open(os.path.join(d, "spec.json"), "w") as fh:
        json.dump(spec, fh)
    return spec


def near(a, b, tol=1e-3):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def compliant(path, what):
    """Passes what usdchecker runs: UsdUtils' compliance checker or, in a USD that has dropped
    it, every validator in UsdValidation. Not both: in 25.08 the validators' first parallel run
    can raise from inside USD."""
    from pxr import Usd, UsdUtils
    if not hasattr(UsdUtils, "ComplianceChecker"):
        from pxr import UsdValidation as V
        errs = V.ValidationContext(V.ValidationRegistry().GetOrLoadAllValidators()).Validate(Usd.Stage.Open(path))
        bad = [e.GetErrorAsString() for e in errs if e.GetType() == V.ValidationErrorType.Error]
        check(not bad, "%s passes USD's validators: %s" % (what, bad[:4]))
        return
    c = UsdUtils.ComplianceChecker(arkit=False, skipARKitRootLayerCheck=False, rootPackageOnly=False,
                                   skipVariants=False, verbose=False)
    c.CheckCompliance(path)
    bad = c.GetErrors() + c.GetFailedChecks()
    check(not bad, "%s passes the compliance checker: %s" % (what, bad[:4]))


def counts_of(stage):
    """{kind: instances} read from the instancers' own protoIndices, not from a stored number."""
    from pxr import UsdGeom
    got = {}
    for p in stage.Traverse():
        if p.IsA(UsdGeom.PointInstancer):
            protos = UsdGeom.PointInstancer(p).GetPrototypesRel().GetTargets()
            kinds = [t.name for t in protos]
            for i in UsdGeom.PointInstancer(p).GetProtoIndicesAttr().Get():
                got[kinds[i]] = got.get(kinds[i], 0) + 1
    return got


def by_kind(got, names):
    return {n: sum(c for k, c in got.items() if k == n or k.startswith(n + "_") and k[len(n) + 1:].isdigit())
            for n in names}


def stage_checks(out, spec):
    from pxr import Usd, UsdGeom, UsdShade
    st = Usd.Stage.Open(out["stage"])
    check(UsdGeom.GetStageUpAxis(st) == "Z" and UsdGeom.GetStageMetersPerUnit(st) == 1.0
          and st.GetDefaultPrim().GetPath() == "/World", "metres, Z up, a default prim")
    check((st.GetStartTimeCode(), st.GetEndTimeCode(), st.GetTimeCodesPerSecond()) == (1, 9, 25), "the frame range and rate")
    meta = st.GetRootLayer().customLayerData.get("groundup", {})
    check(meta.get("commit") == "abc" and "n" in meta.get("notes", ""), "the stage carries the job's commit and notes")
    G = lambda p: (st.GetPrimAtPath(p).GetCustomDataByKey("groundup") or {})
    for path, want in (("/World/Ground/Terrain", {"source": "test ground", "licence": "public domain"}),
                       ("/World/Walls/Wall", {"source": "survey 1"}), ("/World/Fill/house", {"source": "made up", "count": 2}),
                       ("/World/Features/Hall/drum", {"source": "plan", "licence": "CC0-1.0"}),
                       ("/World/Features/Hall/base", {"source": "its own", "licence": "CC0-1.0"}),
                       ("/World/Scatter/trees", {"source": "seed 1", "count": 3}),
                       ("/World/Scatter/trees/Prototypes/oak_00", {"source": "test library", "licence": "BSD-3-Clause"}),
                       ("/World/Economy/Instances/life", {"source": "manifest"}), ("/World/Banks", {"source": "bake"})):
        got = G(path)
        check(all(got.get(k) == v for k, v in want.items()), "%s carries %s: %s" % (path, want, got))
    check("licence" not in G("/World/Walls/Wall"), "no licence is made up where the job has none")
    check(not st.GetPrimAtPath("/World/Scatter/off"), "a layer switched off is not written")
    for p in st.Traverse():
        if p.IsA(UsdGeom.Mesh) and "/Prototypes/" not in str(p.GetPath()):
            subs = UsdGeom.Subset.GetAllGeomSubsets(UsdGeom.Imageable(p))
            nrm = UsdGeom.Mesh(p).GetNormalsAttr().Get()
            check(nrm and all(abs(n.GetLength() - 1) < 1e-3 for n in nrm), "%s has unit normals" % p.GetPath())
            check(all(UsdShade.MaterialBindingAPI(x).ComputeBoundMaterial()[0]
                      for x in ([s.GetPrim() for s in subs] or [p])), "%s has its material" % p.GetPath())

    # a library prototype: a unit box whatever its variant, its other seasons and states reachable
    oak = st.GetPrimAtPath("/World/Scatter/trees/Prototypes/oak_00")
    sets = oak.GetVariantSets()
    check({n: sets.GetVariantSelection(n) for n in ("lod", "season", "state")}
          == {"lod": "full", "season": "summer", "state": "living"}, "the selected variants are the job's own")
    box = lambda p: UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default"]).ComputeRelativeBound(
        p, p.GetParent()).ComputeAlignedRange()
    tris = lambda: [str(p.GetPath()) for p in Usd.PrimRange(oak) if p.IsA(UsdGeom.Mesh)]
    for season in ("summer", "winter"):
        sets.SetSelection("season", season)
        b = box(oak)
        check(tris() == [str(oak.GetPath()) + "/Model/Mesh"] and near(b.GetMin(), (-.5, -.5, 0))
              and near(b.GetMax(), (.5, .5, 1)), "%s fills the unit box: %s" % (season, b))
        refs = {s.layer.identifier for s in oak.GetPrimAtPath("Model/Mesh").GetPrimStack()}
        check(any("oak_%s_0" % season in r for r in refs), "%s references its own model: %s" % (season, refs))
    leaf = UsdShade.MaterialBindingAPI(oak.GetPrimAtPath("Model/Mesh/slot1")).ComputeBoundMaterial()[0]
    check(leaf and leaf.GetPath().name == "broadleaf", "a living model wears the kind's own materials")
    sets.SetSelection("state", "burnt")
    check(abs(box(oak).GetMax()[2] - 0.5) < 1e-3, "a burnt state keeps its height against the living tree")
    sets.SetSelection("lod", "massing")
    check(tris() == [str(oak.GetPath()) + "/Massing"], "the massing level is the archetype")
    bank = st.GetPrimAtPath("/World/Banks/Prototypes/hedge_0").GetVariantSets()
    check(bank.GetVariantSet("lod").GetVariantNames() == ["far", "hero", "mid"], "a bank has its three levels")

    # the cameras, through the kit's own path
    from pxr import Gf
    for c in spec["cameras"]:
        cam = UsdGeom.Camera(st.GetPrimAtPath("/World/Cameras/" + c["name"]))
        for f in (1, 4, 5, 9):
            v, g = K.camera_at(c, f), cam.GetCamera(f)
            check(near(g.frustum.GetPosition(), v["eye"], 1e-4), "%s stands right at frame %d" % (c["name"], f))
            if "lens" in v:
                want = (Gf.Vec3d(*v["target"]) - Gf.Vec3d(*v["eye"])).GetNormalized()
                check(near(g.frustum.ComputeViewDirection(), want, 1e-5), "%s looks at its target" % c["name"])
                check(abs(g.GetFieldOfView(Gf.Camera.FOVHorizontal) - math.degrees(2 * math.atan(18 / v["lens"]))) < 1e-3,
                      "%s has its lens at frame %d" % (c["name"], f))
    plan = UsdGeom.Camera(st.GetPrimAtPath("/World/Cameras/plan")).GetCamera(1).frustum.GetWindow()
    check(abs(plan.GetSize()[0] - 200) < 1e-3, "the plan is its ortho_scale across")


DUMP = r'''
import bpy, json, sys
from mathutils import Vector
bpy.context.view_layer.update()
out = {"box": {}, "cam": {}}
for o in bpy.context.scene.objects:
    if o.type == "MESH" and not o.hide_render and o.data.polygons:
        ps = [o.matrix_world @ v.co for v in o.data.vertices]
        out["box"].setdefault(o.name, [[f(p[k] for p in ps) for k in range(3)] for f in (min, max)])
out["inst"] = [[list(r) for r in i.matrix_world.transposed()]
               for i in bpy.context.evaluated_depsgraph_get().object_instances if i.is_instance][:200]
for f in (1, 5, 9):
    bpy.context.scene.frame_set(f)
    for o in bpy.context.scene.objects:
        if o.type in ("CAMERA", "LIGHT"):
            out["cam"]["%s@%d" % (o.name, f)] = [list(r) for r in o.matrix_world.transposed()]
print("DUMP " + json.dumps(out))
'''


def blender_checks(exe, job, out, moving, tmp):
    from pxr import Usd, UsdGeom
    built = job + "-built"
    p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P",
                        os.path.join(HERE, "site_scene_blender.py"), "--", job, "--out", built, "--no-render"],
                       capture_output=True, text=True, errors="replace")
    check(p.returncode == 0, "Blender builds %s: %s" % (os.path.basename(job), p.stderr[-800:]))
    if p.returncode:
        return
    with open(os.path.join(built, "result.json")) as fh:
        res = json.load(fh)
    want = dict(res["scatter"], **res["economy"])
    st = Usd.Stage.Open(out["stage"])
    got = by_kind(counts_of(st), want)
    check(want and got == want, "the instancers hold result.json's counts: %s, want %s" % (got, want))
    script = os.path.join(tmp, "dump.py")
    with open(script, "w") as fh:
        fh.write(DUMP)
    p = subprocess.run([exe, "-b", os.path.join(built, res["blend"]), "-P", script], capture_output=True, text=True,
                       errors="replace")
    d = json.loads(next(ln for ln in p.stdout.splitlines() if ln.startswith("DUMP "))[5:])
    cache, ours = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default"]), []
    for q in st.Traverse():
        if q.IsA(UsdGeom.Mesh) and "/Prototypes/" not in str(q.GetPath()):
            r = cache.ComputeWorldBound(q).ComputeAlignedRange()
            ours.append((str(q.GetPath()), list(r.GetMin()), list(r.GetMax())))
    for name, (lo, hi) in d["box"].items():
        check(any(near(lo, a, .02) and near(hi, b, .02) for _, a, b in ours),
              "%s stands where Blender has it: %s %s" % (name, lo, hi))
    check(len(ours) == len(d["box"]), "as many meshes as Blender has: %d, %d" % (len(ours), len(d["box"])))
    if moving:
        mine = []
        for q in st.Traverse():
            if q.IsA(UsdGeom.PointInstancer):
                mine += list(UsdGeom.PointInstancer(q).ComputeInstanceTransformsAtTime(
                    1, 1, UsdGeom.PointInstancer.ExcludeProtoXform))
        check(len(mine) == len(d["inst"]) == 8, "as many instances: %d, %d" % (len(mine), len(d["inst"])))
        for m in d["inst"]:                            # orientations are half floats: 0.01 in 10 m
            check(any(all(near(u.GetRow(i), m[i], .02) for i in range(4)) for u in mine),
                  "an instance is placed, turned and sized as Blender does it: %s" % m)
        for key, m in d["cam"].items():
            name, f = key.rsplit("@", 1)
            at = "/World/Lights/Sun" if name == "Sun" else "/World/Cameras/" + name[4:]
            u = UsdGeom.Xformable(st.GetPrimAtPath(at)).GetLocalTransformation(float(f))
            rows = range(3) if name == "Sun" else range(4)
            check(all(near(u.GetRow(i), m[i], 2e-3) for i in ([2] if name == "Sun" else rows)),
                  "%s at frame %s matches Blender's: %s, %s" % (name, f, u, m))


def air_checks(tmp):
    """Volumes and fires, from files named as baked (their contents are not read here)."""
    import site_scene_render_selftest as R
    d = os.path.join(tmp, "air")
    os.makedirs(os.path.join(d, "volumes"))
    R.write_job(d, frames=[1, 3])
    with open(os.path.join(d, "spec.json")) as fh:
        sp = json.load(fh)
    sp.update(volumes=[dict(R.PLUME, file="volumes/forge.####.vdb"), dict(R.MIST, file="volumes/mist.vdb", source="declared")],
              fires=[R.COALS], world={"sky": {}})
    for n in ("forge.0001", "forge.0002", "forge.0003", "mist"):
        open(os.path.join(d, "volumes", n + ".vdb"), "wb").close()
    with open(os.path.join(d, "spec.json"), "w") as fh:
        json.dump(sp, fh)
    out = X.export(d, os.path.join(tmp, "air-usd"))
    compliant(out["stage"], "the air job")
    st = X.Usd.Stage.Open(out["stage"])
    paths = st.GetPrimAtPath("/World/Air/forge/density").GetAttribute("filePath")
    check([paths.Get(f).path for f in (1, 2, 3)] == ["./volumes/forge.%04d.vdb" % f for f in (1, 2, 3)],
          "a moving volume names a file a frame")
    check(st.GetPrimAtPath("/World/Air/mist").GetCustomDataByKey("groundup:source") == "declared", "a volume keeps its source")
    fire = X.UsdLux.SphereLight(st.GetPrimAtPath("/World/Air/coals"))
    got = [fire.GetIntensityAttr().Get(f) for f in (1, 2, 3)]
    check(fire.GetColorTemperatureAttr().Get() == 1900 and len(set(got)) == 3 and near([sum(got) / 3], [400000 * 7e-5 / 3.14159], 5),
          "a fire flickers about its lumens: %s" % got)
    check(st.GetPrimAtPath("/World/Lights/Sky").GetAttribute("inputs:color").Get()[2] > 1, "a physical sky leaves a blue dome")


def main():
    if X.Usd is None:
        print("SKIP: usd-core is not installed")
        return 0
    import make_example_job
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        lib_dir, job, ex = (os.path.join(tmp, n) for n in ("lib", "job", "example"))
        os.makedirs(lib_dir)
        os.makedirs(job)
        lib = write_library(lib_dir)
        spec = write_job(job, lib)
        out = X.export(job, os.path.join(tmp, "usd"), library=lib)
        check(out["scatter"] == {"oak": 3, "boat": 1} and out["economy"] == {"person": 2} and out["banks"] == 2,
              "the export reports its counts: %s" % out)
        check(len(out["models"]) == 9, "each model is converted once: %s" % out["models"])
        compliant(out["stage"], "the small job")
        for m in out["models"][:2]:
            compliant(os.path.join(tmp, "usd", m), m)
        stage_checks(out, spec)
        alone = X.export(job, os.path.join(tmp, "alone"), ascii_=True)
        check(alone["stage"].endswith(".usda") and len(alone["models"]) == 3, "a job alone exports only what it carries")
        again = X.export(job, os.path.join(tmp, "again"), ascii_=True)
        with open(alone["stage"]) as a, open(again["stage"]) as b:
            check(a.read() == b.read(), "the same job writes the same stage")
        air_checks(tmp)
        make_example_job.main(ex)
        ex_out = X.export(ex, os.path.join(tmp, "ex-usd"))
        compliant(ex_out["stage"], "the example job")
        try:
            X.Job(job).file("../lib/library.json")
            check(False, "a file outside the job is refused")
        except X.UsdExportError:
            check(True, "a file outside the job is refused")
        exe = K.find_blender()
        if exe:
            blender_checks(exe, job, out, True, tmp)
            blender_checks(exe, ex, ex_out, False, tmp)
        else:
            print("SKIP the comparison with Blender: none found (set $BLENDER)")
    for m in fails:
        print("FAIL", m[:900])
    print("%d checks, %d failed" % (len(ran), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
