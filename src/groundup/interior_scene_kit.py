#!/usr/bin/env python3
"""interior-scene kit: hollow, walkable interiors built from a graph of rooms and passages.

Plain Python (no numpy, no bpy). A place's ``<place>_underground_scene.py`` lays out a
``Network`` of rooms (convex footprints with a floor, walls, a ceiling and doorways) and the
passages between them (tubes swept along a 3D path, stepped where they climb), plus props
(solids that stand in a space: columns, shelves, vases, seals) and lights. ``build()`` turns
it into mesh objects; ``write_spec`` writes the job folder ``interior_scene_blender.py`` builds
the .blend from; ``write_glb`` writes the same meshes as one binary glTF for the web viewer
(``interior_viewer.html``); ``write_nav`` writes the rooms, their levels and spawn points for
the viewer's jump list and for maps.

Conventions the Blender half and the viewer both rely on:

* A *shell* face (a room's floor, wall or ceiling, a passage's tube) faces INTO the space it
  bounds. Seen from outside it is a back face. The Blender materials make back faces
  transparent and the viewer draws front faces only, so from inside a room you see its walls
  and from above the network you see a dollhouse: floors and far walls, no roofs. A walker's
  rays ignore back faces too, which is how a passage may open through another space's ceiling
  without a hole being cut in it.
* Doorways are real holes: a passage ends on a room's wall exactly where the room cut a portal
  of the passage's width and height, at the room's floor height.
* Prop faces face outward (closed solids).
* Frame: X east, Y north, Z up, metres. Geometry is written relative to ``origin`` (e, n), so
  floats stay small; z is kept as the place's own height.

Copyright (c) 2026 NeanderthalMan. MIT License; see LICENSE.
"""
import json
import math
import os
import shutil
import struct

KIT_VERSION = 1


# ── small vector helpers ─────────────────────────────────────────────────────────────────
def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def newell(pts):
    """The (unnormalised) Newell normal of a planar-ish polygon."""
    nx = ny = nz = 0.0
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        nx += (p[1] - q[1]) * (p[2] + q[2])
        ny += (p[2] - q[2]) * (p[0] + q[0])
        nz += (p[0] - q[0]) * (p[1] + q[1])
    return (nx, ny, nz)


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Noise:
    """A smooth, deterministic field from summed sines: cheap, seedable, no tables. Values in
    about [-1, 1]."""

    def __init__(self, seed):
        import random
        r = random.Random(seed)
        self.w = [(r.uniform(0.05, 0.6), r.uniform(0.05, 0.6), r.uniform(0.05, 0.6),
                   r.uniform(0, 6.283), 1.0 / (1 + k * 0.7)) for k in range(6)]
        self.norm = sum(a for *_x, a in self.w)

    def __call__(self, x, y, z=0.0):
        s = 0.0
        for fx, fy, fz, ph, a in self.w:
            s += a * math.sin(fx * x + fy * y + fz * z + ph) * math.cos(0.7 * fy * x - 0.6 * fx * y + ph)
        return s / self.norm * 1.6


# ── mesh objects ─────────────────────────────────────────────────────────────────────────
class Obj:
    """One mesh: vertices, faces (index lists), one material key, and properties.
    ``kind`` is "shell" (faces inward), "prop" (closed solid, faces outward), "water",
    "emitter" or "ghost" (drawn in renders, never walked on)."""

    def __init__(self, name, material, kind="shell", level=None, props=None):
        self.name, self.material, self.kind, self.level = name, material, kind, level
        self.props = dict(props or {})
        self.v, self.f = [], []
        self._key = {}

    def vert(self, p, key=None):
        if key is not None and key in self._key:
            return self._key[key]
        self.v.append((float(p[0]), float(p[1]), float(p[2])))
        i = len(self.v) - 1
        if key is not None:
            self._key[key] = i
        return i

    def face(self, idx, want=None):
        """Add a face; if ``want`` (a direction) is given, wind it so its normal agrees.
        Degenerate faces (no area) are dropped."""
        idx = list(idx)
        if len(set(idx)) < 3:
            return
        pts = [self.v[i] for i in idx]
        nrm = newell(pts)
        if _dot(nrm, nrm) < 1e-10:
            return
        if want is not None and _dot(nrm, want) < 0:
            idx.reverse()
        self.f.append(idx)

    def quad(self, a, b, c, d, want=None):
        self.face([self.vert(a), self.vert(b), self.vert(c), self.vert(d)], want)

    def tris(self):
        for f in self.f:
            for k in range(1, len(f) - 1):
                yield f[0], f[k], f[k + 1]

    def bbox(self):
        xs, ys, zs = zip(*self.v)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


# ── rooms ────────────────────────────────────────────────────────────────────────────────
class Room:
    """A space with a convex footprint, a flat floor at ``floor`` and walls ``height`` tall.
    ``shape`` is ("rect", L, W) — L along the room's local x, which points ``rot_deg``
    anticlockwise from east — or ("poly", n, inradius, phase_deg): a regular n-gon whose first
    edge's outward normal points ``phase_deg`` from the local x axis. The ceiling rises by
    ``rise`` toward the middle (0: flat). ``noise`` (m) pushes walls and ceiling back into the
    rock, by a smooth field that is zero at every edge, corner and doorway, so a natural cavern
    still meets its doorways flush. ``open_top`` leaves the ceiling off (a stair head under the
    sky). ``floor_holes`` / ``ceil_holes`` are (e, n, r_in, r_out, a0, a1) annular sectors in
    world coordinates, angles in radians (a0 = a1 = None: a full annulus); only rect rooms cut
    them, on their cell grid."""

    def __init__(self, name, at, floor, height, shape, rot_deg=0.0, level=None, rise=0.0,
                 noise=0.0, cell=2.0, material="rock", floor_material=None, open_top=False,
                 floor_holes=(), ceil_holes=(), surface=False, props=None, seed=0):
        self.name, self.at, self.floor, self.height = name, tuple(at), float(floor), float(height)
        self.shape, self.rot = shape, math.radians(rot_deg)
        self.level, self.rise, self.noise, self.cell = level, rise, noise, cell
        self.material = material
        self.floor_material = floor_material or material
        self.open_top, self.surface = open_top, surface
        self.floor_holes, self.ceil_holes = list(floor_holes), list(ceil_holes)
        self.props = dict(props or {})
        self.portals = []                       # dicts: edge, s (along the edge), w, h, passage
        self.seed = seed
        self.local = self._footprint()          # CCW, local frame
        self.poly = [self.to_world(p) for p in self.local]

    def _footprint(self):
        if self.shape[0] == "rect":
            L, W = self.shape[1], self.shape[2]
            return [(-L / 2, -W / 2), (L / 2, -W / 2), (L / 2, W / 2), (-L / 2, W / 2)]
        _k, n, r, phase = self.shape
        R = r / math.cos(math.pi / n)
        a0 = math.radians(phase) - math.pi / n
        return [(R * math.cos(a0 + 2 * math.pi * i / n), R * math.sin(a0 + 2 * math.pi * i / n))
                for i in range(n)]

    def to_world(self, p):
        c, s = math.cos(self.rot), math.sin(self.rot)
        return (self.at[0] + p[0] * c - p[1] * s, self.at[1] + p[0] * s + p[1] * c)

    def to_local(self, p):
        c, s = math.cos(self.rot), math.sin(self.rot)
        dx, dy = p[0] - self.at[0], p[1] - self.at[1]
        return (dx * c + dy * s, -dx * s + dy * c)

    def edges(self):
        """(start, end, length, unit direction, inward normal) per edge, world frame."""
        out = []
        for i in range(len(self.poly)):
            a, b = self.poly[i], self.poly[(i + 1) % len(self.poly)]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            out.append((a, b, L, d, (-d[1], d[0])))
        return out

    def top(self):
        return self.floor + self.height + self.rise

    def contains(self, p, pad=0.0):
        for a, b, _L, _d, nrm in self.edges():
            if (p[0] - a[0]) * nrm[0] + (p[1] - a[1]) * nrm[1] < -pad:
                return False
        return True

    def edge_distance(self, p):
        return min((p[0] - a[0]) * nrm[0] + (p[1] - a[1]) * nrm[1]
                   for a, _b, _L, _d, nrm in self.edges())

    def inradius(self):
        return max(0.1, self.edge_distance(self.at))

    def spawn(self):
        """Where a walker arriving here stands: just inside the first doorway (the middle of a
        room may hold a plinth, a core or a pillar), else the middle."""
        if self.portals:
            p = self.portals[0]
            k = min(3.0, self.inradius() * 0.6)
            return (p["at"][0] - p["out"][0] * k, p["at"][1] - p["out"][1] * k, self.floor)
        return (self.at[0], self.at[1], self.floor)

    # where a passage leaves toward `target`: the edge that faces it, the point on it nearest
    def portal_toward(self, target, w, h, clearance=1.2):
        best = None
        for i, (a, _b, L, d, nrm) in enumerate(self.edges()):
            out = (-nrm[0], -nrm[1])
            # the wall the target lies beyond, seen from the room's centre: the one whose outward
            # normal, scaled by how far the wall stands from the centre, the target exceeds most
            tx, ty = target[0] - self.at[0], target[1] - self.at[1]
            dist = (a[0] - self.at[0]) * out[0] + (a[1] - self.at[1]) * out[1]
            face = (tx * out[0] + ty * out[1]) / max(dist, 0.1)
            if best is None or face > best[0]:
                best = (face, i, a, L, d)
        _f, i, a, L, d = best
        if L < w + 2 * clearance:               # a small room: the doorway may come near its corners
            clearance = max(0.2, (L - w) / 2 - 0.05)
        if L < w + 0.4:
            raise ValueError("%s: edge %d is %.1f m, too short for a %.1f m doorway" % (self.name, i, L, w))
        # where the ray from the room's centre toward the target crosses this edge, so doorways
        # on one wall keep the order of the places they lead to
        # (a target close outside the wall takes its own projection instead)
        rx, ry = target[0] - self.at[0], target[1] - self.at[1]
        den = rx * (-d[1]) + ry * d[0]
        near = (target[0] - a[0]) * d[1] - (target[1] - a[1]) * d[0] < 1.5 * L
        if abs(den) > 1e-9 and not near:
            t = ((a[0] - self.at[0]) * (-d[1]) + (a[1] - self.at[1]) * d[0]) / den
            px, py = self.at[0] + rx * t, self.at[1] + ry * t
            s = (px - a[0]) * d[0] + (py - a[1]) * d[1]
        else:
            s = (target[0] - a[0]) * d[0] + (target[1] - a[1]) * d[1]
        s = self._free_s(i, s, w, L, clearance)
        return i, s

    def _free_s(self, i, s, w, L, clearance):
        lo, hi = w / 2 + clearance, L - w / 2 - clearance
        taken = [(p["s"], p["w"]) for p in self.portals if p["edge"] == i]

        def ok(x):
            return lo <= x <= hi and all(abs(x - s2) >= (w + w2) / 2 + clearance for s2, w2 in taken)
        s = max(lo, min(hi, s))
        if ok(s):
            return s
        for k in range(1, 400):
            for x in (s + 0.5 * k, s - 0.5 * k):
                if ok(x):
                    return x
        raise ValueError("%s: no room on edge %d for another %.1f m doorway" % (self.name, i, w))

    def add_portal(self, edge, s, w, h, passage):
        a, _b, _L, d, nrm = self.edges()[edge]
        p = {"edge": edge, "s": s, "w": w, "h": h, "passage": passage,
             "at": (a[0] + d[0] * s, a[1] + d[1] * s), "out": (-nrm[0], -nrm[1])}
        self.portals.append(p)
        return p

    # ── mesh ──
    def build(self, origin):
        noise = Noise(self.seed)
        obj = Obj(self.name, self.material, "shell", self.level, self.props)
        fobj = obj if self.floor_material == self.material else Obj(
            self.name + " — floor", self.floor_material, "shell", self.level, self.props)
        ox, oy = origin
        z0, H = self.floor, self.height
        for i, (a, _b, L, d, nrm) in enumerate(self.edges()):
            self._wall(obj, i, a, L, d, nrm, z0, H, noise, ox, oy)
        if self.shape[0] == "rect":
            self._grid(fobj, ox, oy, noise, ceiling=False)
            if not self.open_top:
                self._grid(obj, ox, oy, noise, ceiling=True)
        else:
            self._rings(fobj, ox, oy, noise, ceiling=False)
            if not self.open_top:
                self._rings(obj, ox, oy, noise, ceiling=True)
        return [obj] if fobj is obj else [obj, fobj]

    def _wall(self, obj, i, a, L, d, nrm, z0, H, noise, ox, oy):
        ports = sorted([p for p in self.portals if p["edge"] == i], key=lambda p: p["s"])
        us, zs = {0.0, L}, {0.0, H}
        for p in ports:
            us |= {p["s"] - p["w"] / 2, p["s"] + p["w"] / 2}
            zs.add(min(H, p["h"]))
        c = self.cell if self.noise > 0 else 1e9
        us = _fill_breaks(sorted(us), c)
        zs = _fill_breaks(sorted(zs), c)
        fade = max(1.5, 2.0 * self.cell)

        def disp(u, z):
            if self.noise <= 0:
                return 0.0
            dist = min(u, L - u, z, H - z)
            for p in ports:
                du = max(p["s"] - p["w"] / 2 - u, 0.0, u - p["s"] - p["w"] / 2)
                dz = max(0.0, z - p["h"])
                dist = min(dist, math.hypot(du, dz))
            gx, gy = a[0] + d[0] * u, a[1] + d[1] * u
            return self.noise * (0.55 + 0.45 * noise(gx, gy, z0 + z)) * smoothstep(dist / fade)

        def P(iu, iz):
            u, z = us[iu], zs[iz]
            k = disp(u, z)
            return obj.vert((a[0] + d[0] * u - nrm[0] * k - ox, a[1] + d[1] * u - nrm[1] * k - oy, z0 + z),
                            key=("w", i, round(u, 4), round(z, 4)))
        want = (nrm[0], nrm[1], 0.0)
        for iu in range(len(us) - 1):
            um = (us[iu] + us[iu + 1]) / 2
            for iz in range(len(zs) - 1):
                zm = (zs[iz] + zs[iz + 1]) / 2
                if any(abs(um - p["s"]) < p["w"] / 2 and zm < p["h"] for p in ports):
                    continue
                obj.face([P(iu, iz), P(iu + 1, iz), P(iu + 1, iz + 1), P(iu, iz + 1)], want)

    def _in_hole(self, e, n, holes):
        for he, hn, r0, r1, a0, a1 in holes:
            r = math.hypot(e - he, n - hn)
            if not (r0 <= r <= r1):
                continue
            if a0 is None:
                return True
            ang = math.atan2(n - hn, e - he)
            if (ang - a0) % (2 * math.pi) <= (a1 - a0) % (2 * math.pi):
                return True
        return False

    def _ceil_z(self, lp, noise, gx, gy):
        if self.shape[0] == "rect":
            L, W = self.shape[1], self.shape[2]
            de = min(L / 2 - abs(lp[0]), W / 2 - abs(lp[1]))
            span = min(L, W) / 2
        else:
            de = self.shape[2] - max(
                (lp[0] * math.cos(math.radians(self.shape[3]) + 2 * math.pi * i / self.shape[1])
                 + lp[1] * math.sin(math.radians(self.shape[3]) + 2 * math.pi * i / self.shape[1]))
                for i in range(self.shape[1]))
            span = self.shape[2]
        t = max(0.0, de / span)
        z = self.floor + self.height + self.rise * math.sin(min(1.0, t) * math.pi / 2)
        if self.noise > 0:
            z += self.noise * (0.55 + 0.45 * noise(gx, gy, 0.3 * z)) * smoothstep(de / max(1.5, 2 * self.cell))
        return z

    def _grid(self, obj, ox, oy, noise, ceiling):
        L, W = self.shape[1], self.shape[2]
        c = self.cell if (ceiling and (self.noise > 0 or self.rise > 0)) or (
            self.floor_holes if not ceiling else self.ceil_holes) else 1e9
        holes = self.ceil_holes if ceiling else self.floor_holes
        if holes:
            c = min(c, 1.0)
        nu, nv = max(1, int(math.ceil(L / c))), max(1, int(math.ceil(W / c)))
        tag = "c" if ceiling else "f"
        want = (0.0, 0.0, -1.0 if ceiling else 1.0)

        def P(i, j):
            lp = (-L / 2 + L * i / nu, -W / 2 + W * j / nv)
            g = self.to_world(lp)
            z = self._ceil_z(lp, noise, *g) if ceiling else self.floor
            return obj.vert((g[0] - ox, g[1] - oy, z), key=(tag, i, j))
        for i in range(nu):
            for j in range(nv):
                if holes:
                    g = self.to_world((-L / 2 + L * (i + 0.5) / nu, -W / 2 + W * (j + 0.5) / nv))
                    if self._in_hole(g[0], g[1], holes):
                        continue
                obj.face([P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)], want)

    def _rings(self, obj, ox, oy, noise, ceiling):
        k = 1
        if ceiling and (self.rise > 0 or self.noise > 0):
            k = max(2, int(self.inradius() / max(self.cell, 1.0)))
        outer = []
        for a, b, L, _d, _n in self.edges():
            m = max(1, int(L / self.cell)) if ceiling and k > 1 else 1
            outer += [(a[0] + (b[0] - a[0]) * t / m, a[1] + (b[1] - a[1]) * t / m) for t in range(m)]
        c = self.at
        want = (0.0, 0.0, -1.0 if ceiling else 1.0)
        tag = "rc" if ceiling else "rf"

        def P(j, q):
            q %= len(outer)
            s = 1.0 - j / float(k)
            g = (c[0] + (outer[q][0] - c[0]) * s, c[1] + (outer[q][1] - c[1]) * s)
            z = self._ceil_z(self.to_local(g), noise, *g) if ceiling else self.floor
            return obj.vert((g[0] - ox, g[1] - oy, z), key=(tag, j, q % len(outer)))
        n = len(outer)
        for j in range(k - 1):
            for q in range(n):
                obj.face([P(j, q), P(j, q + 1), P(j + 1, q + 1), P(j + 1, q)], want)
        cz = self._ceil_z((0.0, 0.0), noise, *c) if ceiling else self.floor
        ci = obj.vert((c[0] - ox, c[1] - oy, cz), key=(tag, "c"))
        for q in range(n):
            obj.face([P(k - 1, q), P(k - 1, q + 1), ci], want)


def _fill_breaks(xs, cell):
    out = [xs[0]]
    for b in xs[1:]:
        a = out[-1]
        m = int(math.ceil((b - a) / cell - 1e-9))
        for t in range(1, m):
            out.append(a + (b - a) * t / m)
        if b - a > 1e-6:
            out.append(b)
    return out


# ── passages ─────────────────────────────────────────────────────────────────────────────
class Passage:
    """A tube of ``width`` × ``height`` swept along ``path`` [(e, n, z_floor), ...]. Where it
    climbs more than ``stair_grade`` its floor is a flight of steps of about ``riser`` m; the
    walls reach one riser below the ramp line so no gap shows under a tread. ``noise`` pushes
    walls and ceiling back into the rock, zero at both ends. ``clip_z`` drops everything above
    that height (a stair that leaves through a floor). ``cap`` closes an open end (a dead end)."""

    def __init__(self, name, path, width, height, level=None, material="rock", noise=0.0,
                 cell=2.0, stair_grade=0.14, riser=0.22, clip_z=None, cap=(False, False),
                 props=None, seed=0):
        self.name, self.path = name, [tuple(p) for p in path]
        self.width, self.height, self.level = width, height, level
        self.material, self.noise, self.cell = material, noise, cell
        self.stair_grade, self.riser, self.clip_z, self.cap = stair_grade, riser, clip_z, cap
        self.props = dict(props or {})
        self.seed = seed
        self.ends = [None, None]                # (room, portal) or None for an open end

    def length(self):
        return sum(math.dist(self.path[i][:2], self.path[i + 1][:2]) for i in range(len(self.path) - 1))

    def max_grade(self):
        g = 0.0
        for a, b in zip(self.path, self.path[1:]):
            h = math.dist(a[:2], b[:2])
            if h > 1e-6:
                g = max(g, abs(b[2] - a[2]) / h)
        return g

    def samples(self, step=2.0):
        """Points along the centreline at mid-height, every ``step`` m."""
        out = []
        for a, b in zip(self.path, self.path[1:]):
            h = math.dist(a[:2], b[:2])
            m = max(1, int(h / step))
            for t in range(m):
                f = t / m
                out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f,
                            a[2] + (b[2] - a[2]) * f + self.height / 2))
        p = self.path[-1]
        out.append((p[0], p[1], p[2] + self.height / 2))
        return out

    def _sections(self):
        """Dense centreline with cumulative distance and the left normal at each point."""
        pts = self.path
        s, out = 0.0, []
        for i, p in enumerate(pts):
            if i:
                s += math.dist(pts[i - 1][:2], p[:2])
            a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
            if i == 0 or i == len(pts) - 1:
                du, dv = b[0] - a[0], b[1] - a[1]
                L = math.hypot(du, dv) or 1.0
                left, k = (-dv / L, du / L), 1.0
            else:   # mitre
                d1 = _unit(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
                d2 = _unit(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                bx, by = d1[0] + d2[0], d1[1] + d2[1]
                bl = math.hypot(bx, by) or 1.0
                bx, by = bx / bl, by / bl
                left = (-by, bx)
                k = 1.0 / max(0.35, bx * d1[0] + by * d1[1])
            out.append((s, p, left, k))
        return out

    def build(self, origin):
        ox, oy = origin
        obj = Obj(self.name, self.material, "shell", self.level, self.props)
        noise = Noise(self.seed)
        secs = self._sections()
        total = secs[-1][0]
        w2, H = self.width / 2.0, self.height
        stairs = self.max_grade() > self.stair_grade
        under = self.riser + 0.05 if stairs else 0.0
        nz = max(1, int(math.ceil(H / self.cell))) if self.noise > 0 else 1
        nx = max(1, int(math.ceil(self.width / self.cell))) if self.noise > 0 else 1
        fade = max(3.0, self.width)

        def disp(s, t):     # t in [0, 1] across a wall's height or the ceiling's width
            if self.noise <= 0:
                return 0.0
            f = smoothstep(min(s, total - s) / fade) * math.sin(math.pi * max(0.0, min(1.0, t)))
            return self.noise * (0.5 + 0.5 * noise(s * 0.9, t * 3.0, self.seed)) * f

        def clip(z):
            return z if self.clip_z is None else min(z, self.clip_z)

        rows = []           # per section: left wall column, ceiling row, right wall column
        for s, p, left, k in secs:
            lx, ly = left[0] * w2 * k, left[1] * w2 * k
            zf = p[2]
            lw, rw, ce = [], [], []
            for j in range(nz + 1):
                t = j / nz
                z = zf - under * (1 - t) + H * t
                dl = disp(s, t)
                lw.append((p[0] + lx + left[0] * dl - ox, p[1] + ly + left[1] * dl - oy, clip(z)))
                rw.append((p[0] - lx - left[0] * dl - ox, p[1] - ly - left[1] * dl - oy, clip(z)))
            for j in range(nx + 1):
                t = j / nx
                cx, cy = p[0] + lx * (1 - 2 * t), p[1] + ly * (1 - 2 * t)
                ce.append((cx - ox, cy - oy, clip(zf + H + disp(s, t) * 0.8)))
            rows.append((lw, rw, ce, left))
        for i in range(len(rows) - 1):
            (lw0, rw0, ce0, l0), (lw1, rw1, ce1, l1) = rows[i], rows[i + 1]
            inl = (-(l0[0] + l1[0]), -(l0[1] + l1[1]), 0.0)     # the left wall faces right
            for j in range(nz):
                obj.quad(lw0[j], lw1[j], lw1[j + 1], lw0[j + 1], inl)
                obj.quad(rw0[j], rw1[j], rw1[j + 1], rw0[j + 1], (-inl[0], -inl[1], 0.0))
            for j in range(nx):
                obj.quad(ce0[j], ce1[j], ce1[j + 1], ce0[j + 1], (0.0, 0.0, -1.0))
        self._floor(obj, secs, w2, ox, oy, stairs, clip)
        for end, on in ((0, self.cap[0]), (-1, self.cap[1])):
            if on:
                lw, rw, ce, left = rows[end]
                s, p, _l, _k = secs[end]
                nxt = secs[1][1] if end == 0 else secs[-2][1]
                inward = (nxt[0] - p[0], nxt[1] - p[1], 0.0)
                ring = [lw[0]] + [rw[0]] + rw[1:] + list(reversed(ce)) + list(reversed(lw[1:]))
                obj.face([obj.vert(q) for q in ring], inward)
        return [obj]

    def _floor(self, obj, secs, w2, ox, oy, stairs, clip):
        want = (0.0, 0.0, 1.0)

        def at(s):          # centre, left normal (mitred) and ramp z at distance s
            for (s0, p0, l0, k0), (s1, p1, l1, k1) in zip(secs, secs[1:]):
                if s <= s1 or (s1, p1) == secs[-1][:2]:
                    f = 0.0 if s1 - s0 < 1e-9 else max(0.0, min(1.0, (s - s0) / (s1 - s0)))
                    p = tuple(a + (b - a) * f for a, b in zip(p0, p1))
                    if f < 1e-9:
                        lft, k = l0, k0
                    elif f > 1 - 1e-9:
                        lft, k = l1, k1
                    else:
                        lft, k = _unit(p1[1] - p0[1], -(p1[0] - p0[0])), 1.0
                        lft = (-lft[0], -lft[1])
                    return p, lft, k
            s_, p, lft, k = secs[-1]
            return p, lft, k

        def edge(s, z):
            p, lft, k = at(s)
            return ((p[0] + lft[0] * w2 * k - ox, p[1] + lft[1] * w2 * k - oy, clip(z)),
                    (p[0] - lft[0] * w2 * k - ox, p[1] - lft[1] * w2 * k - oy, clip(z)))
        if not stairs:
            for (s0, p0, _a, _b), (s1, p1, _c, _d) in zip(secs, secs[1:]):
                l0, r0 = edge(s0, p0[2])
                l1, r1 = edge(s1, p1[2])
                if self.clip_z is not None and min(p0[2], p1[2]) > self.clip_z - 1e-6:
                    continue
                obj.quad(l0, r0, r1, l1, want)
            return
        # steps: the ramp z quantised to whole risers, from the first section's floor
        z0 = secs[0][1][2]
        z1 = secs[-1][1][2]
        n = max(1, int(round(abs(z1 - z0) / self.riser)))
        r = (z1 - z0) / n
        # where the ramp crosses each half-riser: a tread runs between crossings
        cuts = [0.0]
        for (s0, p0, _a, _b), (s1, p1, _c, _d) in zip(secs, secs[1:]):
            za, zb = p0[2], p1[2]
            if abs(zb - za) < 1e-9:
                continue
            ka, kb = (za - z0) / r, (zb - z0) / r
            lo, hi = sorted((ka, kb))
            m = math.floor(lo - 0.5) + 1
            while m + 0.5 <= hi + 1e-9:
                kk = m + 0.5
                if lo - 1e-9 <= kk:
                    cuts.append(s0 + (s1 - s0) * (kk - ka) / (kb - ka))
                m += 1
        total = secs[-1][0]
        cuts = sorted(set([c for c in cuts if 0.0 <= c <= total] + [total]))
        prev_z = None
        for a, b in zip(cuts, cuts[1:]):
            if b - a < 1e-4:
                continue
            pm, _l, _k = at((a + b) / 2)
            zq = z0 + r * round((pm[2] - z0) / r)
            if self.clip_z is not None and zq > self.clip_z - 1e-6:
                prev_z = zq
                continue
            la, ra = edge(a, zq)
            lb, rb = edge(b, zq)
            obj.quad(la, ra, rb, lb, want)
            if prev_z is not None and abs(prev_z - zq) > 1e-6:      # the riser at `a`
                lp, rp = edge(a, prev_z)
                p_a, _l, _k = at(a)
                p_b, _l2, _k2 = at(min(total, a + 0.1))
                fwd = (p_b[0] - p_a[0], p_b[1] - p_a[1])
                face_dir = (-fwd[0], -fwd[1], 0.0) if zq > prev_z else (fwd[0], fwd[1], 0.0)
                obj.quad(lp, rp, ra, la, face_dir)
            prev_z = zq


def _unit(x, y):
    L = math.hypot(x, y) or 1.0
    return (x / L, y / L)


# ── props ────────────────────────────────────────────────────────────────────────────────
def prop_box(obj, at, z0, dims, rot_deg=0.0, origin=(0.0, 0.0)):
    """A closed box: footprint dims[0] along local x (rot_deg from east), dims[1] across, dims[2] tall."""
    L, W, H = dims
    c, s = math.cos(math.radians(rot_deg)), math.sin(math.radians(rot_deg))
    corners = []
    for x, y in ((-L / 2, -W / 2), (L / 2, -W / 2), (L / 2, W / 2), (-L / 2, W / 2)):
        corners.append((at[0] + x * c - y * s - origin[0], at[1] + x * s + y * c - origin[1]))
    lo = [obj.vert((x, y, z0)) for x, y in corners]
    hi = [obj.vert((x, y, z0 + H)) for x, y in corners]
    cx = sum(p[0] for p in corners) / 4
    cy = sum(p[1] for p in corners) / 4
    obj.face(lo, (0, 0, -1))
    obj.face(hi, (0, 0, 1))
    for i in range(4):
        j = (i + 1) % 4
        mx = (corners[i][0] + corners[j][0]) / 2 - cx
        my = (corners[i][1] + corners[j][1]) / 2 - cy
        obj.face([lo[i], lo[j], hi[j], hi[i]], (mx, my, 0))


def prop_lathe(obj, at, z0, profile, seg=12, origin=(0.0, 0.0), inward=False):
    """A solid of revolution: profile [(r, dz), ...] bottom to top. Closed at both ends where
    r > 0. ``inward`` turns its side faces in (the inside of a shaft)."""
    cx, cy = at[0] - origin[0], at[1] - origin[1]
    rings = []
    for r, dz in profile:
        rings.append([obj.vert((cx + r * math.cos(2 * math.pi * k / seg),
                                cy + r * math.sin(2 * math.pi * k / seg), z0 + dz)) for k in range(seg)])
    for i in range(len(rings) - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            a = 2 * math.pi * (k + 0.5) / seg
            out = (math.cos(a), math.sin(a), 0.0)
            want = (-out[0], -out[1], 0.0) if inward else out
            obj.face([rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]], want)
    if not inward:
        if profile[0][0] > 0:
            obj.face(list(rings[0]), (0, 0, -1))
        if profile[-1][0] > 0:
            obj.face(list(rings[-1]), (0, 0, 1))


def prop_disc(obj, at, z, r, seg=24, origin=(0.0, 0.0), up=True):
    cx, cy = at[0] - origin[0], at[1] - origin[1]
    ring = [obj.vert((cx + r * math.cos(2 * math.pi * k / seg), cy + r * math.sin(2 * math.pi * k / seg), z))
            for k in range(seg)]
    obj.face(ring, (0, 0, 1 if up else -1))


def prop_band(obj, centre_pts, r_in, r_out, thick, origin=(0.0, 0.0)):
    """A solid band swept along a helix-like path: centre_pts [(e, n, z_top, angle)], the band
    spanning r_in..r_out from its own axis point (e, n). Used for an open spiral stair."""
    ox, oy = origin
    rings = []
    for e, n, zt, a in centre_pts:
        ca, sa = math.cos(a), math.sin(a)
        rings.append([obj.vert((e + r_in * ca - ox, n + r_in * sa - oy, zt)),
                      obj.vert((e + r_out * ca - ox, n + r_out * sa - oy, zt)),
                      obj.vert((e + r_out * ca - ox, n + r_out * sa - oy, zt - thick)),
                      obj.vert((e + r_in * ca - ox, n + r_in * sa - oy, zt - thick))])
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        ang = centre_pts[i][3]
        out = (math.cos(ang), math.sin(ang), 0.0)
        obj.face([a[0], a[1], b[1], b[0]], (0, 0, 1))
        obj.face([a[3], a[2], b[2], b[3]], (0, 0, -1))
        obj.face([a[1], a[2], b[2], b[1]], out)
        obj.face([a[0], a[3], b[3], b[0]], (-out[0], -out[1], 0.0))


# ── the network ──────────────────────────────────────────────────────────────────────────
class Network:
    def __init__(self, name, origin):
        self.name, self.origin = name, tuple(origin)
        self.rooms, self.passages, self.extra = {}, [], []
        self.lights, self.labels = [], []

    def room(self, *a, **kw):
        r = Room(*a, **kw)
        if r.name in self.rooms:
            raise ValueError("two rooms named %r" % r.name)
        r.seed = r.seed or (len(self.rooms) * 7919 + 17)
        self.rooms[r.name] = r
        return r

    def link(self, a, b, width, height, name, via=(), level=None, material=None, noise=0.0,
             stub=None, z_via=None, **kw):
        """A passage from room ``a`` to room ``b`` (names or Room). Each end leaves through a
        doorway cut in the wall that faces the next point along the way, then runs ``stub`` m
        square to the wall before turning onto ``via``. The floor runs straight from one room's
        floor to the other's, by distance along the way, unless ``z_via`` gives a floor height
        for each via point."""
        ra = self.rooms[a] if isinstance(a, str) else a
        rb = self.rooms[b] if isinstance(b, str) else b
        stub = max(width, 3.0) if stub is None else stub
        first = via[0] if via else rb.at
        last = via[-1] if via else ra.at
        ea, sa = ra.portal_toward(first, width, height)
        eb, sb = rb.portal_toward(last, width, height)
        pa = ra.add_portal(ea, sa, width, height, name)
        pb = rb.add_portal(eb, sb, width, height, name)
        a0 = pa["at"]
        a1 = (a0[0] + pa["out"][0] * stub, a0[1] + pa["out"][1] * stub)
        b0 = pb["at"]
        b1 = (b0[0] + pb["out"][0] * stub, b0[1] + pb["out"][1] * stub)
        pts2 = [a0, a1] + list(via) + [b1, b0]
        if z_via is not None:
            zs = [ra.floor, ra.floor] + list(z_via) + [rb.floor, rb.floor]
        else:
            ds = [0.0]
            for p, q in zip(pts2, pts2[1:]):
                ds.append(ds[-1] + math.dist(p, q))
            run0, run1 = ds[1], ds[-2]
            zs = []
            for d in ds:
                f = 0.0 if run1 - run0 < 1e-6 else max(0.0, min(1.0, (d - run0) / (run1 - run0)))
                zs.append(ra.floor + (rb.floor - ra.floor) * f)
        path = [(p[0], p[1], z) for p, z in zip(pts2, zs)]
        ps = Passage(name, path, width, height, level=level or ra.level,
                     material=material or ra.material, noise=noise, seed=len(self.passages) * 104729 + 3, **kw)
        ps.ends = [(ra.name, pa), (rb.name, pb)]
        self.passages.append(ps)
        return ps

    def tube(self, name, path, width, height, ends=(None, None), level=None, material="rock", **kw):
        """A passage along an explicit path whose ends open through floors or ceilings, or into
        nothing (``ends`` names the rooms it opens into, or a label for an open end)."""
        ps = Passage(name, path, width, height, level=level, material=material,
                     seed=len(self.passages) * 104729 + 3, **kw)
        ps.ends = [(e, None) if e else None for e in ends]
        self.passages.append(ps)
        return ps

    def open_end(self, a, name, toward, width, height, length=None, level=None, material=None, z_end=None,
                 noise=0.0, label="", end=None, stub=None, **kw):
        """A passage from room ``a`` toward a point that ends open: a road that leaves the scene,
        a door onto the sky. Its far end is a label in the graph, not a room. It runs ``stub`` m
        level and square to the wall, then straight to ``end`` (or ``length`` m on toward
        ``toward``), its floor reaching ``z_end`` there."""
        ra = self.rooms[a] if isinstance(a, str) else a
        e, s = ra.portal_toward(toward, width, height)
        p = ra.add_portal(e, s, width, height, name)
        a0 = p["at"]
        out = p["out"]
        stub = width if stub is None else stub
        a1 = (a0[0] + out[0] * stub, a0[1] + out[1] * stub)
        if end is None:
            d = _unit(toward[0] - a1[0], toward[1] - a1[1])
            end = (a1[0] + d[0] * length, a1[1] + d[1] * length)
        z1 = ra.floor if z_end is None else z_end
        path = [(a0[0], a0[1], ra.floor), (a1[0], a1[1], ra.floor), (end[0], end[1], z1)]
        ps = Passage(name, path, width, height, level=level or ra.level, material=material or ra.material,
                     noise=noise, seed=len(self.passages) * 104729 + 3, **kw)
        ps.ends = [(ra.name, p), ("open: " + (label or name), None)]
        self.passages.append(ps)
        return ps

    def add(self, obj):
        self.extra.append(obj)
        return obj

    def light(self, name, at, energy, color, radius=0.15, level=None, render_only=False):
        self.lights.append({"name": name, "at": [round(x, 3) for x in at], "energy": energy,
                            "color": color, "radius": radius, "level": level,
                            "render_only": render_only})

    # ── graph ──
    def graph(self):
        g = {n: set() for n in self.rooms}
        for ps in self.passages:
            names = [e[0] if e else None for e in ps.ends]
            for n in names:
                if n is not None:
                    g.setdefault(n, set())
            if names[0] and names[1]:
                g[names[0]].add(names[1])
                g[names[1]].add(names[0])
        return g

    def reachable(self, start):
        g = self.graph()
        seen, todo = {start}, [start]
        while todo:
            x = todo.pop()
            for y in g.get(x, ()):
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
        return seen

    def entrances(self):
        out = [r.name for r in self.rooms.values() if r.surface]
        for ps in self.passages:
            for e in ps.ends:
                if e and e[0].startswith("open: ") and ps.props.get("surface"):
                    out.append(e[0])
        return out

    # ── checks ──
    def check_portals(self, tol=0.05):
        """Every passage end that names a room lies on that room's doorway, at its floor."""
        bad = []
        for ps in self.passages:
            for k, end in enumerate(ps.ends):
                if not end or end[1] is None:
                    continue
                room, p = self.rooms[end[0]], end[1]
                q = ps.path[0] if k == 0 else ps.path[-1]
                if math.dist(q[:2], p["at"]) > tol or abs(q[2] - room.floor) > tol:
                    bad.append("%s: its %s end misses %s's doorway" % (ps.name, ("first", "last")[k], room.name))
                if abs(ps.width - p["w"]) > 1e-6 or abs(ps.height - p["h"]) > 1e-6:
                    bad.append("%s: doorway in %s is the wrong size" % (ps.name, room.name))
                if p["h"] > room.height + 1e-6:
                    bad.append("%s: doorway taller than %s" % (ps.name, room.name))
        return bad

    def check_clashes(self, pad=1.0, step=2.0, near=None):
        """Spaces that cut into each other where nobody meant them to: a passage through a room
        it does not open into, two passages through each other away from a room they share,
        or two rooms overlapping. ``near`` (m) is how close to a shared room two passages may
        come (default: both widths). Returns readable lines."""
        bad = []
        rooms = list(self.rooms.values())
        # rooms against rooms
        for i, a in enumerate(rooms):
            for b in rooms[i + 1:]:
                if a.top() + pad < b.floor or b.top() + pad < a.floor:
                    continue
                if any(b.contains(p, pad) for p in a.poly) or any(a.contains(p, pad) for p in b.poly) \
                        or a.contains(b.at, pad) or b.contains(a.at, pad):
                    bad.append("rooms %s and %s overlap" % (a.name, b.name))
        # passages against rooms
        samples = []
        for pi, ps in enumerate(self.passages):
            own = {e[0] for e in ps.ends if e}
            r = max(ps.width, ps.height) / 2.0
            ss = ps.samples(step)
            samples.append(ss)
            for room in rooms:
                if room.name in own:
                    continue
                for q in ss:
                    if room.floor - r - pad <= q[2] <= room.top() + r + pad and room.contains(q, r + pad):
                        bad.append("%s runs through %s at (%.0f, %.0f, %.0f)"
                                   % (ps.name, room.name, q[0], q[1], q[2]))
                        break
        # passages against passages (spatial hash)
        cell = 12.0
        grid = {}
        for pi, ss in enumerate(samples):
            for q in ss:
                grid.setdefault((int(q[0] // cell), int(q[1] // cell), int(q[2] // cell)), []).append((pi, q))
        hit = set()
        for pi, ss in enumerate(samples):
            a = self.passages[pi]
            ra = max(a.width, a.height) / 2.0
            own_a = {e[0] for e in a.ends if e}
            for q in ss:
                kx, ky, kz = int(q[0] // cell), int(q[1] // cell), int(q[2] // cell)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for dz in (-1, 0, 1):
                            for pj, q2 in grid.get((kx + dx, ky + dy, kz + dz), ()):
                                if pj <= pi or (pi, pj) in hit:
                                    continue
                                b = self.passages[pj]
                                rb = max(b.width, b.height) / 2.0
                                if math.dist(q, q2) >= ra + rb + pad:
                                    continue
                                shared = own_a & {e[0] for e in b.ends if e}
                                lim = near if near is not None else (a.width + b.width) * 2 + 6
                                if any(math.dist(q[:2], self.rooms[s].at) < self.rooms[s].inradius() * 1.6 + lim
                                       for s in shared if s in self.rooms):
                                    continue
                                hit.add((pi, pj))
                                bad.append("%s and %s cross at (%.0f, %.0f, %.0f)"
                                           % (a.name, b.name, q[0], q[1], q[2]))
        return bad

    # ── output ──
    def build(self):
        objs = []
        for r in self.rooms.values():
            objs += r.build(self.origin)
        for ps in self.passages:
            objs += ps.build(self.origin)
        objs += self.extra
        return [o for o in objs if o.f]


def _r(x):
    return round(x, 3)


def write_spec(out_dir, objs, meta, palette, lights, cameras, render, materials=None):
    """The job folder for interior_scene_blender.py: spec.json, with every mesh inline."""
    os.makedirs(out_dir, exist_ok=True)
    spec = {"kit": {"version": KIT_VERSION}, "meta": meta, "palette": palette,
            "materials": materials or {}, "lights": lights, "cameras": cameras, "render": render,
            "objects": [{"name": o.name, "material": o.material, "kind": o.kind, "level": o.level,
                         "props": o.props, "verts": [_r(c) for v in o.v for c in v],
                         "faces": o.f} for o in objs]}
    path = os.path.join(out_dir, "spec.json")
    with open(path, "w") as fh:
        json.dump(spec, fh, separators=(",", ":"))
    return path


def _hex_lin(h):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]


def write_glb(path, objs, palette, materials=None, origin=(0.0, 0.0), extras=None):
    """Every object as one binary glTF 2.0, Z-up converted to glTF's Y-up (x, z, -y). No
    normals are written, so a viewer shades flat. Shell materials are single-sided (a back face
    is the outside of a space), props single-sided too (closed solids), water and ghosts
    double-sided. Node extras carry name, kind and level."""
    materials = materials or {}
    mat_index, gl_mats = {}, []
    for o in objs:
        key = (o.material, o.kind)
        if key in mat_index:
            continue
        col, rough = palette.get(o.material, ("#888888", 0.8))[:2]
        m = materials.get(o.material, {})
        pbr = {"baseColorFactor": _hex_lin(col) + [m.get("alpha", 1.0)], "metallicFactor": m.get("metal", 0.0),
               "roughnessFactor": rough}
        gm = {"name": o.material, "pbrMetallicRoughness": pbr,
              "doubleSided": o.kind in ("water", "ghost")}
        if m.get("emit"):
            gm["emissiveFactor"] = _hex_lin(m["emit"])
            if m.get("strength", 1.0) > 1.0:
                gm.setdefault("extensions", {})["KHR_materials_emissive_strength"] = {
                    "emissiveStrength": min(m["strength"], 20.0)}
        if m.get("alpha", 1.0) < 1.0:
            gm["alphaMode"] = "BLEND"
        mat_index[key] = len(gl_mats)
        gl_mats.append(gm)
    blob = bytearray()
    views, accessors, meshes, nodes = [], [], [], []
    for o in objs:
        pos = [(x, z, -y) for x, y, z in o.v]
        idx = [i for t in o.tris() for i in t]
        if not idx:
            continue
        while len(blob) % 4:
            blob.append(0)
        off = len(blob)
        blob += struct.pack("<%df" % (3 * len(pos)), *[c for p in pos for c in p])
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(blob) - off, "target": 34962})
        mins = [min(p[k] for p in pos) for k in range(3)]
        maxs = [max(p[k] for p in pos) for k in range(3)]
        accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(pos),
                          "type": "VEC3", "min": mins, "max": maxs})
        pa = len(accessors) - 1
        off = len(blob)
        blob += struct.pack("<%dI" % len(idx), *idx)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(blob) - off, "target": 34963})
        accessors.append({"bufferView": len(views) - 1, "componentType": 5125, "count": len(idx), "type": "SCALAR"})
        meshes.append({"name": o.name, "primitives": [{"attributes": {"POSITION": pa}, "indices": len(accessors) - 1,
                                                      "material": mat_index[(o.material, o.kind)]}]})
        nodes.append({"name": o.name, "mesh": len(meshes) - 1,
                      "extras": {"kind": o.kind, "level": o.level, "material": o.material,
                                 **{k: v for k, v in o.props.items() if isinstance(v, (str, int, float, bool))}}})
    while len(blob) % 4:
        blob.append(0)
    gltf = {"asset": {"version": "2.0", "generator": "groundup interior_scene_kit v%d" % KIT_VERSION},
            "scene": 0, "scenes": [{"name": "scene", "nodes": list(range(len(nodes))),
                                    "extras": dict(extras or {}, origin_en=list(origin))}],
            "nodes": nodes, "meshes": meshes, "materials": gl_mats, "accessors": accessors,
            "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    if any("extensions" in m for m in gl_mats):
        gltf["extensionsUsed"] = ["KHR_materials_emissive_strength"]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    while len(js) % 4:
        js += b" "
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A))
        fh.write(js)
        fh.write(struct.pack("<II", len(blob), 0x004E4942))
        fh.write(bytes(blob))
    return path


def read_glb(path):
    """(json, bin) of a .glb — for tests."""
    with open(path, "rb") as fh:
        data = fh.read()
    magic, ver, total = struct.unpack_from("<III", data, 0)
    assert magic == 0x46546C67 and ver == 2 and total == len(data)
    jl, jt = struct.unpack_from("<II", data, 12)
    js = json.loads(data[20:20 + jl])
    bl, bt = struct.unpack_from("<II", data, 20 + jl)
    return js, data[28 + jl:28 + jl + bl]


def find_gltf_transform():
    """The glTF-Transform CLI: ``$GLTF_TRANSFORM`` if it is executable, else ``gltf-transform``
    on PATH, else None."""
    exe = os.environ.get("GLTF_TRANSFORM")
    if exe and os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    return shutil.which("gltf-transform")


def _node_identity(js):
    return sorted((n.get("name"), (n.get("extras") or {}).get("kind"), (n.get("extras") or {}).get("level"))
                  for n in js.get("nodes", []) if "mesh" in n)


def optimise_glb(path, exe=None, run=None):
    """Pass a ``write_glb`` file through glTF-Transform's ``meshopt`` command (dedup, reorder,
    quantise, EXT_meshopt_compression) in place, for the web viewer. The viewer
    registers three's MeshoptDecoder, so it reads either form. The Blender half never reads the
    .glb (it builds from the spec), so the .blend is unaffected.

    Returns ``{"status": "ok"|"skip"|"fail", "before": bytes, "after": bytes, "why": str}``.
    ``skip`` when no CLI is found (the raw file stays and the viewer still loads it); ``fail``
    when the CLI errors or its output lost a mesh node or a node's name/kind/level extras, which
    the viewer's level toggles and colliders read — the raw file is kept then too. Instancing is
    deliberately not asked for: write_glb bakes every object in world coordinates, so no two
    meshes are identical, and an instanced node would carry one node's extras for many."""
    import subprocess
    import tempfile
    before = os.path.getsize(path)
    res = {"status": "skip", "before": before, "after": before, "why": ""}
    exe = exe or find_gltf_transform()
    if not exe:
        res["why"] = "no gltf-transform CLI (set GLTF_TRANSFORM= or install @gltf-transform/cli)"
        return res
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=600))
    fd, tmp = tempfile.mkstemp(suffix=".glb", dir=os.path.dirname(os.path.abspath(path)))
    os.close(fd)
    try:
        p = run([exe, "meshopt", path, tmp])
        if p.returncode != 0 or not os.path.getsize(tmp):
            res.update(status="fail", why="gltf-transform exited %s: %s"
                       % (p.returncode, ((p.stderr or p.stdout or "").strip().splitlines() or [""])[-1]))
            return res
        try:
            js_out, _ = read_glb(tmp)
        except (AssertionError, ValueError, struct.error) as e:
            res.update(status="fail", why="output is not a readable .glb (%s)" % e)
            return res
        js_in, _ = read_glb(path)
        if _node_identity(js_out) != _node_identity(js_in):
            res.update(status="fail", why="output lost or merged mesh nodes or their kind/level extras")
            return res
        after = os.path.getsize(tmp)
        if after >= before:
            res.update(status="skip", why="meshopt made it no smaller (%d -> %d bytes); raw kept" % (before, after))
            return res
        os.replace(tmp, path)
        res.update(status="ok", after=after)
        return res
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_nav(path, net, meta, levels, cameras=()):
    """What the viewer and a map need without the meshes: rooms (footprint, floor, top, level,
    spawn, notes), passages (name, level, ends, length), entrances, levels, origin."""
    ox, oy = net.origin
    rooms = []
    for r in net.rooms.values():
        rooms.append({"name": r.name, "level": r.level, "floor": _r(r.floor), "top": _r(r.top()),
                      "poly": [[_r(x - ox), _r(y - oy)] for x, y in r.poly],
                      "spawn": [_r(r.spawn()[0] - ox), _r(r.spawn()[1] - oy), _r(r.spawn()[2])],
                      "face": ([_r(r.portals[0]["at"][0] - ox), _r(r.portals[0]["at"][1] - oy)]
                               if r.portals else None),
                      "surface": r.surface, "props": r.props})
    passages = [{"name": p.name, "level": p.level, "length_m": round(p.length()),
                 "ends": [e[0] if e else None for e in p.ends], "width": p.width, "height": p.height,
                 "path": [[_r(x - ox), _r(y - oy), _r(z)] for x, y, z in p.path[::max(1, len(p.path) // 60)]]
                 + [[_r(p.path[-1][0] - ox), _r(p.path[-1][1] - oy), _r(p.path[-1][2])]],
                 "props": p.props} for p in net.passages]
    nav = {"meta": meta, "origin_en": list(net.origin), "levels": levels, "rooms": rooms,
           "passages": passages, "entrances": net.entrances(),
           "views": [{"name": c["name"], "eye": [_r(c["eye"][0] - ox), _r(c["eye"][1] - oy), _r(c["eye"][2])],
                      "target": [_r(c["target"][0] - ox), _r(c["target"][1] - oy), _r(c["target"][2])]}
                     for c in cameras]}
    with open(path, "w") as fh:
        json.dump(nav, fh, indent=1)
    return path


if __name__ == "__main__":
    print(__doc__)
