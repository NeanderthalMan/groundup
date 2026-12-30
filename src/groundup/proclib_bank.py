#!/usr/bin/env python3
"""proclib bank: bake a tangled bank, a mixed patch of several species, ground cover and fauna.

    python3 proclib.py bank list [--json]
    python3 proclib.py bank layout BANK [--seed 1] [--slope 0.2] [--wind 90]
            [--season summer] [--lib DIR] [--json]
    python3 proclib.py bank bake BANK [--season summer] [--seed 1] [--lib DIR]
            [--only N] [--mem-cap GB] [--blender EXE] [--force] [--json]
    python3 proclib.py bank sheet BANK [--season summer] [--lib DIR] [--out PNG]
    python3 proclib.py bank cost [--scatters moss,ivy,...] [--tile 10] [--lib DIR]
    python3 proclib.py bank compare BANKS_RENDER_DIR BASE_RENDER_DIR --out PNG

To render a scene with banks, run the caller's scene renderer with the library set and the
scene's ``banks`` knob chosen, for example:

    GROUNDUP_PROCLIB=<lib>/library.json <render command> <site> \\
        --cameras woods_above,woods_near --set erosion=E --set ecosystem=X --set banks=oakwood_bank

The site kit used to scatter one model per point. A bank is the unit a tangled-bank scene
instances instead: a patch 15-20 m across in which a canopy, an understorey, ground cover,
rocks, deadfall, climbers, moss and a fauna cluster are laid out by ecological rules and baked
into one mesh, at three levels of detail. This docstring is the contract.

``list`` prints BANKS. ``layout`` runs only the plain-Python layout (no Blender) and prints what
it placed, layer by layer, with the triangle estimate against the budget. ``bake`` runs the
layout for every variant (each slope class in the bank's ``slopes`` times each wind in
``winds``) and assembles it in Blender (proclib_bank_blender.py) from the
library's already-baked members, under the same systemd-run memory cap as a preset bake. It
writes, per variant, into ``<lib>/_banks/<key>/``: ``<name>.glb`` (hero), ``<name>.mid.glb``,
``<name>.far.glb`` and ``<name>.json`` (the sidecar: layout counts, triangles per level, wall
time, peak memory, the members' library variants with their sha256s). Then it rebuilds
library.json, whose ``banks`` table the site kit reads. ``sheet`` renders a bank's variants
from above and from the side (Cycles CPU, the same Blender script). ``cost`` measures what
Infinigen's own scatter layer costs on one bank-sized tile (proclib_bankcost.py), one
scatter per capped process, and writes ``<lib>/_bankcost/costs.json``.

A bank's local frame: x, y in metres from the patch centre, z up, the ground a plane through
the origin falling along +x at the variant's ``slope`` (rise over run). +x is the open, light
and downslope side, so a scene yaws a bank to point +x down its slope (site_scene_kit.BankOut).
``wind`` is where the prevailing wind blows to, degrees counter-clockwise from +x; a scene picks
the variant whose wind is nearest its own wind measured from the downslope bearing.

The rules, each a function below: Matérn cluster processes for ground cover (``matern``);
hard-core spacing between canopy trees and between shrubs (competition, ``spaced``);
facilitation by weight fields (shrubs at canopy edges, ferns in deep shade, grass against the
upslope side of boulders, ``weight``); a frayed outline whose density fades over the last third
of the radius, canopy confined to the core, so neighbouring banks interleave at their edges
instead of meeting at a line (``fade``); leans toward gaps and light (``lean``); crowns sheared
downwind and turned with their long axis along it; deadfall along the slope; ivy on the shaded
side of trunks; moss on trunk feet, boulder tops and logs; a game trail through the gaps, its
dung and a browse line on the shrubs it passes; birds perched facing into the wind, a midge
swarm in the brightest gap, frogs on the damp side of deadfall, a burrow below a boulder.

Everything placed is GENERATED and illustrative. Which species a bank holds is the caller's
to decide; each bank names its community and where each member comes from (``source``). Exit 0 done, 1 a variant failed or went over budget, 2 refused.
Selftest: proclib_bank_selftest.py (layout, budget and index; no Blender).
"""
import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER_SCRIPT = os.path.join(HERE, "proclib_bank_blender.py")
COST_SCRIPT = os.path.join(HERE, "proclib_bankcost.py")
BANK_DIR = "_banks"
LAYERS = ("canopy", "understorey", "ground", "rock")

# Triangles of the generated parts, as proclib_bank_blender.py builds them; the layout
# counts with these before Blender runs, and the bake reports what it really made.
GEN_TRIS = {"log": 220, "vine": 900, "moss": 80, "bird": 14, "insects": 4 * 30, "frog": 80,
            "burrow": 140, "trail": 2 * 40, "dropping": 20}

BANKS = {
    # A Black Sea upland vale's charcoal woods (the first site's ecosystem community code 5,
    # "oakwood"): coppiced oak, beech and hornbeam on the cooler slopes.
    # Oak and beech are the site's own. Hornbeam has no preset yet, so the understorey is hazel and
    # Infinigen's generic bush, and the ground layer bracken, fern and grass tufts: stand-ins of
    # the right habit, not a species claim (the slope's species are the caller's to settle).
    "oakwood_bank": {
        "what": "oak-beech charcoal-wood patch: canopy, hazel understorey, bracken and fern, "
                "boulders, deadfall, ivy and moss, a game trail, birds, midges and frogs",
        "place": "temperate forest-steppe", "community": "oakwood",
        "source": "oak and beech: a temperate charcoal wood's canopy; hazel, bush, bracken, fern and "
                  "grass_tuft are stand-ins of the habit, not a species claim",
        "radius_m": 10.0, "core": 0.62,
        "slopes": [0.0, 0.2, 0.4], "winds": [0, 90, 180, 270], "seeds": 2,
        "budget": 600000, "mid_budget": 60000, "far_budget": 3000,
        "near_m": 90.0, "mid_m": 350.0,
        "members": [
            {"key": "oak", "layer": "canopy", "n": [1, 1], "spacing_m": 6.0, "scale": [0.85, 1.05],
             "priority": 0},
            {"key": "beech", "layer": "canopy", "n": [1, 2], "spacing_m": 6.0, "scale": [0.85, 1.1],
             "priority": 0},
            {"key": "hazel", "layer": "understorey", "n": [3, 5], "spacing_m": 2.8,
             "rule": "canopy_edge", "scale": [0.7, 1.0], "priority": 1},
            {"key": "bush", "layer": "understorey", "n": [2, 4], "spacing_m": 2.2,
             "rule": "light_edge", "scale": [0.6, 0.9], "priority": 1},
            {"key": "boulder", "layer": "rock", "n": [1, 3], "spacing_m": 3.0, "rule": "anywhere",
             "scale": [0.5, 0.9], "sink": 0.3, "priority": 0},
            {"key": "bracken", "layer": "ground", "clusters": [5, 7], "per_cluster": [7, 12],
             "cluster_r": 1.8, "rule": "half_shade", "scale": [0.8, 1.2], "priority": 2},
            {"key": "fern", "layer": "ground", "clusters": [3, 4], "per_cluster": [4, 7],
             "cluster_r": 1.2, "rule": "deep_shade", "scale": [0.8, 1.2], "priority": 3},
            {"key": "grass_tuft", "layer": "ground", "clusters": [6, 9], "per_cluster": [8, 14],
             "cluster_r": 1.4, "rule": "light_and_boulders", "scale": [0.8, 1.3], "priority": 4},
        ],
        "deadfall": [1, 2], "vines": 0.7, "moss": True,
        "fauna": {"birds": [5, 9], "swarms": [1, 2], "frogs": [3, 6], "burrow": 1, "trail": 1,
                  "droppings": [3, 6], "browse_m": 1.5},
        "licence": "GENERATED by proclib_bank.py from the library's baked members "
                   "(Infinigen BSD-3-Clause and the patch modules); the layout and fauna are generated",
    },
    # Gadir's plain behind the shore, the site's 3.6 "Slope" cell: "open wormwood steppe .10 and
    # grass .11, Mediterranean scrub NEW-2 (lentisk, kermes oak, cistus), dwarf fan palm .24"
    # (P, [fletcher-2008-orbital], [combourieu-nebout-2009-rapid]). Every cell is P (proposed,
    # not settled). No canopy:
    # the scrub is the top layer, so the four shrubs are the understorey and each is placed by
    # its own habit; the open ground between the mounds is the spacing and the thin grass.
    # Wormwood .10 has no member here: sagebrush is a steppe preset, not a maquis one, and the
    # cell's "open steppe" is carried by the two grasses.
    "maquis_bank": {
        "what": "Gadir plain maquis patch: lentisk and kermes-oak mounds, cistus and rosemary "
                "between them, dwarf fan palms, feather grass and fescue cushions in the open "
                "ground, a few boulders and a game trail",
        "place": "gadir", "community": "maquis",
        "source": "P 3.6 Slope cell: lentisk, kermes_oak, cistus, rosemary = "
                  "NEW-2 Mediterranean scrub; fan_palm_dwarf = .24 dwarf fan palm "
                  "(Chamaerops variant); feather_grass, fescue_cushion = .11 steppe grass; wormwood "
                  ".10 left out; boulder is a stand-in outcrop of no cell",
        "radius_m": 10.0, "core": 0.62,
        "slopes": [0.0, 0.02], "winds": [0, 90, 180, 270], "seeds": 2,
        "budget": 600000, "mid_budget": 60000, "far_budget": 3000,
        "near_m": 90.0, "mid_m": 350.0,
        "members": [
            {"key": "lentisk", "layer": "understorey", "n": [2, 4], "spacing_m": 3.6,
             "rule": "anywhere", "scale": [0.8, 1.2], "priority": 1,
             "cell": "3.6 Slope: scrub NEW-2 (lentisk), P"},
            {"key": "kermes_oak", "layer": "understorey", "n": [3, 5], "spacing_m": 3.0,
             "rule": "anywhere", "scale": [0.8, 1.2], "priority": 1,
             "cell": "3.6 Slope: scrub NEW-2 (kermes oak), P"},
            {"key": "cistus", "layer": "understorey", "n": [4, 6], "spacing_m": 2.2,
             "rule": "light_edge", "scale": [0.8, 1.3], "priority": 1,
             "cell": "3.6 Slope: scrub NEW-2 (cistus), P"},
            {"key": "rosemary", "layer": "understorey", "n": [3, 5], "spacing_m": 2.0,
             "rule": "light_and_boulders", "scale": [0.8, 1.2], "priority": 1,
             "cell": "3.6 Slope: scrub NEW-2 (rosemary), P"},
            {"key": "fan_palm_dwarf", "layer": "understorey", "n": [1, 3], "spacing_m": 4.5,
             "rule": "anywhere", "scale": [0.8, 1.1], "priority": 1,
             "cell": "3.6 Slope: dwarf fan palm .24 (Chamaerops variant), P"},
            {"key": "boulder", "layer": "rock", "n": [1, 2], "spacing_m": 4.0, "rule": "anywhere",
             "scale": [0.5, 0.9], "sink": 0.3, "priority": 0,
             "cell": "none: stand-in outcrop, not a matrix cell"},
            {"key": "feather_grass", "layer": "ground", "clusters": [6, 9], "per_cluster": [6, 10],
             "cluster_r": 1.6, "rule": "light_and_boulders", "scale": [0.8, 1.3], "priority": 3,
             "cell": "3.6 Slope: grass .11 (steppe), P"},
            {"key": "fescue_cushion", "layer": "ground", "clusters": [5, 8], "per_cluster": [6, 10],
             "cluster_r": 1.4, "rule": "light_edge", "scale": [0.8, 1.3], "priority": 4,
             "cell": "3.6 Slope: grass .11 (steppe), P"},
        ],
        "deadfall": [0, 0], "vines": 0, "moss": False,
        "fauna": {"birds": [0, 0], "swarms": [0, 0], "frogs": [0, 0], "burrow": 1, "trail": 1,
                  "droppings": [3, 6], "browse_m": 1.0},
        "licence": "GENERATED by proclib_bank.py from the library's baked members "
                   "(Infinigen BSD-3-Clause and the patch modules); the layout and fauna are generated",
    },
}


# ── geometry helpers ───────────────────────────────────────────────────────────────────────
def smooth(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


class Outline:
    """A frayed patch outline: r(θ) = R (1 + low sines). ``rho(x, y)`` is distance over r(θ)."""

    def __init__(self, R, rnd):
        self.R = R
        self.terms = [(k, a, rnd.uniform(0, 2 * math.pi)) for k, a in ((2, 0.16), (3, 0.1), (5, 0.06))]

    def r(self, th):
        return self.R * (1 + sum(a * math.sin(k * th + p) for k, a, p in self.terms))

    def rho(self, x, y):
        return math.hypot(x, y) / self.r(math.atan2(y, x))


def fade(rho, layer, core):
    """Membership at relative radius ``rho``: the canopy only inside ``core``; the rest full to
    0.6 and fading to nothing at 1.0 (understorey) or 1.25 (ground, rocks), so two banks set
    closer than their diameters interleave their edges."""
    if layer == "canopy":
        return 1.0 if rho <= core else 0.0
    end = 1.0 if layer == "understorey" else 1.25
    return 1.0 - smooth(0.6, end, rho)


def matern(rnd, n_parents, per_parent, r, sample_parent):
    """A Matérn cluster process: parents from ``sample_parent()``, each with a Poisson-ish
    number of children uniform in a disc of radius ``r``."""
    pts = []
    for _ in range(n_parents):
        px, py = sample_parent()
        for _ in range(rnd.randint(*per_parent)):
            a, d = rnd.uniform(0, 2 * math.pi), r * math.sqrt(rnd.random())
            pts.append((px + d * math.cos(a), py + d * math.sin(a)))
    return pts


def spaced(p, others, spacing):
    return all(math.hypot(p[0] - q[0], p[1] - q[1]) >= spacing for q in others)


# ── the layout ─────────────────────────────────────────────────────────────────────────────
class Field:
    """What the rules read: canopy trees (x, y, crown radius, height), rocks, the trail."""

    def __init__(self, slope, wind):
        self.slope, self.wind = slope, wind
        self.trees, self.rocks, self.trail, self.shrubs = [], [], [], []

    def shade(self, x, y):
        """0 open .. ~1 under a crown; each crown's shadow is pushed toward -x (light is +x)."""
        s = 0.0
        for tx, ty, cr, _h in self.trees:
            d = math.hypot(x - (tx - 0.3 * cr), y - ty) / max(cr, 0.5)
            s += math.exp(-d * d)
        return min(1.0, s)

    def near_trunk(self, x, y, r):
        return any(math.hypot(x - t[0], y - t[1]) < r for t in self.trees + self.shrubs)

    def near_rock(self, x, y, r):
        return any(math.hypot(x - b[0], y - b[1]) < r + b[2] for b in self.rocks)

    def on_trail(self, x, y, r=0.45):
        return any(math.hypot(x - a, y - b) < r for a, b in self.trail)


def weight(rule, x, y, F, rho):
    """Facilitation and edge effects as an acceptance weight in [0, 1]."""
    sh = F.shade(x, y)
    if rule == "canopy_edge":                 # shrubs in the ring of light at a crown's edge
        best = 0.0
        for tx, ty, cr, _h in F.trees:
            d = math.hypot(x - tx, y - ty) / max(cr, 0.5)
            best = max(best, math.exp(-((d - 1.0) / 0.35) ** 2))
        return best * (0.6 + 0.4 * smooth(-1, 1, x / 9.0))
    if rule == "light_edge":                  # the bright, open side: the edge effect
        return smooth(-0.2, 0.9, x / 9.0) * (1.0 - 0.6 * sh) * smooth(0.3, 0.7, rho)
    if rule == "half_shade":                  # bracken under the crown margins
        return math.exp(-((sh - 0.45) / 0.3) ** 2)
    if rule == "deep_shade":                  # ferns on the shaded, damp side near trunks
        return sh * smooth(0.2, -0.8, x / 9.0 + 0.3)
    if rule == "light_and_boulders":          # grass in the open and banked against boulders
        lee = 0.0
        for bx, by, br in F.rocks:
            d = math.hypot(x - (bx - br), y - by)          # the upslope (-x) side catches soil
            lee = max(lee, math.exp(-(d / (br + 0.6)) ** 2))
        return max((1.0 - sh) * 0.8, lee)
    return 1.0


def lean(x, y, F, own_r, base_deg, max_deg, light=0.6):
    """(azimuth, tilt in radians): away from crowded neighbours toward the gap, and toward the
    light (+x). Stronger when crowded."""
    gx, gy = light, 0.0
    for tx, ty, cr, _h in F.trees:
        dx, dy = x - tx, y - ty
        d = math.hypot(dx, dy)
        if 0.05 < d < own_r + cr + 2.0:
            gx += dx / (d * d) * 4.0
            gy += dy / (d * d) * 4.0
    m = math.hypot(gx, gy)
    tilt = math.radians(min(max_deg, base_deg + 3.0 * m))
    return math.atan2(gy, gx), tilt


def ground_z(F, x):
    return -F.slope * x


def member_variants(lib_index, key, season):
    """The library variants of member ``key`` in ``season``: [(lib key, variant dict)]."""
    presets = lib_index.get("presets", {})
    for k in ("%s-%s" % (key, season), key):
        if presets.get(k):
            return k, presets[k]
    for k in sorted(presets):
        if k.startswith(key + "-") and presets[k]:
            return k, presets[k]
    return None, []


def layout(bank, seed, slope, wind, lib_index, season="summer"):
    """Place one variant of ``bank``. Returns {"items": [...], "counts": {...}, "tris": n,
    "budget": n, "dropped": {...}, "missing": [...]} in the bank's local frame."""
    rnd = random.Random("%s/%d/%g/%g" % (bank.get("name", ""), seed, slope, wind))
    R = bank["radius_m"]
    O = Outline(R, rnd)
    F = Field(slope, wind)
    wr = math.radians(wind)
    wdir = (math.cos(wr), math.sin(wr))
    items, missing = [], []

    def rand_point(rmax=1.25):
        while True:
            x, y = rnd.uniform(-R * rmax, R * rmax), rnd.uniform(-R * rmax, R * rmax)
            if O.rho(x, y) <= rmax:
                return x, y

    def pick_variant(key):
        lk, vs = member_variants(lib_index, key, season)
        if not vs:
            if key not in missing:
                missing.append(key)
            return None, None
        return lk, rnd.randrange(len(vs))

    members = sorted(bank["members"], key=lambda m: LAYERS.index(m["layer"]))
    # canopy first: hard-core spacing (competition) inside the core
    for m in [m for m in members if m["layer"] == "canopy"]:
        lk, _ = pick_variant(m["key"])
        if lk is None:
            continue
        vs = member_variants(lib_index, m["key"], season)[1]
        want = rnd.randint(*m["n"])
        for _ in range(want * 40):
            if want <= 0:
                break
            x, y = rand_point(bank["core"])
            if rnd.random() > fade(O.rho(x, y), "canopy", bank["core"]):
                continue
            if not spaced((x, y), [(t[0], t[1]) for t in F.trees], m["spacing_m"]):
                continue
            vi = rnd.randrange(len(vs))
            sc = rnd.uniform(*m["scale"])
            sx, sy, sz = vs[vi]["size_m"]
            cr = max(sx, sy) / 2 * sc
            az, tilt = lean(x, y, F, cr, 1.5, 7.0)
            # the crown's long axis along the wind; 0 when x is already the long one
            yaw = wr + (0.0 if sx >= sy else math.pi / 2)
            items.append({"type": "member", "key": m["key"], "lib": lk, "variant": vi,
                          "layer": "canopy", "x": x, "y": y, "z": ground_z(F, x) - 0.3,
                          "yaw": yaw, "lean_az": az, "tilt": tilt, "scale": sc,
                          "shear": [wdir[0] * 0.06, wdir[1] * 0.06],
                          "tris": vs[vi]["tris"], "h": sz * sc, "crown_r": cr})
            F.trees.append((x, y, cr, sz * sc))
            want -= 1
    # leans need the whole canopy: recompute now every tree is known
    for it in items:
        F2 = Field(slope, wind)
        F2.trees = [t for t in F.trees if (t[0], t[1]) != (it["x"], it["y"])]
        it["lean_az"], it["tilt"] = lean(it["x"], it["y"], F2, it["crown_r"], 1.5, 7.0)
    # rocks: anywhere, sunk, long axis down the slope
    for m in [m for m in members if m["layer"] == "rock"]:
        lk, _ = pick_variant(m["key"])
        if lk is None:
            continue
        vs = member_variants(lib_index, m["key"], season)[1]
        want = rnd.randint(*m["n"])
        for _ in range(want * 40):
            if want <= 0:
                break
            x, y = rand_point(1.0)
            if F.near_trunk(x, y, 2.0) or not spaced((x, y), [(b[0], b[1]) for b in F.rocks], m["spacing_m"]):
                continue
            vi = rnd.randrange(len(vs))
            sc = rnd.uniform(*m["scale"])
            br = max(vs[vi]["size_m"][0], vs[vi]["size_m"][1]) / 2 * sc
            items.append({"type": "member", "key": m["key"], "lib": lk, "variant": vi, "layer": "rock",
                          "x": x, "y": y, "z": ground_z(F, x) - m.get("sink", 0.3) * vs[vi]["size_m"][2] * sc,
                          "yaw": 0.0, "lean_az": 0.0, "tilt": math.atan(slope), "scale": sc,
                          "shear": [0, 0], "tris": vs[vi]["tris"], "h": vs[vi]["size_m"][2] * sc})
            F.rocks.append((x, y, br))
            want -= 1
    fa = bank.get("fauna") or {}
    # the game trail, before the understorey and ground cover it tramples: in at the light edge,
    # out at the shaded one, steering round trunks and rocks
    if fa.get("trail"):
        x, y = R * 1.2, rnd.uniform(-0.4, 0.4) * R
        tx, ty = -R * 1.2, rnd.uniform(-0.4, 0.4) * R
        pts = [(x, y)]
        for _ in range(200):
            dx, dy = tx - x, ty - y
            d = math.hypot(dx, dy)
            if d < 0.8:
                break
            hx, hy = dx / d, dy / d
            for ox, oy, rr in [(t[0], t[1], 1.2) for t in F.trees] + [(b[0], b[1], b[2] + 0.6) for b in F.rocks]:
                ex, ey = x - ox, y - oy
                e = math.hypot(ex, ey)
                if e < rr + 2.0:
                    hx += ex / max(e, 0.1) * (rr + 2.0 - e) * 0.6
                    hy += ey / max(e, 0.1) * (rr + 2.0 - e) * 0.6
            h = math.hypot(hx, hy)
            x, y = x + 0.5 * hx / h, y + 0.5 * hy / h
            pts.append((x, y))
        F.trail = pts
        items.append({"type": "trail", "points": [[px, py, ground_z(F, px) + 0.01] for px, py in pts[::2]],
                      "width": 0.45, "tris": GEN_TRIS["trail"] * max(1, len(pts[::2]) // 40 + 1)})
    # understorey: weighted by facilitation, hard-core among shrubs, kept off trunks and trail
    browse = fa.get("browse_m")
    for m in [m for m in members if m["layer"] == "understorey"]:
        lk, _ = pick_variant(m["key"])
        if lk is None:
            continue
        vs = member_variants(lib_index, m["key"], season)[1]
        want = rnd.randint(*m["n"])
        for _ in range(want * 200):
            if want <= 0:
                break
            x, y = rand_point(1.0)
            rho = O.rho(x, y)
            if rnd.random() > fade(rho, "understorey", bank["core"]) * weight(m["rule"], x, y, F, rho):
                continue
            if F.near_trunk(x, y, 1.4) or F.near_rock(x, y, 0.6) or F.on_trail(x, y, 1.0) or \
                    not spaced((x, y), [(s[0], s[1]) for s in F.shrubs], m["spacing_m"]):
                continue
            vi = rnd.randrange(len(vs))
            sc = rnd.uniform(*m["scale"])
            sx, sy, sz = vs[vi]["size_m"]
            az, tilt = lean(x, y, F, max(sx, sy) / 2 * sc, 4.0, 14.0, light=1.0)
            near_trail = bool(F.trail) and min(math.hypot(x - a, y - b) for a, b in F.trail) < 3.0
            items.append({"type": "member", "key": m["key"], "lib": lk, "variant": vi,
                          "layer": "understorey", "x": x, "y": y, "z": ground_z(F, x) - 0.2,
                          "yaw": wr, "lean_az": az, "tilt": tilt, "scale": sc,
                          "shear": [wdir[0] * 0.04, wdir[1] * 0.04], "tris": vs[vi]["tris"],
                          "h": sz * sc, "browse_m": browse if (browse and near_trail) else None})
            F.shrubs.append((x, y, max(sx, sy) / 2 * sc, sz * sc))
            want -= 1
    # ground cover: Matérn clusters whose parents follow the rule; children thinned by the fade
    for m in [m for m in members if m["layer"] == "ground"]:
        lk, _ = pick_variant(m["key"])
        if lk is None:
            continue
        vs = member_variants(lib_index, m["key"], season)[1]

        def parent(m=m):
            for _ in range(400):
                x, y = rand_point(1.15)
                if rnd.random() < weight(m["rule"], x, y, F, O.rho(x, y)):
                    return x, y
            return rand_point(1.0)

        for x, y in matern(rnd, rnd.randint(*m["clusters"]), m["per_cluster"], m["cluster_r"], parent):
            if rnd.random() > fade(O.rho(x, y), "ground", bank["core"]):
                continue
            if F.near_trunk(x, y, 0.5) or F.near_rock(x, y, -0.1) or F.on_trail(x, y):
                continue
            vi = rnd.randrange(len(vs))
            sc = rnd.uniform(*m["scale"])
            items.append({"type": "member", "key": m["key"], "lib": lk, "variant": vi, "layer": "ground",
                          "x": x, "y": y, "z": ground_z(F, x) - 0.05,
                          "yaw": wr + rnd.uniform(-0.6, 0.6), "lean_az": 0.0,
                          "tilt": 0.5 * math.atan(slope), "scale": sc, "shear": [0, 0],
                          "tris": vs[vi]["tris"], "h": vs[vi]["size_m"][2] * sc,
                          "priority": m.get("priority", 9)})
    # deadfall: a fallen trunk lies along the slope, its foot at a gap among the canopy
    for _ in range(rnd.randint(*bank.get("deadfall", [0, 0]))):
        for _ in range(60):
            x, y = rand_point(0.8)
            if not F.near_trunk(x, y, 2.5) and not F.near_rock(x, y, 1.0) and not F.on_trail(x, y, 1.0):
                break
        az, _t = lean(x, y, F, 1.0, 0, 0, light=0.0)
        L = rnd.uniform(5.0, 9.0)
        yaw = math.atan2(0.4 * math.sin(az), 1.0 + 0.4 * math.cos(az))   # mostly down the slope (+x)
        items.append({"type": "log", "x": x, "y": y, "z": ground_z(F, x), "yaw": yaw, "length": L,
                      "radius": rnd.uniform(0.18, 0.32), "slope": slope, "tris": GEN_TRIS["log"]})
    # climbers and moss on what stands
    for it in [i for i in items if i["type"] == "member" and i["layer"] == "canopy"]:
        if rnd.random() < bank.get("vines", 0):
            items.append({"type": "vine", "host": items.index(it), "x": it["x"], "y": it["y"],
                          "z": it["z"] + 0.3, "side": math.pi + rnd.uniform(-0.5, 0.5),
                          "height": it["h"] * rnd.uniform(0.3, 0.55), "tris": GEN_TRIS["vine"]})
    if bank.get("moss"):
        for it in list(items):
            if it["type"] == "member" and it["layer"] in ("canopy", "rock"):
                n = 3 if it["layer"] == "canopy" else 2
                for k in range(n):
                    if it["layer"] == "canopy":         # the shaded foot of the trunk
                        a = math.pi + (k - 1) * 0.6
                        items.append({"type": "moss", "x": it["x"] + 0.45 * math.cos(a),
                                      "y": it["y"] + 0.45 * math.sin(a), "z": ground_z(F, it["x"]) + 0.05,
                                      "r": 0.45, "tris": GEN_TRIS["moss"]})
                    else:                              # the boulder's top, upslope half
                        items.append({"type": "moss", "x": it["x"] - 0.2 * k, "y": it["y"],
                                      "z": it["z"] + it["h"] * 0.92, "r": 0.4 * it["scale"] + 0.2,
                                      "tris": GEN_TRIS["moss"]})
            elif it["type"] == "log":
                items.append({"type": "moss", "x": it["x"], "y": it["y"], "z": it["z"] + it["radius"],
                              "r": 0.5, "on": "log", "tris": GEN_TRIS["moss"]})
    # fauna, part of the mass
    canopy = [i for i in items if i["type"] == "member" and i["layer"] == "canopy"]
    if canopy:
        for _ in range(rnd.randint(*fa.get("birds", [0, 0]))):
            t = canopy[rnd.randrange(len(canopy))]
            a = rnd.uniform(0, 2 * math.pi)
            items.append({"type": "bird", "x": t["x"] + 0.8 * t["crown_r"] * math.cos(a),
                          "y": t["y"] + 0.8 * t["crown_r"] * math.sin(a),
                          "z": t["z"] + t["h"] * rnd.uniform(0.6, 0.88),
                          "yaw": wr + math.pi, "size": rnd.uniform(0.18, 0.3), "tris": GEN_TRIS["bird"]})
    for _ in range(rnd.randint(*fa.get("swarms", [0, 0]))):
        best = max((rand_point(0.9) for _ in range(30)), key=lambda p: (1 - F.shade(*p)) + 0.1 * p[0] / R)
        items.append({"type": "insects", "x": best[0], "y": best[1],
                      "z": ground_z(F, best[0]) + rnd.uniform(1.0, 2.0), "r": 0.7, "n": 30,
                      "tris": GEN_TRIS["insects"]})
    logs = [i for i in items if i["type"] == "log"]
    for _ in range(rnd.randint(*fa.get("frogs", [0, 0])) if logs else 0):
        lg = logs[rnd.randrange(len(logs))]
        t = rnd.uniform(-0.4, 0.4) * lg["length"]
        side = 1 if rnd.random() < 0.5 else -1
        px = lg["x"] + t * math.cos(lg["yaw"]) - side * (lg["radius"] + 0.15) * math.sin(lg["yaw"])
        py = lg["y"] + t * math.sin(lg["yaw"]) + side * (lg["radius"] + 0.15) * math.cos(lg["yaw"])
        items.append({"type": "frog", "x": px, "y": py, "z": ground_z(F, px),
                      "yaw": lg["yaw"] + side * math.pi / 2, "size": 0.07, "tris": GEN_TRIS["frog"]})
    if fa.get("burrow") and F.rocks:
        bx, by, br = F.rocks[0]
        x = bx + br + 0.4
        items.append({"type": "burrow", "x": x, "y": by, "z": ground_z(F, x), "yaw": 0.0, "r": 0.35,
                      "tris": GEN_TRIS["burrow"]})
    if F.trail:
        for _ in range(rnd.randint(*fa.get("droppings", [0, 0]))):
            px, py = F.trail[rnd.randrange(len(F.trail))]
            items.append({"type": "dropping", "x": px + rnd.uniform(-0.2, 0.2), "y": py + rnd.uniform(-0.2, 0.2),
                          "z": ground_z(F, px), "n": rnd.randint(3, 6), "tris": GEN_TRIS["dropping"] * 4})
    dropped = fit_budget(items, bank["budget"])
    counts = {}
    for it in items:
        k = it["layer"] if it["type"] == "member" else it["type"]
        counts[k] = counts.get(k, 0) + 1
    species = sorted({i["key"] for i in items if i["type"] == "member" and i["layer"] != "rock"})
    return {"items": items, "counts": counts, "species": species,
            "tris": sum(i["tris"] for i in items), "budget": bank["budget"], "dropped": dropped,
            "missing": missing, "seed": seed, "slope": slope, "wind": wind, "radius_m": R}


def fit_budget(items, budget):
    """Drop ground-cover plants, lowest priority (highest number) and farthest out first, until
    the estimate is under ``budget``. Canopy, rocks and fauna are never dropped. Returns
    {member key: how many dropped}."""
    total = sum(i["tris"] for i in items)
    dropped = {}
    if total <= budget:
        return dropped
    cand = sorted([i for i in items if i["type"] == "member" and i["layer"] == "ground"],
                  key=lambda i: (-i.get("priority", 9), -math.hypot(i["x"], i["y"])))
    for it in cand:
        if total <= budget:
            break
        items.remove(it)
        total -= it["tris"]
        dropped[it["key"]] = dropped.get(it["key"], 0) + 1
    return dropped


# ── variants, library ──────────────────────────────────────────────────────────────────────
def variants(bank):
    """[(index, slope, wind)] for a bank: every slope class times every wind, ``seeds`` times
    each (different layouts for the same ground and wind, so two neighbours on the same slope do
    not repeat one patch; the scene tells them apart by position, site_scene_kit.bank_pick)."""
    out = []
    for _r in range(bank.get("seeds", 1)):
        for s in bank["slopes"]:
            for w in bank["winds"]:
                out.append((len(out), s, w))
    return out


def key_of(name, season):
    return "%s-%s" % (name, season) if season else name


def banks_index(lib):
    """The ``banks`` table of library.json: {key: [variant]} from the sidecars under _banks/."""
    out = {}
    root = os.path.join(lib, BANK_DIR)
    for key in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        d = os.path.join(root, key)
        for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                sc = json.load(fh)
            lods = sc.get("lods") or {}
            if not sc.get("ok") or not all(os.path.exists(os.path.join(d, (lods.get(L) or {}).get("glb", "?")))
                                           for L in ("hero", "mid", "far")):
                continue
            out.setdefault(key, []).append(
                {"name": sc["name"], "bank": sc["bank"], "slope": sc["slope"], "wind": sc["wind"],
                 "radius_m": sc["radius_m"], "near_m": sc["near_m"], "mid_m": sc["mid_m"],
                 "lods": {L: {"glb": BANK_DIR + "/" + key + "/" + lods[L]["glb"],
                              "tris": lods[L]["tris"], "sha256": lods[L]["sha256"]}
                          for L in ("hero", "mid", "far")},
                 "frame_m": sc["frame_m"], "species": sc["species"], "under_budget": sc["under_budget"]})
    return out


# ── commands ───────────────────────────────────────────────────────────────────────────────
def _proclib():
    sys.path.insert(0, HERE)
    import proclib
    return proclib


def load_index(lib):
    p = os.path.join(lib, "library.json")
    if not os.path.exists(p):
        raise ValueError("no library.json in %s (bake the members first)" % lib)
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def get_bank(name):
    if name not in BANKS:
        raise ValueError("no bank %r (have: %s)" % (name, ", ".join(sorted(BANKS))))
    b = dict(BANKS[name])
    b["name"] = name
    return b


def cmd_list(a):
    if a.json:
        print(json.dumps(BANKS, indent=1))
        return 0
    for k, b in BANKS.items():
        print("%-16s %s" % (k, b["what"]))
        print("  members: %s" % ", ".join("%s(%s)" % (m["key"], m["layer"]) for m in b["members"]))
        print("  variants: %d (slopes %s x winds %s); budget hero %d, mid %d, far %d tris"
              % (len(variants(b)), b["slopes"], b["winds"], b["budget"], b["mid_budget"], b["far_budget"]))
    return 0


def cmd_layout(a):
    P = _proclib()
    lib = os.path.abspath(a.lib or P.default_lib())
    b = get_bank(a.bank)
    L = layout(b, a.seed, a.slope, a.wind, load_index(lib), a.season)
    if a.json:
        print(json.dumps(L, indent=1))
        return 0
    print("[layout] %s seed %d slope %g wind %g: %s" % (a.bank, a.seed, a.slope, a.wind,
          ", ".join("%s %d" % kv for kv in sorted(L["counts"].items()))))
    print("[species] %s" % ", ".join(L["species"]))
    print("[tris] %d estimated, budget %d%s" % (L["tris"], L["budget"],
          ("; dropped " + ", ".join("%s %d" % kv for kv in L["dropped"].items())) if L["dropped"] else ""))
    if L["missing"]:
        print("[missing] not in the library: %s" % ", ".join(L["missing"]))
    return 0


# Colours for members whose preset carries none (Infinigen's generic factories): linear RGB, by
# habit. A preset's own ``colors`` (season applied) always win.
HABIT_COLOURS = {
    "bracken": {"wood": [0.12, 0.10, 0.05], "foliage": [0.13, 0.22, 0.04]},
    "fern": {"wood": [0.10, 0.12, 0.05], "foliage": [0.06, 0.16, 0.04]},
    "grass_tuft": {"wood": [0.20, 0.20, 0.10], "foliage": [0.20, 0.25, 0.08]},
    "bush": {"wood": [0.12, 0.09, 0.06], "foliage": [0.07, 0.15, 0.04]},
    "boulder": {"wood": [0.30, 0.29, 0.27], "foliage": [0.16, 0.24, 0.05]},
}


def member_colours(bank, season, P):
    """{member key: colors} for the Blender half: the preset's own, else HABIT_COLOURS."""
    out = {}
    for m in bank["members"]:
        k = m["key"]
        c = None
        try:
            pr = P.PRESETS.get(k)
            if pr is not None:
                c = P.resolve(k, season if pr.get("season") else None)["colors"]
        except ValueError:
            c = None
        out[k] = m.get("colors") or c or HABIT_COLOURS.get(k)
    return out


def blender_exe(given=None):
    if given:
        return given
    import site_scene_kit
    return site_scene_kit.find_blender()


def cmd_bake(a):
    P = _proclib()
    lib = os.path.abspath(a.lib or P.default_lib())
    b = get_bank(a.bank)
    idx = load_index(lib)
    exe = blender_exe(a.blender)
    if not exe:
        print("no Blender found (set BLENDER= or pass --blender)")
        return 2
    key = key_of(a.bank, a.season)
    d = os.path.join(lib, BANK_DIR, key)
    os.makedirs(d, exist_ok=True)
    work = os.path.join(lib, "_work", "bank-" + key)
    os.makedirs(work, exist_ok=True)
    rows, failed = [], 0
    for i, slope, wind in variants(b):
        if a.only is not None and i != a.only:
            continue
        seed = a.seed + i
        name = "%s-s%d" % (key, seed)
        sc_path = os.path.join(d, name + ".json")
        if os.path.exists(sc_path) and not a.force:
            print("[bank] %s exists (--force to bake again)" % name)
            continue
        L = layout(b, seed, slope, wind, idx, a.season)
        if L["missing"]:
            print("refused: members not in the library: %s (bake them first)" % ", ".join(L["missing"]))
            return 2
        job = {"name": name, "bank": a.bank, "layout": L, "lib": lib, "out_dir": d,
               "index": idx, "colours": member_colours(b, a.season, P),
               "mid_budget": b["mid_budget"], "far_budget": b["far_budget"],
               "budget": b["budget"], "result": os.path.join(work, name + ".result.json")}
        jp = os.path.join(work, name + ".job.json")
        with open(jp, "w", encoding="utf-8") as fh:
            json.dump(job, fh)
        cap = float(a.mem_cap or 6.0)
        cmd, is_capped = P.capped([exe, "-b", "--factory-startup", "-noaudio", "-P", BLENDER_SCRIPT,
                                   "--", jp], cap)
        t = time.time()
        log = os.path.join(work, name + ".log")
        with open(log, "w") as lf:
            p = subprocess.Popen(cmd, stdout=lf, stderr=lf)
            _pid, status, ru = os.wait4(p.pid, 0)
        wall = time.time() - t
        try:
            with open(job["result"], encoding="utf-8") as fh:
                res = json.load(fh)
        except (OSError, ValueError):
            res = {"ok": False, "error": "no result; see %s" % log}
        res.update({"name": name, "bank": a.bank, "season": a.season, "seed": seed, "slope": slope,
                    "wind": wind, "radius_m": b["radius_m"], "near_m": b["near_m"], "mid_m": b["mid_m"],
                    "counts": L["counts"], "species": L["species"], "dropped": L["dropped"],
                    "estimate_tris": L["tris"], "budget": b["budget"],
                    "wall_s": round(wall, 1), "peak_rss_mb": int(ru.ru_maxrss / 1024),
                    "mem_cap_mb": int(cap * 1024) if is_capped else None,
                    "members": sorted({"%s#%d" % (i["lib"], i["variant"]) for i in L["items"]
                                       if i["type"] == "member"}),
                    "member_sha256": {i["lib"] + "#" + str(i["variant"]):
                                      idx["presets"][i["lib"]][i["variant"]]["glb_sha256"]
                                      for i in L["items"] if i["type"] == "member"},
                    "licence": b["licence"], "generated": True,
                    "tool": "proclib_bank.py", "tool_commit": P.git_short(HERE)})
        if res.get("ok"):
            res["under_budget"] = (res["lods"]["hero"]["tris"] <= b["budget"]
                                   and res["lods"]["mid"]["tris"] <= b["mid_budget"]
                                   and res["lods"]["far"]["tris"] <= b["far_budget"])
        with open(sc_path, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
        if res.get("ok"):
            lo = res["lods"]
            print("[bank] %s slope %g wind %g: hero %d, mid %d, far %d tris (budget %d/%d/%d) %s, "
                  "%.0fs, %d MB" % (name, slope, wind, lo["hero"]["tris"], lo["mid"]["tris"], lo["far"]["tris"],
                                    b["budget"], b["mid_budget"], b["far_budget"],
                                    "under" if res["under_budget"] else "OVER", wall, res["peak_rss_mb"]),
                  flush=True)
            failed += 0 if res["under_budget"] else 1
        else:
            print("[bank] %s FAILED: %s" % (name, res.get("error")), flush=True)
            failed += 1
        rows.append(res)
    P.build_index(lib)
    print("[index] %s" % os.path.join(lib, "library.json"))
    if a.json:
        print(json.dumps(rows, indent=1))
    return 1 if failed else 0


def cmd_sheet(a):
    P = _proclib()
    lib = os.path.abspath(a.lib or P.default_lib())
    key = key_of(a.bank, a.season)
    vs = banks_index(lib).get(key)
    if not vs:
        raise ValueError("no baked variants of %s (bake first)" % key)
    exe = blender_exe(a.blender)
    if not exe:
        print("no Blender found (set BLENDER= or pass --blender)")
        return 2
    out = os.path.abspath(a.out or os.path.join(lib, "_sheets", "bank-" + key + ".png"))
    work = os.path.join(lib, "_work", "banksheet-" + key)
    os.makedirs(work, exist_ok=True)
    pick = vs[:a.variants] if a.variants else vs
    job = {"sheet": True, "glbs": [[os.path.join(lib, v["lods"][L]["glb"]) for L in ("hero", "mid", "far")]
                                   for v in pick],
           "labels": ["%s  slope %g  wind %g" % (v["name"], v["slope"], v["wind"]) for v in pick],
           "slopes": [v["slope"] for v in pick],
           "out": out, "work": work, "samples": a.samples, "radius_m": pick[0]["radius_m"]}
    jp = os.path.join(work, "sheet.job.json")
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(job, fh)
    cmd, _c = P.capped([exe, "-b", "--factory-startup", "-noaudio", "-P", BLENDER_SCRIPT, "--", jp], 8.0)
    rc = subprocess.call(cmd, stdout=subprocess.DEVNULL)
    shots_p = os.path.join(work, "shots.json")
    if rc != 0 or not os.path.exists(shots_p):
        print("[sheet] failed (exit %d)" % rc)
        return 1
    with open(shots_p) as fh:
        shots = json.load(fh)
    compose_sheet(shots, job["labels"], out, "%s — hero (oblique, top), mid, far; GENERATED" % key)
    print("[sheet] %s" % out)
    return 0


def compose_sheet(shots, labels, out, title):
    """One row per variant: hero oblique, hero top, mid, far (as the Blender half names them)."""
    from PIL import Image, ImageDraw
    order = ("hero_oblique", "hero_top", "mid_oblique", "far_oblique")
    rows = {}
    for p in shots:
        b = os.path.basename(p)[:-4]
        vi, rest = b.split("_", 1)
        rows.setdefault(int(vi[1:]), {})[rest] = p
    cell, pad, head = 320, 6, 26
    W = len(order) * (cell + pad) + pad
    H = head + len(rows) * (cell + 22 + pad) + pad
    sheet = Image.new("RGB", (W, H), (245, 243, 238))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 6), title, fill=(30, 30, 30))
    for r, vi in enumerate(sorted(rows)):
        y = head + r * (cell + 22 + pad)
        d.text((pad, y), labels[vi] if vi < len(labels) else "", fill=(30, 30, 30))
        for c, k in enumerate(order):
            if k in rows[vi]:
                im = Image.open(rows[vi][k]).convert("RGB").resize((cell, cell))
                sheet.paste(im, (pad + c * (cell + pad), y + 16))
                d.text((pad + c * (cell + pad) + 4, y + 18), k.replace("_", " "), fill=(255, 255, 255))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sheet.save(out)


def cmd_compare(a):
    """Side by side, camera by camera: a render run with banks and the same cameras without."""
    from PIL import Image, ImageDraw
    pairs = []
    for fn in sorted(os.listdir(a.banks)):
        if fn.startswith("render_") and fn.endswith(".png") and os.path.exists(os.path.join(a.base, fn)):
            pairs.append(fn)
    if not pairs:
        raise ValueError("no render_<camera>.png in both %s and %s" % (a.banks, a.base))
    w = a.width
    ims = []
    for fn in pairs:
        L = Image.open(os.path.join(a.base, fn)).convert("RGB")
        R = Image.open(os.path.join(a.banks, fn)).convert("RGB")
        h = int(L.height * w / L.width)
        ims.append((fn[7:-4], L.resize((w, h)), R.resize((w, h))))
    pad, head, cap = 8, 30, 20
    W = 2 * w + 3 * pad
    H = head + sum(cap + im[1].height + pad for im in ims) + pad
    sheet = Image.new("RGB", (W, H), (245, 243, 238))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), a.title or "left: one kind per point (proclib library)   right: tangled banks   "
           "GENERATED, illustrative", fill=(30, 30, 30))
    y = head
    for name, L, R in ims:
        d.text((pad, y + 3), "%s - one kind per point" % name, fill=(30, 30, 30))
        d.text((2 * pad + w, y + 3), "%s - tangled banks" % name, fill=(30, 30, 30))
        sheet.paste(L, (pad, y + cap))
        sheet.paste(R, (2 * pad + w, y + cap))
        y += cap + L.height + pad
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    sheet.save(a.out)
    print("[compare] %s (%s)" % (a.out, ", ".join(p[7:-4] for p in pairs)))
    return 0


DEFAULT_SCATTERS = ("pebbles", "ground_twigs", "ground_leaves", "grass", "fern", "ground_mushroom",
                    "moss", "lichen", "ivy", "chopped_trees")


def cmd_cost(a):
    """One Infinigen scatter per capped process on a bank-sized tile, then the nature scene."""
    P = _proclib()
    lib = os.path.abspath(a.lib or P.default_lib())
    out = os.path.join(lib, "_bankcost")
    os.makedirs(out, exist_ok=True)
    py, src = P.ENGINE_PY["infinigen"], os.path.join(P.ENGINE_SRC["infinigen"], "src")
    if not os.path.exists(py):
        print("refused: no Infinigen venv at %s" % py)
        return 2
    rows = []
    for name in (a.scatters.split(",") if a.scatters else DEFAULT_SCATTERS):
        res = os.path.join(out, name + ".json")
        cmd, capped_ = P.capped([py, COST_SCRIPT, name, str(a.tile), "1", res], a.mem_cap)
        t = time.time()
        try:
            p = subprocess.run(cmd, cwd=src, capture_output=True, text=True, timeout=a.timeout)
            rc, tail = p.returncode, (p.stdout + p.stderr)[-600:]
        except subprocess.TimeoutExpired:
            rc, tail = None, "timed out after %ds" % a.timeout
        try:
            with open(res, encoding="utf-8") as fh:
                row = json.load(fh)
        except (OSError, ValueError):
            row = {"scatter": name, "tile_m": a.tile, "ok": False,
                   "error": ("killed at the %.0f GB cap" % a.mem_cap) if rc in (-9, 137) else tail.strip()[-300:]}
        row["process_wall_s"] = round(time.time() - t, 1)
        row["mem_cap_gb"] = a.mem_cap if capped_ else None
        rows.append(row)
        print("[cost] %-15s %s" % (name, ("%9d tris  %6.0f/m2  %6.1fs  %6.0f MB" % (
            row["tris"], row["tris_per_m2"], row["wall_s"], row["peak_mb"])) if row.get("ok")
            else "FAILED " + str(row.get("error"))[:160]), flush=True)
    # the nature scene cropped to a tile: does it start at all on this host?
    t = time.time()
    try:
        p = subprocess.run([py, "-m", "infinigen_examples.generate_nature", "--seed", "1", "--task", "coarse",
                            "--output_folder", os.path.join(out, "nature"), "-g", "forest.gin", "simple.gin"],
                           cwd=src, capture_output=True, text=True, timeout=a.timeout)
        txt = p.stdout + p.stderr
        err = next((ln for ln in reversed(txt.splitlines()) if "Error" in ln), "") if p.returncode else ""
        nat = {"scatter": "generate_nature (forest, coarse)", "ok": p.returncode == 0,
               "error": err[:300] or None, "process_wall_s": round(time.time() - t, 1)}
    except subprocess.TimeoutExpired:
        nat = {"scatter": "generate_nature (forest, coarse)", "ok": False,
               "error": "timed out after %ds" % a.timeout}
    rows.append(nat)
    print("[cost] generate_nature %s" % ("ran" if nat["ok"] else "FAILED " + str(nat["error"])[:200]))
    with open(os.path.join(out, "costs.json"), "w", encoding="utf-8") as fh:
        json.dump({"host": os.uname().nodename, "tile_m": a.tile, "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "rows": rows}, fh, indent=1)
    print("[wrote] %s" % os.path.join(out, "costs.json"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="proclib.py bank", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("layout")
    s.add_argument("bank")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--slope", type=float, default=0.0)
    s.add_argument("--wind", type=float, default=0.0)
    s.add_argument("--season", default="summer")
    s.add_argument("--lib")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("bake")
    s.add_argument("bank")
    s.add_argument("--season", default="summer")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--only", type=int, help="bake only variant N (0-based)")
    s.add_argument("--lib")
    s.add_argument("--mem-cap", type=float, metavar="GB")
    s.add_argument("--blender")
    s.add_argument("--force", action="store_true")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("sheet")
    s.add_argument("bank")
    s.add_argument("--season", default="summer")
    s.add_argument("--variants", type=int, default=4, help="how many variants (0: all)")
    s.add_argument("--samples", type=int, default=16)
    s.add_argument("--lib")
    s.add_argument("--out")
    s.add_argument("--blender")
    s = sub.add_parser("compare")
    s.add_argument("banks", help="a scene render's --out folder rendered with --set banks=...")
    s.add_argument("base", help="the same cameras rendered without banks")
    s.add_argument("--out", required=True)
    s.add_argument("--width", type=int, default=960)
    s.add_argument("--title")
    s = sub.add_parser("cost")
    s.add_argument("--scatters")
    s.add_argument("--tile", type=float, default=10.0)
    s.add_argument("--mem-cap", type=float, default=8.0, metavar="GB")
    s.add_argument("--timeout", type=int, default=900)
    s.add_argument("--lib")
    a = ap.parse_args(argv)
    try:
        return {"list": cmd_list, "layout": cmd_layout, "bake": cmd_bake, "sheet": cmd_sheet,
                "compare": cmd_compare, "cost": cmd_cost}[a.cmd](a)
    except ValueError as ex:
        print("refused: %s" % ex)
        return 2


if __name__ == "__main__":
    sys.exit(main())
