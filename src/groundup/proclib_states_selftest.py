#!/usr/bin/env python3
"""Selftest for proclib_states.py, the library's seven shared states.

    python3 proclib_states_selftest.py

Needs numpy; no Blender, no Infinigen, no baked library. A synthetic tree (trunk, branches,
a foliage crown), a herb and a stone stand in for baked variants. Covers: the .glb writer and
reader (round trip, y-up to z-up, slots from material names), the shared operations (clip and
its cut points, the cap's hull and facing, islands and keep_main, cluster decimation under a
budget), which presets take which state (every state on at least two of proclib's existing
presets, coppice never on a conifer, a preset's own ``states`` list), each state's geometry and
paint on the synthetic plants, determinism, and the library side: ``make`` writes
``<key>@<state>`` with its sidecar, ``states_index`` lists it, and proclib's
``build_index`` keeps it out of ``presets`` so the site kit never draws a state by accident.
"""
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import numpy as np
except ImportError:                       # tools/run_selftests.py counts a missing dep as skipped
    print("SKIP: numpy is missing on this host")
    sys.exit(0)
import proclib as P              # noqa: E402
import proclib_states as S       # noqa: E402
import site_scene_kit as K           # noqa: E402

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


# ── synthetic plants ───────────────────────────────────────────────────────────────────────
def cylinder(r, z0, z1, seg=12, axis=None, base=(0, 0, 0), slot=0, rings=8):
    """A capless tube from z0 to z1 (or along ``axis`` from ``base``), in ``rings`` bands so
    its faces are small, as a baked variant's are."""
    a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ring = np.stack([r * np.cos(a), r * np.sin(a)], 1)
    V = np.vstack([np.c_[ring, np.full(seg, z)] for z in np.linspace(z0, z1, rings + 1)])
    if axis is not None:                 # tilt +z onto ``axis``
        ax = np.asarray(axis, float) / np.linalg.norm(axis)
        z = np.array([0, 0, 1.0])
        v = np.cross(z, ax)
        c = float(z @ ax)
        vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        R = np.eye(3) + vx + vx @ vx / (1 + c)
        V = V @ R.T
    V = V + np.asarray(base, float)
    T = []
    for k in range(rings):
        b = k * seg
        for i in range(seg):
            j = (i + 1) % seg
            T += [(b + i, b + j, b + seg + i), (b + j, b + seg + j, b + seg + i)]
    return S.Mesh(V, np.array(T), np.full(len(T), slot))


def fc(m, slot):
    """Centres of ``m``'s faces in ``slot``."""
    return m.V[m.T[m.S == slot]].mean(1)


def blob(c, r, n=60, slot=1, seed=0):
    """A crown: many small leaf triangles scattered in a sphere."""
    rng = np.random.default_rng(seed)
    p = rng.standard_normal((n, 3))
    p = p / np.linalg.norm(p, axis=1)[:, None] * r * rng.uniform(0.3, 1, (n, 1)) + c
    V, T = [], []
    for i, q in enumerate(p):
        V += [q, q + (0.2, 0, 0.05), q + (0, 0.2, 0.1)]
        T.append((3 * i, 3 * i + 1, 3 * i + 2))
    return S.Mesh(np.array(V), np.array(T), np.full(n, slot))


def tree(H=8.0):
    trunk = cylinder(0.18, 0.0, H * 0.9)
    branches = [cylinder(0.05, 0, 1.6, 6, axis=(math.cos(a), math.sin(a), 0.5),
                         base=(0, 0, H * (0.45 + 0.08 * k)))
                for k, a in enumerate(np.linspace(0, 2 * math.pi, 6, endpoint=False))]
    crown = blob((0, 0, H * 0.72), 1.6, n=400)
    return S.merge(trunk, *branches, crown)


def herb(H=0.8):
    blades = [cylinder(0.01, 0, H, 4, axis=(0.2 * math.cos(a), 0.2 * math.sin(a), 1),
                       base=(0.03 * math.cos(a), 0.03 * math.sin(a), 0), slot=1)
              for a in np.linspace(0, 2 * math.pi, 7, endpoint=False)]
    return S.merge(*blades)


SRC = [{"name": "d5a_slot0", "rgba": [0.35, 0.25, 0.15, 1], "slot": 0},
       {"name": "d5a_slot1", "rgba": [0.25, 0.4, 0.2, 1], "slot": 1}]
PINE, BROAD, BUSH, GRASS, ROCK = (P.resolve("pine"), P.resolve("broadleaf"), P.resolve("bush"),
                                  P.resolve("grass"), P.resolve("rock"))


def run(m, state, recipe, form=None, seed=7, budget=60000):
    return S.apply_state(m, SRC, state, form, S.habit_of(recipe), S.conifer_of(recipe), seed, budget)


# ── tests ──────────────────────────────────────────────────────────────────────────────────
def test_glb(td):
    m = tree()
    mats = [{"name": "d5a_slot0", "rgba": [0.3, 0.2, 0.1, 1]},
            {"name": "d5a_slot1.x", "rgba": [0.1, 0.5, 0.1, 1]}]
    p = os.path.join(td, "t.glb")
    digest = S.write_glb(p, m.V, m.T, m.S, mats)
    check(digest == S.sha256(p), "write_glb returns the file's sha256")
    V, T, Sl, rm = S.read_glb(p)
    check(len(T) == m.tris, "glb round trip keeps every triangle")
    check(abs(V[:, 2].max() - m.V[:, 2].max()) < 1e-4 and abs(V[:, 2].min()) < 1e-4,
          "glb round trip keeps z-up heights (written y-up, read back z-up)")
    check((Sl == 1).sum() == (m.S == 1).sum(), "a material named d5a_slot1… reads back as foliage")
    check([x["name"] for x in rm] == ["d5a_slot0", "d5a_slot1.x"], "material names survive")
    with open(p, "rb") as fh:
        blob_ = fh.read()
    doc = json.loads(blob_[20:20 + int.from_bytes(blob_[12:16], "little")])
    pos = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    check(abs(pos["max"][1] - m.V[np.unique(m.T[m.S == 0])][:, 2].max()) < 1e-4,
          "on disk the height is glTF's +y, with the min/max glTF requires")


def test_clip_cap():
    sq = S.Mesh([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], [(0, 1, 2), (0, 2, 3)], [0, 0])
    out, pts = S.clip(sq, sq.V[:, 2] - 0.25)
    area = 0.5 * np.linalg.norm(np.cross(out.V[out.T[:, 1]] - out.V[out.T[:, 0]],
                                         out.V[out.T[:, 2]] - out.V[out.T[:, 0]]), axis=1).sum()
    check(abs(area - 0.25) < 1e-9, "clip keeps exactly the area under the plane (0.25 of a 1 m square)")
    check(len(pts) and np.allclose(pts[:, 2], 0.25), "clip's cut points lie on the plane")
    check(out.V[:, 2].max() <= 0.25 + 1e-12, "nothing above the plane survives")
    a = np.linspace(0, 2 * math.pi, 40, endpoint=False)
    ring = np.c_[np.cos(a), np.sin(a), np.full(40, 0.5)]
    lid = S.cap(ring, 2)
    fn = np.cross(lid.V[lid.T[:, 1]] - lid.V[lid.T[:, 0]], lid.V[lid.T[:, 2]] - lid.V[lid.T[:, 0]])
    check((fn[:, 2] > 0).all(), "a cap faces up")
    check(abs(0.5 * fn[:, 2].sum() - math.pi) < 0.02, "a cap over a unit circle has area ~pi")
    check((lid.S == 2).all(), "a cap takes the slot it is given")
    check(S.cap(np.zeros((2, 3)), 2) is None, "fewer than three points: no cap")
    two = S.merge(cylinder(0.1, 0, 1, seg=16), S.transformed(cylinder(0.1, 0, 1, seg=16), move=(1, 0, 0)))
    cut, segs = S.clip(two, two.V[:, 2] - 0.42)
    lids = S.caps(segs, 2)
    lab = S.islands(lids)
    check(len(set(lab.tolist())) == 2, "caps closes each stem apart (two stems, two lids, no lid "
                                       "spanning the gap)")
    check(np.allclose(lids.V[:, 2], 0.42), "the lids sit on the cut")
    check(abs(0.5 * np.cross(lids.V[lids.T[:, 1]] - lids.V[lids.T[:, 0]],
                             lids.V[lids.T[:, 2]] - lids.V[lids.T[:, 0]])[:, 2].sum()
              - 2 * 16 / 2 * 0.01 * math.sin(2 * math.pi / 16)) < 1e-6,
          "each lid is its stem's 16-gon, area for area")


def test_islands_decimate():
    big = cylinder(0.2, 0, 3, seg=24)
    small = S.transformed(cylinder(0.02, 0, 0.1, seg=4), move=(3, 0, 2.0))   # a loose twig, aloft
    both = S.merge(big, small)
    lab = S.islands(both)
    check(len(set(lab.tolist())) == 2, "islands finds the two separate parts")
    kept = S.keep_main(both, 0.2)
    check(kept.tris == big.tris, "keep_main drops a part under its share of the largest")
    root = S.transformed(cylinder(0.02, 0, 1.0, seg=4), move=(1.5, 0, 0))   # a stilt root
    kept = S.keep_main(S.merge(big, small, root), 0.2)
    check(kept.tris == big.tris + root.tris,
          "keep_main keeps a small part standing on the ground (a stilt root)")
    rest, roots = S.grounded(S.merge(big, small, root))
    check(roots is not None and roots.tris == root.tris and rest.tris == big.tris + small.tris,
          "grounded splits off the small parts on the ground, never the trunk or a twig aloft")
    check(S.grounded(big)[1] is None, "a mesh of one part has no separate roots")
    t = tree()
    d = S.cluster_decimate(t, 300)
    check(d.tris <= 300, "cluster_decimate brings a mesh under its budget (%d <= 300)" % d.tris)
    check(set(d.S.tolist()) <= {0, 1} and (d.S == 1).any() and (d.S == 0).any(),
          "cluster_decimate keeps wood and foliage apart")
    check(S.cluster_decimate(t, 10 ** 6) is t, "under budget: unchanged")


def test_takes():
    for st in S.STATES:
        on = [k for k in P.PRESETS if st in S.takes(P.resolve(k))]
        check(len(on) >= 2, "%s applies to at least two existing presets (%s)" % (st, ", ".join(on)))
    check(S.habit_of(PINE) == "tree" and S.conifer_of(PINE), "the generic pine is a conifer tree")
    check(not S.conifer_of(BROAD), "broadleaf is not a conifer")
    check("coppice" not in S.takes(PINE) and "coppice" in S.takes(BROAD),
          "coppice: broadleaf yes, conifer no (§5.5: oak, hornbeam, beech, hazel)")
    check(S.takes(ROCK) == ["ash-dusted"], "stone takes only ash-dusted")
    check(S.habit_of(P.resolve("boulder")) == "stone", "a boulder is stone")
    check(S.habit_of(GRASS) == "herb" and S.habit_of(BUSH) == "shrub", "grass is herb, bush shrub")
    own = dict(BROAD, states=["burnt", "regrowth"])
    check(S.takes(own) == ["burnt", "regrowth"], "a preset's own states list wins (species presets)")
    check(refused(S.takes, dict(BROAD, states=["scorched"])), "an unknown state in a list is refused")
    check(S.takes(dict(BROAD, habit="herb")) == ["burnt", "regrowth", "ash-dusted", "salt-killed"],
          "a preset's own habit wins over its factory")
    check(S.dir_key("pine-summer", "burnt", None) == "pine-summer@burnt", "default form: key@state")
    check(S.dir_key("bush", "salt-killed", "flat") == "bush@salt-killed.flat",
          "another form: key@state.form")
    check(refused(S.resolve_form, "stump", "chainsaw", "tree", False), "an unknown form is refused")
    check(S.resolve_form("regrowth", None, "tree", True) == "seedlings" and
          S.resolve_form("regrowth", None, "tree", False) == "resprout",
          "regrowth: conifers come back from seed, broadleaf resprouts")


def test_states():
    t, H = tree(), tree().V[:, 2].max()
    out, M, form, ex = run(t, "burnt", BROAD)
    check(not (out.S == 1).any(), "burnt: the crown is gone")
    check(0.4 * H < out.V[:, 2].max() <= 0.95 * H, "burnt: a broken snag (%.1f of %.1f m)"
          % (out.V[:, 2].max(), H))
    check(np.linalg.norm(out.V[:, :2], axis=1).max() < 1.0, "burnt: branches pruned to stubs")
    check(M[0]["rgba"][0] < 0.05, "burnt: charred black")
    check(M[0]["name"] == "d5a_slot0.burnt" and M[1]["name"].startswith("d5a_slot1"),
          "state materials keep the site kit's slot prefix")
    g, _M, _f, ex = run(herb(), "burnt", GRASS, budget=2000)
    check(g.V[:, 2].max() <= 0.2 * 0.8 + 1e-6, "burnt herb: stubble (%.2f m)" % g.V[:, 2].max())

    out, M, form, ex = run(t, "stump", PINE, form="bare")
    check(0.3 * 0.85 - 1e-6 <= out.V[:, 2].max() <= 0.8 * 1.15 + 0.01, "stump: cut low (%.2f m)"
          % out.V[:, 2].max())
    lid = out.S == 2
    check(lid.any(), "stump: the cut is capped")
    fn = np.cross(out.V[out.T[lid, 1]] - out.V[out.T[lid, 0]], out.V[out.T[lid, 2]] - out.V[out.T[lid, 0]])
    check((fn[:, 2] > 0).all(), "stump: the cap faces up")
    check(not (out.S == 1).any(), "stump (bare): no foliage")
    sl, _M, _f, ex = run(t, "stump", PINE)
    check(ex.get("slash_pieces", 0) >= 2 and sl.V[:, 2].max() < 1.6,
          "stump (slash): felled pieces lie round it, nothing stands")

    out, M, form, ex = run(t, "windthrown", BROAD)
    ext = np.ptp(out.V, 0)
    check(ext[0] > 0.85 * H and out.V[:, 2].max() < 0.5 * H, "windthrown: lying along x (%.1f long,"
          " %.1f high)" % (ext[0], out.V[:, 2].max()))
    check(fc(out, 1)[:, 0].mean() > 0.5 * H, "windthrown: the crown lies toward +x")
    check((out.S == 2).any() and M[2]["role"] == "soil", "windthrown: a root plate of soil")
    check(ex["crown_axis"] == "+x", "windthrown: records its crown axis for the scene")
    check(out.V[:, 2].min() >= -1.3, "windthrown: only the root plate's foot sits below ground")

    check(refused(run, t, "coppice", PINE), "coppice refuses a conifer")
    out, M, form, ex = run(t, "coppice", BROAD)
    check(ex["rods"] >= 5 and out.V[:, 2].max() <= 0.55 * H, "coppice: %d rods, under the tree"
          % ex["rods"])
    check((out.S == 2).any(), "coppice: the stool's cut shows")
    cut, _M, form, ex = run(t, "coppice", BROAD, form="cut")
    check(cut.V[:, 2].max() < 0.7 and not (cut.S == 1).any(), "coppice (cut): a bare cut stool")
    check(np.linalg.norm(cut.V[:, :2], axis=1).max() < 0.6 and cut.V[:, 2].min() > -1e-6,
          "coppice (cut): the stubs stand on the stool, not beside it in the air")

    out, M, form, ex = run(t, "regrowth", BROAD)
    check(form == "resprout" and (out.S == 2).any(), "regrowth (resprout): shoots round a charred stub")
    check(out.V[:, 2].max() <= 1.4 * 1.05, "regrowth: first-season heights (%.2f m)" % out.V[:, 2].max())
    check((out.S == 1).any() and M[1]["rgba"][1] > M[1]["rgba"][0], "regrowth: fresh green")
    check(fc(out, 1)[:, 2].min() < 0.3 * out.V[:, 2].max(),
          "regrowth (resprout): shoots leafy from the ground, not little trees on poles")
    sd, _M, form, ex = run(t, "regrowth", PINE)
    check(form == "seedlings" and not (sd.S == 2).any(), "regrowth (seedlings): no stub")

    out, M, form, ex = run(t, "ash-dusted", BROAD)
    check(np.array_equal(out.V, t.V) and np.array_equal(out.T, t.T), "ash-dusted: geometry unchanged")
    ash = np.array(S.PAINT["ash"])
    check(np.abs(np.array(M[1]["rgba"][:3]) - ash).sum() < np.abs(np.array(SRC[1]["rgba"][:3]) - ash).sum(),
          "ash-dusted: the foliage moves toward ash grey")
    stone = S.Mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)],
                   [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)], [0, 0, 0, 0])
    check(run(stone, "ash-dusted", ROCK)[0].tris == 4, "ash-dusted takes stone")
    check(refused(run, stone, "burnt", ROCK), "stone refuses burnt")

    out, M, form, ex = run(t, "salt-killed", BROAD)
    check(not (out.S == 1).any() and out.V[:, 2].max() > 0.85 * H,
          "salt-killed: leafless, still standing")
    fl, _M, form, ex = run(t, "salt-killed", BROAD, form="flat")
    check(fl.V[:, 2].max() < 0.5 * H and ex["crown_axis"] == "+x", "salt-killed (flat): laid down")
    # a multi-stem clump keeps every trunk, the young ones too
    clump = S.merge(cylinder(0.2, 0, 9.0), cylinder(0.15, 0, 6.0, base=(1.0, 0.5, 0)),
                    cylinder(0.05, 0, 0.9, base=(-0.8, 0.6, 0)), blob((0, 0, 9.0), 1.5, n=300))
    out, M, form, ex = run(clump, "salt-killed", BROAD)
    check(ex["trunks"] == 3 and S.trunk_count(out) == 3 and not (out.S == 1).any(),
          "salt-killed: a three-stem clump keeps all three trunks, bare")
    hb = herb()
    sh, M, form, ex = run(hb, "salt-killed", GRASS, budget=2000)
    check(sh.tris == hb.tris and M[1]["rgba"][:3] == list(S.PAINT["straw_grey"]),
          "salt-killed herb: kept, straw-grey")

    a = run(t, "burnt", BROAD, seed=3)[0]
    b = run(t, "burnt", BROAD, seed=3)[0]
    c = run(t, "burnt", BROAD, seed=4)[0]
    check(np.array_equal(a.V, b.V), "a state is deterministic in its seed")
    check(not np.array_equal(a.V, c.V) or a.tris != c.tris, "another seed breaks differently")
    big = run(t, "regrowth", BROAD, budget=900)[0]
    check(big.tris <= 900, "a state ends under the budget (%d <= 900)" % big.tris)


def test_library(td):
    lib = os.path.join(td, "lib")
    key = os.path.join(lib, "broadleaf-summer")
    os.makedirs(key)
    t = tree()
    for seed in (1, 2):
        glb = os.path.join(key, "broadleaf-summer-s%d.glb" % seed)
        digest = S.write_glb(glb, t.V, t.T, t.S, SRC)
        sz = np.ptp(t.V, 0).tolist()
        with open(glb[:-4] + ".json", "w") as fh:
            json.dump({"name": "broadleaf-summer-s%d" % seed, "preset": "broadleaf",
                       "season": "summer", "seed": seed, "glb": os.path.basename(glb),
                       "glb_sha256": digest, "size_m": sz, "tris_after": t.tris,
                       "under_budget": True, "budget": 60000}, fh)
    with open(os.path.join(key, "broadleaf-summer-s1.ref.json"), "w") as fh:
        json.dump({"name": "broadleaf-summer-s1", "hint": "another tool's file"}, fh)
    rows = list(S.make(lib, "broadleaf-summer", "burnt", P.recipe_of_key("broadleaf-summer")))
    check([r[0] for r in rows] == ["made", "made"], "make writes one state variant per source "
                                                    "variant, and skips a JSON that is no sidecar")
    sc = rows[0][2]
    check(rows[0][1].endswith("broadleaf-summer@burnt/broadleaf-summer-s1@burnt.glb"),
          "a state variant lives at <key>@<state>/<variant>@<state>.glb")
    check(sc["frame_m"] == np.ptp(t.V, 0).tolist() and sc["source"]["glb_sha256"],
          "the sidecar keeps the source's frame and hash")
    check(sc["glb_sha256"] == S.sha256(rows[0][1]) and sc["generated"] and sc["state"] == "burnt",
          "the sidecar records the file's hash, the state and that it is generated")
    check([r[0] for r in S.make(lib, "broadleaf-summer", "burnt",
                                P.recipe_of_key("broadleaf-summer"))] == ["skipped-exists"] * 2,
          "make skips what exists unless forced")
    check(refused(lambda: list(S.make(lib, "pine-summer", "burnt", PINE))),
          "make refuses a key with nothing baked")
    os.makedirs(os.path.join(lib, "pine-summer"))
    check(refused(lambda: list(S.make(lib, "pine-summer", "coppice", PINE))),
          "make refuses a state the preset does not take")
    idx = P.build_index(lib)
    check(list(idx["presets"]) == ["broadleaf-summer"], "build_index keeps states out of presets")
    check(len(idx["presets"]["broadleaf-summer"]) == 2,
          "build_index skips a .ref.json beside the variants instead of failing on it")
    check(len(idx["states"]["broadleaf-summer"]["burnt"]) == 2, "build_index lists the states apart")
    out = os.path.join(td, "job")
    os.makedirs(out)
    # "ash_tree" still maps to the broadleaf preset; "oak" has its own preset.
    kinds = [{"name": "ash_tree", "count": 3, "material": "m", "material2": "m2"}]
    K.proclib_attach(kinds, out, library=os.path.join(lib, "library.json"), season="summer")
    check(kinds[0]["library"]["preset"] == "broadleaf-summer" and
          all("@" not in f for f in kinds[0]["library"]["files"]),
          "the site kit still draws the living preset, never a state")
    lib_json = os.path.join(lib, "library.json")
    check(K.proclib_states_asked("") == (None, {}) and
          K.proclib_states_asked("burnt,oak=stump") == ("burnt", {"oak": "stump"}),
          "the state ask parses a default and per-kind entries")
    k2 = [{"name": "ash_tree", "count": 3, "material": "m", "material2": "m2"}]
    K.proclib_attach(k2, out, library=lib_json, season="summer", state="ash_tree=burnt")
    L = k2[0]["library"]
    check(L.get("state") == "burnt" and all("@burnt" in f for f in L["files"]) and
          len(L["frame_m"]) == len(L["files"]) and all(L["frame_m"]) and "yaw" not in L,
          "a state asked for a kind draws its variants, carrying frame_m, and no yaw unless felled")
    k3 = [{"name": "ash_tree", "count": 3, "material": "m", "material2": "m2"}]
    K.proclib_attach(k3, out, library=lib_json, season="summer", state="ash_tree=windthrown")
    check("state" not in k3[0]["library"], "a preset lacking the state stays living")
    k4 = [{"name": "ash_tree", "count": 3, "material": "m", "material2": "m2"}]
    K.proclib_attach(k4, out, library=lib_json, season="summer", state="burnt", bearing=90)
    check(k4[0]["library"].get("state") == "burnt" and "yaw" not in k4[0]["library"],
          "a bearing sets a yaw only for a felled (+x) state")
    check(P.recipe_of_key("pine-summer")["season"] == "summer" and refused(P.recipe_of_key, "oak-x"),
          "a library key resolves to its preset and season")


def test_sheet_name():
    a = P.state_sheet_name(["spruce"], "burnt")
    b = P.state_sheet_name(["fir"], "burnt")
    check(a == "spruce@burnt" and b == "fir@burnt" and a != b,
          "state-sheet default name carries the keys: two presets, two files")
    check(P.state_sheet_name(["fir", "pine"], "burnt.flat") == "fir+pine@burnt.flat", "several keys join with +")


def test_sheet_job():
    pa = {"before": "b.glb", "after": "a.glb", "before_bbox": [[-2, -2, 0], [2, 2, 8]],
          "after_bbox": [[-0.3, -0.3, 0], [0.3, 0.3, 0.6]]}
    pb = {"before": "b.glb", "after": "a.glb", "before_bbox": [[-2, -2, 0], [2, 2, 8]],
          "after_bbox": [[-1, -2, -0.5], [9, 2, 2]]}
    job = S.render_job([pa, pb], "/tmp/x")
    outs = [os.path.basename(s["out"]) for s in job["shots"]]
    check(outs == ["00_before.png", "00_after.png", "00_close.png", "01_before.png", "01_after.png"],
          "a small after gets a close-up; a big one does not")
    check(job["shots"][0]["frame"] == job["shots"][1]["frame"], "before and after share one camera")
    check(job["shots"][3]["frame"]["hi"][0] == 9 and job["shots"][3]["frame"]["lo"][2] == -0.2,
          "the frame holds both, cut at 0.2 m under the ground")


def test_palm():
    """A monopodial preset: the whole trunk burns standing, and regrowth is a small
    fresh crown on that trunk, never shoots round a stub."""
    H = 6.0
    palm = S.merge(cylinder(0.15, 0.0, H), blob((0, 0, H + 0.5), 1.5, n=300),
                   blob((0, 0, H - 0.8), 1.0, n=60, seed=3))      # crown, and a dead skirt below
    PALM = dict(BROAD, habit="tree", monopodial=True, states=["burnt", "regrowth"])
    check(S.monopodial_of(PALM) and not S.monopodial_of(BROAD), "monopodial_of reads the flag")
    mono = lambda st, form=None, seed=7: S.apply_state(
        palm, SRC, st, form, "tree", False, seed, 60000, True)
    out, M, form, ex = mono("burnt")
    check(not (out.S == 1).any(), "palm burnt: the crown is gone")
    check(abs(out.V[:, 2].max() - H) < 0.05, "palm burnt: the trunk keeps its full height "
          "(%.2f of %.1f m)" % (out.V[:, 2].max(), H))
    check(M[0]["rgba"][0] < 0.05, "palm burnt: charred black")
    out, M, form, ex = mono("regrowth")
    check(form == "crown", "palm regrowth resolves to the crown form")
    trunk, crown = out.S == 2, out.S == 1
    check(trunk.any() and abs(out.V[m_t(out, trunk), 2].max() - H) < 0.05,
          "palm regrowth: the whole trunk stands, charred (slot 2)")
    check(crown.any() and out.V[out.T[crown]].reshape(-1, 3)[:, 2].min() > H - 0.1,
          "palm regrowth: the crown sits on the top, nothing round the base")
    cz = out.V[out.T[crown]].reshape(-1, 3)
    check(np.ptp(cz[:, 2]) < 0.5 * 2.0 and np.linalg.norm(cz[:, :2], axis=1).max() < 1.0,
          "palm regrowth: a small crown (smaller than the source's)")
    check(not (np.linalg.norm(out.V[out.T[trunk]].reshape(-1, 3)[:, :2], axis=1) > 0.5).any() and
          out.V[:, 2].min() > -0.01, "palm regrowth: no shoots ringing the base")
    check(refused(S.resolve_form, "regrowth", "resprout", "tree", False, True),
          "a palm refuses a base resprout")
    check(refused(S.resolve_form, "regrowth", "crown", "tree", False, False),
          "the crown form is refused on a branching tree")
    check(S.resolve_form("regrowth", None, "tree", False, True) == "crown",
          "auto regrowth on a palm is the crown")
    fp = P.PRESETS["fan_palm"]
    check(S.monopodial_of(fp) and not S.monopodial_of(P.PRESETS["palmetto"]),
          "fan_palm is flagged monopodial, the trunkless palmetto is not")


def test_plot():
    """A crop plot burnt: ground and wall stay, the crop is charred and cut."""
    g = P.PRESETS["nw_garden"]
    check("burnt" in S.takes(g) and g.get("plot_burn"), "nw_garden lists burnt and is plot-aware")
    # ground slab z 0..0.5 (stone wall on its side, soil on top), a plant 0.5..2.0 above it
    wall, soil = cylinder(1.0, 0.0, 0.5), cylinder(1.0, 0.5, 0.52)
    plant = cylinder(0.05, 0.5, 2.0)
    m = S.merge(S.Mesh(wall.V, wall.T, np.zeros(wall.tris, np.int64)),
                S.Mesh(soil.V, soil.T, np.ones(soil.tris, np.int64)),
                S.Mesh(plant.V, plant.T, np.full(plant.tris, 2, np.int64)))
    src = [{"name": "d5a_slot1.stone", "rgba": [.5, .5, .4, 1], "slot": 1},
           {"name": "d5a_slot1.soil", "rgba": [.2, .08, .04, 1], "slot": 1},
           {"name": "d5a_slot1.gourd", "rgba": [.5, .3, .1, 1], "slot": 1}]
    out, M, form, ex = S.apply_state(m, src, "burnt", None, "herb", False, 3, 60000, plot=True)
    ground = np.isin(out.S, [0, 1])
    check(ground.sum() == wall.tris + soil.tris, "plot burnt keeps every ground and wall face")
    crop = ~ground
    check(crop.any() and set(out.S[crop]) <= {3, 4}, "plot burnt: crop faces are on the char slots")
    check(out.V[out.T[crop]].reshape(-1, 3)[:, 2].max() < 0.52 + 0.21,
          "plot burnt: the plant is cut to stubble above the ground under it")
    check(M[4]["rgba"][0] < 0.05, "plot burnt: the crop is charred black")
    check(M[0]["rgba"] == src[0]["rgba"][:3] + [1.0], "plot burnt: the wall keeps its colour")


def m_t(out, mask):
    return np.unique(out.T[mask])


def main():
    td = tempfile.mkdtemp(prefix="proclib_states_")
    try:
        test_glb(td)
        test_clip_cap()
        test_islands_decimate()
        test_takes()
        test_states()
        test_palm()
        test_plot()
        test_library(td)
        test_sheet_name()
        test_sheet_job()
    finally:
        shutil.rmtree(td, ignore_errors=True)
    print("\n%s: %d failure(s)" % ("FAIL" if FAILS else "PASS", len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
