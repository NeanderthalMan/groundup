#!/usr/bin/env python3
"""Write a site-kit job as an OpenUSD stage, so a scene opens outside Blender.

    python3 site_scene_usd.py JOB_DIR [--out DIR] [--library library.json] [--ascii]

Reads the same JOB_DIR/spec.json and binary rows site_scene_blender.py does and writes
DIR/scene.usdc (default JOB_DIR/usd/): metres, Z up, east +X, north +Y. Runs in plain Python and
needs only the ``usd-core`` package (``pip install "groundup[usd]"``), not Blender.

    /World/Ground      the terrain mesh (a colour and a zone id per vertex), rivers and the sea
    /World/Walls       walls, terraces, parapets
    /World/Features    lines, footprints, points and the hero's parts
    /World/Fill        one mesh per fill class
    /World/Scatter     one PointInstancer per layer, over its kinds' prototypes
    /World/Economy     tracks, and one PointInstancer per layer
    /World/Banks       one PointInstancer over the baked banks
    /World/GroundCover one PointInstancer of grass, sedge and herb clumps
    /World/Air         smoke and haze as Volumes over their .vdb files, fires as SphereLights
    /World/Guides      where the animals go (trails, ranges, water): purpose guide, never rendered
    /World/Cameras, /World/Lights, /World/Materials

A library model is converted once from its .glb to DIR/models/<name>.usdc, in its own metres, and
referenced. Its prototype carries variant sets:

    lod      full | massing (the kind's archetype); a bank has hero | mid | far
    season   the seasons ``--library`` (else $GROUNDUP_PROCLIB) has for the preset
    state    living and the library's states of that season (burnt, stump, ...)

Without a library the sets hold only what the job carries. The selected variants are the job's own.

**Provenance.** Each prim's customData has a ``groundup`` dictionary with the source, licence,
credit, url and sha256 strings its job entry carries (and only those: nothing is guessed), and
the stage's customLayerData has the job's commit, rebuild line, notes and credits.

**What does not cross.** Materials are UsdPreviewSurface at the palette's flat colour: coursed
stone, the riser's colour bands and box-projected texture maps are Blender shader graphs, and a
material that had one says so in its customData. The terrain's colour is its zone colour, without
the height, slope and field tints. An instancer draws every point, so the kit's distance cuts are
recorded (``show_m``, ``near_m``, ``mid_m``) and left to the renderer.

**Light.** The sun is a normalized DistantLight whose intensity is the lamp's W/m2, and its angle
is the sun's diameter, as UsdLux defines both. Blender's own USD importer departs from that: it
reads the sun 4 times too strong and twice as wide, and skips a sky with no texture (5.1).
"""
import argparse
import array
import ast
import json
import math
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paths  # noqa: E402
import site_scene_kit as K  # noqa: E402

try:
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, UsdVol, Vt
except ImportError:
    Usd = None

PROVENANCE = ("source", "licence", "license", "credit", "attribution", "author", "url", "page",
              "sha256", "glb_sha256", "id", "res", "dataset", "citekey", "doi", "description")
SEASONS = ("spring", "summer", "autumn", "winter")
ZONES = ["#6f7444", "#a29a6c", "#a99a76", "#55603a"]   # site_scene_blender.py's defaults


class UsdExportError(RuntimeError):
    pass


# ── the job, read in plain Python ───────────────────────────────────────────────────────
def builtin(name, _cache={}):
    """A literal table (PALETTE, METALLIC, ALPHA) out of site_scene_blender.py, its one home."""
    if not _cache:
        with open(os.path.join(HERE, "site_scene_blender.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in (
                    "PALETTE", "METALLIC", "ALPHA"):
                _cache[node.targets[0].id] = ast.literal_eval(node.value)
    return dict(_cache[name])


class Job:
    def __init__(self, job_dir):
        self.dir = os.path.realpath(job_dir)
        with open(os.path.join(self.dir, "spec.json"), encoding="utf-8") as fh:
            self.spec = json.load(fh)

    def file(self, name):
        p = os.path.realpath(os.path.join(self.dir, name))
        if os.path.isabs(name) or os.path.commonpath([p, self.dir]) != self.dir:
            raise UsdExportError("spec names a file outside the job folder: %r" % name)
        return p

    def floats(self, name):
        a = array.array("f")
        with open(self.file(name), "rb") as fh:
            a.frombytes(fh.read())
        if sys.byteorder == "big":
            a.byteswap()
        return a

    def bytes(self, name):
        with open(self.file(name), "rb") as fh:
            return fh.read()


def linear(hexc):
    """#rrggbb as linear Rec.709, which is what an untagged USD colour means."""
    h = hexc.lstrip("#")
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                 for c in (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)))


# ── meshes: (points, faces), wound outward ───────────────────────────────────────────────
def outward(pts, faces):
    """The faces of a closed solid, turned to face out if its signed volume is negative."""
    vol = 0.0
    for f in faces:
        a = pts[f[0]]
        for i in range(1, len(f) - 1):
            b, c = pts[f[i]], pts[f[i + 1]]
            vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                    + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return faces if vol >= 0 else [tuple(reversed(f)) for f in faces]


def sweep(rows):
    """site_scene_blender.sweep_mesh: [le, ln, re, rn, top(s)..., bottom] cross-sections, joined."""
    pts, rings = [], []
    for row in rows:
        le, ln, re_, rn = row[:4]
        tops, zb = row[4:-1], row[-1]
        n = len(tops)
        ring = ([(le, ln, tops[0]), (re_, rn, tops[0])] if n == 1 else
                [(le + (re_ - le) * j / (n - 1), ln + (rn - ln) * j / (n - 1), z) for j, z in enumerate(tops)])
        ring += [(re_, rn, zb), (le, ln, zb)]
        rings.append(range(len(pts), len(pts) + len(ring)))
        pts += ring
    faces = []
    for a, b in zip(rings, rings[1:]):
        m = len(a)
        faces += [(a[k], a[(k + 1) % m], b[(k + 1) % m], b[k]) for k in range(m)]
    faces += [tuple(reversed(rings[0])), tuple(rings[-1])]
    return pts, outward(pts, faces)


def terrace(t):
    """(points, faces, slots): the top (slot 0) and its risers (slot 1), open underneath."""
    zt, zf, rows = t["level"], t["foot"], t["rows"]
    n = len(rows)
    pts = ([(r[0], r[1], zt) for r in rows] + [(r[2], r[3], zt) for r in rows]
           + [(r[0], r[1], zf) for r in rows] + [(r[2], r[3], zf) for r in rows])
    ot, it, of, inf = (range(k * n, (k + 1) * n) for k in range(4))
    faces, slots = [], []

    def put(face, slot):
        faces.append(face)
        slots.append(slot)
    far = lambda p, q: math.dist(pts[p], pts[q]) > 1e-3
    for i in range(n - 1):
        inner = far(it[i], it[i + 1])
        put((ot[i], ot[i + 1], it[i + 1], it[i]) if inner else (ot[i], ot[i + 1], it[i]), 0)
        put((of[i], of[i + 1], ot[i + 1], ot[i]), 1)
        if inner:
            put((inf[i + 1], inf[i], it[i], it[i + 1]), 1)
    if not t.get("closed"):
        if far(it[0], ot[0]):
            put((of[0], ot[0], it[0], inf[0]), 1)
        if far(it[n - 1], ot[n - 1]):
            put((inf[n - 1], it[n - 1], ot[n - 1], of[n - 1]), 1)
    up = sum(pts[f[i]][0] * pts[f[(i + 1) % len(f)]][1] - pts[f[(i + 1) % len(f)]][0] * pts[f[i]][1]
             for f, s in zip(faces, slots) if s == 0 for i in range(len(f)))
    return pts, (faces if up >= 0 else [tuple(reversed(f)) for f in faces]), slots


def block(e, n, z0, h, w, d, ax=1.0, ay=0.0, tip=False):
    """A box (or, with ``tip``, a square pyramid) on a footprint w along (ax, ay) by d across."""
    foot = [(e + ax * a * w / 2 - ay * b * d / 2, n + ay * a * w / 2 + ax * b * d / 2)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    pts = [(x, y, z0) for x, y in foot]
    if tip:
        return pts + [(e, n, z0 + h)], [(0, 3, 2, 1)] + [(k, (k + 1) % 4, 4) for k in range(4)]
    return (pts + [(x, y, z0 + h) for x, y in foot],
            [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def lathe(e, n, z0, profile, seg, cap_top=False):
    pts, rings, faces = [], [], []
    for r, z in profile:
        k0 = len(pts)
        pts += ([(e, n, z0 + z)] if r < 1e-3 else
                [(e + r * math.cos(2 * math.pi * k / seg), n + r * math.sin(2 * math.pi * k / seg), z0 + z)
                 for k in range(seg)])
        rings.append(range(k0, len(pts)))
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for k in range(seg):
            k1 = (k + 1) % seg
            if len(b) == 1:
                faces.append((a[k], a[k1], b[0]))
            elif len(a) == len(b):
                faces.append((a[k], a[k1], b[k1], b[k]))
    if len(rings[0]) > 2:
        faces.append(tuple(reversed(rings[0])))
    if cap_top and len(rings[-1]) > 2:
        faces.append(tuple(rings[-1]))
    return pts, faces


def extrude(ring, z0, z1):
    ring = [tuple(p[:2]) for p in ring]
    n = len(ring)
    if sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1] for i in range(n)) < 0:
        ring.reverse()
    pts = [(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring]
    return pts, ([tuple(reversed(range(n))), tuple(range(n, 2 * n))]
                 + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)])


def placed(shape, params, e, n, z0, h, w, d, ax, ay):
    """An archetype fitted to one row, as the fill and a named point draw it."""
    vs, faces, slots = K.archetype_mesh(shape, params, w, d, h)
    return [(e + ax * x - ay * y, n + ay * x + ax * y, z0 + z) for x, y, z in vs], faces, slots


# ── .glb models (uncompressed, as the library bakes them) ───────────────────────────────
GLB_TYPES = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}


def read_glb(path):
    """(points, triangles, material index per triangle, [(material name, linear rgb)]) of every mesh
    in a .glb, joined, in Z-up metres. Refuses what it cannot read rather than dropping it."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"glTF":
        raise UsdExportError("%s is not a .glb" % path)
    at, doc, blob = 12, None, b""
    while at < len(data):
        n, kind = struct.unpack_from("<II", data, at)
        if kind == 0x4E4F534A:
            doc = json.loads(data[at + 8:at + 8 + n])
        elif kind == 0x004E4942 and not blob:
            blob = data[at + 8:at + 8 + n]
        at += 8 + n
    need = doc.get("extensionsRequired")
    if need:
        raise UsdExportError("%s needs glTF extensions this reader lacks: %s" % (path, ", ".join(need)))

    def accessor(i, width):
        a = doc["accessors"][i]
        if "sparse" in a or "bufferView" not in a or a["componentType"] not in GLB_TYPES:
            raise UsdExportError("%s: accessor %d is of a kind this reader lacks" % (path, i))
        v = doc["bufferViews"][a["bufferView"]]
        code, size = GLB_TYPES[a["componentType"]]
        at0, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride") or size * width
        return [struct.unpack_from("<%d%s" % (width, code), blob, at0 + k * step) for k in range(a["count"])]

    def local(node):
        if "matrix" in node:
            return Gf.Matrix4d(*node["matrix"])        # column-major columns are USD's rows
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        return (Gf.Matrix4d().SetScale(Gf.Vec3d(*node.get("scale", (1, 1, 1))))
                * Gf.Matrix4d().SetRotate(Gf.Quatd(w, x, y, z))
                * Gf.Matrix4d().SetTranslate(Gf.Vec3d(*node.get("translation", (0, 0, 0)))))

    pts, tris, mats = [], [], []
    names = [(m.get("name", "material_%d" % i),
              tuple(m.get("pbrMetallicRoughness", {}).get("baseColorFactor", (.8, .8, .8))[:3]))
             for i, m in enumerate(doc.get("materials", []))]

    def walk(i, parent):
        node = doc["nodes"][i]
        m = local(node) * parent
        if "mesh" in node:
            flip = m.GetDeterminant() < 0
            for pr in doc["meshes"][node["mesh"]]["primitives"]:
                if pr.get("mode", 4) != 4:
                    raise UsdExportError("%s holds a primitive that is not triangles" % path)
                k0 = len(pts)
                for p in accessor(pr["attributes"]["POSITION"], 3):
                    x, y, z = m.Transform(Gf.Vec3d(*p))
                    pts.append((x, -z, y))             # glTF is Y up
                ix = ([t[0] for t in accessor(pr["indices"], 1)] if "indices" in pr
                      else list(range(len(pts) - k0)))
                for t in range(0, len(ix) - 2, 3):
                    a, b, c = (k0 + j for j in ix[t:t + 3])
                    tris.append((a, c, b) if flip else (a, b, c))
                    mats.append(pr.get("material", -1))
        for c in node.get("children", []):
            walk(c, m)
    for r in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        walk(r, Gf.Matrix4d(1.0))
    if not tris:
        raise UsdExportError("%s holds no mesh" % path)
    return pts, tris, mats, names


def sidecar(glb):
    """The bake record beside a library's .glb (its licence lives there), or {}."""
    p = os.path.splitext(glb)[0] + ".json"
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


# ── writing prims ───────────────────────────────────────────────────────────────────────
def ident(text):
    s = re.sub(r"[^A-Za-z0-9_]+", "_", str(text)).strip("_") or "item"
    return "_" + s if s[0].isdigit() else s


def plain(v):
    return v if isinstance(v, (str, bool, int, float)) else json.dumps(v, ensure_ascii=False)


def provenance(*entries):
    """The provenance strings of the job entries a prim is made from; the first to name one wins."""
    out = {}
    for d in entries:
        for k in PROVENANCE:
            if isinstance(d, dict) and d.get(k) not in (None, "", [], {}):
                out.setdefault(k, plain(d[k]))
    return out


def note(prim, *entries, **facts):
    d = provenance(*entries)
    d.update({k: plain(v) for k, v in facts.items() if v is not None})
    if d:
        prim.SetCustomDataByKey("groundup", d)


def points_of(pts):
    return Vt.Vec3fArray([Gf.Vec3f(*p) for p in pts])


def put_mesh(stage, path, pts, faces, slots=None, materials=(), smooth=False):
    """A polygon mesh; ``materials`` are bound by ``slots`` (a face's index), as GeomSubsets when
    the mesh uses more than one."""
    m = UsdGeom.Mesh.Define(stage, path)
    vt = points_of(pts)
    m.CreatePointsAttr(vt)
    m.CreateFaceVertexCountsAttr(Vt.IntArray([len(f) for f in faces]))
    m.CreateFaceVertexIndicesAttr(Vt.IntArray([i for f in faces for i in f]))
    m.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(vt))
    m.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    m.CreateDoubleSidedAttr(True)                      # the kit's buildings are open underneath
    # Normals are always written: readers disagree on what a mesh without them means, and some
    # round off a box. One per face keeps an edge hard; one per vertex shades smooth.
    per_face = []
    for f in faces:                                    # Newell's method: right for any planar polygon
        x = y = z = 0.0
        for i, j in zip(f, f[1:] + f[:1]):
            a, b = pts[i], pts[j]
            x += (a[1] - b[1]) * (a[2] + b[2])
            y += (a[2] - b[2]) * (a[0] + b[0])
            z += (a[0] - b[0]) * (a[1] + b[1])
        per_face.append((x, y, z))
    if smooth:
        sums = [[0.0, 0.0, 0.0] for _ in pts]
        for f, nrm in zip(faces, per_face):
            for i in f:
                for k in range(3):
                    sums[i][k] += nrm[k]
        per_face = sums
    m.CreateNormalsAttr(Vt.Vec3fArray([Gf.Vec3f(Gf.Vec3d(*n).GetNormalized()) for n in per_face]))
    m.SetNormalsInterpolation(UsdGeom.Tokens.vertex if smooth else UsdGeom.Tokens.uniform)
    used = sorted(set(slots)) if slots else [0]
    if len(used) == 1:
        if materials:
            bind(m.GetPrim(), materials[used[0]])
        return m
    UsdGeom.Subset.SetFamilyType(m, UsdShade.Tokens.materialBind, UsdGeom.Tokens.partition)
    for s in used:
        sub = UsdGeom.Subset.CreateGeomSubset(
            m, "slot%d" % s, UsdGeom.Tokens.face, Vt.IntArray([i for i, x in enumerate(slots) if x == s]),
            UsdShade.Tokens.materialBind)
        if materials:
            bind(sub.GetPrim(), materials[s])
    return m


def bind(prim, material):
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(material)


def put_material(stage, path, rgb, rough, metal=0.0, alpha=1.0):
    m = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, m.GetPath().AppendChild("Surface"))
    sh.CreateIdAttr("UsdPreviewSurface")
    for name, kind, v in (("diffuseColor", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
                          ("roughness", Sdf.ValueTypeNames.Float, rough),
                          ("metallic", Sdf.ValueTypeNames.Float, metal),
                          ("opacity", Sdf.ValueTypeNames.Float, alpha)):
        sh.CreateInput(name, kind).Set(v)
    m.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return m


def new_stage(path, root, kind):
    if os.path.exists(path):
        os.remove(path)
    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    top = UsdGeom.Xform.Define(stage, "/" + root)
    stage.SetDefaultPrim(top.GetPrim())
    Usd.ModelAPI(top.GetPrim()).SetKind(kind)
    return stage


class Exporter:
    def __init__(self, job_dir, out_dir, library=None, ascii_=False):
        if Usd is None:
            raise UsdExportError('the USD export needs usd-core: pip install "groundup[usd]"')
        self.job, self.spec = Job(job_dir), None
        self.spec = self.job.spec
        bad = K.render_problems(self.spec)
        if bad:
            raise UsdExportError("; ".join(bad))
        self.out, self.ext = os.path.abspath(out_dir), ".usda" if ascii_ else ".usdc"
        os.makedirs(self.out, exist_ok=True)
        self.lib, self.lib_root = {}, None
        if library:
            with open(library, encoding="utf-8") as fh:
                self.lib = json.load(fh)
            self.lib_root = os.path.dirname(os.path.abspath(library))
        self.palette = dict(builtin("PALETTE"), **{k: tuple(v) for k, v in self.spec.get("palette", {}).items()})
        self.metallic = dict(builtin("METALLIC"), **self.spec.get("metallic", {}))
        self.alpha = dict(builtin("ALPHA"), **self.spec.get("alpha", {}))
        self.models, self.mats, self.names = {}, {}, {}
        self.counts = {"scatter": {}, "economy": {}, "banks": 0}
        self.path = os.path.join(self.out, "scene" + self.ext)

    def child(self, parent, name):
        """A prim path under ``parent`` nothing else has: two walls may share a name."""
        base = "%s/%s" % (parent, ident(name))
        n = self.names[base] = self.names.get(base, 0) + 1
        return base if n == 1 else "%s_%d" % (base, n)

    def scope(self, path):
        UsdGeom.Scope.Define(self.stage, path)
        return path

    def mat(self, key):
        if key not in self.mats:
            shown = "water" if key == "sea" else key
            if shown not in self.palette:
                raise UsdExportError("material %r is not in the palette" % key)
            colour, rough = self.palette[shown]
            sea = key == "sea"
            m = put_material(self.stage, self.child("/World/Materials", key), linear(colour),
                             0.22 if sea else float(rough), self.metallic.get(key, 0.0),
                             0.88 if sea else self.alpha.get(key, 0.8 if key == "river" else 1.0))
            pbr, stone = self.spec.get("pbr", {}).get(key), self.spec.get("stone", {}).get(key)
            note(m.GetPrim(), pbr or {}, name=key, blender_pbr=pbr, blender_stone=stone)
            self.mats[key] = m
        return self.mats[key]

    def mesh(self, parent, name, geom, materials, *entries, **facts):
        pts, faces = geom[:2]
        m = put_mesh(self.stage, self.child(parent, name), pts, faces, geom[2] if len(geom) > 2 else None,
                     materials, smooth=facts.pop("smooth", False))
        note(m.GetPrim(), *entries, name=name, **facts)
        return m

    # ── the whole scene ──
    def write(self):
        S = self.spec
        self.stage = new_stage(self.path, "World", "assembly")
        m = S["meta"]
        self.stage.GetRootLayer().customLayerData = {"groundup": {
            k: plain(m[k]) for k in ("place", "title", "commit", "rebuild", "frame", "notes", "credits")
            if m.get(k)}}
        note(self.stage.GetPrimAtPath("/World"), name=m.get("title") or m.get("place"), overrides=S.get("overrides"))
        self.scope("/World/Materials")
        self.ground()
        self.walls()
        self.stonework()
        self.features()
        self.fill()
        sc = S.get("scatter")
        if sc and sc.get("count"):
            self.instances("/World/Scatter", sc, sc.get("layers", {}), sc, self.counts["scatter"])
        self.economy()
        self.banks()
        self.grass()
        self.cameras()
        self.lights()
        self.air()
        self.guides()
        self.stage.GetRootLayer().Save()
        return self.path

    def ground(self):
        T = self.spec["terrain"]
        nu, nv, (ue, un), (ve, vn) = T["nu"], T["nv"], T["u_axis_en"], T["v_axis_en"]
        H, Z = self.job.floats(T["heights"]), self.job.bytes(T["zones"])
        if len(H) != nu * nv or len(Z) != nu * nv:
            raise UsdExportError("the terrain grid is not %d x %d" % (nu, nv))
        near, pts = T.get("near"), []
        for i in range(nu):
            u = T["u0"] + i * T["step"]
            for j in range(nv):
                v = T["v0"] + j * T["step"]
                pts.append((u * ue + v * ve, u * un + v * vn, H[i * nv + j]))
        faces = [(a, a + nv, a + nv + 1, a + 1) for i in range(nu - 1) for a in range(i * nv, i * nv + nv - 1)]
        if ue * vn - un * ve < 0:
            faces = [tuple(reversed(f)) for f in faces]
        zone = list(Z)
        if near:
            # the refined mesh stands for the whole grid; a vertex takes its nearest grid corner's zone
            det, V = ue * vn - un * ve, self.job.floats(near["verts"])
            L, S = array.array("i"), self.job.bytes(near["sizes"])
            with open(self.job.file(near["loops"]), "rb") as fh:
                L.frombytes(fh.read())
            if sys.byteorder == "big":
                L.byteswap()
            pts = [(V[k], V[k + 1], V[k + 2]) for k in range(0, len(V), 3)]
            at, faces = 0, []
            for n in S:
                faces.append(tuple(L[at:at + n]))
                at += n
            cell = lambda x, n: min(n - 1, max(0, int(round(x))))
            zone = [Z[cell(((e * vn - n * ve) / det - T["u0"]) / T["step"], nu) * nv
                      + cell(((n * ue - e * un) / det - T["v0"]) / T["step"], nv)] for e, n, _ in pts]
        ground = self.scope("/World/Ground")
        zones = [linear(c) for c in T.get("shading", {}).get("zones", ZONES)]
        tm = put_material(self.stage, self.child("/World/Materials", "terrain"), zones[0], 0.95)
        rd = UsdShade.Shader.Define(self.stage, tm.GetPath().AppendChild("Colour"))
        rd.CreateIdAttr("UsdPrimvarReader_float3")
        rd.CreateInput("varname", Sdf.ValueTypeNames.String).Set("displayColor")
        rd.CreateOutput("result", Sdf.ValueTypeNames.Float3)
        UsdShade.Shader(self.stage.GetPrimAtPath(tm.GetPath().AppendChild("Surface"))).GetInput(
            "diffuseColor").ConnectToSource(rd.ConnectableAPI(), "result")
        t = self.mesh(ground, "Terrain", (pts, faces), [tm], T, T.get("dem"), smooth=True,
                      dem=T.get("dem"), generated=True)
        api = UsdGeom.PrimvarsAPI(t)
        api.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
            Vt.Vec3fArray([Gf.Vec3f(*zones[z]) for z in zone]))
        api.CreatePrimvar("zone", Sdf.ValueTypeNames.IntArray, UsdGeom.Tokens.vertex).Set(Vt.IntArray(zone))
        if near:                                       # what the ground is made of, a share a vertex
            names, W = near["layer_names"], self.job.bytes(near["layers"])
            for k, name in enumerate(names):
                api.CreatePrimvar("ground_" + name, Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.vertex).Set(
                    Vt.FloatArray([b / 255.0 for b in W[k::len(names)]]))
            note(t.GetPrim(), T, T.get("dem"), dem=T.get("dem"), generated=True, name="Terrain", near_source=near.get("source"))
        for rv in self.spec.get("rivers", []):
            R = rv.get("rows") or []
            if len(R) < 2:
                continue
            top = []
            for k, (e, n, z, half, _) in enumerate(R):
                a, b = R[max(k - 1, 0)], R[min(k + 1, len(R) - 1)]
                de, dn = b[0] - a[0], b[1] - a[1]
                s = (half * 1.02 + 0.03) / (math.hypot(de, dn) or 1.0)
                top += [(e - dn * s, n + de * s, z), (e + dn * s, n - de * s, z)]
            self.mesh(ground, rv["name"], (top, [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(len(R) - 1)]),
                      [self.mat("river")], rv, generated=True)
        if self.spec.get("sea", True):
            r = 1.1 * (max(abs(p[0]) for p in pts) + 2000)
            self.mesh(ground, self.spec["meta"].get("sea_name", "Sea"),
                      ([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [(0, 1, 2, 3)]), [self.mat("sea")])

    def walls(self):
        S = self.spec
        if not (S.get("walls") or S.get("terraces")):
            return
        top = self.scope("/World/Walls")
        for w in S.get("walls", []):
            self.mesh(top, w["props"]["name"], sweep(w["rows"]), [self.mat(w.get("material", "kelp"))], w["props"], w)
        for t in S.get("terraces", []):
            p, name = t["props"], t["props"]["name"]
            if t.get("drowned"):
                self.mesh(top, name, terrace(t), [self.mat("kelp")] * 2, p, t)
                if t["parapet"]:
                    self.mesh(top, name + " wall", sweep(t["parapet"]), [self.mat("kelp")], p, t)
                for i, rows in enumerate(t.get("dry_wall", [])):
                    self.mesh(top, "%s dry wall %d" % (name, i), sweep(rows), [self.mat("grey_block")], p, t)
                continue
            if "terrace_top" not in self.palette:
                self.palette["terrace_top"] = ("#a59b77", 0.95)
            self.mesh(top, name, terrace(t), [self.mat("terrace_top"), self.mat("white_stone")], p, t,
                      repair=t["repair"], band_m=[t["band_lo"], t["band_hi"]])
            self.mesh(top, name + " parapet", sweep(t["parapet"]), [self.mat("white_stone")], p, t)
            self.mesh(top, name + " cap", sweep([r[:4] + [r[4] + 0.35, r[4]] for r in t["parapet"]]),
                      [self.mat("orichalcum")], p, t)

    def stonework(self):
        """The laid stones, with each one's tone as ``stone_tone`` and in its display colour."""
        W = self.spec.get("stonework")
        if not W:
            return
        top, V, L = self.scope("/World/Stonework"), self.job.floats(W["verts"]), array.array("i")
        with open(self.job.file(W["loops"]), "rb") as fh:
            L.frombytes(fh.read())
        if sys.byteorder == "big":
            L.byteswap()
        S, M, C = (self.job.bytes(W[k]) for k in ("sizes", "slots", "tones"))
        for p in W["parts"]:
            (v0, vn), (at, _), (f0, fn) = p["verts"], p["loops"], p["faces"]
            pts, faces = [(V[k], V[k + 1], V[k + 2]) for k in range(3 * v0, 3 * (v0 + vn), 3)], []
            for n in S[f0:f0 + fn]:
                faces.append(tuple(L[at:at + n]))
                at += n
            m = self.mesh(top, p["name"], (pts, faces, list(M[f0:f0 + fn])), [self.mat(k) for k in p["materials"]], p["props"], W, smooth=True)
            UsdGeom.PrimvarsAPI(m).CreatePrimvar("stone_tone", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.vertex).Set(
                Vt.FloatArray([c / 128.0 for c in C[v0:v0 + vn]]))

    def features(self):
        S, hero = self.spec, self.spec.get("hero") or self.spec.get("temple")
        if not (hero or S.get("lines") or S.get("polys") or S.get("points")):
            return
        top = self.scope("/World/Features")
        if hero:
            at = self.child(top, hero.get("collection", "Hero"))
            note(UsdGeom.Xform.Define(self.stage, at).GetPrim(), hero.get("props"), hero)
            for p in hero["parts"]:
                e, n = p["at"]
                geom = (lathe(e, n, p["z0"], p["profile"], p["seg"], p.get("cap_top")) if p["kind"] == "lathe" else
                        block(e, n, p["z0"], p["h"], p["w"], p["d"], *p["axis"], tip=p["kind"] == "pyramid"))
                self.mesh(at, p["name"], geom, [self.mat(p["material"])], p.get("props"), p, hero.get("props"), hero)
        for ln in S.get("lines", []):
            key = "sea" if ln["material"] == "water" else ln["material"]
            self.mesh(top, ln["props"]["name"], sweep(ln["rows"]), [self.mat(key)], ln["props"], ln)
        for p in S.get("polys", []):
            self.mesh(top, p["props"]["name"], extrude(p["ring"], p["base"] - 1.5, p["base"] + p["height"]),
                      [self.mat(p["material"])], p["props"], p)
        for p in S.get("points", []):
            e, n = p["at"]
            a = math.radians(p.get("rot_deg", 0.0))
            if p["shape"] == "cyl":
                r, h = p["dims"]
                geom = lathe(e, n, p["base"] - 1.0, [[r, 0], [r, h + 1.0]], 24, True)
            elif p["shape"] == "box":
                w, d, h = p["dims"]
                geom = block(e, n, p["base"] - 1.0, h + 1.0, w, d, math.cos(a), math.sin(a))
            else:
                w, d, h = p["dims"]
                geom = placed(p["shape"], p.get("params"), e, n, p["base"], h, w, d, math.cos(a), math.sin(a))
            self.mesh(top, p["props"]["name"], geom,
                      [self.mat(p["material"]), self.mat(p.get("material2", p["material"]))], p["props"], p)

    def fill(self):
        F = self.spec.get("fill")
        if not (F and F.get("count")):
            return
        rows, cls, k = self.job.floats(F["rows"]), self.job.bytes(F["classes_file"]), F["stride"]
        top = self.scope("/World/Fill")
        for ci, c in enumerate(F["classes"]):
            pts, faces, slots, count = [], [], [], 0
            for i in (i for i, x in enumerate(cls) if x == ci):
                e, n, z0, h, w, d, ax, ay = rows[i * k:i * k + 8]
                vs, fs, ss = placed(c["shape"], c.get("params"), e, n, z0, h, w, d, ax, ay)
                faces += [tuple(len(pts) + j for j in f) for f in fs]
                pts += vs
                slots += ss
                count += 1
            if count:
                self.mesh(top, c["name"], (pts, faces, slots),
                          [self.mat(c["material"]), self.mat(c.get("material2", c["material"]))], c, F,
                          count=count, shape=c["shape"], generated=True)

    # ── instances ──
    def model(self, src, *entries, **facts):
        """A .glb as its own USD asset under models/, once: (path relative to the stage, min, max)."""
        src = os.path.realpath(src)
        if src not in self.models:
            name = ident(os.path.splitext(os.path.basename(src))[0])
            taken = {m[0] for m in self.models.values()}
            rel, n = "models/%s%s" % (name, self.ext), 1
            while rel in taken:
                n += 1
                rel = "models/%s_%d%s" % (name, n, self.ext)
            pts, tris, mats, names = read_glb(src)
            os.makedirs(os.path.join(self.out, "models"), exist_ok=True)
            st = new_stage(os.path.join(self.out, rel), "Model", "component")
            # a living model's slots are the kit's contract: 0 the wood, 1 the foliage
            slots = [1 if 0 <= k < len(names) and names[k][0].startswith("d5a_slot1") else 0 for k in mats]
            own = sorted(set(mats))
            st.DefinePrim("/Model/Materials", "Scope")
            table = {}
            for k in own:
                nm, rgb = names[k] if k >= 0 else ("plain", (.3, .3, .3))
                table[k] = put_material(st, "/Model/Materials/m%d_%s" % (k + 1, ident(nm)), rgb, 0.95)
            living = len(own) <= 2 and len(set(slots)) == len(own)
            use = slots if living else [own.index(k) for k in mats]
            by = {u: table[k] for u, k in zip(use, mats)}
            put_mesh(st, "/Model/Mesh", pts, tris, use, by)
            note(st.GetPrimAtPath("/Model"), *entries, **dict(facts, file=os.path.basename(src)))
            st.GetRootLayer().Save()
            lo, hi = ([f(p[k] for p in pts) for k in range(3)] for f in (min, max))
            self.models[src] = (rel, lo, hi, sorted(set(use)) if living else None)
        return self.models[src]

    def refer(self, path, src, *entries, **how):
        """Reference a model at ``path``, sized as the kit sizes it: into a unit box for an
        instance's (w, d, h) to scale, or (``tall``) divided by that height with its foot kept."""
        rel, lo, hi, slots = self.model(src, *entries, **how.get("facts", {}))
        x = UsdGeom.Xform.Define(self.stage, path)
        x.GetPrim().GetReferences().AddReference("./" + rel)
        if how.get("raw"):
            return
        if how.get("tall"):
            s, t = [1.0 / how["tall"]] * 3, [0, 0, 0]
        else:
            s = [1.0 / max(b - a, 1e-6) for a, b in zip(lo, hi)]
            t = [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]]
        x.AddScaleOp().Set(Gf.Vec3f(*s))
        x.AddTranslateOp(UsdGeom.XformOp.PrecisionDouble).Set(Gf.Vec3d(*t))
        for slot in (slots or []) if how.get("paint") else []:
            at = path + "/Mesh" + ("/slot%d" % slot if len(slots) > 1 else "")
            bind(self.stage.OverridePrim(at), how["paint"][slot])

    def library_choices(self, kd, i):
        """{season: {state: (glb path, height or None, library record)}} for a kind's i-th model,
        and the job's own (season, state)."""
        L = kd["library"]
        preset, fr = L["preset"], (L.get("frame_m") or [None] * len(L["files"]))[i]
        season = next((s for s in SEASONS if preset.endswith("-" + s)), "all")
        state = L.get("state") or "living"
        stem = preset[:-len(season) - 1] if season != "all" else preset
        got = {}
        for s in SEASONS if season != "all" else ("all",):
            key = stem + "-" + s if s != "all" else stem
            living = self.lib.get("presets", {}).get(key)
            if not living:
                continue
            states = dict(((self.lib.get("states") or {}).get(key) or {}), living=living)
            got[s] = {}
            for st, v in states.items():
                if v:
                    rec = v[i % len(v)]
                    src = os.path.join(self.lib_root, rec["glb"])
                    tall = None if st == "living" else (rec.get("frame_m") or [0, 0, 0])[2] or None
                    got[s][st] = (src, tall, dict(sidecar(src), **rec))
        rec = got.get(season, {}).get(state, (0, 0, {}))[2]
        got.setdefault(season, {})[state] = (self.job.file(L["files"][i]), fr[2] if fr else None, rec)
        return got, season, state

    def prototypes(self, parent, kd):
        """The kind's prototype prims, in the order its points cycle through them."""
        paint = [self.mat(kd["material"]), self.mat(kd.get("material2", kd["material"]))]
        vs, faces, slots = K.archetype_mesh(kd["shape"], kd.get("params"), 1.0, 1.0, 1.0)
        L = kd.get("library") or {}
        if not L.get("files"):
            m = self.mesh(parent, kd["name"], (vs, faces, slots), paint, kd, shape=kd["shape"])
            return [m.GetPath()]
        out = []
        for i in range(len(L["files"])):
            path = self.child(parent, "%s_%02d" % (kd["name"], i))
            x = UsdGeom.Xform.Define(self.stage, path)
            choices, season, state = self.library_choices(kd, i)
            note(x.GetPrim(), L, choices[season][state][2], preset=L["preset"])
            sets = x.GetPrim().GetVariantSets()
            lod = sets.AddVariantSet("lod")
            for v in ("full", "massing"):
                lod.AddVariant(v)
            lod.SetVariantSelection("massing")
            with lod.GetVariantEditContext():
                put_mesh(self.stage, path + "/Massing", vs, faces, slots, paint)
            lod.SetVariantSelection("full")
            with lod.GetVariantEditContext():
                seasons = sets.AddVariantSet("season")
                for s in choices:
                    seasons.AddVariant(s)
                    seasons.SetVariantSelection(s)
                    with seasons.GetVariantEditContext():
                        states = sets.AddVariantSet("state")
                        for st, (src, tall, rec) in sorted(choices[s].items()):
                            states.AddVariant(st)
                            states.SetVariantSelection(st)
                            with states.GetVariantEditContext():
                                self.refer(path + "/Model", src, rec, L, tall=tall if st != "living" else None,
                                           paint=paint if st == "living" else None,
                                           facts={"preset": L["preset"], "season": s, "state": st})
                        states.SetVariantSelection(state if state in choices[s] else "living")
                seasons.SetVariantSelection(season)
            out.append(x.GetPath())
        return out

    def instancer(self, path, protos, ids, pos, quats, scales):
        pi = UsdGeom.PointInstancer.Define(self.stage, path)
        pi.CreatePrototypesRel().SetTargets(protos)
        pi.CreateProtoIndicesAttr(Vt.IntArray(ids))
        pi.CreatePositionsAttr(points_of(pos))
        pi.CreateOrientationsAttr(Vt.QuathArray([Gf.Quath(*q) for q in quats]))
        pi.CreateScalesAttr(points_of(scales))
        pi.CreateExtentAttr(pi.ComputeExtentAtTime(Usd.TimeCode.Default(), Usd.TimeCode.Default()))
        return pi

    def instances(self, top, block_, layers, entry, counts):
        """One PointInstancer per layer, over the prototypes of every kind on it."""
        rows, kind, k = self.job.floats(block_["rows"]), self.job.bytes(block_["kinds_file"]), block_["stride"]
        by_kind = {}
        for i, x in enumerate(kind):
            by_kind.setdefault(x, []).append(i)
        by_layer = {}
        for ki, kd in enumerate(block_["kinds"]):
            if by_kind.get(ki) and layers.get(kd["layer"], True) is not False:
                by_layer.setdefault(kd["layer"], []).append((ki, kd))
        self.scope(top)
        for layer, kinds in by_layer.items():
            path = self.child(top, layer)
            UsdGeom.PointInstancer.Define(self.stage, path)
            self.scope(path + "/Prototypes")
            protos, ids, pos, quats, scales, here, show, heroes = [], [], [], [], [], {}, {}, {}
            for ki, kd in kinds:
                mine = self.prototypes(path + "/Prototypes", kd)
                L = kd.get("library") or {}
                for n, i in enumerate(by_kind[ki]):
                    e, no, z, w, d, h, yaw, roll = rows[i * k:i * k + 8]
                    if L.get("state"):                 # as the render half: one height, one bearing
                        w = d = h
                        yaw = L["yaw"] if L.get("yaw") is not None else yaw
                    cz, sz, cx, sx = (f(a / 2) for a in (yaw, roll) for f in (math.cos, math.sin))
                    ids.append(len(protos) + n % len(mine))
                    pos.append((e, no, z))
                    quats.append((cz * cx, cz * sx, sz * sx, sz * cx))      # roll about x, then yaw about z
                    scales.append((w, d, h))
                protos += mine
                here[kd["name"]] = len(by_kind[ki])
                if kd.get("hero"):
                    heroes[kd["name"]] = {"preset": kd["hero"]["preset"], "near_m": kd["hero"]["near_m"]}
                if kd.get("show_m"):
                    show[kd["name"]] = kd["show_m"]
            pi = self.instancer(path, protos, ids, pos, quats, scales)
            note(pi.GetPrim(), entry, layer=layer, counts=here, count=len(ids), show_m=show or None,
                 generated=True, heroes=heroes or None,
                 not_carried="the hero trees drawn near the camera: see heroes" if heroes else None)
            counts.update(here)

    def economy(self):
        E = self.spec.get("economy")
        if not E:
            return
        tracks = [(t, r) for t in E.get("tracks", []) for r in t.get("ribbons", [])
                  if len(r["rows"]) > 1 and not (t.get("worn") and self.spec["terrain"].get("near"))]
        inst = E.get("instances") or {}
        if not (tracks or inst.get("count")):
            return
        self.scope("/World/Economy")
        if tracks:
            self.scope("/World/Economy/Tracks")
        for t, r in tracks:
            self.mesh("/World/Economy/Tracks", t["name"], sweep(r["rows"]),
                      [self.mat("sea" if r["material"] == "water" else r["material"])], t, E, mode=t.get("mode"))
        if inst.get("count"):
            self.instances("/World/Economy/Instances", inst, E.get("layers", {}), E, self.counts["economy"])

    def grass(self):
        """The ground cover, each clump leaning as the mean wind has it: the gusts are Blender's."""
        g = self.spec.get("grass")
        if not (g and g.get("count")):
            return
        rules, job = K.render_rules(), self.job
        wind = rules["wind_config"](self.spec)
        lean = rules["GRASS_BEND"] * rules["wind_waves"](wind)[0] if wind else 0.0
        toward = math.radians(270.0 - wind["from_deg"]) if wind else 0.0
        V, M, T = job.floats(g["verts"]), job.bytes(g["mats"]), array.array("i")
        with open(job.file(g["tris"]), "rb") as fh:
            T.frombytes(fh.read())
        if sys.byteorder == "big":
            T.byteswap()
        path, protos = "/World/GroundCover", []
        UsdGeom.PointInstancer.Define(self.stage, path)
        self.scope(path + "/Prototypes")
        mats = {k: [put_material(self.stage, self.child("/World/Materials", "grass_%s_%s" % (k, m)), tuple(c), 0.55)
                    for m, c in zip(g["materials"], cols)] for k, cols in g["colors"].items()}
        for i, v in enumerate(g["variants"]):
            (v0, vn), (t0, tn) = v["verts"], v["tris"]
            pts = [tuple(V[3 * q:3 * q + 3]) for q in range(v0, v0 + vn)]
            pts = [rules["bent"](p, v["h"], lean) for p in pts] if lean else pts
            used = sorted(set(M[t0:t0 + tn]))
            m = self.mesh(path + "/Prototypes", "%s_%02d" % (v["kind"], i),
                          (pts, [tuple(T[3 * q:3 * q + 3]) for q in range(t0, t0 + tn)],
                           [used.index(x) for x in M[t0:t0 + tn]]), [mats[v["kind"]][u] for u in used], g, generated=True)
            protos.append(m.GetPath())
        rows, k = job.floats(g["rows"]), g["stride"]
        R = [rows[i:i + k] for i in range(0, len(rows), k)]
        pi = self.instancer(path, protos, [int(r[6]) for r in R], [(r[0], r[1], r[2]) for r in R],
                            [(math.cos((r[3] + toward) / 2), 0, 0, math.sin((r[3] + toward) / 2)) for r in R],
                            [(r[4], r[4], r[5]) for r in R])
        note(pi.GetPrim(), g, count=len(R), reach_m=g["params"]["reach_m"], wind=wind, generated=True,
             not_carried="the gusts: every clump leans as the mean wind has it" if wind else None)

    def banks(self):
        B = self.spec.get("banks")
        if not (B and B.get("count")):
            return
        rows, k, path = self.job.floats(B["rows"]), B["stride"], "/World/Banks"
        UsdGeom.PointInstancer.Define(self.stage, path)
        self.scope(path + "/Prototypes")
        protos = []
        for v in B["variants"]:
            at = self.child(path + "/Prototypes", v["name"])
            x = UsdGeom.Xform.Define(self.stage, at)
            note(x.GetPrim(), v, B)
            lod = x.GetPrim().GetVariantSets().AddVariantSet("lod")
            for name in ("hero", "mid", "far"):
                lod.AddVariant(name)
                lod.SetVariantSelection(name)
                with lod.GetVariantEditContext():
                    self.refer(at + "/Model", self.job.file(v["files"][name]), v, B, raw=True, facts={"lod": name})
            lod.SetVariantSelection("mid")
            protos.append(x.GetPath())
        R = [rows[i * k:i * k + k] for i in range(len(rows) // k)]
        pi = self.instancer(path, protos, [int(r[5]) for r in R], [tuple(r[:3]) for r in R],
                            [(math.cos(r[3] / 2), 0, 0, math.sin(r[3] / 2)) for r in R], [(1, 1, 1)] * len(R))
        note(pi.GetPrim(), B, key=B.get("key"), count=len(R), near_m=B["near_m"], mid_m=B["mid_m"])
        self.counts["banks"] = len(R)

    # ── cameras and light ──
    def samples(self, item):
        """[(USD time, job frame)] to write an item at: one default when it does not move."""
        fr = (self.spec.get("render") or {}).get("frames")
        if not (item.get("keys") and fr):
            return [(None, (item.get("keys") or [{"frame": 0}])[0]["frame"])]
        if item.get("interp") == "hold":               # USD joins samples, so a cut is two of them
            return [(f + o, f) for f in range(fr[0], fr[1] + 1) for o in (-0.5, 0.499)]
        return [(f, f) for f in range(fr[0] - 1, fr[1] + 2)]

    def cameras(self):
        rules, r = K.render_rules(), self.spec.get("render") or {}
        if r.get("frames"):
            a, b = r["frames"]
            self.stage.SetStartTimeCode(a)
            self.stage.SetEndTimeCode(b)
            self.stage.SetTimeCodesPerSecond(rules["frame_config"](self.spec)["fps"])
            self.stage.SetFramesPerSecond(rules["frame_config"](self.spec)["fps"])
        w, h = r.get("resolution", [1600, 900])
        top = self.scope("/World/Cameras")
        for c in self.spec["cameras"]:
            cam = UsdGeom.Camera.Define(self.stage, self.child(top, c["name"]))
            ortho = "ortho_scale" in c
            cam.CreateProjectionAttr(UsdGeom.Tokens.orthographic if ortho else UsdGeom.Tokens.perspective)
            cam.CreateClippingRangeAttr(Gf.Vec2f(0.05 if self.spec["terrain"].get("near") else 1.0, 120000.0))
            op, big = cam.AddTransformOp(), float(max(w, h))
            wide, tall, lens = cam.CreateHorizontalApertureAttr(), cam.CreateVerticalApertureAttr(), cam.CreateFocalLengthAttr()
            for t, f in self.samples(c):
                when = Usd.TimeCode.Default() if t is None else Usd.TimeCode(t)
                v = K.camera_at(c, f)
                # apertures and lens are in tenths of a stage unit: 0.36 is a 36 mm gate in metres
                gate = v["ortho_scale"] * 10.0 if ortho else 0.36
                op.Set(look(v["eye"], None if ortho else v["target"]), when)
                if ortho or t is None or f == self.samples(c)[0][1]:
                    wide.Set(gate * w / big, when if ortho else Usd.TimeCode.Default())
                    tall.Set(gate * h / big, when if ortho else Usd.TimeCode.Default())
                if not ortho:
                    lens.Set(v["lens"] / 100.0, when)
            note(cam.GetPrim(), c, name=c["name"], eye_m=c.get("eye_m"), serves=c.get("serves"),
                 why=c.get("why"), hide=c.get("hide"))

    def lights(self):
        S, top = self.spec["sun"], self.scope("/World/Lights")
        rules = K.render_rules()
        sun = UsdLux.DistantLight.Define(self.stage, top + "/Sun")
        sun.CreateAngleAttr(1.5)
        sun.CreateNormalizeAttr(True)                  # so intensity is the lamp's W/m2, whatever the angle
        sun.CreateColorAttr(Gf.Vec3f(*linear(S.get("color", "#ffffff"))))
        op, power = sun.AddTransformOp(), sun.CreateIntensityAttr()
        for t, f in self.samples(S):
            when = Usd.TimeCode.Default() if t is None else Usd.TimeCode(t)
            v = rules["keyed_at"](S, rules["SUN_FIELDS"], f)
            a, e = math.radians(v["azimuth_deg"]), math.radians(v["elevation_deg"])
            op.Set(look((0, 0, 0), (-math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), -math.sin(e))), when)
            power.Set(float(v["energy"]), when)
        note(sun.GetPrim(), S)
        W = self.spec.get("world") or {}
        sky, hdri = UsdLux.DomeLight.Define(self.stage, top + "/Sky"), W.get("hdri")
        if hdri:
            rel = "textures/" + os.path.basename(hdri["file"])
            os.makedirs(os.path.join(self.out, "textures"), exist_ok=True)
            shutil.copyfile(self.job.file(hdri["file"]), os.path.join(self.out, rel))
            sky.CreateTextureFileAttr("./" + rel)
            sky.CreateTextureFormatAttr(UsdLux.Tokens.latlong)
            sky.CreateIntensityAttr(float(hdri.get("strength", 1.0)))
            # USD's dome is Y up with the picture's middle at +Z; Blender's middle is at -X, Z up
            dome = Gf.Matrix4d(0, -1, 0, 0, 0, 0, 1, 0, -1, 0, 0, 0, 0, 0, 0, 1)
            turn = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), -hdri.get("rotation_deg", 0.0)))
            sky.AddTransformOp().Set(dome * turn)
        elif rules["sky_config"](W):
            # UsdLux has no sky model: an even dome of the clear sky's mean colour stands in for it
            c, el = rules["sky_config"](W), rules["keyed_at"](S, rules["SUN_FIELDS"], self.samples(S)[0][1])
            sky.CreateColorAttr(Gf.Vec3f(*K.sky_light(el["elevation_deg"])))
            sky.CreateIntensityAttr(float(c["strength"]))
            note(sky.GetPrim(), {}, W, not_carried="a physical sky (world.sky), here an even dome of its mean colour")
        else:
            sky.CreateColorAttr(Gf.Vec3f(*linear(W.get("color", "#c9d3d6"))))
            sky.CreateIntensityAttr(float(W.get("strength", 0.35)))
        note(sky.GetPrim(), hdri or {}, W)


    def air(self):
        """Volumes name their baked files, one a frame; a fire is a normalized SphereLight whose
        intensity gives the irradiance the kit's lamp does, E = lamp W / (4 pi r2)."""
        rules = K.render_rules()
        vols, fires = rules["volume_config"](self.spec), rules["fire_config"](self.spec)
        if not (vols or fires):
            return
        top, fr = self.scope("/World/Air"), (self.spec.get("render") or {}).get("frames")
        fps = rules["frame_config"](self.spec)["fps"]
        for v in vols:
            if "file" not in v:
                raise UsdExportError("volume %s is not baked; run site_volumes.py on the job" % v["name"])
            vol = UsdVol.Volume.Define(self.stage, self.child(top, v["name"]))
            field = UsdVol.OpenVDBAsset.Define(self.stage, str(vol.GetPath()) + "/density")
            field.CreateFieldNameAttr("density")
            vol.CreateFieldRelationship("density", field.GetPath())
            os.makedirs(os.path.join(self.out, "volumes"), exist_ok=True)
            moving = "####" in v["file"]
            for f in range(fr[0], fr[1] + 1) if moving else (None,):
                src = self.job.file(v["file"].replace("####", "%04d" % f) if moving else v["file"])
                rel = "volumes/" + os.path.basename(src)
                shutil.copyfile(src, os.path.join(self.out, rel))
                field.CreateFilePathAttr().Set(Sdf.AssetPath("./" + rel),
                                               Usd.TimeCode(f) if moving else Usd.TimeCode.Default())
            note(vol.GetPrim(), v, name=v["name"], kind=v["kind"], color=v["color"], unit="density is extinction in 1/m")
        for f in fires:
            li = UsdLux.SphereLight.Define(self.stage, self.child(top, f["name"]))
            li.CreateRadiusAttr(f["size_m"] / 2.0)
            li.CreateNormalizeAttr(True)
            li.CreateEnableColorTemperatureAttr(True)
            li.CreateColorTemperatureAttr(float(f["temperature_k"]))
            li.AddTranslateOp().Set(Gf.Vec3d(*map(float, f["at"])))
            power, watts = li.CreateIntensityAttr(), f["lumens"] * rules["LUMEN_WATTS"]
            for t in range(fr[0] - 1, fr[1] + 2) if fr else (None,):
                power.Set(watts / math.pi * rules["fire_level"](f, (t or 0) / float(fps)),
                          Usd.TimeCode.Default() if t is None else Usd.TimeCode(t))
            note(li.GetPrim(), f, name=f["name"], lumens=f["lumens"], ember_m=f["ember_m"] or None)


    def guides(self):
        """ecosystem_fauna's trails, ranges and watering points, as prims of purpose ``guide``."""
        entry = self.spec.get("guides")
        if not entry:
            return
        with open(self.job.file(entry["file"]), encoding="utf-8") as fh:
            g = json.load(fh)
        top = UsdGeom.Scope.Define(self.stage, "/World/Guides")
        top.CreatePurposeAttr(UsdGeom.Tokens.guide)          # every prim below inherits it
        note(top.GetPrim(), entry, counts=g["counts"])

        def curves(name, lines, closed, width, colour):
            c = UsdGeom.BasisCurves.Define(self.stage, "/World/Guides/" + name)
            c.CreateTypeAttr(UsdGeom.Tokens.linear)
            c.CreateWrapAttr(UsdGeom.Tokens.periodic if closed else UsdGeom.Tokens.nonperiodic)
            c.CreateCurveVertexCountsAttr([len(x) for x in lines])
            pts = points_of([p for x in lines for p in x])
            c.CreatePointsAttr(pts)
            c.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(pts))
            c.CreateWidthsAttr([width])
            c.SetWidthsInterpolation(UsdGeom.Tokens.constant)
            c.CreateDisplayColorAttr([Gf.Vec3f(*linear(colour))])
            note(c.GetPrim(), entry, name=name, count=len(lines))
            return c
        # a path of one point starts on the water: a curve needs two
        paths = [dict(p, points=p["points"] * 2, traffic=p["traffic"] * 2) if len(p["points"]) == 1 else p
                 for p in g["paths"]]
        if paths:
            c = curves("Trails", [p["points"] for p in paths], False, 1.0, "#8c4019")
            api = UsdGeom.PrimvarsAPI(c)
            api.CreatePrimvar("traffic", Sdf.ValueTypeNames.IntArray, UsdGeom.Tokens.vertex).Set(
                [t for p in paths for t in p["traffic"]])
            api.CreatePrimvar("lengthM", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.uniform).Set(
                [float(p["length_m"]) for p in paths])
        for name, colour in (("horse_range", "#f2bf33"), ("wolf_ground", "#bf0099")):
            if g["ranges"].get(name):
                curves(name, g["ranges"][name], True, 2.0, colour)
        for p in g["water"]:
            x = UsdGeom.Xform.Define(self.stage, self.child("/World/Guides/Water", "Point"))
            x.AddTranslateOp().Set(Gf.Vec3d(*p))
        if g["water"]:
            note(UsdGeom.Scope.Define(self.stage, "/World/Guides/Water").GetPrim(), entry, count=len(g["water"]))


def look(eye, target):
    """The matrix of a camera (or light) at ``eye`` facing ``target`` down its -Z, +Y up; straight
    down with north up when there is no target."""
    if target is None:
        return Gf.Matrix4d().SetTranslate(Gf.Vec3d(*eye))
    back = (Gf.Vec3d(*eye) - Gf.Vec3d(*target)).GetNormalized()
    right = Gf.Cross(Gf.Vec3d(0, 0, 1), back)
    right = right.GetNormalized() if right.GetLength() > 1e-6 else Gf.Vec3d(1, 0, 0)
    up = Gf.Cross(back, right)
    return Gf.Matrix4d(*right, 0, *up, 0, *back, 0, *[float(x) for x in eye], 1)


def export(job_dir, out_dir=None, library=None, ascii_=False):
    """Write JOB_DIR as USD. Returns {"stage", "scatter", "economy", "banks", "models"}."""
    library = library or paths.getenv("GROUNDUP_PROCLIB") or None
    x = Exporter(job_dir, out_dir or os.path.join(job_dir, "usd"), library, ascii_)
    path = x.write()
    return dict(x.counts, stage=path, models=sorted(m[0] for m in x.models.values()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("job")
    ap.add_argument("--out", help="default JOB_DIR/usd")
    ap.add_argument("--library", help="a proclib library.json, for the other seasons and states")
    ap.add_argument("--ascii", action="store_true", help="write .usda, to read or diff")
    a = ap.parse_args(argv)
    try:
        print("USD", json.dumps(export(a.job, a.out, a.library, a.ascii)))
    except UsdExportError as exc:
        print("site_scene_usd: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
