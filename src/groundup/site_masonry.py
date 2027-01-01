#!/usr/bin/env python3
"""Stonework near the camera: walls laid in stones, gates, towers and paved streets. NO bpy.

    python3 site_masonry.py JOB            # bake a job whose spec.json asks for any of it
    site_masonry.lay(job_dir, spec)        # the same, on a spec in hand

A wall in a job is a swept strip, which reads as stone from across a valley and as a slab from
across a street. This lays stones on it: each one its own piece of mesh, standing proud of the joint
round it, with a worn edge and a rough face. What to lay is asked for in the spec, and only stones
within ``reach_m`` of a camera are made, finer the nearer they are. The strips themselves are not
touched, so whatever checks a wall's line (site_scene_kit.scene_fault_problems) reads what it did.

``walls[i].masonry``   {"kind": "coursed" | "rubble", "course_m", "depth_m", "sides", "coping", "crenels"}
``lines[i].paving``    {"kind": "cobble" | "flagstone" | "earth", "kerb", "drain"}
``gates``              a gatehouse with a passage under an arch or a lintel, and its leaves
``towers``             round or square, with string courses, loops and a parapet or a roof

SPEC.md lists every key and its default; an unknown one is refused. The result is
``spec["stonework"]``: one mesh in parts, which both the Blender half and the USD exporter read.

Needs numpy. The same inputs write the same bytes. All of it is GENERATED: no stone here was surveyed.
"""
import hashlib
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import site_ground as GR  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

MASONRY_VERSION = 1
DEFAULTS = {"reach_m": 60.0, "finest_m": 0.02, "ratio": 0.004, "max_faces": 2500000, "seed": 1}
WALL = {"kind": "coursed", "course_m": 0.34, "depth_m": 0.05, "sides": ["left", "right"], "coping": True, "crenels": None}
CRENELS = {"side": "left", "merlon_m": 1.3, "gap_m": 0.8, "height_m": 0.9, "parapet_m": 0.9, "thick_m": 0.5}
PAVING = {"kind": "cobble", "size_m": None, "kerb": True, "drain": "centre", "material": None, "kerb_material": None}
PAVING_KINDS = {"cobble": 0.17, "flagstone": 0.75, "earth": None}       # the size of one stone, metres
GATE = {"name": None, "at": None, "axis": [1, 0], "base": None, "foot_m": 1.5, "w": 10.0, "d": 6.0, "h": 7.5, "opening_w": 3.6,
        "opening_h": 4.4, "head": "arch", "rise_m": None, "kind": "coursed", "course_m": 0.34, "depth_m": 0.05,
        "crenels": True, "leaves": True, "open_deg": 78.0, "material": "grey_block", "leaf_material": "timber",
        "iron_material": "slag", "props": None}
TOWER = {"name": None, "at": None, "base": None, "shape": "round", "r": 4.0, "w": 8.0, "d": 8.0, "axis": [1, 0], "h": 10.0,
         "kind": "coursed", "course_m": 0.34, "depth_m": 0.05, "strings": None, "loops": None, "top": "crenels",
         "roof_h": None, "material": "grey_block", "roof_material": "shingle", "props": None}
LOOP = {"az_deg": 0.0, "z": 3.0, "w": 0.14, "h": 1.1}
CHOICES = {"head": ("arch", "lintel"), "shape": ("round", "square"), "top": ("crenels", "cone", "flat"),
           "drain": ("centre", "sides", None)}


def settle(given, defaults, who, kinds=("coursed", "rubble")):
    """A block with its defaults filled in; ValueError for a key or a choice it does not know."""
    given = {} if given is True else dict(given)
    bad = sorted(set(given) - set(defaults))
    if bad:
        raise ValueError("%s: unknown key(s) %s (known: %s)" % (who, ", ".join(bad), ", ".join(sorted(defaults))))
    c = dict(defaults, **given)
    for k, known in dict(CHOICES, kind=kinds).items():
        if k in c and c[k] not in known:
            raise ValueError("%s: %s is %r (known: %s)" % (who, k, c[k], ", ".join(str(x) for x in known)))
    for k, v in c.items():
        if k != "rise_m" and isinstance(defaults[k], float) and not (isinstance(v, (int, float)) and math.isfinite(v)):
            raise ValueError("%s: %s must be a number, not %r" % (who, k, v))
    for k in ("name", "at", "base"):
        if k in defaults and c[k] is None:
            raise ValueError("%s: %s is missing" % (who, k))
    return c


# ── surfaces: at(s, t, h) is the point s along, t up (or across), h out from the face ──

class Face:
    """A vertical face over a plan polyline. ``out`` is each vertex's outward direction."""

    def __init__(self, pts, out, closed=False, sharp=False):
        P, O = np.asarray(pts, float), np.asarray(out, float)
        if closed:
            P, O = np.vstack([P, P[:1]]), np.vstack([O, O[:1]])
        self.P, self.O, self.closed, self.sharp = P, O, closed, sharp
        self.S = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
        self.L = float(self.S[-1])

    def _seg(self, s):
        s = np.asarray(s, float)
        if self.closed:
            s = np.mod(s, self.L)
        k = np.clip(np.searchsorted(self.S, s, "right") - 1, 0, len(self.S) - 2)
        return k, ((s - self.S[k]) / np.maximum(self.S[k + 1] - self.S[k], 1e-9))[..., None]

    def plan(self, s):
        k, f = self._seg(s)
        return self.P[k] * (1 - f) + self.P[k + 1] * f

    def out(self, s):
        k, f = self._seg(s)
        o = self.O[k] if self.sharp else self.O[k] * (1 - np.clip(f, 0, 1)) + self.O[k + 1] * np.clip(f, 0, 1)
        return o / np.maximum(np.hypot(o[..., 0], o[..., 1]), 1e-9)[..., None]

    def at(self, s, t, h):
        p = self.plan(s) + self.out(s) * np.asarray(h)[..., None]
        return np.concatenate([p, np.broadcast_to(t, p.shape[:-1])[..., None]], axis=-1)


class Strip:
    """The top of a swept strip: s along it, t across in metres from its middle, h up."""

    def __init__(self, rows, lift=None):
        R = [list(map(float, r)) for r in rows]
        self.A, self.B = np.array([r[:2] for r in R]), np.array([r[2:4] for r in R])
        n = max(len(r) - 5 for r in R)
        q = np.linspace(0, 1, n)
        self.Z = np.array([np.interp(q, np.linspace(0, 1, len(r) - 5), r[4:-1]) for r in R])
        mid = (self.A + self.B) / 2
        self.S = np.concatenate([[0], np.cumsum(np.maximum(np.hypot(*np.diff(mid, axis=0).T), 1e-6))])
        self.L, self.W = float(self.S[-1]), float(np.median(np.hypot(*(self.B - self.A).T)))
        self.lift = lift

    def at(self, s, t, h):
        s, t = np.broadcast_arrays(np.asarray(s, float), np.asarray(t, float))
        k = np.clip(np.searchsorted(self.S, s, "right") - 1, 0, len(self.S) - 2)
        f = (s - self.S[k]) / (self.S[k + 1] - self.S[k])
        q = t / self.W + 0.5
        g = f[..., None]
        a, b = self.A[k] * (1 - g) + self.A[k + 1] * g, self.B[k] * (1 - g) + self.B[k + 1] * g
        n = self.Z.shape[1]
        x = np.clip(q, 0, 1) * (n - 1)
        j = np.clip(np.floor(x).astype(int), 0, max(n - 2, 0))
        j1, y = np.minimum(j + 1, n - 1), x - j
        z = ((self.Z[k, j] * (1 - y) + self.Z[k, j1] * y) * (1 - f) + (self.Z[k + 1, j] * (1 - y) + self.Z[k + 1, j1] * y) * f)
        p = a + (b - a) * q[..., None]
        return np.concatenate([p, (z + (self.lift(t) if self.lift else 0) + h)[..., None]], axis=-1)


class Sheet:
    """Any other surface, from a function at(s, t, h)."""

    def __init__(self, at):
        self.at = at


class Flip:
    """A Strip with its two directions changed over, for stones laid in rows across a street."""

    def __init__(self, strip):
        self.at = lambda s, t, h: strip.at(t, s, h)


# ── laying out ──

def courses(rnd, s0, s1, z0, z1, course, longs=(1.1, 2.4), breaks=(), blocked=None, kind="coursed", joint=0.014):
    """Quads (N, 4, 2) of stones laid in courses over [s0, s1] x [z0, z1]. ``breaks`` are heights a
    course must end at. ``blocked(t0, t1)`` names what to lay round, [(from, to) at t0, (from, to) at t1]."""
    marks = [z0] + sorted(b for b in breaks if z0 + 0.06 < b < z1 - 0.06) + [z1]
    levels = [z0]
    for a, b in zip(marks, marks[1:]):
        n = max(1, int(round((b - a) / course)))
        w = [rnd.uniform(0.8, 1.2) for _ in range(n)]
        for x in w:
            levels.append(levels[-1] + (b - a) * x / sum(w))
        levels[-1] = b
    wave = lambda s, k: 0.0 if kind != "rubble" or k in (0, len(levels) - 1) else \
        course * 0.3 * math.sin(s * 2.1 / course * 0.45 + 1.7 * k) * math.sin(s * 0.9 / course * 0.45 + 0.6 * k)
    out, j = [], joint / 2

    def put(a0, a1, b1, b0, lo, hi, kl, kh):
        q = [(a0 + j, lo + wave(a0, kl) + j), (a1 - j, lo + wave(a1, kl) + j), (b1 - j, hi + wave(b1, kh) - j), (b0 + j, hi + wave(b0, kh) - j)]
        if (a1 - a0 + b1 - b0) / 2 > 4 * j + 0.03 and min(q[3][1] - q[0][1], q[2][1] - q[1][1]) > 0.02 and a1 - a0 > 2 * j and b1 - b0 > -1e-9:
            if b1 - b0 <= 2 * j:                                # a stone that runs out to a point
                m = (b0 + b1) / 2
                q[2], q[3] = (m + 0.004, q[2][1]), (m - 0.004, q[3][1])
            out.append(q)

    for k, (lo, hi) in enumerate(zip(levels, levels[1:])):
        cuts = sorted(blocked(lo, hi)) if blocked else []
        edges = [(s0, s0)] + [e for (a, b) in cuts for e in ((a[0], b[0]), (a[1], b[1]))] + [(s1, s1)]
        for i in range(0, len(edges), 2):
            (a0, b0), (a1, b1) = edges[i], edges[i + 1]
            c0, c1 = max(a0, b0), min(a1, b1)
            if max(a1 - a0, b1 - b0) < 0.03:
                continue
            at, x = [], c0 + course * rnd.uniform(0.5, longs[1])
            while x < c1 - course * 0.45:
                at.append(x)
                x += course * rnd.uniform(*longs)
            lean = [rnd.uniform(-0.14, 0.14) * course if kind == "rubble" else 0.0 for _ in at]
            lows, highs = [a0] + [x + y for x, y in zip(at, lean)] + [a1], [b0] + [x - y for x, y in zip(at, lean)] + [b1]
            for n in range(len(lows) - 1):
                p = (lows[n], lows[n + 1], highs[n + 1], highs[n])
                if kind == "rubble" and rnd.random() < 0.28 and hi - lo > 0.16:       # two small stones, one on the other
                    f = rnd.uniform(0.4, 0.6)
                    m, e0, e1 = lo + (hi - lo) * f, p[0] + (p[3] - p[0]) * f, p[1] + (p[2] - p[1]) * f
                    mid = len(levels) - 1                       # a level that does not wave
                    put(p[0], p[1], e1, e0, lo, m, k, mid)
                    put(e0, e1, p[2], p[3], m, hi, mid, k + 1)
                else:
                    put(*p, lo, hi, k, k + 1)
    return np.array(out, float).reshape(-1, 4, 2)


class Work:
    """Everything being laid: plain faces at once, stones when their distance and the budget are known."""

    def __init__(self, job_dir, spec, **params):
        bad = sorted(set(params) - set(DEFAULTS))
        if bad:
            raise ValueError("no parameter %s (known: %s)" % (", ".join(bad), ", ".join(DEFAULTS)))
        self.p = dict(DEFAULTS, **params)
        T = spec["terrain"]
        self.T = T
        self.H = np.fromfile(os.path.join(job_dir, T["heights"]), "<f4").reshape(T["nu"], T["nv"])
        finder = type("Path", (), {"p": {"finest_m": 0.25}})()
        self.eyes = np.array(GR.Ground._path(finder, spec), float).reshape(-1, 3)
        if not len(self.eyes):
            raise ValueError("stonework needs a perspective camera: the job has none")
        self.parts, self.n = [], 0

    def rnd(self, *what):
        """A random stream of its own for each thing, so adding one leaves the others alone."""
        h = hashlib.sha256(repr((self.p["seed"],) + what).encode()).digest()
        return random.Random(int.from_bytes(h[:8], "little"))

    def ground(self, e, n):
        T, (ue, un), (ve, vn) = self.T, self.T["u_axis_en"], self.T["v_axis_en"]
        det = ue * vn - un * ve
        i = np.clip(((e * vn - n * ve) / det - T["u0"]) / T["step"], 0, T["nu"] - 1.001)
        j = np.clip(((n * ue - e * un) / det - T["v0"]) / T["step"], 0, T["nv"] - 1.001)
        a, b = i.astype(int), j.astype(int)
        f, g, H = i - a, j - b, self.H
        return (H[a, b] * (1 - f) + H[a + 1, b] * f) * (1 - g) + (H[a, b + 1] * (1 - f) + H[a + 1, b + 1] * f) * g

    def distance(self, P):
        P, best = np.asarray(P, float).reshape(-1, 3), None
        for k in range(0, len(self.eyes), 64):
            d = np.sqrt(((P[:, None] - self.eyes[None, k:k + 64]) ** 2).sum(-1)).min(1)
            best = d if best is None else np.minimum(best, d)
        return best

    def part(self, name, materials, props=None):
        self.parts.append({"name": name, "materials": materials, "props": props or {}, "plain": [], "stones": []})
        return self

    def face(self, pts, slot=0, tone=0.55):
        """One flat polygon with its own corners, so it shades flat."""
        self.parts[-1]["plain"].append((np.asarray(pts, float), slot, tone))

    def box(self, frame, x, y, z, slot=0, tone=0.55):
        """A closed box in a local frame: at = frame(x, y, z)."""
        c = [[frame(a, b, h) for a, b in ((x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1]))] for h in z]
        self.face(c[0][::-1], slot, tone)
        self.face(c[1], slot, tone)
        for i in range(4):
            k = (i + 1) % 4
            self.face([c[0][i], c[0][k], c[1][k], c[1][i]], slot, tone)

    def stones(self, surf, quads, depth, slot=0, rough=0.35, bevel=0.016, vary=0.22, sink=0.01, closed=False, damp=None, tilt=0.3):
        """Stones on ``surf``, each a quad of (s, t). ``depth`` is how far it stands out; ``rough`` and
        ``tilt`` are shares of that; ``damp`` darkens what is near the ground."""
        if not len(quads):
            return
        mid = surf.at(quads[..., 0].mean(1), quads[..., 1].mean(1), np.zeros(len(quads)))
        d = self.distance(mid)
        keep = d <= self.p["reach_m"]
        if damp is not None:
            keep &= mid[:, 2] > self.ground(mid[:, 0], mid[:, 1]) - 0.5
        if keep.any():
            self.parts[-1]["stones"].append(dict(surf=surf, q=quads[keep], d=d[keep], first=self.n, which=np.nonzero(keep)[0], depth=depth, slot=slot,
                                                 rough=rough, bevel=bevel, vary=vary, sink=sink, closed=closed, damp=damp, tilt=tilt))
        self.n += len(quads)

    # ── making the mesh ──
    def _cells(self, b, scale):
        q = b["q"]
        wide = np.maximum(np.hypot(*(q[:, 1] - q[:, 0]).T), np.hypot(*(q[:, 2] - q[:, 3]).T))
        tall = np.maximum(np.hypot(*(q[:, 3] - q[:, 0]).T), np.hypot(*(q[:, 2] - q[:, 1]).T))
        res = np.maximum(self.p["finest_m"], b["d"] * self.p["ratio"]) * scale
        n = lambda size: np.clip(np.round(size / res), 1, 22).astype(int)
        return wide, tall, n(wide), n(tall)

    def count(self, scale):
        total = sum(len(p["plain"]) + len(p.get("sheet", "  ")[1]) for p in self.parts)
        for p in self.parts:
            for b in p["stones"]:
                _, _, na, nb = self._cells(b, scale)
                total += int(((na + 4) * (nb + 4) - 4 + (1 if b["closed"] else 0)).sum())
        return total

    def _batch(self, b, scale):
        """(verts, loops, sizes, tones) of one lot of stones."""
        wide, tall, NA, NB = self._cells(b, scale)
        surf, seed, got, base = b["surf"], self.p["seed"], [], 0
        e = 1e-3
        s, t = b["q"][:1, :, 0].mean(1), b["q"][:1, :, 1].mean(1)
        o = surf.at(s, t, np.zeros(1))[0]
        ds, dt, dh = (surf.at(s + x, t + y, np.zeros(1) + z)[0] - o for x, y, z in ((e, 0, 0), (0, e, 0), (0, 0, e)))
        flip = np.dot(np.cross(ds, dt), dh) < 0
        for key in sorted(set(zip(NA.tolist(), NB.tolist()))):
            k = np.nonzero((NA == key[0]) & (NB == key[1]))[0]
            na, nb, N = key[0], key[1], len(k)
            ident = (b["first"] + b["which"][k]).astype(np.int64)
            hash_ = lambda c: GR.lattice(ident, np.full(N, c), seed)

            def lines(n, size):                                  # the ring that goes down into the joint, the edge, the face
                w = np.minimum(0.3, b["bevel"] / np.maximum(size, 1e-6))[:, None]
                inner = w + (1 - 2 * w) * np.linspace(0, 1, n + 1)[None]
                z, one = np.zeros((N, 2)), np.ones((N, 2))
                return np.concatenate([z, inner, one], axis=1)
            A, B = lines(na, wide[k])[:, :, None], lines(nb, tall[k])[:, None, :]
            q = b["q"][k][:, None, None]
            p = (q[..., 0, :] * ((1 - A) * (1 - B))[..., None] + q[..., 1, :] * (A * (1 - B))[..., None]
                 + q[..., 2, :] * (A * B)[..., None] + q[..., 3, :] * ((1 - A) * B)[..., None])
            s, t = p[..., 0], p[..., 1]
            dep = b["depth"] * (0.72 + 0.5 * hash_(1))
            off = (ident % 977 * 7.3)[:, None, None]
            lump = (0.6 * GR.noise(s + off, t, 0.21, seed) + 0.3 * GR.noise(s + off, t, 0.08, seed + 1) + 0.16 * GR.noise(s + off, t, 0.03, seed + 2))
            lean = b["tilt"] * dep[:, None, None] * ((hash_(2)[:, None, None] - 0.5) * (A - 0.5) * 2 + (hash_(3)[:, None, None] - 0.5) * (B - 0.5) * 2)
            h = dep[:, None, None] * (1 + b["rough"] * lump) + lean
            rim = np.zeros((na + 5, nb + 5))
            rim[1, :] = rim[-2, :] = 1
            rim[:, 1] += 1
            rim[:, -2] += 1
            low = np.minimum(b["bevel"], 0.6 * dep)[:, None, None]
            h = h - low * np.minimum(rim, 1.6)[None]
            ring = np.zeros((na + 5, nb + 5), bool)
            ring[[0, -1], :] = ring[:, [0, -1]] = True
            h = np.where(ring[None], -b["sink"], np.maximum(h, 0.002))
            ragged = 0.35 * b["bevel"]
            s = s + ragged * GR.noise(s + off, t, 0.07, seed + 3)
            t = t + ragged * GR.noise(s + off, t, 0.07, seed + 4)
            V = surf.at(s, t, h)
            tone = (1 + b["vary"] * (2 * hash_(4) - 1))[:, None, None] * (1 - 0.1 * np.clip(-lump, 0, 1))
            tone = np.where(ring[None], tone * 0.6, tone)
            if b["damp"] is not None:
                up = V[..., 2] - self.ground(V[..., 0], V[..., 1])
                tone = tone * (1 - 0.32 * np.exp(-np.maximum(up, 0) / b["damp"]))
            id_ = np.arange((na + 5) * (nb + 5)).reshape(na + 5, nb + 5)
            Q = np.stack([id_[:-1, :-1], id_[1:, :-1], id_[1:, 1:], id_[:-1, 1:]], -1)
            inside = np.ones(Q.shape[:2], bool)
            inside[[0, 0, -1, -1], [0, -1, 0, -1]] = False       # a ring has no corner of its own
            Q = Q[inside]
            if flip:
                Q = Q[:, ::-1]
            per, sizes = Q.ravel(), [4] * len(Q)
            if b["closed"]:
                under = np.concatenate([id_[1:-1, 0], id_[-1, 1:-1], id_[1:-1, -1][::-1], id_[0, 1:-1][::-1]])
                per, sizes = np.concatenate([per, under if flip else under[::-1]]), sizes + [len(under)]
            loops = (per[None] + (np.arange(N) * id_.size)[:, None] + base).ravel()
            got.append((V.reshape(-1, 3), loops, np.tile(np.array(sizes, np.uint8), N), tone.ravel()))
            base += N * id_.size
        return [np.concatenate(x) for x in zip(*got)]

    def write(self, job_dir):
        scale = 1.0
        while self.count(scale) > self.p["max_faces"]:
            if scale > 30:
                raise ValueError("the stonework is over max_faces (%d) even at its plainest: lower reach_m" % self.p["max_faces"])
            scale *= 1.3
        out = {k: [] for k in ("verts", "loops", "sizes", "slots", "tones")}
        at, parts = {"verts": 0, "loops": 0, "faces": 0}, []
        for p in self.parts:
            lots, base = [], 0
            if p["plain"]:
                n = np.array([len(f[0]) for f in p["plain"]], np.uint8)
                V = np.concatenate([f[0] for f in p["plain"]])
                lots.append((V, np.arange(len(V)), n, np.array([f[1] for f in p["plain"]], np.uint8), np.repeat([f[2] for f in p["plain"]], n)))
            if p.get("sheet"):
                V, Q, C = p["sheet"]
                lots.append((V, Q.ravel(), np.full(len(Q), 4, np.uint8), np.zeros(len(Q), np.uint8), C))
            for b in p["stones"]:
                V, L, S, C = self._batch(b, scale)
                lots.append((V, L, S, np.full(len(S), b["slot"], np.uint8), C))
            if not lots:
                continue
            here = {k: at[k] for k in at}
            for V, L, S, M, C in lots:
                for k, a in (("verts", V.astype("<f4")), ("loops", (L + base).astype("<i4")), ("sizes", S), ("slots", M),
                             ("tones", np.clip(np.round(C * 128), 0, 255).astype(np.uint8))):
                    out[k].append(a)
                base += len(V)
                at["verts"] += len(V)
                at["loops"] += len(L)
                at["faces"] += len(S)
            parts.append({"name": p["name"], "materials": p["materials"], "props": dict(p["props"], generated=True),
                          "stones": int(sum(len(b["q"]) for b in p["stones"])), **{k: [here[k], at[k] - here[k]] for k in at}})
        block = {"parts": parts, "counts": at, "params": self.p, "version": MASONRY_VERSION, "sha256": {},
                 "source": "GENERATED: site_masonry.lay, seed %d; no stone was surveyed" % self.p["seed"]}
        if scale > 1:
            block["coarsened"] = round(scale, 3)
        for k, a in out.items():
            a = np.concatenate(a) if a else np.zeros(0, np.uint8)
            block[k] = "stonework_%s.%s" % (k, {"verts": "f32", "loops": "i32"}.get(k, "u8"))
            a.tofile(os.path.join(job_dir, block[k]))
            block["sha256"][k] = hashlib.sha256(a.tobytes()).hexdigest()
        return block


# ── what is built ──

def local_frame(at, axis, base):
    """(frame(x, y, z), x direction, y direction): x along ``axis``, y to its left, z up from ``base``."""
    L = math.hypot(*axis)
    ax, ay = axis[0] / L, axis[1] / L
    return (lambda x, y, z: (at[0] + ax * x - ay * y, at[1] + ay * x + ax * y, base + z)), (ax, ay), (-ay, ax)


def skin_box(w, rnd, frame, x, y, z, cfg, cap=0.0):
    """A box with stones on its four sides, and a slab on top ``cap`` metres thick."""
    w.box(frame, x, y, z)
    dep, o = cfg["depth_m"], lambda *p: np.array(frame(*p)[:2])
    for a, b, more in (((x[0], y[0]), (x[1], y[0]), dep), ((x[1], y[0]), (x[1], y[1]), 0), ((x[1], y[1]), (x[0], y[1]), dep), ((x[0], y[1]), (x[0], y[0]), 0)):
        p, q = o(*a, 0), o(*b, 0)
        t = (q - p) / np.hypot(*(q - p))
        f = Face([p, q], [(t[1], -t[0])] * 2)
        w.stones(f, courses(rnd, -more, f.L + more, frame(0, 0, z[0])[2], frame(0, 0, z[1])[2], min(cfg["course_m"], 0.3), kind=cfg["kind"]), dep)
    if cap:
        over = dep + 0.05
        slab = [[(x[0] - over, y[0] - over), (x[1] + over, y[0] - over), (x[1] + over, y[1] + over), (x[0] - over, y[1] + over)]]
        w.stones(Sheet(lambda s, t, h: np.stack(np.broadcast_arrays(*frame(s, t, z[1] + h)), -1)), np.array(slab, float), cap, closed=True, sink=0.0, rough=0.1, tilt=0.1)


def crenellate(w, rnd, face, z_at, cfg, c, s0=0.0, s1=None):
    """A parapet and merlons along a face, their outer side flush with it."""
    s1 = face.L if s1 is None else s1
    n = max(1, int(round((s1 - s0) / (c["merlon_m"] + c["gap_m"]))))
    pitch = (s1 - s0) / n
    solid = pitch * c["merlon_m"] / (c["merlon_m"] + c["gap_m"])
    for i in range(n):
        m = s0 + (i + 0.5) * pitch
        p, o = face.plan(np.array([m]))[0], face.out(np.array([m]))[0]
        frame, _, _ = local_frame(p, (-o[1], o[0]), z_at(m))    # y runs inward from the face
        lay = dict(cfg, depth_m=min(cfg["depth_m"], 0.04))
        skin_box(w, rnd, frame, (-pitch / 2, pitch / 2), (0.0, c["thick_m"]), (-0.05, c["parapet_m"]), lay)
        skin_box(w, rnd, frame, (-solid / 2, solid / 2), (0.0, c["thick_m"]), (c["parapet_m"], c["parapet_m"] + c["height_m"]), lay, cap=0.1)


def _runs(P, closed, turn=25.0):
    """Split a polyline where it turns sharply: a course ends at a corner."""
    cut = [0]
    for i in range(1, len(P) - 1):
        a, b = P[i] - P[i - 1], P[i + 1] - P[i]
        if abs(math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a @ b))) > turn:
            cut.append(i)
    return [(a, b + 1) for a, b in zip(cut, cut[1:] + [len(P) - 1])]


def lay_wall(w, wall, i):
    name = wall["props"]["name"]
    c = settle(wall["masonry"], WALL, "the masonry of wall %r" % name)
    cren = settle(c["crenels"], CRENELS, "the crenels of wall %r" % name) if c["crenels"] else None
    if set(c["sides"]) - {"left", "right"} or (cren and cren["side"] not in ("left", "right")):
        raise ValueError("wall %r: a side is left or right" % name)
    R = np.array([[float(x) for x in (r[:4] + [max(r[4:-1]), r[-1]])] for r in wall["rows"]])
    w.part(name + " stonework", [wall.get("material", "kelp")], wall["props"])
    for side in ("left", "right"):
        a, b = (R[:, 0:2], R[:, 2:4]) if side == "left" else (R[:, 2:4], R[:, 0:2])
        out = (a - b) / np.maximum(np.hypot(*(a - b).T), 1e-6)[:, None]
        for lo, hi in _runs(a, False):
            face = Face(a[lo:hi], out[lo:hi])
            if face.L < 0.3:
                continue
            top, foot = (lambda s, f=face, z=R[lo:hi, k]: np.interp(s, f.S, z) for k in (4, 5))
            if side in c["sides"]:
                ss = np.linspace(0, face.L, max(2, int(face.L / 2) + 1))    # only the stretch a camera is near
                pts = np.concatenate([np.stack([*face.plan(ss).T, z], -1) for z in (foot(ss), (foot(ss) + top(ss)) / 2, top(ss))])
                near = (w.distance(pts).reshape(3, -1) <= w.p["reach_m"] + 3).any(0)
                if near.any():
                    k = np.nonzero(near)[0]
                    s0, s1 = float(ss[max(k[0] - 1, 0)]), float(ss[min(k[-1] + 1, len(ss) - 1)])
                    gz = w.ground(*face.plan(ss).T)
                    low = max(float(foot(ss).min()), float(gz[near].min()) - 0.6)
                    q = courses(w.rnd("wall", i, side, lo), s0, s1, low, float(top(ss).max()), c["course_m"], kind=c["kind"])
                    lid, sill = np.minimum(top(q[:, 0, 0]), top(q[:, 1, 0])), np.maximum(foot(q[:, 0, 0]), foot(q[:, 1, 0]))
                    q[..., 1] = np.minimum(np.maximum(q[..., 1], sill[:, None]), lid[:, None])
                    q = q[np.minimum(q[:, 3, 1] - q[:, 0, 1], q[:, 2, 1] - q[:, 1, 1]) > 0.05]
                    w.stones(face, q, c["depth_m"], damp=0.9, rough=0.35 if c["kind"] == "coursed" else 0.6, bevel=0.016 if c["kind"] == "coursed" else 0.028)
                    for u, v in zip(ss[:-1], ss[1:]):            # the joints: the strip's own face is too clean to be mortar
                        if s0 <= u and v <= s1:
                            e = np.array([u, v, v, u])
                            f = face.at(e, np.array([max(foot(u), low), max(foot(v), low), top(v), top(u)]), np.full(4, 0.004))
                            w.face(f if np.cross(np.append(face.plan(v) - face.plan(u), 0), (0, 0, 1))[:2] @ face.out(u) > 0 else f[::-1])
            if cren and cren["side"] == side:
                crenellate(w, w.rnd("crenels", i, side, lo), face, lambda s: float(top(s)), c, cren)
    if c["coping"]:
        strip, rnd = Strip([list(r[:4]) + [r[4], r[5]] for r in R]), w.rnd("coping", i)
        over = strip.W / 2 + c["depth_m"] + 0.04
        edge = over if not cren else strip.W / 2 - cren["thick_m"]
        lo, hi = (-over, over) if not cren else ((-edge, over) if cren["side"] == "left" else (-over, edge))
        rows = max(1, int(round((hi - lo) / 0.9)))
        q, s = [], 0.0
        while s < strip.L - 0.2:
            e = min(strip.L, s + rnd.uniform(0.6, 1.1))
            for k in range(rows):
                t0, t1 = lo + (hi - lo) * k / rows, lo + (hi - lo) * (k + 1) / rows
                q.append([(s + .006, t0 + .005), (e - .006, t0 + .005), (e - .006, t1 - .005), (s + .006, t1 - .005)])
            s = e
        w.stones(strip, np.array(q, float), 0.11, closed=True, sink=0.0, rough=0.12, tilt=0.08)


def lay_gate(w, g, i):
    g = settle(g, GATE, "gate %d" % i)
    ow, oh, W, D, H, dep = g["opening_w"], g["opening_h"], g["w"], g["d"], g["h"], g["depth_m"]
    if ow >= W - 0.8 or oh >= H - 0.6:
        raise ValueError("gate %r: an opening %.1f x %.1f m does not fit in %.1f x %.1f m" % (g["name"], ow, oh, W, H))
    frame, ex, ey = local_frame(g["at"], g["axis"], g["base"])
    F = -g["foot_m"]                                            # the solid goes down past its base, for ground that falls away
    arch, a = g["head"] == "arch", ow / 2
    rise = (min(a, oh - 1.0) if g["rise_m"] is None else g["rise_m"]) if arch else 0.0
    if arch and not 0.05 < rise <= min(a + 1e-9, oh - 0.5):
        raise ValueError("gate %r: an arch rising %.2f m does not fit its opening" % (g["name"], rise))
    spring = oh - rise
    R = (a * a + rise * rise) / (2 * rise) if arch else 0.0
    zc, half = oh - R, (math.asin(min(1.0, a / R)) if arch else 0.0)
    under = lambda x: zc + math.sqrt(max(R * R - x * x, 0.0)) if arch else oh
    ring = min(0.55, H - oh - 0.1)
    w.part(g["name"], [g["material"], g["leaf_material"], g["iron_material"]], dict(g["props"] or {}, name=g["name"]))
    xs = [a * math.sin(half * (2 * k / 16 - 1)) / math.sin(half) for k in range(17)] if arch else [-a, a]
    xs[0], xs[-1] = -a, a
    top = [(x, H) for x in xs]
    outline = [(-W / 2, F), (-a, F), (-a, spring)] + [(-a, H), (-W / 2, H)]
    panels = [outline, [(a, F), (W / 2, F), (W / 2, H), (a, H), (a, spring)]]
    panels += [[(p, under(p) if 0 < k else spring), (q, under(q) if k < len(xs) - 2 else spring), (q, H), (p, H)] for k, (p, q) in enumerate(zip(xs, xs[1:]))]
    for poly in panels:                                         # the solid behind the stones
        w.face([frame(x, -D / 2, z) for x, z in poly])
        w.face([frame(x, D / 2, z) for x, z in poly][::-1])
    for p, q in zip(top, top[1:]):
        w.face([frame(p[0], -D / 2, H), frame(q[0], -D / 2, H), frame(q[0], D / 2, H), frame(p[0], D / 2, H)], tone=0.8)
    for poly in panels[2:]:
        (p, zp), (q, zq) = poly[:2]
        w.face([frame(p, D / 2, zp), frame(q, D / 2, zq), frame(q, -D / 2, zq), frame(p, -D / 2, zp)])
    for s in (-1, 1):
        for x, (z0, z1), inner in ((s * W / 2, (F, H), False), (s * a, (F, spring), True)):
            f = [frame(x, -D / 2, z0), frame(x, D / 2, z0), frame(x, D / 2, z1), frame(x, -D / 2, z1)]
            w.face(f if (s > 0) != inner else f[::-1])
        x0, x1 = sorted((s * a, s * W / 2))
        w.face([frame(x0, D / 2, F), frame(x1, D / 2, F), frame(x1, -D / 2, F), frame(x0, -D / 2, F)])
        w.face([frame(x0, -D / 2, H), frame(x1, -D / 2, H), frame(x1, D / 2, H), frame(x0, D / 2, H)], tone=0.8)

    b, kind = g["base"], g["kind"]
    lay = dict(damp=0.9, rough=0.35 if kind == "coursed" else 0.6)

    def blocked(t0, t1):
        t0, t1 = t0 - b, t1 - b
        if arch:
            def x(z):
                return a if z < spring + 1e-6 else math.sqrt(max((R + ring) ** 2 - (z - zc) ** 2, 0.0))
            lo = x(t0) if t0 < spring - 1e-6 else max(x(t0), math.sqrt(max((R + ring) ** 2 - (t0 - zc) ** 2, 0.0)))
            hi = x(t1) if t1 > spring + 1e-6 else a
            return [((-lo, lo), (-hi, hi))] if lo > 0 else []
        e = a if t1 <= oh + 1e-6 else a + 0.45 if t1 <= oh + 0.6 + 1e-6 else 0
        return [((-e, e), (-e, e))] if e else []
    breaks = [b + spring, b + oh + ring] if arch else [b + oh, b + oh + 0.6]
    for s, which in ((-1, "front"), (1, "back")):
        p, q = np.array(frame(0, s * D / 2, 0)[:2]), np.array(ex)
        face = Face([p, p + q], [np.array(ey) * s] * 2)
        rnd = w.rnd("gate", i, which)
        w.stones(face, courses(rnd, -W / 2 - dep, W / 2 + dep, b + F, b + H, g["course_m"], breaks=breaks, blocked=blocked, kind=kind), dep, **lay)
        if arch:                                                # the voussoirs, wedges pointing at the arch's centre
            n = max(5, int(round(2 * half * R / 0.42)) | 1)
            an = [half * (2 * k / n - 1) for k in range(n + 1)]
            g0 = 0.007 / R
            quads = [[((R + o) * math.sin(t), b + zc + (R + o) * math.cos(t)) for o, t in ((0, u + g0), (0, v - g0), (ring - .01, v - g0), (ring - .01, u + g0))] for u, v in zip(an, an[1:])]
            w.stones(face, np.array(quads), dep * 1.5, rough=0.2, tilt=0.1)
        else:
            w.stones(face, np.array([[(-a - .44, b + oh + .005), (a + .44, b + oh + .005), (a + .44, b + oh + .59), (-a - .44, b + oh + .59)]]), dep * 1.6, rough=0.2, tilt=0.0)
        if g["crenels"]:
            crenellate(w, w.rnd("gate crenels", i, which), Face([p - q * W / 2, p + q * W / 2], [np.array(ey) * s] * 2), lambda _: b + H, g, dict(CRENELS))
    for s in (-1, 1):
        for x, inner in ((s * W / 2, False), (s * a, True)):
            p, q = (np.array(frame(x, y, 0)[:2]) for y in (-D / 2, D / 2))
            more = dep if inner else 0.0
            face = Face([p, q], [np.array(ex) * (-s if inner else s)] * 2)
            w.stones(face, courses(w.rnd("gate side", i, s, inner), -more, D + more, b + F, b + (spring if inner else H), g["course_m"], kind=kind), dep * (0.6 if inner else 1.0), **lay)
    if arch:                                                    # the vault
        n = max(5, int(round(2 * half * R / 0.42)) | 1)
        vault = Sheet(lambda s, t, h: np.stack(np.broadcast_arrays(*frame((R - h) * np.sin(s / R), t, zc + (R - h) * np.cos(s / R))), -1))
        w.stones(vault, courses(w.rnd("vault", i), -D / 2 - dep, D / 2 + dep, -half * R, half * R, 2 * half * R / n, longs=(1.2, 2.2))[:, [0, 3, 2, 1], ::-1], dep * 0.6, rough=0.2)
    else:
        ceiling = Sheet(lambda s, t, h: np.stack(np.broadcast_arrays(*frame(t, s, oh - h)), -1))
        w.stones(ceiling, courses(w.rnd("ceiling", i), -D / 2 - dep, D / 2 + dep, -a, a, ow, longs=(0.16, 0.26))[:, [0, 3, 2, 1]][:, [0, 3, 2, 1]], dep * 0.6, rough=0.2)
    if g["leaves"]:
        tall, wide, thick, turn = spring - 0.05, a - 0.1, 0.07, math.radians(g["open_deg"])
        rnd, n = w.rnd("leaves", i), max(3, int(round(a / 0.24)))
        for s in (-1, 1):
            hx, hy = s * (a - 0.08), -D / 2 + min(0.9, D / 3)
            c, sn = math.cos(turn), math.sin(turn)
            leaf = lambda x, y, z: frame(hx + -s * (x * c) - s * y * sn, hy + x * sn - y * c, z)     # x from the hinge, y outward
            put = leaf if s > 0 else (lambda x, y, z: leaf(x, y, z))
            for k in range(n):
                x0, x1 = wide * k / n + 0.004, wide * (k + 1) / n - 0.004
                _turned_box(w, put, (x0, x1), (0, thick), (0.04 + rnd.uniform(0, 0.02), tall - rnd.uniform(0, 0.02)), 1, rnd.uniform(0.75, 1.05))
            for z in (0.16, 0.5, 0.84):
                _turned_box(w, put, (0.0, wide * 0.94), (thick, thick + 0.018), (tall * z, tall * z + 0.09), 2, 0.9)
                _turned_box(w, put, (0.02, wide - 0.02), (-0.06, 0), (tall * z - 0.06, tall * z + 0.12), 1, 0.8)


def _turned_box(w, frame, x, y, z, slot, tone):
    """A box in a frame that may be mirrored: its faces are turned outward either way."""
    o = np.array(frame(0, 0, 0))
    m = [np.array(frame(*p)) - o for p in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    w.box(frame, x, y if np.dot(np.cross(m[0], m[1]), m[2]) > 0 else y[::-1], z, slot, tone)


def lay_tower(w, t, i):
    t = settle(t, TOWER, "tower %d" % i)
    frame, ex, ey = local_frame(t["at"], t["axis"], t["base"])
    b, H, dep, round_ = t["base"], t["h"], t["depth_m"], t["shape"] == "round"
    centre = np.array(t["at"], float)
    if round_:
        n = 64
        out = np.array([(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)])
        pts = centre + out * t["r"]
    else:
        x, y = t["w"] / 2, t["d"] / 2
        pts = np.array([frame(*p, 0)[:2] for p in ((-x, -y), (x, -y), (x, y), (-x, y))])
        out = np.array([(-ey[0], -ey[1]), ex, ey, (-ex[0], -ex[1])], float)
    face = Face(pts, out, closed=True, sharp=not round_)
    sides = [(0.0, face.L)] if round_ else list(zip(face.S[:-1], face.S[1:]))
    w.part(t["name"], [t["material"], t["roof_material"]], dict(t["props"] or {}, name=t["name"]))
    loops = [settle(o, LOOP, "a loop of tower %r" % t["name"]) for o in t["loops"] or []]
    ring = face.plan(np.linspace(0, face.L, 721)[:-1]) - centre
    spots = []
    for o in loops:                                             # where the loop's bearing leaves the tower
        want = np.array((math.sin(math.radians(o["az_deg"])), math.cos(math.radians(o["az_deg"]))))
        s = float(np.argmax((ring * want).sum(1) / np.hypot(*ring.T)) * face.L / 720)
        s = min(max(s, o["w"]), face.L - o["w"])
        if not 0 < o["z"] < o["z"] + o["h"] < H:
            raise ValueError("tower %r: a loop at %.1f m does not fit in %.1f m" % (t["name"], o["z"], H))
        spots.append((s - o["w"] / 2, s + o["w"] / 2, b + o["z"], b + o["z"] + o["h"]))
    S = sorted({round(float(x), 6) for x in list(face.S) + [v for p in spots for v in p[:2]]})
    Z = sorted({b, b + H} | {v for p in spots for v in p[2:]})
    P = lambda s, z, h=0.0: face.at(np.array(s), np.array(z), np.array(h))
    hole = lambda s0, s1, z0, z1: any(p[0] - 1e-5 <= s0 and s1 <= p[1] + 1e-5 and p[2] - 1e-5 <= z0 and z1 <= p[3] + 1e-5 for p in spots)
    for s0, s1 in zip(S, S[1:]):
        e = 1e-7 if not round_ else 0.0                         # a side's own normal, at its corners
        for z0, z1 in zip(Z, Z[1:]):
            if not hole(s0, s1, z0, z1):
                w.face([P(s0 + e, z0), P(s1 - e, z0), P(s1 - e, z1), P(s0 + e, z1)])
    for s0, s1, z0, z1 in spots:
        deep = -0.7
        # the reveal follows the grid's own cuts, so that it meets the wall edge for edge
        ss, zs = [x for x in S if s0 - 1e-5 <= x <= s1 + 1e-5], [x for x in Z if z0 - 1e-5 <= x <= z1 + 1e-5]
        rim = [(x, z0) for x in ss[:-1]] + [(s1, z) for z in zs[:-1]] + [(x, z1) for x in ss[:0:-1]] + [(s0, z) for z in zs[:0:-1]]
        w.face([P(*p, deep) for p in rim], tone=0.05)
        for p, q in zip(rim, rim[1:] + rim[:1]):
            w.face([P(*p), P(*q), P(*q, deep), P(*p, deep)], tone=0.3)
    lid = [P(s, b + H) for s in S[:-1]]
    w.face(lid, tone=0.8)
    w.face([P(s, b) for s in S[:-1]][::-1])
    strings = [b + H - 0.25] if t["strings"] is None else [b + z for z in t["strings"]]

    def blocked(t0, t1):
        return [((p[0], p[1]), (p[0], p[1])) for p in spots if p[2] < t1 - 1e-6 and p[3] > t0 + 1e-6]
    breaks = [z for p in spots for z in p[2:]]
    for k, (s0, s1) in enumerate(sides):
        cut = (lambda u, v, lo=s0, hi=s1: [q for q in blocked(u, v) if lo <= q[0][0] < hi])
        flat = face if round_ else Face([pts[k], pts[(k + 1) % 4]], [out[k]] * 2)
        o = 0.0 if round_ else s0
        more = 0.0 if round_ or k % 2 else dep
        q = courses(w.rnd("tower", i, k), s0 - more, s1 + more, b, b + H, t["course_m"], breaks=breaks, blocked=cut, kind=t["kind"])
        q[..., 0] -= o
        w.stones(flat, q, dep, damp=0.9, rough=0.35 if t["kind"] == "coursed" else 0.6)
        for z in strings:
            n = max(1, int(round((s1 - s0) / 0.75)))
            e = [s0 - o + (s1 - s0) * j / n for j in range(n + 1)]
            e[0], e[-1] = e[0] - more * 3, e[-1] + more * 3
            w.stones(flat, np.array([[(u + .005, z), (v - .005, z), (v - .005, z + .2), (u + .005, z + .2)] for u, v in zip(e, e[1:])]), dep + 0.09, rough=0.1, tilt=0.05)
    if t["top"] == "crenels":
        for k, (s0, s1) in enumerate(sides):
            crenellate(w, w.rnd("tower crenels", i, k), face, lambda _: b + H, t, dict(CRENELS), s0, s1)
    elif t["top"] == "cone":
        size = t["r"] if round_ else min(t["w"], t["d"]) / 2
        rh, eave = t["roof_h"] or 1.5 * size, 0.35 + dep
        grow = 1 + eave / size
        slope, z0 = math.hypot(size * grow, rh), b + H - 0.02
        up = np.array([0, 0, 1.0])

        def roof(s, v, h):
            f = (v / slope)[..., None] if isinstance(v, np.ndarray) else v / slope
            p, o = face.plan(s), face.out(s)
            xy = centre + (p - centre) * grow * (1 - f)
            n = np.concatenate([o * rh / slope, np.broadcast_to(size * grow / slope, o.shape[:-1])[..., None]], -1)
            return np.concatenate([xy, np.broadcast_to(z0 + rh * f, xy.shape[:-1] + (1,))], -1) + n * np.asarray(h)[..., None]
        eaves = [centre + (face.plan(np.array(s)) - centre) * grow for s in (face.S[:-1])]
        tip = np.append(centre, z0 + rh)
        for p, q in zip(eaves, eaves[1:] + eaves[:1]):
            w.face([np.append(p, z0), np.append(q, z0), tip], slot=1)
        w.face([np.append(p, z0) for p in eaves][::-1], slot=1)
        rows, rnd, quads = max(3, int(slope / 0.24)), w.rnd("roof", i), []
        for k in range(rows):
            v0, v1 = slope * 0.985 * k / rows, slope * 0.985 * min(rows, k + 1.25) / rows
            for s0, s1 in sides:
                n = max(1, int(round((s1 - s0) * grow * (1 - v0 / slope) / 0.2)))
                j = 0.5 * (k % 2) if round_ else 0.0
                for m in range(n):
                    gap = 0.006 / max(1 - v0 / slope, 0.05)
                    a, c = s0 + (s1 - s0) * (m + j) / n + gap, s0 + (s1 - s0) * (m + j + 1) / n - gap
                    if c > a:
                        drop = rnd.uniform(-0.02, 0.01)
                        quads.append([(a, v0 + drop), (c, v0 + drop), (c, v1), (a, v1)])
        w.stones(Sheet(roof), np.array(quads), 0.03, slot=1, rough=0.25, bevel=0.005, vary=0.22, tilt=1.1)


def lay_street(w, line, i):
    name = line["props"]["name"]
    c = settle(line["paving"], PAVING, "the paving of line %r" % name, kinds=tuple(PAVING_KINDS))
    size, rnd = c["size_m"] or PAVING_KINDS[c["kind"]], w.rnd("street", i)
    flat = Strip(line["rows"])
    W = flat.W
    kerb = 0.22 if c["kerb"] else 0.0
    inner = W / 2 - kerb
    if inner < 0.5:
        raise ValueError("line %r is too narrow to pave (%.1f m)" % (name, W))
    if c["drain"] and c["kind"] == "earth" and c["drain"] == "sides" and not c["kerb"]:
        raise ValueError("line %r: a drain at the sides needs a kerb" % name)
    dw, sunk = 0.36, 0.055
    drains = {"centre": [(-dw / 2, dw / 2)], "sides": [(-inner, -inner + dw), (inner - dw, inner)], None: []}[c["drain"]]
    fall = 0.018 * inner

    def lift(t):                                                # cambered to shed water toward the drain
        x = np.clip(np.abs(t) / inner, 0, 1)
        z = 0.012 + sunk + fall * (x if c["drain"] == "centre" else 1 - x)
        for a, b in drains:
            z = np.where((t > a - 1e-6) & (t < b + 1e-6), 0.012, z)
        return z
    st = Strip(line["rows"], lift)
    ss = np.linspace(0, st.L, max(2, int(st.L / 2) + 1))
    d = w.distance(st.at(ss, np.zeros_like(ss), np.zeros_like(ss)))
    near = np.nonzero(d <= w.p["reach_m"] + 2)[0]
    mine = c["material"] or line["material"]
    w.part(name + " paving", [mine, c["kerb_material"] or mine], line["props"])
    if not len(near):
        return
    s0, s1 = float(ss[max(near[0] - 1, 0)]), float(ss[min(near[-1] + 1, len(ss) - 1)])
    earth = c["kind"] == "earth"

    # the bed: the whole surface of a street of trodden earth, and the joints of a laid one
    S = [s0]
    while S[-1] < s1 - 1e-6:
        here = float(np.interp(S[-1], ss, d))
        S.append(min(s1, S[-1] + (min(2.0, max(0.05, here * 0.012)) if earth else 1.0)))
    cuts = {-inner, inner} | {x + e for a, b in drains for x in (a, b) for e in (-2e-6, 2e-6)}
    step = 0.07 if earth else 0.6
    T = sorted({x for x in cuts if -inner <= x <= inner} | set(np.linspace(-inner, inner, int(2 * inner / step) + 2).tolist()))
    SS, TT = np.meshgrid(np.array(S), np.array(T), indexing="ij")
    h = np.zeros_like(SS)
    if earth:
        h = 0.016 * GR.noise(SS, TT, 0.9, 11) + 0.007 * GR.noise(SS, TT, 0.25, 12) + 0.003 * GR.noise(SS, TT, 0.09, 13)
        for m in (-0.72, 0.72) if inner > 1.3 else ():           # a cart's two ruts, wandering a little
            at = (0.5 * inner if c["drain"] == "centre" else 0.0) + m + 0.12 * GR.noise(SS, TT * 0, 6.0, 14)
            h = h - 0.03 * np.exp(-((TT - at) / 0.09) ** 2)
        h = np.maximum(h, -0.05) * np.where(lift(TT) < 0.02, 0.15, 1.0)
    V = st.at(SS, TT, h)
    a, b = V.shape[:2]
    id_ = np.arange(a * b).reshape(a, b)
    Q = np.stack([id_[:-1, :-1], id_[1:, :-1], id_[1:, 1:], id_[:-1, 1:]], -1).reshape(-1, 4)
    e = V[1, 0] - V[0, 0], V[0, 1] - V[0, 0]
    if np.cross(*e)[2] < 0:
        Q = Q[:, ::-1]
    tone = (0.92 + 0.1 * GR.noise(SS, TT, 1.3, 15) + 3.0 * h if earth else np.full(h.shape, 0.5)) * np.where(lift(TT) < 0.02, 0.75, 1.0)
    w.parts[-1]["sheet"] = (V.reshape(-1, 3), Q, tone.ravel())

    if not earth:
        edges = sorted({-inner, inner} | {x for q in drains for x in q})
        for a, b in zip(edges, edges[1:]):
            m, drain = (a + b) / 2, lift(np.array((a + b) / 2)) < 0.02
            if b - a < 0.05:
                continue
            k = min(size, b - a) if not drain else 0.3
            longs = (0.85, 1.35) if c["kind"] == "cobble" else (0.9, 1.7)
            q = courses(rnd, a, b, s0, s1, k, longs=longs, joint=0.02 if c["kind"] == "cobble" else 0.012)
            worn = dict(rough=0.25, bevel=0.03, tilt=0.5) if c["kind"] == "cobble" else dict(rough=0.25, bevel=0.01, tilt=0.35)
            w.stones(Flip(st), q, 0.035 if c["kind"] == "cobble" else 0.03, vary=0.24, **(dict(worn, tilt=0.1) if drain else worn))
    if c["kerb"]:
        for side in (-1, 1):
            q, s = [], s0
            while s < s1 - 0.1:
                e = min(s1, s + rnd.uniform(0.6, 1.1))
                t0, t1 = sorted((side * inner, side * W / 2))
                q.append([(s + .006, t0), (e - .006, t0), (e - .006, t1), (s + .006, t1)])
                s = e
            w.stones(flat, np.array(q), 0.17 + fall * (c["drain"] == "centre"), slot=1, rough=0.06, bevel=0.02, tilt=0.06, sink=0.0, closed=True)


def asked(spec):
    """True when a spec asks for stonework."""
    return bool(spec.get("gates") or spec.get("towers") or any(x.get("masonry") for x in spec.get("walls", []))
                or any(x.get("paving") for x in spec.get("lines", [])))


def lay(job_dir, spec, **params):
    """Lay everything ``spec`` asks for, write its files into the job and set ``spec["stonework"]``.
    Laying a job again replaces what was there. Returns the block, or None when nothing was asked for."""
    if np is None:
        raise RuntimeError("site_masonry needs numpy")
    spec.pop("stonework", None)
    if not asked(spec):
        return None
    w = Work(job_dir, spec, **params)
    for i, x in enumerate(spec.get("walls", [])):
        if x.get("masonry"):
            lay_wall(w, x, i)
    for i, x in enumerate(spec.get("gates") or []):
        lay_gate(w, x, i)
    for i, x in enumerate(spec.get("towers") or []):
        lay_tower(w, x, i)
    for i, x in enumerate(spec.get("lines", [])):
        if x.get("paving"):
            lay_street(w, x, i)
    spec["stonework"] = w.write(job_dir)
    return spec["stonework"]


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    path = os.path.join(argv[0], "spec.json")
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    got = lay(argv[0], spec)
    if not got:
        print("nothing in %s asks for stonework" % path)
        return 1
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False)
    for p in got["parts"]:
        print("[stonework] %s: %d stones, %d faces" % (p["name"], p["stones"], p["faces"][1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
