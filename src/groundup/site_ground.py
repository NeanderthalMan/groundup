#!/usr/bin/env python3
"""The ground near the camera: a site-kit job's terrain refined from metres to centimetres.

    import site_ground as G
    G.refine(job_dir, spec, fields=G.fields_of(er, res, x0, y0, step), overrides=ov)

A job's terrain is one regular grid, a cell every few metres. ``refine`` reads where the job's
cameras go and writes a second mesh that replaces that grid: the same cells far away, each split
in four again and again toward the camera's path, until a cell is ``ratio`` of its distance from
the lens or ``finest_m`` across. It is called last, when the spec is whole and before spec.json is
written, and it edits ``spec`` in place (``terrain.near``; render_kit/SPEC.md has the format).

**One mesh, so no seams.** The cells form a quadtree in which neighbours differ by one split at
most, and a cell beside a smaller one takes that one's corner into its own outline. Every edge is
shared, so there is nothing to crack, and a vertex's height depends on its place alone.

**Height.** The grid's own heights stay where they are; between them the ground follows a smooth
curve through them (Catmull-Rom) in place of flat facets, and carries relief the grid is too
coarse for: value noise in octaves from the grid's cell down to the finest, each as strong as the
ground there is rough (rock most, silt least), and each fading in where the cells are fine enough
to hold it. Under buildings, walls, terraces and tracks, and ``margin_m`` around them, the ground
stays exactly the grid's, so nothing built floats or sinks. Trees and other scattered things do
stand on the refined ground: their rows are moved by the change beneath them.

**Ground materials.** Each vertex carries a share of each of LAYERS, laid over one another in the
order rock falls, water settles and grass grows, from the erosion and ecosystem runs' masks:

    soil    what the rest leave bare             grass   where plants cover it, thin on crests
    silt    flat ground that gathers water       wet     saturated ground and the riparian strip
    scree   scree, talus, debris, block fields   rock    the run's rock and cliffs, steep ground
    wear    0 here; site_ground.wear() fills it

An override (site_overrides.py) may name any of them as ``ground.<layer>``, or ``wear``.

Needs numpy. The same inputs write the same bytes. All of it is GENERATED detail under the grid's
own resolution, not survey.
"""
import hashlib
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import site_scene_kit as K  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

GROUND_VERSION = 1
LAYERS = ("soil", "grass", "scree", "rock", "wet", "silt", "wear")
# roughness of each: (metres of relief at a 1 m wavelength, how fast it falls off below that)
RELIEF = {"soil": (0.045, 0.75), "grass": (0.065, 0.55), "scree": (0.1, 0.4), "rock": (0.15, 0.75),
          "wet": (0.02, 0.7), "silt": (0.01, 0.8), "wear": (0.012, 0.8)}
DEFAULTS = {"finest_m": 0.1, "ratio": 0.012, "max_cells": 1500000, "seed": 1, "relief": 1.0,
            "margin_m": 3.0, "fade_m": 400.0}
FIELDS = ("slope", "wetness", "curvature", "scree", "talus", "debris", "block_field", "rock", "cliff",
          "riparian", "saturated", "cover", "community")


def _smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def noise(u, v, wave, seed):
    """Smooth value noise, -1 to 1, one cell ``wave`` metres."""
    x, y = u / wave, v / wave
    i, j = np.floor(x), np.floor(y)
    fx, fy = x - i, y - j
    fx, fy = fx * fx * fx * (fx * (6 * fx - 15) + 10), fy * fy * fy * (fy * (6 * fy - 15) + 10)
    i, j = i.astype(np.int64), j.astype(np.int64)

    def at(di, dj):
        h = (((i + di) * 73856093) ^ ((j + dj) * 19349663) ^ (seed * 2654435761)) & 0xFFFFFFFF
        h = ((h ^ (h >> 15)) * 2246822519) & 0xFFFFFFFF
        h = ((h ^ (h >> 13)) * 3266489917) & 0xFFFFFFFF
        return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0x800000) - 1.0
    a, b, c, d = at(0, 0), at(1, 0), at(0, 1), at(1, 1)
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def fields_of(er, res, x0, y0, step):
    """The masks ``refine`` reads, from an erosion result and an ecosystem result on one grid."""
    f = {k: np.asarray(src[k]) for src in (er, res or {}) for k in FIELDS if k in src}
    return {"arrays": f, "x0": float(x0), "y0": float(y0), "step": float(step)}


class Ground:
    """The refined ground as a function of place: ``eval(u, v)`` in the terrain's own frame."""

    def __init__(self, job_dir, spec, fields=None, overrides=None, **params):
        bad = sorted(set(params) - set(DEFAULTS))
        if bad:
            raise ValueError("refine has no parameter %s" % ", ".join(bad))
        self.p = dict(DEFAULTS, **params)
        T = self.T = spec["terrain"]
        self.H = np.fromfile(os.path.join(job_dir, T["heights"]), "<f4").reshape(T["nu"], T["nv"]).astype(float)
        self.fields, self.overrides = fields, overrides
        (self.ue, self.un), (self.ve, self.vn) = T["u_axis_en"], T["v_axis_en"]
        self.step, self.u0, self.v0 = float(T["step"]), float(T["u0"]), float(T["v0"])
        if not 0 < self.p["finest_m"] <= self.step or self.p["ratio"] <= 0:
            raise ValueError("finest_m must lie between 0 and the grid's step, and ratio above 0")
        self.path = self._path(spec)
        self.solids = self._solids(job_dir, spec)
        self.wears = []                                        # (quad, depth_m, strength): see wear()

    # ── frames ──
    def en(self, u, v):
        return u * self.ue + v * self.ve, u * self.un + v * self.vn

    def uv(self, e, n):
        det = self.ue * self.vn - self.un * self.ve
        return (e * self.vn - n * self.ve) / det, (n * self.ue - e * self.un) / det

    # ── the grid, read two ways ──
    def _cell(self, u, v):
        x = np.clip((u - self.u0) / self.step, 0, self.H.shape[0] - 1)
        y = np.clip((v - self.v0) / self.step, 0, self.H.shape[1] - 1)
        i = np.minimum(x.astype(np.int64), self.H.shape[0] - 2)
        j = np.minimum(y.astype(np.int64), self.H.shape[1] - 2)
        return i, j, x - i, y - j

    def base(self, u, v):
        """The job's own ground, as Blender draws the plain grid's corners."""
        i, j, x, y = self._cell(u, v)
        H = self.H
        return ((H[i, j] * (1 - x) + H[i + 1, j] * x) * (1 - y)
                + (H[i, j + 1] * (1 - x) + H[i + 1, j + 1] * x) * y)

    def curve(self, u, v):
        """The smooth surface through the same heights."""
        i, j, x, y = self._cell(u, v)
        a, b = self.H.shape

        def w(t):
            return (-.5 * t + t * t - .5 * t ** 3, 1 - 2.5 * t * t + 1.5 * t ** 3,
                    .5 * t + 2 * t * t - 1.5 * t ** 3, -.5 * t * t + .5 * t ** 3)
        wx, wy, out = w(x), w(y), 0.0
        for p in range(4):
            for q in range(4):
                out = out + wx[p] * wy[q] * self.H[np.clip(i + p - 1, 0, a - 1), np.clip(j + q - 1, 0, b - 1)]
        return out

    def field(self, name, u, v):
        """One of the runs' masks at a place, or None when the run had none."""
        f = self.fields and self.fields["arrays"].get(name)
        if f is None:
            return None
        ny, nx = f.shape
        x = np.clip((u - self.fields["x0"]) / self.fields["step"], 0, nx - 1.0)
        y = np.clip((v - self.fields["y0"]) / self.fields["step"], 0, ny - 1.0)
        i, j = np.minimum(x.astype(np.int64), nx - 2), np.minimum(y.astype(np.int64), ny - 2)
        x, y = x - i, y - j
        return (f[j, i] * (1 - x) + f[j, i + 1] * x) * (1 - y) + (f[j + 1, i] * (1 - x) + f[j + 1, i + 1] * x) * y

    # ── where the camera goes, and what is built ──
    def _path(self, spec):
        frames, pts = (spec.get("render") or {}).get("frames"), []
        for c in spec["cameras"]:
            if "ortho_scale" in c:
                continue
            fs = range(frames[0], frames[1] + 1) if frames and c.get("keys") else [(c.get("keys") or [{"frame": 0}])[0]["frame"]]
            last = None
            for f in fs:
                e = K.camera_at(c, f)["eye"]
                if last is None or math.dist(e, last) > 4 * self.p["finest_m"] or f == fs[-1]:
                    pts.append(tuple(map(float, e)))
                    last = e
        return sorted(set(pts))

    def _solids(self, job_dir, spec):
        """Footprints the ground must not move under, as [e, n] polygons."""
        out = []

        def strip(rows, a=(0, 1), b=(2, 3)):
            for r, s in zip(rows, rows[1:]):
                out.append([(r[a[0]], r[a[1]]), (r[b[0]], r[b[1]]), (s[b[0]], s[b[1]]), (s[a[0]], s[a[1]])])
        for w in spec.get("walls", []) + spec.get("lines", []):
            strip(w["rows"])
        for t in spec.get("terraces", []):
            strip(t["rows"] + (t["rows"][:1] if t.get("closed") else []))
        ec = spec.get("economy") or {}
        for t in ec.get("tracks", []):
            if not t.get("worn"):                             # a worn track is the ground itself
                for rb in t["ribbons"]:
                    strip(rb["rows"])
        out += [[tuple(p[:2]) for p in q["ring"]] for q in spec.get("polys", [])]
        for p in spec.get("points", []):
            r = max(p["dims"][:2] if p.get("shape") == "box" else p["dims"][:1]) * 0.75
            e, n = p["at"][:2]
            out.append([(e - r, n - r), (e + r, n - r), (e + r, n + r), (e - r, n + r)])
        fill = spec.get("fill") or {}
        if fill.get("count"):
            R = np.fromfile(os.path.join(job_dir, fill["rows"]), "<f4").reshape(-1, 8).astype(float)
            for e, n, _, _, w, d, ax, ay in R:
                a, b = (ax * w / 2, ay * w / 2), (-ay * d / 2, ax * d / 2)
                out.append([(e + s * a[0] + t * b[0], n + s * a[1] + t * b[1]) for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        for h in (spec.get("hero") or spec.get("temple") or {}).get("parts", []):
            ring = _part_ring(h)
            if ring:
                out.append(ring)
        return out

    def distance(self, u, v, z):
        """Metres from the nearest point of any camera's path."""
        e, n = self.en(u, v)
        d = np.full(np.shape(u), np.inf)
        for pe, pn, pz in self.path:
            d = np.minimum(d, (e - pe) ** 2 + (n - pn) ** 2 + (z - pz) ** 2)
        return np.sqrt(d)

    def target(self, d):
        """How wide a cell may be at that distance."""
        return np.maximum(self.p["finest_m"], self.p["ratio"] * d)

    def near_polygons(self, polys, u, v, reach):
        """Distance to the nearest of ``polys`` (0 inside), up to ``reach``; and which one."""
        e, n = self.en(u, v)
        order = np.argsort(e, kind="stable")
        es, ns = e[order], n[order]
        best, which = np.full(len(e), float(reach)), np.full(len(e), -1)
        for k, ring in enumerate(polys):
            a = np.asarray(ring, float)
            lo, hi = a.min(0) - reach, a.max(0) + reach
            s = slice(*np.searchsorted(es, (lo[0], hi[0])))
            sel = np.flatnonzero((ns[s] > lo[1]) & (ns[s] < hi[1])) + s.start
            if not len(sel):
                continue
            x, y = es[sel], ns[sel]
            hit, near = np.zeros(len(sel), bool), np.full(len(sel), np.inf)
            for (ax, ay), (bx, by) in zip(a, np.roll(a, -1, 0)):
                if ay != by:
                    hit ^= ((ay > y) != (by > y)) & (x < (bx - ax) * (y - ay) / (by - ay) + ax)
                dx, dy = bx - ax, by - ay
                t = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1.0), 0, 1)
                near = np.minimum(near, np.hypot(x - ax - t * dx, y - ay - t * dy))
            near[hit] = 0.0
            better = near < best[sel]
            best[sel[better]], which[sel[better]] = near[better], k
        out, idx = np.empty_like(best), np.empty_like(which)
        out[order], idx[order] = best, which
        return out, idx

    # ── what the ground is made of ──
    def layers(self, u, v):
        """{layer: share}, adding up to 1 without ``wear``, which lies over the rest."""
        s = self.p["seed"]
        big, small = noise(u, v, 4.1, s + 11), noise(u, v, 0.83, s + 12)
        rag = 0.65 * big + 0.35 * small                       # breaks a mask's edge up
        get = lambda k: self.field(k, u, v)
        slope = get("slope")
        if slope is None:
            h = self.step * 0.5
            gu = (self.curve(u + h, v) - self.curve(u - h, v)) / (2 * h)
            gv = (self.curve(u, v + h) - self.curve(u, v - h)) / (2 * h)
            slope = np.degrees(np.arctan(np.hypot(gu, gv)))

        def most(names):
            got = [g for g in map(get, names) if g is not None]
            return np.max(got, axis=0) if got else np.zeros_like(u)
        L = {}
        L["rock"] = np.maximum(_smooth(most(("rock", "cliff")) + 0.35 * rag, 0.45, 0.8) * _smooth(slope + 8 * rag, 8, 20),
                               _smooth(slope + 6 * rag, 36, 44))
        L["scree"] = _smooth(most(("scree", "talus", "debris", "block_field")) + 0.35 * rag, 0.4, 0.75)
        twi, flat = get("wetness"), _smooth(-slope + 2 * rag, -9, -4)
        L["wet"] = _smooth(most(("saturated", "riparian")) + 0.3 * rag, 0.35, 0.7) * flat
        L["silt"] = np.zeros_like(u)
        if twi is not None:
            L["wet"] = np.maximum(L["wet"], _smooth(twi + rag, 14, 17) * flat)
            L["silt"] = _smooth(twi + 1.2 * rag, 9.5, 12.5) * _smooth(-slope + rag, -5, -2)
        curv = get("curvature")
        crest = 0.0 if curv is None else np.clip(-curv * 25.0, -0.3, 0.4)
        L["grass"] = np.clip(_smooth(rag + 0.5 * noise(u, v, 17.0, s + 13) + 0.3 - crest, -0.2, 0.4), 0, 1)
        left, out = np.ones_like(u), {}
        for k in ("rock", "scree", "wet", "silt", "grass"):    # each takes its share of what is left
            out[k] = left * L[k]
            left = left - out[k]
        out["soil"] = left
        out["wear"] = np.zeros_like(u)
        if self.overrides:
            e, n = self.en(u, v)
            self.overrides.points({"ground." + k: out[k] for k in LAYERS[:-1]}, e, n)
            total = sum(out[k] for k in LAYERS[:-1])
            bare = total <= 1e-9
            out["soil"] = np.where(bare, 1.0, out["soil"])
            for k in LAYERS[:-1]:
                out[k] = out[k] / np.where(bare, 1.0, total)
        return out

    def eval(self, u, v):
        """(height, {layer: share}, nearness 1..0) at places given in the terrain's frame."""
        p, flat = self.p, self.base(u, v)
        d = self.distance(u, v, flat)
        L = self.layers(u, v)
        cell = self.target(d)
        amp = {k: RELIEF[k] for k in LAYERS}
        up, wave, k = np.zeros_like(flat), self.step, 0
        while wave >= 2 * p["finest_m"]:
            a = sum(L[n] * amp[n][0] * wave ** amp[n][1] for n in LAYERS[:-1])
            there = np.clip((wave / cell - 2.0) / 2.0, 0.0, 1.0)
            some = there > 0
            if some.any():
                n = noise(u[some], v[some], wave, p["seed"] + 101 + k)
                # rock breaks in ledges and edges, not swells
                n = n * (1 - L["rock"][some]) + (1 - 2 * np.abs(n)) * L["rock"][some]
                up[some] += a[some] * there[some] * n
            wave, k = wave / 2.0, k + 1
        fine = np.clip((self.step / cell - 1.0), 0.0, 1.0)     # where the grid's own cells stand, so does it
        near, _ = self.near_polygons(self.solids, u, v, p["margin_m"])
        keep = _smooth(near, 0.15 * p["margin_m"], p["margin_m"]) if self.solids else 1.0
        change = (self.curve(u, v) - flat) * fine + up * p["relief"]
        z = flat + change * keep
        z, L["wear"] = self._worn(u, v, z, L)
        return z, L, 1.0 - _smooth(d, 0.4 * p["fade_m"], p["fade_m"])

    def _worn(self, u, v, z, L):
        return z, L["wear"]

    # ── the mesh ──
    def cells(self):
        """Leaves of the quadtree as (level, i, j) arrays, neighbours within one level."""
        nu, nv = self.H.shape
        deep = max(0, int(math.ceil(math.log2(self.step / self.p["finest_m"]) - 1e-9)))
        i, j = (a.ravel() for a in np.meshgrid(np.arange(nu - 1), np.arange(nv - 1), indexing="ij"))
        done, total = [], 0
        for lv in range(deep + 1):
            s = self.step / 2 ** lv
            u, v = self.u0 + (i + 0.5) * s, self.v0 + (j + 0.5) * s
            d = np.maximum(0.0, self.distance(u, v, self.base(u, v)) - 0.71 * s)
            split = (s > self.target(d) * 1.0001) if lv < deep and self.path else np.zeros(len(i), bool)
            done.append((i[~split], j[~split]))
            total += int((~split).sum())
            if total + 4 * int(split.sum()) > self.p["max_cells"]:
                return None
            i, j = i[split], j[split]
            i, j = (np.concatenate([2 * i + a for a, _ in _KIDS]), np.concatenate([2 * j + b for _, b in _KIDS]))
        return deep, [(lv, c) for lv, c in enumerate(self._balance(done, deep)) if len(c)]

    def _balance(self, done, deep):
        """Split any leaf with a neighbour two levels finer, until there is none: then an edge has
        at most one corner in its middle. Returns each level's leaves as sorted (i, j) rows."""
        wide = (max(self.H.shape) + 1) * 2 ** deep            # no j reaches it, so i * wide + j is one cell
        leaves = [np.sort(i * wide + j) for i, j in done]
        while True:
            exist = [None] * len(leaves)                      # every node at a level, split or not
            for lv in range(len(leaves) - 1, -1, -1):
                up = exist[lv + 1] if lv + 1 < len(leaves) else np.zeros(0, np.int64)
                exist[lv] = np.union1d(leaves[lv], (up // wide // 2) * wide + up % wide // 2)
            moved = False
            for lv in range(len(leaves) - 2):
                i, j, bad = 4 * (leaves[lv] // wide), 4 * (leaves[lv] % wide), np.zeros(len(leaves[lv]), bool)
                for k in range(4):
                    for x, y in ((i - 1, j + k), (i + 4, j + k), (i + k, j - 1), (i + k, j + 4)):
                        bad |= np.isin(x * wide + y, exist[lv + 2])
                if bad.any():
                    i, j, moved = leaves[lv][bad] // wide, leaves[lv][bad] % wide, True
                    kids = np.concatenate([(2 * i + a) * wide + 2 * j + b for a, b in _KIDS])
                    leaves[lv], leaves[lv + 1] = leaves[lv][~bad], np.sort(np.concatenate([leaves[lv + 1], kids]))
            if not moved:
                return [np.stack([k // wide, k % wide], 1) for k in leaves]

    def mesh(self):
        """{verts, loops, sizes, layers, near}: one watertight mesh, wound upward in the EN frame."""
        got = self.cells()
        while got is None:                                     # too many: coarsen evenly, and say so
            self.p["ratio"] *= 1.15
            self.p["finest_m"] *= 1.15 if self.p["ratio"] > 0.05 else 1.0
            got = self.cells()
        deep, groups = got
        wide = (self.H.shape[1] - 1) * 2 ** deep + 1           # a vertex's key: i * wide + j at the finest cell
        corners = []
        for lv, c in groups:
            s = 2 ** (deep - lv)
            corners.append(np.concatenate([(c[:, 0] + a) * s * wide + (c[:, 1] + b) * s for a, b in _RING]))
        keys = np.unique(np.concatenate(corners))
        loops, sizes = [], []
        flip = self.ue * self.vn - self.un * self.ve < 0
        for lv, c in groups:
            s = 2 ** (deep - lv)
            col = []
            for k, (a, b) in enumerate(_RING):
                col.append((c[:, 0] + a) * s * wide + (c[:, 1] + b) * s)
                if s > 1:                                     # the middle of the edge, if a smaller cell has a corner there
                    a2, b2 = _RING[(k + 1) % 4]
                    col.append((2 * c[:, 0] + a + a2) * (s // 2) * wide + (2 * c[:, 1] + b + b2) * (s // 2))
            q = np.stack(col, 1)
            at = np.minimum(np.searchsorted(keys, q), len(keys) - 1)
            there = keys[at] == q
            if flip:
                at, there = at[:, ::-1], there[:, ::-1]
            loops.append(at[there])
            sizes.append(there.sum(1))
        cell = self.step / 2 ** deep
        u, v = self.u0 + (keys // wide) * cell, self.v0 + (keys % wide) * cell
        z, L, near = self.eval(u, v)
        e, n = self.en(u, v)
        return {"verts": np.stack([e, n, z], 1).astype("<f4"), "loops": np.concatenate(loops).astype("<i4"),
                "sizes": np.concatenate(sizes).astype("u1"),
                "layers": np.round(np.stack([L[k] for k in LAYERS] + [near], 1) * 255).astype("u1")}


_KIDS = ((0, 0), (1, 0), (0, 1), (1, 1))
_RING = ((0, 0), (1, 0), (1, 1), (0, 1))


def _part_ring(h):
    """A hero part's footprint, for the kinds that say where they stand."""
    at = h.get("at") or ([h["e"], h["n"]] if "e" in h and "n" in h else None)
    if not at:
        return None
    r = max([float(h[k]) for k in ("w", "d") if k in h] + [2 * float(p[0]) for p in h.get("profile", [])] + [1.0]) * 0.75
    return [(at[0] - r, at[1] - r), (at[0] + r, at[1] - r), (at[0] + r, at[1] + r), (at[0] - r, at[1] + r)]


def refine(job_dir, spec, fields=None, overrides=None, materials=None, **params):
    """Write the refined ground into the job and ``terrain.near`` into ``spec``. ``materials``
    ({layer: key}) paints a layer with one of the job's ``pbr`` or ``palette`` materials. Returns
    the Ground, whose ``eval`` tells a caller where the ground now is."""
    if np is None:
        raise RuntimeError("site_ground needs numpy")
    T = spec["terrain"]
    if "near" in T:
        raise ValueError("this spec's ground is already refined; rebuild the job first")
    bad = sorted(set(materials or {}) - set(LAYERS))
    if bad:
        raise ValueError("no ground layer %s (known: %s)" % (", ".join(bad), ", ".join(LAYERS)))
    g = Ground(job_dir, spec, fields, overrides, **params)
    if not g.path:
        raise ValueError("refine needs a perspective camera: the job has none")
    asked = (g.p["finest_m"], g.p["ratio"])
    m = g.mesh()
    near = {"layer_names": list(LAYERS) + ["near"], "counts": {"verts": len(m["verts"]), "cells": len(m["sizes"])},
            "params": g.p, "kit": GROUND_VERSION, "sha256": {},
            "source": "GENERATED: site_ground.refine, seed %d; relief under the grid's %g m cells" % (g.p["seed"], g.step)}
    if (g.p["finest_m"], g.p["ratio"]) != asked:
        near["coarsened_from"] = {"finest_m": asked[0], "ratio": asked[1]}
    if materials:
        near["materials"] = dict(materials)
    for k, a in m.items():
        name = "ground_%s.%s" % (k, {"verts": "f32", "loops": "i32"}.get(k, "u8"))
        a.tofile(os.path.join(job_dir, name))
        near[k], near["sha256"][k] = name, hashlib.sha256(a.tobytes()).hexdigest()
    near["moved"] = {}
    for what, block in (("scatter", spec.get("scatter")), ("economy", (spec.get("economy") or {}).get("instances")),
                        ("banks", spec.get("banks"))):
        if block and block.get("count") and block.get("rows"):
            near["moved"][what] = _stand(g, os.path.join(job_dir, block["rows"]), block.get("stride", 8))
    near["cameras"] = _clearance(g, spec)
    T["near"] = near
    return g


def _stand(g, path, stride):
    """Move a file of rows (e n z ...) by what the ground under each gained. Returns how many moved."""
    R = np.fromfile(path, "<f4").reshape(-1, stride)
    u, v = g.uv(R[:, 0].astype(float), R[:, 1].astype(float))
    up = g.eval(u, v)[0] - g.base(u, v)
    R[:, 2] += up.astype("<f4")
    R.tofile(path)
    return int((np.abs(up) > 1e-3).sum())


def _clearance(g, spec):
    """{camera: its least height over the refined ground}: below about 0.3 m it is in the grass."""
    out = {}
    for c in spec["cameras"]:
        if "ortho_scale" in c:
            continue
        fr = (spec.get("render") or {}).get("frames")
        fs = range(fr[0], fr[1] + 1) if fr and c.get("keys") else [(c.get("keys") or [{"frame": 0}])[0]["frame"]]
        eyes = np.array([K.camera_at(c, f)["eye"] for f in fs], float)
        out[c["name"]] = round(float((eyes[:, 2] - g.eval(*g.uv(eyes[:, 0], eyes[:, 1]))[0]).min()), 2)
    return out
