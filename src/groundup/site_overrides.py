"""Art direction that survives a rebuild: a file of notes, each changing one thing in one place.

    ov = site_overrides.load("site_overrides.json", "shot_010_overrides.json")
    ov.fields({"cover": cover, "community": community}, x0, y0, step, codes={"steppe": 3})
    ov.scatter(scat)                          # a site_scene_kit.ScatterOut, before its write()
    spec["overrides"] = ov.manifest()

"Clear the trees off that slope" and "more mud by the gate" are notes about a place in the scene,
so they are written as data beside the job and applied on every build, in order: the site's file,
then the shot's on top of it. An overrides file is

    {"overrides": [
      {"name": "clear_the_slope", "quantity": "scatter", "layer": "trees", "mode": "scale", "value": 0,
       "where": {"polygon": [[120, 40], [260, 60], [240, 190]], "feather_m": 15},
       "by": "the director", "why": "the wall must read from the road"},
      {"name": "gate_mud", "quantity": "wear", "mode": "add", "value": 0.6,
       "where": {"mask": "gate_mud.png", "bounds": [-40, -40, 40, 40]}, "by": "...", "why": "..."}]}

``quantity`` is the name of a field (community, cover, wear, or a ground material as
``ground.<name>``) or ``scatter``. ``mode`` is set, scale or add, and ``where`` gives each point a
weight from 0 to 1, so an edge can be soft:

    set     old + (value - old) x weight
    scale   old x (1 + (value - 1) x weight)
    add     old + value x weight

A community is a name, so it can only be ``set``, where the weight is a half or more. Scatter can
only be thinned (``scale`` by 0..1, or ``set`` 0), for some ``kinds`` or a ``layer`` or all of it:
which items go is decided by where each stands, so the same ones go every time. To grow more, raise
``cover``.

``where`` is a polygon ([e, n] corners in the scene's frame, ``feather_m`` the width of the ramp
inside its edge) or a mask, a grey PNG beside the file: white is 1, its top row is the north edge
of ``bounds`` [e0, n0, e1, n1], and it is 0 outside them. ``by`` and ``why`` are required.

Plain Python; ``fields`` works on numpy arrays.
"""
import hashlib
import json
import math
import os
import struct
import zlib

MODES = ("set", "scale", "add")
KEYS = {"name", "quantity", "mode", "value", "where", "by", "why", "kinds", "layer"}


def read_grey(path):
    """(width, height, bytes) of a PNG as 8-bit grey, rows from the top. 8- and 16-bit grey, RGB
    and either with alpha (ignored); not interlaced or palette images."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("%s is not a PNG" % path)
    at, idat, head = 8, [], None
    while at + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + n]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        at += n + 12
    w, h, depth, colour, _, _, lace = head
    if depth not in (8, 16) or colour not in (0, 2, 4, 6) or lace:
        raise ValueError("%s: a mask must be 8- or 16-bit grey or RGB, not interlaced or palette" % path)
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[colour]
    bpp = ch * depth // 8
    raw, stride, prev, out = zlib.decompress(b"".join(idat)), w * bpp, bytearray(w * bpp), bytearray()
    for y in range(h):
        f, row = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride if f else 0):
            a = row[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                add = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else:
                add = (0, a, b, (a + b) // 2)[f]
            row[i] = (row[i] + add) & 255
        hi = depth // 8                                     # a 16-bit sample's first byte is its 8-bit value
        out += (bytes(row[0::bpp]) if ch < 3 else
                bytes((299 * r + 587 * g + 114 * b + 500) // 1000
                      for r, g, b in zip(row[0::bpp], row[hi::bpp], row[2 * hi::bpp])))
        prev = row
    return w, h, bytes(out)


class Where:
    """A polygon or a mask as a weight, 0 to 1, at a point (``at``) or over a grid (``grid``)."""

    def __init__(self, where, folder):
        self.mask = self.ring = None
        if not isinstance(where, dict) or ("polygon" in where) == ("mask" in where):
            raise ValueError("where needs a polygon or a mask")
        known = {"polygon", "feather_m"} if "polygon" in where else {"mask", "bounds"}
        if set(where) - known:
            raise ValueError("where does not read %s" % ", ".join(sorted(set(where) - known)))
        if "polygon" in where:
            self.ring = [(float(e), float(n)) for e, n in where["polygon"]]
            self.feather = float(where.get("feather_m", 0.0))
            if len(self.ring) < 3 or self.feather < 0:
                raise ValueError("a polygon needs three corners and a feather of 0 or more")
            es, ns = zip(*self.ring)
            self.bounds, self.sha = (min(es), min(ns), max(es), max(ns)), None
            return
        name = where["mask"]
        path = os.path.realpath(os.path.join(folder, name))
        if os.path.isabs(name) or not path.startswith(os.path.realpath(folder) + os.sep):
            raise ValueError("a mask sits beside its overrides file, not at %r" % name)
        b = where.get("bounds")
        if not (isinstance(b, list) and len(b) == 4 and b[0] < b[2] and b[1] < b[3]):
            raise ValueError("a mask needs bounds [e0, n0, e1, n1]")
        self.bounds, self.mask = tuple(map(float, b)), read_grey(path)
        with open(path, "rb") as fh:
            self.sha = hashlib.sha256(fh.read()).hexdigest()

    def at(self, e, n):
        e0, n0, e1, n1 = self.bounds
        if not (e0 <= e <= e1 and n0 <= n <= n1):
            return 0.0
        if self.mask:
            w, h, px = self.mask
            x = min(w - 1.0, max(0.0, (e - e0) / (e1 - e0) * w - 0.5))
            y = min(h - 1.0, max(0.0, (n1 - n) / (n1 - n0) * h - 0.5))
            i, j = min(int(x), max(0, w - 2)), min(int(y), max(0, h - 2))
            i1, j1, fx, fy = min(i + 1, w - 1), min(j + 1, h - 1), x - i, y - j
            top = px[j * w + i] * (1 - fx) + px[j * w + i1] * fx
            low = px[j1 * w + i] * (1 - fx) + px[j1 * w + i1] * fx
            return (top * (1 - fy) + low * fy) / 255.0
        hit, near = False, float("inf")
        for (ae, an), (be, bn) in zip(self.ring, self.ring[1:] + self.ring[:1]):
            if (an > n) != (bn > n) and e < (be - ae) * (n - an) / (bn - an) + ae:
                hit = not hit
            de, dn = be - ae, bn - an
            t = max(0.0, min(1.0, ((e - ae) * de + (n - an) * dn) / (de * de + dn * dn or 1.0)))
            near = min(near, math.hypot(e - ae - t * de, n - an - t * dn))
        if not hit:
            return 0.0
        return min(1.0, near / self.feather) if self.feather else 1.0

    def grid(self, E, N):
        """``at`` over numpy arrays of easts and norths."""
        import numpy as np
        e0, n0, e1, n1 = self.bounds
        box = (E >= e0) & (E <= e1) & (N >= n0) & (N <= n1)
        out = np.zeros(E.shape)
        e, n = E[box], N[box]
        if self.mask:
            w, h, px = self.mask
            a = np.frombuffer(px, np.uint8).reshape(h, w).astype(float)
            x = np.clip((e - e0) / (e1 - e0) * w - 0.5, 0, w - 1.0)
            y = np.clip((n1 - n) / (n1 - n0) * h - 0.5, 0, h - 1.0)
            i, j = np.minimum(x.astype(int), max(0, w - 2)), np.minimum(y.astype(int), max(0, h - 2))
            i1, j1, fx, fy = np.minimum(i + 1, w - 1), np.minimum(j + 1, h - 1), x - i, y - j
            out[box] = ((a[j, i] * (1 - fx) + a[j, i1] * fx) * (1 - fy)
                        + (a[j1, i] * (1 - fx) + a[j1, i1] * fx) * fy) / 255.0
            return out
        hit, near = np.zeros(e.shape, bool), np.full(e.shape, np.inf)
        for (ae, an), (be, bn) in zip(self.ring, self.ring[1:] + self.ring[:1]):
            if an != bn:
                hit ^= ((an > n) != (bn > n)) & (e < (be - ae) * (n - an) / (bn - an) + ae)
            de, dn = be - ae, bn - an
            t = np.clip(((e - ae) * de + (n - an) * dn) / (de * de + dn * dn or 1.0), 0, 1)
            near = np.minimum(near, np.hypot(e - ae - t * de, n - an - t * dn))
        out[box] = np.where(hit, np.minimum(1.0, near / self.feather) if self.feather else 1.0, 0.0)
        return out


def combine(old, weight, mode, value):
    """The three modes, on numbers or arrays alike."""
    if mode == "set":
        return old + (value - old) * weight
    if mode == "scale":
        return old * (1.0 + (value - 1.0) * weight)
    return old + value * weight


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class Overrides:
    """Every note of the files, in order, and a record of what each one changed."""

    def __init__(self, files=()):
        self.items, seen = [], set()
        for path in files:
            with open(path, "rb") as fh:
                raw = fh.read()
            doc = json.loads(raw)
            if not isinstance(doc, dict) or not isinstance(doc.get("overrides"), list):
                raise ValueError("%s: an overrides file is {\"overrides\": [...]}" % path)
            for o in doc["overrides"]:
                who = "%s, override %s" % (os.path.basename(path), o.get("name") or "?")
                try:
                    self._check(o)
                    where = Where(o["where"], os.path.dirname(os.path.abspath(path)))
                except (ValueError, TypeError, KeyError) as exc:
                    raise ValueError("%s: %s" % (who, exc)) from None
                key = (path, o["name"])
                if key in seen:
                    raise ValueError("%s: the name is used twice" % who)
                seen.add(key)
                self.items.append({"o": o, "where": where, "file": os.path.basename(path),
                                   "sha": hashlib.sha256(raw).hexdigest(), "changed": {}})

    @staticmethod
    def _check(o):
        if set(o) - KEYS:
            raise ValueError("does not read %s" % ", ".join(sorted(set(o) - KEYS)))
        for k in ("name", "quantity", "by", "why"):
            if not isinstance(o.get(k), str) or not o[k].strip():
                raise ValueError("needs a %s" % k)
        if o.get("mode") not in MODES:
            raise ValueError("mode must be one of %s" % ", ".join(MODES))
        q, mode, v = o["quantity"], o["mode"], o.get("value")
        if "where" not in o:
            raise ValueError("needs a where")
        if q == "community":
            if mode != "set" or not isinstance(v, str):
                raise ValueError("a community can only be set, to a community's key")
        elif not _number(v):
            raise ValueError("value must be a number")
        if q == "scatter":
            if not (mode == "scale" and 0 <= v <= 1 or mode == "set" and v == 0):
                raise ValueError("scatter can only be thinned: scale by 0 to 1, or set 0 (raise cover to grow more)")
        elif "kinds" in o or "layer" in o:
            raise ValueError("kinds and layer are for scatter")

    def __bool__(self):
        return bool(self.items)

    def fields(self, fields, x0, y0, step, codes=None, to_en=None, limits=None):
        """Apply to the numpy grids in ``fields`` ({quantity: [row, col] array}), in place. Cell
        (0, 0) is centred on x0, y0; ``to_en(x, y)`` takes grids of the run's metres to the scene's
        frame (default: the same). ``codes`` is {community key: code}. Results are held to
        ``limits`` ({quantity: (low, high)}), 0 to 1 unless told otherwise. Returns ``fields``."""
        import numpy as np
        for shape in sorted({a.shape for k, a in fields.items() if any(i["o"]["quantity"] == k for i in self.items)}):
            y, x = np.mgrid[0:shape[0], 0:shape[1]] * float(step)
            E, N = (to_en or (lambda u, v: (u, v)))(x + x0, y + y0)
            self.points({k: a for k, a in fields.items() if a.shape == shape}, E, N, codes, limits)
        return fields

    def points(self, fields, E, N, codes=None, limits=None):
        """The same for arrays of values at the scene's easts ``E`` and norths ``N``, in place."""
        import numpy as np
        for it in self.items:
            q = it["o"]["quantity"]
            a = fields.get(q)
            if a is None:
                continue
            w = it["where"].grid(E, N)
            if q == "community":
                if it["o"]["value"] not in (codes or {}):
                    raise ValueError("override %s: no community %r here (known: %s)"
                                     % (it["o"]["name"], it["o"]["value"], ", ".join(sorted(codes or {}))))
                new = np.where(w >= 0.5, codes[it["o"]["value"]], a)
            else:
                lo, hi = (limits or {}).get(q, (0.0, 1.0))
                new = np.where(w > 0, np.clip(combine(a, w, it["o"]["mode"], it["o"]["value"]), lo, hi), a)
            it["changed"]["cells"] = it["changed"].get("cells", 0) + int((new != a).sum())
            a[...] = new
        return fields

    def scatter(self, scat):
        """Thin a ScatterOut in place, before it is written. Returns how many items went."""
        import site_scene_kit as K
        before = len(scat.kind)
        for it in self.items:
            o = it["o"]
            if o["quantity"] != "scatter":
                continue
            bad = set(o.get("kinds") or ()) - set(scat.kinds)
            if bad or ("layer" in o and o["layer"] not in K.SCATTER_LAYERS):
                raise ValueError("override %s: no scatter %s" % (o["name"], ", ".join(sorted(bad)) or o["layer"]))
            keep_kind = [not ((not o.get("kinds") or k in o["kinds"])
                              and ("layer" not in o or K.SCATTER_KINDS[k][0] == o["layer"])) for k in scat.kinds]
            rows, kinds, gone = scat.rows[:0], scat.kind[:0], 0
            for i, k in enumerate(scat.kind):
                row = scat.rows[8 * i:8 * i + 8]
                share = 1.0 if keep_kind[k] else combine(1.0, it["where"].at(row[0], row[1]), o["mode"], o["value"])
                if share < 1.0:
                    # the item's own number, from where it stands and this note's name
                    h = hashlib.sha256(struct.pack("<ffB", row[0], row[1], k) + o["name"].encode()).digest()
                    if int.from_bytes(h[:4], "big") / 2.0 ** 32 >= share:
                        gone += 1
                        scat.count[k] -= 1
                        continue
                rows.extend(row)
                kinds.append(k)
            scat.rows, scat.kind = rows, kinds
            it["changed"]["items"] = it["changed"].get("items", 0) + gone
        return before - len(scat.kind)

    def manifest(self):
        """What a build's spec records: every note in the order applied, who asked and why, its
        file's sha256, and what it changed. ``changed`` empty means no layer of this build read it."""
        return [dict({k: it["o"][k] for k in ("name", "quantity", "mode", "value", "by", "why", "kinds", "layer")
                      if k in it["o"]}, file=it["file"], file_sha256=it["sha"], changed=it["changed"],
                     **({"mask_sha256": it["where"].sha} if it["where"].sha else {})) for it in self.items]


def load(*files):
    """The notes of each file in turn: the site's, then the shot's."""
    return Overrides([f for f in files if f])
