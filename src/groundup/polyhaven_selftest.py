#!/usr/bin/env python3
"""Test for polyhaven.py and the kit's sky hook, offline (an injected fetcher).

    python3 polyhaven_selftest.py

Covers: an HDRI, a texture and a model selection; the md5 check; the cache reused only while
the sidecar's sha256 matches the bytes; a pin refusing drifted bytes; fetch_pinned reading a
warm cache with the network refused; a bad relative path refused; and site_scene_kit's
apply_sky leaving a flat run's spec.json untouched and writing world.hdri, the copied file and
the "Powered by Poly Haven" credit for a chosen sky.
"""
import hashlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import polyhaven as PH  # noqa: E402
import site_scene_kit as K  # noqa: E402

failed = 0


def check(name, ok):
    global failed
    print(("ok   " if ok else "FAIL ") + name)
    failed += not ok


def md5(b):
    return hashlib.md5(b).hexdigest()


SKY = b"#?RADIANCE fake sky bytes"
DIFF, ROUGH = b"diffuse-jpg", b"rough-jpg"
GLTF, BIN, TEX = b'{"asset":{}}', b"\x00bin", b"texjpg"
DL = "https://dl.polyhaven.org/file/ph-assets/"


def server(sky=SKY):
    files = {
        "/info/sky_a": {"type": 0, "name": "Sky A", "authors": {"A. Person": "All"},
                        "files_hash": "h1"},
        "/files/sky_a": {"hdri": {"1k": {"exr": {"url": DL + "HDRIs/exr/1k/sky_a_1k.exr",
                                                 "md5": md5(SKY), "size": len(SKY)}}},
                         "tonemapped": {"url": DL + "x.jpg"}},
        "/info/rock_t": {"type": 1, "name": "Rock T", "authors": {"B": "All"}},
        "/files/rock_t": {m: {"1k": {"jpg": {"url": DL + "T/rock_t_%s_1k.jpg" % m, "md5": md5(b),
                                             "size": len(b)}}}
                          for m, b in (("Diffuse", DIFF), ("Rough", ROUGH))},
        "/info/rock_m": {"type": 2, "name": "Rock M", "authors": {"C": "All"}},
        "/files/rock_m": {"gltf": {"1k": {"gltf": {
            "url": DL + "M/rock_m_1k.gltf", "md5": md5(GLTF), "size": len(GLTF),
            "include": {"rock_m.bin": {"url": DL + "M/rock_m.bin", "md5": md5(BIN), "size": len(BIN)},
                        "textures/rock_m_diff_1k.jpg": {"url": DL + "M/t.jpg", "md5": md5(TEX),
                                                        "size": len(TEX)}}}}}},
        "/info/evil": {"type": 2, "name": "Evil", "authors": {}},
        "/files/evil": {"gltf": {"1k": {"gltf": {"url": DL + "e.gltf", "include": {
            "../../escape.bin": {"url": DL + "e.bin"}}}}}},
    }
    blobs = {DL + "HDRIs/exr/1k/sky_a_1k.exr": sky, DL + "T/rock_t_Diffuse_1k.jpg": DIFF,
             DL + "T/rock_t_Rough_1k.jpg": ROUGH, DL + "M/rock_m_1k.gltf": GLTF,
             DL + "M/rock_m.bin": BIN, DL + "M/t.jpg": TEX}
    calls = []

    def get(url):
        calls.append(url)
        if url.startswith(PH.API):
            key = url[len(PH.API):]
            if key not in files:
                e = OSError("404")
                e.code = 404
                raise e
            return json.dumps(files[key]).encode()
        return blobs[url]
    return get, calls


def refuse(url):
    raise AssertionError("network used: %s" % url)


with tempfile.TemporaryDirectory() as tmp:
    cache = os.path.join(tmp, "cache")
    pins = os.path.join(tmp, "pins.json")
    get, calls = server()

    rec = PH.fetch("sky_a", cache=cache, get=get)
    f = rec["files"][0]
    check("hdri: one exr file, sha256 of its bytes", rec["kind"] == "hdri" and len(rec["files"]) == 1
          and f["sha256"] == hashlib.sha256(SKY).hexdigest())
    side = json.load(open(f["path"] + ".json"))
    check("hdri: sidecar holds id, url, licence, sha256",
          side["id"] == "sky_a" and side["url"].endswith("sky_a_1k.exr")
          and side["licence"] == "CC0-1.0" and side["sha256"] == f["sha256"])
    check("hdri: credit says Powered by Poly Haven", "Powered by Poly Haven" in side["credit"]
          and "A. Person" in side["credit"])

    n = len(calls)
    PH.fetch("sky_a", cache=cache, get=get)
    check("cache: second fetch downloads no file bytes",
          all(c.startswith(PH.API) for c in calls[n:]))

    with open(f["path"], "wb") as fh:
        fh.write(b"tampered")
    n = len(calls)
    PH.fetch("sky_a", cache=cache, get=get)
    check("cache: tampered bytes are fetched again",
          any(c.endswith("sky_a_1k.exr") for c in calls[n:])
          and open(f["path"], "rb").read() == SKY)

    t = PH.fetch("rock_t", cache=cache, get=get)
    check("texture: default maps present on the asset only (Diffuse, Rough)",
          [x["name"] for x in t["files"]] == ["rock_t_Diffuse_1k.jpg", "rock_t_Rough_1k.jpg"])
    try:
        PH.fetch("rock_t", maps=["nor_gl"], cache=cache, get=get)
        check("texture: a missing map is refused", False)
    except PH.BadRequest:
        check("texture: a missing map is refused", True)

    m = PH.fetch("rock_m", cache=cache, get=get)
    check("model: gltf plus its includes, subfolder kept",
          sorted(x["name"] for x in m["files"]) == ["rock_m.bin", "rock_m_1k.gltf",
                                                    "textures/rock_m_diff_1k.jpg"]
          and os.path.isfile(os.path.join(cache, "rock_m", "1k", "textures", "rock_m_diff_1k.jpg")))
    try:
        PH.fetch("evil", cache=os.path.join(tmp, "c2"), get=get)
        check("model: an include path leaving the folder is refused", False)
    except PH.BadRequest:
        check("model: an include path leaving the folder is refused", True)

    try:
        PH.fetch("nope", cache=cache, get=get)
        check("unknown id: BadRequest (exit 2)", False)
    except PH.BadRequest as e:
        check("unknown id: BadRequest (exit 2)", e.code == 2)

    bad_get, _ = server(sky=b"corrupt in transit")
    try:
        PH.fetch("sky_a", cache=os.path.join(tmp, "c3"), get=bad_get)
        check("md5: a download that disagrees with Poly Haven's md5 is refused", False)
    except PH.PolyHavenError:
        check("md5: a download that disagrees with Poly Haven's md5 is refused",
              not os.path.exists(os.path.join(tmp, "c3", "sky_a", "1k", "sky_a_1k.exr")))

    PH.pin_asset("sky_a", purpose="test", pins_path=pins, cache=cache, get=get)
    row = PH.load_pins(pins)["sky_a@1k"]
    check("pin: row records files and sha256s", row["files"] == {
        "sky_a_1k.exr": hashlib.sha256(SKY).hexdigest()} and row["for"] == "test")

    warm = PH.fetch_pinned("sky_a@1k", pins_path=pins, cache=cache, get=refuse)
    check("fetch_pinned: a warm cache needs no network", warm["files"][0]["sha256"]
          == row["files"]["sky_a_1k.exr"])

    drift_get, _ = server(sky=b"Poly Haven re-uploaded it")
    # the API's md5 follows the new bytes, as a real re-upload would
    def drift(url, _g=drift_get):
        if url.endswith("/files/sky_a"):
            d = json.loads(_g(url))
            d["hdri"]["1k"]["exr"].update(md5=md5(b"Poly Haven re-uploaded it"),
                                          size=len(b"Poly Haven re-uploaded it"))
            return json.dumps(d).encode()
        return _g(url)
    try:
        PH.fetch_pinned("sky_a@1k", pins_path=pins, cache=os.path.join(tmp, "c4"), get=drift)
        check("pin: drifted bytes are refused (exit 3)", False)
    except PH.PinMismatch as e:
        check("pin: drifted bytes are refused (exit 3)", e.code == 3)

    try:
        PH.fetch_pinned("other@1k", pins_path=pins, cache=cache, get=refuse)
        check("fetch_pinned: an unpinned key is refused", False)
    except PH.BadRequest:
        check("fetch_pinned: an unpinned key is refused", True)

    # ── the kit's sky hook ──
    out = os.path.join(tmp, "out")
    os.makedirs(os.path.join(out, "before"))
    base = {"meta": {"notes": ["n"]}, "world": {"color": "#b8c3c6", "strength": 0.45}}
    for p in (os.path.join(out, "spec.json"), os.path.join(out, "before", "spec.json")):
        with open(p, "w") as fh:
            json.dump(base, fh)
    flat_bytes = open(os.path.join(out, "spec.json"), "rb").read()
    P = K.SceneParams([K.sky_param(("sky_a",))])
    check("kit: a flat run writes nothing", K.apply_sky(out, P) == []
          and open(os.path.join(out, "spec.json"), "rb").read() == flat_bytes)
    P.override(["sky=sky_a"])
    fetch = lambda key: PH.fetch_pinned(key, pins_path=pins, cache=cache, get=refuse)  # noqa: E731
    done = K.apply_sky(out, P, fetch=fetch)
    spec = json.load(open(os.path.join(out, "before", "spec.json")))
    h = spec["world"]["hdri"]
    check("kit: every spec.json under OUT gets world.hdri", len(done) == 2
          and h["file"] == "assets/sky_a_1k.exr" and h["sha256"] == row["files"]["sky_a_1k.exr"])
    check("kit: the HDRI is copied into the spec's own folder",
          open(os.path.join(out, "before", "assets", "sky_a_1k.exr"), "rb").read() == SKY)
    check("kit: the credit is in meta.notes and meta.credits",
          any("Powered by Poly Haven" in n for n in spec["meta"]["notes"])
          and spec["meta"]["credits"] == [h["credit"]])
    check("kit: the flat colour is kept for a fallback", spec["world"]["color"] == "#b8c3c6")
    try:
        K.SceneParams([K.sky_param(("sky_a",))]).override(["sky=unpinned"])
        check("kit: a sky not offered is refused", False)
    except K.ParamError:
        check("kit: a sky not offered is refused", True)

if os.path.exists(PH.PINS):                       # the caller's table, when the project has one
    real = PH.load_pins()
    check("committed pins: every row is a CC0 Poly Haven asset with sha256s and a purpose",
          bool(real) and all(r["licence"] == "CC0-1.0" and r["page"].startswith("https://polyhaven.com/a/")
                             and r["files"] and all(len(s) == 64 for s in r["files"].values())
                             and r.get("for") for r in real.values()))
else:
    print("SKIP committed pins: no %s in this project" % os.path.basename(PH.PINS))

print("%d failed" % failed if failed else "all passed")
sys.exit(1 if failed else 0)
