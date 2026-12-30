#!/usr/bin/env python3
"""Test for ambientcg.py, the kit's pbr hook and the pinned-asset licence gate, offline.

    python3 ambientcg_selftest.py

An injected fetcher serves a trimmed copy of ambientCG's real v2 answer for Rock030
(data/fixtures/ambientcg_rock030.json) and a zip built here, so nothing touches the network.
Covers: only the asked-for image maps extracted (never the zip's .blend, never a member with a
path); the size check; the cache reused only while sidecars match; a pin refusing a changed zip
and a tampered cached map; fetch_pinned reading a warm cache with the network refused; a bad map
name refused; meshes.pinned_asset_problems refusing a NonCommercial, a CC-BY without credit and
an unhashed file; and site_scene_kit's apply_pbr leaving a flat run's spec.json untouched, and
writing spec["pbr"], the copied maps and the credit for a chosen material.
"""
import io
import json
import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ambientcg as AC  # noqa: E402
import meshes  # noqa: E402
import site_scene_kit as K  # noqa: E402

FIXTURE = os.path.join(HERE, "data", "fixtures", "ambientcg_rock030.json")
failed = 0


def check(name, ok):
    global failed
    print(("ok   " if ok else "FAIL ") + name)
    failed += not ok


def raises(fn, exc):
    try:
        fn()
    except exc as e:
        return e
    return None


MAPS = {"Color": b"colour-jpg", "NormalGL": b"normal-jpg", "Roughness": b"rough-jpg",
        "NormalDX": b"dx-jpg", "Displacement": b"disp-jpg"}


def make_zip(colour=b"colour-jpg", evil=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for m, b in MAPS.items():
            z.writestr("Rock030_1K-JPG_%s.jpg" % m, colour if m == "Color" else b)
        z.writestr("Rock030_1K-JPG.blend", b"BLENDER-v300 not to be written")
        z.writestr("Rock030_1K-JPG.mtlx", b"<materialx/>")
        if evil:
            z.writestr("../Rock030_1K-JPG_Color.jpg", b"escape")
    return buf.getvalue()


def server(zip_bytes):
    with open(FIXTURE, encoding="utf-8") as fh:
        answer = json.load(fh)
    dl = answer["foundAssets"][0]["downloadFolders"]["default"]["downloadFiletypeCategories"]["zip"]["downloads"]
    for d in dl:
        if d["attribute"] == "1K-JPG":
            d["size"] = len(zip_bytes)
    calls = []

    def get(url):
        calls.append(url)
        if url.startswith(AC.API):
            return json.dumps(answer).encode()
        if url.endswith("Rock030_1K-JPG.zip"):
            return zip_bytes
        raise OSError("no such url in the test server: %s" % url)
    return get, calls


def refuse(url):
    raise AssertionError("network refused: %s" % url)


with tempfile.TemporaryDirectory() as tmp:
    cache = os.path.join(tmp, "cache")
    pins = os.path.join(tmp, "pins.json")
    z = make_zip()
    get, calls = server(z)

    # ── the fetch ──
    rec = AC.fetch("Rock030", cache=cache, get=get)
    root = os.path.join(cache, "Rock030", "1K-JPG")
    on_disk = sorted(f for f in os.listdir(root) if not f.endswith(".json"))
    check("fetch extracts the three default maps and nothing else", on_disk == [
        "Rock030_1K-JPG_Color.jpg", "Rock030_1K-JPG_NormalGL.jpg", "Rock030_1K-JPG_Roughness.jpg"])
    check("the zip's .blend is never written", not any(f.endswith(".blend") for f in os.listdir(root)))
    check("roles are colour, normal, roughness",
          [f["role"] for f in rec["files"]] == ["color", "normal", "roughness"])
    side = json.load(open(os.path.join(root, "Rock030_1K-JPG_Color.jpg.json")))
    check("a sidecar records CC0, the map's sha256 and the zip's",
          side["licence"] == "CC0-1.0" and side["sha256"] == AC.PH.sha256_bytes(b"colour-jpg")
          and side["zip_sha256"] == AC.PH.sha256_bytes(z))
    n = len(calls)
    AC.fetch("Rock030", cache=cache, get=get)
    check("a second fetch reuses the cache (no zip download)",
          not any(u.endswith(".zip") for u in calls[n:]))

    # ── refusals ──
    e = raises(lambda: AC.fetch("Rock030", maps=["Sparkle"], cache=os.path.join(tmp, "c2"), get=get),
               AC.BadRequest)
    check("an unknown map name is refused", e is not None)
    g2, _ = server(make_zip())
    short = lambda u: g2(u)[:-1] if u.endswith(".zip") else g2(u)  # noqa: E731
    e = raises(lambda: AC.fetch("Rock030", cache=os.path.join(tmp, "c3"), get=short), AC.AmbientCGError)
    check("a zip whose size differs from the API's is refused", e is not None and "bytes" in str(e))
    ge, _ = server(make_zip(evil=True))
    AC.fetch("Rock030", cache=os.path.join(tmp, "c4"), get=ge)
    check("a member with a path is never extracted",
          not os.path.exists(os.path.join(tmp, "c4", "Rock030", "Rock030_1K-JPG_Color.jpg")))
    check("an unknown id is BadRequest", raises(lambda: AC.info("Nope001", get=get), AC.BadRequest) is not None)

    # ── pins ──
    AC.pin_asset("Rock030", tile_m=3.0, purpose="test", pins_path=pins, cache=cache, get=get)
    row = json.load(open(pins))["Rock030@1K-JPG"]
    check("the pin records each map's sha256, the zip's and tile_m",
          set(row["maps"]) == {"color", "normal", "roughness"} and row["tile_m"] == 3.0
          and row["zip_sha256"] == AC.PH.sha256_bytes(z))
    warm = AC.fetch_pinned("Rock030@1K-JPG", pins_path=pins, cache=cache, get=refuse)
    check("fetch_pinned reads a warm cache with the network refused",
          warm["tile_m"] == 3.0 and len(warm["files"]) == 3)
    check("tile_m 0 is refused", raises(lambda: AC.pin_asset("Rock030", tile_m=0, pins_path=pins,
                                                             cache=cache, get=get), AC.BadRequest))
    gd, _ = server(make_zip(colour=b"re-processed colour"))
    e = raises(lambda: AC.fetch_pinned("Rock030@1K-JPG", pins_path=pins,
                                       cache=os.path.join(tmp, "cold"), get=gd), AC.PinMismatch)
    check("a changed zip on a cold cache is a PinMismatch", e is not None)
    with open(os.path.join(root, "Rock030_1K-JPG_Roughness.jpg"), "wb") as fh:
        fh.write(b"tampered")
    e = raises(lambda: AC.fetch_pinned("Rock030@1K-JPG", pins_path=pins, cache=cache, get=refuse),
               AC.AmbientCGError)
    check("a tampered cached map is not trusted (it goes back to the source)",
          e is not None and "network refused" in str(e))
    AC.fetch_pinned("Rock030@1K-JPG", pins_path=pins, cache=cache, get=get)
    check("and the source's bytes then match the pin again",
          AC.PH.sha256_file(os.path.join(root, "Rock030_1K-JPG_Roughness.jpg"))
          == row["maps"]["roughness"]["sha256"])
    check("an unpinned key is BadRequest",
          raises(lambda: AC.fetch_pinned("Rock999@1K-JPG", pins_path=pins), AC.BadRequest))

    # ── the licence gate ──
    good = dict(warm, source="ambientcg")
    check("a pinned CC0 material passes the gate", meshes.pinned_asset_problems(good) == [])
    check("CC-BY-NC is refused", meshes.pinned_asset_problems(dict(good, licence="CC-BY-NC-4.0")))
    check("CC-BY with no credit is refused",
          meshes.pinned_asset_problems(dict(good, licence="CC-BY-4.0", credit="")))
    check("a generated-mesh licence is not a texture licence",
          meshes.pinned_asset_problems(dict(good, licence="Generated-TripoSR-MIT")))
    unhashed = dict(good, files=[dict(good["files"][0], sha256="")])
    check("a file with no sha256 is refused", meshes.pinned_asset_problems(unhashed))

    # ── the kit's knob ──
    decl = [K.pbr_param("hold_granite", ("ambientcg:Rock030@1K-JPG",))]
    check("pbr_param refuses a choice with no source",
          raises(lambda: K.pbr_param("x", ("Rock030@1K-JPG",)), ValueError) is not None)
    out = os.path.join(tmp, "out")
    os.makedirs(out)
    spec_path = os.path.join(out, "spec.json")
    with open(spec_path, "w") as fh:
        json.dump({"meta": {"notes": "built"}}, fh)
    before = open(spec_path, "rb").read()
    flat = K.SceneParams(decl)
    check("a flat run writes nothing", K.apply_pbr(out, flat) == [] and
          open(spec_path, "rb").read() == before)
    P = K.SceneParams(decl)
    P.override(["pbr_hold_granite=ambientcg:Rock030@1K-JPG"], None)
    fetcher = lambda key: AC.fetch_pinned(key, pins_path=pins, cache=cache, get=get)  # noqa: E731
    K.apply_pbr(out, P, fetch=fetcher)
    spec = json.load(open(spec_path))
    m = spec["pbr"]["hold_granite"]
    check("a chosen material lands in spec['pbr'] with its tile and maps",
          m["tile_m"] == 3.0 and set(m["maps"]) == {"color", "normal", "roughness"})
    check("its maps are copied into the spec folder",
          all(os.path.isfile(os.path.join(out, v["file"])) for v in m["maps"].values()))
    check("the ambientCG credit is in meta.credits and meta.notes",
          m["credit"] in spec["meta"]["credits"] and any("Rock030" in n for n in spec["meta"]["notes"]))
    bad = lambda key: dict(fetcher(key), licence="CC-BY-NC-4.0")  # noqa: E731
    e = raises(lambda: K.pbr_spec(out, "ambientcg:Rock030@1K-JPG", fetch=bad), ValueError)
    check("the kit refuses a material the licence gate refuses", e is not None and "commercial" in str(e))
    e = raises(lambda: K.sky_spec(out, "sky", fetch=lambda k: {"id": "sky", "kind": "hdri",
                                                               "licence": "CC-BY-NC-4.0",
                                                               "files": [{"name": "s.exr",
                                                                          "sha256": "0" * 64}]}),
               ValueError)
    check("the sky goes through the same gate", e is not None)

# ── the caller's committed pins, when the project has a table ──
if os.path.exists(AC.PINS):
    committed = AC.PH.load_pins(AC.PINS)
    check("committed pins: every row is a CC0 ambientCG material with sha256s, a tile and a purpose",
          bool(committed) and all(
              r["licence"] == "CC0-1.0" and r.get("for") and r.get("tile_m", 0) > 0
              and len(r.get("zip_sha256") or "") == 64 and "color" in r["maps"]
              and all(len(m["sha256"]) == 64 for m in r["maps"].values())
              and k == AC.pin_key(r["id"], r["res"], r["format"]) for k, r in committed.items()))
else:
    print("SKIP committed pins: no %s in this project" % os.path.basename(AC.PINS))

print("%d failed" % failed if failed else "all passed")
sys.exit(1 if failed else 0)
