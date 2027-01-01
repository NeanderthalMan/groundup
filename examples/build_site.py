#!/usr/bin/env python3
"""Build one example site through the layers: ground, erosion, ecosystem, scene spec.

    python3 examples/build_site.py SITE [--out DIR] [--render] [--no-sheets] [--near] [--hero LIB] [--overrides FILE ...]

SITE is one of examples/sites.py's SITES (coastal_cove, upland_valley, cadiz_bay). Writes,
under DIR/SITE (default examples/out/SITE):

    erosion/     erosion_kit.write: erosion.json and the .f32 fields (native engine)
    ecosystem/   ecosystem_kit.write: ecosystem.json and its fields
    scene/       a site-kit job: spec.json, terrain_h.f32, terrain_zone.u8, scatter rows
    sheets/      the erosion and ecosystem sheets (PNG; needs Pillow)

``--render`` hands the scene to Blender (site_scene_kit.run_blender; set $BLENDER) for a quick
Cycles still per camera. Without it nothing needs Blender: the job folder is the spec.
Prints one ``[site]`` line per layer and the job's sha256s, so two runs can be compared.
"""

import argparse
import array
import hashlib
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sites as S  # noqa: E402  (also puts the library on sys.path)
import ecosystem_fauna as EF  # noqa: E402
import ecosystem_kit as X  # noqa: E402
import erosion_kit as EK  # noqa: E402
import site_grass as GS  # noqa: E402
import site_ground as GR  # noqa: E402
import site_overrides as OV  # noqa: E402
import site_scene_kit as K  # noqa: E402

# community key -> the scatter kinds its trees draw from: [(kind, weight, (h0, h1) m)]
TREES = {
    "oakwood": [("oak", 0.6, (12, 20)), ("ash_tree", 0.25, (12, 18)), ("scrub", 0.15, (1.5, 3))],
    "pinewood": [("white_pine", 0.7, (14, 22)), ("scrub", 0.3, (1, 2.5))],
    "birch": [("birch", 0.7, (5, 11)), ("scrub", 0.3, (1, 2.5))],
    "riparian": [("alder", 0.5, (8, 14)), ("willow", 0.5, (5, 10))],
}
CROWN_M2 = 55.0            # ground one tree stands for at full cover
MAX_ITEMS = 40000


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(round(255 * max(0.0, min(1.0, c)))) for c in rgb)


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def build(name, out_root, render=False, sheets=True, log=print, overrides=(), near=False, hero=None):
    site = S.SITES[name]
    ctx, step = site["ctx"], site["step"]
    out = os.path.join(out_root, name)
    os.makedirs(out, exist_ok=True)
    notes = OV.load(*overrides)                              # art direction: the site's file, then the shot's

    # 1. ground and erosion
    z0, dem, x0, y0 = site["ground"]()
    er = EK.erode(z0, step, site["erosion"], engine="native", dem=dem)
    prov = {"engine": "native", "versions": EK.engine_versions(), "tool": "examples/build_site.py",
            "site": name, "input_sha256": hashlib.sha256(z0.astype("<f4").tobytes()).hexdigest()}
    man = EK.write(os.path.join(out, "erosion"), er, x0, y0, step, prov)
    log("[site] %s erosion: %dx%d at %g m, delta sha %s" % (name, man["nx"], man["ny"], step,
                                                           man["fields"]["delta"]["sha256"][:12]))

    # 2. ecosystem
    SC_ = X.SC
    SC_.register(ctx)
    res = X.run(er, step, ctx.name, (1.0, 0.0))
    land = er["z"] > 0.0 if site["sea"] else None
    if land is not None:                                      # nothing grows under the sea
        res["community"] = X.np.where(land, res["community"], 0.0)
        res["cover"] = X.np.where(land, res["cover"], 0.0)
    table = X.communities_of(ctx.name)
    notes.fields({"cover": res["cover"], "community": res["community"]}, x0, y0, step,
                 codes={c["key"]: c["code"] for c in table})
    eman = X.write(os.path.join(out, "ecosystem"), res, x0, y0, step, ctx.name,
                   {"erosion": EK.ErodedField(os.path.join(out, "erosion")).provenance(),
                    "tool": "examples/build_site.py"})
    ha = X.areas(res, step, table)
    log("[site] %s ecosystem: %s; community sha %s" % (
        name, ", ".join("%s %.0f ha" % (k, v) for k, v in ha.items() if v >= 1),
        eman["fields"]["community"]["sha256"][:12]))

    fauna = EF.run(er, {k: res[k] for k in ("community", "cover", "aet", "saturated")}, step, table)
    EF.write(os.path.join(out, "ecosystem"), fauna, {"tool": "examples/build_site.py"})
    log("[site] %s fauna: %s ha of horse range, %d watering points, %d paths" % (
        name, fauna["figures"]["horse_range_ha"], fauna["figures"]["water_points"], fauna["figures"]["paths"]))

    # 3. the scene spec
    sc = os.path.join(out, "scene")
    os.makedirs(sc, exist_ok=True)
    vx = site.get("exaggerate", 1.0)                         # vertical exaggeration, scene only
    z = er["z"] * vx
    ny, nx = z.shape
    # site-kit terrain is u-major: u = east (x), v = north (y)
    with open(os.path.join(sc, "terrain_h.f32"), "wb") as fh:
        fh.write(X.np.ascontiguousarray(z.T, dtype="<f4").tobytes())
    codes = res["community"].astype(int)
    with open(os.path.join(sc, "terrain_zone.u8"), "wb") as fh:
        fh.write(X.np.ascontiguousarray(codes.T, dtype="u1").tobytes())
    ncode = max(c["code"] for c in table) + 1
    zones = ["#6f7444"] * ncode
    for c in table:
        zones[c["code"]] = _hex(c["colour"])
    terrain = {"nu": nx, "nv": ny, "u0": x0, "v0": y0, "step": step, "u_axis_en": [1, 0],
               "v_axis_en": [0, 1], "heights": "terrain_h.f32", "zones": "terrain_zone.u8",
               "min": round(float(z.min()), 1), "max": round(float(z.max()), 1),
               "source": "erosion_kit native run over examples/sites.py %s" % name,
               "shading": {"zones": zones, "land_zones": [], "fields": None}}
    if dem is not None:
        terrain["dem"] = {"dataset": "ETOPO 2022 15 arc-second", "citation": site.get("dem_citation"),
                          "licence": K.ETOPO["licence"],
                          "box_latlon": list(S.CADIZ_BOX), "centre_latlon": list(S.CADIZ_CENTRE)}

    rnd = random.Random(11)
    scat = K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), layers=("trees", "reeds"))
    by_code = {c["code"]: c["key"] for c in table}
    cell = step * step
    for j in range(ny):
        for i in range(nx):
            key = by_code.get(int(codes[j, i]))
            cov = float(res["cover"][j, i])
            if key == "marsh":
                n_items = 1 if rnd.random() < 0.6 else 0
            elif key in TREES and cov > 0:
                lam = cov * cell / CROWN_M2
                n_items = int(lam) + (1 if rnd.random() < lam - int(lam) else 0)
            else:
                continue
            for _ in range(n_items):
                if len(scat.kind) >= MAX_ITEMS:
                    break
                u = x0 + (i + rnd.uniform(-0.5, 0.5)) * step
                v = y0 + (j + rnd.uniform(-0.5, 0.5)) * step
                zz = float(z[j, i])
                if key == "marsh":
                    scat.reeds(u, v, zz, rnd)
                else:
                    scat.tree(u, v, zz, rnd, group=TREES[key])
    notes.scatter(scat)
    scatter = scat.write(sc, 11, "examples/build_site.py: trees from ecosystem cover, seed 11")

    span = nx * step
    cx, cy = x0 + span / 2, y0 + span / 2
    zc = float(z[ny // 2, nx // 2])
    cameras = [
        {"name": "oblique", "eye": [cx - 0.55 * span, cy - 0.75 * span, zc + 0.35 * span],
         "target": [cx, cy, zc], "lens": 32},
        {"name": "plan", "eye": [cx, cy, zc + 3 * span], "target": [cx, cy, zc], "ortho_scale": span * 1.02},
    ]
    spec = {
        "meta": {"place": name, "title": "groundup example: %s" % name, "commit": K.git_sha(),
                 "rebuild": "python3 examples/build_site.py %s" % name,
                 "frame": "X east, Y north, Z up; metres; the grid's origin is at (%g, %g)" % (x0, y0),
                 "notes": [site["what"], "Communities: the library's generic forest-steppe set.",
                           "Every height under the erosion's cut-off and every tree is GENERATED."]
                 + (["Heights are exaggerated x%g in the scene (not in erosion/ or ecosystem/)." % vx]
                    if vx != 1.0 else [])},
        "terrain": terrain,
        "scatter": scatter,
        "sea": site["sea"],
        "sun": dict(site["sun"]),
        "cameras": cameras,
        "render": {"engine": "CYCLES", "samples": 12, "resolution": [960, 540], "stamp": True,
                   "contact_sheet": False},
    }
    ground = lambda u, v: z[min(ny - 1, max(0, int(round((v - y0) / step)))), min(nx - 1, max(0, int(round((u - x0) / step))))]
    EF.write_guides(sc, spec, EF.guides(fauna, step, x0, y0, height=ground),
                    "GENERATED: ecosystem_fauna on this site's ecosystem run")
    if notes:
        spec["overrides"] = notes.manifest()
        for o in spec["overrides"]:
            log("[site] %s override %s (%s): %s" % (name, o["name"], o["file"], o["changed"] or "changed nothing"))
    if near:
        # stand a third of the way down the longest daily path to water, looking along it
        g = max(EF.guides(fauna, step, x0, y0)["paths"], key=lambda p: p["length_m"])["points"]
        at, to = g[len(g) // 3], g[min(len(g) - 1, len(g) // 3 + max(2, int(120 / step)))]
        herd = GR.herd_paths(EF.guides(fauna, step, x0, y0))
        spec["rivers"] = GR.trace_rivers(er, x0, y0, step, sea_level=0.0 if site["sea"] else None)
        cam = {"name": "ground", "eye": [at[0], at[1], ground(*at[:2]) + 1.7],
               "target": [to[0], to[1], ground(*to[:2]) + 1.0], "lens": 28, "eye_m": 1.7}
        cameras.append(cam)
        eyes = [cam]
        if spec["rivers"]:                                   # and one on the longest stream's bank, looking up it
            r = max(spec["rivers"], key=lambda r: len(r["points"]))["points"]
            k = 2 * len(r) // 3
            (e, n, w), (e1, n1, _) = r[k], r[max(0, k - 4)]
            s = X.np.hypot(e1 - e, n1 - n)
            off = w / 2 + 1.5
            eyes.append({"name": "stream", "eye": [float(e - (n1 - n) / s * off), float(n + (e1 - e) / s * off), ground(e, n) + 1.7],
                         "target": [e1, n1, ground(e1, n1)], "lens": 28, "eye_m": 1.7})
            cameras.append(eyes[1])
        fine = GR.Ground(sc, spec, GR.fields_of(er, res, x0, y0, step), notes, paths=herd)
        for c in eyes:                                       # over the refined ground, not the grid's
            c["eye"][2] = float(fine.eval(*(X.np.array([x]) for x in c["eye"][:2]))[0][0]) + 1.7
        gr = GR.refine(sc, spec, GR.fields_of(er, res, x0, y0, step), notes, paths=herd)
        blades = GS.sow(sc, spec, gr)
        log("[site] %s ground cover: %d clumps" % (name, blades))
        n = spec["terrain"]["near"]
        log("[site] %s ground: %d cells, finest %.2f m, eyes %s m up; sha %s" % (
            name, n["counts"]["cells"], gr.p["finest_m"], n["cameras"], n["sha256"]["verts"][:12]))
    if hero:
        K.hero_attach(spec["scatter"]["kinds"], sc, hero, {"oak": "oak"})
    K.resolve_sun(spec, ctx)                                 # a dated sun takes the site's latitude and orbit
    with open(os.path.join(sc, "spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=1, sort_keys=True)
    log("[site] %s scene: %d scatter items; spec sha %s" % (
        name, scatter["count"], _sha(os.path.join(sc, "spec.json"))[:12]))

    if sheets:
        try:
            sh = os.path.join(out, "sheets")
            os.makedirs(sh, exist_ok=True)
            EK.sheet(os.path.join(sh, "erosion.png"), z0, er, step, title="%s: erosion" % name, panel_px=360)
            X.sheet(os.path.join(sh, "ecosystem.png"), z, res, step, table, title="%s: ecosystem" % name,
                    panel_px=360)
            log("[site] %s sheets: %s" % (name, sh))
        except ImportError as e:
            log("[site] %s sheets skipped: %s" % (name, e))

    if render:
        rc = K.run_blender(sc, quiet=False)
        log("[site] %s render: exit %d" % (name, rc))
        return rc
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("site", choices=sorted(S.SITES))
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--render", action="store_true", help="render the scene in Blender ($BLENDER)")
    ap.add_argument("--no-sheets", action="store_true")
    ap.add_argument("--near", action="store_true",
                    help="add an eye-height camera and refine the ground toward it (site_ground.py)")
    ap.add_argument("--hero", metavar="LIB", help="draw oaks near the camera from the heroes baked in LIB (proclib_hero.py)")
    ap.add_argument("--overrides", action="append", default=[], metavar="FILE",
                    help="an art-direction file (site_overrides.py); give the site's first, then the shot's")
    a = ap.parse_args(argv)
    if EK.np is None:
        print("numpy is needed for the erosion and ecosystem layers")
        return 2
    return build(a.site, a.out, render=a.render, sheets=not a.no_sheets, overrides=a.overrides, near=a.near, hero=a.hero)


if __name__ == "__main__":
    sys.exit(main())
