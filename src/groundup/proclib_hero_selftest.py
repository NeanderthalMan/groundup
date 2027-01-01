#!/usr/bin/env python3
"""Selftest for hero trees: growth, bark, leaves, the bake record, and the swap by distance.

    python3 proclib_hero_selftest.py

Offline: small images drawn here stand in for the downloaded maps. Needs numpy; the bake and the
render need Blender ($BLENDER), and print a SKIP line without it.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib_hero as H  # noqa: E402
import site_credits  # noqa: E402
import site_scene_kit as K  # noqa: E402

np = H.np
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


def png(path, grey):
    a = (np.clip(grey, 0, 1)[::-1] * 255).astype("u1")
    raw = b"".join(b"\0" + np.repeat(r[:, None], 3, 1).tobytes() for r in a)
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", a.shape[1], a.shape[0], 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def atlas(n=192):
    """Six ellipses, three by two, where the leaves of an atlas would be."""
    y, x = np.mgrid[0:n, 0:n]
    u, v = (x % (n // 3)) / (n / 3.0) - 0.5, (y % (n // 2)) / (n / 2.0) - 0.5
    return ((u / 0.3) ** 2 + (v / 0.42) ** 2 < 1).astype(float)


def main():
    if np is None:
        print("SKIP: no numpy")
        return 0
    P = dict(H.HEROES["oak"], points=2500, clear_m=0.7)
    for part in ("bark", "leaf"):
        for role, (name, pin) in H.HEROES["oak"][part]["maps"].items():
            check(len(pin or "") == 64, "%s %s is pinned" % (part, role))
    t, again, other = H.grow(P, 3), H.grow(P, 3), H.grow(P, 4)
    n = len(t["p"])
    check(n > 800 and np.array_equal(t["p"], again["p"]) and not np.array_equal(t["p"][:500], other["p"][:500]), "a seed is a tree: %d" % n)
    check((t["parent"][1:] < np.arange(1, n)).all() and (t["r"][1:] <= t["r"][t["parent"][1:]] + 1e-12).all(), "limbs thin outward")
    check(abs(t["r"][0] - t["trunk_r"]) < 1e-6 and 0.8 * t["height"] < t["p"][:, 2].max() < 1.1 * t["height"], "the girth and height asked for")
    check(sum(len(c) - 1 for c in H.chains(t)) == n - 1, "every joint is in one limb")
    y, x = np.mgrid[0:64, 0:64] / 64.0
    V, F, UV = H.wood(t, P["bark"], 0.5 + 0.5 * np.sin(2 * np.pi * 8 * x), 0.03, 3)
    check(np.isfinite(V).all() and F.max() == len(V) - 1 and len(UV) == 4 * len(F), "the bark is whole")
    flat = H.wood(t, dict(P["bark"], depth_m=0.0), np.zeros((4, 4)), 0.03, 3)[0]
    push = np.linalg.norm(V - flat, axis=1)
    check(0.01 < push.max() < 0.03, "its furrows are in the mesh: %s" % push.max())
    shapes = H.leaf_shapes(atlas(), (3, 2), [0, 4])
    for v, f, uv in shapes:
        check(0.3 < np.ptp(v[:, 0]) < 0.9 and abs(np.ptp(v[:, 1]) - 1) < 0.05 and 0 <= uv.min() and uv.max() <= 1, "a leaf is as wide as its picture: %s" % np.ptp(v[:, 0]))
    check(shapes[0][2][:, 1].min() > 0.5 > shapes[1][2][:, 1].max(), "the atlas is read from its top left")
    V, F, UV = H.foliage(t, P, shapes, 400, 3)
    gap = min(np.linalg.norm(t["p"] - V[0], axis=1))
    check(len(F) == 400 * len(shapes[0][1]) and gap < 0.3, "leaves sit on twigs: %s" % gap)

    exe = K.find_blender()
    if not exe:
        print("SKIP the bake and the render: no Blender (set $BLENDER)")
        return finish()
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib")

        def stand_in(P_, out):
            os.makedirs(out, exist_ok=True)
            rec = {}
            for part in ("bark", "leaf"):
                rec[part] = {"id": part + "_test", "licence": "CC0-1.0", "page": "p", "credit": part + " by a test", "maps": {}}
                for role in P_[part]["maps"]:
                    png(os.path.join(out, "%s_%s.png" % (part, role)), atlas() if role == "opacity" else 0.5 + 0.4 * np.sin(40 * x))
                    rec[part]["maps"][role] = {"file": "textures/%s_%s.png" % (part, role), "sha256": "0"}
            return rec
        H.textures = stand_in
        a = H.bake("oak", 1, lib, budget=500000)
        sha = a["glb_sha256"]
        check(H.bake("oak", 1, lib, budget=500000)["glb_sha256"] == sha, "two bakes write the same bytes")
        check(60000 < a["tris"] <= 500000 and a["tris"] == a["tris_bark"] + a["tris_leaf"], "the record has its triangles, under budget: %s" % a["tris"])
        check(a["bark"]["licence"] == a["leaf"]["licence"] == "CC0-1.0" and "GENERATED" in a["licence"], "and its textures' licences")
        try:
            H.bake("fir", 1, lib)
            check(False, "an unknown preset is refused")
        except ValueError:
            pass
        d = os.path.join(tmp, "job")
        os.makedirs(d)
        for f, arr in (("h.f32", np.zeros(9, "<f4")), ("z.u8", np.zeros(9, "u1")), ("sk.u8", np.zeros(1, "u1")),
                       ("s.f32", np.array([[0, 0, 0, 9, 9, 14, 1, 0]], "<f4"))):
            arr.tofile(os.path.join(d, f))
        kinds = [{"name": "oak", "layer": "trees", "shape": "broadleaf", "material": "timber", "material2": "tree", "count": 1}]
        check(K.hero_attach(kinds, d, lib, {"oak": "oak"}, near_m=30.0) == 1, "the kind has a hero")
        for want in ({"oak": "elm"}, {"yew": "oak"}):
            try:
                K.hero_attach(json.loads(json.dumps(kinds)), d, lib, want)
                check(False, "hero_attach refuses %s" % want)
            except ValueError:
                pass
        spec = {"meta": {"place": "t", "commit": "t", "rebuild": "", "frame": ""}, "sea": False, "sun": {"azimuth_deg": 200, "elevation_deg": 40},
                "terrain": {"nu": 3, "nv": 3, "u0": -200, "v0": -200, "step": 200, "u_axis_en": [1, 0], "v_axis_en": [0, 1],
                            "heights": "h.f32", "zones": "z.u8", "source": "t"},
                "scatter": {"rows": "s.f32", "kinds_file": "sk.u8", "stride": 8, "count": 1, "kinds": kinds, "layers": {"trees": True}, "source": "t"},
                "render": {"engine": "CYCLES", "samples": 4, "resolution": [96, 96]},
                "cameras": [{"name": "near", "eye": [0, -20, 7], "target": [0, 0, 7], "lens": 30},
                            {"name": "far", "eye": [0, -60, 7], "target": [0, 0, 7], "lens": 90}]}

        def shoot(s, out):
            with open(os.path.join(d, "spec.json"), "w") as fh:
                json.dump(s, fh)
            p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.join(HERE, "site_scene_blender.py"),
                                "--", d, "--out", out], capture_output=True, text=True, errors="replace")
            check(p.returncode == 0, "the job renders: %s" % (p.stdout + p.stderr)[-900:])
            # the image data alone: Blender writes the time into a PNG's text
            got = []
            for c in ("near", "far"):
                b = open(os.path.join(out, "render_%s.png" % c), "rb").read() if p.returncode == 0 else b""
                at, data = 8, b""
                while at < len(b):
                    size, kind = struct.unpack(">I4s", b[at:at + 8])
                    data += b[at + 8:at + 8 + size] if kind == b"IDAT" else b""
                    at += 12 + size
                got.append(data)
            return got
        hero = shoot(spec, os.path.join(tmp, "r1"))
        acc = site_credits.account(d)
        check(not acc["problems"] and {"bark_test", "leaf_test"} <= {r["name"] for r in acc["third_party"]}, "its textures are in the credits: %s" % acc["problems"])
        plain = json.loads(json.dumps(spec))
        del plain["scatter"]["kinds"][0]["hero"]
        was = shoot(plain, os.path.join(tmp, "r2"))
        check(hero[0] != was[0], "near the camera the hero is drawn")
        check(hero[1] == was[1], "past near_m the kind is drawn as before")
    return finish()


def finish():
    for m in fails:
        print("FAIL", m[:1100])
    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
