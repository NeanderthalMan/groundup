#!/usr/bin/env python3
"""Selftest for proclib.py and its Infinigen engine. Infinigen and bpy are stubbed.

    python3 proclib_selftest.py

Covers: preset parsing (season binding, fruit off, refusals), the engine's override-binding
order (the spike's trap 2: the trees module is imported before the example applies its gin
overrides), the engine's command line, material slotting, the reduction planner (wood kept,
foliage as cards or collapsed, thinning only below MIN_TRIS a copy, on the 2026-12-25 pine's
shape), the card builder, stamping and joining, the memory cap (systemd-run wrapping, a cap kill
reported as one), the sidecar's shape, the library index, the site kit's proclib_attach, and a
whole ``bake`` through a stub engine.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as P            # noqa: E402
import proclib_infinigen as W  # noqa: E402
import site_scene_kit as K         # noqa: E402

FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(textwrap.dedent(text))


def test_presets():
    r = P.resolve("pine", "winter")
    check('TreeFactory.season="winter"' in r["overrides"], "pine binds its season as a gin override")
    check("TreeFactory.fruit_chance=0.0" in r["overrides"], "trees have fruit off")
    check("random_species.pine_chance=1.0" in r["overrides"], "pine forces the pine species")
    check(P.resolve("broadleaf")["season"] == "summer", "a tree preset defaults to summer")
    check(P.resolve("bush")["season"] is None, "a non-tree preset has no season")
    check(refused(P.resolve, "bush", "winter"), "a season on a non-tree preset is refused")
    check(refused(P.resolve, "no_such_preset"), "an unknown preset is refused")
    check(refused(P.resolve, "pine", "monsoon"), "an unknown season is refused")
    check(refused(P.resolve, "rock", None, 50), "a budget under 100 is refused")
    check(P.resolve("rock")["stone"] is True, "rock asks for the Stone surface")
    check(P.resolve("pine", budget=9000)["budget"] == 9000, "--budget overrides the preset's")
    check(all(P.KINDS[k] in P.PRESETS for k in P.KINDS), "every kinds mapping names a preset")
    check(all(k in K.SCATTER_KINDS for k in P.KINDS), "every kinds mapping names a kit scatter kind")
    check(P.variant_name("pine", "summer", 3) == "pine-summer-s3"
          and P.variant_name("rock", None, 2) == "rock-s2", "variant names")
    j = P.job_for(P.resolve("pine", "autumn"), 7, "/L")
    check(j["out_glb"] == "/L/pine-autumn/pine-autumn-s7.glb", "a variant lands in lib/<key>/")
    check(j["work_dir"].startswith("/L/_work/"), "work goes under lib/_work")


def test_preset_files():
    """One preset per file in presets/: the loader and its refusals."""
    names = sorted(f[:-3] for f in os.listdir(P.PRESETS_DIR) if f.endswith(".py") and not f.startswith("_"))
    check(names == sorted(P.PRESETS) and list(P.PRESETS) == names,
          "PRESETS is exactly the files in presets/, in key order")
    with open(os.path.abspath(P.__file__)) as f:
        src = f.read()
    check("\nPRESETS = {" not in src, "no preset dict is back inside proclib.py")
    with tempfile.TemporaryDirectory() as d:
        write(os.path.join(d, "zz.py"), 'PRESET = {"factory": TREE, "overrides": EVERGREEN, "budget": 9}\n')
        write(os.path.join(d, "_skip.py"), "this is not python\n")
        write(os.path.join(d, "notes.md"), "ignored\n")
        got = P._load_presets(d)
        check(list(got) == ["zz"] and got["zz"]["factory"] == P.TREE
              and got["zz"]["overrides"] == P.EVERGREEN, "a file sees TREE and EVERGREEN; _ and non-.py skipped")
        write(os.path.join(d, "bad.py"), "ROW = {}\n")
        check(refused(P._load_presets, d), "a file with no PRESET dict is refused")
        os.remove(os.path.join(d, "bad.py"))
        write(os.path.join(d, "calc.py"), "PRESET = dict(budget=len('ab'))\n")
        check(refused(P._load_presets, d), "a file that calls a builtin is refused")


def test_species():
    S = P.SPECIES
    check(all(not S.check(p) for p in S.PARAMS.values()), "every species' parameters are well formed")
    check(S.check({"height_m": 3}) and "missing bole" in S.check({}), "a malformed species is caught")
    check(all(lt == (S.PARAMS[n]["leaf"]["type"] if S.PARAMS[n].get("leaf") else
                     "leaf_broadleaf" if S.PARAMS[n].get("form") in ("broadleaf", "shrub")
                     else "leaf_pine")
              for n, (_, lt) in S.SPECIES.items()),
          "conifers use pine needles, broadleaves and shrubs broad leaves or the leaf they name")
    check("missing stem_rise" in S.check({"form": "shrub"}), "a shrub is checked for its own keys")
    check(S.check(dict(S.PARAMS["dwarf_willow"], stem_rise=(0.1, 1.8))),
          "a shrub stem rising past vertical is caught")
    check(S.check(dict(S.PARAMS["dwarf_willow"], lean=(0.2, 1.5))), "a shrub lean past 1 is caught")
    even = S.stem_azimuths(6, 0.0, 0.0, [0.0] * 6)
    leant = S.stem_azimuths(6, 1.0, 0.0, [0.0] * 6)
    import math as _m
    check(all(abs(_m.cos(a)) < 1.0001 for a in even)
          and abs(sum(_m.cos(a) for a in even)) < 1e-9,
          "with no lean the stems spread evenly round the crown")
    check(sum(_m.cos(a) for a in leant) > 2.0 and all(_m.cos(a) >= -1e-9 for a in leant),
          "full lean crowds every stem into the half facing the lean")
    for k, sp in (("birch_dwarf", "dwarf_birch"), ("willow_dwarf", "dwarf_willow")):
        r = P.resolve(k, "autumn")
        check(r["species"] == sp and r["season"] == "autumn" and r["budget"] <= 20000
              and r["colors"]["foliage"] == P.PRESETS[k]["season_colors"]["autumn"]["foliage"],
              "%s is a seasonal shrub preset with its autumn leaf" % k)
        w = P.resolve(k, "winter")["colors"]
        check(w["foliage"] != P.PRESETS[k]["colors"]["foliage"] and w["foliage"][1] < 0.15,
              "%s's bare winter twigs are painted bark-brown, not leaf-green" % k)
        check(P._states().takes(P.resolve(k)) == ["burnt", "ash-dusted"],
              "%s takes the states its preset lists" % k)
    # the states its preset lists, and a genome whose (lo, hi) pairs are drawn, points too.
    check(S.SPECIES["oak"][1] == "leaf_v2" and not S.check(S.PARAMS["oak"]),
          "oak is a well-formed broadleaf on Infinigen's leaf_v2")
    g = S.leaf_genome({"jigsaw_depth": (3.0, 5.0), "fixed": 2,
                       "leaf_shape_control_points": [(0.0, 0.0), (0.3, (0.1, 0.2)), (1.0, 0.0)]},
                      lambda lo, hi: (lo + hi) / 2.0)
    check(g["jigsaw_depth"] == 4.0 and g["fixed"] == 2
          and g["leaf_shape_control_points"] == [(0.0, 0.0), (0.3, 0.15000000000000002), (1.0, 0.0)],
          "a leaf genome draws its (lo, hi) pairs, inside control points too")
    o = P.resolve("oak", "winter")
    check(o["season"] == "winter" and o["species"] == "oak"
          and o["states"] == ["burnt", "coppice", "stump", "windthrown", "ash-dusted"]
          and P.KINDS["oak"] == "oak", "oak is a seasonal preset with its 5.5 states, drawn for kind oak")
    check(S.PARAMS["oak"]["crown_ratio"][0] > 2 * S.PARAMS["birch"]["crown_ratio"][1],
          "the oak's crown spreads far wider than the birch's")
    check(S.check(dict(S.PARAMS["birch"], crown_peak=(0.5, 1.2))), "a broadleaf's crown_peak past 1 is caught")
    check("missing weep_m" in S.check({"form": "broadleaf"}), "a broadleaf is checked for its own keys")
    b = P.resolve("birch", "autumn")
    check(b["species"] == "birch" and b["season"] == "autumn"
          and 'TreeFactory.season="autumn"' in b["overrides"], "birch is a seasonal species preset")
    check(b["colors"]["foliage"] == P.PRESETS["birch"]["season_colors"]["autumn"]["foliage"]
          and b["colors"]["upper"] == P.PRESETS["birch"]["colors"]["upper"],
          "season_colors lays the autumn leaf over the preset's colours")
    check(P.resolve("birch", "summer")["colors"]["foliage"] == P.PRESETS["birch"]["colors"]["foliage"],
          "a season with no season_colors row keeps the preset's colours")
    tw = P.resolve("birch", "winter")["colors"]
    check(tw["twigs"][0] > tw["twigs"][1] and max(tw["twigs"]) < 0.3 < min(tw["upper"]),
          "a winter birch's bare twigs are dark red-brown, not the white upper bark")
    P.PRESETS["bogus"] = dict(P.PRESETS["birch"], season_colors={"monsoon": {}})
    check(refused(P.resolve, "bogus"), "season_colors naming an unknown season is refused")
    P.PRESETS["bogus"] = dict(P.PRESETS["spruce"], season_colors={"autumn": {}})
    check(refused(P.resolve, "bogus"), "season_colors on a seasonless preset is refused")
    del P.PRESETS["bogus"]
    check(P._states().takes(P.resolve("birch")) == ["burnt", "regrowth", "ash-dusted"],
          "birch takes the states its preset lists")
    ovoid = S.limb_lengths(30, 6, list(range(6, 28)), 10.0, 0.3, 1.0)
    top = ovoid.index(max(ovoid))
    check(0 < top < len(ovoid) - 1 and ovoid[0] < max(ovoid) and ovoid[-1] < ovoid[0],
          "a broadleaf's limbs rise to the crown peak and taper to the top (an ovoid)")
    r = P.resolve("spruce")
    check(r["species"] == "white_spruce" and r["season"] is None
          and 'TreeFactory.season="summer"' in r["overrides"]
          and "TreeFactory.fruit_chance=0.0" in r["overrides"],
          "spruce is the white spruce, seasonless, with the season pinned and fruit off")
    check(refused(P.resolve, "spruce", "winter"), "an evergreen species preset refuses a season")
    check(P.job_for(r, 3, "/L")["species"] == "white_spruce", "the job carries the species")
    check(P.job_for(P.resolve("pine"), 3, "/L")["species"] is None, "a plain preset carries none")
    P.PRESETS["bogus"] = dict(P.PRESETS["spruce"], species="nope")
    check(refused(P.resolve, "bogus"), "a preset naming an unknown species is refused")
    del P.PRESETS["bogus"]
    cone = S.whorl_lengths(20, 2, 10.0, 1.0, (1.0, 1.0))
    check(len(cone) == 18 and all(a >= b for a, b in zip(cone, cone[1:])) and cone[0] == 10.0,
          "a cone's whorls shorten steadily to the top")
    club = S.whorl_lengths(20, 0, 10.0, 0.6, (0.8, 1.9))
    check(club[17] > S.whorl_lengths(20, 0, 10.0, 0.6, (1.0, 1.0))[17], "a club top lengthens the top whorls")
    import types
    mod = types.SimpleNamespace(random_species=None)
    S.SPECIES["_stub"] = (lambda season="summer": ("T", "W", season), "leaf_pine")
    S.patch(mod, "_stub")
    check(mod.random_species("winter") == (("T", "W", "winter"), "leaf_pine"),
          "patch makes random_species return the species' skeleton, built for the season, and leaf type")
    del S.SPECIES["_stub"]
    check(refused(S.patch, mod, "nope"), "patching an unknown species is refused")
    # Larch: a deciduous conifer.
    L = S.PARAMS["larch"]
    check(S.needle_density(L, "winter") == 0.0 and S.needle_density(L, "summer") == 1.0
          and 0 < S.needle_density(L, "spring") < 1, "larch sheds its needles in winter")
    check(S.needle_density(S.PARAMS["white_spruce"], "winter") == 1.0,
          "an evergreen keeps its needles all year")
    check(S.check(dict(L, needles={"monsoon": 1.0})) and S.check(dict(L, needles={"winter": 2})),
          "a bad needles row is caught")
    lr = P.resolve("larch", "autumn")
    check(lr["species"] == "larch" and lr["season"] == "autumn"
          and 'TreeFactory.season="autumn"' in lr["overrides"], "larch is a seasonal species preset")
    check(lr["colors"]["foliage"] == P.PRESETS["larch"]["season_colors"]["autumn"]["foliage"]
          and lr["colors"]["wood"] == P.PRESETS["larch"]["colors"]["wood"],
          "season_colors lays the autumn gold over the preset's colours")
    check(P.resolve("larch", "summer")["colors"]["foliage"] == P.PRESETS["larch"]["colors"]["foliage"],
          "a season with no season_colors row keeps the preset's colours")
    P.PRESETS["bogus"] = dict(P.PRESETS["larch"], season_colors={"monsoon": {}})
    check(refused(P.resolve, "bogus"), "season_colors naming an unknown season is refused")
    P.PRESETS["bogus"] = dict(P.PRESETS["spruce"], season_colors={"autumn": {}})
    check(refused(P.resolve, "bogus"), "season_colors on a seasonless preset is refused")
    del P.PRESETS["bogus"]
    check(P._states().takes(P.resolve("larch")) == ["ash-dusted"],
          "larch takes the one state its preset lists")


def test_engine_argv_and_slots():
    a = W.generate_argv({"work_dir": "/w", "factory": "F", "seed": 5, "overrides": ["x=1", "y=2"]})
    check(a[a.index("-D") + 1] == "5", "the engine passes the seed with -D")
    check(a[a.index("--render") + 1] == "none", "the engine renders nothing")
    check("--no_ground" in a and "--save_blend" in a, "no ground plane, the .blend kept")
    check(a[a.index("--overrides") + 1:] == ["x=1", "y=2"], "overrides passed last, in order")
    fw, dw = P.FOLIAGE_WORDS, P.DROP_WORDS
    check(W.slot_of("shader_needle", fw, dw) == 1, "needles are foliage")
    check(W.slot_of("shader_birch_mat.003", fw, dw) == 0, "bark is slot 0")
    check(W.slot_of("shader_durian_shader.002", fw, dw) is None, "fruit is dropped")
    check(W.slot_of("", fw, dw) == 0, "an unnamed material is slot 0")


def test_override_order():
    """Run the engine's generate() against stub infinigen/bpy packages in a subprocess."""
    with tempfile.TemporaryDirectory() as td:
        log = os.path.join(td, "log.txt")
        write(os.path.join(td, "stublog.py"), """
            import os
            def put(s):
                with open(os.environ["STUBLOG"], "a") as fh:
                    fh.write(s + "\\n")
        """)
        write(os.path.join(td, "bpy.py"), """
            import types
            context = types.SimpleNamespace(view_layer=types.SimpleNamespace(
                objects=types.SimpleNamespace(active=None)))
        """)
        for pkg in ("infinigen", "infinigen/assets", "infinigen/assets/objects",
                    "infinigen/assets/objects/trees", "infinigen/core", "infinigen/core/util",
                    "infinigen_examples"):
            write(os.path.join(td, pkg, "__init__.py"), "")
        write(os.path.join(td, "infinigen/assets/objects/trees/generate.py"),
              "import stublog\nstublog.put('trees')\n")
        write(os.path.join(td, "infinigen/core/util/math.py"), """
            import contextlib
            @contextlib.contextmanager
            def FixedSeed(s):
                yield
        """)
        write(os.path.join(td, "infinigen_examples/generate_individual_assets.py"), """
            import argparse, sys, types
            import bpy, stublog
            stublog.put("example")
            def get_parser():
                p = argparse.ArgumentParser()
                p.add_argument("-o"); p.add_argument("-f"); p.add_argument("-n")
                p.add_argument("-D"); p.add_argument("--render")
                p.add_argument("--save_blend", action="store_true")
                p.add_argument("--no_ground", action="store_true")
                p.add_argument("--overrides", nargs="+", default=[])
                p.add_argument("--fire", action="store_true")
                p.add_argument("--hdri", action="store_true")
                p.add_argument("--no-mod", dest="no_mod", action="store_true")
                p.add_argument("--film_transparent", type=int, default=1)
                return p
            def build_scene_asset(args, cls, idx):
                root = types.SimpleNamespace(name="Root(%s)" % args.D)
                bpy.context.view_layer.objects.active = root
                return types.SimpleNamespace(name="child-mesh")
            def main(args):
                trees = "infinigen.assets.objects.trees.generate" in sys.modules
                stublog.put("main overrides=%s trees_loaded=%s" % (",".join(args.overrides), trees))
                build_scene_asset(args, None, 0)
        """)
        prog = ("import sys; sys.path[:0] = [%r, %r]; import proclib_infinigen as W; "
                "print(W.generate({'work_dir': '/w', 'factory': 'F', 'seed': 9, "
                "'overrides': ['TreeFactory.season=\"winter\"'], 'species': 'black_spruce'})); "
                "print(sys.modules['infinigen.assets.objects.trees.generate']"
                ".random_species.gu_species)") % (td, HERE)
        r = subprocess.run([sys.executable, "-c", prog], capture_output=True, text=True,
                           env=dict(os.environ, STUBLOG=log))
        lines = open(log).read().split("\n") if os.path.exists(log) else []
        check(r.returncode == 0, "generate() runs against the stubs" +
              ("" if r.returncode == 0 else ": " + r.stderr[-400:]))
        out = r.stdout.split()
        check(out[:1] == ["Root(9)"], "generate() returns the root the example made active")
        check(out[1:2] == ["black_spruce"],
              "a job's species patches the trees module's random_species before main() runs")
        check(lines[:2] == ["trees", "example"], "the trees module is imported before the example")
        check(len(lines) > 2 and "trees_loaded=True" in lines[2]
              and 'TreeFactory.season="winter"' in lines[2],
              "the overrides reach main() with the trees module already loaded")


def fake_engine(td):
    """A stand-in engine script: writes a small .glb-named file and a result."""
    path = os.path.join(td, "fake_engine.py")
    write(path, """
        import json, os, sys
        job = json.load(open(sys.argv[-1]))
        os.makedirs(os.path.dirname(job["out_glb"]), exist_ok=True)
        os.makedirs(job["work_dir"], exist_ok=True)
        open(job["out_glb"], "wb").write(b"glTF" + bytes([job["seed"]]))
        over = job["factory"] == "OverFactory"
        json.dump({"ok": True, "root": "R", "tris_before": 100000,
                   "tris_after": job["budget"] + (5 if over else -10),
                   "size_m": [1.0, 1.2, 2.5], "foliage_share": 0.4, "materials": {"0": ["a"]},
                   "faces_dropped": 0, "generate_s": 1.0, "bake_s": 0.5},
                  open(job["result"], "w"))
    """)
    return path


def test_plan_reduction():
    fol = lambda plan: sum(p["keep"] * p["tris"] for p in plan.values() if not p["wood"])  # noqa: E731
    small = {"trunk": (3000, 1), "leaf": (20, 50)}
    plan, wb = W.plan_reduction(small, 60000)
    check(all(p["keep"] == small[k][1] and p["scale"] == 1.0 for k, p in plan.items()),
          "an asset already under budget keeps every copy at full size")
    check(wb == 60000 - 1000, "under budget, the wood budget is what the foliage leaves")
    # the 2026-12-25 pine: one trunk, then twigs of needles, 124 M triangles realised
    pine = {"trunk": (600000, 1), "twig_a": (41000, 1600), "twig_b": (38000, 1500),
            "tip": (900, 40), "cone": (300, 12)}
    plan, wb = W.plan_reduction(pine, 60000)
    check(plan["trunk"]["wood"] and plan["cone"]["wood"] and not plan["twig_a"]["wood"],
          "a source placed fewer than REPEAT_MIN times is wood, more often foliage")
    check(plan["trunk"]["keep"] == 1 and plan["cone"]["keep"] == 12, "every wood copy is kept")
    tw = plan["twig_a"]
    check(tw["form"] == "cards" and tw["keep"] == 1600 and tw["scale"] == 1.0,
          "a twig of needles becomes cards on every copy, none dropped")
    check(tw["tris"] == 6, "with ~11 triangles a copy, a twig gets three crossed quads")
    check(fol(plan) + wb == 60000 and wb > 60000 - int(60000 * W.FOLIAGE_SHARE),
          "foliage the cards leave unused goes to the wood (wood %d)" % wb)
    check(W.plan_reduction(pine, 60000) == (plan, wb), "the plan is deterministic")
    tight = W.plan_reduction({"trunk": (90000, 1), "needle": (40, 100000)}, 60000)[0]["needle"]
    check(tight["form"] == "cards" and tight["tris"] == W.MIN_TRIS and 0 < tight["keep"] < 100000,
          "below MIN_TRIS a copy, copies are dropped (%d kept)" % tight["keep"])
    check(abs(tight["scale"] - min(W.MAX_SCALE, (100000.0 / tight["keep"]) ** 0.5)) < 1e-3,
          "a kept copy grows by sqrt(copies / kept), capped at MAX_SCALE")
    # the 2026-12-25 broadleaf: 610 leafy twigs of ~1.5 M triangles, 966 M realised
    oak = W.plan_reduction({"trunk": (400000, 1), "twig": (1580000, 610)}, 60000)
    check(oak[0]["twig"]["form"] == "cards" and oak[0]["twig"]["tris"] == 54,
          "a leafy twig with ~59 triangles a copy gets nine clustered crosses")
    check(fol(oak[0]) + oak[1] == 60000, "the broadleaf's foliage and wood fill the budget exactly")
    leafy = W.plan_reduction({"trunk": (90000, 1), "leaf": (30, 2000)}, 60000)[0]["leaf"]
    check(leafy["form"] == "collapse" and leafy["tris"] == 18,
          "a source that keeps COLLAPSE_MIN of itself is collapse-decimated, not carded")
    lean = {"trunk": (5000, 1), "leaf": (200, 4000)}
    plan, wb = W.plan_reduction(lean, 60000)
    check(wb >= 5000 and fol(plan) <= 55000, "light wood keeps all of itself, foliage takes the rest")
    plan, wb = W.plan_reduction({"rock": (500000, 1)}, 3000)
    check(wb == 3000 and plan["rock"]["wood"], "an asset with no foliage gives it all to the wood")
    plan, wb = W.plan_reduction({"blade": (20, 5000)}, 2000)
    check(wb == 0 and fol(plan) <= 2000, "an asset of foliage alone gives it all to the foliage")
    edge = W.plan_reduction({"a": (100000, W.REPEAT_MIN - 1), "b": (100000, W.REPEAT_MIN)}, 1000)[0]
    check(edge["a"]["wood"] and not edge["b"]["wood"], "REPEAT_MIN is the first foliage count")


def test_stamp_join():
    try:
        import numpy as np
    except ImportError:
        print("skip stamp/join: no numpy on this python")
        return
    tri = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32),
           np.array([[0, 1, 2]], np.int32), np.array([1], np.int32))
    m1, m2 = np.eye(4, dtype=np.float32), np.eye(4, dtype=np.float32)
    m2[:3, 3] = (10, 0, 0)
    v, t, s = W.stamp(tri, [m1, m2], scale=2.0)
    check(v.shape == (6, 3) and t.tolist() == [[0, 1, 2], [3, 4, 5]] and s.tolist() == [1, 1],
          "stamp places one copy per matrix with its own vertex range")
    check(v[4].tolist() == [12.0, 0.0, 0.0], "stamp scales about the copy's origin, then moves it")
    v, t, s = W.join([(v, t, s), tri])
    check(t[-1].tolist() == [6, 7, 8] and len(s) == 3, "join offsets the later part's indices")
    rng = np.random.default_rng(0)
    twig = rng.normal(size=(400, 3)).astype(np.float32) * np.array([1.0, 0.3, 0.2], np.float32)
    tw = (twig, np.arange(399, dtype=np.int32)[:, None] + np.array([0, 1, 1], np.int32),
          np.ones(399, np.int32))
    v, t, s = W.cards(tw, 1, 3)
    check(len(t) == 6 and set(s.tolist()) == {1}, "three crossed cards: six foliage triangles")
    span = v.max(0) - v.min(0)
    check(span[0] > 2 * span[1] > 0 and span[0] < (twig[:, 0].max() - twig[:, 0].min()),
          "cards lie along the twig's long axis and inside its extent")
    flat = (twig * np.array([1, 1, 0], np.float32), tw[1], tw[2])
    check(len(W.cards(flat, 1, 3)[1]) == 2, "a flat source gets one card, not a cross")
    v, t, s = W.cards(tw, 4, 3)
    check(6 < len(t) <= 24, "four clusters give up to four crosses (%d triangles)" % len(t))
    check(W.cards(tw, 4, 3)[0].tolist() == v.tolist(), "clustered cards are deterministic")
    bare = (tw[0], tw[1], np.zeros(399, np.int32))
    bark = ["", "shader_random_bark_mat.001"]           # a larch twig's slot-0 names
    check(W.card_slot(tw, bark) == 1 and W.card_slot(bare, bark) == 0
          and W.card_slot((tw[0], tw[1], np.full(399, 2, np.int32)), bark) == 1,
          "a repeated source cards as wood only when every face is wood (an accent stays foliage)")
    check(set(W.cards(bare, 1, 3, slot=W.card_slot(bare, bark))[2].tolist()) == {0},
          "a bare winter twig's cards stay wood, not needle-coloured")
    check(W.card_slot(bare, ["shader_material.003"]) == 1
          and W.card_slot(bare, ["shader_material", "shader_random_bark_mat"]) == 1
          and W.card_slot(bare, None) == 1 and W.card_slot(bare, [""]) == 1,
          "a broadleaf's leaves (slot 0, shader_material) still card as foliage, not bark"
          "; slot 0 with no bark or wood name is foliage")
    check(W.card_shape(11) == (1, 3) and W.card_shape(4) == (1, 2) and W.card_shape(59) == (9, 3),
          "card_shape: one cross up to 11 triangles a copy, then more clusters of three")
    check(W.card_shape(10 ** 6) == (W.CARD_MAX_QUADS // 3, 3), "card_shape stops at CARD_MAX_QUADS")
    n = 201
    gx, gy = np.meshgrid(np.linspace(0, 10, n), np.linspace(0, 10, n))
    plane_v = np.stack([gx.ravel(), gy.ravel(), np.zeros(n * n)], 1).astype(np.float32)
    a = (np.arange(n - 1)[None, :] + n * np.arange(n - 1)[:, None]).ravel()
    plane_t = np.concatenate([np.stack([a, a + 1, a + n + 1], 1), np.stack([a, a + n + 1, a + n], 1)])
    plane_s = (np.arange(len(plane_t)) % 2).astype(np.int32)
    plane = (plane_v, plane_t.astype(np.int32), plane_s)
    pieces = W.slabs(plane, 30000)
    check(len(pieces) == 3 and sum(len(p[1]) for p in pieces) == len(plane_t)
          and all(len(p[1]) <= 30000 for p in pieces),
          "slabs cuts 80,000 triangles into three pieces of at most 30,000, losing none")
    check(all(len(p[0]) < len(plane_v) and p[1].max() < len(p[0]) for p in pieces),
          "each slab keeps only its own vertices")
    check(W.slabs(plane, 10 ** 6)[0] is plane, "a mesh under the slab size is one piece")
    try:
        import scipy  # noqa: F401
    except ImportError:
        print("skip islands: no scipy on this python")
        return
    # two triangles sharing an edge through duplicated vertices (a soup), and one apart
    soup = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0],
                     [5, 5, 5], [6, 5, 5], [5, 6, 5]], np.float32)
    tris = np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]], np.int32)
    lab = W.islands(soup, tris)
    check(lab[0] == lab[1] != lab[2], "islands welds a soup by position before labelling")
    sv, st, ss = W.submesh((soup, tris, np.array([0, 1, 1], np.int32)), lab == lab[2])
    check(len(sv) == 3 and st.tolist() == [[0, 1, 2]] and ss.tolist() == [1],
          "submesh keeps only the vertices its faces use")


def test_cap():
    pine, rock = P.resolve("pine"), P.resolve("rock")
    check(P.cap_gb_of(pine) == 2 * pine["peak_gb"] and P.cap_gb_of(rock) == 3.0,
          "the cap is twice the preset's peak, never under 3 GB")
    check(P.cap_gb_of(pine, 5) == 5.0, "--mem-cap overrides the preset's cap")
    check(P.capped(["x"], 8, runner="") == (["x"], False), "with no systemd-run the bake runs uncapped")
    with tempfile.TemporaryDirectory() as td:
        ok, no = os.path.join(td, "ok-run"), os.path.join(td, "no-run")
        write(ok, "#!/bin/sh\nexit 0\n")
        write(no, "#!/bin/sh\nexit 1\n")
        os.chmod(ok, 0o755)
        os.chmod(no, 0o755)
        cmd, on = P.capped(["py", "eng.py", "job.json"], 8, runner=ok)
        check(on and cmd[0] == ok and "MemoryMax=8192M" in cmd and "MemorySwapMax=0" in cmd
              and cmd[cmd.index("--") + 1:] == ["py", "eng.py", "job.json"],
              "a working systemd-run wraps the engine in a scope with MemoryMax")
        check(P.capped(["x"], 8, runner=no) == (["x"], False),
              "a systemd-run that refuses (no user session) leaves the bake uncapped")
        killer = os.path.join(td, "killer.py")
        write(killer, "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n")
        saved = (P.capped, dict(P.ENGINE_PY), dict(P.ENGINE_SCRIPT), dict(P.ENGINE_SRC))
        try:
            P.capped = lambda cmd, cap, runner=None: (list(cmd), True)
            P.ENGINE_PY["infinigen"], P.ENGINE_SCRIPT["infinigen"] = sys.executable, killer
            P.ENGINE_SRC["infinigen"] = td
            job = P.job_for(pine, 1, os.path.join(td, "lib"))
            res, _w, _p = P.run_job(pine, job, cap_gb=8.0)
            check(not res["ok"] and "memory cap" in res["error"],
                  "a bake killed by its cap says so, not 'engine crashed'")
        finally:
            P.capped = saved[0]
            for d, s in zip((P.ENGINE_PY, P.ENGINE_SCRIPT, P.ENGINE_SRC), saved[1:]):
                d.clear()
                d.update(s)


def test_bake_index_attach():
    with tempfile.TemporaryDirectory() as td:
        lib = os.path.join(td, "lib")
        eng = fake_engine(td)
        P.ENGINE_PY["infinigen"], P.ENGINE_SCRIPT["infinigen"] = sys.executable, eng
        P.ENGINE_SRC["infinigen"] = td
        P.capped = lambda cmd, cap, runner=None: (list(cmd), False)   # hermetic: no systemd
        rc = P.main(["bake", "pine", "bush", "--n", "2", "--seed", "3", "--lib", lib, "--jobs", "1"])
        check(rc == 0, "bake of two presets x two variants succeeds through the engine")
        sc_path = os.path.join(lib, "pine-summer", "pine-summer-s4.json")
        sc = json.load(open(sc_path)) if os.path.exists(sc_path) else {}
        check(all(k in sc for k in P.SIDECAR_KEYS), "the sidecar carries every provenance key")
        check(sc.get("seed") == 4 and sc.get("under_budget") is True and sc.get("glb_sha256"),
              "the sidecar records seed, budget verdict and the glb's sha256")
        check('TreeFactory.season="summer"' in sc.get("overrides", []), "the sidecar keeps the overrides")
        check(not os.path.exists(os.path.join(lib, "_work", "pine-summer-s4", "ig")),
              "the work folder is removed after a success")
        write(os.path.join(lib, "pine-summer", "pine-summer-s4.ref.json"), '{"look": "x"}')
        check(P.main(["index", "--lib", lib]) == 0,
              "index skips a json in a preset folder that is not a sidecar (a .ref.json)")
        idx = json.load(open(os.path.join(lib, "library.json")))
        check(sorted(idx["presets"])[:2] == ["bush", "pine-summer"]
              and len(idx["presets"]["pine-summer"]) == 2, "library.json indexes every variant")
        check(idx["kinds"]["white_pine"] == "pine" and idx["kinds"]["fir"] == "fir"
              and idx["kinds"]["spruce"] == "spruce",
              "library.json carries the kinds table")
        check(P.main(["bake", "pine", "--n", "2", "--seed", "3", "--lib", lib, "--jobs", "1"]) == 0,
              "a second bake skips variants that exist")
        P.PRESETS["over"] = dict(P.PRESETS["bush"], factory="OverFactory")
        check(P.main(["bake", "over", "--n", "1", "--lib", lib, "--jobs", "1"]) == 1,
              "a variant left over budget exits 1")
        del P.PRESETS["over"]
        check(P.main(["bake", "spruce", "--n", "1", "--seed", "2", "--lib", lib, "--jobs", "1"]) == 0,
              "a species preset bakes through the engine")
        ssc_path = os.path.join(lib, "spruce", "spruce-s2.json")
        ssc = json.load(open(ssc_path)) if os.path.exists(ssc_path) else {}
        check(ssc.get("species") == "white_spruce" and ssc.get("season") is None
              and ssc.get("species_params", {}).get("height_m") == list(
                  P.SPECIES.PARAMS["white_spruce"]["height_m"]),
              "a species variant is keyed without a season and its sidecar records the species "
              "and its parameters")
        check(P.main(["bake", "pine", "--season", "winter", "--lib", lib, "--dry-run"]) == 0,
              "a dry run makes nothing and succeeds")
        check(not os.path.exists(os.path.join(lib, "pine-winter")), "a dry run writes nothing")

        out = os.path.join(td, "job")
        os.makedirs(out)
        kinds = [{"name": "white_pine", "count": 5}, {"name": "birch", "count": 0},
                 {"name": "palm", "count": 3}, {"name": "scrub", "count": 2}]
        n = K.proclib_attach(kinds, out, library=os.path.join(lib, "library.json"), season="winter")
        check(n == 2, "proclib_attach gives a library to mapped kinds with points only")
        sp = kinds[0].get("library", {})
        check(sp.get("preset") == "pine-summer", "a missing season falls back to another season")
        check(len(sp.get("files", [])) == 2 and all(
            os.path.exists(os.path.join(out, f)) for f in sp.get("files", [])),
            "the variants are copied into the job folder, paths job-relative")
        check("library" not in kinds[1] and "library" not in kinds[2], "unmapped or empty kinds keep their archetype")
        check(kinds[3].get("library", {}).get("preset") == "bush", "scrub draws on the bush preset")
        old = os.environ.pop("GROUNDUP_PROCLIB", None)
        os.environ.pop("D5A_PROCLIB", None)             # the older name paths.getenv falls back to
        check(K.proclib_attach([{"name": "spruce", "count": 1}], out) == 0,
              "with no library named, proclib_attach changes nothing")
        if old is not None:
            os.environ["GROUNDUP_PROCLIB"] = old


def test_colors_and_sheet():
    """Preset colours, the upper-bark split, the reference list and the sheet frame."""
    r = P.resolve("pine_scots")
    check(r["species"] == "scots_pine" and r["season"] is None and r["colors"]["upper_from"] == 0.45,
          "pine_scots: Scots pine skeleton, evergreen (no season state), upper bark from 45%")
    check(not SP_check("scots_pine"), "scots_pine's parameters pass the species check")
    check(P.job_for(r, 1, "/L")["colors"] == r["colors"], "the job carries the preset's colours")
    check(P.resolve("bush")["colors"] is None, "a preset with no colours keeps the engine's two")
    check(refused(P.check_colors, {"wood": [1, 2, 3]}), "a colour outside 0-1 is refused")
    check(refused(P.check_colors, {"upper": [0.5, 0.2, 0.1]}), "upper without upper_from is refused")
    check(refused(P.check_colors, {"bark": [0.1, 0.1, 0.1]}), "an unknown colour key is refused")
    check(P.check_colors({"twigs": [0.13, 0.05, 0.035]})["twigs"] == [0.13, 0.05, 0.035]
          and refused(P.check_colors, {"twigs": [0.1, 1.5, 0.1]}),
          "twigs is a colour key, checked like the others")
    check(W.twig_slot() == 2 + len(W.ACCENTS),
          "bare twig cards go after the accents, outside foliage_share's slots 1..1+accents")
    check(refused(P.check_colors, {"upper": [0.5, 0.2, 0.1], "upper_from": 1.2}),
          "upper_from outside (0, 1) is refused")
    try:
        import numpy as np
        z = np.array([0.0, 1.0, 5.0, 9.0, 10.0, 9.5])
        slot = np.array([0, 0, 0, 0, 0, 1])
        check(W.upper_mask(z, slot, 0.45).tolist() == [False, False, True, True, True, False],
              "upper bark: wood faces above 45% of the height, never foliage")
    except ImportError:
        print("skip upper_mask: no numpy on this python")

    with tempfile.TemporaryDirectory() as td:
        good = [{k: "x" for k in P.REF_KEYS}]
        write(os.path.join(td, "ok.json"), json.dumps(good))
        check(len(P.load_refs(os.path.join(td, "ok.json"))) == 1, "a complete reference list loads")
        bad = [dict(good[0], licence="")]
        write(os.path.join(td, "bad.json"), json.dumps(bad))
        check(refused(P.load_refs, os.path.join(td, "bad.json")), "a photo with no licence is refused")
        write(os.path.join(td, "empty.json"), "[]")
        check(refused(P.load_refs, os.path.join(td, "empty.json")), "an empty reference list is refused")
        write(os.path.join(td, "tree-winter.json"), json.dumps(good))
        check(P.refs_for("tree-winter", "tree", td) == os.path.join(td, "tree-winter.json")
              and P.refs_for("tree-summer", "tree", td) == os.path.join(td, "tree.json"),
              "a season key's own reference list wins, else the preset's")
    for s in P.SEASONS:
        lr = P.load_refs(P.refs_for("larch-" + s, "larch"))
        check(len(lr) >= 3 and all(r["licence_url"] for r in lr),
              "larch-%s cites its own licensed photos" % s)
        lr = P.load_refs(P.refs_for("birch-" + s, "birch"))
        check(P.refs_for("birch-" + s, "birch").endswith("birch-%s.json" % s)
              and len(lr) >= 3 and all(r["licence_url"] for r in lr),
              "birch-%s cites its own licensed photos" % s)
    a = P.ref_cache_path("/L", {"thumb": "https://x/a.jpg?w=1"})
    check(a.startswith("/L/_refs/") and a.endswith(".jpg")
          and a == P.ref_cache_path("/L", {"thumb": "https://x/a.jpg?w=1"}), "refs cache by URL hash")
    ortho, res = P.sheet_frame([[4.0, 5.0, 18.0], [6.0, 5.5, 14.0]])
    check(abs(ortho - 20.0) < 1e-9 and res[1] == P.SHEET_H, "the tallest variant sets one scale for all")
    check(res[0] % 2 == 0 and res[0] >= int(P.SHEET_H * 0.35), "the frame is wide enough and even")
    ortho, res = P.sheet_frame([[1.4, 1.3, 0.4], [1.0, 0.9, 0.5]])
    frame_h = ortho * res[1] / float(res[0])          # ortho spans the longer (x) side
    check(res[0] > res[1] and ortho >= 1.4 * 1.1 - 1e-9 and frame_h >= 0.5 / 0.9 - 1e-9,
          "a low, wide shrub is framed by its width, not cropped to its height")
    refs = P.load_refs(os.path.join(P.REFS_DIR, "pine_scots.json"))
    check(len(refs) >= 4 and all(r["licence"] for r in refs),
          "pine_scots cites at least four licensed reference photos")


def SP_check(name):
    import proclib_species as SP
    return SP.check(SP.PARAMS[name])


def test_bush():
    import proclib_bush as B
    check(all(not B.check(p) for p in B.PARAMS.values()), "every bush's parameters are well formed")
    check("missing height_m" in B.check({}), "a malformed bush is caught")
    check(B.check(dict(B.PARAMS["sagebrush"], leaf="flower")), "a bush may not take the flower leaf")
    r = P.resolve("sagebrush")
    check(r["bush"] == "sagebrush" and r["season"] == "summer" and r["factory"] == "BushFactory",
          "sagebrush is a seasonal bush on BushFactory, summer by default")
    check(not any("TreeFactory" in o for o in r["overrides"]),
          "a bush binds no TreeFactory season: the patch takes it from the job")
    w = P.resolve("sagebrush", "winter")
    check(w["colors"]["foliage"] != r["colors"]["foliage"] and w["colors"]["wood"] == r["colors"]["wood"],
          "season_colors lay the season's foliage over the preset's colours")
    j = P.job_for(P.resolve("sagebrush", "autumn"), 2, "/L")
    check(j["bush"] == "sagebrush" and j["season"] == "autumn"
          and j["out_glb"] == "/L/sagebrush-autumn/sagebrush-autumn-s2.glb",
          "the job carries the bush and its season")
    check(P.job_for(P.resolve("pine"), 3, "/L")["bush"] is None, "a plain preset carries no bush")
    P.PRESETS["bogus"] = dict(P.PRESETS["sagebrush"], bush="nope")
    check(refused(P.resolve, "bogus"), "a preset naming an unknown bush is refused")
    P.PRESETS["bogus"] = dict(P.PRESETS["bush"], season_colors={"summer": {"foliage": [0, 0, 0]}})
    check(refused(P.resolve, "bogus"), "season_colors on a seasonless preset is refused")
    del P.PRESETS["bogus"]
    check(P.PRESETS["sagebrush"]["states"] == ["burnt", "ash-dusted"],
          "sagebrush takes the states its preset lists")
    import types
    mod = types.SimpleNamespace()
    check(refused(B.patch, mod, "nope"), "patching an unknown bush is refused")
    try:
        import numpy as np
    except ImportError:
        return
    rng = np.random.RandomState(4)
    pts = B.crown_points(rng, 500, 2.0, 3.0, 0.3, 0.5, (0.4, 0.0))
    check(len(pts) == 500 and abs(pts[:, 2].max() - 2.0) < 1e-6 and pts[:, 2].min() >= 0.3 - 1e-6,
          "the crown cloud spans crown base to height, its squashed top still reaching the height")
    check(abs(pts[:, 0].mean() - 0.4) < 0.15 and pts[:, 0].max() - pts[:, 0].min() > 2.4,
          "the crown cloud is width across and leans by its offset")


SCRUB = ("lentisk", "kermes_oak", "cistus", "rosemary")


def test_scrub():
    """Mediterranean evergreen scrub: four bush skeletons, one preset each."""
    import proclib_bush as B
    rs = [P.resolve(k) for k in SCRUB]
    check(all(r["bush"] == k and r["factory"] == "BushFactory" for k, r in zip(SCRUB, rs)),
          "each scrub preset is its own proclib_bush.py skeleton on BushFactory")
    check(all(r["season"] is None for r in rs) and all(refused(P.resolve, k, "autumn") for k in SCRUB),
          "the scrub is evergreen: one dry-season state, no season")
    check(all(len(set(B.PARAMS[k]["season_leaves"].values())) == 1 for k in SCRUB),
          "an evergreen shrub keeps the same leaves whatever season the job names")
    check(all(r["states"] == ["burnt", "ash-dusted"] for r in rs),
          "the Mediterranean scrub can burn and be ash-dusted")
    check(len({tuple(r["colors"]["foliage"]) for r in rs}) == 4,
          "each shrub has its own dry-season foliage colour")
    check(B.PARAMS["rosemary"]["leaf"] == B.LEAF_PINE
          and all(B.PARAMS[k]["leaf"] == "leaf_broadleaf" for k in SCRUB[:3]),
          "rosemary takes the needle for its linear leaves; the other three a broad leaf")
    check(B.PARAMS["cistus"]["height_m"][1] < B.PARAMS["kermes_oak"]["height_m"][1]
          < B.PARAMS["lentisk"]["height_m"][1],
          "the cistus is the lowest and the lentisk the tallest of the scrub")
    check(all(B.PARAMS[k].get("dome") is True and B.PARAMS[k].get("foot") for k in SCRUB),
          "every scrub shrub is a mound leafy to the ground on a splayed stool, not a little tree")
    j = P.job_for(rs[0], 3, "/L")
    check(j["bush"] == "lentisk" and j["season"] is None and j["out_glb"] == "/L/lentisk/lentisk-s3.glb",
          "an evergreen bush's job names no season, so the patch builds it as summer")
    for k in SCRUB:
        check(len(P.load_refs(P.refs_for(k, k))) >= 4, "%s cites its reference photos" % k)


def test_fig():
    """The fig's two forms: the seasonal orchard fig and the banyan, whose
    aerial roots the engine draws as tubes after the bake."""
    S = P.SPECIES
    check(not S.check(S.PARAMS["fig"]) and not S.check(S.PARAMS["banyan"]),
          "both fig forms are well-formed broadleaves")
    check(S.SPECIES["fig"][1] == "leaf_maple", "the orchard fig wears Infinigen's lobed maple leaf")
    four = ["burnt", "regrowth", "windthrown", "ash-dusted"]
    f, b = P.resolve("fig", "winter"), P.resolve("fig_banyan")
    check(f["species"] == "fig" and f["states"] == four and P.KINDS["fig"] == "fig",
          "fig is a seasonal preset with the four 5.5 states, drawn for kind fig")
    check(f["colors"]["foliage"] == P.PRESETS["fig"]["season_colors"]["winter"]["foliage"],
          "the bare winter fig's twig cards are painted bark-grey")
    check(b["species"] == "banyan" and b["season"] is None and b["states"] == four
          and refused(P.resolve, "fig_banyan", "winter"), "the banyan is evergreen")
    check(S.PARAMS["banyan"]["crown_ratio"][0] > S.PARAMS["fig"]["crown_ratio"][1],
          "the banyan's crown spreads wider for its height than the orchard fig's")
    spec = S.PARAMS["banyan"]["aerial_roots"]
    check(S.roots_max_tris(spec) == 8 * 2 * 8 * 5 + 70 * (2 * 5 * 5 + 5),
          "roots_max_tris is pillars x 2 x sides x segments plus cords with their tips")
    try:
        import numpy as np
    except ImportError:
        print("skip aerial_roots: no numpy on this python")
        return
    rng = np.random.default_rng(0)
    trunk = np.stack([rng.normal(0, .5, 2000), rng.normal(0, .5, 2000),
                      rng.uniform(0, 14, 2000)], 1)
    a = rng.uniform(0, 2 * np.pi, 15000)
    r = np.sqrt(rng.uniform(0, 1, 15000)) * 12
    limbs = np.stack([r * np.cos(a), r * np.sin(a), rng.uniform(6, 9, 15000)], 1)
    V = np.vstack([trunk, limbs]).astype(np.float32)
    v, t, info = S.aerial_roots(V, spec, np.random.default_rng(5))
    v2, _, _ = S.aerial_roots(V, spec, np.random.default_rng(5))
    check(np.array_equal(v, v2), "aerial roots are the same for the same seed")
    check(info["tris"] == len(t) <= S.roots_max_tris(spec) and int(t.max()) < len(v),
          "aerial roots stay inside the triangles kept back for them, every index valid")
    check(spec["pillars"][0] <= info["pillars"] <= spec["pillars"][1]
          and spec["cords"][0] <= info["cords"] <= spec["cords"][1],
          "the drawn pillar and cord counts fall in the species' ranges")
    check(abs(float(v[:, 2].min()) + 0.05) < 0.1 and float(v[:, 2].max()) <= 9.2,
          "pillars reach the ground and no root starts above the limbs")
    empty = S.aerial_roots(trunk.astype(np.float32), spec, np.random.default_rng(1))
    check(empty[2]["pillars"] == 0 and len(empty[1]) <= S.roots_max_tris(spec),
          "a trunk with no spreading limbs grows no pillars")


def test_mangrove():
    """The red mangrove: a broadleaf standing on stilt roots (``props``)."""
    S = P.SPECIES
    check(not S.check(S.PARAMS["mangrove"]), "the mangrove is a well-formed broadleaf")
    m = P.resolve("mangrove")
    check(m["species"] == "mangrove" and m["season"] is None
          and m["states"] == ["burnt", "regrowth", "ash-dusted", "salt-killed"]
          and refused(P.resolve, "mangrove", "summer"),
          "the mangrove is evergreen and takes the four states §5.5 gives it")
    check(P.job_for(m, 1, "/nonexistent")["twig_cards"] == "foliage"
          and P.job_for(P.resolve("olive"), 1, "/nonexistent")["twig_cards"] is None,
          "the mangrove's twig cards go to foliage; other presets keep card_slot's choice")
    spec = S.PARAMS["mangrove"]["aerial_roots"]
    pr = spec["props"]
    check(S.props_max_tris(spec) == pr["n"][1] * 2 * 2 * pr["sides"] * pr["segments"]
          and S.roots_max_tris(spec) > S.props_max_tris(spec),
          "the stilt roots' worst case (every root forking) is kept back with the drop roots")
    check(S.props_max_tris(S.PARAMS["banyan"]["aerial_roots"]) == 0,
          "the banyan has no stilt roots")
    try:
        import numpy as np
    except ImportError:
        print("skip prop_roots: no numpy on this python")
        return
    rng = np.random.default_rng(0)
    trunk = np.stack([rng.normal(0, .12, 3000), rng.normal(0, .12, 3000),
                      rng.uniform(0, 7, 3000)], 1)
    a = rng.uniform(0, 2 * np.pi, 8000)
    r = np.sqrt(rng.uniform(0, 1, 8000)) * 3.5
    limbs = np.stack([r * np.cos(a), r * np.sin(a), rng.uniform(2.6, 7, 8000)], 1)
    V = np.vstack([trunk, limbs]).astype(np.float32)
    v, t, info = S.aerial_roots(V, spec, np.random.default_rng(3))
    v2, _, _ = S.aerial_roots(V, spec, np.random.default_rng(3))
    check(np.array_equal(v, v2), "the mangrove's roots are the same for the same seed")
    check(info["tris"] == len(t) <= S.roots_max_tris(spec) and int(t.max()) < len(v),
          "stilt and drop roots stay inside the triangles kept back, every index valid")
    check(pr["n"][0] <= info["props"] <= pr["n"][1] and 0 <= info["forks"] <= info["props"],
          "the drawn stilt root count falls in the species' range")
    pv, pt, pinfo = S.prop_roots(V, spec, np.random.default_rng(3))
    low = pv[pv[:, 2] < 0.05]
    spread = np.hypot(low[:, 0], low[:, 1])
    check(len(low) and float(pv[:, 2].min()) < 0.0 and float(spread.min()) > 0.6,
          "every stilt root lands in the ground, out from the trunk, not at its foot")
    check(float(pv[:, 2].max()) <= pr["top_m"][1] * (1 + pr["exit"][1]) + 3 * pr["sway_m"],
          "no stilt root leaves the trunk above top_m")


def test_dipterocarp():
    """The dipterocarp: an evergreen emergent on plank buttresses."""
    S = P.SPECIES
    check(not S.check(S.PARAMS["dipterocarp"]), "the dipterocarp is a well-formed broadleaf")
    d = P.resolve("dipterocarp")
    check(d["species"] == "dipterocarp" and d["season"] is None
          and d["states"] == ["ash-dusted"] and refused(P.resolve, "dipterocarp", "summer"),
          "the dipterocarp is evergreen and takes the one state §5.5 gives it")
    spec = S.PARAMS["dipterocarp"]["aerial_roots"]
    bt = spec["buttresses"]
    check(S.buttress_max_tris(spec) == bt["n"][1] * (4 * bt["cols"] * bt["rows"] + 2 * bt["cols"])
          and S.roots_max_tris(spec) == S.buttress_max_tris(spec),
          "the buttresses' worst case is all the roots it keeps back: no pillars, no cords")
    check(S.buttress_max_tris(S.PARAMS["mangrove"]["aerial_roots"]) == 0,
          "the mangrove has no buttresses")
    check(S.build_scale_of("dipterocarp") == S.PARAMS["dipterocarp"]["build_scale"] < 1.0
          and S.build_scale_of("oak") == 1.0 and S.build_scale_of("no_such") == 1.0,
          "only the dipterocarp is built small; every other species builds life size")
    try:
        import numpy as np
    except ImportError:
        print("skip buttresses: no numpy on this python")
        return
    rng = np.random.default_rng(0)
    a = rng.uniform(0, 2 * np.pi, 6000)
    V = np.stack([0.7 * np.cos(a), 0.7 * np.sin(a), rng.uniform(0, 30, 6000)],
                 1).astype(np.float32)
    v, t, info = S.aerial_roots(V, spec, np.random.default_rng(4))
    v2, _, _ = S.aerial_roots(V, spec, np.random.default_rng(4))
    check(np.array_equal(v, v2), "the buttresses are the same for the same seed")
    check(info["tris"] == len(t) <= S.roots_max_tris(spec) and int(t.max()) < len(v)
          and info["pillars"] == info["cords"] == 0,
          "buttresses stay inside the triangles kept back, every index valid")
    check(bt["n"][0] <= info["buttresses"] <= bt["n"][1],
          "the drawn buttress count falls in the species' range")
    r = np.hypot(v[:, 0], v[:, 1])
    check(float(v[:, 2].min()) < 0.0 and float(v[:, 2].max()) <= bt["top_m"][1] + 0.01
          and float(r.min()) > 0.3 and float(r.max()) > 0.7 + bt["top_m"][0] * 0.5 * bt["reach_m"][0],
          "every fin starts in the bark, runs out past it and stands in the ground")


def test_juniper():
    """Juniper: two evergreen bush forms, the coastal one a mound (``dome``)."""
    import proclib_bush as B
    c, a = P.resolve("juniper"), P.resolve("juniper_azores")
    check(c["bush"] == "juniper_phoenicea" and a["bush"] == "juniper_brevifolia"
          and c["factory"] == a["factory"] == "BushFactory",
          "both junipers are proclib_bush.py skeletons on BushFactory")
    check(c["season"] is None and a["season"] is None and refused(P.resolve, "juniper", "winter")
          and refused(P.resolve, "juniper_azores", "summer"), "both junipers are evergreen")
    check(c["states"] == ["burnt", "ash-dusted"] and a["states"] == ["salt-killed", "ash-dusted"],
          "the coastal juniper can burn, the Azores one can be salt-killed")
    check(P.job_for(c, 1, "/nonexistent")["twig_cards"] == "foliage"
          and P.job_for(a, 1, "/nonexistent")["twig_cards"] == "foliage",
          "a juniper's twig cards sit in its needle mass")
    check(B.PARAMS["juniper_phoenicea"].get("dome") is True
          and not B.PARAMS["juniper_brevifolia"].get("dome")
          and not any(B.PARAMS[n].get("dome") for n in ("sagebrush", "hazel")),
          "only the coastal juniper's crown is a dome")
    check(B.PARAMS["juniper_phoenicea"]["height_m"][1] < B.PARAMS["juniper_brevifolia"]["height_m"][1]
          and B.PARAMS["juniper_brevifolia"]["crown_base"][0] > 0.2,
          "the coastal juniper is the lower; the Azores juniper is bare below its crown")
    check("dome is not True or False" in B.check(dict(B.PARAMS["hazel"], dome=1)),
          "a dome must be True or False")
    for key in ("juniper", "juniper_azores"):
        refs = P.refs_for(key, key)
        check(refs and len(P.load_refs(refs)) >= 4, "%s cites its reference photos" % key)
    try:
        import numpy as np
    except ImportError:
        return
    plain = B.crown_points(np.random.RandomState(4), 500, 2.0, 3.0, 0.3, 0.5, (0.0, 0.0))
    again = B.crown_points(np.random.RandomState(4), 500, 2.0, 3.0, 0.3, 0.5, (0.0, 0.0),
                           dome=False)
    check(np.array_equal(plain, again), "dome=False draws exactly the crown it always drew")
    d = B.crown_points(np.random.RandomState(4), 500, 2.0, 3.0, 0.0, 0.5, (0.0, 0.0), dome=True)
    low = d[d[:, 2] < 0.4]
    check(len(d) == 500 and abs(d[:, 2].max() - 2.0) < 1e-6 and d[:, 2].min() >= -1e-6,
          "a dome spans the ground to the height")
    check(len(low) > 100 and np.hypot(low[:, 0], low[:, 1]).max() > 1.3,
          "a dome is widest at its foot: the crown comes down to the ground")


def test_simplifier():
    """--simplifier reaches the job and the engine's reduced()."""
    r = P.resolve("pine")
    check(P.job_for(r, 1, "/L")["simplifier"] == "blender", "a job simplifies with Blender by default")
    r["simplifier"] = "meshopt"
    check(P.job_for(r, 1, "/L")["simplifier"] == "meshopt", "the job carries --simplifier meshopt")
    check(W.SIMPLIFIERS == ("blender", "meshopt"), "the engine knows both simplifiers")
    if sys.platform.startswith("linux"):
        big = W.peak_mb()
        check(isinstance(big, int), "a stage's own peak is read from VmHWM on Linux")
        W.peak_mb()
        check(W.PEAK[0] >= big, "the run's peak survives the per-stage reset (the sidecar's "
                                "peak_rss_mb, since the reset also resets ru_maxrss)")
    try:
        import numpy as np
        import meshoptimizer  # noqa: F401
    except ImportError:
        print("skip meshopt reduction: no numpy or meshoptimizer on this python")
        return
    n = 201
    gx, gy = np.meshgrid(np.linspace(0, 10, n), np.linspace(0, 10, n))
    v = np.stack([gx.ravel(), gy.ravel(), np.sin(gx.ravel())], 1).astype(np.float32)
    a = (np.arange(n - 1)[None, :] + n * np.arange(n - 1)[:, None]).ravel()
    t = np.concatenate([np.stack([a, a + 1, a + n + 1], 1),
                        np.stack([a, a + n + 1, a + n], 1)]).astype(np.int32)
    s = (v[t][:, :, 0].mean(1) > 8).astype(np.int32) * 2     # a band of slot 2 along one edge
    was = W.SIMPLIFIER[0]
    W.SIMPLIFIER[0] = "meshopt"
    try:
        out = W.reduced_big("wood", (v, t, s), 4000)
    finally:
        W.SIMPLIFIER[0] = was
    check(len(out[1]) <= 4000 * W.STALL and out[1].max() < len(out[0]),
          "meshopt takes 80,000 triangles under a 4,000 budget, indices inside its vertices")
    check(set(np.unique(out[2]).tolist()) == {0, 2} and (out[2] == 2).sum() < (out[2] == 0).sum(),
          "meshopt keeps each slot's faces in that slot, in proportion")


def test_fetch_ref_retry():
    """A thumbnail answering 429 twice and then 200 is cached, not raised."""
    import io
    import urllib.error
    import urllib.request
    import clips
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=None):
        calls.append(req.full_url)
        if len(calls) <= 2:
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        return Resp(b"JPEGBYTES")

    real_open, real_sleep = urllib.request.urlopen, clips.SLEEP
    urllib.request.urlopen, clips.SLEEP = fake, lambda s: None
    try:
        with tempfile.TemporaryDirectory() as td:
            ref = {"thumb": "https://upload.example/a.jpg"}
            path = P.fetch_ref(td, ref)
            check(len(calls) == 3 and open(path, "rb").read() == b"JPEGBYTES",
                  "fetch_ref retries a 429 twice and caches the 200")
            P.fetch_ref(td, ref)
            check(len(calls) == 3, "a cached reference photo is not fetched again")
            urllib.request.urlopen = lambda req, timeout=None: (_ for _ in ()).throw(
                urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None))
            try:
                P.fetch_ref(td, {"thumb": "https://upload.example/b.jpg"})
                raised = False
            except urllib.error.HTTPError:
                raised = True
            check(raised, "a 404 still raises")
    finally:
        urllib.request.urlopen, clips.SLEEP = real_open, real_sleep


def main():
    test_fetch_ref_retry()
    test_simplifier()
    test_colors_and_sheet()
    test_presets()
    test_preset_files()
    test_species()
    test_bush()
    test_scrub()
    test_fig()
    test_mangrove()
    test_dipterocarp()
    test_juniper()
    test_engine_argv_and_slots()
    test_override_order()
    test_plan_reduction()
    test_stamp_join()
    test_cap()
    test_bake_index_attach()
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
