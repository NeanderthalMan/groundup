#!/usr/bin/env python3
"""Selftest for the site kit's building archetypes (kit v2) and its other plain-Python parts.

    python3 site_scene_kit_selftest.py

Plain python3, no Blender: every archetype's template is read out of site_scene_blender.py's
pure-Python section (site_scene_kit.archetypes) and built at a test footprint. Each one is
checked for valid, non-degenerate faces, consistent outward winding (every edge used once each
way, except the open foot of a building at z = 0), its height and footprint, its enclosed
volume against the closed form, and which faces carry the roof slot. The kit-side plumbing
(fill_classes, FillOut) is checked last.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import site_scene_kit as K  # noqa: E402

fails, ran = [], []
W, D, H = 10.0, 8.0, 6.0


def check(cond, msg):
    ran.append(msg)
    if not cond:
        fails.append(msg)


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def area_normal(vs, f):
    """Twice the face's vector area (Newell): its length is the area, its direction the normal."""
    n = [0.0, 0.0, 0.0]
    for i in range(len(f)):
        c = cross(vs[f[i]], vs[f[(i + 1) % len(f)]])
        n = [n[k] + c[k] for k in range(3)]
    return [x / 2 for x in n]


def volume(vs, faces):
    """Divergence theorem with the z field: an open foot at z = 0 adds nothing."""
    v = 0.0
    for f in faces:                                   # fan-triangulate: a triangle's centroid
        for k in range(1, len(f) - 1):                # is its vertex mean (a trapezoid's is not)
            t = (f[0], f[k], f[k + 1])
            v += sum(vs[i][2] for i in t) / 3 * area_normal(vs, t)[2]
    return v


def geometry(name, shape, params, open_foot, vol, top=H, reach=0.0, roof=None):
    """The common checks for one archetype; returns (verts, faces, slots)."""
    vs, faces, slots = K.archetype_mesh(shape, params, W, D, H)
    tag = "%s:" % name
    check(len(faces) == len(slots), tag + " one material slot per face")
    check(all(0 <= i < len(vs) for f in faces for i in f), tag + " face indices in range")
    check(all(len(set(f)) == len(f) >= 3 for f in faces), tag + " no repeated vertex in a face")
    check(all(math.sqrt(sum(c * c for c in area_normal(vs, f))) > 1e-6 for f in faces),
          tag + " no zero-area face")
    edges = {}
    for f in faces:
        for i in range(len(f)):
            e = (f[i], f[(i + 1) % len(f)])
            edges[e] = edges.get(e, 0) + 1
    bad = [e for e, c in edges.items() if c > 1]
    check(not bad, tag + " no edge used twice the same way (winding): %s" % bad[:3])
    lone = [e for e in edges if (e[1], e[0]) not in edges]
    if open_foot:
        check(all(vs[a][2] == 0 and vs[b][2] == 0 for a, b in lone) and lone,
              tag + " open only at the foot (z = 0)")
    else:
        check(not lone, tag + " closed: every edge has its twin")
    zs = [v[2] for v in vs]
    check(min(zs) == 0 and abs(max(zs) - top) < 1e-9, tag + " stands on z0 and tops at %s" % top)
    check(all(abs(v[0]) <= W / 2 + reach + 1e-9 and abs(v[1]) <= D / 2 + reach + 1e-9 for v in vs),
          tag + " inside the footprint (+%s m)" % reach)
    if vol is not None:
        got = volume(vs, faces)
        check(abs(got - vol) < 1e-6 * max(1.0, vol), tag + " volume %.4f, expected %.4f" % (got, vol))
    if roof is not None:
        check(sum(slots) == roof, tag + " %d roof-slot faces, found %d" % (roof, sum(slots)))
    return vs, faces, slots


def house_checks():
    """The roofed building: closed, shares only, its eaves run out past the
    walls and drop below the wall head, and the roof has depth. A flush roof on a box read as a
    block at eye height."""
    A = K.archetypes()
    check("house" in A, "the kit has the house archetype")
    for params in ({}, {"eave": 0.4, "over": 0.16, "gable_over": 0.06, "thick": 0.1},
                   {"roof": "lean", "eave": 0.55, "over": 0.14}):
        name = "house %s" % params
        o, g = params.get("over", 0.14), params.get("gable_over", 0.05)
        if params.get("roof") != "lean":              # a lean roof's back eave runs past h
            vs, faces, slots = geometry(name, "house", params, False, None, top=H,
                                        reach=max(D * o, W * g) + 1e-6)
        else:
            vs, faces, slots = K.archetype_mesh("house", params, W, D, H)
            edges = {(f[i], f[(i + 1) % len(f)]) for f in faces for i in range(len(f))}
            check(all((b, a) in edges for a, b in edges), name + ": closed")
        check(volume(vs, faces) > 0, name + ": wound outward")
        check(all(t[1] == 0 and t[3] == 0 and t[5] == 0 for t in A["house"](params)[0]),
              name + ": shares only, so it can be instanced")
        roof = [vs[i] for f, s in zip(faces, slots) if s == 1 for i in f]
        check(roof and max(abs(v[1]) for v in roof) >= D / 2 + D * o - 1e-6,
              name + ": the eaves run out past the long walls")
        check(roof and max(abs(v[0]) for v in roof) >= W / 2 + W * g - 1e-6,
              name + ": the roof runs out past the end walls")
        check(roof and min(v[2] for v in roof) < params.get("eave", 0.5) * H - 0.1,
              name + ": the eave drops below the wall head")


def version_checks():
    """The version every scene stamps is the render half's own: site_scene_blender.py refuses a
    spec naming any other (exit 3), and the v4 bump once left all six scenes stamping 3."""
    import re
    with open(os.path.join(HERE, "site_scene_blender.py"), encoding="utf-8") as fh:
        m = re.search(r"^KIT_VERSION = (\d+)\s*$", fh.read(), re.M)
    check(m is not None, "site_scene_blender.py has a KIT_VERSION line")
    if m:
        check(K.KIT_VERSION == int(m.group(1)), "site_scene_kit.KIT_VERSION %s is the render half's %s"
              % (K.KIT_VERSION, m.group(1)))
    for name in sorted(os.listdir(HERE)):
        if name.endswith("_scene.py") and name != "site_scene_kit.py":
            with open(os.path.join(HERE, name), encoding="utf-8") as fh:
                src = fh.read()
            check(not re.search(r'"version":\s*\d', src),
                  "%s stamps a literal kit version; use K.KIT_VERSION" % name)


def scatter_checks():
    """Kit v3: the scatter prototypes, the kinds and bands tables, ScatterOut."""
    import random
    import tempfile
    A = K.archetypes()
    protos = ("conifer", "broadleaf", "palm", "shrub", "reeds", "hull", "rack", "stone_stack",
              "fire_pit")
    check(set(protos) <= set(A), "the kit has the scatter prototypes: missing %s"
          % sorted(set(protos) - set(A)))
    variants = [("conifer", {"tiers": 4, "crown": 0.1}), ("conifer", {"tiers": 2, "crown": 0.4}),
                ("broadleaf", {}), ("broadleaf", {"flat": True}), ("palm", {}), ("shrub", {}),
                ("reeds", {"blades": 9}), ("hull", {}), ("hull", {"mast": True}), ("hull", {"open": True}), ("rack", {}),
                ("stone_stack", {}), ("fire_pit", {})]
    for shape, params in variants:
        name = "%s %s" % (shape, params)
        vs, faces, slots = geometry(name, shape, params, False, None)
        check(volume(vs, faces) > 0, name + ": wound outward (positive volume)")
        tv = A[shape](params)[0]
        check(all(t[1] == 0 and t[3] == 0 and t[5] == 0 for t in tv),
              name + ": shares only, so one prototype at 1 x 1 x 1 scales to every instance")
    # trees carry their foliage in slot 1, the stalk-only reeds and the stone in slot 0
    for shape in ("conifer", "broadleaf", "palm"):
        s = A[shape]({})[2]
        check(0 in s and 1 in s, "%s: trunk and foliage on two slots" % shape)
    hv, hf, _hs = K.archetype_mesh("hull", {"mast": True, "hull": 0.25}, 20.0, 5.0, 10.0)
    deck = max(v[2] for v in hv if abs(v[0]) > 1.0)
    check(deck <= 2.5 + 1e-9, "hull with a mast: the hull is its share of h, the mast the rest")

    # every kind names a prototype and a layer; every band's kinds exist and are trees
    for k, (layer, shape, m1, m2, params, aspect) in K.SCATTER_KINDS.items():
        check(layer in K.SCATTER_LAYERS, "kind %s is on a known layer" % k)
        check(shape in A, "kind %s's prototype %s exists" % (k, shape))
        check(len(K.SCATTER_KINDS) < 256, "kinds fit a byte")
    for b, band in K.BANDS.items():
        check(band.get("source"), "band %s cites its source" % b)
        check("wild" in band and "worked" in band, "band %s has its wild and worked groups" % b)
        for g in [k for k in band if k != "source"]:     # wild, worked and any group of its own
            for kind, wgt, (h0, h1) in band[g]:
                check(K.SCATTER_KINDS[kind][0] == "trees" and K.SCATTER_KINDS[kind][5],
                      "band %s/%s: %s is a tree with an aspect" % (b, g, kind))
                check(0 < h0 <= h1, "band %s: %s's heights" % (b, kind))

    # the --scatter switch
    check(K.scatter_layers(None, ("trees",)) == ("trees",), "no flag: the place's default")
    check(K.scatter_layers("all") == K.SCATTER_LAYERS and K.scatter_layers("none") == (),
          "all and none")
    check(K.scatter_layers("reeds, hulls") == ("reeds", "hulls"), "a comma list")
    try:
        K.scatter_layers("trees,boats")
        check(False, "an unknown layer is refused")
    except ValueError:
        check(True, "an unknown layer is refused")

    # ScatterOut: an off layer writes nothing, rows round-trip, yaw follows the axis
    rnd = random.Random(1)
    S = K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), layers=("trees", "hulls"),
                     band="boreal")
    check(S.tree(10, 20, 5.0, rnd) in ("spruce", "fir", "white_pine"), "a boreal wild tree")
    check(S.tree(10, 25, 5.0, rnd, "worked") in ("birch", "spruce"), "a boreal worked tree")
    check(S.reeds(0, 0, 0.5, rnd) is False, "reeds off: not written")
    check(S.yard(0, 0, 10, 8, 1, 0, lambda u, v: 1.0, rnd) == 0, "clutter off: nothing in the yard")
    check(S.hull(-50, 0, rnd, 0.0, 1.0) is True, "a moored hull")
    check(S.hull(-60, 0, rnd, 0.0, 1.0, beached_z=0.8) is True, "a hull drawn up")
    with tempfile.TemporaryDirectory() as td:
        sc = S.write(td, 7, "selftest")
        spec = {"scatter": sc}
        rows = K.scatter_rows(spec, td)
        check(sc["count"] == 4 and len(rows) == 4, "four items written")
        check(sc["layers"] == {"trees": True, "reeds": False, "hulls": True, "clutter": False},
              "the spec says which layers are on")
        moored = [r for r in rows if r[0] == "hull_moored"][0]
        check(abs(moored[8] - math.pi / 2) < 1e-6, "a hull along +v has yaw 90 degrees")
        check(moored[4] < 0 < moored[4] + moored[7] * 0.24, "a moored hull floats across z = 0")
        beached = [r for r in rows if r[0] == "hull_drawn_up"][0]
        check(beached[4] > 0 and beached[9] != 0, "a hull drawn up stands on the beach, heeled")
        surface = lambda e, n: -5.0 if e < -40 else 3.0
        check(not K.check_scatter(spec, td, surface, want=("trees", "hulls")),
              "check_scatter: a clean scatter passes: %s" % K.check_scatter(spec, td, surface,
                                                                            want=("trees", "hulls")))
        check(any("reeds" in b for b in K.check_scatter(spec, td, surface, want=("reeds",))),
              "check_scatter: a wanted layer that is off fails")
        check(any("moored hull" in b for b in K.check_scatter(spec, td, lambda e, n: 3.0,
                                                               want=("hulls",))),
              "check_scatter: a moored hull on dry ground fails")
        check(any("stands in the sea" in b for b in K.check_scatter(spec, td, lambda e, n: -5.0,
                                                                     want=())),
              "check_scatter: a tree in the sea fails")
    S2 = K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), band="mediterranean")
    n = S2.yard(0, 0, 10, 8, 1.0, 0.0, lambda u, v: 2.0, random.Random(3), n=(4, 4))
    with tempfile.TemporaryDirectory() as td:
        rows = K.scatter_rows({"scatter": S2.write(td, 1, "t")}, td)
    check(n == 4 and all(r[1] == "clutter" and r[3] < -4.0 for r in rows),
          "yard clutter stands in front of the house (its -d side)")

    # a band's own group, a table in place of a group, taller reeds, unmasted
    # hulls and a river's water
    rnd = random.Random(5)
    S3 = K.ScatterOut(lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), band="nile")
    check(S3.tree(0, 0, 70.0, rnd, "margin") in ("scrub", "acacia"), "a band's own group (nile margin)")
    check(S3.tree(5, 0, 70.0, rnd, [("coconut", 1.0, (15, 25))]) == "coconut", "a table for a group")
    S3.reeds(10, 0, 60.0, rnd, tall=(3.0, 3.0))
    S3.hull(20, 0, rnd, 0.0, 1.0, kind="hull_afloat")
    S3.hull(30, 0, rnd, 0.0, 1.0, water_z=63.0)
    with tempfile.TemporaryDirectory() as td:
        spec3 = {"scatter": S3.write(td, 1, "t")}
        rows = {r[0]: r for r in K.scatter_rows(spec3, td)}
        check(abs(rows["reeds"][4] + rows["reeds"][7] - 63.0) < 1e-4, "reeds as tall as asked")
        barge, river = rows["hull_afloat"], rows["hull_moored"]
        check(barge[4] < 0 < barge[4] + barge[7] and barge[7] < 0.5 * barge[6],
              "an unmasted hull floats and stands no taller than its depth")
        check(river[4] < 63.0 < river[4] + river[7] * 0.24, "a hull afloat on a river's water")
        check(any("moored hull" in b for b in K.check_scatter(spec3, td, lambda e, n: 3.0, want=())),
              "check_scatter holds an unmasted hull to water too")
    check(all(K.SCATTER_KINDS[k][0] == "hulls" for k in K.AFLOAT_KINDS), "the afloat kinds are hulls")


# ── the economy manifest and its layers (kit v5) ─────────────────────────

def _eco_z(u, v):
    """A test coast: sea west of u = -300, land rising east at 1 in 20, and an east-west ridge
    at v = 400, 60 m high, with a pass at u = 700 cut down to 3 m."""
    ridge = 60.0 * math.exp(-((v - 400.0) / 40.0) ** 2) * (1 - 0.95 * math.exp(-((u - 700.0) / 60.0) ** 2))
    return 0.05 * (u + 300.0) + ridge


ECO_SITES = {
    "land": [(0, -800), (1200, -800), (1200, -200), (0, -200)],
    "bay": [(-700, -300), (-380, -300), (-380, 300), (-700, 300)],
    "south": (300, 200), "north": (300, 600), "quay": (-250, 0), "store": (100, 0),
    "c1": (100, -500), "c2": (100, -150), "d1": (0, 100), "d2": (200, 100),
    "weirline": {"line": [(-330, -120), (-330, 120)]},
    "quayline": {"line": [(-270, -60), (-270, 60)]},
    "camp": {"at": (600, 0), "r": 60.0},
}
CITE = "notes/plan.md:1 'a line the caller cites'"


def eco_manifest():
    """One line for every kit: the ground and networks first, then a yard of each."""
    lines = []
    for kit, K_ in K.ECONOMY_KITS.items():
        L = K_["layer"]
        if L == "network":
            where = {"track": ("south", "north"), "sled_track": ("store", "south"),
                     "cart_track": ("quay", "store"), "irrigation_channel": ("c1", "c2"),
                     "drain": ("d1", "d2")}[kit]
            lines.append(("haulage", kit, where, None, CITE))
        elif L == "ground":
            lines.append(("farming", kit, "land", None, CITE))
        elif K_.get("along"):
            lines.append(("haulage", kit, "@tracks", 40, CITE))
        elif kit in ("weir",):
            lines.append(("fishing", kit, "weirline", 1, CITE))
        elif kit in ("bollards",):
            lines.append(("shipping", kit, "quayline", 1, CITE))
        elif K_.get("wet"):
            lines.append(("shipping", kit, "bay", 1, CITE))
        elif kit == "camp":
            lines.append(("refuge", kit, "camp", 1, CITE, {"state": "crisis"}))
        else:
            lines.append(("craft", kit, "land", 1, {"illustrative": True}))
    return lines


def foot_pts(E):
    """A few plan points on the economy's first track (the selftest's frame is plan = EN)."""
    rows = E.tracks[0]["ribbons"][0]["rows"]
    return [((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for r in rows[::5]]


def economy_checks():
    import tempfile
    A = K.archetypes()
    # the tables
    for k, (layer, shape, m1, m2, params, show) in K.ECONOMY_KINDS.items():
        check(layer in K.ECONOMY_LAYERS and layer not in ("ground", "network"),
              "economy kind %s is on an instanced layer" % k)
        check(shape in A, "economy kind %s's prototype %s exists" % (k, shape))
        check(show and show > 0, "economy kind %s says how far it reads (show_m)" % k)
        if shape in A:
            tv, faces, slots = A[shape](params)
            check(all(t[1] == 0 and t[3] == 0 and t[5] == 0 for t in tv),
                  "economy kind %s: shares only, so one prototype scales to every instance" % k)
    check(len(K.ECONOMY_KINDS) < 256, "economy kinds fit a byte")
    yard = ("fence_run", "cargo_stack", "log_pile", "sledge", "mound", "kiln", "slipway", "figure",
            "smoke", "post", "sheerlegs", "beast", "cart", "scaffold")
    check(set(yard) <= set(A), "the kit has the work-yard prototypes: missing %s" % sorted(set(yard) - set(A)))
    for shape, params in [("fence_run", {}), ("fence_run", {"posts": 4}), ("cargo_stack", {}),
                          ("cargo_stack", {"kind": "jar"}), ("cargo_stack", {"kind": "ingot"}),
                          ("cargo_stack", {"kind": "basket"}), ("log_pile", {}), ("sledge", {}),
                          ("mound", {}), ("kiln", {}), ("slipway", {}), ("figure", {}), ("smoke", {}),
                          ("post", {}), ("sheerlegs", {}), ("beast", {}), ("beast", {"pack": True}),
                          ("cart", {}), ("scaffold", {}), ("scaffold", {"levels": 1})]:
        name = "%s %s" % (shape, params)
        vs, faces, slots = geometry(name, shape, params, False, None)
        check(volume(vs, faces) > 0, name + ": wound outward (positive volume)")
    for kit, K_ in K.ECONOMY_KITS.items():
        check(K_["layer"] in K.ECONOMY_LAYERS, "kit %s is on a known layer" % kit)
        check(K_["role"] in ("producer", "store", "network", "other"), "kit %s has a role" % kit)
        check(K_.get("members") or K_.get("ground") or K_.get("mode"),
              "kit %s draws something (members, ground or a network mode)" % kit)
        check(not K_.get("ground") or K_["ground"] in K.GROUND_USE, "kit %s's ground zone exists" % kit)
        check(not K_.get("mode") or K_["mode"] in K.NETWORK_MODES, "kit %s's mode exists" % kit)
        for mb in K_.get("members", []):
            check(mb["kind"] in K.ECONOMY_KINDS, "kit %s's member %s is a kind" % (kit, mb["kind"]))
            check(mb["at"] in ("centre", "cluster", "row", "beside", "pen", "along"),
                  "kit %s's member %s is placed a known way" % (kit, mb["kind"]))
    for g, G in K.GROUND_USE.items():
        check(G["pattern"] in ("plain", "plots", "strips", "bands") and G["tones"]
              and 0 < G["mix"] <= 1, "ground use %s has tones, a pattern and a mix" % g)

    # the manifest parser
    good = K.parse_economy([
        ("timber", "felling_tract", "land", 3, "notes/site_plan.md:183 'cut-over timber'"),
        ("timber", "log_rafts", "bay", 2, {"illustrative": True, "trade": "timber"}),
        ("haulage", "sled_track", ("quay", "store"), None, CITE),
        {"trade": "grain", "kit": "granary", "where": "land", "scale": 1, "source": CITE,
         "opts": {"to": "store", "mode": "wheel"}},
    ])
    check(len(good) == 4 and good[1]["illustrative"] and good[1]["source"] is None
          and good[0]["source"].startswith("notes/site_plan.md"), "parse_economy: cited and illustrative lines")
    check(good[2]["where"] == ["quay", "store"] and good[2]["role"] == "network", "a network's pair")
    check(good[3]["wheels"] and not good[0]["animals"], "the line records wheels and animals")
    check(K.parse_economy([("x", "byre", "land", 1, CITE)])[0]["animals"], "a byre draws animals")
    bad_cases = [
        (("timber", "sawmill", "land", 1, CITE), "unknown kit"),
        (("haulage", "track", "quay", None, CITE), "two sites"),
        (("farming", "pasture", "land", 4, CITE), "no scale"),
        (("craft", "kiln", "land", 0, CITE), "positive number"),
        (("craft", "kiln", "land", 1, ""), "no source"),
        (("craft", "kiln", "land", 1, {"trade": "craft"}), "illustrative: True"),
        (("craft", "kiln", "land", 1, {"illustrative": True, "trade": "fishing"}), "not the line's"),
        (("craft", "kiln", "land", 1, CITE, {"colour": "red"}), "unknown opts"),
        (("craft", "kiln", "land", 1, CITE, {"mode": "hovercraft"}), "unknown mode"),
        (("trade", "cargo", "land", 1, CITE, {"goods": ["silk"]}), "goods are"),
        (("craft", "kiln"), "a line is"),
        (("", "kiln", "land", 1, CITE), "no trade"),
    ]
    for ln, want in bad_cases:
        try:
            K.parse_economy([ln])
            check(False, "parse_economy refuses %r (%s)" % (ln, want))
        except ValueError as ex:
            check(want in str(ex), "parse_economy refuses %r with %r: %s" % (ln, want, ex))
    try:
        K.parse_economy([("craft", "kiln", "land", 0, CITE), ("x", "nope", "land", 1, CITE)])
    except ValueError as ex:
        check("line 0" in str(ex) and "line 1" in str(ex), "parse_economy names every bad line")

    # least-cost tracks: over the pass, not over the ridge; no wheel over it at all; not to sea
    got = K.least_cost_path(_eco_z, (300, 200), (300, 600), "foot", step=10.0)
    check(got is not None, "a foot track crosses the ridge")
    if got:
        pts, steep = got
        cross = min(pts, key=lambda p: abs(p[1] - 400))
        check(abs(cross[0] - 700) < 120, "the foot track takes the pass at u 700 (crossed at %.0f)" % cross[0])
        check(pts[0] == (300, 200) and pts[-1] == (300, 600), "the track starts and ends on its sites")
    wall = lambda u, v: 0.05 * (u + 300) + 30.0 * math.exp(-((v - 400.0) / 40.0) ** 2)
    check(K.least_cost_path(wall, (300, 200), (300, 600), "wheel", step=10.0) is None,
          "no wheel track over a ridge with no pass")
    st = K.least_cost_path(wall, (300, 200), (300, 600), "foot", step=10.0)
    check(st is not None and any(st[1]), "on foot the same ridge is climbed by steps")
    island = lambda u, v: -5.0 if 0 < u < 100 else 5.0
    check(K.least_cost_path(island, (-50, 0), (150, 0), "foot", step=10.0) is None,
          "no track across water")

    # the whole manifest, one line for every kit
    lines = eco_manifest()
    E1 = K.Economy(lines, ECO_SITES, _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), seed=3,
                   state="crisis").build()
    check(not E1.problems, "the full manifest builds with no problems: %s" % E1.problems[:4])
    by_kit = {r["kit"]: r for r in E1.results}
    for kit in K.ECONOMY_KITS:
        check(kit in by_kit and (by_kit[kit]["placed"] > 0 or by_kit[kit]["tracks"]),
              "kit %s draws something from its manifest line (%s)" % (kit, by_kit.get(kit)))
    check({t["mode"] for t in E1.tracks} >= set(K.NETWORK_MODES), "every network mode is laid")
    cart = [t for t in E1.tracks if t["mode"] == "wheel"][0]
    check(sum(rb["material"] == "rut" for rb in cart["ribbons"]) == 2, "a wheel track has two ruts")
    foot = [t for t in E1.tracks if t["mode"] == "foot"][0]
    check(any(rb["material"] == "verge" for rb in foot["ribbons"]), "a track has a verge")
    n_x = K.Economy.RIBBON_ACROSS
    check(all(len(rw) == 5 + n_x for t in E1.tracks for rb in t["ribbons"] for rw in rb["rows"]),
          "track ribbons are draped sweep rows [le ln re rn z_0..z_%d zbot]" % (n_x - 1))
    # draped, not a slab: both edges under the ground and the top within a
    # hand's breadth of it, so no side face shows at eye height -- on E1's ground and on a 30%
    # cross-slope, where the old max-of-ground-plus-0.25 top stood ~1.75 m proud of the low edge
    bad = 0
    for t in E1.tracks:
        for rb in t["ribbons"]:
            for rw in (rb["rows"] if rb["material"] != "rut" else ()):   # ruts sit on the track
                zl, zr = E1.z(rw[0], rw[1]), E1.z(rw[2], rw[3])
                if rw[4] > zl + 0.011 or rw[3 + n_x] > zr + 0.011:
                    bad += 1
    check(bad == 0, "every track row is draped: both edges at or under the ground (%d bad)" % bad)
    tilt = K.Economy.__new__(K.Economy)
    tilt.z = lambda u, v: 0.3 * u
    tilt.uv_to_en = lambda u, v: (u, v)
    rows = tilt._ribbon([(0.0, 0.0), (0.0, 10.0), (0.0, 20.0)], 2.5, 0.05)
    proud = max(max(z - 0.3 * (rw[0] + (rw[2] - rw[0]) * j / (n_x - 1))
                    for j, z in enumerate(rw[4:4 + n_x])) for rw in rows)
    check(proud <= 0.06, "on a 30%% cross-slope a track stands at most 6 cm proud (%.2f m)" % proud)
    fires = sum(1 for r in E1.results if K.ECONOMY_KITS[r["kit"]].get("fire") and r["placed"])
    with tempfile.TemporaryDirectory() as td:
        blk = E1.write(td, "selftest")
        spec = {"economy": blk}
        rows = K.economy_rows(spec, td)
        check(blk["instances"]["count"] == len(rows) > 0, "instances round-trip (%d)" % len(rows))
        check(sum(1 for r in rows if r[0] == "smoke") == fires,
              "smoke over every fire the manifest lights (%d fires)" % fires)
        check(all(kd["show_m"] > 0 for kd in blk["instances"]["kinds"]), "every kind carries show_m")
        check(blk["ground"] and all(len(g["ring"]) >= 3 and g["tones"] for g in blk["ground"]),
              "ground-use zones carry their ring and tones")
        check([m["source"] for m in blk["manifest"]][:1] == [CITE], "the manifest's citations reach the spec")
        check(all(r[1] == K.ECONOMY_KINDS[r[0]][0] for r in rows), "each row carries its kind's layer")
        hulls = [r for r in rows if r[0] == "hull_loading"]
        check(hulls and all(_eco_z(r[2], r[3]) < 0 for r in hulls), "a hull loading is afloat")
        dry = [r for r in rows if r[1] in ("production", "wear") and r[0] not in
               ("weir_panel", "log_pile", "hull_loading")]
        check(all(_eco_z(r[2], r[3]) >= 0 for r in dry), "work yards stand on dry ground")
        blob = open(os.path.join(td, "economy.f32"), "rb").read()
    E2 = K.Economy(lines, ECO_SITES, _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), seed=3,
                   state="crisis").build()
    with tempfile.TemporaryDirectory() as td:
        E2.write(td, "selftest")
        check(open(os.path.join(td, "economy.f32"), "rb").read() == blob, "the economy is deterministic")

    # states, layers, links, and the problems it reports
    E3 = K.Economy(lines, ECO_SITES, _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0), seed=3).build()
    check(not any(r["kit"] == "camp" for r in E3.results), "a crisis line stays out of the plain state")
    E4 = K.Economy([("craft", "kiln", "land", 2, CITE)], ECO_SITES, _eco_z, lambda u, v: (u, v),
                   (1.0, 0.0, 0.0, 1.0), layers=("production",)).build()
    names = {E4.kinds[k] for k in E4.kind}
    check("kiln" in names and not names & {"figure", "smoke"}, "life off: no people, no smoke")
    E5 = K.Economy([("grain", "granary", "land", 1, CITE, {"to": "store", "mode": "sled"})], ECO_SITES,
                   _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0)).build()
    check(E5.results[0]["reaches"] == "store" and E5.tracks, "a store's yard joined to its site by a track")
    E6 = K.Economy([("x", "kiln", "nowhere", 1, CITE), ("x", "carts", "@tracks", 10, CITE),
                    ("x", "weir", "land", 1, CITE), ("x", "kiln", "camp", 40, CITE)], ECO_SITES,
                   _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0)).build()
    pr = " | ".join(E6.problems)
    check("no site named nowhere" in pr, "a line naming no site is reported")
    check("no wheel track" in pr, "carts with no wheel track to stand on are reported")
    check("line site" in pr, "a weir on a zone is reported")
    check("placed" in pr and "of 40" in pr, "a yard count the zone cannot hold is reported")
    cl = K.Clear()
    cl.box(0, -800, 1200, -200)
    E7 = K.Economy([("x", "kiln", "land", 1, CITE)], ECO_SITES, _eco_z, lambda u, v: (u, v),
                   (1.0, 0.0, 0.0, 1.0), clear=cl).build()
    check(E7.problems and not E7.kind, "yards keep off the scene's named features")
    check(E4.blocked(*E4.results[0]["units"][0], 1.0), "the economy's yards block the scene's later fill")
    check(any(E1.blocked(*p, 0.0) for p in foot_pts(E1)), "its tracks do too")
    spread_checks()


def spread_checks():
    """A kit's spread covers its zone between the yards, keeps off them and the tracks, and
    never moves a yard."""
    for kit, K_ in K.ECONOMY_KITS.items():
        for per_ha, mb in K_.get("spread", []):
            check(per_ha > 0 and mb["kind"] in K.ECONOMY_KINDS,
                  "kit %s spreads a known kind at a positive density" % kit)
    lines = [("haulage", "track", ("c1", "c2"), None, CITE),
             ("timber", "felling_tract", "land", 3, CITE)]
    args = (ECO_SITES, _eco_z, lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0))
    E = K.Economy(lines, *args, seed=5).build()
    kit = dict(K.ECONOMY_KITS["felling_tract"])
    K.ECONOMY_KITS["felling_tract"] = dict(kit, spread=[])
    try:
        bare = K.Economy(lines, *args, seed=5).build()
    finally:
        K.ECONOMY_KITS["felling_tract"] = kit
    fell = [r for r in E.results if r["kit"] == "felling_tract"][0]
    check(fell["units"] == [r for r in bare.results if r["kit"] == "felling_tract"][0]["units"],
          "a spread never moves the line's yards")
    stump = E.index["stump"]
    spots = [(E.rows[8 * i], E.rows[8 * i + 1]) for i, k in enumerate(E.kind) if k == stump]
    n_bare = sum(1 for k in bare.kind if k == stump)
    area_ha = 1200 * 600 / 1e4
    check(len(spots) - n_bare > 0.5 * 180.0 * area_ha,
          "the spread lays stumps over the whole zone (%d beyond the yards' %d)" % (len(spots) - n_bare, n_bare))
    check(all(0 <= u <= 1200 and -800 <= v <= -200 for u, v in spots), "every stump is inside the zone")
    far = [p for p in spots if min(math.hypot(p[0] - a, p[1] - b) for a, b in fell["units"]) > 60.0]
    check(len(far) > 100, "stumps stand far from any yard, not only round them (%d)" % len(far))
    yard_spots = {(round(bare.rows[8 * i], 2), round(bare.rows[8 * i + 1], 2))
                  for i, k in enumerate(bare.kind) if k == stump}
    spread = [p for p in spots if (round(p[0], 2), round(p[1], 2)) not in yard_spots]
    track = [t for t in E.tracks if t["mode"] == "foot"][0]
    rows = max(track["ribbons"], key=lambda rb: abs(rb["rows"][0][0] - rb["rows"][0][2]) +
               abs(rb["rows"][0][1] - rb["rows"][0][3]))["rows"]   # the widest ribbon: the verge
    segs = [(((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2),
             math.hypot(a[2] - a[0], a[3] - a[1]) / 2) for a, b in zip(rows, rows[1:])]
    check(any(0 <= p[0] <= 1200 and -800 <= p[1] <= -200 for s in segs for p in s[:2]),
          "the fixture's track crosses the zone")

    def seg_d(p, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        f = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1e-9)))
        return math.hypot(p[0] - a[0] - f * dx, p[1] - a[1] - f * dy)
    on = [p for p in spread if any(seg_d(p, a, b) < hw for a, b, hw in segs)]
    check(not on, "no spread stump stands on a track (%d of %d do)" % (len(on), len(spread)))


def look_plugin_checks():
    """the kit loads a look plugin by name or file, and refuses a broken one."""
    import tempfile
    import site_look
    d = tempfile.mkdtemp()
    good = os.path.join(d, "site_look_toy.py")
    with open(good, "w") as fh:
        fh.write("def look_for(root, variant):\n    return {'kinds': ['toy']}\n"
                 "def prepare(path, name, look):\n    return []\n"
                 "def apply(scene):\n    pass\n")
    bad = os.path.join(d, "site_look_bad.py")
    with open(bad, "w") as fh:
        fh.write("def look_for(root, variant):\n    return None\n")
    old = os.environ.pop("GROUNDUP_SITE_LOOK", None)
    os.environ.pop("D5A_SITE_LOOK", None)               # the older name paths.getenv falls back to
    try:
        check(K.look_plugin() is None, "no look unless GROUNDUP_SITE_LOOK asks for one")
        os.environ["GROUNDUP_SITE_LOOK"] = good
        p = K.look_plugin()
        check(p is not None and p.look_for("", {}) == {"kinds": ["toy"]}, "a plugin file loads by path")
        sys.path.insert(0, d)
        os.environ["GROUNDUP_SITE_LOOK"] = "toy"
        check(K.look_plugin() is not None, "a plugin loads by name as site_look_<name>")
        try:
            site_look.load_path(bad)
            check(False, "a plugin without prepare and apply is refused")
        except ImportError:
            check(True, "a plugin without prepare and apply is refused")
    finally:
        if old is None:
            os.environ.pop("GROUNDUP_SITE_LOOK", None)
        else:
            os.environ["GROUNDUP_SITE_LOOK"] = old


def scene_fault_checks():
    """dv-tt0xh.3.18: walls through buildings, towers no wider than their wall, roads short of bridges."""
    ring = K.footprint_ring(0.0, 0.0, 60.0, 8.0)          # a long hall, corners 30 m either side
    check(K.wall_cuts(ring, [((0.0, -50.0), (0.0, 50.0))], 5.5),
          "wall_cuts catches a wall crossing a footprint between its corners")
    check(not K.wall_cuts(ring, [((0.0, 50.0), (0.0, 80.0))], 5.5), "wall_cuts passes a wall well clear")
    check(K.wall_cuts(ring, [((-40.0, 7.0), (40.0, 7.0))], 5.5), "wall_cuts catches a wall grazing an edge")

    def wall(name, y, half, typ="defence"):
        rows = [[x, y - half, x, y + half, 4.0, 0.0] for x in range(-100, 101, 10)]
        return {"rows": rows, "material": "stone", "props": {"name": name, "type": typ}}

    def hall(name, e, n, w=60.0, d=8.0):
        return {"at": [e, n], "shape": "house", "dims": [w, d, 5.0], "rot_deg": 0.0, "base": 0.0,
                "props": {"name": name}}
    spec = {"walls": [wall("The wall", 0.0, 3.5)], "points": [hall("Long hall", 0.0, 0.0)], "lines": []}
    check(len(K.wall_building_problems(spec)) == 1, "a wall through a long hall is one problem")
    spec["points"] = [hall("Hall", 0.0, 30.0)]
    check(K.wall_building_problems(spec) == [], "a hall 26 m clear of the wall passes")
    spec["points"] = [hall("Hall", 0.0, 9.0)]
    check(K.wall_building_problems(spec) != [] and K.wall_building_problems(spec, clear_m=0.5) == [],
          "a hall 1.5 m off the wall's face fails the default clearance and passes a smaller override")
    check(K.wall_building_problems(spec, clear_by_wall={"The wall": 0.5}) == [],
          "a per-wall clearance overrides the default")
    check(K.wall_building_problems(spec, exempt=("Hall",)) == [], "an exempt footprint may touch the wall")
    spec["walls"] = [wall("A corral", 0.0, 0.3, typ="enclosure")]
    spec["points"] = [hall("Shelter", 0.0, 0.0)]
    check(K.wall_building_problems(spec) == [], "only defence walls are tested, not a corral's")
    gate = wall("The wall", 0.0, 3.5)
    gate["rows"] = [r for r in gate["rows"] if not -30 <= r[0] <= 30]
    spec["walls"], spec["points"] = [gate], [hall("Granary", 0.0, 0.0, 20.0, 8.0)]
    check(K.wall_building_problems(spec) == [], "a gap in a wall's rows is a gate, not wall")
    spec["walls"], spec["points"] = [wall("The wall", 0.0, 3.5)], [hall("Outer gate 3 tower L", 0.0, 0.0, 6.0, 6.0)]
    check(K.wall_building_problems(spec) == [], "a gate or tower named footprint belongs to its wall")

    def tower(r):
        return {"at": [0.0, 0.0], "shape": "cyl", "dims": [r, 7.5], "rot_deg": 0.0, "base": 0.0,
                "props": {"name": "Rampart tower 1", "type": "defence"}}
    spec = {"walls": [wall("The ramparts", 0.0, 3.5)], "points": [tower(4.2)], "lines": []}
    check(len(K.wall_tower_problems(spec)) == 1, "a 4.2 m tower on a 7 m wall is 0.7 m proud: a problem")
    spec["points"] = [tower(6.5)]
    check(K.wall_tower_problems(spec) == [], "a 6.5 m tower on a 7 m wall stands proud")
    check(K.wall_building_problems(spec) == [], "a tower is not a footprint the wall may not touch")

    def bridge(hump, ring_):
        return {"at": [0.0, 0.0], "shape": "bridge", "dims": [20.0, 6.0, 5.0], "rot_deg": 0.0, "base": 1.0,
                "params": {"hump": hump, "ring": ring_, "rise": 0.8}, "props": {"name": "Bridge \u2014 The road"}}

    def road(z, reach):
        rows = [[x, -2.0, x, 2.0, z] for x in (-10.0, 10.0) if abs(x) <= reach]
        return {"rows": rows, "props": {"name": "The road"}}
    end_z = 1.0 + 5.0 * (1 - 0.3)
    spec = {"walls": [], "points": [bridge(0.3, True)], "lines": [road(end_z, 10.0)]}
    check(K.bridge_problems(spec) == [], "a road meeting both ends at the deck's height passes")
    spec["lines"] = [road(end_z, 0.0)]
    check(sum("does not reach" in b for b in K.bridge_problems(spec)) == 2, "a road short of a bridge at both ends fails")
    spec["lines"] = [road(end_z + 0.6, 10.0)]
    check(any("off the deck" in b for b in K.bridge_problems(spec)), "a road 0.6 m off the deck fails")
    spec["lines"], spec["points"] = [road(end_z, 10.0)], [bridge(0.0, False)]
    check(any("arch does not read" in b for b in K.bridge_problems(spec)), "a flat bridge with no arch ring fails")
    check(K.scene_fault_problems({"walls": [], "points": [], "lines": []}) == [], "an empty spec passes")


def main():
    look_plugin_checks()
    scene_fault_checks()
    A = K.archetypes()
    new = {"pitched", "hipped", "parapet", "courtyard", "stepped", "roundhouse", "leanto",
           "awning", "dock"}
    check(new <= set(A), "the kit has the nine v2 archetypes: missing %s" % sorted(new - set(A)))
    check(len(new) >= 6, "at least six new archetypes")

    # v1's two shapes, unchanged
    geometry("box", "box", {}, True, W * D * H, roof=1)
    geometry("pyramid", "pyramid", {}, True, W * D * H / 3, roof=0)

    # pitched: walls to the eave, a gable roof on the length w
    e = 0.6
    vs, f, s = geometry("pitched", "pitched", {"eave": e}, True,
                        W * D * e * H + W * D * (1 - e) * H / 2, roof=2)
    ridge = [v for v in vs if abs(v[2] - H) < 1e-9]
    check(len(ridge) == 2 and abs(abs(ridge[0][0] - ridge[1][0]) - W) < 1e-9,
          "pitched: the ridge runs the whole length")

    # hipped: a ridge of 40% of w; the volume is the prism plus the two hip pyramids
    r = 0.4
    roof_v = (1 - e) * H * (W * r * D / 2 + (W - W * r) * D / 3)
    geometry("hipped", "hipped", {"eave": e, "ridge": r}, True, W * D * e * H + roof_v, roof=4)

    # parapet: a flat roof sunk below a parapet of `parapet` m, walls `thick` m
    t, p = 0.4, 0.9
    geometry("parapet", "parapet", {"thick": t, "parapet": p}, True,
             W * D * H - (W - 2 * t) * (D - 2 * t) * p, roof=1)

    # courtyard: wings of fixed depth round an open court, and a court as a share of the plot
    geometry("courtyard (wing)", "courtyard", {"wing": 3.0}, True,
             (W * D - (W - 6) * (D - 6)) * H, roof=4)
    geometry("courtyard (court)", "courtyard", {"court": [0.5, 0.25]}, True,
             (W * D - (W * .5) * (D * .25)) * H, roof=4)
    geometry("courtyard (wing x,y)", "courtyard", {"wing": [2.0, 3.0]}, True,
             (W * D - (W - 4) * (D - 6)) * H)

    # stepped: tiers inset all round, and terraced from the front only
    n, ins = 3, 0.1
    vol = sum((W * (1 - 2 * k * ins)) * (D * (1 - 2 * k * ins)) * H / n for k in range(n))
    geometry("stepped", "stepped", {"steps": n, "inset": ins}, True, vol, roof=4 * (n - 1) + 1)
    vol = sum(W * (D * (1 - k * ins)) * H / n for k in range(n))
    geometry("stepped (front)", "stepped", {"steps": n, "inset": ins, "front_only": True}, True, vol,
             roof=n)

    # roundhouse: an n-gon wall to the eave, a drooping lip, a cone to the apex
    seg, ev, o = 12, 0.45, 0.6
    vs, f, s = geometry("roundhouse", "roundhouse", {"seg": seg, "eave": ev, "overhang": o}, True,
                        None, reach=o, roof=2 * seg)
    check(len(vs) == 3 * seg + 1, "roundhouse: wall foot, wall head, eave lip and apex")
    check(abs(max(v[0] for v in vs) - (W / 2 + o)) < 1e-9, "roundhouse: the eave overhangs the wall")
    wall_top = max(v[2] for i, v in enumerate(vs) if seg <= i < 2 * seg)
    check(abs(wall_top - ev * H) < 1e-9, "roundhouse: the wall stops at the eave")

    # turfhouse: a turf hump on banked walls, closed, with a walled porch; the
    # bank runs out past the walls and every hump face is turf (slot 1)
    bank = 1.2
    vs, f, s = geometry("turfhouse", "turfhouse", {"bank": bank}, False, None, top=H, reach=bank + 0.9)
    check(sum(1 for x in s if x == 0) == 6, "turfhouse: only the porch is walling")
    eave_ring = [v for v in vs if abs(v[2] - 0.32 * H) < 1e-9]
    check(len(eave_ring) == 4 and max(abs(v[0]) for v in eave_ring) == W / 2,
          "turfhouse: the bank meets the walls at the eave")
    check(min(v[2] for v in vs if abs(v[0]) < 1e-9 and abs(v[1]) < 1e-9) < H,
          "turfhouse: the ridge sags at its middle")
    # awning with bays: posts between the corners as well, still closed solids
    vs, f, s = geometry("awning (bays)", "awning", {"bays": 4}, False, None)
    check(sum(1 for x in s if x == 0) == 6 * (4 + 2 * 3), "awning (bays): four corner posts and three pairs between")
    # stack: a tapering flue, closed
    vs, f, s = geometry("stack", "stack", {"top": 0.5}, False, None)
    check(max(v[0] for v in vs if v[2] > 0.9 * H) < 0.7 * max(v[0] for v in vs),
          "stack: the mouth is narrower than the foot")
    # bridge: the old flat deck unchanged, and the humped one closed with its ring proud
    A_old = K.archetype_mesh("bridge", {}, W, D, H)
    check(all(abs(v[2] - H) < 1e-9 for v in A_old[0] if v[2] > 0.95 * H and v[2] <= H + 1e-9),
          "bridge: without a hump the deck is level")
    vs, f, s = K.archetype_mesh("bridge", {"hump": 0.4, "ring": 0.12, "rise": 0.55, "round": 0.55,
                                            "seg": 16, "par": 0.15}, W, D, H)
    deck_ends = [v[2] for v in vs if abs(abs(v[0]) - W / 2) < 1e-9 and abs(abs(v[1]) - D / 2) < 1e-9]
    check(max(deck_ends) < H,
          "bridge (humped): the deck is lower at its ends than at the crown")
    check(max(abs(v[1]) for v in vs) > D / 2 + 0.1, "bridge (humped): the arch ring stands off the face")
    check(len(f) == len(s) and all(0 <= i < len(vs) for fc in f for i in fc), "bridge (humped): indices")

    # lean-to: the front wall at `low` of h, the roof sloping up to the back
    lo = 0.55
    geometry("leanto", "leanto", {"low": lo}, True, W * D * H * (1 + lo) / 2, roof=1)

    # awning: four closed posts under a closed canopy that slopes up to the back
    th, ps, low = 0.12, 0.18, 0.75
    vs, f, s = geometry("awning", "awning", {"thick": th, "post": ps, "low": low}, False, None, roof=6)
    check(len(f) == 30, "awning: four posts and a canopy, six faces each")
    canopy = W * D * th
    posts = ps * ps * ((low * H - th) * 2 + (H - th) * 2)
    check(abs(volume(vs, f) - (canopy + posts)) < 1e-6, "awning: volume is canopy plus posts")

    # dock: a deck on two rows of piles
    piles, deck, pile = 6, 0.5, 0.35
    vs, f, s = geometry("dock", "dock", {"piles": piles, "deck": deck, "pile": pile}, False,
                        W * D * deck + 2 * piles * pile * pile * (H - deck), roof=6 * 2 * piles)
    check(min(v[2] for i, v in enumerate(vs) if i < 8) == H - deck, "dock: the deck sits on top")

    # the kit side: extra keys pass into the spec, plain triples still work
    cl = K.fill_classes([("a", "dwelling", "box"),
                         ("b", "tent", "roundhouse", {"params": {"seg": 8}, "material2": "hide"})],
                        [3, 4])
    check(cl[0] == {"name": "a", "material": "dwelling", "shape": "box", "count": 3},
          "fill_classes: a plain triple")
    check(cl[1]["params"] == {"seg": 8} and cl[1]["material2"] == "hide" and cl[1]["count"] == 4,
          "fill_classes: params and material2 carried")
    F = K.FillOut([("a", "dwelling", "box"), ("b", "tent", "dock", {"params": {"piles": 4}})],
                  lambda u, v: (u, v), (1.0, 0.0, 0.0, 1.0))
    F.add("b", 1, 2, 0, 3, 4, 5)
    check(F.count == [0, 1] and list(F.cls) == [1], "FillOut indexes a class with extras")
    try:
        K.archetypes()["nope"]
        check(False, "an unknown shape is a KeyError")
    except KeyError:
        check(True, "an unknown shape is a KeyError")

    scatter_checks()
    economy_checks()
    house_checks()
    version_checks()
    dem_checks()
    diagonal_valley_checks()
    glo30_checks()
    for m in fails:
        print("FAIL", m)
    print("%d checks, %d failed" % (len(ran), len(fails)))
    return 1 if fails else 0


# ── real terrain ─────────────────────────────────────────────────────────

FIXTURES = os.path.join(HERE, "data", "dem_fixtures")
# The boxes the committed fixtures answer: NOAA's own bytes (raw response + url/sha256 sidecar,
# exactly as dem_box caches them), so the real-data checks run offline on any host.
CORRIENTES_BOX = (21.80, 22.05, -84.75, -84.45)    # the Bay of Corrientes, Cuba, round 84.60 W
CADIZ_BOX = (36.60, 36.76, -6.85, -6.50)           # the shelf west of Cadiz


def _synthetic(lat, lon):
    return 100.0 + 2000.0 * (lat - 21.0) - 500.0 * (lon + 85.0)


def _centres(r0, r1, c0, c1):
    res = K.ETOPO["res_deg"]
    return ([-90 + (r + 0.5) * res for r in range(r0, r1 + 1)],
            [-180 + (c + 0.5) * res for c in range(c0, c1 + 1)])


class FakeNoaa:
    """Answers both sources' URLs from _synthetic, in each one's own format; ``down`` names the
    sources that fail. Counts every request."""

    def __init__(self, down=()):
        self.down, self.calls = set(down), []

    def __call__(self, url):
        import re
        self.calls.append(url)
        if "erddap" in url:
            if "erddap" in self.down:
                raise OSError("erddap is down")
            a = [float(x) for x in re.findall(r"\(([-0-9.]+)\)", url)]
            res = K.ETOPO["res_deg"]                       # ERDDAP snaps to the nearest index
            r0, r1 = [int(round((x + 90.0) / res - 0.5)) for x in a[:2]]
            c0, c1 = [int(round((x + 180.0) / res - 0.5)) for x in a[2:]]
            lats, lons = _centres(r0, r1, c0, c1)
            rows = ["latitude,longitude,z", "degrees_north,degrees_east,m"]
            for la in reversed(lats):                      # ERDDAP serves latitude descending
                rows += ["%.10f,%.10f,%.4f" % (la, lo, _synthetic(la, lo)) for lo in lons]
            return ("\n".join(rows) + "\n").encode()
        if "thredds" in self.down:
            raise OSError("thredds is down")
        name = re.search(r"15s_([NS]\d\d[EW]\d\d\d)_surface", url).group(1)
        north = int(name[1:3]) * (1 if name[0] == "N" else -1)
        west = int(name[4:7]) * (1 if name[3] == "E" else -1)
        tr, tc = (north + 90) // 15 - 1, (west + 180) // 15
        (a, b), (c, d) = [(int(x), int(y)) for x, y in re.findall(r"%5B(\d+):1:(\d+)%5D", url)]
        lats, lons = _centres(tr * 3600 + a, tr * 3600 + b, tc * 3600 + c, tc * 3600 + d)
        out = ["Dataset {", "} x;", "-" * 45, "z.z[%d][%d]" % (len(lats), len(lons))]
        out += ["[%d], " % i + ", ".join("%.4f" % _synthetic(la, lo) for lo in lons)
                for i, la in enumerate(lats)]
        out += ["", "z.lat[%d]" % len(lats), ", ".join(repr(x) for x in lats), "",
                "z.lon[%d]" % len(lons), ", ".join(repr(x) for x in lons), ""]
        return "\n".join(out).encode()


def refuse(url):
    raise OSError("offline: %s" % url)


def dem_checks():
    import hashlib
    import random
    import tempfile
    check(K._tile_name(K._row(29.95) // 3600, K._col(31.1) // 3600) == "N30E030",
          "tile: Giza's pyramids are in N30E030 (15-30 N, 30-45 E)")
    check(K._tile_name(K._row(30.02) // 3600, K._col(31.1) // 3600) == "N45E030",
          "tile: north of 30 N is N45E030")
    check(K._tile_name(K._row(22.0) // 3600, K._col(-84.6) // 3600) == "N30W090", "tile: the Bay of Corrientes N30W090")
    check(K._tile_name(K._row(36.68) // 3600, K._col(-6.7) // 3600) == "N45W015", "tile: Cadiz N45W015")
    rnd = random.Random(8)
    with tempfile.TemporaryDirectory() as tmp:
        box = (21.90, 21.97, -84.66, -84.55)
        f = FakeNoaa()
        d = K.dem_box(*box, cache=tmp, fetch=f)
        check(len(f.calls) == 1 and "erddap" in f.calls[0], "dem_box asks ERDDAP first, once")
        err = max(abs(d.at(la, lo) - _synthetic(la, lo)) for la, lo in
                  ((rnd.uniform(box[0], box[1]), rnd.uniform(box[2], box[3])) for _ in range(200)))
        check(err < 1e-3, "bilinear is exact on a linear field (max error %.2g m)" % err)
        check(abs(d.z(21.93, -84.6) - d.at(21.93, -84.6) - 65.0) < 1e-9, "z() is on the -65 m datum")
        raw = f(f.calls[0])
        check(d.sources[0]["sha256"] == hashlib.sha256(raw).hexdigest(),
              "provenance carries the sha256 of the bytes NOAA served")
        check(d.sources[0]["url"] == f.calls[0], "provenance carries the URL")
        f2 = FakeNoaa(down=("erddap", "thredds"))
        d2 = K.dem_box(*box, cache=tmp, fetch=f2)
        check(not f2.calls and d2.v == d.v, "a second build reads the cache and asks nobody")
        with open(d.sources[0]["cache"], "ab") as fh:
            fh.write(b"0")
        f3 = FakeNoaa()
        K.dem_box(*box, cache=tmp, fetch=f3)
        check(len(f3.calls) == 1, "a cache file whose sha256 no longer matches is fetched again")
    with tempfile.TemporaryDirectory() as tmp:
        box = (29.97, 30.03, 31.05, 31.15)              # across the N30/N45 tile seam
        f = FakeNoaa(down=("erddap",))
        d = K.dem_box(*box, cache=tmp, fetch=f)
        th = [u for u in f.calls if "thredds" in u]
        check(len(th) == 2 and len(d.sources) == 2, "ERDDAP down: THREDDS, one request per tile (%d)" % len(th))
        err = max(abs(d.at(la, 31.1) - _synthetic(la, 31.1)) for la in (29.975, 29.999, 30.0, 30.001, 30.025))
        check(err < 1e-3, "the two tiles stitch at 30 N (max error %.2g m)" % err)
        try:
            K.dem_box(*box, cache=os.path.join(tmp, "none"), fetch=refuse)
            check(False, "no source and no cache is an error")
        except RuntimeError:
            check(True, "no source and no cache is an error")
        try:
            d.at(31.0, 31.1)
            check(False, "a point outside the box is an error")
        except ValueError:
            check(True, "a point outside the box is an error")
        try:
            K.dem_provenance(d, "  ")
            check(False, "a plan on the DEM with no below-450 m statement is refused")
        except ValueError:
            check(True, "a plan on the DEM with no below-450 m statement is refused")
        p = K.dem_provenance(d, "the plan's own detail")
        check(p["citekey"] == "noaa-2022-etopo" and len(p["sources"]) == 2 and p["below_450_m"],
              "the provenance block names the citation, both sources and the detail statement")
        # DemGround in a toy frame: lowpass of a linear plan is the plan; of a ripple, ~nothing
        mlat, mlon = 110860.0, 111320.0 * math.cos(math.radians(30.0))

        def to_ll(e, n):
            return (30.0 + n / mlat, 31.1 + e / mlon)

        def to_en(la, lo):
            return ((lo - 31.1) * mlon, (la - 30.0) * mlat)

        g = K.DemGround(to_ll, (-2000, 2000), (-2000, 2000), cache=tmp, fetch=FakeNoaa())
        lin = g.lowpass(lambda e, n: 0.01 * e - 0.02 * n + 5.0, to_en)
        err = max(abs(lin(e, n) - (0.01 * e - 0.02 * n + 5.0)) for e, n in ((0, 0), (900, -1300), (-1700, 400)))
        check(err < 0.05, "lowpass keeps a plan's large shapes (max %.3f m)" % err)
        rip = g.lowpass(lambda e, n: 10.0 * math.sin(2 * math.pi * e / 150.0), to_en)
        amp = max(abs(rip(e, 0.0)) for e in range(-1500, 1500, 37))
        check(amp < 1.5, "lowpass keeps ~10%% of a 10 m, 150 m-wave ripple, a 400 m cell mean (left %.2f m)" % amp)
        check(abs(g.z(0.0, 0.0) - (_synthetic(30.0, 31.1) + 65.0)) < 1e-3, "DemGround.z is the DEM on the datum")

    # the real ground, from the committed fixtures (NOAA's bytes; no network)
    # The Bay of Corrientes: down 84.60 W the terrace stands ~+75 m over the datum and the bay
    # head falls to under -1,000 m within 4.6 km on the 15s grid: the last cell at +74 m is
    # 21.9271 N, the first under -1,000 m 21.8854 N. Checked as the data has it.
    era = K.dem_box(*CORRIENTES_BOX, cache=FIXTURES, fetch=refuse)
    prof = [(la / 1e4, era.z(la / 1e4, -84.60)) for la in range(218400, 220201, 2)]
    top = max(z for la, z in prof if la >= 21.92)
    hi = [la for la, z in prof if z >= 73.0]
    lo = [la for la, z in prof if z <= -1000.0]
    gap = (min(hi) - max(lo)) * 110.75 if hi and lo else None
    check(73.0 <= top <= 82.0, "the Bay of Corrientes' terrace at the bay head stands %.0f m over the datum (~+75)" % top)
    check(gap is not None and 4.0 <= gap <= 5.2,
          "the Bay of Corrientes' bay-head bluff: ~+75 m to under -1,000 m in %s km at 84.60 W (the grid's 4.6)"
          % (gap if gap is None else round(gap, 2)))
    shore = [la for la, z in prof if z >= 0.0]
    check(shore and abs(min(shore) - 21.92) <= 0.01,
          "the -65 m shore crosses 84.60 W at %s N (~21.925)" % (shore and round(min(shore), 4)))
    gad = K.dem_box(*CADIZ_BOX, cache=FIXTURES, fetch=refuse)
    cross = [lo / 1e4 for lo in range(-68000, -66001, 5)
             if (gad.z(36.68, lo / 1e4) >= 0.0) != (gad.z(36.68, (lo + 5) / 1e4) >= 0.0)]
    check(any(abs(x + 6.70) <= 0.03 for x in cross),
          "Cadiz's -65 m shore crosses 36.68 N near 6.70 W (crossings %s)" % cross)


def _fine_fill(f, n):
    """Priority flood (8 neighbours) of f(x, y) sampled on an n x n grid over [0, 1]^2 from its
    edge; returns the deepest fill, where it is, and the grid's samples."""
    import heapq
    z = [[f(i / (n - 1), j / (n - 1)) for j in range(n)] for i in range(n)]
    fl = [row[:] for row in z]
    seen = [[i in (0, n - 1) or j in (0, n - 1) for j in range(n)] for i in range(n)]
    heap = [(fl[i][j], i, j) for i in range(n) for j in range(n) if seen[i][j]]
    heapq.heapify(heap)
    while heap:
        h, i, j = heapq.heappop(heap)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                ii, jj = i + di, j + dj
                if 0 <= ii < n and 0 <= jj < n and not seen[ii][jj]:
                    seen[ii][jj] = True
                    fl[ii][jj] = max(fl[ii][jj], h)
                    heapq.heappush(heap, (fl[ii][jj], ii, jj))
    return max((fl[i][j] - z[i][j], (i, j)) for i in range(n) for j in range(n))


def diagonal_valley_checks():
    """a valley one cell wide on the lattice's diagonal drains through the sampled
    ground, as it does through the raw cells with 8 neighbours; bilinear alone dams it."""
    res, N = K.ETOPO["res_deg"], 9
    r0, c0 = K._row(41.0), K._col(29.0)
    vals = [300.0] * (N * N)
    for k in range(1, N):                      # cells (1,1) .. (8,8): 100 m falling 5 m a cell,
        vals[k * N + k] = 100.0 - 5.0 * k      # out over the box's corner
    vals[4 * N + 4] = 74.0                     # (4,4) a pit 1 m under (5,5), spilling on the diagonal

    def ll(fr, fc):
        return -90 + (r0 + fr + 0.5) * res, -180 + (c0 + fc + 0.5) * res

    for drain in (False, True):
        d = K.Dem(r0, c0, N, N, vals, [], drain=drain)

        def f(x, y):
            return d.at(*ll(x * (N - 1), y * (N - 1)))

        line = [f(t / 400.0, t / 400.0) for t in range(50, 401)]
        low, rise = line[0], 0.0               # the most the line climbs over a point behind it
        for z in line:
            low = min(low, z)
            rise = max(rise, z - low)
        deep, at = _fine_fill(f, 97)
        if not drain:
            check(rise > 50.0 and deep > 50.0,
                  "bilinear alone dams the diagonal valley (rises %.1f m along it, fills %.1f m)" % (rise, deep))
            continue
        check(sorted(d.diagonal_cuts()) == [(k, k) for k in range(1, N - 1)],
              "every square on the valley is cut, and none off it: %s" % sorted(d.diagonal_cuts()))
        check(rise <= 1.0 + 1e-6,
              "the valley's floor never rises on the way out but over the pit's 1 m spill (%.2f m)" % rise)
        check(deep <= 1.0 + 1e-6,
              "sampled at 1/12 of a cell, the ground holds no more water than the raw cells "
              "do with 8 neighbours, the pit's 1 m (%.2f m at %s)" % (deep, at))
        cells = max(abs(d.at(*ll(i, j)) - vals[i * N + j]) for i in range(N) for j in range(N))
        check(cells < 1e-9, "the cut leaves every cell centre at its own height (%.2g m)" % cells)
        jump = 0.0
        for k in range(1, N - 1):              # the cut is zero on a square's edges: continuous
            for s in (0.13, 0.5, 0.87):
                for a, b in (((k + s, k - 1e-9), (k + s, k + 1e-9)), ((k - 1e-9, k + s), (k + 1e-9, k + s))):
                    jump = max(jump, abs(d.at(*ll(*a)) - d.at(*ll(*b))))
        check(jump < 1e-4, "the cut surface is continuous across the squares' edges (%.2g m)" % jump)
        plain = K.Dem(r0, c0, N, N, vals, [], drain=False)
        far = max(abs(d.at(*ll(k + 0.2, k + 0.8)) - plain.at(*ll(k + 0.2, k + 0.8))) for k in range(1, N - 1))
        check(far < 1e-9, "away from the diagonal the ground is bilinear (%.2g m)" % far)
    # the same lattice under the datum's sea: a land bridge between diagonal stretches of sea
    # is left standing
    sea = [z - 400.0 if z < 300.0 else 0.0 for z in vals]
    d = K.Dem(r0, c0, N, N, sea, [], drain=True)
    check(not d.diagonal_cuts(), "no cut where the diagonal's ends are under the datum's sea: %s"
          % sorted(d.diagonal_cuts()))


# ── Copernicus GLO-30 ─────────────────────────────────────────────────────

def _glo30_tile(lat_s, lon_w, n=360):
    """A synthetic GLO-30-shaped GeoTIFF's bytes: n x n samples on a 10x coarser lattice than the
    real tiles (res 1/360 deg; GLO30 res_deg is patched to match), pixel-is-point, the origin half
    a pixel beyond the NW corner as Copernicus writes it, height _synthetic(lat, lon)."""
    import array
    import uuid
    from osgeo import gdal
    res = 1.0 / n
    path = "/vsimem/glo30_%s.tif" % uuid.uuid4().hex
    ds = gdal.GetDriverByName("GTiff").Create(path, n, n, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((lon_w - res / 2, res, 0.0, lat_s + 1 + res / 2, 0.0, -res))
    ds.SetMetadataItem("AREA_OR_POINT", "Point")
    buf = array.array("f", [_synthetic(lat_s + 1 - i * res, lon_w + j * res)
                            for i in range(n) for j in range(n)])
    ds.GetRasterBand(1).WriteRaster(0, 0, n, n, buf.tobytes())
    ds = None
    f = gdal.VSIFOpenL(path, "rb")
    gdal.VSIFSeekL(f, 0, 2)
    size = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = gdal.VSIFReadL(1, size, f)
    gdal.VSIFCloseL(f)
    gdal.Unlink(path)
    return data


def glo30_checks():
    import hashlib
    import tempfile
    try:
        from osgeo import gdal  # noqa: F401
    except ImportError:
        print("SKIP glo30_checks: no osgeo (GDAL's Python bindings)")
        return
    check(K.glo30_tile_name(29, 31) == "N29_00_E031_00", "glo30 tile name N29_00_E031_00")
    check(K.glo30_tile_name(-6, -85) == "S06_00_W085_00", "glo30 tile name S06_00_W085_00")
    tiles = {K.glo30_tile_name(21, -85): _glo30_tile(21, -85),
             K.glo30_tile_name(22, -85): _glo30_tile(22, -85)}
    pins = {k: hashlib.sha256(v).hexdigest() for k, v in tiles.items()}
    calls = []

    def fetch(url):
        calls.append(url)
        return next(v for k, v in tiles.items() if k in url)
    real = K.GLO30["res_deg"]
    K.GLO30["res_deg"] = 1.0 / 360
    try:
        with tempfile.TemporaryDirectory() as tmp:
            box = (21.97, 22.03, -84.66, -84.55)            # straddles the two tiles' seam at 22 N
            d = K.glo30_box(*box, cache=tmp, fetch=fetch, pins=pins)
            check(len(calls) == 2, "glo30_box fetches the two tiles the box straddles: %d" % len(calls))
            worst = max(abs(d.at(la, lo) - _synthetic(la, lo))
                        for la in (21.975, 21.999, 22.0, 22.001, 22.02) for lo in (-84.65, -84.6, -84.56))
            check(worst < 1e-2, "glo30 reads the plane back across the seam (pixel-is-point "
                                "aligned): worst %.4f m" % worst)
            check(abs(d.z(22.01, -84.6) - d.at(22.01, -84.6) - K.DATUM_OFFSET_M) < 1e-9,
                  "glo30 z is on the -65 m datum")
            d3 = K.glo30_box(*box, cache=tmp, fetch=refuse, pins=pins, stride=3)
            check(len(calls) == 2, "a second glo30_box reads the cache, never the network")
            w3 = max(abs(d3.at(la, lo) - _synthetic(la, lo)) for la in (21.98, 22.0, 22.02)
                     for lo in (-84.65, -84.6))
            check(abs(d3.grid[2] - 3.0 / 360) < 1e-12 and w3 < 1e-2,
                  "stride 3 block-averages to a 3-sample lattice centred on its blocks: %.4f m" % w3)
            p = K.dem_provenance(d3, "the plan's detail")
            check(p["dataset"].startswith("Copernicus") and "caveat" in p and "below_90_m" in p,
                  "glo30 provenance names Copernicus, its caveat and the 90 m detail scale")
            bad = dict(pins)
            bad[K.glo30_tile_name(22, -85)] = "0" * 64
            try:
                K.glo30_box(*box, cache=tmp, fetch=refuse, pins=bad)
                check(False, "a tile whose sha256 differs from its pin is refused")
            except ValueError as ex:
                check("refusing" in str(ex), "a tile whose sha256 differs from its pin is refused")
            try:
                K.glo30_box(*box, cache=tmp, fetch=refuse, pins={})
                check(False, "an unpinned tile is refused")
            except ValueError:
                check(True, "an unpinned tile is refused")
            # the real pins: the two tiles under Giza's frame are pinned
            check({"N29_00_E031_00", "N30_00_E031_00"} <= set(K.GLO30_PINS),
                  "Giza's two GLO-30 tiles are pinned")
    finally:
        K.GLO30["res_deg"] = real


if __name__ == "__main__":
    sys.exit(main())
