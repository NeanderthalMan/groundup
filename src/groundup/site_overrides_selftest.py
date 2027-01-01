#!/usr/bin/env python3
"""Selftest for art-direction overrides: weights, modes, scatter, layering and the manifest.

    python3 site_overrides_selftest.py

The grid half needs numpy and prints a SKIP line without it.
"""
import copy
import json
import os
import random
import struct
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import site_overrides as O  # noqa: E402
import site_scene_kit as K  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None
fails = []
NOTE = {"by": "the director", "why": "the wall must read"}
SQUARE = {"polygon": [[0, 0], [100, 0], [100, 100], [0, 100]]}


def check(cond, msg):
    if not cond:
        fails.append(msg)


def png(path, rows, filt=0, colour=0, depth=8):
    """A grey (or RGB) PNG with one filter type on every row."""
    ch = 3 if colour == 2 else 1
    bpp, raw, prev = ch * depth // 8, b"", None
    for r in rows:
        line = b"".join(bytes([v] * (depth // 8)) * ch for v in r)
        prev = prev or bytes(len(line))
        enc = bytearray()
        for i, x in enumerate(line):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            p = a + b - c
            pred = (0, a, b, (a + b) // 2, min((a, b, c), key=lambda q: (abs(p - q), (a, b, c).index(q))))[filt]
            enc.append((x - pred) & 255)
        raw, prev = raw + bytes([filt]) + bytes(enc), line
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), depth, colour, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def trees():
    s = K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), layers=("trees", "reeds"))
    rnd = random.Random(5)
    for _ in range(2000):
        u, v = rnd.uniform(-100, 200), rnd.uniform(-100, 200)
        s.tree(u, v, 0.0, rnd, group=[("oak", 1.0, (8, 12))]) if rnd.random() < 0.7 else s.reeds(u, v, 0.0, rnd)
    return s


def main():
    with tempfile.TemporaryDirectory() as tmp:
        def file(name, *notes):
            p = os.path.join(tmp, name)
            with open(p, "w") as fh:
                json.dump({"overrides": [dict(NOTE, **n) for n in notes]}, fh)
            return p

        # weights
        w = O.Where(dict(SQUARE, feather_m=10), tmp)
        check([w.at(50, 50), w.at(-1, 50), w.at(5, 50), w.at(95, 98)] == [1.0, 0.0, 0.5, 0.2], "a feathered square")
        img = [[(x * 37 + y * 91) % 256 for x in range(7)] for y in range(5)]
        for filt in range(5):
            for colour, depth in ((0, 8), (2, 8), (0, 16), (2, 16)):
                png(os.path.join(tmp, "m.png"), img, filt, colour, depth)
                got = O.read_grey(os.path.join(tmp, "m.png"))
                check(got == (7, 5, bytes(v for r in img for v in r)), "PNG filter %d colour %d depth %d" % (filt, colour, depth))
        m = O.Where({"mask": "m.png", "bounds": [0, 0, 70, 50]}, tmp)
        check(abs(m.at(5, 45) - img[0][0] / 255) < 1e-9 and abs(m.at(65, 5) - img[4][6] / 255) < 1e-9,
              "a mask's top row is north and its first column west")
        check(m.at(71, 5) == 0, "a mask is nothing outside its bounds")

        # refusals
        good = {"name": "a", "quantity": "cover", "mode": "set", "value": 0, "where": SQUARE}
        for bad in ({"by": ""}, {"why": None}, {"mode": "multiply"}, {"value": "x"}, {"where": {}}, {"colour": 1},
                    {"where": {"mask": "../m.png", "bounds": [0, 0, 1, 1]}}, {"where": {"mask": "m.png"}},
                    {"quantity": "community", "value": 3}, {"quantity": "scatter", "mode": "add"},
                    {"quantity": "scatter", "mode": "scale", "value": 2}, {"kinds": ["oak"]},
                    {"where": {"polygon": [[0, 0], [1, 1]]}}):
            try:
                O.load(file("bad.json", dict(good, **bad)))
                check(False, "an override refuses %s" % bad)
            except ValueError as exc:
                check("bad.json" in str(exc), "the refusal names the file: %s" % exc)

        # scatter: trees go from the square, the reeds and the rest stay, the same way every time
        site = file("site.json", {"name": "clear", "quantity": "scatter", "layer": "trees", "mode": "scale", "value": 0,
                                  "where": SQUARE})
        half = file("shot.json", {"name": "thin", "quantity": "scatter", "kinds": ["reeds"], "mode": "scale", "value": 0.5,
                                  "where": SQUARE})

        def inside(s, kind):
            return sum(1 for i, k in enumerate(s.kind) if s.kinds[k] == kind
                       and 0 < s.rows[8 * i] < 100 and 0 < s.rows[8 * i + 1] < 100)
        was, a, b = trees(), trees(), trees()
        ov = O.load(site)
        gone = ov.scatter(a)
        O.load(site).scatter(b)
        check(inside(was, "oak") == gone > 100 and inside(a, "oak") == 0, "the trees leave the square: %d" % gone)
        check(inside(a, "reeds") == inside(was, "reeds") and len(a.kind) == len(was.kind) - gone
              and sum(a.count) == len(a.kind), "nothing else goes")
        check(a.rows == b.rows and a.kind == b.kind, "a rebuild is identical")
        both = O.load(site, half)
        c = trees()
        both.scatter(c)
        check(inside(c, "oak") == 0 and 0.35 < inside(c, "reeds") / inside(was, "reeds") < 0.65,
              "the shot's file layers over the site's")
        man = both.manifest()
        check([(x["file"], x["name"], x["why"], x["by"]) for x in man]
              == [("site.json", "clear", NOTE["why"], NOTE["by"]), ("shot.json", "thin", NOTE["why"], NOTE["by"])]
              and man[0]["changed"] == {"items": gone}, "the manifest names every note: %s" % man)

        if np is None:
            print("SKIP the grid half: no numpy")
        else:
            grids(tmp, file, w, m)
    for m_ in fails:
        print("FAIL", m_[:500])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


def grids(tmp, file, poly, mask):
    rs = np.random.RandomState(1)
    E, N = rs.uniform(-20, 120, (30, 30)), rs.uniform(-20, 120, (30, 30))
    odd = O.Where({"polygon": [[0, 0], [100, 30], [20, 40], [90, 110], [-10, 90]], "feather_m": 4}, tmp)
    for w in (poly, mask, odd):
        g = w.grid(E, N)
        check(all(abs(g[i, j] - w.at(E[i, j], N[i, j])) < 1e-9 for i in range(30) for j in range(30)),
              "a grid's weights are the points' own")
    f = {"cover": np.full((20, 20), 0.5), "wear": np.zeros((20, 20)), "community": np.ones((20, 20))}
    png(os.path.join(tmp, "mud.png"), [[0, 255], [0, 255]])
    ov = O.load(file("s.json",
                     {"name": "bare", "quantity": "cover", "mode": "scale", "value": 0, "where": SQUARE},
                     {"name": "marsh", "quantity": "community", "mode": "set", "value": "marsh", "where": SQUARE},
                     {"name": "elsewhere", "quantity": "snow", "mode": "add", "value": 1, "where": SQUARE}),
                file("t.json", {"name": "mud", "quantity": "wear", "mode": "add", "value": 0.6,
                                "where": {"mask": "mud.png", "bounds": [0, 0, 190, 190]}},
                     {"name": "regrow", "quantity": "cover", "mode": "set", "value": 0.2, "where": SQUARE}))
    got = ov.fields(copy.deepcopy(f), 0.0, 0.0, 10.0, codes={"marsh": 9})
    check(got["cover"][5, 5] == 0.2 and got["cover"][15, 15] == 0.5, "the later file has the last word")
    check(got["community"][5, 5] == 9 and got["community"][15, 5] == 1, "a community is set by name")
    check(abs(got["wear"][5, 19] - 0.6) < 1e-9 and got["wear"][5, 0] == 0, "the mask raises wear in the east")
    check(all((got[k] == O.load(os.path.join(tmp, "s.json"), os.path.join(tmp, "t.json")).fields(
        copy.deepcopy(f), 0.0, 0.0, 10.0, codes={"marsh": 9})[k]).all() for k in f), "the grids rebuild identically")
    changed = {m["name"]: m["changed"] for m in ov.manifest()}
    check(changed["elsewhere"] == {} and changed["bare"]["cells"] > 90, "a note no layer read says so: %s" % changed)
    try:
        ov.fields({"community": np.ones((20, 20))}, 0, 0, 10.0, codes={"steppe": 1})
        check(False, "an unknown community is refused")
    except ValueError:
        pass


if __name__ == "__main__":
    sys.exit(main())
