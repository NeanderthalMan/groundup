"""The proclib library's damage and management states, one shared modifier each.

    python3 proclib.py states [--json]
    python3 proclib.py state STATE KEY [KEY ...] [--form F] [--force] [--lib DIR]
    python3 proclib.py state-sheet STATE KEY [KEY ...] [--form F] [--seed N] [--out PNG]

There are seven states that no species owns: burnt,
regrowth, coppice, stump (and cut-over), windthrown, ash-dusted and salt-killed. Each one here
is a function of a baked variant's .glb (proclib.py bake), so any preset takes it, today's
generic ones and every species preset after them, without running Infinigen again: a state is
seconds of numpy, a tree is minutes of Infinigen.

A state reads the variant's mesh (face slot 0 wood or stone, slot 1 foliage, as the engine
wrote them), changes its geometry with a few shared operations (strip the foliage, clip under a
plane or a broken surface and cap the cut, prune the wood far from the trunk, keep the main
part, copy and scale, fell onto +x with a root plate, cluster-decimate under the budget),
repaints its materials, and writes ``<lib>/<key>@<state>/<variant>@<state>.glb`` with a sidecar.
It keeps the source's frame: the origin is where the plant stood, z = 0 is the ground, metres,
so a stump is a stump's height and a felled tree lies along +x from where it stood. Parts a
state pushes under the ground (a root plate's lower half) stay below z = 0.

Which presets take which state follows from a preset's habit (tree, shrub, herb or stone, read
from its factory, or a preset's own ``habit``), less coppice for conifers; a preset may list its
own ``states`` instead, which is how a species preset names the ones it takes.

The ash ground under a burnt stand, the dull light of an ash-dusted day and the white of salted
terraces are the scene's ground and sky, not the model's: a state changes the plant.

Pure: stdlib at import, numpy inside the functions that need it. ``render_main`` runs inside
Blender (``blender -b --python proclib_states.py -- render JOB.json``) to draw a sheet.

The library lists states in library.json under `states`, apart from `presets`, and the site kit
reads only `presets`, so no scene draws one yet. A windthrown crown lies along +x.
`state-sheet` renders the before/after PNG in Blender with the same camera, so the after is at the
before's scale. `states` prints which presets take which. Selftest:
proclib_states_selftest.py.
"""
import datetime
import hashlib
import json
import math
import os
import socket
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# What each state is, which habits take it, its forms (the first is the default) and what it
# stands for in the field. Colours are linear RGB, as glTF's baseColorFactor holds them.
STATES = {
    "burnt": {
        "habits": ("tree", "shrub", "herb"), "forms": ("snag",),
        "what": "black snag, crown gone; herbs charred to stubble",
        "source": "wildfire: a crown fire kills the crown and leaves the charred trunk"},
    "regrowth": {
        "habits": ("tree", "shrub", "herb"), "forms": ("auto", "seedlings", "resprout", "crown"),
        "what": "low fresh green, first season after: seedlings, shoots round a charred stub, or (a palm) a fresh crown on the charred standing trunk",
        "source": "the first growing season after a fire: seedlings, resprouts, a palm's new crown"},
    "coppice": {
        "habits": ("tree", "shrub"), "forms": ("rods", "cut"), "broadleaf": True,
        "what": "a broad cut stool with a ring of slender rods, or the stool freshly cut",
        "source": "coppicing: broadleaves cut to the stool on a short rotation for poles and fuel"},
    "stump": {
        "habits": ("tree", "shrub"), "forms": ("slash", "bare"),
        "what": "grey stump with a capped cut, and slash (felled crown pieces) lying round it",
        "source": "felling for timber or fuel: the stump and the slash left round it"},
    "windthrown": {
        "habits": ("tree", "shrub"), "forms": ("fallen",),
        "what": "trunk flat along +x from where it stood, root plate torn up at the base",
        "source": "windthrow: a storm or blast lays the trunk flat and tears up the root plate"},
    "ash-dusted": {
        "habits": ("tree", "shrub", "herb", "stone"), "forms": ("film",),
        "what": "grey film over leaves, bark and stone; geometry unchanged",
        "source": "an ashfall: a grey film over leaves, bark and stone"},
    "salt-killed": {
        "habits": ("tree", "shrub", "herb"), "forms": ("standing", "flat"),
        "what": "grey-brown and leafless, standing or laid flat by the water; herbs straw-grey",
        "source": "seawater inundation (a surge or a tsunami): leaves die back, plants stand or lie grey"},
}

PAINT = {
    "char": (0.016, 0.014, 0.012),
    "ash": (0.33, 0.32, 0.30),
    "salt_wood": (0.40, 0.36, 0.31),
    "straw_grey": (0.38, 0.35, 0.27),
    "weathered_bark": (0.21, 0.19, 0.17),
    "weathered_cut": (0.42, 0.39, 0.34),
    "fresh_cut": (0.62, 0.48, 0.30),
    "dry_foliage": (0.30, 0.19, 0.08),
    "young_wood": (0.24, 0.20, 0.11),
    "fresh_leaf": (0.16, 0.42, 0.07),
    "soil": (0.11, 0.08, 0.055),
}

WOOD, FOLIAGE = 0, 1
LICENCE = "Infinigen BSD-3-Clause (princeton-vl/infinigen); the mesh and its state are generated"


# ── who takes what ─────────────────────────────────────────────────────────────────────────
def habit_of(recipe):
    """tree, shrub, herb or stone, from a preset recipe (proclib.PRESETS row): its own
    ``habit`` if it has one, else its factory."""
    if recipe.get("habit"):
        return recipe["habit"]
    f = recipe.get("factory", "")
    if recipe.get("stone") or "Boulder" in f or "Rock" in f:
        return "stone"
    if "TreeFactory" in f:
        return "tree"
    if "Bush" in f:
        return "shrub"
    return "herb"


def conifer_of(recipe):
    """A needle-leaved tree, which does not coppice: a preset's own ``conifer``, else the
    pine-forcing override the generic pine uses."""
    if "conifer" in recipe:
        return bool(recipe["conifer"])
    return any(o.replace(" ", "") == "random_species.pine_chance=1.0"
               for o in recipe.get("overrides", ()))


def takes(recipe):
    """The states a preset takes: its own ``states`` list, else every state its habit takes
    (coppice only for broadleaf)."""
    if recipe.get("states") is not None:
        bad = [s for s in recipe["states"] if s not in STATES]
        if bad:
            raise ValueError("unknown state(s) %s (known: %s)" % (", ".join(bad), ", ".join(STATES)))
        return list(recipe["states"])
    h = habit_of(recipe)
    return [s for s, d in STATES.items()
            if h in d["habits"] and not (d.get("broadleaf") and conifer_of(recipe))]


def monopodial_of(recipe):
    """A palm-like preset: one unbranched stem with a single terminal bud (preset flag
    ``monopodial``). Fire kills its crown but not the stem, and it regrows from the
    top, never from the base."""
    return bool(recipe.get("monopodial")) and habit_of(recipe) == "tree"


def resolve_form(state, form, habit, conifer, monopodial=False):
    if state not in STATES:
        raise ValueError("unknown state %r (known: %s)" % (state, ", ".join(STATES)))
    forms = STATES[state]["forms"]
    form = form or forms[0]
    if form not in forms:
        raise ValueError("state %s has no form %r (forms: %s)" % (state, form, ", ".join(forms)))
    if state == "regrowth" and form == "auto":
        form = "resprout" if habit == "shrub" or (habit == "tree" and not conifer) else "seedlings"
        if monopodial:
            form = "crown"
    if form == "crown" and not monopodial:
        raise ValueError("the crown form is for a monopodial (palm) preset")
    if monopodial and state == "regrowth" and form in ("seedlings", "resprout"):
        raise ValueError("a palm has one terminal bud: its regrowth is the crown form")
    return form


def dir_key(key, state, form):
    """The library folder of a key's state: ``pine-summer@burnt``, or with a form that is not the
    state's first, ``pine-summer@salt-killed.flat``."""
    label = state if form in (None, STATES[state]["forms"][0]) else "%s.%s" % (state, form)
    return "%s@%s" % (key, label)


def seed_of(name, state, form):
    return int(hashlib.sha256(("%s|%s|%s" % (name, state, form)).encode()).hexdigest()[:8], 16)


# ── glb in and out ─────────────────────────────────────────────────────────────────────────
GL_FLOAT, GL_U8, GL_U16, GL_U32 = 5126, 5121, 5123, 5125
_NP = {GL_FLOAT: "<f4", GL_U8: "u1", GL_U16: "<u2", GL_U32: "<u4"}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _quat_matrix(q):
    import numpy as np
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def read_glb(path, faces=False):
    """A .glb as (V (N,3) float64 z-up metres, T (M,3) int64, S (M,) int64 slot, materials).

    The slot of a primitive is 1 when its material's name starts ``d5a_slot1`` (the engine's
    foliage) and 0 otherwise, as site_scene_blender.py reads it. ``materials`` lists each
    source material as {"name", "rgba", "slot"}. glTF is y-up; this hands back z-up."""
    import numpy as np
    with open(path, "rb") as fh:
        blob = fh.read()
    magic, _ver, _ln = struct.unpack("<4sII", blob[:12])
    if magic != b"glTF":
        raise ValueError("%s is not a .glb" % path)
    off, doc, binary = 12, None, b""
    while off < len(blob):
        ln, kind = struct.unpack("<I4s", blob[off:off + 8])
        chunk = blob[off + 8:off + 8 + ln]
        if kind == b"JSON":
            doc = json.loads(chunk)
        elif kind == b"BIN\x00":
            binary = chunk
        off += 8 + ln
    if doc is None:
        raise ValueError("%s has no JSON chunk" % path)

    def accessor(i):
        a = doc["accessors"][i]
        bv = doc["bufferViews"][a["bufferView"]]
        w = _WIDTH[a["type"]]
        dt = np.dtype(_NP[a["componentType"]])
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride") or dt.itemsize * w
        if stride == dt.itemsize * w:
            arr = np.frombuffer(binary, dt, a["count"] * w, start).reshape(a["count"], w)
        else:
            rows = [np.frombuffer(binary, dt, w, start + k * stride) for k in range(a["count"])]
            arr = np.array(rows)
        return arr if w > 1 else arr.reshape(-1)

    mats = []
    for m in doc.get("materials", []):
        rgba = m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [0.8, 0.8, 0.8, 1])
        mats.append({"name": m.get("name", ""), "rgba": [float(c) for c in rgba],
                     "slot": FOLIAGE if m.get("name", "").startswith("d5a_slot1") else WOOD})
    Vs, Ts, Ss, Ms, base = [], [], [], [], 0
    for node in doc.get("nodes", []):
        if "mesh" not in node:
            continue
        M = np.eye(3)
        t = np.zeros(3)
        if "matrix" in node:
            m4 = np.array(node["matrix"], float).reshape(4, 4).T
            M, t = m4[:3, :3], m4[:3, 3]
        else:
            if "scale" in node:
                M = M * np.array(node["scale"], float)
            if "rotation" in node:
                M = _quat_matrix(node["rotation"]) @ M
            t = np.array(node.get("translation", [0, 0, 0]), float)
        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            if prim.get("mode", 4) != 4:
                raise ValueError("%s has a non-triangle primitive" % path)
            v = accessor(prim["attributes"]["POSITION"]).astype(np.float64) @ M.T + t
            idx = (accessor(prim["indices"]).astype(np.int64) if "indices" in prim
                   else np.arange(len(v), dtype=np.int64))
            tri = idx.reshape(-1, 3) + base
            mi = prim.get("material")
            slot = mats[mi]["slot"] if mi is not None and mi < len(mats) else WOOD
            Vs.append(v)
            Ts.append(tri)
            Ss.append(np.full(len(tri), slot, np.int64))
            Ms.append(np.full(len(tri), mi if mi is not None else 0, np.int64))
            base += len(v)
    if not Vs:
        raise ValueError("%s has no mesh" % path)
    V = np.concatenate(Vs)
    V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], 1)            # y-up -> z-up
    if faces:       # a fifth value: each face's index into the glb's own material list
        return V, np.concatenate(Ts), np.concatenate(Ss), mats, np.concatenate(Ms)
    return V, np.concatenate(Ts), np.concatenate(Ss), mats


def vertex_normals(V, T):
    import numpy as np
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, T[:, k], fn)
    ln = np.linalg.norm(vn, axis=1)
    vn[ln < 1e-20] = (0.0, 0.0, 1.0)
    ln[ln < 1e-20] = 1.0
    return vn / ln[:, None]


def write_glb(path, V, T, S, materials, name="proclib-state"):
    """Write a z-up mesh as a .glb: one primitive per material index in ``S`` that has faces,
    smooth normals, materials as {"name", "rgba", "roughness"}. Returns the file's sha256."""
    import numpy as np
    doc = {"asset": {"version": "2.0", "generator": "proclib_states.py"},
           "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": name}],
           "materials": [], "meshes": [{"name": name, "primitives": []}],
           "accessors": [], "bufferViews": [], "buffers": []}
    body = bytearray()

    def view(data, target):
        while len(body) % 4:
            body.append(0)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(body), "byteLength": len(data),
                                   "target": target})
        body.extend(data)
        return len(doc["bufferViews"]) - 1

    used = sorted(set(int(s) for s in np.unique(S))) if len(S) else []
    remap = {}
    for mi in used:
        m = materials[mi]
        remap[mi] = len(doc["materials"])
        doc["materials"].append({"name": m["name"], "doubleSided": True,
                                 "pbrMetallicRoughness": {
                                     "baseColorFactor": [float(c) for c in m["rgba"]],
                                     "metallicFactor": 0.0,
                                     "roughnessFactor": float(m.get("roughness", 0.9))}})
    for mi in used:
        tri = T[S == mi]
        keep, inv = np.unique(tri.reshape(-1), return_inverse=True)
        v = V[keep]
        t = inv.reshape(-1, 3).astype(np.uint32)
        n = vertex_normals(v, t.astype(np.int64))
        vy = np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1).astype(np.float32)   # z-up -> y-up
        ny = np.stack([n[:, 0], n[:, 2], -n[:, 1]], 1).astype(np.float32)
        pv = view(vy.tobytes(), 34962)
        doc["accessors"].append({"bufferView": pv, "componentType": GL_FLOAT, "count": len(vy),
                                 "type": "VEC3", "min": [float(x) for x in vy.min(0)],
                                 "max": [float(x) for x in vy.max(0)]})
        pa = len(doc["accessors"]) - 1
        nv = view(ny.tobytes(), 34962)
        doc["accessors"].append({"bufferView": nv, "componentType": GL_FLOAT, "count": len(ny),
                                 "type": "VEC3"})
        na = len(doc["accessors"]) - 1
        iv = view(t.reshape(-1).tobytes(), 34963)
        doc["accessors"].append({"bufferView": iv, "componentType": GL_U32,
                                 "count": int(t.size), "type": "SCALAR"})
        doc["meshes"][0]["primitives"].append({"attributes": {"POSITION": pa, "NORMAL": na},
                                               "indices": len(doc["accessors"]) - 1,
                                               "material": remap[mi], "mode": 4})
    while len(body) % 4:
        body.append(0)
    doc["buffers"].append({"byteLength": len(body)})
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(body))
    out += struct.pack("<I4s", len(js), b"JSON") + js
    out += struct.pack("<I4s", len(body), b"BIN\x00") + bytes(body)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(out)
    return hashlib.sha256(out).hexdigest()


# ── the shared operations (numpy; the selftest holds each) ─────────────────────────────────
class Mesh:
    """V (N,3) z-up metres, T (M,3) vertex indices, S (M,) material index per face."""

    def __init__(self, V, T, S):
        import numpy as np
        self.V = np.asarray(V, np.float64).reshape(-1, 3)
        self.T = np.asarray(T, np.int64).reshape(-1, 3)
        self.S = np.asarray(S, np.int64).reshape(-1)

    def faces(self, mask):
        return compact(Mesh(self.V, self.T[mask], self.S[mask]))

    def copy(self):
        return Mesh(self.V.copy(), self.T.copy(), self.S.copy())

    @property
    def tris(self):
        return len(self.T)


def compact(m):
    import numpy as np
    if not len(m.T):
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros(0, np.int64))
    keep, inv = np.unique(m.T.reshape(-1), return_inverse=True)
    return Mesh(m.V[keep], inv.reshape(-1, 3), m.S)


def merge(*meshes):
    import numpy as np
    meshes = [m for m in meshes if m is not None and m.tris]
    if not meshes:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros(0, np.int64))
    V, T, S, base = [], [], [], 0
    for m in meshes:
        V.append(m.V)
        T.append(m.T + base)
        S.append(m.S)
        base += len(m.V)
    return Mesh(np.concatenate(V), np.concatenate(T), np.concatenate(S))


def strip(m, slot):
    """Every face not in ``slot`` (strip the foliage: ``strip(m, FOLIAGE)``)."""
    return m.faces(m.S != slot)


def repaint(m, mapping):
    """Material indices renamed by ``mapping`` {old: new}; unmapped ones keep theirs."""
    import numpy as np
    S = m.S.copy()
    for a, b in mapping.items():
        S[m.S == a] = b
    return Mesh(m.V, m.T, S)


def base_axis(m, slot=WOOD, band=0.03):
    """The (x, y) of the stem at the ground: the centroid of ``slot``'s vertices in the lowest
    ``band`` of the height (all vertices when the slot has none there)."""
    import numpy as np
    if not len(m.V):
        return np.zeros(2)
    z0, h = m.V[:, 2].min(), np.ptp(m.V[:, 2]) or 1.0
    vs = np.unique(m.T[m.S == slot].reshape(-1)) if (m.S == slot).any() else np.arange(len(m.V))
    low = vs[m.V[vs, 2] <= z0 + band * h]
    pick = low if len(low) else vs
    return m.V[pick, :2].mean(0)


def stem_radius(m, axis, slot=WOOD):
    """The stem's radius near the ground: median distance from ``axis`` of ``slot``'s vertices
    between 2% and 8% of the height."""
    import numpy as np
    h = np.ptp(m.V[:, 2]) or 1.0
    vs = np.unique(m.T[m.S == slot].reshape(-1)) if (m.S == slot).any() else np.arange(len(m.V))
    z = m.V[vs, 2] - m.V[:, 2].min()
    band = vs[(z >= 0.02 * h) & (z <= 0.08 * h)]
    if not len(band):                                # a coarse stem: its lowest vertices
        band = vs[np.argsort(z)[:max(3, len(vs) // 20)]]
    return float(np.median(np.linalg.norm(m.V[band, :2] - axis, axis=1))) if len(band) else 0.1


def clip(m, fv):
    """The part of ``m`` where the per-vertex value ``fv`` is <= 0, triangles crossing the zero
    surface cut along it (one triangle with one corner kept, two with two). Returns the clipped
    mesh and the cut segments as points (2K,3), each consecutive pair one segment, which
    ``caps`` closes."""
    import numpy as np
    fv = np.asarray(fv, np.float64)
    inside = fv[m.T] <= 0
    n_in = inside.sum(1)
    Vs, Ts, Ss, cuts = [m.V], [m.T[n_in == 3]], [m.S[n_in == 3]], []
    base = len(m.V)

    def cut(i, j):
        fi, fj = fv[i], fv[j]
        t = (fi / np.where(fi - fj == 0, 1e-12, fi - fj))[:, None]
        return m.V[i] + t * (m.V[j] - m.V[i])

    for want in (1, 2):
        sel = n_in == want
        if not sel.any():
            continue
        t, ins = m.T[sel], inside[sel]
        r = np.arange(len(t))
        k = np.argmax(ins, 1) if want == 1 else np.argmin(ins, 1)   # the odd corner
        a, b, c = t[r, k], t[r, (k + 1) % 3], t[r, (k + 2) % 3]
        pab, pca = cut(a, b) if want == 1 else cut(b, a), cut(a, c) if want == 1 else cut(c, a)
        n = len(t)
        iab, ica = base + np.arange(n), base + n + np.arange(n)
        base += 2 * n
        Vs += [pab, pca]
        cuts.append(np.stack([pab, pca], 1).reshape(-1, 3))
        if want == 1:                       # a kept: polygon a, p_ab, p_ca
            Ts.append(np.stack([a, iab, ica], 1))
            Ss.append(m.S[sel])
        else:                               # a dropped: polygon p_ab, b, c, p_ca
            Ts += [np.stack([iab, b, c], 1), np.stack([iab, c, ica], 1)]
            Ss += [m.S[sel], m.S[sel]]
    out = compact(Mesh(np.concatenate(Vs), np.concatenate(Ts), np.concatenate(Ss)))
    return out, (np.concatenate(cuts) if cuts else np.zeros((0, 3)))


def hull2(pts):
    """Convex hull of 2-D points, counter-clockwise (Andrew's monotone chain), as indices."""
    import numpy as np
    order = np.lexsort((pts[:, 1], pts[:, 0]))
    P = pts[order]

    def half(seq):
        out = []
        for i in seq:
            while len(out) >= 2:
                o, a = P[out[-2]], P[out[-1]]
                if (a[0] - o[0]) * (P[i][1] - o[1]) - (a[1] - o[1]) * (P[i][0] - o[0]) <= 0:
                    out.pop()
                else:
                    break
            out.append(i)
        return out

    idx = list(range(len(P)))
    lo, hi = half(idx), half(idx[::-1])
    return order[np.array(lo[:-1] + hi[:-1], np.int64)] if len(P) >= 3 else order


def caps(segments, slot, weld=1e-4):
    """A lid over each closed cut ``clip`` made (each stem of a shrub, each rod, the trunk):
    the segments are joined into loops by their shared ends, and each loop of three or more
    points gets ``cap``. None when nothing qualifies."""
    import numpy as np
    if len(segments) < 6:
        return None
    n = len(segments) // 2
    T = np.stack([2 * np.arange(n), 2 * np.arange(n) + 1, 2 * np.arange(n) + 1], 1)
    lab = islands(Mesh(segments, T, np.zeros(n, np.int64)), weld)
    lids = []
    for k in np.unique(lab):
        lid = cap(segments[T[lab == k][:, :2].reshape(-1)], slot)
        if lid is not None:
            lids.append(lid)
    return merge(*lids) if lids else None


def cap(points, slot):
    """A flat-shaded lid over cut ``points``: their convex hull in plan, fanned from its
    centroid, facing up. None when fewer than three distinct points."""
    import numpy as np
    p = np.asarray(points, float)
    if len(p) < 3:
        return None
    h = hull2(p[:, :2])
    if len(h) < 3:
        return None
    ring = p[h]
    c = ring.mean(0)
    V = np.vstack([c, ring])
    n = len(ring)
    T = np.stack([np.zeros(n, np.int64), 1 + np.arange(n), 1 + (np.arange(n) + 1) % n], 1)
    return Mesh(V, T, np.full(n, slot))


def prune(m, axis, reach, slot=WOOD):
    """Drop ``slot``'s faces whose centre is further than ``reach`` from ``axis`` in plan."""
    import numpy as np
    cen = m.V[m.T].mean(1)
    far = np.linalg.norm(cen[:, :2] - axis, axis=1) > reach
    return m.faces(~(far & (m.S == slot)))


def islands(m, weld=1e-4):
    """A label per face: its connected part, vertices welded within ``weld`` metres first (a
    glb splits vertices along every material and normal seam)."""
    import numpy as np
    if not m.tris:
        return np.zeros(0, np.int64)
    q = np.floor(m.V / weld).astype(np.int64)
    _u, inv = np.unique(q, axis=0, return_inverse=True)
    tt = inv.reshape(-1)[m.T]
    lab = np.arange(int(inv.max()) + 1)
    while True:
        low = lab[tt].min(1)
        new = lab.copy()
        for k in range(3):
            np.minimum.at(new, tt[:, k], low)
        while True:                                  # pointer jumping
            nxt = new[new]
            if (nxt == new).all():
                break
            new = nxt
        if (new == lab).all():
            break
        lab = new
    return lab[tt[:, 0]]


GROUND_M = 0.15                  # a part reaching this close to the mesh's foot stands on the ground


def grounded(m):
    """(the rest, the roots): ``m`` split into its parts other than the largest that reach the
    ground (stilt roots, pillar roots, drawn by the engine as separate tubes) and everything
    else. The burnt state prunes the rest's far limbs and keeps the roots."""
    import numpy as np
    if not m.tris:
        return m, None
    lab = islands(m)
    ids, inv, counts = np.unique(lab, return_inverse=True, return_counts=True)
    low = np.full(len(ids), np.inf)
    np.minimum.at(low, inv, m.V[m.T, 2].min(1))
    root = (low <= float(m.V[:, 2].min()) + GROUND_M) & (counts < counts.max())
    is_root = np.isin(lab, ids[root])
    if not is_root.any():
        return m, None
    return m.faces(~is_root), m.faces(is_root)


def keep_main(m, share=0.05):
    """The largest connected part, every part at least ``share`` of its size, and every part
    that reaches the ground (the burnt crown's loose twigs go). The ground rule keeps roots the
    engine draws as separate tubes, a mangrove's stilt roots and a banyan's pillars: each is a small part, but a part standing in the mud is not a loose twig."""
    import numpy as np
    if not m.tris:
        return m
    lab = islands(m)
    ids, inv, counts = np.unique(lab, return_inverse=True, return_counts=True)
    low = np.full(len(ids), np.inf)
    np.minimum.at(low, inv, m.V[m.T, 2].min(1))
    keep = (counts >= share * counts.max()) | (low <= float(m.V[:, 2].min()) + GROUND_M)
    return m.faces(np.isin(lab, ids[keep]))


def trunk_count(m):
    """How many separate parts of ``m`` stand on its ground: a clump's trunks."""
    import numpy as np
    if not m.tris:
        return 0
    lab = islands(m)
    ids, inv = np.unique(lab, return_inverse=True)
    low = np.full(len(ids), np.inf)
    np.minimum.at(low, inv, m.V[m.T, 2].min(1))
    return int((low <= float(m.V[:, 2].min()) + GROUND_M).sum())


def transformed(m, R=None, scale=None, about=None, move=None):
    """``m`` scaled (scalar or per axis) and rotated by R about ``about``, then moved."""
    import numpy as np
    V = m.V.copy()
    p = np.zeros(3) if about is None else np.asarray(about, float)
    V -= p
    if scale is not None:
        V *= np.asarray(scale, float)
    if R is not None:
        V = V @ np.asarray(R, float).T
    V += p
    if move is not None:
        V += np.asarray(move, float)
    return Mesh(V, m.T, m.S)


def rot_z(a):
    import numpy as np
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def rot_y(a):
    import numpy as np
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1.0, 0], [-s, 0, c]])


def cluster_decimate(m, budget, iters=14):
    """``m`` under ``budget`` triangles by vertex clustering: vertices snapped to a grid of the
    largest cell that keeps it under, merged per (cell, material), degenerate and repeated
    faces dropped. Crude next to the engine's collapse, and enough for the small copies a state
    makes (saplings, rods, slash). Returns ``m`` unchanged when it is already under."""
    import numpy as np
    if m.tris <= budget:
        return m
    vmat = np.zeros(len(m.V), np.int64)
    vmat[m.T.reshape(-1)] = np.repeat(m.S, 3)

    def at(cell):
        q = np.floor(m.V / cell).astype(np.int64)
        key = np.concatenate([q, vmat[:, None]], 1)
        _u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.reshape(-1)
        V = np.zeros((len(cnt), 3))
        np.add.at(V, inv, m.V)
        V /= cnt[:, None]
        T = inv[m.T]
        ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
        T, S = T[ok], m.S[ok]
        srt = np.sort(T, 1)
        _u2, first = np.unique(np.concatenate([srt, S[:, None]], 1), axis=0, return_index=True)
        first.sort()
        return compact(Mesh(V, T[first], S[first]))

    lo, hi = 1e-4, float(np.ptp(m.V, 0).max()) / 4 or 1.0
    best = at(hi)
    for _ in range(iters):
        mid = math.sqrt(lo * hi)
        r = at(mid)
        if r.tris <= budget:
            best, hi = r, mid
        else:
            lo = mid
    return best


def root_plate(radius, thick, rng, slot, seg=20, rings=8):
    """A torn-up root plate: a lumpy disc standing in the y-z plane, centred on the origin,
    ``thick`` along x."""
    import numpy as np
    us = np.linspace(0, math.pi, rings + 1)[1:-1]
    vs = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ph = rng.uniform(0, 2 * math.pi, 3)               # a few soft lobes, not a star
    lump = 1 + 0.12 * np.sin(2 * vs + ph[0]) + 0.08 * np.sin(3 * vs + ph[1]) \
        + 0.04 * np.sin(5 * vs + ph[2])
    pts = [(-thick / 2, 0, 0)]
    for u in us:
        for j, v in enumerate(vs):
            r = radius * math.sin(u) * lump[j]
            pts.append((-thick / 2 * math.cos(u), r * math.cos(v), r * math.sin(v)))
    pts.append((thick / 2, 0, 0))
    V = np.array(pts)
    T = []
    for j in range(seg):
        T.append((0, 1 + (j + 1) % seg, 1 + j))
    for i in range(len(us) - 1):
        a, b = 1 + i * seg, 1 + (i + 1) * seg
        for j in range(seg):
            j2 = (j + 1) % seg
            T += [(a + j, a + j2, b + j), (a + j2, b + j2, b + j)]
    last, tip = 1 + (len(us) - 1) * seg, len(V) - 1
    for j in range(seg):
        T.append((last + j, last + (j + 1) % seg, tip))
    return Mesh(V, np.array(T), np.full(len(T), slot))


# ── the states ─────────────────────────────────────────────────────────────────────────────
def measure(m):
    """Height, plan width, stem axis and stem radius of a standing variant. The radius is held
    to 1-4% of the height: a shrub's many stems would otherwise read as one fat trunk."""
    import numpy as np
    H = float(np.ptp(m.V[:, 2])) or 1.0
    W = float(max(np.ptp(m.V[:, 0]), np.ptp(m.V[:, 1]))) or 1.0
    axis = base_axis(m)
    return {"H": H, "W": W, "axis": axis,
            "r": min(max(stem_radius(m, axis), 0.01 * H), 0.04 * H)}


def src_colour(src, slot):
    """The source variant's colour for ``slot`` (the engine's d5a_slot0 / d5a_slot1)."""
    for m in src:
        if m["slot"] == slot:
            return tuple(m["rgba"][:3])
    return tuple(src[0]["rgba"][:3]) if src else (0.5, 0.5, 0.5)


def mats(state, src, roles):
    """The state's materials: index 0 wood, 1 foliage, then extra roles, each named so the
    site kit's slot rule (a name starting d5a_slot1 is foliage) still sorts it."""
    out = []
    for i, (role, colour) in enumerate(roles):
        slot = FOLIAGE if role == "foliage" else WOOD
        rgb = colour if colour is not None else src_colour(src, slot)
        name = "d5a_slot%d.%s%s" % (slot, state, "" if role in ("wood", "foliage") else "." + role)
        out.append({"name": name, "rgba": [float(c) for c in rgb] + [1.0], "slot": slot,
                    "role": role, "roughness": 0.95})
    return out


def mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(3))


def fell(m, info, rng, plate_slot, tilt_deg=None):
    """Lay a standing plant along +x from where it stood, crown resting just off the ground,
    with a root plate torn up at the base (none when ``plate_slot`` is None: a cut piece).
    Geometry under z = -0.1 m (branches the fall pushes into the soil) is dropped."""
    import numpy as np
    ax = np.array([info["axis"][0], info["axis"][1], 0.0])
    R = max(0.4 if info.get("habit") == "tree" else 0.1, min(2.2, 0.11 * info["H"], 6 * info["r"]))
    lift = 0.55 * R if plate_slot is not None else 0.0
    tilt = math.radians(tilt_deg if tilt_deg is not None else rng.uniform(83, 88))
    down = transformed(m, R=rot_y(tilt), about=ax, move=(0, 0, lift))
    if plate_slot is None:
        down = transformed(down, move=(0, 0, -down.V[:, 2].min() - 0.02))
    down, _ = clip(down, -down.V[:, 2] - 0.1)
    if plate_slot is None:
        return down
    plate = root_plate(R, 0.35 * R, rng, plate_slot)
    plate = transformed(plate, move=(ax[0] - 0.12 * R, ax[1], lift))
    return merge(down, plate)


def trunk_of(m):
    """A monopodial plant's stem and leaf bases: its wood slot, whole."""
    out = strip(m, FOLIAGE)
    if not out.tris:
        raise ValueError("a monopodial preset needs a wood slot for its trunk")
    return out


def crown_regrowth(m, info, rng):
    """The charred whole trunk (slot 2) with a small fresh crown on its one bud: the source's
    own fronds (dead skirt cut away) scaled to a quarter or a third about the trunk's top."""
    import numpy as np
    trunk = repaint(trunk_of(m), {WOOD: 2})
    zt = float(trunk.V[:, 2].max())
    tv = trunk.V[trunk.V[:, 2] > zt - 0.1]
    top = (float(tv[:, 0].mean()), float(tv[:, 1].mean()), zt)
    fol = strip(m, WOOD)
    fol, _ = clip(fol, (zt - 0.05) - fol.V[:, 2])          # keep what is above the bud
    if not fol.tris:
        raise ValueError("the source has no crown above its trunk")
    k = float(rng.uniform(0.25, 0.35))
    cr = transformed(fol, R=rot_z(rng.uniform(0, 2 * math.pi)), scale=k, about=top)
    cr = repaint(cr, {FOLIAGE: FOLIAGE})
    return merge(trunk, cr), {"crown_scale": round(k, 3), "top_m": round(zt, 3),
                              "trunk": "whole"}


GROUND_WORDS = ("stone", "soil", "tilled")      # a crop plot's slot materials that are ground


def is_ground(mat):
    """A crop plot's ground material (d5a_slot1.stone / .soil / .tilled), by its accent word."""
    return mat["name"].rsplit(".", 1)[-1] in GROUND_WORDS


def st_burnt_plot(m, info, rng, src):
    """A crop plot burnt. ``m.S`` holds the glb's own material indices: the ground
    and terrace wall (plot_stone, plot_soil, plot_tilled) stay, the soil a little blackened; every
    other face is crop, charred and cut to a stubble stump a hand high above the ground under it."""
    import numpy as np
    n = len(src)
    ground_ids = [i for i, x in enumerate(src) if is_ground(x)]
    gmask = np.isin(m.S, ground_ids)
    if not gmask.any():
        raise ValueError("a plot with no ground material cannot be burnt")
    M = []
    for x in src:
        rgb = tuple(x["rgba"][:3])
        if is_ground(x) and not x["name"].endswith("stone"):
            rgb = mix(rgb, PAINT["char"], 0.35)
        M.append({"name": x["name"], "rgba": [float(c) for c in rgb] + [1.0], "slot": x["slot"],
                  "role": "ground", "roughness": 0.95})
    M += mats("burnt", src, [("wood", PAINT["char"]), ("foliage", PAINT["char"])])
    ground = m.faces(gmask)
    crop = m.faces(~gmask)
    if not crop.tris:
        return m.copy(), M, {"crop": "none"}
    # the ground's top at each (x, y): the highest ground vertex in a 0.3 m cell
    cell = 0.3
    gv = np.unique(ground.T.reshape(-1))
    gx, gy, gz = ground.V[gv, 0], ground.V[gv, 1], ground.V[gv, 2]
    x0, y0 = ground.V[:, 0].min(), ground.V[:, 1].min()
    nx = int((ground.V[:, 0].max() - x0) / cell) + 1
    ny = int((ground.V[:, 1].max() - y0) / cell) + 1
    top = np.full((nx, ny), -np.inf)
    np.maximum.at(top, (((gx - x0) / cell).astype(int), ((gy - y0) / cell).astype(int)), gz)
    fallback = float(np.median(gz[gz > np.percentile(gz, 10)]))
    top[~np.isfinite(top)] = fallback
    ix = np.clip(((crop.V[:, 0] - x0) / cell).astype(int), 0, nx - 1)
    iy = np.clip(((crop.V[:, 1] - y0) / cell).astype(int), 0, ny - 1)
    stub = float(rng.uniform(0.08, 0.2))
    crop, _ = clip(crop, crop.V[:, 2] - (top[ix, iy] + stub))
    # charred: slot-0 crop (poles, stems) wood-char, the rest foliage-char
    wood_src = np.array([x["slot"] == WOOD for x in src])
    crop = Mesh(crop.V, crop.T, np.where(wood_src[crop.S], n, n + 1))
    return merge(ground, crop), M, {"stub_m": round(stub, 3), "ground_tris": int(ground.tris),
                                    "crop_tris": int(crop.tris)}


def st_burnt(m, info, rng, form, habit, src):
    import numpy as np
    if info.get("plot"):
        return st_burnt_plot(m, info, rng, src)
    M = mats("burnt", src, [("wood", PAINT["char"]), ("foliage", PAINT["char"])])
    H, ax = info["H"], info["axis"]
    if info.get("monopodial"):
        trunk = trunk_of(m)             # the whole stem stands, charred; only the crown is gone
        return trunk, M, {"top_m": round(float(trunk.V[:, 2].max()), 3), "trunk": "whole"}
    if habit == "herb":
        h = H * rng.uniform(0.12, 0.2)
        out, _ = clip(m, m.V[:, 2] - h)
        return out, M, {"cut_m": round(h, 3)}
    out = strip(m, FOLIAGE)
    reach = max(3 * info["r"], (0.12 if habit == "tree" else 0.3) * info["W"])
    out, roots = grounded(out)           # stilt and pillar roots char but stand
    out = merge(prune(out, ax, reach), roots)
    top = H * rng.uniform(0.55, 0.85) if habit == "tree" else H * rng.uniform(0.5, 0.75)
    k = rng.uniform(0.5, 1.5, 4) * 2 * math.pi / max(info["r"] * 8, 0.3)
    ph = rng.uniform(0, 2 * math.pi, 4)
    tilt = math.tan(math.radians(rng.uniform(8, 22)))
    yaw = rng.uniform(0, 2 * math.pi)
    X, Y = out.V[:, 0] - ax[0], out.V[:, 1] - ax[1]
    jag = sum(np.sin(k[i] * (X if i % 2 else Y) + ph[i]) for i in range(4)) * 0.03 * H
    surf = top + jag + tilt * (X * math.cos(yaw) + Y * math.sin(yaw))
    out, _ = clip(out, out.V[:, 2] - surf)
    out = keep_main(out, 0.05)
    return out, M, {"top_m": round(top, 3), "reach_m": round(reach, 3)}


def stump_of(m, info, h, cut_slot, widen=1.0):
    """The wood below ``h`` with its cut capped (slot ``cut_slot``), widened in plan."""
    out = strip(m, FOLIAGE)
    out, segs = clip(out, out.V[:, 2] - h)
    out = keep_main(out, 0.05)
    lid = caps(segs, cut_slot)
    if lid is not None:
        lid = transformed(lid, move=(0, 0, 0.002))
    out = merge(out, lid)
    if widen != 1.0:
        ax = (info["axis"][0], info["axis"][1], 0)
        out = transformed(out, scale=(widen, widen, 1.0), about=ax)
    return out


def st_stump(m, info, rng, form, habit, src):
    import numpy as np
    M = mats("stump", src, [("wood", PAINT["weathered_bark"]), ("foliage", PAINT["dry_foliage"]),
                            ("cut", PAINT["weathered_cut"])])
    H = info["H"]
    h = max(0.3, min(0.8, 0.07 * H)) if habit == "tree" else max(0.08, min(0.2, 0.15 * H))
    h *= rng.uniform(0.85, 1.15)
    out = stump_of(m, info, h, 2)
    extra = {"cut_m": round(h, 3)}
    if form == "slash":
        pieces = []
        n = int(rng.integers(2, 4))
        ax3 = (info["axis"][0], info["axis"][1], 0)
        tmpl = cluster_decimate(transformed(m, scale=0.26, about=ax3),
                                max(500, int(0.6 * info["budget"] / n)))
        for i in range(n):
            piece = transformed(tmpl, scale=rng.uniform(0.8, 1.2), about=ax3)
            piece = fell(piece, measure(piece), rng, None, tilt_deg=rng.uniform(86, 92))
            ang = rng.uniform(0, 2 * math.pi)
            d = rng.uniform(0.35, 0.7) * info["W"]
            piece = transformed(piece, R=rot_z(ang), about=(info["axis"][0], info["axis"][1], 0),
                                move=(d * math.cos(ang + 1.9), d * math.sin(ang + 1.9), 0))
            pieces.append(piece)
        out = merge(out, *pieces)
        extra["slash_pieces"] = n
    return out, M, extra


def st_coppice(m, info, rng, form, habit, src):
    import numpy as np
    M = mats("coppice", src, [("wood", None), ("foliage", None), ("cut", PAINT["fresh_cut"])])
    H, ax = info["H"], info["axis"]
    hs = max(0.18, min(0.4, 0.04 * H)) if habit == "tree" else 0.1
    widen = 1.9 if habit == "tree" else 1.3
    top_r = max(widen * info["r"], 0.06)            # the stool's top, where the rods rise
    stool = stump_of(m, info, hs, 2, widen=widen)
    n = int(rng.integers(5, 10))
    rods = []
    target = rng.uniform(0.32, 0.5, n) * H
    if habit == "tree":
        target = np.maximum(target, min(2.0, 0.6 * H))
    s0 = float(target.mean()) / H
    tmpl = transformed(m, scale=(0.5 * s0, 0.5 * s0, s0), about=(ax[0], ax[1], 0))
    if form == "rods":
        tmpl = cluster_decimate(tmpl, max(800, int(0.85 * info["budget"] / n)))
    for i in range(n):
        rod = transformed(tmpl, scale=target[i] / H / s0, about=(ax[0], ax[1], 0))
        if form == "cut":
            rod = strip(rod, FOLIAGE)
            rod, segs = clip(rod, rod.V[:, 2] - rng.uniform(0.06, 0.14))
            rod = merge(keep_main(rod, 0.2), caps(segs, 2))
        ang = 2 * math.pi * (i + rng.uniform(-0.3, 0.3)) / n
        lean = math.radians(rng.uniform(5, 16))
        # lean outward: rotate about the horizontal axis perpendicular to the radial direction
        Rl = rot_z(ang) @ rot_y(lean) @ rot_z(-ang)
        rr = top_r * rng.uniform(0.3, 0.75)
        rod = transformed(rod, R=Rl @ rot_z(rng.uniform(0, 2 * math.pi)), about=(ax[0], ax[1], 0),
                          move=(rr * math.cos(ang), rr * math.sin(ang), hs - 0.03))
        rods.append(rod)
    return merge(stool, *rods), M, {"stool_m": round(hs, 3), "rods": n}


def st_windthrown(m, info, rng, form, habit, src):
    M = mats("windthrown", src, [("wood", None), ("foliage", None), ("soil", PAINT["soil"])])
    return fell(m, info, rng, 2), M, {"crown_axis": "+x"}


def st_ash(m, info, rng, form, habit, src):
    wood, fol = src_colour(src, WOOD), src_colour(src, FOLIAGE)
    t = 0.5 if habit == "stone" else 0.45
    M = mats("ash-dusted", src, [("wood", mix(wood, PAINT["ash"], t)),
                                 ("foliage", mix(fol, PAINT["ash"], 0.6))])
    return m.copy(), M, {"mix": {"wood": t, "foliage": 0.6}}


def st_salt(m, info, rng, form, habit, src):
    import numpy as np
    M = mats("salt-killed", src, [("wood", PAINT["salt_wood"]), ("foliage", PAINT["straw_grey"]),
                                  ("soil", PAINT["soil"])])
    if habit == "herb":
        out = m.copy()
        if form == "flat":
            ax = (info["axis"][0], info["axis"][1], 0)
            out = transformed(out, R=rot_z(rng.uniform(0, 0.3)), scale=(1.3, 1.0, 0.35), about=ax)
        return out, M, {}
    out = strip(m, FOLIAGE)
    out = keep_main(out, 0.02)
    trunks = trunk_count(out)       # every trunk of a clump stays, a bare pole each
    if form == "flat":
        out = fell(out, info, rng, 2)
        return out, M, {"crown_axis": "+x", "trunks": trunks}
    return out, M, {"trunks": trunks}


def st_regrowth(m, info, rng, form, habit, src):
    import numpy as np
    M = mats("regrowth", src, [("wood", PAINT["young_wood"]), ("foliage", PAINT["fresh_leaf"]),
                               ("char", PAINT["char"])])
    H, ax = info["H"], info["axis"]
    if info.get("monopodial"):
        out, extra = crown_regrowth(m, info, rng)
        return out, M, extra
    parts, ring, shoot = [], 0.0, m
    if form == "resprout" and habit in ("tree", "shrub"):
        h = max(0.2, min(0.45, 0.04 * H)) if habit == "tree" else 0.1
        stub = repaint(stump_of(m, info, h, 2), {WOOD: 2})
        parts.append(stub)
        ring = 1.3 * max(info["r"], 0.03)
        if habit == "tree":            # a shoot is leafy from the ground: the crown, not a pole
            low = 0.35 * H
            shoot, _ = clip(m, low - m.V[:, 2])
            shoot = transformed(shoot, move=(0, 0, -low))
            H = float(np.ptp(shoot.V[:, 2])) or H
    if habit == "tree":
        n, lo, hi = int(rng.integers(3, 6)), 0.5, 1.4
    elif habit == "shrub":
        n, lo, hi = int(rng.integers(3, 5)), 0.25, min(0.6, 0.6 * H)
    else:
        n, lo, hi = int(rng.integers(3, 6)), 0.35 * H, 0.6 * H
    spread = max(ring, 0.25 * info["W"] if habit == "herb" else 0.35)
    s0 = (lo + hi) / 2 / H
    tmpl = cluster_decimate(transformed(shoot, scale=s0, about=(ax[0], ax[1], 0)),
                            max(500, int(0.85 * info["budget"] / n)))
    for i in range(n):
        s = rng.uniform(lo, hi) / H / s0
        kid = transformed(tmpl, R=rot_z(rng.uniform(0, 2 * math.pi)), scale=s,
                          about=(ax[0], ax[1], 0))
        ang = rng.uniform(0, 2 * math.pi)
        d = ring if ring else spread * math.sqrt(rng.uniform(0.05, 1.0))
        kid = transformed(kid, move=(d * math.cos(ang), d * math.sin(ang), 0))
        parts.append(kid)
    return merge(*parts), M, {"shoots": n}


RECIPES = {"burnt": st_burnt, "regrowth": st_regrowth, "coppice": st_coppice,
           "stump": st_stump, "windthrown": st_windthrown, "ash-dusted": st_ash,
           "salt-killed": st_salt}


def apply_state(mesh, src_mats, state, form, habit, conifer, seed, budget, monopodial=False,
                plot=False):
    """One state on one variant's mesh. Returns (mesh, materials, form, extra)."""
    import numpy as np
    if habit not in STATES[state]["habits"]:
        raise ValueError("a %s does not take the %s state" % (habit, state))
    if STATES[state].get("broadleaf") and conifer:
        raise ValueError("a conifer does not coppice (§5.5: oak, hornbeam, beech, hazel)")
    form = resolve_form(state, form, habit, conifer, monopodial)
    rng = np.random.default_rng(seed)
    info = measure(mesh)
    info.update(budget=int(budget), habit=habit, monopodial=bool(monopodial), plot=bool(plot))
    out, M, extra = RECIPES[state](mesh, info, rng, form, habit, src_mats)
    if not out.tris:
        raise ValueError("the %s state left nothing of the mesh" % state)
    before = out.tris
    out = cluster_decimate(out, budget)
    if out.tris < before:
        extra["decimated"] = [int(before), int(out.tris)]
    return out, M, form, extra


# ── the library side: make a key's state variants, index them ──────────────────────────────
def git_short(path):
    try:
        return subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def make(lib, key, state, recipe, form=None, force=False, only_seed=None):
    """Every variant of ``lib/key`` in ``state``. Yields (status, path, sidecar or reason)."""
    import numpy as np
    src_dir = os.path.join(lib, key)
    if not os.path.isdir(src_dir):
        raise ValueError("no baked variants at %s (bake the preset first)" % src_dir)
    habit, conifer, mono = habit_of(recipe), conifer_of(recipe), monopodial_of(recipe)
    if state not in takes(recipe):
        raise ValueError("preset %s (%s%s) does not take %s; it takes %s" % (
            recipe.get("preset", key), habit, ", conifer" if conifer else "", state,
            ", ".join(takes(recipe))))
    form_r = resolve_form(state, form, habit, conifer, mono)
    out_dir = os.path.join(lib, dir_key(key, state, form))
    tool = "proclib_states.py@" + git_short(HERE)
    for fn in sorted(os.listdir(src_dir)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(src_dir, fn), encoding="utf-8") as fh:
            sc = json.load(fh)
        if "glb" not in sc or "name" not in sc:        # not a variant's sidecar (a .ref.json)
            continue
        if only_seed is not None and sc.get("seed") != only_seed:
            continue
        glb = os.path.join(src_dir, sc["glb"])
        if not os.path.exists(glb):
            continue
        name = "%s@%s" % (sc["name"], os.path.basename(out_dir).split("@", 1)[1])
        dst = os.path.join(out_dir, name + ".glb")
        if os.path.exists(dst) and not force:
            yield "skipped-exists", dst, None
            continue
        plot = bool(recipe.get("plot_burn")) and state == "burnt"
        if plot:       # a plot keeps its own material indices; the burn tells ground from crop
            V, T, _, src_mats, S = read_glb(glb, True)
        else:
            V, T, S, src_mats = read_glb(glb)
        seed = seed_of(sc["name"], state, form_r)
        budget = int(sc.get("budget") or max(len(T), 1000))
        mesh, M, form_used, extra = apply_state(Mesh(V, T, S), src_mats, state, form,
                                                habit, conifer, seed, budget, mono, plot)
        digest = write_glb(dst, mesh.V, mesh.T, mesh.S, M, name)
        lo, hi = mesh.V.min(0), mesh.V.max(0)
        side = {"name": name, "preset": sc.get("preset"), "season": sc.get("season"),
                "key": key, "state": state, "form": form_used, "habit": habit, "monopodial": mono,
                "conifer": conifer, "seed": seed,
                "source": {"name": sc["name"], "glb": key + "/" + sc["glb"],
                           "glb_sha256": sc.get("glb_sha256"), "tris": sc.get("tris_after")},
                "frame_m": sc.get("size_m"), "size_m": [float(x) for x in hi - lo],
                "bbox_m": [[float(x) for x in lo], [float(x) for x in hi]],
                "tris": int(mesh.tris), "budget": budget, "under_budget": mesh.tris <= budget,
                "materials": [{k: v for k, v in m.items() if k != "roughness"}
                              for i, m in enumerate(M) if (mesh.S == i).any()],
                "extra": extra, "what": STATES[state]["what"],
                "matrix": STATES[state]["source"],
                "glb": os.path.basename(dst), "glb_sha256": digest,
                "licence": LICENCE, "generated": True, "host": socket.gethostname(),
                "tool": tool,
                "made": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
        with open(dst[:-4] + ".json", "w", encoding="utf-8") as fh:
            json.dump(side, fh, indent=1)
        yield "made", dst, side


def states_index(lib):
    """{source key: {state label: [variants]}} from every ``<key>@<label>`` folder's sidecars.
    Kept apart from library.json's ``presets`` so the site kit never draws a state where it
    asked for a living plant."""
    out = {}
    for d in sorted(os.listdir(lib)) if os.path.isdir(lib) else []:
        full = os.path.join(lib, d)
        if "@" not in d or d.startswith("_") or not os.path.isdir(full):
            continue
        key, label = d.split("@", 1)
        for fn in sorted(os.listdir(full)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(full, fn), encoding="utf-8") as fh:
                sc = json.load(fh)
            if "state" not in sc or not os.path.exists(os.path.join(full, sc.get("glb", ""))):
                continue
            out.setdefault(key, {}).setdefault(label, []).append(
                {"name": sc["name"], "glb": d + "/" + sc["glb"], "glb_sha256": sc["glb_sha256"],
                 "state": sc["state"], "form": sc["form"], "source": sc["source"]["name"],
                 "frame_m": sc.get("frame_m"), "size_m": sc["size_m"], "tris": sc["tris"],
                 "crown_axis": sc.get("extra", {}).get("crown_axis")})
    return out


# ── the before/after sheet ─────────────────────────────────────────────────────────────────
def render_job(pairs, out_dir, size=420, samples=24):
    """The Blender job for a sheet: each pair rendered twice (before, after) from one camera
    framed on both, so the after is drawn at the before's scale."""
    import numpy as np
    shots = []
    for i, p in enumerate(pairs):
        lo = np.minimum(np.array(p["before_bbox"][0]), np.array(p["after_bbox"][0]))
        hi = np.maximum(np.array(p["before_bbox"][1]), np.array(p["after_bbox"][1]))
        lo[2] = max(lo[2], -0.2)
        frame = {"lo": [float(x) for x in lo], "hi": [float(x) for x in hi]}
        for side in ("before", "after"):
            shots.append({"glb": p[side], "frame": frame,
                          "out": os.path.join(out_dir, "%02d_%s.png" % (i, side))})
        if needs_close(p):
            a_lo, a_hi = np.array(p["after_bbox"][0]), np.array(p["after_bbox"][1])
            a_lo[2] = max(a_lo[2], -0.2)
            shots.append({"glb": p["after"], "frame": {"lo": a_lo.tolist(), "hi": a_hi.tolist()},
                          "out": os.path.join(out_dir, "%02d_close.png" % i)})
    return {"size": size, "samples": samples, "shots": shots}


def needs_close(p):
    """An after under 45% of its before's size gets a close-up beside the same-scale pair."""
    import numpy as np
    b = np.ptp(np.array(p["before_bbox"]), 0).max()
    a = np.ptp(np.array(p["after_bbox"]), 0).max()
    return a < 0.45 * b


def render_main(job_path):
    """Inside Blender: render each shot of the job on a plain ground under a sun."""
    import bpy
    from mathutils import Vector
    with open(job_path, encoding="utf-8") as fh:
        job = json.load(fh)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = int(job.get("samples", 24))
    try:
        sc.cycles.use_denoising = True
    except AttributeError:
        pass
    sc.render.resolution_x = sc.render.resolution_y = int(job.get("size", 420))
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.62, 0.68, 0.78, 1)
    bg.inputs[1].default_value = 0.9
    sc.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.2
    sun.data.angle = math.radians(4)
    sun.rotation_euler = (math.radians(48), 0, math.radians(-35))
    sc.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=400)
    ground = bpy.context.active_object
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.34, 0.31, 0.26, 1)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    ground.data.materials.append(gm)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    sc.collection.objects.link(cam)
    sc.camera = cam
    try:
        bpy.ops.preferences.addon_enable(module="io_scene_gltf2")
    except Exception:
        pass
    for shot in job["shots"]:
        lo, hi = Vector(shot["frame"]["lo"]), Vector(shot["frame"]["hi"])
        c = (lo + hi) / 2
        rad = max((hi - lo).length / 2, 0.3)
        fov = cam.data.angle
        dist = rad / math.sin(fov / 2) * 1.02
        az, el = math.radians(-58), math.radians(14)
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
        cam.location = c + d * dist
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        cam.data.clip_end = dist * 4 + 50
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=shot["glb"])
        new = [o for o in bpy.data.objects if o not in before]
        sc.render.filepath = shot["out"]
        bpy.ops.render.render(write_still=True)
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        print("[render] %s" % shot["out"], flush=True)
    return 0


def find_blender():
    env = os.environ.get("BLENDER")
    if env and os.path.exists(env):
        return env
    mac = "/Applications/Blender.app/Contents/MacOS/Blender"
    if os.path.exists(mac):
        return mac
    from shutil import which
    return which("blender")


def compose(pairs, shots_dir, out_png, state, form):
    """The rendered pairs as one labelled sheet (needs PIL): a row per preset, before | after."""
    from PIL import Image, ImageDraw, ImageFont
    tiles = []
    for i, p in enumerate(pairs):
        close = os.path.join(shots_dir, "%02d_close.png" % i)
        tiles.append((Image.open(os.path.join(shots_dir, "%02d_before.png" % i)).convert("RGB"),
                      Image.open(os.path.join(shots_dir, "%02d_after.png" % i)).convert("RGB"),
                      Image.open(close).convert("RGB") if os.path.exists(close) else None))
    w, h = tiles[0][0].size
    cols = 3 if any(t[2] is not None for t in tiles) else 2
    pad, head, label = 12, 64, 40
    W = cols * w + (cols + 1) * pad
    H = head + len(tiles) * (h + label + pad) + pad + 22
    sheet = Image.new("RGB", (W, H), (246, 244, 239))
    d = ImageDraw.Draw(sheet)
    try:
        big = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
        small = ImageFont.truetype("DejaVuSans.ttf", 14)
    except OSError:
        big = small = ImageFont.load_default()
    title = "%s%s" % (state, "" if form in (None, STATES[state]["forms"][0]) else " (%s)" % form)
    d.text((pad, 10), title, fill=(30, 30, 30), font=big)
    d.text((pad, 40), STATES[state]["what"], fill=(80, 80, 80), font=small)
    y = head
    for (b, a, c), p in zip(tiles, pairs):
        d.text((pad, y + 4), "before: %s  (%.1f m)" % (p["before_name"], p["before_h"]),
               fill=(40, 40, 40), font=small)
        d.text((2 * pad + w, y + 4), "after: %s (%.1f m, %d tris)" % (
            p["after_name"].split("@")[0].rsplit("-", 1)[-1] + "@" + p["after_name"].split("@")[1],
            p["after_h"], p["after_tris"]), fill=(40, 40, 40), font=small)
        if c is not None:
            d.text((3 * pad + 2 * w, y + 4), "after, close up (not to scale)",
                   fill=(40, 40, 40), font=small)
        y += label - 16
        sheet.paste(b, (pad, y))
        sheet.paste(a, (2 * pad + w, y))
        if c is not None:
            sheet.paste(c, (3 * pad + 2 * w, y))
        y += h + pad + 16
    d.text((pad, H - 22), "GENERATED: proclib_states.py; each pair "
           "from one camera, so the after is at the before's scale", fill=(110, 110, 110),
           font=small)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    sheet.save(out_png)
    return out_png


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if len(argv) == 2 and argv[0] == "render":
        sys.stdout.flush()
        code = render_main(argv[1])
        sys.stdout.flush()
        os._exit(code)
    print(__doc__)
    sys.exit(2)
