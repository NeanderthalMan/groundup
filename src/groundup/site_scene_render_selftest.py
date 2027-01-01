#!/usr/bin/env python3
"""Selftest for the site kit's render output: EXR, frame ranges, keyed cameras (kit v7).

    python3 site_scene_render_selftest.py

The rules (render.output, render.frames, keys) are checked in plain Python. Then, when Blender
is found ($BLENDER), a small job is rendered on the CPU and the files are read back with the
OpenImageIO that Blender ships: the EXR's passes, Cryptomatte layers and colour space, one
numbered frame per frame, the same bytes from two runs and from a part of the range, and a plain
PNG job that carries none of it. Without Blender that half prints a SKIP line.
"""
import array
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import site_context as SC  # noqa: E402
import site_scene_kit as K  # noqa: E402

fails, ran = [], []
# linear Rec.709 (D65) to ACEScg (AP1, D60, Bradford), the published matrix
TO_AP1 = ((0.6131, 0.3395, 0.0474), (0.0702, 0.9164, 0.0135), (0.0206, 0.1096, 0.8698))


def check(cond, msg):
    ran.append(msg)
    if not cond:
        fails.append(msg)


def refused(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


def rule_checks():
    R = K.render_rules()
    out, tim = R["output_config"], R["frame_config"]
    check(out({}) == {"format": "PNG"}, "no output block: PNG")
    c = out({"output": {}})
    check(c["format"] == "EXR" and c["depth"] == "half" and c["colorspace"] == "ACEScg"
          and c["cryptomatte"] == ["object", "material", "asset"] and "normal" in c["passes"],
          "an empty output block is a half-float ACEScg EXR with passes and Cryptomatte")
    for bad in ({"format": "TIFF"}, {"passes": ["nope"]}, {"passes": "depth"}, {"depth": "8"},
                {"colorspace": "sRGB"}, {"cryptomatte": ["objects"]}, {"typo": 1},
                {"format": "PNG", "passes": ["depth"]}, {"preview": "yes"}):
        check(refused(out, {"output": bad}), "output refuses %s" % bad)
    check(refused(out, {"output": {"passes": ["vector"]}, "motion_blur": True}),
          "a vector pass and motion blur together are refused")

    cam = {"name": "c", "eye": [0, 0, 2], "target": [0, 10, 2], "lens": 35}
    spec = {"cameras": [cam], "sun": {"azimuth_deg": 90, "elevation_deg": 30}}
    check(tim(spec) == {"frames": None, "fps": 24, "shutter": None}, "a still job has no frames")
    for bad in ({"frames": [5, 1]}, {"frames": [1]}, {"frames": [1.0, 2]}, {"frames": [1, 4], "fps": 0},
                {"frames": [1, 4], "motion_blur": {"shutter": 2}}, {"motion_blur": True}):
        check(refused(tim, dict(spec, render=bad)), "frames refuse %s" % bad)
    for keys in ([], [{"eye": [0, 0, 0]}], [{"frame": 4}, {"frame": 4}], [{"frame": 1, "zoom": 2}],
                 [{"frame": 1, "eye": [0, 0]}], [{"frame": 1, "eye": 3}], [{"frame": 1, "lens": "35"}]):
        check(K.render_problems(dict(spec, cameras=[dict(cam, keys=keys)])) != [],
              "keys refuse %s" % keys)
    check(R["frames_arg"]("3-5", [1, 9]) == [3, 5] and R["frames_arg"]("4", [1, 9]) == [4, 4],
          "--frames reads a-b and a")
    check(all(refused(R["frames_arg"], t, [1, 9]) for t in ("0-3", "5-3", "8-10", "x"))
          and refused(R["frames_arg"], "1-2", None), "--frames stays inside the job's range")

    mv = dict(cam, keys=[{"frame": 0}, {"frame": 10, "eye": [10, 0, 2]}, {"frame": 20, "eye": [20, 0, 2], "lens": 50}])
    lin = dict(mv, interp="linear")
    check(K.camera_at(cam, 7) == {"eye": [0, 0, 2], "target": [0, 10, 2], "lens": 35}, "an unkeyed camera stands")
    check(abs(K.camera_at(lin, 5)["eye"][0] - 5) < 1e-9 and abs(K.camera_at(lin, 15)["lens"] - 42.5) < 1e-9,
          "linear joins the keys, and a key left out keeps the camera's own value")
    check(K.camera_at(dict(mv, interp="hold"), 9)["eye"][0] == 0, "hold steps")
    xs = [K.camera_at(mv, f)["eye"][0] for f in range(-2, 24)]
    check(xs[:3] == [0, 0, 0] and xs[-1] == 20 and abs(xs[12] - 10) < 1e-9 and xs == sorted(xs),
          "smooth passes through its keys and holds outside them")
    check(xs[3] < 0.5 and abs((xs[13] - xs[12]) - (xs[12] - xs[11])) < 0.05,
          "smooth starts from rest and keeps its speed through a middle key")


def sun_checks():
    near = lambda a, b, tol=1e-6: abs(a - b) < tol
    ctx = SC.SiteContext(name="t", lat=41.4, orbit=(23.44, 0.0167, 282.9), climate={"orbit": "today"}, communities=[])
    for date, hour in (("06-21", 12.0), ("03-02", 7.25), ("12-21", 15.5)):
        spec = K.resolve_sun({"sun": {"date": date, "hour": hour}}, ctx)
        s = spec["sun"]
        # the textbook altitude and azimuth, from sun_on_day's declination
        dec = math.radians(SC.sun_on_day(SC.day_of_year(date) + hour / 24, ctx.orbit)[0])
        phi, H = math.radians(ctx.lat), math.radians(15 * (hour - 12))
        alt = math.asin(math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(H))
        az = math.degrees(math.acos(max(-1, min(1, (math.sin(dec) - math.sin(alt) * math.sin(phi))
                                                / (math.cos(alt) * math.cos(phi))))))
        az = az if hour <= 12 else 360 - az
        check(near(s["elevation_deg"], math.degrees(alt), 1e-3) and near(s["azimuth_deg"], az, 1e-2),
              "%s %g h: the sun stands at %.3f, %.3f: %s" % (date, hour, az, math.degrees(alt), s))
        check(s["derived"]["lat"] == 41.4 and "today" in s["derived"]["source"] and "sky" in spec["world"],
              "what was derived is recorded: %s" % s)
        check(K.render_problems(dict(spec, cameras=[])) == [], "the resolved job is sound")
    own = {"sun": {"azimuth_deg": 90, "elevation_deg": 30, "date": "06-21", "hour": 5}}
    check(K.resolve_sun(json.loads(json.dumps(own)), ctx) == own, "an explicit sun wins")
    plain = {"sun": {"azimuth_deg": 90, "elevation_deg": 30}}
    check(K.resolve_sun(json.loads(json.dumps(plain)), ctx) == plain, "a job without a date is untouched")
    lit = K.resolve_sun({"sun": {"date": 171, "hour": 12, "energy": 3, "color": "#ffffff"},
                         "world": {"hdri": {"file": "x"}}}, ctx)
    check(lit["sun"]["energy"] == 3 and lit["sun"]["derived"]["given"] == ["energy", "color"]
          and "sky" not in lit["world"], "a given energy, colour and HDRI stay")
    for bad in ({"date": "06-21"}, {"date": "02-30", "hour": 1}, {"date": "06-21", "hour": 25},
                {"date": "06-21", "hour": 9, "azimuth_deg": 3}, {"date": "06-21", "hour": 9, "keys": [{"frame": 1}]}):
        check(refused(K.resolve_sun, {"sun": bad}, ctx), "a dated sun refuses %s" % bad)
    for bad in ({"sun": {"date": "06-21", "hour": 9}}, {"world": {"sky": {"haze": 1}}}, {"world": {"sky": {"air": -1}}},
                {"world": {"sky": {}, "hdri": {"file": "x"}}}):
        check(K.render_problems(dict({"cameras": [], "sun": {"azimuth_deg": 1, "elevation_deg": 1}}, **bad)) != [],
              "a job refuses %s" % bad)
    e = [K.clear_sun(x)[0] for x in (-1, 2, 10, 40, 90)]
    check(e[0] == 0 and e == sorted(e) and 7 < e[-1] < 9 and K.clear_sun(5)[1] > "#ff" and K.clear_sun(5)[1][5:] < "80",
          "the sun dims and reddens toward the horizon: %s %s" % (e, K.clear_sun(5)))


PLUME = {"name": "forge", "kind": "plume", "at": [-6, 14, 2], "radius_m": 0.8, "height_m": 14, "seed": 3}
HEARTH = {"name": "hearth", "kind": "plume", "at": [6, 16, 3], "radius_m": 0.6, "height_m": 9, "wind_ms": [-1, 0.5]}
MIST = {"name": "mist", "kind": "haze", "bounds": [-50, -50, 50, 50], "visibility_m": 300, "falloff_m": 4}
COALS = {"name": "coals", "at": [0, 8, 1.0], "lumens": 400000, "ember_m": 1.0, "flicker": 0.5}


def air_rules():
    R = K.render_rules()
    v = R["volume_config"]({"volumes": [PLUME, MIST]})
    check(v[0]["voxel_m"] == 0.8 / 3 and v[1]["patchy"] == 0.35 and R["volume_config"]({}) == [], "volumes fill their defaults")
    for bad in (dict(PLUME, kind="fog"), dict(PLUME, at=[0, 0]), dict(PLUME, radius_m=0), dict(PLUME, turbulence=1),
                dict(PLUME, name="../x"), dict(PLUME, smell=1), dict(MIST, bounds=[1, 0, 0, 1]), dict(PLUME, seed=1.5)):
        check(refused(R["volume_config"], {"volumes": [bad]}), "volumes refuse %s" % bad)
    check(refused(R["volume_config"], {"volumes": [PLUME, PLUME]}), "two volumes of one name are refused")
    f = R["fire_config"]({"fires": [COALS]})[0]
    for bad in ({"name": "x", "at": [0, 0, 0]}, dict(COALS, lumens=-1), dict(COALS, flicker=2)):
        check(refused(R["fire_config"], {"fires": [bad]}), "fires refuse %s" % bad)
    lv = [R["fire_level"](f, t / 24.0) for t in range(240)]
    check(0.5 <= min(lv) < 0.85 and 1.15 < max(lv) <= 1.5 and max(abs(a - b) for a, b in zip(lv, lv[1:])) < 0.5,
          "a fire wavers about 1 without jumping: %s..%s" % (min(lv), max(lv)))
    check(lv != [R["fire_level"](dict(f, seed=2), t / 24.0) for t in range(240)], "two seeds waver apart")


def air_checks(run, job, tmp):
    d = job("air", frames=[1, 3], samples=8)
    with open(os.path.join(d, "spec.json")) as fh:
        sp = json.load(fh)
    sp.update(volumes=[PLUME, HEARTH, MIST], fires=[COALS], world={"strength": 0.02}, sun={"azimuth_deg": 0, "elevation_deg": 5, "energy": 0.05})
    sp["render"]["exposure"] = 1.0
    with open(os.path.join(d, "spec.json"), "w") as fh:
        json.dump(sp, fh)
    check(run(d, os.path.join(tmp, "a0"))[0] == 2, "a job with unbaked volumes exits 2")
    import site_volumes as V
    V.bake(d, log=lambda *_: None)
    vd = os.path.join(d, "volumes")
    first = {f: sha(os.path.join(vd, f)) for f in sorted(os.listdir(vd))}
    V.bake(d, log=lambda *_: None)
    check(first == {f: sha(os.path.join(vd, f)) for f in sorted(os.listdir(vd))} and len(first) == 7,
          "two bakes write the same bytes, a file a frame: %s" % sorted(first))
    check(len({h for f, h in first.items() if f.startswith("forge")}) == 3, "the plume moves")
    rc, r, log = run(d, os.path.join(tmp, "a1"), "--cameras", "fixed")
    check(rc == 0, "smoke, haze and a fire render: exit %s %s" % (rc, log))
    if r:
        check(len({sha(os.path.join(tmp, "a1", n)) for n in r["renders"]}) == 3, "the picture moves with them")
    sp["volumes"] = []
    clear = job("clear", frames=[1, 1])
    with open(os.path.join(clear, "spec.json"), "w") as fh:
        json.dump(sp, fh)
    run(clear, os.path.join(tmp, "a2"), "--cameras", "fixed", "--frames", "1")
    check(sha(os.path.join(tmp, "a2", "render_fixed.0001.png")) != sha(os.path.join(tmp, "a1", "render_fixed.0001.png")),
          "the smoke is in the picture")


def write_job(d, show_m=33, **render):
    """A 200 m field, a red block, a row of posts cut by distance, a dolly and a fixed camera. At
    33 m the far posts are out of reach of the dolly's first frame but inside its path's."""
    n = 11
    with open(os.path.join(d, "h.f32"), "wb") as fh:
        array.array("f", [0.0] * (n * n)).tofile(fh)
    with open(os.path.join(d, "z.u8"), "wb") as fh:
        fh.write(bytes(n * n))
    with open(os.path.join(d, "posts.f32"), "wb") as fh:
        array.array("f", [v for i in range(6) for v in (-15.0 + 6 * i, 12.0, 0, .6, .6, 3, 0, 0)]).tofile(fh)
    with open(os.path.join(d, "kinds.u8"), "wb") as fh:
        fh.write(bytes(6))
    spec = {
        "kit": {"version": K.KIT_VERSION}, "meta": {"place": "t", "commit": "t", "rebuild": "", "frame": ""},
        "sea": False, "palette": {"brick": ["#c03020", 0.9], "pale": ["#d0c8b0", 0.9]},
        "terrain": {"nu": n, "nv": n, "u0": -100.0, "v0": -100.0, "step": 20.0, "u_axis_en": [1, 0],
                    "v_axis_en": [0, 1], "heights": "h.f32", "zones": "z.u8", "source": "test"},
        "polys": [{"ring": [[-4, 20], [4, 20], [4, 28], [-4, 28]], "base": 0.0, "height": 8.0,
                   "material": "brick", "props": {"name": "Block"}}],
        "economy": {"source": "test", "instances": {
            "rows": "posts.f32", "kinds_file": "kinds.u8", "stride": 8, "count": 6,
            "kinds": [{"name": "stake", "layer": "life", "shape": "post", "material": "pale", "show_m": show_m}]}},
        "sun": {"azimuth_deg": 200, "elevation_deg": 40},
        "cameras": [{"name": "dolly", "eye": [-6, -20, 4], "target": [0, 24, 3], "lens": 28, "interp": "linear",
                     "keys": [{"frame": 1}, {"frame": 3, "eye": [6, -20, 4]}]},
                    {"name": "fixed", "eye": [0, -20, 4], "target": [0, 24, 3], "lens": 28}],
        "render": dict({"engine": "CYCLES", "samples": 4, "resolution": [64, 36]}, **render)}
    with open(os.path.join(d, "spec.json"), "w") as fh:
        json.dump(spec, fh)


READER = r'''
import json, sys
import OpenImageIO as oiio
out = {}
for p in sys.argv[sys.argv.index("--") + 1:]:
    i, n, ch, meta, px = oiio.ImageInput.open(p), 0, {}, {}, {}
    while i.seek_subimage(n, 0):
        sp = i.spec()
        fm = sp.channelformats or [sp.format] * sp.nchannels
        a = i.read_image("float")
        for k, name in enumerate(sp.channelnames):
            ch[name] = str(fm[k])
            px[name] = [float(a[y, x, k]) for y, x in ((18, 32), (33, 5), (2, 2))]
        meta.update({e.name: str(e.value) for e in sp.extra_attribs})
        n += 1
    out[p] = {"channels": ch, "meta": meta, "px": px}
print("READ " + json.dumps(out))
'''


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def blender_checks(exe):
    def run(job, out, *args):
        p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P",
                            os.path.join(HERE, "site_scene_blender.py"), "--", job, "--out", out] + list(args),
                           capture_output=True, text=True, errors="replace",
                           env={k: v for k, v in os.environ.items() if k != "SITE_SCENE_ENGINE"})
        res = os.path.join(out, "result.json")
        if p.returncode or not os.path.exists(res):
            return p.returncode, None, p.stdout[-1500:] + p.stderr[-1500:]
        with open(res) as fh:
            return 0, json.load(fh), ""

    def read(*paths):
        rd = os.path.join(tmp, "reader.py")
        with open(rd, "w") as fh:
            fh.write(READER)
        p = subprocess.run([exe, "-b", "--factory-startup", "-P", rd, "--"] + list(paths),
                           capture_output=True, text=True, errors="replace")
        got = [ln for ln in p.stdout.splitlines() if ln.startswith("READ ")]
        return [json.loads(got[0][5:])[q] for q in paths] if got else None

    with tempfile.TemporaryDirectory() as tmp:
        def job(name, **render):
            d = os.path.join(tmp, name)
            os.makedirs(d)
            write_job(d, **render)
            return d

        # a still EXR, and the same picture kept in linear Rec.709 to check the colours against
        rc, r, log = run(job("exr", stamp=True, output={"preview": True}), os.path.join(tmp, "o1"), "--cameras", "fixed")
        check(rc == 0, "the EXR job renders: exit %s %s" % (rc, log))
        rc2, r2, log = run(job("lin", output={"colorspace": "Linear Rec.709"}), os.path.join(tmp, "o2"),
                           "--cameras", "fixed")
        check(rc2 == 0, "the Rec.709 EXR job renders: exit %s %s" % (rc2, log))
        if r and r2:
            check(r["renders"] == ["render_fixed.exr"] and r["previews"] == ["render_fixed.png"]
                  and r["output"]["colorspace"] == "ACEScg" and r["frames"] is None,
                  "result.json lists the EXR, its preview and its colour space: %s" % r)
            check(os.path.exists(os.path.join(tmp, "o1", "render_fixed.png")), "the preview PNG is written")
            got = read(os.path.join(tmp, "o1", "render_fixed.exr"), os.path.join(tmp, "o2", "render_fixed.exr"))
            check(got is not None, "OpenImageIO reads the EXRs")
            if got:
                exr_checks(r, *got)

        # frames: numbered files, the same bytes twice, and a part that matches the whole
        seq = job("seq", frames=[1, 3], fps=24, motion_blur={"shutter": 0.5})
        rc, r, log = run(seq, os.path.join(tmp, "s1"))
        check(rc == 0, "the frame range renders: exit %s %s" % (rc, log))
        rc2, r2, _ = run(seq, os.path.join(tmp, "s2"), "--frames", "2-3")
        if r and r2:
            names = ["render_%s.%04d.png" % (c, f) for c in ("dolly", "fixed") for f in (1, 2, 3)]
            check(r["renders"] == names and r["frames"] == [1, 3], "one numbered frame per camera: %s" % r["renders"])
            check(r2["renders"] == [n for n in names if "0001" not in n], "--frames renders its part only")
            check(all(sha(os.path.join(tmp, "s1", n)) == sha(os.path.join(tmp, "s2", n)) for n in r2["renders"]),
                  "a part of the range has the same bytes as the whole")
            check(len({sha(os.path.join(tmp, "s1", n)) for n in names[:3]}) == 3, "the dolly moves")
            far = job("far", show_m=1000, frames=[1, 3], motion_blur={"shutter": 0.5})
            run(far, os.path.join(tmp, "f"), "--cameras", "dolly", "--frames", "1")
            check(sha(os.path.join(tmp, "f", names[0])) == sha(os.path.join(tmp, "s1", names[0])),
                  "what any frame of a move can see is there from its first frame")
        seq = job("seqx", frames=[1, 2], output={"passes": ["depth"]})
        a, b = [run(seq, os.path.join(tmp, o), "--cameras", "dolly")[1] for o in ("x1", "x2")]
        check(bool(a and b) and a["renders"] == ["render_dolly.0001.exr", "render_dolly.0002.exr"]
              and all(sha(os.path.join(tmp, "x1", n)) == sha(os.path.join(tmp, "x2", n)) for n in a["renders"]),
              "an EXR sequence writes the same bytes twice")

        # the physical sky: a low sun's sky is not the flat world, it is brighter on the sun's side
        d = job("sky", output={"passes": ["environment"], "colorspace": "Linear Rec.709"})
        sp = json.load(open(os.path.join(d, "spec.json")))
        sp["sun"], sp["world"] = {"date": "03-20", "hour": 7.0}, {}
        K.resolve_sun(sp, SC.SiteContext(name="t", lat=41.4, orbit=(23.44, 0.0167, 282.9), climate={}, communities=[]))
        sp["cameras"] = [{"name": n, "eye": [0, 0, 60], "target": [x, 0, 80], "lens": 28}
                         for n, x in (("east", 100), ("west", -100))]
        json.dump(sp, open(os.path.join(d, "spec.json"), "w"))
        rc, r, log = run(d, os.path.join(tmp, "k"))
        check(rc == 0, "the sky job renders: exit %s %s" % (rc, log))
        got = r and read(*[os.path.join(tmp, "k", "render_%s.exr" % n) for n in ("east", "west")])
        if got:
            e, w = [g["px"][next(c for c in g["channels"] if c.endswith("Combined.G"))][2] for g in got]
            check(e > 1.2 * w > 0, "a morning sky is brighter to the east: %s, %s" % (e, w))

        air_checks(run, job, tmp)

        # a job that asks for none of it, and the refusals
        rc, r, log = run(job("png"), os.path.join(tmp, "p"))
        check(rc == 0 and r["renders"] == ["render_dolly.png", "render_fixed.png"] and r["previews"] == []
              and r["output"] == {"format": "PNG"}, "a plain job still writes one PNG per camera: %s %s" % (r, log))
        bad = job("bad", output={"passes": ["nope"]})
        check(run(bad, os.path.join(tmp, "b"))[0] == 2, "an unknown pass exits 2")
        check(run(seq, os.path.join(tmp, "b"), "--engine", "EEVEE")[0] == 2, "an EXR from EEVEE exits 2")
        check(run(seq, os.path.join(tmp, "b"), "--frames", "2-9")[0] == 2, "--frames past the range exits 2")


def exr_checks(result, aces, lin):
    ch, meta = aces["channels"], aces["meta"]

    def chan(*names):       # 4.2 writes DiffCol, 5.x "Diffuse Color"; both end in the channel letter
        return next((c for c in ch if any(c.endswith("." + n) for n in names)), None)
    want = {"combined": ("Combined.R",), "depth": ("Depth.Z",), "normal": ("Normal.X",),
            "position": ("Position.X",), "mist": ("Mist.Z",), "emission": ("Emit.R", "Emission.R"),
            "diffuse direct": ("DiffDir.R", "Diffuse Direct.R"), "diffuse indirect": ("DiffInd.R", "Diffuse Indirect.R"),
            "diffuse colour": ("DiffCol.R", "Diffuse Color.R"), "glossy direct": ("GlossDir.R", "Glossy Direct.R"),
            "glossy indirect": ("GlossInd.R", "Glossy Indirect.R"), "glossy colour": ("GlossCol.R", "Glossy Color.R")}
    for what, names in want.items():
        check(chan(*names), "the EXR has the %s pass: %s" % (what, sorted(ch)))
    for layer in ("CryptoObject", "CryptoMaterial", "CryptoAsset"):
        check(all(chan("%s%02d.%s" % (layer, i, c)) for i in range(3) for c in "rgba"),
              "the EXR has the three %s layers" % layer)
    names = {meta[k].split(".")[-1]: json.loads(meta[k[:-4] + "manifest"])
             for k in meta if k.startswith("cryptomatte/") and k.endswith("/name")}
    check("Block" in names.get("CryptoObject", {}) and "brick" in names.get("CryptoMaterial", {}),
          "the Cryptomatte manifests name the scene's objects and materials: %s" % names)
    check(ch[chan("Combined.R")] == "half" and ch[chan("Depth.Z")] == "float"
          and ch[chan("CryptoObject00.r")] == "float", "colour is half float, data and mattes full float")
    check("lin_ap1" in meta.get("colorInteropID", "lin_ap1"), "the header names ACEScg where Blender writes one")
    check(result["output"]["working_space"] == ("ACEScg" if result["blender"] >= "5" else "Linear Rec.709"),
          "the working space is reported: %s" % result["output"])
    # a corner of plain sky: a stamped job (aces) must match the unstamped one (lin)
    sky, was = [[e["px"][next(c for c in ch if c.endswith("Combined." + k))][2] for k in "RGB"] for e in (aces, lin)]
    want_sky = [sum(m * v for m, v in zip(row, was)) for row in TO_AP1]
    check(all(abs(x - y) < 0.01 for x, y in zip(sky, want_sky)),
          "the camera's name is not burned into the EXR: %s, want %s" % (sky, want_sky))
    # the surface colour of the block (a material) and the ground (a mesh colour), through the matrix
    for i, what in ((0, "block"), (1, "ground")):
        dc = [next(c for c in ch if c.endswith("." + k) and ("DiffCol" in c or "Diffuse Color" in c)) for k in "RGB"]
        a, b = [aces["px"][c][i] for c in dc], [lin["px"][c][i] for c in dc]
        w = [sum(m * v for m, v in zip(row, b)) for row in TO_AP1]
        check(max(b) > 0.05 and all(abs(x - y) < 0.004 for x, y in zip(a, w)),
              "the %s is in ACEScg: %s, want %s" % (what, a, w))


def main():
    rule_checks()
    sun_checks()
    air_rules()
    exe = K.find_blender()
    if exe:
        blender_checks(exe)
    else:
        print("SKIP the rendered half: no Blender (set $BLENDER)")
    for m in fails:
        print("FAIL", m[:1800])
    print("%d checks, %d failed" % (len(ran), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
