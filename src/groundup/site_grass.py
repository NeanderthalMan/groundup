#!/usr/bin/env python3
"""Grass, sedge and herbs by the clump over the near ground, for a shot at eye height.

    import site_grass as GR
    g = site_ground.refine(job_dir, spec, fields, ...)
    GR.sow(job_dir, spec, g)

``sow`` is called after site_ground.refine, whose Ground says where the surface is and what it is
made of. It writes clump meshes and a row per clump into the job and ``spec["grass"]``
(render_kit/SPEC.md has the format); site_scene_blender.py instances them and bends them in the
wind of ``spec["wind"]``.

**Where.** A jittered lattice, ``per_m2`` clumps a square metre, is thinned by the ground: the
share of grass and of wet ground there (so none on trodden earth, rock or under water), less under
trees, and by the ecosystem run's forage, which also sets the height. Nothing repeats, because a
clump's place, turn, size and kind come from a hash of its lattice cell, and a clump does not move
when the camera does.

**How far.** In full within ``full_m`` of the camera's path; beyond it the count falls as the
square of the distance and the blades widen to cover the same ground. From three quarters of
``reach_m`` the grass thins out to nothing, and the ground's own grass look carries on.

**Clumps.** proclib_grass's tussock builder, thinned to what a clump needs and with each ribbon
standing for two or three leaves: feather grass, fescue, sedge, and a broad-leaved herb drawn by
the same builder (GENERATED). ``season`` is that library's.

Needs numpy. The same inputs write the same bytes.
"""
import hashlib
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import proclib_grass as PG  # noqa: E402
import site_ground as G  # noqa: E402

np = G.np
STRIDE = 8                        # e n z yaw width height variant phase
DEFAULTS = {"reach_m": 60.0, "full_m": 14.0, "per_m2": 130.0, "max_clumps": 400000, "seed": 1,
            "season": "summer", "variants": 5}
HERB = {"builder": "tussock", "head": "spike", "height_m": (0.14, 0.3), "width_m": (0.08, 0.14),
        "leaves": (22, 30), "leaf_w_m": (0.016, 0.026), "erect_deg": (15.0, 65.0), "droop": (0.5, 1.0),
        "lean_deg": (0.0, 8.0), "culms": (2, 6), "culm_h": (1.2, 1.9), "base_h_m": (0.005, 0.01),
        "colors": {"summer": {"foliage": [0.09, 0.17, 0.05]}, "autumn": {"foliage": [0.24, 0.17, 0.06]},
                   "winter": {"foliage": [0.22, 0.17, 0.10]}, "spring": {"foliage": [0.08, 0.20, 0.04]}},
        "accents": {"base": [0.11, 0.09, 0.065], "dead": [0.26, 0.20, 0.12], "culm": [0.12, 0.16, 0.06],
                    "spike": [0.62, 0.55, 0.36]},
        "seasons": {"summer": {"dead": 0.1, "culms": 1.0, "heads": True}, "autumn": {"dead": 0.6, "culms": 0.6, "heads": False},
                    "winter": {"dead": 0.95, "culms": 0.3, "heads": False}, "spring": {"dead": 0.05, "culms": 0.5, "heads": True}}}
# kind: (its parameters, share of the library's leaves kept, leaf width against the library's)
KINDS = {"feather": (PG.PATCHES["feather_grass"], 0.24, 2.0), "fescue": (PG.PATCHES["fescue_cushion"], 0.22, 2.2),
         "sedge": (PG.PATCHES["sedge_tussock"], 0.3, 1.8), "herb": (HERB, 1.0, 1.0)}
MATERIALS = ("leaf", "dead", "culm", "awn", "panicle", "spike", "base")


def clumps(season, variants, seed):
    """Every kind's variants: [{"kind", "verts", "tris", "mats", "h"}], a clump standing upright."""
    out = []
    for kind, (P, thin, wide) in KINDS.items():
        if season not in P["seasons"]:
            raise ValueError("no season %r (known: %s)" % (season, ", ".join(sorted(P["seasons"]))))
        for k in range(variants):
            name = "groundcover/%s/%d" % (kind, seed)
            d = PG.draw(random.Random("%s/geometry/%d" % (name, k)), P)
            d["lean_deg"] = 0.0                                # the scene's wind leans it
            d["base_h_m"] = min(d["base_h_m"], 0.06)
            d["leaf_w_m"] *= wide
            if kind == "feather":                              # a stand has an awn here and there, not a crest of them
                d["culms"] = d["culms"] * (1 + k % 3) // 4
            V, F = PG.tussock(P, d, season, k, name, thin)
            mats = [next(i for i, m in enumerate(MATERIALS) if m in _word(f[3])) for f in F]
            out.append({"kind": kind, "verts": V, "tris": [f[:3] for f in F], "mats": mats, "h": max(v[2] for v in V)})
    return out


def _word(mat):
    return "leaf" if mat == PG.MAT_LEAF else mat.replace("leaf", "")


def sow(job_dir, spec, ground, **params):
    """Write the ground cover and ``spec["grass"]``. Returns how many clumps."""
    bad = sorted(set(params) - set(DEFAULTS))
    if bad:
        raise ValueError("sow has no parameter %s" % ", ".join(bad))
    p = dict(DEFAULTS, **params)
    if not (0 < p["full_m"] <= p["reach_m"] and p["per_m2"] > 0 and p["variants"] > 0):
        raise ValueError("sow needs 0 < full_m <= reach_m, and per_m2 and variants above 0")
    if "near" not in spec["terrain"]:
        raise ValueError("refine the ground first (site_ground.refine)")
    parts = clumps(p["season"], p["variants"], p["seed"])
    full = p["full_m"]
    while True:
        rows = _rows(spec, ground, p, full)
        if len(rows) <= p["max_clumps"]:
            break
        full *= 0.85                                           # too many: bring the full cover closer in
    block = {"count": len(rows), "stride": STRIDE, "rows": "grass_rows.f32", "params": dict(p, full_m=round(full, 3)),
             "verts": "grass_verts.f32", "tris": "grass_tris.i32", "mats": "grass_mats.u8", "variants": [], "sha256": {},
             "materials": list(MATERIALS),
             "source": "GENERATED: site_grass.sow, seed %d; clumps by proclib_grass" % p["seed"]}
    V, F, M = [], [], []
    for c in parts:
        P = KINDS[c["kind"]][0]
        block["variants"].append({"kind": c["kind"], "h": round(c["h"], 4), "verts": [len(V), len(c["verts"])],
                                  "tris": [len(F), len(c["tris"])]})
        block.setdefault("colors", {})[c["kind"]] = [list(P["colors"][p["season"]]["foliage"]) if m == "leaf" else
                                                     list(P["accents"].get(m, P["accents"]["dead"])) for m in MATERIALS]
        V += c["verts"]
        F += c["tris"]
        M += c["mats"]
    for key, arr in (("rows", rows.astype("<f4")), ("verts", np.array(V, "<f4")), ("tris", np.array(F, "<i4")), ("mats", np.array(M, "u1"))):
        arr.tofile(os.path.join(job_dir, block[key]))
        block["sha256"][key] = hashlib.sha256(arr.tobytes()).hexdigest()
    spec["grass"] = block
    spec.setdefault("wind", {"from_deg": 250.0, "speed_ms": 4.0, "gust": 0.6, "seed": p["seed"]})
    return len(rows)


def _rows(spec, g, p, full):
    size, reach, s = 1.0 / math.sqrt(p["per_m2"]), p["reach_m"], p["seed"]
    boxes = set()                                             # lattice tiles any camera's path comes near
    tile = 64
    for e, n, _ in g.path:
        u, v = g.uv(e, n)
        for a in range(int(math.floor((u - reach) / size / tile)), int(math.floor((u + reach) / size / tile)) + 1):
            for b in range(int(math.floor((v - reach) / size / tile)), int(math.floor((v + reach) / size / tile)) + 1):
                boxes.add((a, b))
    out = []
    nu, nv = g.H.shape
    food_f = g.fields and g.fields["arrays"].get("forage")
    fed = float(np.percentile(food_f[food_f > 0], 95)) if food_f is not None and (food_f > 0).any() else None
    for a, b in sorted(boxes):
        i, j = (x.ravel() for x in np.meshgrid(np.arange(a * tile, (a + 1) * tile), np.arange(b * tile, (b + 1) * tile), indexing="ij"))
        u, v = (i + G.lattice(i, j, s + 1)) * size, (j + G.lattice(i, j, s + 2)) * size
        d = g.distance(u, v, g.base(u, v))
        keep = np.minimum(1.0, (full / np.maximum(d, 1e-6)) ** 2)
        here = keep * (1 - G._smooth(d, 0.75 * reach, reach))
        pick = G.lattice(i, j, s + 3)
        ok = (pick < here) & (u > g.u0) & (v > g.v0) & (u < g.u0 + (nu - 1) * g.step) & (v < g.v0 + (nv - 1) * g.step)
        i, j, u, v, keep, here, pick = (x[ok] for x in (i, j, u, v, keep, here, pick))
        if not len(u):
            continue
        z, L, _ = g.eval(u, v)
        food = np.ones_like(u)
        if fed:
            food = 0.45 + 0.55 * np.clip(g.field("forage", u, v) / fed, 0, 1)
        cover = g.field("cover", u, v)
        shade = 1.0 if cover is None else 1 - 0.8 * np.clip(cover, 0, 1)
        damp = L["wet"] * (1 - L["wear"])
        grow = np.clip((1.6 * L["grass"] * food + 0.7 * damp) * shade, 0, 1)
        ok = pick < here * grow
        if g.solids:
            ok &= g.near_polygons(g.solids, u, v, 0.5)[0] > 0.05
        if g.rivers:
            ok &= g.near_lines(g.rivers, u, v, 0.5)[0] > 0.0
        if spec.get("sea", True):
            ok &= z > 0.1
        patch = 0.5 + 0.5 * G.noise(u, v, 5.3, s + 41)           # kinds keep company with their own
        which = G.lattice(i, j, s + 4)
        kind = np.where(which < 0.06 + 0.3 * patch ** 3, 3, np.where(which * 0.6 + 0.4 * patch < 0.25 + 0.5 * food, 0, 1))
        kind = np.where(G.lattice(i, j, s + 5) * (L["grass"] + damp) < damp, 2, kind)
        var = kind * p["variants"] + (G.lattice(i, j, s + 6) * p["variants"]).astype(np.int64)
        tall = (0.55 + 0.5 * food) * (0.75 + 0.5 * G.lattice(i, j, s + 7)) * (1 - 0.6 * L["wear"])
        wide = np.minimum(1.0 / np.sqrt(keep), 3.5) * (0.85 + 0.3 * G.lattice(i, j, s + 8))
        rows = np.stack([*g.en(u, v), z - 0.01, (G.lattice(i, j, s + 9) - 0.5) * 0.9, wide, tall, var, G.lattice(i, j, s + 10)], 1)
        out.append(rows[ok])
    return np.concatenate(out) if out else np.zeros((0, STRIDE))
