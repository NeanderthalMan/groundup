#!/usr/bin/env python3
"""The shared kit for headless-Blender site scenes (factored from the first island scene).

A site scene is two halves split at bpy, and this module is the plain-Python machinery every
place shares on the first side of that split:

    <place>_common.py        the caller's plan, the source of truth (shore, footprints, heights)
    <place>_scene.py         the place's own scene builder: its Ground (landforms summed from
                             the plan's declarations), its massing tables, its fill rules and
                             its cameras.  It writes OUT/spec.json plus the binary grids below
                             and then hands OUT to Blender
    site_scene_kit.py        this file: the terrain grid writer, the fill-row writer, the
                             clearance hash, the clustering field, the hero-part builders,
                             finding and running Blender
    site_scene_blender.py    the bpy half, shared: reads OUT/spec.json and builds terrain,
                             sweeps, terraces, fill, the hero, footprints, points, cameras,
                             renders and (when the spec asks) the contact sheet

Nothing here needs numpy, so a place's spec — and its selftest — builds with plain python3 on
any host.  numpy is used only inside Blender, which ships its own.

**The spec contract** (what ``site_scene_blender.py`` reads; every key but ``terrain``,
``cameras``, ``sun`` and ``meta`` is optional):

    meta      place, title (the root collection), blend (file name), commit, rebuild, frame,
              notes (lines for the provenance text block)
    terrain   nu, nv, u0, v0, step, u_axis_en, v_axis_en, heights (f32 file), zones (u8 file),
              shading (optional overrides of the land colouring; see site_scene_blender.py)
    palette   {material: [hex, roughness]} added to / overriding the shared palette
    walls, terraces, lines, polys, points    the sweep / extrude / primitive lists
    fill      rows (f32, stride 8: e n z0 h w d ax ay), classes_file (u8), classes, count;
              a class's shape is a kit archetype (box, pyramid and, since kit v2, pitched,
              hipped, parapet, courtyard, stepped, roundhouse, leanto, awning, dock), with
              optional params and material2 (the render kit's spec, fill)
    scatter   rows (f32, stride 8: e n z w d h yaw roll), kinds_file (u8), kinds, layers, band —
              trees, reeds, hulls and yard clutter, each kind one prototype instanced onto its
              points with Geometry Nodes (kit v3; ScatterOut below, the render kit's spec)
    economy   ground (zones painted on the terrain), tracks (swept ribbons), instances (as
              scatter, each kind with a show_m distance cut), manifest, results, problems —
              what a place's economy manifest expands to (kit v5; Economy below)
    hero      {"parts": [box | lathe | pyramid], "props": {...}} — the place's hero edifice
              (an older spec calls it "temple"; both are read); a part's own "props" are
              merged over the hero's
    cameras   [{name, eye, target, lens | ortho_scale, hide?, eye_m?, serves?, why?}] —
              ``hide`` is a list of object-name prefixes left out of that camera's render
              only (a cutaway); ``eye_m``/``serves``/``why`` mark an eye-height camera and the
              scene it is placed for (see eye_fields below)
              ``keys`` (with ``interp``) moves the camera over render.frames; the sun takes
              keys the same way
    render    engine (EEVEE | CYCLES), samples, resolution, stamp, contact_sheet, output (PNG, or
              a multilayer EXR with passes and Cryptomatte), frames, fps, motion_blur (kit v7;
              render_problems below checks them)
    sea       false for an inland place: no sea plane at the period's datum (default true)
    params    {"set": {name: value}} — present only when a run overrode a declared parameter
              (--set / --params-json; see "declared scene parameters" below);
              provenance only, site_scene_blender.py does not read it

**Real ground**: a place with real-world terrain samples ETOPO 2022 15-arcsec
through ``DemGround`` (fetched from NOAA, cached with a sha256, bilinear on the −65 m datum) and
keeps only its plan's detail under 450 m; ``dem_provenance`` goes into ``terrain["dem"]``. A
place with none (an invented island) declares its ground by hand, as before.

Edit the plan and rerun; never edit the .blend.
"""
import array
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paths  # noqa: E402
import site_context as SC  # noqa: E402
MAC_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


# ── clustering and clearance ──────────────────────────────────────────────────────────────

def field(u, v, k):
    """A declared clustering field in [0, 1]: three sines, no noise library, no seed."""
    a = math.sin(u / (610.0 + 70 * k) + 1.7 * k) * math.sin(v / (530.0 + 50 * k) - 0.9 * k)
    b = math.sin((u + v) / (1370.0 + 90 * k) + k) * 0.6
    c = math.sin((u - 0.6 * v) / (290.0 + 30 * k) + 2.3 * k) * 0.3
    return max(0.0, min(1.0, 0.5 + 0.38 * (a + b + c)))


class Clear:
    """A spatial hash of what the fill must not stand on: named lines with their widths,
    named footprints (bounding boxes), named points, the hero."""

    def __init__(self, cell=60.0):
        self.cell, self.segs, self.boxes = cell, {}, {}

    def _cells(self, u0, v0, u1, v1):
        c = self.cell
        for i in range(int(math.floor(u0 / c)), int(math.floor(u1 / c)) + 1):
            for j in range(int(math.floor(v0 / c)), int(math.floor(v1 / c)) + 1):
                yield (i, j)

    def seg(self, a, b, hw):
        for key in self._cells(min(a[0], b[0]) - hw, min(a[1], b[1]) - hw,
                               max(a[0], b[0]) + hw, max(a[1], b[1]) + hw):
            self.segs.setdefault(key, []).append((a, b, hw))

    def box(self, u0, v0, u1, v1):
        for key in self._cells(u0, v0, u1, v1):
            self.boxes.setdefault(key, []).append((u0, v0, u1, v1))

    def blocked(self, u, v, r):
        c = self.cell
        i0, j0 = int(math.floor(u / c)), int(math.floor(v / c))
        for i in (i0 - 1, i0, i0 + 1):
            for j in (j0 - 1, j0, j0 + 1):
                for (u0, v0, u1, v1) in self.boxes.get((i, j), ()):
                    if u0 - r < u < u1 + r and v0 - r < v < v1 + r:
                        return True
                for (a, b, hw) in self.segs.get((i, j), ()):
                    du, dv = b[0] - a[0], b[1] - a[1]
                    L2 = du * du + dv * dv or 1.0
                    t = max(0.0, min(1.0, ((u - a[0]) * du + (v - a[1]) * dv) / L2))
                    if math.hypot(u - a[0] - t * du, v - a[1] - t * dv) < hw + r:
                        return True
        return False


def inside(p, ring):
    """Point-in-polygon (even-odd) for a closed or open ring of (u, v)."""
    x, y = p
    hit = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            hit = not hit
    return hit


# ── the terrain grid ────────────────────────────────────────────────────────────────────

def write_terrain(out_dir, height, zone, u_range, v_range, step, u_axis_en, v_axis_en,
                  shading=None):
    """Sample height(u, v) and zone(u, v, h) on a regular plan grid; write terrain_h.f32 and
    terrain_zone.u8 (u-major) and return the spec's ``terrain`` block."""
    nu = int(round((u_range[1] - u_range[0]) / step)) + 1
    nv = int(round((v_range[1] - v_range[0]) / step)) + 1
    hs, zs = array.array("f"), array.array("B")
    for j in range(nu):
        u = u_range[0] + j * step
        for i in range(nv):
            v = v_range[0] + i * step
            h = height(u, v)
            hs.append(h)
            zs.append(zone(u, v, h))
    with open(os.path.join(out_dir, "terrain_h.f32"), "wb") as fh:
        hs.tofile(fh)
    with open(os.path.join(out_dir, "terrain_zone.u8"), "wb") as fh:
        zs.tofile(fh)
    t = {"nu": nu, "nv": nv, "u0": u_range[0], "v0": v_range[0], "step": step,
         "u_axis_en": list(u_axis_en), "v_axis_en": list(v_axis_en),
         "heights": "terrain_h.f32", "zones": "terrain_zone.u8",
         "min": round(min(hs), 1), "max": round(max(hs), 1)}
    if shading:
        t["shading"] = shading
    return t


# ── the fill ────────────────────────────────────────────────────────────────────────────

def fill_classes(classes, counts=None):
    """The spec's ``fill.classes`` from [(name, material, shape)] or [(name, material, shape,
    extra)], where ``extra`` holds the archetype's ``params`` and an optional ``material2``
    (the roof; see the archetypes in site_scene_blender.py)."""
    out = []
    for i, c in enumerate(classes):
        d = {"name": c[0], "material": c[1], "shape": c[2]}
        if len(c) > 3:
            d.update(c[3])
        if counts is not None:
            d["count"] = counts[i]
        out.append(d)
    return out


_ARCH_NS = {}


def archetypes():
    """The kit's archetype table, read out of site_scene_blender.py's pure-Python section so a
    test can build every template without Blender: {shape: fn(params) -> (verts, faces, slots)}."""
    if not _ARCH_NS:
        with open(os.path.join(HERE, "site_scene_blender.py"), encoding="utf-8") as fh:
            src = fh.read()
        a = src.index("# ── archetypes (pure Python")
        b = src.index("# ── end archetypes")
        ns = {"math": math}
        exec(compile(src[a:b], "site_scene_blender.py#archetypes", "exec"), ns)
        _ARCH_NS.update(ns)
    return _ARCH_NS["ARCHETYPES"]


_RULES_NS = {}


def render_rules():
    """The render half's own rules for output, frames and keys (its pure-Python ``render rules``
    section): output_config, frame_config, keyed_at, camera_fields, RENDER_PASSES and the rest."""
    if not _RULES_NS:
        with open(os.path.join(HERE, "site_scene_blender.py"), encoding="utf-8") as fh:
            src = fh.read()
        a = src.index("# ── render rules (pure Python")
        b = src.index("# ── end render rules")
        ns = {"math": math}
        exec(compile(src[a:b], "site_scene_blender.py#render-rules", "exec"), ns)
        _RULES_NS.update(ns)
    return _RULES_NS


def render_problems(spec):
    """What the render half would refuse (exit 2) in the spec's output, frames and keys."""
    R, bad = render_rules(), []
    for check in (lambda: R["output_config"](spec.get("render") or {}), lambda: R["frame_config"](spec),
                  lambda: R["volume_config"](spec), lambda: R["fire_config"](spec),
                  lambda: R["sky_config"](spec.get("world") or {}), lambda: R["wind_config"](spec)):
        try:
            check()
        except ValueError as exc:
            bad.append(str(exc))
    return bad


# The direct sun of Blender's own physical sky, as linear Rec.709 irradiance: what it is above the
# air, and the optical depth one air mass adds per unit of air and of aerosol. Fitted to Cycles
# renders of a white plane under its sun disc (4.2, elevations 2-90 deg); it is within 6% of them
# from 10 deg up, so the kit's sun lamp and the sky behind it agree.
SUN_TOP = (164.0, 144.0, 134.1)
SUN_AIR = (0.0386, 0.0885, 0.2244)
SUN_AEROSOL = 0.0331
SKY_STRENGTH = 7.0 / 131.1         # a clear overhead sun is then the kit's default energy, 7


def clear_sun(elevation_deg, air=1.0, aerosol=1.0, flux=1.0, strength=SKY_STRENGTH):
    """(energy, "#rrggbb") of the sun lamp under a clear physical sky. Below the horizon: 0."""
    if elevation_deg <= 0:
        return 0.0, "#ffffff"
    mass = 1.0 / (math.sin(math.radians(elevation_deg))          # Kasten and Young 1989
                  + 0.50572 * (elevation_deg + 6.07995) ** -1.6364)
    rgb = [top * math.exp(-(a * air + SUN_AEROSOL * aerosol) * mass) for top, a in zip(SUN_TOP, SUN_AIR)]
    peak = max(rgb)
    srgb = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in (v / peak for v in rgb)]
    return peak * strength * flux, "#%02x%02x%02x" % tuple(int(round(255 * c)) for c in srgb)


# The same sky's own light on level ground, by sun elevation (the same renders, one unit of each).
SKY_LIGHT = ((-10, (0, 0, 0)), (-5, (0.02, 0.02, 0.03)), (-2, (0.31, 0.34, 0.42)), (2, (2.0, 2.3, 2.41)),
             (5, (3.19, 3.93, 4.45)), (10, (4.53, 5.71, 7.11)), (20, (6.0, 7.52, 10.09)),
             (40, (7.17, 8.96, 12.69)), (60, (7.6, 9.54, 13.88)), (90, (7.76, 9.79, 14.47)))


def sky_light(elevation_deg):
    """Mean radiance (linear Rec.709) of a clear sky at strength 1, for a reader with no sky model."""
    e = max(SKY_LIGHT[0][0], min(90.0, elevation_deg))
    for (e0, a), (e1, b) in zip(SKY_LIGHT, SKY_LIGHT[1:]):
        if e <= e1:
            t = (e - e0) / (e1 - e0)
            return tuple((x + (y - x) * t) / math.pi for x, y in zip(a, b))


def resolve_sun(spec, ctx):
    """Turn a dated sun into the numbers a job carries. ``spec["sun"]`` may name ``date``
    ("MM-DD" or a day of the year) and ``hour`` (local solar time) in place of a direction; the
    direction, energy and colour come from ``ctx``'s latitude and orbit, and a physical sky goes
    into ``world.sky`` unless the world already has a sky or an HDRI. Whatever the spec gives
    explicitly stays: a sun with its own ``azimuth_deg`` and ``elevation_deg`` is left alone.
    Records what it derived, and from what, under ``sun.derived``. Returns ``spec``."""
    sun = spec["sun"]
    if "date" not in sun and "hour" not in sun:
        return spec
    if "azimuth_deg" in sun and "elevation_deg" in sun:
        return spec
    if "azimuth_deg" in sun or "elevation_deg" in sun:
        raise ValueError("sun: give both azimuth_deg and elevation_deg, or neither with a date and hour")
    if "date" not in sun or "hour" not in sun:
        raise ValueError("sun: a dated sun needs both date and hour")
    if sun.get("keys"):
        raise ValueError("sun: a dated sun cannot carry keys; key azimuth_deg and elevation_deg instead")
    ctx = SC.get(ctx)
    at = SC.sun_at(ctx.lat, ctx.orbit, sun["date"], sun["hour"])
    world = spec.setdefault("world", {})
    if "sky" not in world and "hdri" not in world:
        world["sky"] = {}
    sky = render_rules()["sky_config"](world) or render_rules()["sky_config"]({"sky": {}})
    if "sky" in world:
        world["sky"] = dict(sky, strength=round(sky["strength"] * at["flux"], 6))
    energy, colour = clear_sun(at["elevation_deg"], sky["air"], sky["aerosol"], at["flux"], sky["strength"])
    given = [k for k in ("energy", "color") if k in sun]
    sun["azimuth_deg"], sun["elevation_deg"] = round(at["azimuth_deg"], 4), round(at["elevation_deg"], 4)
    sun.setdefault("energy", round(energy, 4))
    sun.setdefault("color", colour)
    src = ctx.climate.get("orbit") if isinstance(ctx.climate, dict) else None
    sun["derived"] = {"lat": ctx.lat, "orbit": list(ctx.orbit), "declination_deg": round(at["declination_deg"], 4),
                      "flux": round(at["flux"], 6), "given": given,
                      "source": "site_context.sun_at for %s, %s at %g h local solar time%s" % (
                          ctx.name, sun["date"], sun["hour"], "; orbit: %s" % (src,) if src else "")}
    return spec


def camera_at(cam, frame):
    """A spec camera's eye, target and lens (or ortho_scale) at ``frame``, keyed or not."""
    R = render_rules()
    return R["keyed_at"](cam, R["camera_fields"](cam), frame)


def archetype_mesh(shape, params=None, w=10.0, d=8.0, h=6.0):
    """One archetype at footprint w × d and height h, in local metres: (verts, faces, slots)."""
    tv, faces, slots = archetypes()[shape](params or {})
    verts = [(sx * w + ox, sy * d + oy, sz * h + oz) for sx, ox, sy, oy, sz, oz in tv]
    return verts, faces, slots


class FillOut:
    """Accumulates fill rows of (e, n, z0, h, w, d, ax, ay) + a class byte. ``classes`` is
    [(name, material, shape)] or [(name, material, shape, {"params": ..., "material2": ...})]
    — the shape is any archetype the kit knows; ``uv_to_en`` maps plan metres to the scene's
    east/north; ``axes`` = (ue, un, ve, vn), the plan axes in the EN frame."""

    def __init__(self, classes, uv_to_en, axes):
        self.classes = classes
        self.index = {c[0]: i for i, c in enumerate(classes)}
        self.uv_to_en = uv_to_en
        self.rows, self.cls = array.array("f"), array.array("B")
        self.count = [0] * len(classes)
        ue, un, ve, vn = axes
        self._axis = lambda a, b: (a * ue + b * ve, a * un + b * vn)

    def add(self, cls, u, v, z0, h, w, d, tu=1.0, tv=0.0):
        """A footprint centred at plan (u, v), `w` along the plan direction (tu, tv)."""
        e, n = self.uv_to_en(u, v)
        ax, ay = self._axis(tu, tv)
        self.rows.extend((e, n, z0, h, w, d, ax, ay))
        k = self.index[cls]
        self.cls.append(k)
        self.count[k] += 1

    def write(self, out_dir, seed, source):
        with open(os.path.join(out_dir, "fill.f32"), "wb") as fh:
            self.rows.tofile(fh)
        with open(os.path.join(out_dir, "fill_cls.u8"), "wb") as fh:
            self.cls.tofile(fh)
        return {"rows": "fill.f32", "classes_file": "fill_cls.u8", "stride": 8,
                "fields": ["e", "n", "z0", "h", "w", "d", "ax", "ay"],
                "count": len(self.cls),
                "classes": fill_classes(self.classes, self.count),
                "seed": seed, "source": source, "generated": True}


def compound_parts(rnd, cu, cv, w, d, tu, tv, back=None, p_annex=0.5, p_second=0.2):
    """Break one rectangular footprint into the masses a builder in stone actually puts up
    (a row of boxes "too regular and rectangular"). Returns [(role, cu, cv, w, d,
    tu, tv, h_share)]: the main range always, then with chance ``p_annex`` a lower annex built
    onto its back (toward ``back``, a plan direction; default the footprint's -d side), and
    with chance ``p_second`` a small lean-to at one end. Annexes overlap the main range by half
    a metre so the two read as one building; each turns a few degrees off it or runs across it,
    the way an addition rarely lines up with what it was added to. ``rnd`` is the caller's own
    random.Random, so a scene stays deterministic."""
    out = [("main", cu, cv, w, d, tu, tv, 1.0)]
    pu, pv = -tv, tu                                 # the footprint's +d direction
    if back is not None and back[0] * pu + back[1] * pv > 0:
        bu, bv = pu, pv
    else:
        bu, bv = -pu, -pv
    if rnd.random() < p_annex:
        across = rnd.random() < 0.45                 # an L: the annex runs across the main range
        aw = w * rnd.uniform(0.35, 0.55)
        ad = d * rnd.uniform(0.55, 0.85)
        if across:
            aw, ad = ad, aw
        slide = (w - aw) / 2.0 * rnd.uniform(-0.9, 0.9)
        out_ = d / 2.0 + ad / 2.0 - 0.5
        t = math.radians(rnd.uniform(-4.0, 4.0))
        au, av = tu * math.cos(t) - tv * math.sin(t), tu * math.sin(t) + tv * math.cos(t)
        out.append(("annex", cu + tu * slide + bu * out_, cv + tv * slide + bv * out_, aw, ad,
                    au, av, rnd.uniform(0.62, 0.82)))
    if rnd.random() < p_second:
        sw, sd = w * rnd.uniform(0.18, 0.28), d * rnd.uniform(0.5, 0.75)
        end = rnd.choice((-1, 1)) * (w / 2.0 + sw / 2.0 - 0.4)
        sh = (d - sd) / 2.0 * rnd.uniform(-1.0, 1.0)
        out.append(("lean-to", cu + tu * end + bu * sh, cv + tv * end + bv * sh, sw, sd, tu, tv,
                    rnd.uniform(0.5, 0.65)))
    return out


# ── scatter layers (kit v3) ───────────────────────────────────────────────
# Trees and scrub, reed beds, hulls and yard clutter: thousands of small things that are all
# alike. The fill bakes every building into one mesh per class; a scatter layer instead writes
# one point per thing (where, how big, which way) and site_scene_blender.py instances a single
# prototype onto those points with Geometry Nodes, so a hundred thousand olive trees cost the
# .blend a hundred thousand points, not a hundred thousand meshes. Every scatter item is
# GENERATED and illustrative, like the fill.

SCATTER_LAYERS = ("trees", "reeds", "hulls", "clutter")

# The render half's version. Every scene stamps its spec ``"kit": {"version": KIT_VERSION}``, and
# site_scene_blender.py refuses (exit 3) a spec that names any version but its own KIT_VERSION, so
# the stamp is this one number and never a literal in a scene. site_scene_kit_selftest.py reads
# the render half's KIT_VERSION and fails until this one follows a bump there.
KIT_VERSION = 8

# kind: (layer, prototype shape, material, material2, params, width / height)
SCATTER_KINDS = {
    "spruce": ("trees", "conifer", "bark", "conifer", {"tiers": 4, "crown": 0.1, "taper": 0.2}, 0.34),
    "fir": ("trees", "conifer", "bark", "conifer", {"tiers": 3, "crown": 0.12, "taper": 0.25}, 0.4),
    "white_pine": ("trees", "conifer", "bark", "pine", {"tiers": 2, "crown": 0.4, "taper": 0.3}, 0.5),
    "birch": ("trees", "broadleaf", "birch_bark", "birch_leaf", {"crown": 0.2, "trunk": 0.1}, 0.35),
    "oak": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.2}, 0.85),
    "ash_tree": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.42, "trunk": 0.11}, 0.6),
    "olive": ("trees", "broadleaf", "bark", "olive_leaf", {"crown": 0.3, "flat": True, "trunk": 0.18}, 1.15),
    "fig": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.15}, 1.0),
    "holm_oak": ("trees", "broadleaf", "bark", "holm_leaf", {"crown": 0.12}, 1.1),
    "stone_pine": ("trees", "broadleaf", "bark", "pine", {"crown": 0.62, "flat": True, "trunk": 0.08}, 0.95),
    "palm": ("trees", "palm", "bark", "frond", {"fronds": 8}, 0.6),
    "acacia": ("trees", "broadleaf", "bark", "olive_leaf", {"crown": 0.55, "flat": True, "trunk": 0.08}, 1.5),
    "scrub": ("trees", "shrub", "scrub", "scrub", {}, 1.4),
    "reeds": ("reeds", "reeds", "reed", "reed", {"blades": 9}, 1.0),
    "hull_moored": ("hulls", "hull", "wet_timber", "deck", {"mast": True, "hull": 0.24}, None),
    "hull_drawn_up": ("hulls", "hull", "wet_timber", "deck", {}, None),
    "skin_boat": ("hulls", "hull", "hide", "hide", {"sheer": 0.28, "open": True}, None),
    "rack": ("clutter", "rack", "timber", "hide", {}, None),
    "stone_stack": ("clutter", "stone_stack", "living_rock", "living_rock", {}, None),
    "fire_pit": ("clutter", "fire_pit", "living_rock", "ash", {}, None),
    # the kinds a Yucatán harbour, Giza and a reef island need, each on a prototype above (so the
    # Blender half is unchanged). Appended, so every earlier kind keeps its byte.
    "palmetto": ("trees", "palm", "bark", "frond", {"fronds": 9}, 1.1),       # a squat fan
    "papaya": ("trees", "palm", "bark", "broadleaf", {"fronds": 7}, 0.55),
    "guava": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.3, "trunk": 0.12}, 0.9),
    "tamarisk": ("trees", "broadleaf", "bark", "olive_leaf", {"crown": 0.12, "trunk": 0.1}, 0.85),
    "date_palm": ("trees", "palm", "bark", "frond", {"fronds": 9}, 0.42),
    "doum_palm": ("trees", "palm", "bark", "frond", {"fronds": 7}, 0.55),
    "shade_tree": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.45, "trunk": 0.08}, 0.7),
    "coconut": ("trees", "palm", "bark", "frond", {"fronds": 9}, 0.38),
    "banana": ("trees", "palm", "bark", "birch_leaf", {"fronds": 6}, 0.9),
    "reed_boat": ("hulls", "hull", "reed", "reed", {"sheer": 0.35, "open": True}, None),
    "hull_afloat": ("hulls", "hull", "wet_timber", "deck", {"sheer": 0.12}, None),   # unmasted: a barge
    "wreck": ("hulls", "hull", "wet_timber", "wet_timber", {"open": True, "sheer": 0.1}, None),
    # the Yucatán's mangrove, a squat wide broadleaf on the existing prototype
    "mangrove": ("trees", "broadleaf", "bark", "holm_leaf", {"crown": 0.08, "trunk": 0.16}, 1.3),
    # boulders on rock an erosion run exposed, and on the talus below it
    "boulder": ("clutter", "boulder", "living_rock", "living_rock", {}, None),
    # the ecosystem layer's alder-willow carr, on the broadleaf prototype
    "alder": ("trees", "broadleaf", "bark", "broadleaf", {"crown": 0.25, "trunk": 0.1}, 0.5),
    "willow": ("trees", "broadleaf", "bark", "olive_leaf", {"crown": 0.15, "trunk": 0.12}, 0.9),
    # a lived-in street and its workshops (kit v8), placed by ScatterOut.prop at PROP_SIZES
    "anvil": ("clutter", "anvil", "log", "slag", {}, None),
    "bellows": ("clutter", "bellows", "timber", "hide", {}, None),
    "quench_trough": ("clutter", "trough", "wet_timber", "water", {}, None),
    "barrel": ("clutter", "barrel", "timber", "slag", {}, None),
    "basket": ("clutter", "basket", "reed", "chaff", {}, None),
    "pot": ("clutter", "pot", "clay", "charcoal", {}, None),
    "bench": ("clutter", "bench", "timber", "timber", {}, None),
    "hanging_cloth": ("clutter", "hanging_cloth", "timber", "linen", {}, None),
    "charcoal_heap": ("clutter", "heap", "charcoal", "charcoal", {"lumps": 110, "size": 0.6}, None),
    "ore_heap": ("clutter", "heap", "iron_red", "iron_red", {"lumps": 70, "seed": 2}, None),
    "slag_heap": ("clutter", "heap", "slag", "slag", {"lumps": 55, "size": 1.3, "seed": 3}, None),
    "street_cart": ("clutter", "cart", "timber", "chaff", {}, None),
    "street_fence": ("clutter", "fence_run", "timber", "timber", {"posts": 2}, None),
    "woodpile": ("clutter", "log_pile", "log", "log", {}, None),
}
# What ScatterOut.prop draws each at: (w, d, h) in metres, the least and the most. GENERATED, from
# what each has to do: an anvil's face at the knuckles of a standing smith, a bench at knee height.
PROP_SIZES = {
    "anvil": ((0.55, 0.32, 0.72), (0.75, 0.42, 0.85)), "bellows": ((1.4, 0.7, 0.9), (1.9, 0.95, 1.15)),
    "quench_trough": ((1.0, 0.45, 0.5), (1.6, 0.6, 0.65)), "barrel": ((0.55, 0.55, 0.75), (0.7, 0.7, 0.95)),
    "basket": ((0.35, 0.35, 0.3), (0.6, 0.6, 0.5)), "pot": ((0.22, 0.22, 0.28), (0.5, 0.5, 0.65)),
    "bench": ((1.2, 0.3, 0.42), (2.0, 0.38, 0.48)), "hanging_cloth": ((2.6, 0.25, 1.8), (4.2, 0.3, 2.1)),
    "charcoal_heap": ((1.0, 0.9, 0.35), (2.2, 1.9, 0.8)), "ore_heap": ((0.8, 0.7, 0.3), (1.8, 1.5, 0.65)),
    "slag_heap": ((0.9, 0.8, 0.25), (2.4, 2.0, 0.7)), "street_cart": ((2.0, 1.1, 1.2), (2.6, 1.35, 1.5)),
    "street_fence": ((1.8, 0.1, 0.9), (2.4, 0.12, 1.15)), "woodpile": ((1.2, 0.7, 0.6), (2.2, 1.1, 1.0)),
}
AFLOAT_KINDS = ("hull_moored", "hull_afloat")    # what check_scatter holds to water

# The climate bands a place's trees are drawn from, each with what it rests on. A band
# names two groups: "wild" (what stands on unworked ground) and "worked" (what people plant:
# orchard, grove, a cut-over tract coming back). Each entry is (kind, weight, height range m).
BANDS = {
    "boreal": {
        "source": "boreal forest to the water's edge: spruce, fir and white pine; birch and fireweed on "
                  "cut-over ground (a Gulf of Maine coast)",
        "wild": [("spruce", 0.5, (14, 22)), ("fir", 0.3, (12, 20)), ("white_pine", 0.2, (18, 26))],
        "worked": [("birch", 0.7, (4, 9)), ("spruce", 0.3, (2, 5))]},
    "temperate": {
        "source": "temperate broadleaf woodland: oak and ash, coppiced where it is worked",
        "wild": [("oak", 0.55, (12, 20)), ("ash_tree", 0.3, (14, 22)), ("birch", 0.15, (10, 16))],
        "worked": [("oak", 0.6, (5, 9)), ("ash_tree", 0.4, (5, 9))]},
    "oceanic": {
        "source": "a mild, wet oceanic island: oak and ash wild; olives and figs on the south-facing "
                  "slopes",
        "wild": [("oak", 0.55, (10, 18)), ("ash_tree", 0.3, (12, 20)), ("scrub", 0.15, (1.5, 3))],
        "worked": [("olive", 0.7, (5, 8)), ("fig", 0.3, (4, 7))]},
    "mediterranean": {
        "source": "Mediterranean (mild winter, warm dry summer): holm oak, stone pine and maquis scrub "
                  "wild; olive and fig worked",
        "wild": [("holm_oak", 0.4, (7, 12)), ("stone_pine", 0.25, (10, 16)), ("scrub", 0.35, (1.5, 3))],
        "worked": [("olive", 0.7, (5, 8)), ("fig", 0.3, (4, 7))]},
    "tropical": {
        "source": "generic lowland tropics: palm, fig and scrub stand in for a species list",
        "wild": [("palm", 0.45, (10, 18)), ("fig", 0.3, (10, 18)), ("scrub", 0.25, (1.5, 3))],
        "worked": [("palm", 0.6, (8, 14)), ("fig", 0.4, (5, 8))]},
    "savanna": {
        "source": "open savanna over grassland: wild fig, date palm and scrub",
        "wild": [("fig", 0.5, (6, 11)), ("palm", 0.2, (10, 16)), ("scrub", 0.3, (1.5, 3))],
        "worked": [("palm", 1.0, (10, 16))]},
    # added on a check of each place's region notes
    "cape_scrub": {
        "source": "a dry Caribbean cape: low thorn scrub and palmetto, papaya and guava as garden "
                  "edging; acacia stands in for the thorn",
        "wild": [("scrub", 0.6, (1, 3)), ("palmetto", 0.3, (2, 5)), ("acacia", 0.1, (3, 6))],
        "worked": [("papaya", 0.5, (3, 6)), ("guava", 0.5, (3, 6))]},
    "nile": {
        "source": "the Nile bank: acacia, tamarisk coming up through the reeds, date and doum palm; "
                  "scrub on the desert margin",
        "wild": [("acacia", 0.35, (5, 10)), ("tamarisk", 0.3, (3, 7)), ("date_palm", 0.12, (10, 18)),
                 ("doum_palm", 0.08, (8, 15)), ("scrub", 0.15, (1, 2.5))],
        "worked": [("date_palm", 0.85, (10, 16)), ("acacia", 0.15, (5, 9))],
        "margin": [("scrub", 0.7, (1, 2.5)), ("acacia", 0.3, (3, 7))]},   # the desert's edge
    "sunda": {
        "source": "Sundaland lowland: big shade trees, fig and palm wild; coconut, palm and banana "
                  "worked",
        "wild": [("shade_tree", 0.35, (20, 35)), ("fig", 0.3, (12, 25)), ("palm", 0.35, (12, 22))],
        "worked": [("coconut", 0.5, (15, 25)), ("palm", 0.3, (8, 15)), ("banana", 0.2, (3, 6))]},
    "yucatan_karst": {
        "source": "Yucatan karst: tropical dry forest and low scrub over thin soil on white rock, a "
                  "gallery of taller trees where the water runs near the surface, mangrove on the shore",
        "wild": [("scrub", 0.55, (1.2, 3)), ("acacia", 0.3, (3, 7)), ("palmetto", 0.15, (2, 4.5))],
        "worked": [("papaya", 0.5, (3, 6)), ("guava", 0.5, (3, 6))],
        "gallery": [("shade_tree", 0.55, (12, 18)), ("fig", 0.45, (11, 16))],
        "mangrove": [("mangrove", 1.0, (3, 7))]},
}

# The materials named above (bark, conifer, pine, olive_leaf, reed, ash, deck …) are in the shared
# palette at the top of site_scene_blender.py; a place overrides any of them through ``palette``.


def scatter_layers(arg, default=SCATTER_LAYERS):
    """The layers a run switches on, from a ``--scatter`` value: "all", "none" or a comma list.
    None (no flag) gives the place's own default."""
    if arg is None:
        return tuple(default)
    a = arg.strip().lower()
    if a == "all":
        return SCATTER_LAYERS
    if a in ("none", ""):
        return ()
    got = tuple(x.strip() for x in a.split(",") if x.strip())
    bad = sorted(set(got) - set(SCATTER_LAYERS))
    if bad:
        raise ValueError("unknown scatter layer(s) %s (known: %s)" % (bad, ", ".join(SCATTER_LAYERS)))
    return got


def add_scatter_arg(ap, default):
    """The ``--scatter`` switch every scene's command line carries."""
    ap.add_argument("--scatter", default=None,
                    help="scatter layers to build: all, none or a comma list of %s (default: %s)"
                         % ("/".join(SCATTER_LAYERS), ",".join(default) or "none"))


class ScatterOut:
    """Accumulates scatter items as rows of (e, n, z, w, d, h, yaw, roll) + a kind byte.
    ``layers`` are the ones switched on: an item on a layer that is off is not written, and
    ``on(layer)`` lets a scene skip the work of placing it. ``band`` names the place's
    climate band in BANDS, which ``tree`` draws from."""

    def __init__(self, uv_to_en, axes, layers=SCATTER_LAYERS, band=None):
        self.layers = tuple(layers)
        self.band = band
        self.kinds = list(SCATTER_KINDS)
        self.index = {k: i for i, k in enumerate(self.kinds)}
        self.uv_to_en = uv_to_en
        self.rows, self.kind = array.array("f"), array.array("B")
        self.count = [0] * len(self.kinds)
        ue, un, ve, vn = axes
        self._axis = lambda a, b: (a * ue + b * ve, a * un + b * vn)
        self.meshes = {}                     # kinds drawn from a pinned mesh: name -> (layer, library entry, size)

    def layer_of(self, kind):
        return self.meshes[kind][0] if kind in self.meshes else SCATTER_KINDS[kind][0]

    def mesh_kind(self, name, asset, out_dir, layer="clutter", root=None):
        """Add a kind drawn from a premade mesh (.glb or .obj), through the licence gate of meshes.py.

        ``asset`` is ``{"path", "licence"}``, the path as that module has it: relative to the caller's
        project, with its ``.md`` sidecar beside it. A licence that does not allow a commercial
        release, a sidecar that disagrees, or bytes that are not the pinned ones raise MeshError and
        stop the build. The mesh is copied into the job, and its sha256, licence and credit go on
        the kind. Place it with ``place``. Returns its size in metres, (w, d, h)."""
        import meshes
        if name in self.index:
            raise ValueError("there is already a scatter kind %r" % name)
        if layer not in SCATTER_LAYERS:
            raise ValueError("no scatter layer %r (known: %s)" % (layer, ", ".join(SCATTER_LAYERS)))
        bad = meshes.licence_problems(asset, root)
        if bad:
            raise meshes.MeshError("; ".join(bad))
        src, sha = meshes.fetch(asset["path"], root)
        side = meshes.sidecar(asset["path"], root)
        stem, ext = os.path.splitext(os.path.basename(asset["path"]))
        rel = "meshes/%s-%s.glb" % (re.sub(r"[^A-Za-z0-9_-]+", "_", stem), sha[:12])
        os.makedirs(os.path.join(out_dir, "meshes"), exist_ok=True)
        if ext.lower() == ".glb":
            shutil.copyfile(src, os.path.join(out_dir, rel))
        elif ext.lower() == ".obj":
            write_glb(os.path.join(out_dir, rel), *meshes.read_obj(src))
        else:
            raise meshes.MeshError("%s: a scatter kind takes a .glb or an .obj" % asset["path"])
        size = glb_size(os.path.join(out_dir, rel))
        entry = {"preset": "mesh_" + name, "files": [rel], "paint": "own", "id": asset["path"], "sha256": sha,
                 "licence": asset["licence"], "credit": side.get("attribution"), "page": side.get("source_url") or side.get("url"),
                 "source": "a premade mesh, pinned by sha256 and admitted by meshes.py"}
        self.meshes[name] = (layer, {k: v for k, v in entry.items() if v}, size)
        self.index[name] = len(self.kinds)
        self.kinds.append(name)
        self.count.append(0)
        if len(self.kinds) > 256:
            raise ValueError("a job holds 256 scatter kinds at most")
        return size

    def place(self, kind, u, v, z, tu=1.0, tv=0.0, height=None):
        """Stand a mesh kind at its own size, or at ``height`` metres tall in its own proportions."""
        w, d, h = self.meshes[kind][2]
        k = (height / h) if height else 1.0
        return self.add(kind, u, v, z, w * k, d * k, h * k, tu, tv)

    def prop(self, kind, u, v, z, rnd, tu=1.0, tv=0.0, sink=0.02):
        """Stand a street or workshop prop at a size drawn from PROP_SIZES."""
        lo, hi = PROP_SIZES[kind]
        t = rnd.random()
        w, d, h = (a + (b - a) * min(1.0, max(0.0, t + rnd.uniform(-0.15, 0.15))) for a, b in zip(lo, hi))
        return self.add(kind, u, v, z - sink, w, d, h + sink, tu, tv)

    def on(self, layer):
        return layer in self.layers

    def add(self, kind, u, v, z, w, d, h, tu=1.0, tv=0.0, roll=0.0):
        """One item standing at plan (u, v) on z, w along the plan direction (tu, tv), d across
        it, h tall; ``roll`` (radians) heels it about its own length (a hull on a beach).
        Returns False when its layer is off."""
        if self.layer_of(kind) not in self.layers:
            return False
        e, n = self.uv_to_en(u, v)
        ax, ay = self._axis(tu, tv)
        self.rows.extend((e, n, z, w, d, h, math.atan2(ay, ax), roll))
        k = self.index[kind]
        self.kind.append(k)
        self.count[k] += 1
        return True

    def pick(self, group, rnd):
        """A (kind, height) drawn from the band's ``group`` ("wild", "worked" or any other group
        the band names), or from ``group`` itself when it is a table [(kind, weight, (h0, h1))]."""
        table = group if isinstance(group, (list, tuple)) else BANDS[self.band][group]
        x = rnd.random() * sum(t[1] for t in table)
        for kind, wgt, (h0, h1) in table:
            x -= wgt
            if x <= 0:
                break
        return kind, rnd.uniform(h0, h1)

    def tree(self, u, v, z, rnd, group="wild", sink=0.3):
        """A tree (or bush) of the place's band at (u, v), its foot ``sink`` m into the ground
        so it stands on a slope. Returns the kind, or None when the trees layer is off."""
        if not self.on("trees"):
            return None
        kind, h = self.pick(group, rnd)
        w = h * SCATTER_KINDS[kind][5] * rnd.uniform(0.85, 1.15)
        a = rnd.random() * 2 * math.pi
        self.add(kind, u, v, z - sink, w, w * rnd.uniform(0.85, 1.0), h + sink, math.cos(a), math.sin(a))
        return kind

    def reeds(self, u, v, z, rnd, sink=0.2, tall=(1.6, 2.6)):
        """A reed clump 2-4 m across and ``tall`` (1.6-2.6 m), its foot on the waterline mud."""
        s = rnd.uniform(2.0, 4.0)
        a = rnd.random() * 2 * math.pi
        return self.add("reeds", u, v, z - sink, s, s * rnd.uniform(0.7, 1.0),
                        rnd.uniform(*tall) + sink, math.cos(a), math.sin(a))

    def hull(self, u, v, rnd, tu, tv, length=(14.0, 24.0), beached_z=None, kind=None, water_z=0.0):
        """A hull along (tu, tv): afloat (on the period's sea at z = 0, or on ``water_z`` — a river's
        surface) or, given ``beached_z``, drawn up on the beach at that height and heeled over a
        little. Afloat it is masted unless ``kind`` is an unmasted one (hull_afloat, reed_boat)."""
        L = rnd.uniform(*length)
        beam = L * rnd.uniform(0.24, 0.3)
        if beached_z is None:
            depth = beam * 0.45
            k = kind or "hull_moored"
            tall = depth / 0.24 if SCATTER_KINDS[k][4].get("mast") else depth
            return self.add(k, u, v, water_z - 0.45 * depth, L, beam,
                            tall * rnd.uniform(0.9, 1.1), tu, tv)
        depth = beam * 0.42
        return self.add(kind or "hull_drawn_up", u, v, beached_z - 0.15, L, beam, depth, tu, tv,
                        roll=rnd.uniform(-0.18, 0.18))

    def yard(self, u, v, w, d, tu, tv, z_fn, rnd, n=(1, 2), kinds=("rack", "stone_stack", "fire_pit"),
             blocked=None):
        """Clutter in a building's yard: ``n`` things in front of a w × d footprint at (u, v) set
        along (tu, tv) — the front is its −d side, as the archetypes have it — each a few metres
        out, standing on ``z_fn(u, v)``. ``blocked(u, v, r)`` vetoes a spot. Returns how many."""
        if not self.on("clutter"):
            return 0
        pu, pv = -tv, tu
        placed = 0
        for _ in range(rnd.randint(*n)):
            kind = kinds[rnd.randrange(len(kinds))]
            off = d / 2 + rnd.uniform(1.5, 4.5)
            along = rnd.uniform(-w / 2, w / 2)
            x, y = u + tu * along - pu * off, v + tv * along - pv * off
            if blocked and blocked(x, y, 1.5):
                continue
            z = z_fn(x, y)
            if kind in PROP_SIZES:
                ok = self.prop(kind, x, y, z, rnd, tu, tv)
            elif kind == "rack":
                L = rnd.uniform(2.5, 4.0)
                ok = self.add("rack", x, y, z - 0.1, L, rnd.uniform(0.8, 1.2), rnd.uniform(1.6, 2.0) + 0.1, tu, tv)
            elif kind == "stone_stack":
                s = rnd.uniform(1.2, 2.4)
                ok = self.add("stone_stack", x, y, z - 0.15, s, s * rnd.uniform(0.7, 1.0),
                              rnd.uniform(0.7, 1.2) + 0.15, tu, tv)
            else:
                s = rnd.uniform(1.4, 2.0)
                ok = self.add("fire_pit", x, y, z - 0.1, s, s, 0.4, tu, tv)
            placed += 1 if ok else 0
        return placed

    def write(self, out_dir, seed, source):
        with open(os.path.join(out_dir, "scatter.f32"), "wb") as fh:
            self.rows.tofile(fh)
        with open(os.path.join(out_dir, "scatter_kind.u8"), "wb") as fh:
            self.kind.tofile(fh)
        kinds = []
        for i, k in enumerate(self.kinds):
            if k in self.meshes:
                kinds.append({"name": k, "layer": self.meshes[k][0], "shape": "box", "material": "timber",
                              "material2": "timber", "params": {}, "count": self.count[i], "library": self.meshes[k][1]})
                continue
            layer, shape, m1, m2, params, _aspect = SCATTER_KINDS[k]
            kinds.append({"name": k, "layer": layer, "shape": shape, "material": m1,
                          "material2": m2, "params": params, "count": self.count[i]})
        proclib_attach(kinds, out_dir)
        return {"rows": "scatter.f32", "kinds_file": "scatter_kind.u8", "stride": 8,
                "fields": ["e", "n", "z", "w", "d", "h", "yaw", "roll"],
                "count": len(self.kind), "kinds": kinds,
                "layers": {L: (L in self.layers) for L in SCATTER_LAYERS},
                "band": self.band, "band_source": BANDS[self.band]["source"] if self.band else None,
                "seed": seed, "source": source, "generated": True}


def write_glb(path, verts, faces):
    """A plain .glb of one mesh from z-up vertices in metres and polygon faces."""
    pos = array.array("f", (c for x, y, z in verts for c in (x, z, -y)))
    idx = array.array("I", (i for f in faces for k in range(1, len(f) - 1) for i in (f[0], f[k], f[k + 1])))
    if sys.byteorder == "big":
        pos.byteswap(), idx.byteswap()
    a, b = pos.tobytes(), idx.tobytes()
    cols = [[v[0] for v in verts], [v[2] for v in verts], [-v[1] for v in verts]]
    low, high = [array.array("f", [m(c) for c in cols]).tolist() for m in (min, max)]
    head = json.dumps({"asset": {"version": "2.0", "generator": "groundup"}, "scene": 0, "scenes": [{"nodes": [0]}],
                       "nodes": [{"mesh": 0}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
                       "buffers": [{"byteLength": len(a) + len(b)}],
                       "bufferViews": [{"buffer": 0, "byteLength": len(a)}, {"buffer": 0, "byteOffset": len(a), "byteLength": len(b)}],
                       "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(verts), "type": "VEC3", "min": low, "max": high},
                                     {"bufferView": 1, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]}).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(a) + len(b)))
        fh.write(struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(a) + len(b), b"BIN\0") + a + b)


def glb_size(path):
    """(w, d, h) in metres of a .glb's default scene, z up, from its accessors' bounds."""
    with open(path, "rb") as fh:
        magic, _, _ = struct.unpack("<4sII", fh.read(12))
        if magic != b"glTF":
            raise ValueError("%s is not a .glb" % path)
        g = json.loads(fh.read(struct.unpack("<I4s", fh.read(8))[0]))
    pts = []

    def local(n):
        if "matrix" in n:
            m = n["matrix"]
            return lambda p: tuple(sum(m[4 * c + r] * p[c] for c in range(3)) + m[12 + r] for r in range(3))
        (x, y, z, w), s, t = n.get("rotation", (0, 0, 0, 1)), n.get("scale", (1, 1, 1)), n.get("translation", (0, 0, 0))
        R = ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)), (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
             (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))
        return lambda p: tuple(sum(R[r][c] * s[c] * p[c] for c in range(3)) + t[r] for r in range(3))

    def walk(i, up):
        n = g["nodes"][i]
        here = local(n)
        both = lambda p: up(here(p))
        if "mesh" in n:
            for pr in g["meshes"][n["mesh"]]["primitives"]:
                a = g["accessors"][pr["attributes"]["POSITION"]]
                pts.extend(both((x, y, z)) for x in (a["min"][0], a["max"][0]) for y in (a["min"][1], a["max"][1]) for z in (a["min"][2], a["max"][2]))
        for c in n.get("children", []):
            walk(c, both)
    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, lambda p: p)
    if not pts:
        raise ValueError("%s holds no mesh" % path)
    x, y, z = (max(p[k] for p in pts) - min(p[k] for p in pts) for k in range(3))
    return x, z, y


PROCLIB_DIR = "proclib"     # where proclib_attach copies a kind's models inside the job folder


def proclib_states_asked(spec=None):
    """($GROUNDUP_PROCLIB_STATE or ``spec``) as (default state or None, {kind: state}).
    ``burnt`` asks every kind; ``oak=stump,spruce=windthrown`` asks per kind; both mix
    (``burnt,oak=stump``). Empty asks nothing, so every scene renders as before."""
    spec = paths.getenv("GROUNDUP_PROCLIB_STATE", "") if spec is None else spec
    default, per = None, {}
    for part in (p.strip() for p in spec.split(",")):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            per[k.strip()] = v.strip()
        else:
            default = part
    return default, per


def look_plugin():
    """The look plugin ``$GROUNDUP_SITE_LOOK`` asks for (site_look.py), or None: with
    none, the scene's library models keep the kit's own materials."""
    import site_look
    return site_look.resolve()


def proclib_attach(kinds, out_dir, library=None, season=None, state=None, bearing=None):
    """Swap archetypes for baked procedural models (proclib.py).

    ``library`` is a library.json path, else $GROUNDUP_PROCLIB; with neither this does nothing, so
    every scene renders as before. For each kind with points that the library's ``kinds``
    table maps to a preset, the preset's variants (``season``, else $GROUNDUP_PROCLIB_SEASON, else
    summer; a preset without seasons, or failing that any season) are copied into
    OUT/proclib/ and named on the kind as ``library``: {"preset", "files"}, paths relative to
    the job folder. site_scene_blender.py instances them instead of the archetype. Returns the
    number of kinds given a library.

    ``state`` (else $GROUNDUP_PROCLIB_STATE, see proclib_states_asked) draws a state's variants
    (``library.json`` ``states[key][state]``: burnt, stump, windthrown...) in place of the living
    preset's; a kind whose preset lacks that state stays living. The kind's ``library`` then
    carries ``state``, each file's ``frame_m`` (the standing source's size; the blender half
    normalises by its height, uniformly, origin at the plant's foot) and, for a felled state
    (``crown_axis`` +x), ``yaw``: radians about z that points the crown at ``bearing`` (else
    $GROUNDUP_PROCLIB_BEARING), degrees clockwise from north in the scene's EN frame. With no
    bearing the scatter's own yaw stands."""
    path = library or paths.getenv("GROUNDUP_PROCLIB")
    if not path:
        return 0
    with open(path, encoding="utf-8") as fh:
        lib = json.load(fh)
    root = os.path.dirname(os.path.abspath(path))
    season = season or paths.getenv("GROUNDUP_PROCLIB_SEASON") or "summer"
    presets, table = lib.get("presets", {}), lib.get("kinds", {})
    dflt, per = proclib_states_asked(state)
    if bearing is None and paths.getenv("GROUNDUP_PROCLIB_BEARING"):
        bearing = float(paths.getenv("GROUNDUP_PROCLIB_BEARING"))
    done = 0
    plugin = look_plugin()
    for kd in kinds:
        preset = table.get(kd["name"])
        if not preset or not kd.get("count"):
            continue
        key = next((k for k in ("%s-%s" % (preset, season), preset) if presets.get(k)), None)
        key = key or next((k for k in sorted(presets) if k.startswith(preset + "-") and presets[k]), None)
        if not key:
            continue
        want = per.get(kd["name"], dflt)
        sv = ((lib.get("states") or {}).get(key) or {}).get(want) if want else None
        files, frames, axes = [], [], set()
        os.makedirs(os.path.join(out_dir, PROCLIB_DIR), exist_ok=True)
        for v in (sv or presets[key]):
            rel = PROCLIB_DIR + "/" + os.path.basename(v["glb"])
            dst = os.path.join(out_dir, rel)
            if not os.path.exists(dst):
                shutil.copyfile(os.path.join(root, v["glb"]), dst)
            files.append(rel)
            frames.append(v.get("frame_m"))
            axes.add(v.get("crown_axis"))
        kd["library"] = {"preset": key, "files": files,
                         "source": lib.get("source", "proclib.py")}
        if not sv and plugin is not None:
            look = plugin.look_for(root, presets[key][0])
            if look:
                import site_look
                kd["library"]["look"] = dict(look, plugin=site_look.plugin_file(plugin))
        if sv:
            kd["library"]["state"] = want
            kd["library"]["frame_m"] = frames
            if axes == {"+x"} and bearing is not None:
                kd["library"]["yaw"] = math.radians(90.0 - float(bearing))
        done += 1
    return done


def hero_attach(kinds, out_dir, library, want, near_m=40.0):
    """Give scatter kinds a hero tree within ``near_m`` of the camera (proclib_hero.py).

    ``want`` is {kind name: hero preset}, naming only what the shot has in frame; ``library`` is
    the folder the heroes were baked into. Every seed baked of the preset is copied into the job,
    with its textures, and named on the kind as ``hero``; past ``near_m`` the kind is drawn as it
    was. Returns how many kinds got one. A preset with no bake is an error, since a shot that asks
    for a hero and quietly renders a stand-in is worse than one that stops."""
    done = 0
    src = os.path.join(library, "hero")
    for kd in kinds:
        preset = want.get(kd["name"])
        if not preset:
            continue
        recs = []
        for f in sorted(os.listdir(src)) if os.path.isdir(src) else []:
            if f.endswith(".json"):
                with open(os.path.join(src, f), encoding="utf-8") as fh:
                    r = json.load(fh)
                if r.get("preset") == preset:
                    recs.append(r)
        if not recs:
            raise ValueError("no hero %r in %s (python3 proclib_hero.py bake %s)" % (preset, src, preset))
        dst = os.path.join(out_dir, PROCLIB_DIR, "hero")
        os.makedirs(os.path.join(dst, "textures"), exist_ok=True)
        rel = PROCLIB_DIR + "/hero/"
        hero = {"preset": preset, "near_m": float(near_m), "source": recs[0]["source"].rsplit(", seed", 1)[0],
                "files": [], "triangles": []}
        for r in recs:
            shutil.copyfile(os.path.join(src, r["glb"]), os.path.join(dst, r["glb"]))
            hero["files"].append({"file": rel + r["glb"], "height_m": r["height_m"], "sha256": r["glb_sha256"]})
            hero["triangles"].append(r["tris"])
        for part in ("bark", "leaf"):
            p = json.loads(json.dumps(recs[0][part]))
            for m in p["maps"].values():
                shutil.copyfile(os.path.join(src, m["file"]), os.path.join(out_dir, rel + m["file"]))
                m["file"] = rel + m["file"]
            hero[part] = p
        kd["hero"] = hero
        done += 1
    missing = sorted(set(want) - {k["name"] for k in kinds})
    if missing:
        raise ValueError("no scatter kind %s to make a hero of" % ", ".join(missing))
    return done


# ── tangled banks ──────────────────────────────────────────────────────────────
def bank_variants(library, key):
    """A bank's baked variants from a library.json's ``banks`` table (proclib.py
    bank bake), or [] when the library has none of that key."""
    with open(library, encoding="utf-8") as fh:
        lib = json.load(fh)
    banks = lib.get("banks") or {}
    return banks.get(key) or next((v for k, v in sorted(banks.items()) if k.startswith(key + "-") and v), [])


def bank_pick(variants, slope, wind_rel, salt=0):
    """The index of the variant nearest a ground ``slope`` (rise over run), then nearest a wind
    blowing ``wind_rel`` degrees counter-clockwise from the downslope direction. Each variant was
    baked with its +x downslope (proclib_bank.py's frame), so this replaces a random draw.
    Several variants baked for the same slope and wind (different layouts) are told apart by
    ``salt``, a number from the bank's position, so neighbours on one slope do not repeat."""
    def cost(i):
        v = variants[i]
        return (abs(v["slope"] - slope), abs((v["wind"] - wind_rel + 180.0) % 360.0 - 180.0))
    best = min(cost(i) for i in range(len(variants)))
    tied = [i for i in range(len(variants)) if cost(i) == best]
    return tied[int(salt) % len(tied)]


class BankOut:
    """Tangled banks placed in a scene: rows of (e, n, z, yaw, scale, variant).

    A bank is a baked mixed patch (canopy, understorey, ground cover, rocks, deadfall, ivy, moss
    and a fauna cluster), at three levels of detail. ``add`` takes where it stands, the ground's
    downslope bearing and slope there and the prevailing wind's, and picks the variant baked
    nearest that slope and that wind relative to the slope, so orientation follows the terrain
    and the wind, not a random yaw. ``write`` copies every level of every variant into
    OUT/proclib/banks/ and returns the spec's ``banks`` block; site_scene_blender.py draws the
    hero level within ``near_m`` of the camera, the mid level to ``mid_m`` and the far shells
    beyond."""

    def __init__(self, uv_to_en, library, key):
        self.uv_to_en, self.library, self.key = uv_to_en, library, key
        self.variants = bank_variants(library, key)
        if not self.variants:
            raise ValueError("no baked bank %r in %s (proclib.py bank bake)" % (key, library))
        self.rows = array.array("f")
        self.used = {}

    def add(self, u, v, z, down_e, down_n, slope, wind_az):
        """A bank at plan (u, v) on ground z. (down_e, down_n): the downslope direction in EN
        (any length; zero on flat ground, then +x points at the wind); ``slope`` rise over run;
        ``wind_az`` where the wind blows to, radians counter-clockwise from east."""
        e, n = self.uv_to_en(u, v)
        if down_e == 0 and down_n == 0:
            yaw = wind_az
        else:
            yaw = math.atan2(down_n, down_e)
        rel = math.degrees(wind_az - yaw) % 360.0
        salt = (int(math.floor(e / 7.0)) * 73856093) ^ (int(math.floor(n / 7.0)) * 19349663)
        vi = bank_pick(self.variants, slope, rel, salt & 0x7FFFFFFF)
        self.used[vi] = self.used.get(vi, 0) + 1
        self.rows.extend((e, n, z, yaw, 1.0, float(vi)))
        return vi

    @property
    def count(self):
        return len(self.rows) // 6

    def write(self, out_dir):
        root = os.path.dirname(os.path.abspath(self.library))
        os.makedirs(os.path.join(out_dir, PROCLIB_DIR, "banks"), exist_ok=True)
        vs = []
        for v in self.variants:
            lods = {}
            for lod in ("hero", "mid", "far"):
                rel = PROCLIB_DIR + "/banks/" + os.path.basename(v["lods"][lod]["glb"])
                dst = os.path.join(out_dir, rel)
                if not os.path.exists(dst):
                    shutil.copyfile(os.path.join(root, v["lods"][lod]["glb"]), dst)
                lods[lod] = rel
            vs.append({"name": v["name"], "slope": v["slope"], "wind": v["wind"], "files": lods,
                       "tris": {k: v["lods"][k]["tris"] for k in v["lods"]}})
        with open(os.path.join(out_dir, "banks.f32"), "wb") as fh:
            self.rows.tofile(fh)
        first = self.variants[0]
        return {"rows": "banks.f32", "stride": 6, "fields": ["e", "n", "z", "yaw", "scale", "variant"],
                "count": self.count, "key": self.key, "variants": vs,
                "used": {str(k): c for k, c in sorted(self.used.items())},
                "near_m": first["near_m"], "mid_m": first["mid_m"], "radius_m": first["radius_m"],
                "source": "proclib.py bank", "generated": True}


def scatter_rows(spec, out_dir):
    """The written scatter as [(kind name, layer, e, n, z, w, d, h, yaw, roll)], for a check."""
    sc = spec.get("scatter") or {}
    if not sc.get("count"):
        return []
    fl, kd = array.array("f"), array.array("B")
    with open(os.path.join(out_dir, sc["rows"]), "rb") as fh:
        fl.frombytes(fh.read())
    with open(os.path.join(out_dir, sc["kinds_file"]), "rb") as fh:
        kd.frombytes(fh.read())
    ks = sc["kinds"]
    return [(ks[k]["name"], ks[k]["layer"]) + tuple(fl[i * 8:i * 8 + 8]) for i, k in enumerate(kd)]


def check_scatter(spec, out_dir, surface, want=SCATTER_LAYERS, wet=None):
    """Problems with a spec's scatter: a layer switched on with nothing on it, a moored hull
    on dry ground, a tree, rack or pit standing in the sea. ``surface(e, n)`` is the scene's
    ground in its EN frame; ``wet(e, n)`` (default: surface < 0) says what is sea."""
    bad = []
    sc = spec.get("scatter")
    if not sc:
        return ["no scatter in the spec"] if want else []
    wet = wet or (lambda e, n: surface(e, n) < 0.0)
    rows = scatter_rows(spec, out_dir)
    per = {}
    for r in rows:
        per[r[1]] = per.get(r[1], 0) + 1
    for L in want:
        if not sc["layers"].get(L):
            bad.append("scatter layer %s is switched off" % L)
        elif not per.get(L):
            bad.append("scatter layer %s is on but empty" % L)
    for r in rows:
        name, layer, e, n = r[0], r[1], r[2], r[3]
        if name in AFLOAT_KINDS and surface(e, n) > -1.0:
            bad.append("a moored hull sits on %.1f m ground at (%.0f, %.0f)" % (surface(e, n), e, n))
            break
    for r in rows:
        name, layer, e, n = r[0], r[1], r[2], r[3]
        if layer in ("trees", "clutter") and wet(e, n):
            bad.append("a %s stands in the sea at (%.0f, %.0f)" % (name, e, n))
            break
    return bad


# ── the economy manifest and its layers (kit v5) ───────────────────────
# A place writes down what it makes, brings in, stores and moves as
# a short manifest, one line per trade and kit, each citing canon or marked illustrative; the
# kit expands it into what that economy leaves on the ground. The layers run in order, and each
# feeds the next: ground use (painted onto the terrain), networks (least-cost tracks over the
# real ground), production kits and port furniture (work yards placed in their zones and joined
# to the network), life (people, beasts and smoke where the work is) and wear (scaffolding,
# collapsed sheds, abandoned gear, a crisis state's camps). Distance discipline rides on every
# instanced kind as ``show_m``: the render half drops an instance farther than that from the
# camera. A scene with no manifest never calls any of this and builds byte for byte as before.
#
# The kit knows shapes, not canon. Whether a place may have pens, carts or a kiln is the
# manifest's citation and the gate's business (check_scene_economy.py); the kit
# only records what each line drew (``animals``, ``wheels``, ``fire``, the role) so the gate can
# judge it. By design, illustrative lines may
# stand anywhere the climate and the site's own animal table allow, so an illustrative line need
# not repeat a cited trade.

ECONOMY_LAYERS = ("ground", "network", "production", "port", "life", "wear")

# The ground-use zones, painted as vertex colour onto the terrain the scene already has (no new
# meshes). pattern: plain, plots (a tone per plot), strips (tones in bands across ``axis``,
# ``strip_m`` wide) or bands (a tone per ``band_m`` of height: terraces, paddy). ``mix`` is how
# much of the zone's colour goes over the land colouring.
GROUND_USE = {
    # stubble and ripe barley: lighter and warmer than the steppe grass round it, or the strips
    # vanish into it from any height (no scene drew fields before)
    "field_strips": {"tones": ["#b8a464", "#a39a5c", "#c4b070", "#968e50"], "pattern": "strips",
                     "strip_m": 14.0, "mix": 0.85},
    "terraced_fields": {"tones": ["#86874e", "#9d965f", "#767c46"], "pattern": "bands",
                        "band_m": 2.5, "mix": 0.75},
    "paddy": {"tones": ["#6f8a6a", "#5c7a66", "#7d9670"], "pattern": "bands", "band_m": 1.5,
              "mix": 0.8},
    "pasture": {"tones": ["#7c8650", "#748049"], "pattern": "plots", "plot_m": 90.0, "mix": 0.6},
    "fallow": {"tones": ["#9a8c62", "#8d8359"], "pattern": "plots", "plot_m": 60.0, "mix": 0.6},
    "garden_plots": {"tones": ["#5f7034", "#6c7a3c", "#57652f", "#7a7a44"], "pattern": "plots",
                     "plot_m": 12.0, "mix": 0.8},
    "salt_pan": {"tones": ["#ddd8cc", "#cfc9bb"], "pattern": "plots", "plot_m": 8.0, "mix": 0.9},
    # cut-over ground: bare duff, bleached slash, dark wet hollows and patches of green coming
    # back, in plots small enough to mottle at eye height (two close tones
    # in 40 m plots read as one flat tan wash)
    "cut_over": {"tones": ["#7a6e4c", "#8e7f58", "#5f573f", "#6f7446", "#99896a"], "pattern": "plots",
                 "plot_m": 8.0, "mix": 0.7},
    "yard": {"tones": ["#a89a7c"], "pattern": "plain", "mix": 0.7},
    "midden_ground": {"tones": ["#5e5240"], "pattern": "plain", "mix": 0.7},
    "threshing_ground": {"tones": ["#c4b38a"], "pattern": "plain", "mix": 0.8},
    "clay_ground": {"tones": ["#a07356"], "pattern": "plain", "mix": 0.75},
    # mown hay meadow, swathes across it; ground trodden bare by a wintering herd
    "meadow": {"tones": ["#8fa052", "#7f9248", "#9cab5c"], "pattern": "strips", "strip_m": 12.0,
               "mix": 0.8},
    "trampled": {"tones": ["#7d6e50", "#86775a"], "pattern": "plots", "plot_m": 25.0, "mix": 0.7},
}

# The networks' ways of moving goods. width (m), the steepest grade it climbs, and for foot
# traffic the steepest it takes as steps (drawn in ``stair_material``). ``ruts`` draws a wheel
# track's two ruts. A channel or drain is water in a cut, and so all but level.
NETWORK_MODES = {
    "foot": {"width": 1.4, "max_grade": 0.3, "stair_grade": 0.85, "material": "track",
             "stair_material": "paving"},
    "sled": {"width": 2.2, "max_grade": 0.18, "material": "track"},
    "wheel": {"width": 3.0, "max_grade": 0.1, "material": "track", "ruts": True},
    "channel": {"width": 1.0, "max_grade": 0.02, "material": "water", "verge": "verge"},
    "drain": {"width": 0.6, "max_grade": 0.05, "material": "water", "verge": None},
}

# kind: (layer, prototype shape, material, material2, params, show_m — the farthest it still
# reads). Every prototype here is shares only (the selftest holds it), so one built at 1 x 1 x 1
# scales to every instance.
ECONOMY_KINDS = {
    "fence": ("production", "fence_run", "timber", "timber", {"posts": 2}, 400),
    "rack": ("production", "rack", "timber", "hide", {}, 350),
    "net_rack": ("production", "rack", "timber", "net", {}, 350),
    # the work yards' buildings are ``house``: low walls, a roof you can see the depth of, and
    # eaves run out past the walls (a flush roof on a box read as a block)
    "granary": ("production", "house", "farm", "thatch",
                {"eave": 0.45, "over": 0.14, "gable_over": 0.06, "thick": 0.1}, 4000),
    "smokehouse": ("production", "house", "timber", "shingle",
                   {"roof": "lean", "eave": 0.55, "over": 0.12, "gable_over": 0.05, "thick": 0.08}, 2500),
    "byre": ("production", "house", "farm", "thatch",
             {"eave": 0.4, "over": 0.16, "gable_over": 0.06, "thick": 0.1}, 4000),
    "shed": ("production", "house", "timber", "thatch",
             {"roof": "lean", "eave": 0.55, "over": 0.14, "gable_over": 0.05, "thick": 0.1}, 2500),
    "log_pile": ("production", "log_pile", "log", "log", {}, 600),
    "teepee": ("production", "pyramid", "log", "log", {}, 700),
    "stump": ("production", "post", "bark", "bark", {}, 600),
    # a felled tract's leavings: brash heaped where the trees were limbed, and fireweed, the
    # first thing back on burnt or cut ground, rust-red by September
    "slash": ("production", "mound", "slash", "slash", {"seg": 7}, 600),
    "fireweed": ("production", "shrub", "scrub", "fireweed", {"seg": 6}, 450),
    "spoil": ("production", "mound", "spoil", "spoil", {}, 5000),
    "slag": ("production", "mound", "slag", "slag", {}, 4000),
    "charcoal_clamp": ("production", "mound", "charcoal", "charcoal", {}, 4000),
    "midden": ("production", "mound", "midden", "midden", {}, 2000),
    "waster": ("production", "mound", "waster", "waster", {}, 1500),
    "kiln": ("production", "kiln", "clay", "clay", {}, 3000),
    "furnace": ("production", "kiln", "furnace", "furnace", {"seg": 14}, 4000),
    "quarry_face": ("production", "stepped", "living_rock", "spoil",
                    {"steps": 3, "inset": 0.25, "front_only": True}, 6000),
    "stone_stack": ("production", "stone_stack", "living_rock", "living_rock", {}, 800),
    "floor": ("production", "fire_pit", "paving", "chaff", {"ring": 0.06, "seg": 16}, 2000),
    "vat": ("production", "fire_pit", "clay", "dye", {"ring": 0.2}, 600),
    "tan_pit": ("production", "fire_pit", "clay", "tan_liquor", {"ring": 0.15}, 600),
    "pond": ("production", "fire_pit", "clay", "water", {"ring": 0.08, "seg": 14}, 1500),
    "weir_panel": ("production", "fence_run", "wet_timber", "wet_timber", {"posts": 3}, 1200),
    "rope_post": ("production", "post", "timber", "timber", {}, 400),
    "bollard": ("port", "post", "wet_timber", "wet_timber", {}, 500),
    "sheerlegs": ("port", "sheerlegs", "timber", "timber", {}, 2000),
    "slipway": ("port", "slipway", "wet_timber", "timber", {"low": 0.1}, 3000),
    "bale": ("port", "cargo_stack", "hide", "hide", {"kind": "bale"}, 700),
    "jars": ("port", "cargo_stack", "clay", "clay", {"kind": "jar"}, 600),
    "ingots": ("port", "cargo_stack", "bronze", "bronze", {"kind": "ingot"}, 500),
    "baskets": ("port", "cargo_stack", "reed", "reed", {"kind": "basket"}, 600),
    "hull_loading": ("port", "hull", "wet_timber", "deck", {"mast": True, "hull": 0.24}, 8000),
    "hull_careened": ("port", "hull", "wet_timber", "deck", {}, 5000),
    "hull_on_slip": ("port", "hull", "timber", "timber", {"open": True, "sheer": 0.15}, 5000),
    "hull_laid_up": ("port", "hull", "wet_timber", "canopy", {}, 5000),
    "booth": ("port", "house", "timber", "canopy",
              {"roof": "lean", "eave": 0.7, "over": 0.2, "gable_over": 0.08, "thick": 0.06}, 1500),
    "figure": ("life", "figure", "cloth", "skin", {}, 700),
    "beast": ("life", "beast", "hide", "hide", {}, 900),
    "pack_beast": ("life", "beast", "hide", "bale_cloth", {"pack": True}, 900),
    "cart": ("life", "cart", "timber", "hide", {}, 900),
    "sledge": ("life", "sledge", "timber", "hide", {}, 500),
    "smoke": ("life", "smoke", "smoke", "smoke", {}, 15000),
    "washing": ("life", "rack", "timber", "linen", {}, 400),
    "hearth": ("life", "fire_pit", "living_rock", "ash", {}, 400),
    "scaffold": ("wear", "scaffold", "scaffold", "timber", {"levels": 3}, 2000),
    "collapsed_shed": ("wear", "house", "ruin", "thatch",
                       {"roof": "lean", "eave": 0.5, "over": 0.1, "thick": 0.1}, 1500),
    "dropped_sledge": ("wear", "sledge", "wet_timber", "hide", {}, 400),
    "spilled_cargo": ("wear", "cargo_stack", "hide", "hide", {"kind": "bale"}, 400),
    # a travelling camp's shelter: hide slung slack over a pole frame, never a taut ridge
    # tent
    "tent": ("wear", "hide_shelter", "timber", "hide",
             {"seed": 5, "bays": 2, "sag": 0.07, "pole_share": 0.03}, 2500),
    # herding country (a Black Sea upland vale): a hay-rick, a stack of dung cakes
    "rick": ("production", "mound", "hay", "hay", {}, 2500),
    "dung_stack": ("production", "cargo_stack", "dung", "dung", {"kind": "bale"}, 500),
}


def _m(kind, at="cluster", n=(1, 1), w=(1.0, 1.0), d=None, h=(1.0, 1.0), r=6.0, roll=None,
       z=0.0, off=0.0):
    """One member of a work yard: ``n`` of ``kind`` at ``at`` (centre, cluster within ``r`` of
    the yard's centre, row along its heading, beside it ``r`` out, pen round a square ``r`` on a
    side, or along the site's line). ``w``, ``h`` are ranges in metres; ``d`` a range, a share
    of w (a float) or None (square). ``roll`` heels it (a collapsed shed); ``z`` lifts it;
    ``off`` moves its anchor that many metres to the yard's side (a pen beside its byre)."""
    return {"kind": kind, "at": at, "n": n, "w": w, "d": d, "h": h, "r": r, "roll": roll, "z": z,
            "off": off}


# The kits a manifest line names. layer and role (producer, store, network, other); ``ground``
# a GROUND_USE zone painted over the line's site; ``members`` the yard's parts; ``hands`` the
# people at work in it; ``fire`` (w, h, base) the smoke over it; ``r`` the yard's radius, which
# keeps yards apart; ``spread`` (per hectare, member) pairs scattered over the whole of a zone
# site, between its yards and off its tracks (a felled stand's stumps); ``wet`` places it
# afloat; ``along`` places it on the economy's tracks;
# ``animals``/``wheels`` flag what the gate must hold to canon. A kit with neither members nor
# ground (a network kit) names its ``mode``.
_FIG = _m("figure", "cluster", (0, 0), (0.45, 0.55), 0.8, (1.55, 1.8), r=5.0)
ECONOMY_KITS = {
    # ground use
    "field_strips": {"layer": "ground", "role": "producer", "ground": "field_strips"},
    "terraced_fields": {"layer": "ground", "role": "producer", "ground": "terraced_fields"},
    "paddy": {"layer": "ground", "role": "producer", "ground": "paddy"},
    "pasture": {"layer": "ground", "role": "producer", "ground": "pasture"},
    "fallow": {"layer": "ground", "role": "other", "ground": "fallow"},
    "garden_plots": {"layer": "ground", "role": "producer", "ground": "garden_plots"},
    "salt_pan": {"layer": "ground", "role": "producer", "ground": "salt_pan"},
    "cut_over": {"layer": "ground", "role": "other", "ground": "cut_over"},
    "work_yard": {"layer": "ground", "role": "other", "ground": "yard"},
    # networks
    "track": {"layer": "network", "role": "network", "mode": "foot"},
    "sled_track": {"layer": "network", "role": "network", "mode": "sled"},
    "cart_track": {"layer": "network", "role": "network", "mode": "wheel", "wheels": True},
    "irrigation_channel": {"layer": "network", "role": "network", "mode": "channel"},
    "drain": {"layer": "network", "role": "network", "mode": "drain"},
    # food
    "drying_racks": {"layer": "production", "role": "producer", "r": 9.0, "hands": (0, 2),
                     "members": [_m("rack", "row", (3, 6), (2.6, 3.8), (0.8, 1.2), (1.7, 2.1))]},
    "net_frames": {"layer": "production", "role": "producer", "r": 8.0, "hands": (0, 1),
                   "members": [_m("net_rack", "row", (2, 4), (3.0, 4.5), (0.6, 0.9), (1.8, 2.2))]},
    "granary": {"layer": "production", "role": "store", "r": 12.0, "hands": (0, 2),
                "members": [_m("granary", "centre", (1, 1), (6.0, 9.0), 0.7, (4.5, 6.0)),
                            _m("bale", "beside", (1, 2), (1.6, 2.4), 0.6, (1.0, 1.4), r=6.0)]},
    "smokehouse": {"layer": "production", "role": "producer", "r": 10.0, "hands": (0, 1),
                   "fire": (3.0, 14.0, 2.5),
                   "members": [_m("smokehouse", "centre", (1, 1), (4.0, 6.0), 0.7, (2.6, 3.4)),
                               _m("log_pile", "beside", (1, 1), (2.5, 3.5), 0.6, (1.0, 1.4), r=5.0)]},
    "weir": {"layer": "production", "role": "producer", "wet": True, "hands": (0, 0),
             "members": [_m("weir_panel", "along", (1, 1), (3.0, 3.0), (0.25, 0.25), (1.2, 1.6), z=-0.6)]},
    "byre": {"layer": "production", "role": "producer", "r": 18.0, "animals": True, "hands": (0, 1),
             "members": [_m("byre", "centre", (1, 1), (10.0, 16.0), 0.45, (3.8, 4.8)),
                         _m("fence", "pen", (1, 1), (3.0, 3.0), (0.15, 0.15), (1.2, 1.4), r=14.0, off=-15.0),
                         _m("beast", "cluster", (2, 5), (1.8, 2.3), 0.45, (1.3, 1.5), r=5.0, off=-15.0)]},
    "pen": {"layer": "production", "role": "producer", "r": 12.0, "animals": True, "hands": (0, 1),
            "members": [_m("fence", "pen", (1, 1), (3.0, 3.0), (0.15, 0.15), (1.2, 1.4), r=12.0),
                        _m("beast", "cluster", (3, 7), (1.0, 2.2), 0.45, (0.8, 1.5), r=4.5)]},
    "paddock": {"layer": "production", "role": "producer", "r": 30.0, "animals": True, "hands": (0, 0),
                "members": [_m("fence", "pen", (1, 1), (3.0, 3.0), (0.15, 0.15), (1.3, 1.5), r=40.0),
                            _m("beast", "cluster", (4, 10), (2.0, 2.4), 0.4, (1.4, 1.7), r=15.0)]},
    "threshing_floor": {"layer": "production", "role": "producer", "r": 10.0, "ground": "threshing_ground",
                        "hands": (1, 3),
                        "members": [_m("floor", "centre", (1, 1), (9.0, 12.0), None, (0.15, 0.25))]},
    "midden": {"layer": "production", "role": "other", "r": 6.0, "ground": "midden_ground",
               "members": [_m("midden", "centre", (1, 1), (4.0, 7.0), (0.7, 1.0), (1.0, 2.0))]},
    # extraction
    "quarry": {"layer": "production", "role": "producer", "r": 25.0, "hands": (2, 5),
               "members": [_m("quarry_face", "centre", (1, 1), (18.0, 30.0), (10.0, 16.0), (3.5, 6.0), z=-1.0),
                           _m("spoil", "beside", (1, 2), (8.0, 14.0), (0.6, 0.9), (2.5, 4.5), r=18.0),
                           _m("stone_stack", "cluster", (2, 5), (1.2, 2.4), (0.7, 1.0), (0.8, 1.3), r=10.0),
                           _m("sledge", "cluster", (0, 1), (2.8, 3.4), 0.45, (0.9, 1.1), r=8.0)]},
    "spoil_heap": {"layer": "production", "role": "other", "r": 10.0,
                   "members": [_m("spoil", "centre", (1, 1), (8.0, 16.0), (0.6, 0.9), (2.5, 5.0))]},
    "clay_pit": {"layer": "production", "role": "producer", "r": 10.0, "ground": "clay_ground",
                 "hands": (1, 2),
                 "members": [_m("spoil", "beside", (1, 1), (4.0, 6.0), (0.7, 0.9), (1.0, 1.8), r=6.0)]},
    "felling_tract": {"layer": "production", "role": "producer", "r": 20.0, "ground": "cut_over",
                      "hands": (1, 3),
                      # the yards are where the gangs are working; a felled stand has stumps
                      # everywhere, so the spread covers the ground between them
                      "spread": [(180.0, _m("stump", "site", (1, 1), (0.35, 0.6), None, (0.3, 0.8))),
                                 (12.0, _m("slash", "site", (1, 1), (2.0, 4.0), (0.5, 0.8), (0.4, 0.8)))],
                      "members": [_m("stump", "cluster", (14, 24), (0.4, 0.7), None, (0.4, 0.9), r=18.0),
                                  _m("slash", "cluster", (3, 6), (2.5, 4.5), (0.5, 0.8), (0.5, 0.9), r=17.0),
                                  _m("fireweed", "cluster", (4, 9), (0.8, 1.6), None, (0.6, 1.1), r=18.0),
                                  _m("log_pile", "cluster", (1, 3), (4.0, 7.0), (0.35, 0.5), (1.0, 1.6), r=10.0),
                                  _m("sledge", "cluster", (0, 1), (2.8, 3.4), 0.45, (0.9, 1.1), r=8.0)]},
    "wood_stack": {"layer": "production", "role": "store", "r": 8.0, "hands": (0, 1),
                   "members": [_m("log_pile", "cluster", (2, 4), (3.0, 5.0), (0.4, 0.55), (1.2, 1.8), r=5.0)]},
    "driftwood_teepees": {"layer": "production", "role": "store", "r": 7.0,
                          "members": [_m("teepee", "cluster", (2, 4), (2.2, 3.2), None, (2.4, 3.4), r=5.0)]},
    "log_rafts": {"layer": "production", "role": "producer", "r": 10.0, "wet": True,
                  "members": [_m("log_pile", "row", (1, 3), (8.0, 14.0), (0.35, 0.5), (0.7, 0.9), z=-0.45)]},
    # craft and industry
    "charcoal_clamp": {"layer": "production", "role": "producer", "r": 10.0, "fire": (4.0, 18.0, 2.0),
                       "hands": (0, 1),
                       "members": [_m("charcoal_clamp", "centre", (1, 1), (5.0, 8.0), (0.85, 1.0), (1.8, 2.6)),
                                   _m("log_pile", "beside", (1, 2), (3.0, 4.5), 0.5, (1.0, 1.5), r=6.0)]},
    "furnace": {"layer": "production", "role": "producer", "r": 14.0, "fire": (4.0, 24.0, 4.0),
                "hands": (1, 3),
                "members": [_m("furnace", "centre", (1, 1), (3.0, 4.5), None, (3.5, 5.0)),
                            _m("slag", "beside", (1, 2), (4.0, 8.0), (0.6, 0.9), (1.2, 2.4), r=8.0),
                            _m("log_pile", "beside", (1, 2), (3.0, 4.5), 0.5, (1.0, 1.5), r=-7.0),
                            _m("shed", "beside", (0, 1), (5.0, 7.0), 0.6, (2.6, 3.2), r=9.0)]},
    "kiln": {"layer": "production", "role": "producer", "r": 10.0, "fire": (3.0, 16.0, 2.5),
             "hands": (0, 2),
             "members": [_m("kiln", "centre", (1, 1), (2.5, 3.5), None, (2.2, 3.0)),
                         _m("waster", "beside", (1, 1), (3.0, 5.0), (0.7, 0.9), (0.8, 1.4), r=5.0),
                         _m("log_pile", "beside", (1, 1), (2.5, 3.5), 0.5, (0.9, 1.3), r=-5.0)]},
    "retting_pond": {"layer": "production", "role": "producer", "r": 9.0, "hands": (0, 1),
                     "members": [_m("pond", "centre", (1, 1), (6.0, 10.0), (0.6, 0.9), (0.3, 0.4))]},
    "dye_vats": {"layer": "production", "role": "producer", "r": 9.0, "hands": (1, 2),
                 "members": [_m("vat", "cluster", (3, 6), (1.2, 1.8), None, (0.5, 0.7), r=4.0),
                             _m("washing", "beside", (1, 2), (2.6, 3.6), 0.3, (1.7, 2.0), r=6.0)]},
    "tanning_pits": {"layer": "production", "role": "producer", "r": 10.0, "hands": (1, 2),
                     "members": [_m("tan_pit", "cluster", (3, 6), (1.5, 2.2), None, (0.4, 0.6), r=4.5),
                                 _m("rack", "beside", (1, 2), (2.6, 3.6), 0.3, (1.7, 2.0), r=6.0)]},
    "rope_walk": {"layer": "production", "role": "producer", "r": 6.0, "hands": (1, 2),
                  "members": [_m("rope_post", "row", (8, 14), (0.25, 0.3), None, (1.0, 1.2))]},
    # ports and logistics
    "bollards": {"layer": "port", "role": "other",
                 "members": [_m("bollard", "along", (1, 1), (0.4, 0.5), None, (0.6, 0.9), r=6.0)]},
    "sheerlegs": {"layer": "port", "role": "other", "r": 8.0, "hands": (0, 2),
                  "members": [_m("sheerlegs", "centre", (1, 1), (4.0, 6.0), (0.4, 0.5), (8.0, 11.0))]},
    "slipway": {"layer": "port", "role": "producer", "r": 18.0, "hands": (2, 4),
                "members": [_m("slipway", "centre", (1, 1), (22.0, 30.0), (6.0, 8.0), (1.0, 1.6)),
                            _m("hull_on_slip", "centre", (1, 1), (14.0, 20.0), 0.27, (3.0, 4.0), z=0.6),
                            _m("scaffold", "centre", (1, 1), (6.0, 8.0), 0.4, (4.0, 5.0), off=4.5),
                            _m("log_pile", "beside", (1, 2), (5.0, 8.0), 0.35, (1.0, 1.5), r=8.0)]},
    "cargo": {"layer": "port", "role": "store", "r": 8.0, "hands": (0, 2),
              "members": [_m("bale", "cluster", (1, 3), (1.6, 2.4), 0.6, (1.0, 1.5), r=4.0),
                          _m("jars", "cluster", (1, 2), (1.6, 2.2), 0.65, (0.8, 1.0), r=4.0),
                          _m("baskets", "cluster", (0, 2), (1.4, 2.0), 0.65, (0.5, 0.7), r=4.0)]},
    "ingot_stack": {"layer": "port", "role": "store", "r": 5.0,
                    "members": [_m("ingots", "cluster", (1, 3), (0.9, 1.3), None, (0.4, 0.6), r=2.5)]},
    "hull_loading": {"layer": "port", "role": "other", "r": 14.0, "wet": True,
                     "members": [_m("hull_loading", "centre", (1, 1), (16.0, 24.0), 0.27, (14.0, 20.0), z=-1.6)]},
    "careened_hull": {"layer": "port", "role": "other", "r": 14.0, "hands": (1, 3),
                      "members": [_m("hull_careened", "centre", (1, 1), (12.0, 20.0), 0.27, (2.6, 3.6),
                                     roll=(0.45, 0.6), z=-0.4)]},
    "laid_up_hulls": {"layer": "port", "role": "other", "r": 14.0,
                      "members": [_m("hull_laid_up", "row", (2, 4), (10.0, 16.0), 0.27, (2.2, 3.0), z=-0.2)]},
    "tally_point": {"layer": "port", "role": "store", "r": 7.0, "hands": (1, 3),
                    "members": [_m("booth", "centre", (1, 1), (3.0, 4.0), 0.7, (2.2, 2.6)),
                                _m("bale", "beside", (1, 2), (1.6, 2.2), 0.6, (1.0, 1.3), r=4.0)]},
    # life and motion
    "figures": {"layer": "life", "role": "other", "r": 3.0,
                "members": [_m("figure", "cluster", (1, 1), (0.45, 0.55), 0.8, (1.55, 1.8), r=0.0)]},
    "porters": {"layer": "life", "role": "other", "along": True,
                "members": [_m("figure", "along", (1, 1), (0.45, 0.55), 0.8, (1.55, 1.8))]},
    "pack_train": {"layer": "life", "role": "other", "along": True, "animals": True,
                   "members": [_m("pack_beast", "along", (1, 1), (1.9, 2.3), 0.45, (1.3, 1.5)),
                               _m("figure", "along", (1, 1), (0.45, 0.55), 0.8, (1.55, 1.8), r=2.0)]},
    "carts": {"layer": "life", "role": "other", "along": True, "animals": True, "wheels": True,
              "mode": "wheel",
              "members": [_m("cart", "along", (1, 1), (3.0, 3.6), 0.5, (1.8, 2.2)),
                          _m("beast", "along", (1, 1), (2.0, 2.4), 0.42, (1.4, 1.6), r=3.6),
                          _m("figure", "along", (1, 1), (0.45, 0.55), 0.8, (1.55, 1.8), r=5.2)]},
    "handcarts": {"layer": "life", "role": "other", "along": True, "wheels": True, "mode": "wheel",
                  "members": [_m("cart", "along", (1, 1), (1.8, 2.2), 0.55, (1.0, 1.3)),
                              _m("figure", "along", (1, 1), (0.45, 0.55), 0.8, (1.55, 1.8), r=1.6)]},
    "sledges": {"layer": "life", "role": "other", "along": True, "mode": "sled",
                "members": [_m("sledge", "along", (1, 1), (2.8, 3.4), 0.45, (0.9, 1.1)),
                            _m("figure", "along", (2, 2), (0.45, 0.55), 0.8, (1.55, 1.8), r=2.4)]},
    "washing": {"layer": "life", "role": "other", "r": 4.0,
                "members": [_m("washing", "row", (1, 3), (2.6, 3.6), 0.3, (1.7, 2.0))]},
    "smoke": {"layer": "life", "role": "other", "r": 4.0, "fire": (4.0, 20.0, 0.5),
              "members": [_m("hearth", "centre", (1, 1), (1.4, 2.0), None, (0.35, 0.45))]},
    # wear and time
    "scaffolding": {"layer": "wear", "role": "other", "r": 8.0,
                    "members": [_m("scaffold", "centre", (1, 1), (6.0, 12.0), (0.4, 0.7), (5.0, 9.0))]},
    "collapsed_shed": {"layer": "wear", "role": "other", "r": 7.0,
                       "members": [_m("collapsed_shed", "centre", (1, 1), (4.0, 6.0), 0.7, (2.0, 2.8),
                                      roll=(0.25, 0.4), z=-0.4)]},
    "abandoned_gear": {"layer": "wear", "role": "other", "r": 5.0,
                       "members": [_m("dropped_sledge", "cluster", (0, 1), (2.8, 3.4), 0.45, (0.9, 1.1),
                                      r=3.0, roll=(0.2, 0.5)),
                                   _m("spilled_cargo", "cluster", (1, 2), (1.2, 1.8), 0.6, (0.6, 0.9),
                                      r=3.0, roll=(0.3, 0.9))]},
    "spent_clamp": {"layer": "wear", "role": "other", "r": 10.0,
                    "members": [_m("charcoal_clamp", "centre", (1, 1), (5.0, 8.0), (0.85, 1.0), (0.4, 0.8)),
                                _m("log_pile", "beside", (0, 1), (2.5, 3.5), 0.5, (0.6, 1.0), r=6.0)]},
    "camp": {"layer": "wear", "role": "other", "r": 12.0, "fire": (3.0, 12.0, 0.4), "hands": (2, 5),
             "members": [_m("tent", "cluster", (3, 7), (3.0, 4.5), 0.8, (1.8, 2.4), r=10.0),
                         _m("hearth", "centre", (1, 1), (1.4, 1.8), None, (0.35, 0.45))]},
    # herding and smithing country (a Black Sea upland vale)
    "hay_meadow": {"layer": "production", "role": "producer", "r": 40.0, "ground": "meadow",
                   "hands": (0, 3),
                   "members": [_m("rick", "cluster", (2, 4), (4.0, 6.0), (0.7, 0.9), (3.0, 4.2), r=35.0)]},
    "hay_ricks": {"layer": "production", "role": "store", "r": 14.0,
                  "members": [_m("rick", "cluster", (3, 6), (4.5, 6.5), (0.7, 0.9), (3.4, 4.6), r=12.0)]},
    "winter_yard": {"layer": "production", "role": "producer", "r": 34.0, "animals": True,
                    "ground": "trampled", "hands": (0, 2),
                    "members": [_m("fence", "pen", (1, 1), (3.0, 3.0), (0.15, 0.15), (1.3, 1.5), r=56.0),
                                _m("beast", "cluster", (10, 22), (2.0, 2.4), 0.4, (1.4, 1.7), r=22.0),
                                _m("shed", "beside", (1, 1), (12.0, 16.0), 0.45, (2.8, 3.4), r=24.0),
                                _m("rick", "cluster", (1, 2), (4.5, 6.0), (0.7, 0.9), (3.2, 4.2), r=18.0),
                                _m("midden", "beside", (0, 1), (4.0, 7.0), (0.7, 1.0), (1.0, 1.8), r=-24.0)]},
    # a yard whose enclosure the scene draws itself (dry-stone walls, a cliff at its back),
    # so the kit lays only what stands inside it; its site is the corral's ring
    "corral": {"layer": "production", "role": "producer", "r": 18.0, "animals": True,
               "ground": "trampled", "hands": (0, 2),
               "members": [_m("beast", "cluster", (12, 24), (2.0, 2.4), 0.4, (1.4, 1.7), r=16.0),
                           _m("rick", "cluster", (1, 2), (4.5, 6.0), (0.7, 0.9), (3.2, 4.2), r=12.0),
                           _m("midden", "cluster", (0, 1), (4.0, 7.0), (0.7, 1.0), (1.0, 1.8), r=12.0)]},
    "watering_place": {"layer": "production", "role": "other", "r": 10.0, "animals": True,
                       "ground": "trampled", "hands": (0, 1),
                       "members": [_m("beast", "cluster", (3, 8), (2.0, 2.4), 0.4, (1.4, 1.7), r=8.0)]},
    # no ``fire``: a forge's smoke leaves by its flue, which belongs to the building, so the
    # scene draws it on the flue (a cone of smoke standing on the slag heap
    # read as a bonfire)
    "forge_yard": {"layer": "production", "role": "producer", "r": 6.0,
                   "hands": (1, 3),
                   "members": [_m("slag", "centre", (1, 1), (4.0, 7.0), (0.6, 0.9), (1.2, 2.2)),
                               _m("ingots", "beside", (0, 1), (1.0, 1.4), 0.6, (0.4, 0.6), r=4.0)]},
    "slag_heap": {"layer": "production", "role": "other", "r": 10.0,
                  "members": [_m("slag", "centre", (1, 1), (8.0, 14.0), (0.6, 0.9), (2.0, 3.6))]},
    "dung_stacks": {"layer": "production", "role": "store", "r": 5.0,
                    "members": [_m("dung_stack", "cluster", (2, 5), (1.2, 2.0), 0.7, (0.9, 1.5), r=4.0)]},
}


def parse_economy(lines):
    """Read a manifest into a list of dicts, or raise ValueError naming every bad line.

    A line is a tuple (trade, kit, where, scale, source[, opts]) or a dict with those keys.
    ``where`` names a site the scene declares; a network kit's is a pair (from, to); a kit
    placed along the tracks takes "@tracks". ``scale`` is how many yards (or, for a kit along
    the tracks, how many per kilometre of track); None for ground use and networks. ``source``
    is the canon line it rests on, or {"illustrative": True[, "trade": T][, "why": ...]}.
    ``opts``: to (a site the yard's goods go to, joined by a track of ``mode``), mode, state
    (the line belongs to one state of the scene: "before", "after", "crisis"…), axis (a
    plan heading for the yards), goods (cargo's kinds), beasts (a threshing floor's), each."""
    out, bad = [], []
    for i, ln in enumerate(lines):
        if isinstance(ln, dict):
            d = dict(ln)
        elif isinstance(ln, (tuple, list)) and len(ln) in (5, 6):
            d = dict(zip(("trade", "kit", "where", "scale", "source", "opts"), ln))
        else:
            bad.append("line %d: a line is (trade, kit, where, scale, source[, opts]), got %r" % (i, ln))
            continue
        tag = "line %d (%s)" % (i, d.get("kit"))
        trade, kit, where = d.get("trade"), d.get("kit"), d.get("where")
        scale, src, opts = d.get("scale"), d.get("source"), d.get("opts") or {}
        if not isinstance(trade, str) or not trade.strip():
            bad.append("%s: no trade" % tag)
        K_ = ECONOMY_KITS.get(kit)
        if K_ is None:
            bad.append("%s: unknown kit (known: %s)" % (tag, ", ".join(sorted(ECONOMY_KITS))))
            continue
        if K_["layer"] == "network":
            if not (isinstance(where, (tuple, list)) and len(where) == 2
                    and all(isinstance(w, str) and w for w in where)):
                bad.append("%s: a network runs between two sites, (from, to)" % tag)
        elif K_.get("along"):
            if where != "@tracks" and not (isinstance(where, str) and where):
                bad.append("%s: a kit along the tracks takes \"@tracks\" or a site" % tag)
        elif not (isinstance(where, str) and where):
            bad.append("%s: where must name one site" % tag)
        if K_["layer"] in ("ground", "network"):
            if scale is not None:
                bad.append("%s: ground use and networks take no scale (None)" % tag)
        elif not (isinstance(scale, (int, float)) and not isinstance(scale, bool) and scale > 0):
            bad.append("%s: scale must be a positive number" % tag)
        illus = False
        if isinstance(src, dict):
            if src.get("illustrative") is not True:
                bad.append("%s: a dict source must say illustrative: True" % tag)
            elif src.get("trade") not in (None, trade):
                bad.append("%s: illustrative trade %r is not the line's %r" % (tag, src.get("trade"), trade))
            illus = True
            src = None
        elif not (isinstance(src, str) and src.strip()):
            bad.append("%s: no source; cite canon or mark it {\"illustrative\": True}" % tag)
        if not isinstance(opts, dict):
            bad.append("%s: opts must be a dict" % tag)
            opts = {}
        unknown = sorted(set(opts) - {"to", "mode", "state", "axis", "goods", "beasts", "each", "why"})
        if unknown:
            bad.append("%s: unknown opts %s" % (tag, unknown))
        if "mode" in opts and opts["mode"] not in NETWORK_MODES:
            bad.append("%s: unknown mode %r" % (tag, opts["mode"]))
        if "goods" in opts and not set(opts["goods"]) <= {"bale", "jars", "baskets", "ingots"}:
            bad.append("%s: goods are bale, jars, baskets, ingots" % tag)
        out.append({"i": i, "trade": trade, "kit": kit,
                    "where": list(where) if isinstance(where, (tuple, list)) else where,
                    "scale": scale, "source": src, "illustrative": illus, "opts": dict(opts),
                    "layer": K_["layer"], "role": K_["role"],
                    "animals": bool(K_.get("animals") or opts.get("beasts")),
                    "wheels": bool(K_.get("wheels") or opts.get("mode") == "wheel"),
                    "fire": bool(K_.get("fire"))})
    if bad:
        raise ValueError("economy manifest: " + "; ".join(bad))
    return out


def _site(spec):
    """A declared site as {"ring"} (a zone), {"at", "r"} (a spot) or {"line"} (a polyline).
    Shorthand: a list of three or more (u, v) is a ring, a single (u, v) a spot of radius 20."""
    if isinstance(spec, dict):
        s = dict(spec)
    elif (isinstance(spec, (tuple, list)) and len(spec) == 2
          and all(isinstance(x, (int, float)) for x in spec)):
        s = {"at": tuple(spec), "r": 20.0}
    else:
        s = {"ring": [tuple(p) for p in spec]}
    if "ring" in s:
        ring = s["ring"]
        s["centre"] = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        s["box"] = (min(p[0] for p in ring), min(p[1] for p in ring),
                    max(p[0] for p in ring), max(p[1] for p in ring))
    elif "line" in s:
        ln = s["line"]
        s["centre"] = ln[len(ln) // 2]
        s["box"] = (min(p[0] for p in ln), min(p[1] for p in ln), max(p[0] for p in ln), max(p[1] for p in ln))
    else:
        r = s.setdefault("r", 20.0)
        s["centre"] = tuple(s["at"])
        s["box"] = (s["at"][0] - r, s["at"][1] - r, s["at"][0] + r, s["at"][1] + r)
    return s


def _in_site(s, u, v):
    if "ring" in s:
        return inside((u, v), s["ring"])
    if "at" in s:
        return math.hypot(u - s["at"][0], v - s["at"][1]) <= s["r"]
    return False


def least_cost_path(z, a, b, mode="foot", step=10.0, pad=None, wet=None, blocked=None,
                    prefer=None, max_nodes=60000, widen=3):
    """``_least_cost_path`` on a grid padded round the two points; when that grid holds no way
    (the pass is outside it), it is tried again ``widen`` times, each with the pad doubled."""
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    pad = max(150.0, 0.35 * dist) if pad is None else pad
    for k in range(widen + 1):
        got = _least_cost_path(z, a, b, mode, step, pad * 2 ** k, wet, blocked, prefer, max_nodes)
        if got is not None:
            return got
    return None


def _least_cost_path(z, a, b, mode, step, pad, wet, blocked, prefer, max_nodes):
    """The cheapest way from plan point ``a`` to ``b`` over the ground ``z(u, v)``, on an
    8-connected grid of ``step`` metres (coarsened to stay under ``max_nodes``) round the two
    padded by ``pad``. A move costs its length times 1 + (grade / max_grade)^2; steeper than the
    mode's max_grade it is steps (foot only, at three times the cost) or impassable. ``wet``
    cells are impassable, ``blocked(u, v, r)`` cells cost six times, ``prefer(u, v)`` cells (a
    track already laid) cost 0.4 times, so a network grows trunks. Returns ([(u, v)...], [steep
    flag per segment]) or None when the grid holds no way."""
    import heapq
    M = NETWORK_MODES[mode]
    wet = wet or (lambda u, v: z(u, v) < 0.0)
    u0, v0 = min(a[0], b[0]) - pad, min(a[1], b[1]) - pad
    u1, v1 = max(a[0], b[0]) + pad, max(a[1], b[1]) + pad
    while ((u1 - u0) / step + 1) * ((v1 - v0) / step + 1) > max_nodes:
        step *= 1.25
    nu, nv = int((u1 - u0) / step) + 1, int((v1 - v0) / step) + 1
    H, mult = [0.0] * (nu * nv), [1.0] * (nu * nv)
    for i in range(nu):
        u = u0 + i * step
        for j in range(nv):
            v = v0 + j * step
            k = i * nv + j
            H[k] = z(u, v)
            if wet(u, v):
                mult[k] = None
            elif blocked and blocked(u, v, M["width"] / 2):
                mult[k] = 6.0
            elif prefer and prefer(u, v):
                mult[k] = 0.4

    def cell(p):
        i = min(max(int(round((p[0] - u0) / step)), 0), nu - 1)
        j = min(max(int(round((p[1] - v0) / step)), 0), nv - 1)
        if mult[i * nv + j] is not None:
            return i * nv + j
        for rad in range(1, max(nu, nv)):              # the nearest dry cell, ring by ring
            best = None
            for di in range(-rad, rad + 1):
                for dj in (-rad, rad) if abs(di) != rad else range(-rad, rad + 1):
                    ii, jj = i + di, j + dj
                    if 0 <= ii < nu and 0 <= jj < nv and mult[ii * nv + jj] is not None:
                        dd = di * di + dj * dj
                        if best is None or dd < best[0]:
                            best = (dd, ii * nv + jj)
            if best:
                return best[1]
        return None

    s0, s1 = cell(a), cell(b)
    if s0 is None or s1 is None:
        return None
    mg, sg = M["max_grade"], M.get("stair_grade")
    nbr = [(di, dj, step * math.hypot(di, dj)) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    best = {s0: 0.0}
    prev = {}
    heap = [(0.0, s0)]
    while heap:
        c, k = heapq.heappop(heap)
        if k == s1:
            break
        if c > best.get(k, 1e300):
            continue
        i, j = divmod(k, nv)
        for di, dj, L in nbr:
            ii, jj = i + di, j + dj
            if not (0 <= ii < nu and 0 <= jj < nv):
                continue
            kk = ii * nv + jj
            m = mult[kk]
            if m is None:
                continue
            g = abs(H[kk] - H[k]) / L
            if g <= mg:
                cost = L * (1.0 + (g / mg) ** 2) * m
            elif sg and g <= sg:
                cost = L * 3.0 * (1.0 + (g / sg) ** 2) * m
            else:
                continue
            nc = c + cost
            if nc < best.get(kk, 1e300):
                best[kk] = nc
                prev[kk] = k
                heapq.heappush(heap, (nc, kk))
    if s1 not in best:
        return None
    path = [s1]
    while path[-1] != s0:
        path.append(prev[path[-1]])
    path.reverse()
    pts = [(u0 + (k // nv) * step, v0 + (k % nv) * step) for k in path]
    pts[0], pts[-1] = tuple(a), tuple(b) if not wet(*b) else pts[-1]
    if wet(*a):
        pts[0] = (u0 + (s0 // nv) * step, v0 + (s0 % nv) * step)
    steep = [abs(H[q] - H[p]) / (step * math.hypot(q // nv - p // nv, q % nv - p % nv)) > mg
             for p, q in zip(path, path[1:])]
    return pts, steep


class Economy:
    """Expands a parsed manifest into the spec's ``economy`` block.

    ``sites`` {name: site} are the scene's zones, spots and lines (see _site); ``z(u, v)`` its
    ground in the plan frame; ``uv_to_en`` and ``axes`` as for FillOut; ``wet(u, v)`` what is
    water (default z < 0); ``clear`` the scene's Clear of named features, which yards and tracks
    keep off; ``state`` picks the lines of one state of the scene (lines with no state always
    draw); ``layers`` the layers switched on. ``blocked`` is what the economy then occupies,
    for the scene's own fill to keep off. Every yard and track is GENERATED: the manifest is
    where the citations are."""

    def __init__(self, manifest, sites, z, uv_to_en, axes, wet=None, clear=None, seed=0,
                 state=None, layers=ECONOMY_LAYERS, step=10.0):
        import random
        self._random = random.Random
        self.lines = manifest if manifest and isinstance(manifest[0], dict) and "layer" in manifest[0] \
            else parse_economy(manifest)
        self.sites = {k: _site(v) for k, v in sites.items()}
        self.z, self.uv_to_en, self.clear, self.seed, self.state = z, uv_to_en, clear, seed, state
        self.wet = wet or (lambda u, v: z(u, v) < 0.0)
        self.layers, self.step = tuple(layers), step
        ue, un, ve, vn = axes
        self._axis = lambda a, b: (a * ue + b * ve, a * un + b * vn)
        self.used = Clear(cell=40.0)                     # tracks and yards laid so far
        self.kinds = list(ECONOMY_KINDS)
        self.index = {k: i for i, k in enumerate(self.kinds)}
        self.rows, self.kind = array.array("f"), array.array("B")
        self.count = [0] * len(self.kinds)
        self.ground, self.tracks, self.results, self.problems = [], [], [], []
        self._polylines = []                             # (track index, [(u, v)], width)

    def blocked(self, u, v, r):
        return self.used.blocked(u, v, r)

    def _blocked_any(self, u, v, r):
        return self.used.blocked(u, v, r) or bool(self.clear and self.clear.blocked(u, v, r))

    # -- instances ----------------------------------------------------------------------
    def place(self, kind, u, v, z, w, d, h, tu=1.0, tv=0.0, roll=0.0):
        """One instance of an ECONOMY_KINDS kind that a scene places itself, outside any
        manifest line: a figure at a hearth, smoke over a roof, a basket by a door. Its layer must be switched on; the scene does its own keeping-clear.
        Returns whether it was placed."""
        return self._add(kind, u, v, z, w, d, h, tu, tv, roll)

    def _add(self, kind, u, v, z, w, d, h, tu, tv, roll=0.0):
        if ECONOMY_KINDS[kind][0] not in self.layers:
            return False
        e, n = self.uv_to_en(u, v)
        ax, ay = self._axis(tu, tv)
        self.rows.extend((e, n, z, w, d, h, math.atan2(ay, ax), roll))
        k = self.index[kind]
        self.kind.append(k)
        self.count[k] += 1
        return True

    def _member(self, mb, cu, cv, tu, tv, rnd, site, res):
        """Lay one member's items round a yard centred at (cu, cv) heading (tu, tv)."""
        lo, hi = mb["n"]
        n = rnd.randint(lo, hi)
        pu, pv = -tv, tu
        cu, cv = cu + pu * mb.get("off", 0.0), cv + pv * mb.get("off", 0.0)
        placed = 0
        sizes = []
        for _ in range(n):
            w = rnd.uniform(*mb["w"])
            d = (w if mb["d"] is None else w * mb["d"] if isinstance(mb["d"], float)
                 else rnd.uniform(*mb["d"]))
            sizes.append((w, d, rnd.uniform(*mb["h"])))
        at, R = mb["at"], mb["r"]
        spots = []
        if at == "centre":
            spots = [(cu, cv, tu, tv)] * n
        elif at == "beside":
            spots = [(cu + pu * R + tu * (k - (n - 1) / 2) * (sizes[k][0] + 1.0),
                      cv + pv * R + tv * (k - (n - 1) / 2) * (sizes[k][0] + 1.0), tu, tv) for k in range(n)]
        elif at == "row":
            span = sum(s[1] + 0.8 for s in sizes)
            x = -span / 2
            for k in range(n):                          # side by side across their length
                x += sizes[k][1] / 2 + 0.4
                spots.append((cu + pu * x, cv + pv * x, tu, tv))
                x += sizes[k][1] / 2 + 0.4
        elif at == "cluster":
            for k in range(n):
                a, rr = rnd.random() * 2 * math.pi, R * math.sqrt(rnd.random())
                t = rnd.random() * 2 * math.pi
                spots.append((cu + rr * math.cos(a), cv + rr * math.sin(a), math.cos(t), math.sin(t)))
        elif at == "pen":                               # panels of w round a square R a side
            sizes, spots = [], []
            per = max(1, int(round(R / mb["w"][0])))
            L = R / per
            for side in range(4):
                a0 = side * math.pi / 2
                du, dv = math.cos(a0) * tu - math.sin(a0) * tv, math.sin(a0) * tu + math.cos(a0) * tv
                ou, ov = -dv * R / 2, du * R / 2         # this side's offset from the centre
                for k in range(per):
                    x = -R / 2 + (k + 0.5) * L
                    spots.append((cu - ou + du * x, cv - ov + dv * x, du, dv))
                    sizes.append((L, rnd.uniform(*mb["d"]) if isinstance(mb["d"], tuple) else 0.15,
                                  rnd.uniform(*mb["h"])))
            n = len(spots)
        for k, (u, v, au, av) in enumerate(spots):
            w, d, h = sizes[k]
            if self.clear and self.clear.blocked(u, v, 0.5):
                continue
            if bool(self.wet(u, v)) != bool(res["wet"]):
                continue
            z = (0.0 if res["wet"] else self.z(u, v)) + mb["z"]
            roll = rnd.uniform(*mb["roll"]) * rnd.choice((-1, 1)) if mb["roll"] else 0.0
            if self._add(mb["kind"], u, v, z - (0.15 if not res["wet"] else 0.0), w, d,
                         h + (0.15 if not res["wet"] else 0.0), au, av, roll):
                placed += 1
        return placed

    def _spread(self, ln, site, res):
        """Scatter the kit's ``spread`` over the whole of a zone site, so many a hectare, off
        the yards and tracks laid so far. Its random stream is its own, so adding or tuning a
        spread never moves the line's yards."""
        K_ = ECONOMY_KITS[ln["kit"]]
        if not K_.get("spread") or "ring" not in site:
            return 0
        rnd = self._random("%s:%d:%s:spread" % (self.seed, ln["i"], ln["kit"]))
        x0, y0, x1, y1 = site["box"]
        placed = 0
        for per_ha, mb in K_["spread"]:
            for _ in range(int(round(per_ha * (x1 - x0) * (y1 - y0) / 1e4))):
                u, v = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
                w = rnd.uniform(*mb["w"])
                d = (w if mb["d"] is None else w * mb["d"] if isinstance(mb["d"], float)
                     else rnd.uniform(*mb["d"]))
                h, t = rnd.uniform(*mb["h"]), rnd.random() * 2 * math.pi
                # a track marks its carriageway in ``used``; its verge runs 1 m past that
                if not _in_site(site, u, v) or self._blocked_any(u, v, max(w, d) / 2 + 1.3):
                    continue
                if bool(self.wet(u, v)) != bool(res["wet"]):
                    continue
                sink = 0.0 if res["wet"] else 0.15             # bedded in the ground, as a member is
                z = (0.0 if res["wet"] else self.z(u, v)) + mb["z"] - sink
                if self._add(mb["kind"], u, v, z, w, d, h + sink, math.cos(t), math.sin(t)):
                    placed += 1
        return placed

    def _yard(self, kit, ln, cu, cv, tu, tv, rnd, site, res):
        K_ = ECONOMY_KITS[kit]
        n = 0
        for mb in K_.get("members", []):
            mb2 = mb
            if mb["kind"] in ("bale", "jars", "baskets") and ln["opts"].get("goods"):
                if mb["kind"] not in ln["opts"]["goods"]:
                    continue
            n += self._member(mb2, cu, cv, tu, tv, rnd, site, res)
        if K_.get("hands") and "life" in self.layers:
            lo, hi = K_["hands"]
            fig = dict(_FIG, n=(lo, hi), r=max(2.0, K_.get("r", 6.0) * 0.6))
            n += self._member(fig, cu, cv, tu, tv, rnd, site, dict(res, wet=False))
        if ln["opts"].get("beasts") and "life" in self.layers:
            b = int(ln["opts"]["beasts"])
            n += self._member(_m("beast", "cluster", (b, b), (1.8, 2.3), 0.45, (1.3, 1.5), r=4.0),
                              cu, cv, tu, tv, rnd, site, dict(res, wet=False))
        if K_.get("fire") and "life" in self.layers:
            fw, fh, fb = K_["fire"]
            z = 0.0 if res["wet"] else self.z(cu, cv)
            if self._add("smoke", cu, cv, z + fb, fw * rnd.uniform(0.85, 1.15), fw * rnd.uniform(0.85, 1.15),
                         fh * rnd.uniform(0.8, 1.2), 1.0, 0.0):
                n += 1
        return n

    def _heading(self, ln, u, v, rnd):
        ax = ln["opts"].get("axis")
        if ax:
            L = math.hypot(*ax) or 1.0
            return ax[0] / L, ax[1] / L
        g = 6.0                                          # along the contour, if there is a slope
        du = self.z(u + g, v) - self.z(u - g, v)
        dv = self.z(u, v + g) - self.z(u, v - g)
        if math.hypot(du, dv) > 0.05:
            L = math.hypot(du, dv)
            return -dv / L, du / L
        a = rnd.random() * 2 * math.pi
        return math.cos(a), math.sin(a)

    def _slope_ok(self, u, v, r):
        if r <= 0:
            return True
        zs = [self.z(u + r * c, v + r * s) for c, s in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        return (max(zs) - min(zs)) / (2 * r) < 0.25

    # -- the layers ---------------------------------------------------------------------
    def _ground(self, ln, site, zone):
        if "ground" not in self.layers:
            return
        G = GROUND_USE[zone]
        if "ring" in site:
            ring = site["ring"]
        elif "at" in site:
            r = site["r"]
            ring = [(site["at"][0] + r * math.cos(2 * math.pi * k / 16),
                     site["at"][1] + r * math.sin(2 * math.pi * k / 16)) for k in range(16)]
        else:
            self.problems.append("line %d: ground use %s needs a zone or spot, not a line" % (ln["i"], zone))
            return
        ax = ln["opts"].get("axis") or (1.0, 0.0)
        L = math.hypot(*ax) or 1.0
        g = {"line": ln["i"], "zone": zone, "ring": [list(self.uv_to_en(u, v)) for u, v in ring],
             "axis": list(self._axis(ax[0] / L, ax[1] / L))}
        g.update(G)
        self.ground.append(g)

    # A track is draped, not laid as a slab. Each row samples the ground at
    # RIBBON_ACROSS points from the left edge to the right; the inner points sit ``lift`` above
    # it and the two edges ``tuck`` below it, so the strip's sides are buried in the terrain and
    # the top follows a cross-slope instead of standing at the highest ground plus a kerb.
    RIBBON_ACROSS = 5

    def _ribbon(self, pts, hw, lift, depth=0.6, tuck=0.08):
        """Draped sweep rows: [le, ln, re, rn, z_0 .. z_(n-1), zbot], z_k left to right."""
        n = self.RIBBON_ACROSS
        rows = []
        for k, (u, v) in enumerate(pts):
            a, b = pts[max(k - 1, 0)], pts[min(k + 1, len(pts) - 1)]
            tu, tv = b[0] - a[0], b[1] - a[1]
            L = math.hypot(tu, tv) or 1.0
            nu_, nv_ = -tv / L * hw, tu / L * hw
            lu, lv, ru, rv = u + nu_, v + nv_, u - nu_, v - nv_
            zs = []
            for j in range(n):
                f = j / (n - 1)
                zs.append(self.z(lu + (ru - lu) * f, lv + (rv - lv) * f))
            top = [z + (-tuck if j in (0, n - 1) else lift) for j, z in enumerate(zs)]
            le, ln_ = self.uv_to_en(lu, lv)
            re_, rn = self.uv_to_en(ru, rv)
            rows.append([round(le, 2), round(ln_, 2), round(re_, 2), round(rn, 2)]
                        + [round(z, 2) for z in top] + [round(min(zs) - depth, 2)])
        return rows

    def _track(self, ln, a, b, mode, name):
        """Lay a track of ``mode`` from plan point a to b; returns its index or None."""
        got = least_cost_path(self.z, a, b, mode, step=self.step, wet=self.wet,
                              blocked=(lambda u, v, r: bool(self.clear and self.clear.blocked(u, v, r))),
                              prefer=lambda u, v: self.used.blocked(u, v, 0.0))
        if got is None:
            self.problems.append("line %d: no %s way from %s to %s" % (ln["i"], mode, name[0], name[1]))
            return None
        pts, steep = got
        keep = rdp(pts, self.step * 0.45)
        dense = [keep[0]]
        for p, q in zip(keep, keep[1:]):                 # every ~5 m, so it follows the ground
            n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 5.0))
            dense += [(p[0] + (q[0] - p[0]) * t / n, p[1] + (q[1] - p[1]) * t / n) for t in range(1, n + 1)]
        M = NETWORK_MODES[mode]
        hw = M["width"] / 2
        length = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(dense, dense[1:]))
        runs, cur, cur_steep = [], [dense[0]], False
        for p, q in zip(dense, dense[1:]):               # split into steps and track by grade
            g = abs(self.z(*q) - self.z(*p)) / (math.hypot(q[0] - p[0], q[1] - p[1]) or 1.0)
            st = bool(M.get("stair_grade")) and g > M["max_grade"]
            if st != cur_steep and len(cur) > 1:
                runs.append((cur_steep, cur))
                cur = [p]
            cur_steep = st
            cur.append(q)
        runs.append((cur_steep, cur))
        idx = len(self.tracks)
        wet_mode = M["material"] == "water"
        t = {"line": ln["i"], "name": "%s: %s to %s" % (ln["kit"], name[0], name[1]), "mode": mode,
             "length_m": round(length, 1), "ribbons": []}
        if "network" in self.layers:
            for st, run in runs:
                if len(run) < 2:
                    continue
                t["ribbons"].append({"material": M["stair_material"] if st else M["material"],
                                     "rows": self._ribbon(run, hw, 0.02 if wet_mode else 0.05)})
            verge = M.get("verge", "verge")
            if verge:                                    # under the track: its edges tuck deeper
                t["ribbons"].append({"material": verge,
                                     "rows": self._ribbon(dense, hw + 1.0, 0.02, tuck=0.12)})
            if M.get("ruts"):                            # just proud of the track, tucked into it
                for off in (-0.45, 0.45):
                    t["ribbons"].append({"material": "rut",
                                         "rows": self._offset_ribbon(dense, off * hw, 0.17, 0.07)})
        self.tracks.append(t)
        for p, q in zip(dense, dense[1:]):
            self.used.seg(p, q, hw)
        self._polylines.append((idx, dense, hw, mode))
        return idx

    def _offset_ribbon(self, pts, off, hw, lift):
        """A narrow ribbon ``off`` metres to the left of the line (a rut)."""
        sh = []
        for k, (u, v) in enumerate(pts):
            a, b = pts[max(k - 1, 0)], pts[min(k + 1, len(pts) - 1)]
            tu, tv = b[0] - a[0], b[1] - a[1]
            L = math.hypot(tu, tv) or 1.0
            sh.append((u - tv / L * off, v + tu / L * off))
        return self._ribbon(sh, hw, lift, tuck=-0.02)

    def _place_yards(self, ln, site, rnd, res):
        K_ = ECONOMY_KITS[ln["kit"]]
        want = int(round(ln["scale"]))
        r = K_.get("r", 6.0)
        if "line" in site:                               # along a line: panels end to end
            mb = K_["members"][0]
            pts = site["line"]
            n = 0
            for p, q in zip(pts, pts[1:]):
                L = math.hypot(q[0] - p[0], q[1] - p[1])
                tu, tv = (q[0] - p[0]) / (L or 1), (q[1] - p[1]) / (L or 1)
                panel = ECONOMY_KINDS[mb["kind"]][1] == "fence_run"
                k = max(1, int(L / (mb["w"][1] if panel else mb["r"])))
                for j in range(k):
                    f = (j + 0.5) / k
                    m2 = dict(mb, at="centre", w=(L / k, L / k) if panel else mb["w"])
                    n += self._member(m2, p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f, tu, tv,
                                      rnd, site, res)
            res["units"].append(list(self.uv_to_en(*site["centre"])))
            return n
        if any(mb["at"] == "along" for mb in K_["members"]):
            self.problems.append("line %d (%s): this kit runs along a line site, and %s is not one"
                                 % (ln["i"], ln["kit"], ln["where"]))
            return 0
        u0, v0, u1, v1 = site["box"]
        tries, placed, n = 0, 0, 0
        first = True
        while placed < want and tries < want * 60:
            tries += 1
            if first and "at" in site and want == 1:
                u, v = site["at"]
            else:
                u, v = rnd.uniform(u0, u1), rnd.uniform(v0, v1)
            first = False
            if not _in_site(site, u, v):
                continue
            if bool(self.wet(u, v)) != bool(res["wet"]):
                continue
            if not res["wet"] and not self._slope_ok(u, v, r * 0.6):
                continue
            if self._blocked_any(u, v, r * 0.5):
                continue
            tu, tv = self._heading(ln, u, v, rnd)
            n += self._yard(ln["kit"], ln, u, v, tu, tv, rnd, site, res)
            self.used.box(u - r, v - r, u + r, v + r)
            res["units"].append([round(x, 2) for x in self.uv_to_en(u, v)])
            res["units_uv"].append((u, v))
            placed += 1
        if placed < want:
            self.problems.append("line %d (%s): placed %d of %d yards in %s"
                                 % (ln["i"], ln["kit"], placed, want, ln["where"]))
        return n

    def _along(self, ln, rnd, res):
        K_ = ECONOMY_KITS[ln["kit"]]
        mode = ln["opts"].get("mode") or K_.get("mode")
        lines = [pl for pl in self._polylines if mode is None or pl[3] == mode]
        if ln["where"] != "@tracks":
            site = self.sites[ln["where"]]
            lines = [(i, [p for p in pts if _in_site(site, *p)], hw, m) for i, pts, hw, m in lines]
        lines = [pl for pl in lines if len(pl[1]) > 1]
        if not lines:
            self.problems.append("line %d (%s): no %s track to stand on" % (ln["i"], ln["kit"], mode or "laid"))
            return 0
        n = 0
        for idx, pts, hw, _m_ in lines:
            seg = [math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:])]
            total = sum(seg)
            k = int(round(ln["scale"] * total / 1000.0))
            for j in range(k):
                s = (j + rnd.random()) / max(k, 1) * total
                i = 0
                while i < len(seg) - 1 and s > seg[i]:
                    s -= seg[i]
                    i += 1
                p, q = pts[i], pts[i + 1]
                f = s / (seg[i] or 1.0)
                tu, tv = (q[0] - p[0]) / (seg[i] or 1), (q[1] - p[1]) / (seg[i] or 1)
                if rnd.random() < 0.5:
                    tu, tv = -tu, -tv
                side = rnd.uniform(-0.3, 0.3) * hw
                cu, cv = p[0] + (q[0] - p[0]) * f - tv * side, p[1] + (q[1] - p[1]) * f + tu * side
                for mb in K_["members"]:                 # a train: each member r metres behind
                    for c in range(rnd.randint(*mb["n"])):
                        back = mb["r"] if mb["kind"] != K_["members"][0]["kind"] else 0.0
                        back += c * 1.2
                        u, v = cu - tu * back, cv - tv * back
                        w = rnd.uniform(*mb["w"])
                        d = w * mb["d"] if isinstance(mb["d"], float) else w
                        if self._add(mb["kind"], u, v, self.z(u, v) + 0.1, w, d,
                                     rnd.uniform(*mb["h"]), tu, tv):
                            n += 1
            res["tracks"].append(idx)
        return n

    def build(self):
        """Run every line, layer by layer in ECONOMY_LAYERS order."""
        order = {L: k for k, L in enumerate(ECONOMY_LAYERS)}
        todo = [ln for ln in self.lines
                if not ln["opts"].get("state") or ln["opts"]["state"] == self.state]
        todo.sort(key=lambda ln: (order[ln["layer"]], ln["i"]))
        for ln in todo:
            K_ = ECONOMY_KITS[ln["kit"]]
            rnd = self._random("%s:%d:%s" % (self.seed, ln["i"], ln["kit"]))
            res = {"line": ln["i"], "kit": ln["kit"], "trade": ln["trade"], "role": ln["role"],
                   "layer": ln["layer"], "units": [], "units_uv": [], "tracks": [], "reaches": None,
                   "placed": 0, "wet": bool(K_.get("wet"))}
            where = ln["where"]
            names = where if isinstance(where, list) else ([] if where == "@tracks" else [where])
            missing = [w for w in names if w not in self.sites]
            if missing:
                self.problems.append("line %d (%s): no site named %s" % (ln["i"], ln["kit"], ", ".join(missing)))
                self.results.append(res)
                continue
            if ln["layer"] == "network":
                a, b = (self.sites[w]["centre"] for w in where)
                idx = self._track(ln, a, b, ln["opts"].get("mode") or K_["mode"], where)
                if idx is not None:
                    res["tracks"].append(idx)
                    res["reaches"] = where[1]
            elif K_.get("along"):
                res["placed"] = self._along(ln, rnd, res)
            else:
                site = self.sites[where]
                if K_.get("ground"):
                    self._ground(ln, site, K_["ground"])
                    res["placed"] += 1
                if ln["layer"] != "ground" and ln["layer"] in self.layers:
                    res["placed"] += self._place_yards(ln, site, rnd, res)
                    res["placed"] += self._spread(ln, site, res)
                to = ln["opts"].get("to")
                if to:
                    if to not in self.sites:
                        self.problems.append("line %d (%s): no site named %s" % (ln["i"], ln["kit"], to))
                    else:
                        starts = res["units_uv"] if ln["opts"].get("each") else res["units_uv"][:1]
                        if not starts and ln["layer"] == "ground":
                            starts = [site["centre"]]
                        mode = ln["opts"].get("mode", "foot")
                        for s in starts:
                            idx = self._track(ln, s, self.sites[to]["centre"], mode, (where, to))
                            if idx is not None:
                                res["tracks"].append(idx)
                                res["reaches"] = to
            res.pop("units_uv")
            self.results.append(res)
        return self

    def write(self, out_dir, source):
        """Write economy.f32 / economy_kind.u8 and return the spec's ``economy`` block."""
        with open(os.path.join(out_dir, "economy.f32"), "wb") as fh:
            self.rows.tofile(fh)
        with open(os.path.join(out_dir, "economy_kind.u8"), "wb") as fh:
            self.kind.tofile(fh)
        kinds = []
        for i, k in enumerate(self.kinds):
            layer, shape, m1, m2, params, show = ECONOMY_KINDS[k]
            kinds.append({"name": k, "layer": layer, "shape": shape, "material": m1,
                          "material2": m2, "params": params, "show_m": show, "count": self.count[i]})
        manifest = [{k: ln[k] for k in ("i", "trade", "kit", "where", "scale", "source",
                                        "illustrative", "opts", "layer", "role", "animals",
                                        "wheels", "fire")} for ln in self.lines]
        return {"manifest": manifest, "state": self.state,
                "layers": {L: (L in self.layers) for L in ECONOMY_LAYERS},
                "ground": self.ground, "tracks": self.tracks,
                "instances": {"rows": "economy.f32", "kinds_file": "economy_kind.u8", "stride": 8,
                              "fields": ["e", "n", "z", "w", "d", "h", "yaw", "roll"],
                              "count": len(self.kind), "kinds": kinds},
                "results": self.results, "problems": self.problems,
                "seed": self.seed, "source": source, "generated": True}


def economy_rows(spec, out_dir):
    """The economy's written instances as [(kind, layer, e, n, z, w, d, h, yaw, roll)]."""
    ec = (spec.get("economy") or {}).get("instances") or {}
    if not ec.get("count"):
        return []
    return scatter_rows({"scatter": ec}, out_dir)


# ── hero parts ──────────────────────────────────────────────────────────────────────────

def box_part(name, e, n, z0, h, w, d, axis, material):
    return {"kind": "box", "name": name, "at": [round(e, 2), round(n, 2)], "z0": round(z0, 2),
            "h": h, "w": w, "d": d, "axis": [axis[0], axis[1]], "material": material}


def pyramid_part(name, e, n, z0, h, w, d, axis, material, props=None):
    """A square pyramid on a w × d base set along ``axis``, apex at z0 + h."""
    p = {"kind": "pyramid", "name": name, "at": [round(e, 2), round(n, 2)], "z0": round(z0, 2),
         "h": h, "w": w, "d": d, "axis": [axis[0], axis[1]], "material": material}
    if props:
        p["props"] = props
    return p


def lathe_part(name, e, n, z0, profile, material, seg=32, cap_top=False):
    """A solid of revolution about (e, n): profile [(r, z)] from z0 upward. ``cap_top`` closes
    the top ring (a drum's roof); a profile that ends at r = 0 needs no cap."""
    p = {"kind": "lathe", "name": name, "at": [round(e, 2), round(n, 2)], "z0": round(z0, 2),
         "profile": [(round(r, 3), round(z, 3)) for r, z in profile], "seg": seg,
         "material": material}
    if cap_top:
        p["cap_top"] = True
    return p


# ── eye-height cameras ───────────────────────────────────────────────────
# The aerial cameras show the plan. A ground-level shot needs the ground, so every scene also
# carries cameras at a standing person's eye, each one placed where the caller's script or
# brief stages a scene and citing it. A place declares them as {name: (eye_m, serves, why)}
# next to its CAMERAS list; the camera's own z there is "+<eye_m>" (above the ground the scene
# builds), and eye_fields() puts the three facts on the camera's spec entry.
# site_scene_blender.py stamps `serves` under the camera's name on its render and keeps all
# three as custom properties on the camera object, so the .blend says what each one is for.
# They are location cameras: each renders under its scene's one sun, not the staged hour,
# so a shot made from one still wants its own lighting key.

EYE_M = 1.6        # a standing adult's eye: the default
NO_CHAPTER = "no chapter"   # how `serves` opens when nothing stages the place yet

# What a `serves` citation must match. The library takes any non-empty citation; a caller with
# a citation format of its own sets site_scene_kit.SERVES_RE (or passes serves_re=).
SERVES_RE = re.compile(r"\S")


def eye_fields(eye, name):
    """The spec fields an eye-height camera carries, or {} for any other camera."""
    if name not in eye:
        return {}
    eye_m, serves, why = eye[name]
    return {"eye_m": eye_m, "serves": serves, "why": why}


def check_eye_cameras(cameras, minimum=2, serves_re=None):
    """Problems with a spec's eye-height cameras: too few, or one that cites nothing.

    `serves` must match ``serves_re`` (default SERVES_RE, any citation), or open with
    NO_CHAPTER and say why, so a place nothing has staged yet says so instead of quietly
    citing nothing."""
    rx = SERVES_RE if serves_re is None else serves_re
    bad = []
    eyes = [c for c in cameras if "eye_m" in c]
    if len(eyes) < minimum:
        bad.append("%d eye-height camera(s); the scene needs at least %d" % (len(eyes), minimum))
    for c in eyes:
        s = c.get("serves") or ""
        if not (rx.search(s) or s.lower().startswith(NO_CHAPTER)):
            bad.append("eye camera %s cites nothing: %r" % (c["name"], s))
        if not c.get("why"):
            bad.append("eye camera %s does not say what is staged there" % c["name"])
        if not (1.0 <= c["eye_m"] <= 3.0):
            bad.append("eye camera %s stands %.1f m up, not at an eye" % (c["name"], c["eye_m"]))
    return bad



# ── walls through buildings, roads short of bridges (dv-tt0xh.3.18) ─────────────────────
#
# Pontus Forge took two review rounds on one fault: the wall went "straight thru" buildings,
# and the first fix tested building corners only, so a long building a wall crossed between
# two corners passed. These checks read a spec, name no place, and work in the spec's own
# plan metres (a rotation between frames changes no distance, so a site's EN spec and UV plan
# agree). Each site's check_spec calls them; a site that must differ passes its own
# clearance, never a second copy of the maths.

BUILDING_SHAPES = ("house", "hipped", "pitched", "stepped", "courtyard", "awning", "turfhouse",
                   "roundhouse", "leanto", "stack", "box", "kiln")
WALL_CLEAR_M = 2.0           # beyond the wall's half-thickness; a site may override. GENERATED.
WALL_GAP_M = 60.0            # two wall rows farther apart than this are a gate, not wall
WALL_PART_RE = re.compile(r"\bgate|\btower", re.I)   # a gate or tower belongs to the wall it stands on
WALL_TYPES = ("defence", "ring wall")   # props.type of a wall that keeps people out or in a place
BRIDGE_ROAD_SEP = "Bridge — "      # a bridge point is named "Bridge — <the road it carries>"


def footprint_ring(e, n, w, d, ax=1.0, ay=0.0):
    """A w x d footprint's four corners from its centre (e, n) and heading (ax, ay)."""
    L = math.hypot(ax, ay) or 1.0
    tx, ty = ax / L, ay / L
    px, py = -ty, tx
    return [(e + tx * a * w / 2 + px * b * d / 2, n + ty * a * w / 2 + py * b * d / 2)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _seg_dist(p, a, b):
    du, dv = b[0] - a[0], b[1] - a[1]
    L2 = du * du + dv * dv or 1.0
    t = max(0.0, min(1.0, ((p[0] - a[0]) * du + (p[1] - a[1]) * dv) / L2))
    return math.hypot(p[0] - a[0] - t * du, p[1] - a[1] - t * dv)


def _segs_cross(p, q, a, b):
    def o(x, y, z):
        return (y[0] - x[0]) * (z[1] - x[1]) - (y[1] - x[1]) * (z[0] - x[0])
    return o(p, q, a) * o(p, q, b) < 0 and o(a, b, p) * o(a, b, q) < 0


def wall_cuts(ring, segs, clear):
    """True when a footprint (plan corners) comes within ``clear`` of a wall's centre line
    anywhere: an edge crossing it, a wall vertex inside it, or any edge passing nearer than
    ``clear``. Every edge is tested, not the corners alone, so a long building that a wall
    crosses between two corners is caught (dv-k4n.400)."""
    cu = sum(p[0] for p in ring) / len(ring)
    cv = sum(p[1] for p in ring) / len(ring)
    reach = max(math.hypot(p[0] - cu, p[1] - cv) for p in ring) + clear + 10.0
    for a, b in segs:
        if _seg_dist((cu, cv), a, b) > reach:
            continue
        if inside(a, ring):
            return True
        for i in range(len(ring)):
            p, q = ring[i - 1], ring[i]
            if _segs_cross(p, q, a, b) or min(_seg_dist(p, a, b), _seg_dist(q, a, b),
                                              _seg_dist(a, p, q), _seg_dist(b, p, q)) < clear:
                return True
    return False


def wall_centrelines(spec, select=None, gap_m=WALL_GAP_M):
    """[(name, half_thickness_m, [(a, b), ...])] for each wall of a spec. A wall is an item of
    ``walls`` whose ``props.type`` is in WALL_TYPES (or whichever ``select(item)`` keeps); its
    rows are cross-sections [e0, n0, e1, n1, ztop, zbase], so the centre line is each row's
    midpoint and the half-thickness half the row's width. A step longer than ``gap_m`` is a gate."""
    out = []
    for w in spec.get("walls", []):
        pr = w.get("props", {})
        keep = select(w) if select else pr.get("type") in WALL_TYPES
        if not keep or "coping" in pr.get("name", ""):
            continue
        rows = [r for r in w["rows"] if len(r) >= 4]
        if len(rows) < 2:
            continue
        mids = [((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for r in rows]
        half = sorted(math.hypot(r[2] - r[0], r[3] - r[1]) / 2 for r in rows)[len(rows) // 2]
        segs = [(a, b) for a, b in zip(mids, mids[1:]) if math.hypot(b[0] - a[0], b[1] - a[1]) <= gap_m]
        out.append((pr.get("name", "a wall"), half, segs))
    return out


def building_rings(spec, out_dir=None, shapes=BUILDING_SHAPES, skip=()):
    """[(name, plan corners)] of every footprint a wall must not cross: the spec's points whose
    shape is a building (``cyl`` bases too), the fill's blocks and the economy's buildings, the
    last two read from the files the spec names under ``out_dir``. ``skip`` is name prefixes
    (a tower that belongs to the wall, a bridge)."""
    rings = []
    for pt in spec.get("points", []):
        nm = pt["props"].get("name", "")
        if nm.startswith(tuple(skip)):
            continue
        sh = pt.get("shape")
        if sh in shapes:
            a = math.radians(pt.get("rot_deg", 0.0))
            grow = pt.get("params", {}).get("bank", 0.0) * 2 if sh == "turfhouse" else 0.0
            rings.append((nm, footprint_ring(pt["at"][0], pt["at"][1], pt["dims"][0] + grow,
                                             pt["dims"][1] + grow, math.cos(a), math.sin(a))))
        elif sh == "cyl" and pt["props"].get("type") not in WALL_TYPES + ("refuge",) and "tower" not in nm.lower():
            r = pt["dims"][0]
            rings.append((nm, footprint_ring(pt["at"][0], pt["at"][1], 2 * r, 2 * r)))
    fill = spec.get("fill") or {}
    if out_dir and fill.get("rows") and os.path.exists(os.path.join(out_dir, fill["rows"])):
        rows = array.array("f")
        with open(os.path.join(out_dir, fill["rows"]), "rb") as fh:
            rows.frombytes(fh.read())
        with open(os.path.join(out_dir, fill["classes_file"]), "rb") as fh:
            cls = fh.read()
        names = [c["name"] for c in fill["classes"]]
        bank = {c["name"]: 2 * c.get("params", {}).get("bank", 0.0) for c in fill["classes"]
                if c.get("shape") == "turfhouse"}
        for i in range(len(cls)):
            e, n, _z, _h, w, d, ax, ay = rows[8 * i:8 * i + 8]
            g = bank.get(names[cls[i]], 0.0)
            rings.append(("%s #%d" % (names[cls[i]], i), footprint_ring(e, n, w + g, d + g, ax, ay)))
    ec = spec.get("economy")
    if out_dir and ec and os.path.exists(os.path.join(out_dir, ec["instances"]["rows"])):
        er = array.array("f")
        with open(os.path.join(out_dir, ec["instances"]["rows"]), "rb") as fh:
            er.frombytes(fh.read())
        with open(os.path.join(out_dir, ec["instances"]["kinds_file"]), "rb") as fh:
            ek = fh.read()
        kinds = ec["instances"]["kinds"]
        for i in range(len(ek)):
            kd = kinds[ek[i]]
            if kd["shape"] in shapes:
                e, n, _z, w, d, _h, yaw, _roll = er[8 * i:8 * i + 8]
                rings.append(("%s (economy) #%d" % (kd["name"], i),
                              footprint_ring(e, n, w, d, math.cos(yaw), math.sin(yaw))))
    return rings


def wall_building_problems(spec, out_dir=None, clear_m=WALL_CLEAR_M, clear_by_wall=None, select=None,
                           skip=(), shapes=BUILDING_SHAPES, exempt=()):
    """Buildings a wall runs through or stands within ``clear_m`` of (beyond the wall's own
    half-thickness). ``clear_by_wall`` maps a wall name to its own clearance, ``exempt`` is
    footprint-name prefixes that may touch a wall (a gatehouse; any name with "gate" or "tower"
    already may, towers having their own proud test), ``skip`` is prefixes left out
    of the footprints altogether. Returns problem strings, empty when no wall touches a
    building; a spec with no wall passes."""
    bad = []
    rings = [(n, r) for n, r in building_rings(spec, out_dir, shapes, skip)
             if not n.startswith(tuple(exempt)) and not WALL_PART_RE.search(n)]
    for wname, half, segs in wall_centrelines(spec, select):
        clear = half + (clear_by_wall or {}).get(wname, clear_m)
        cut = [n for n, r in rings if wall_cuts(r, segs, clear)]
        if cut:
            bad.append("%s runs through %d building(s): %s" % (wname, len(cut), ", ".join(cut[:6])))
    return bad


def bridge_problems(spec, road_of=None, end_tol_m=1.0, z_tol_m=0.2, min_crown_m=2.0):
    """Each bridge meets its road at both ends and shows an arch: a road row within
    ``end_tol_m`` of each end, its top within ``z_tol_m`` of the deck's end height; a humped
    deck, a ring of voussoirs, and the crown at least ``min_crown_m`` over the water.
    A bridge is a ``bridge`` point; ``road_of(point)`` names the line it carries (default: the
    text after "Bridge — " in its name)."""
    bad = []
    lines = {}
    for ln in spec.get("lines", []):
        lines.setdefault(ln["props"]["name"], []).extend(ln["rows"])
    for pt in spec.get("points", []):
        if pt.get("shape") != "bridge":
            continue
        nm = pt["props"]["name"]
        road = road_of(pt) if road_of else (nm.split(BRIDGE_ROAD_SEP, 1)[1] if BRIDGE_ROAD_SEP in nm else None)
        prm = pt.get("params", {})
        w, _d, h = pt["dims"]
        a = math.radians(pt["rot_deg"])
        end_z = pt["base"] + h * (1.0 - prm.get("hump", 0.0))
        for sgn, which in ((-1, "near"), (1, "far")):
            e = (pt["at"][0] + math.cos(a) * w / 2 * sgn, pt["at"][1] + math.sin(a) * w / 2 * sgn)
            near = [r for r in lines.get(road, ())
                    if math.hypot((r[0] + r[2]) / 2 - e[0], (r[1] + r[3]) / 2 - e[1]) < end_tol_m]
            if not near:
                bad.append("%s: %s does not reach its %s end" % (nm, road, which))
            elif min(abs(r[4] - end_z) for r in near) > z_tol_m:
                bad.append("%s: %s meets its %s end %.2f m off the deck"
                           % (nm, road, which, min(abs(r[4] - end_z) for r in near)))
        if prm.get("hump", 0.0) < 0.2 or not prm.get("ring"):
            bad.append("%s: no humped deck and arch ring, so the arch does not read" % nm)
        elif h * prm.get("rise", 0.0) - 0.8 < min_crown_m:
            bad.append("%s: the arch's crown is under %.0f m over the water" % (nm, min_crown_m))
    return bad


def wall_tower_problems(spec, proud_m=1.5, select=None):
    """A round tower on a wall must stand proud of it. Pontus Forge's towers were 4.2 m in
    radius on a 7 m wall (0.7 m proud a side), so the wall read as running through round
    buildings, and no footprint test sees that: the spec showed no overlaps (dv-k4n.400).
    Every ``cyl`` point named a tower whose centre is within its radius plus the wall's
    half-thickness of a wall's centre line must have radius at least half-thickness +
    ``proud_m``. So must every entry of ``towers`` (site_masonry.py), a square one by half its
    narrower side."""
    bad = []
    walls = wall_centrelines(spec, select)
    laid = [{"props": {"name": t["name"]}, "shape": "cyl", "at": t["at"],
             "dims": [t.get("r", 4.0) if t.get("shape", "round") == "round" else min(t.get("w", 8.0), t.get("d", 8.0)) / 2]}
            for t in spec.get("towers") or []]
    for pt in spec.get("points", []) + laid:
        nm = pt["props"].get("name", "")
        if pt.get("shape") != "cyl" or ("tower" not in nm.lower() and pt not in laid):
            continue
        r = pt["dims"][0]
        for wname, half, segs in walls:
            d = min((_seg_dist(pt["at"], a, b) for a, b in segs), default=1e9)
            if d < r + half and r - half < proud_m:
                bad.append("%s (r %.1f m) stands on %s (%.1f m thick) only %.1f m proud, under the %.1f m "
                           "that stops the wall reading as running through it"
                           % (nm, r, wname, 2 * half, r - half, proud_m))
    return bad


def scene_fault_problems(spec, out_dir=None, **kw):
    """The shared checks a site's check_spec calls: walls through buildings, bridges the road
    does not meet, towers no wider than their wall. ``kw`` goes to wall_building_problems (clear_m,
    clear_by_wall, select, skip, exempt); ``bridge_road_of=`` to bridge_problems and
    ``tower_proud_m=`` to wall_tower_problems."""
    road_of = kw.pop("bridge_road_of", None)
    proud = kw.pop("tower_proud_m", 1.5)
    return (wall_building_problems(spec, out_dir, **kw) + wall_tower_problems(spec, proud, kw.get("select"))
            + bridge_problems(spec, road_of))



def eye_sight_problems(spec, out_dir, clear_m=40.0):
    """Eye-height cameras whose sight line runs into a generated fill block, or a scatter item
    (a tree, a hull, a rack), within `clear_m`.

    A camera at 1.6 m dropped in a town looks at the wall of the nearest house, and the plan's
    numbers cannot show that; this walks each eye camera's line toward its target through
    the fill rows (stride 8: e n z0 h w d ax ay) and the scatter rows, each read as its
    bounding box, and reports the first one it enters. It knows nothing of terraces, walls or
    named footprints. An eye camera is one with ``eye_m`` (or the older ``eye_height_m``)."""
    fill = spec.get("fill") or {}
    path = os.path.join(out_dir, fill.get("rows", "fill.f32"))
    eyes = [c for c in spec["cameras"] if "eye_m" in c or c.get("eye_height_m")]
    if not eyes:
        return []
    fl = array.array("f")
    if os.path.exists(path):
        with open(path, "rb") as fh:
            fl.frombytes(fh.read())
    for r in scatter_rows(spec, out_dir):               # as fill rows: e n z0 h w d ax ay
        e, n, z, w, d, h, yaw = r[2:9]
        fl.extend((e, n, z, h, w, d, math.cos(yaw), math.sin(yaw)))
    bad = []
    for c in eyes:
        (ex, ey, ez), (tx, ty, tz) = c["eye"], c["target"]
        L = math.sqrt((tx - ex) ** 2 + (ty - ey) ** 2 + (tz - ez) ** 2) or 1.0
        near = [fl[i:i + 8] for i in range(0, len(fl), 8)
                if abs(fl[i] - ex) < clear_m + 60 and abs(fl[i + 1] - ey) < clear_m + 60]
        s = 1.0
        while s <= min(clear_m, L):
            f = s / L
            px, py, pz = ex + (tx - ex) * f, ey + (ty - ey) * f, ez + (tz - ez) * f
            hit = next((r for r in near if r[2] <= pz <= r[2] + r[3]
                        and abs((px - r[0]) * r[6] + (py - r[1]) * r[7]) <= r[4] / 2
                        and abs(-(px - r[0]) * r[7] + (py - r[1]) * r[6]) <= r[5] / 2), None)
            if hit:
                bad.append("eye camera %s looks into a fill block or scatter item %.0f m out"
                           % (c["name"], s))
                break
            s += 1.0
    return bad


# ── real terrain: ETOPO 2022, 15 arc-seconds ──────────────────────────────
#
# A coarse 0.125° grid (~14 km cells) invents the −65 m contour at city scale.
# A site whose ground is real-world terrain samples ETOPO 2022's 15-arcsec surface instead:
# 1/240°, ~460 m of latitude a cell, cell-centred (node_offset 1), heights in metres on EGM2008.
# The tile for a site's box is fetched once, from NOAA ERDDAP (or, when that host does not
# answer, the same grid from NCEI's THREDDS tiles), cached as the raw bytes NOAA served, and
# hashed; the scene's provenance names the URL and sha256 of every response it was built from.
# Heights come back on the period's datum: scene z = modern height + 65 (bedrock has not moved).
#
# **Below 450 m the DEM knows nothing**, so a plan that stands on it has to say what it
# generates under that scale: ``dem_provenance`` refuses a plan with no ``detail`` statement.
# Ground with no real-world terrain (an invented island) stays hand-declared and never calls this.

ETOPO = {
    "dataset": "ETOPO_2022_v1_15s",
    "citekey": "noaa-2022-etopo",
    "doi": "10.25921/fd45-gt74",
    "licence": "public domain (US Government work)",
    "res_deg": 1.0 / 240.0,
    "erddap": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s",
    "thredds": ("https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/15s/"
                "15s_surface_elev_netcdf/ETOPO_2022_v1_15s_%s_surface.nc"),
    "tile_deg": 15,
    "tile_n": 3600,
}
DEM_DETAIL_M = 450.0              # under this the DEM resolves nothing; the plan generates it
DATUM_OFFSET_M = 65.0             # scene z = modern height + 65 (the period's sea is −65 m)


def dem_cache_dir():
    """$SITE_DEM_CACHE, else paths.cache_dir("dem")/etopo2022_15s, so every checkout on a host
    shares one cache."""
    env = os.environ.get("SITE_DEM_CACHE")
    if env:
        return env
    return os.path.join(paths.cache_dir("dem", create=False), "etopo2022_15s")


def _sha256(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _http_get(url, timeout=60):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "groundup-site-scene-kit/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _row(lat):
    """Global ETOPO 15s row whose cell centre is at or below ``lat`` (rows count up from −90)."""
    return int(math.floor((lat + 90.0) / ETOPO["res_deg"] - 0.5))


def _col(lon):
    return int(math.floor((lon + 180.0) / ETOPO["res_deg"] - 0.5))


def _tile_name(tr, tc):
    """NCEI's tile names carry the NORTH edge and the WEST edge: N30E030 is 15–30°N, 30–45°E."""
    north = -90 + (tr + 1) * ETOPO["tile_deg"]
    west = -180 + tc * ETOPO["tile_deg"]
    return "%s%02d%s%03d" % ("N" if north >= 0 else "S", abs(north),
                             "E" if west >= 0 else "W", abs(west))


def _erddap_url(r0, r1, c0, c1):
    res = ETOPO["res_deg"]
    lat0, lat1 = -90 + (r0 + 0.5) * res, -90 + (r1 + 0.5) * res
    lon0, lon1 = -180 + (c0 + 0.5) * res, -180 + (c1 + 0.5) * res
    q = "z%%5B(%.6f):1:(%.6f)%%5D%%5B(%.6f):1:(%.6f)%%5D" % (lat0, lat1, lon0, lon1)
    return ETOPO["erddap"] + ".csv?" + q


def _parse_erddap_csv(data):
    """ERDDAP griddap .csv: a names row, a units row, then lat,lon,z rows. → {(lat,lon): z}."""
    lines = data.decode("utf-8").strip().splitlines()
    names = [s.strip().lower() for s in lines[0].split(",")]
    ia = next(i for i, s in enumerate(names) if s.startswith("lat"))
    io = next(i for i, s in enumerate(names) if s.startswith("lon"))
    iz = names.index("z")
    out = {}
    for ln in lines[2:]:
        f = ln.split(",")
        z = f[iz].strip()
        out[(float(f[ia]), float(f[io]))] = float(z) if z and z.lower() != "nan" else None
    return out


def _parse_dods_ascii(data):
    """OPeNDAP .ascii of a z[lat][lon] Grid: the 'z.z[n][m]' block of '[i], v, v, …' rows, then
    'z.lat[n]' and 'z.lon[m]' value lines. → {(lat,lon): z}."""
    lines = data.decode("utf-8").splitlines()
    i = next(k for k, s in enumerate(lines) if s.startswith("z.z["))
    rows, k = [], i + 1
    while k < len(lines) and lines[k].startswith("["):
        rows.append([float(v) for v in lines[k].split(",")[1:]])
        k += 1
    lat = lon = None
    for k2 in range(k, len(lines)):
        if lines[k2].startswith("z.lat[") and k2 + 1 < len(lines):
            lat = [float(v) for v in lines[k2 + 1].split(",")]
        if lines[k2].startswith("z.lon[") and k2 + 1 < len(lines):
            lon = [float(v) for v in lines[k2 + 1].split(",")]
    if lat is None or lon is None or len(rows) != len(lat):
        raise ValueError("unreadable OPeNDAP ascii: %d rows for %s lats" % (len(rows), lat and len(lat)))
    return {(la, lo): (None if v <= -99998 else v)
            for la, row in zip(lat, rows) for lo, v in zip(lon, row)}


def _thredds_requests(r0, r1, c0, c1):
    """The per-tile OPeNDAP requests covering global rows r0..r1 and columns c0..c1."""
    n = ETOPO["tile_n"]
    out = []
    for tr in range(r0 // n, r1 // n + 1):
        for tc in range(c0 // n, c1 // n + 1):
            a, b = max(r0, tr * n) - tr * n, min(r1, tr * n + n - 1) - tr * n
            c, d = max(c0, tc * n) - tc * n, min(c1, tc * n + n - 1) - tc * n
            out.append(ETOPO["thredds"] % _tile_name(tr, tc)
                       + ".ascii?z%%5B%d:1:%d%%5D%%5B%d:1:%d%%5D" % (a, b, c, d))
    return out


# The diagonal valley cut. Bilinear interpolation between cell centres in effect
# joins each cell to its four edge neighbours only: halfway along a lattice square's diagonal
# the surface is the mean of all four corners, so a valley one cell wide that runs on the
# diagonal (cell A drains to its diagonal neighbour B, the other two corners stand higher) is
# dammed by a saddle the DEM does not hold. Dem.diagonal_cuts finds those squares once: a
# priority flood over the raw cells with 8 neighbours says which way each cell drains out of
# the box (a pit's spill over its rim included), and a square is cut where that way is its
# diagonal, both ends stand over the period's sea, and the bilinear surface along the diagonal
# rises over both ends. Dem.at then cuts
# a narrow valley along it. On the diagonal the surface is the straight line from A to B; it is
# that line out to half of DIAGONAL_CUT_WIDTH from the diagonal (in cell units, |tr - tc|,
# ~45 m at 41 N) and eases back to bilinear by the whole of it; the cut is zero on the
# square's edges, so the surface stays continuous and bilinear everywhere else. Triangles
# everywhere (one diagonal per square) would drain them too, but facet the ground, which
# was taken out on purpose.
DIAGONAL_CUT_WIDTH = 0.3


class Dem:
    """A cell-centred 15s grid over a box: ``at(lat, lon)`` is the modern height (m, EGM2008),
    bilinear between cell centres, with a narrow valley cut along each lattice diagonal the raw
    cells drain through (``drain``; see DIAGONAL_CUT_WIDTH); ``z(lat, lon)`` is the same on the
    period's datum."""

    def __init__(self, r0, c0, nr, nc, values, sources, drain=True, grid=None, meta=None):
        self.r0, self.c0, self.nr, self.nc = r0, c0, nr, nc
        self.v = values                           # row-major, row 0 = southernmost
        self.sources = sources                    # [{"url", "sha256", "bytes", "cache"}]
        self.drain = drain
        self._cuts = None
        # (lat of row 0's centre, lon of column 0's centre, dlat, dlon): ETOPO's global 15s
        # lattice unless a source on another lattice (GLO-30) says otherwise
        res = ETOPO["res_deg"]
        self.grid = grid or (-90 + (r0 + 0.5) * res, -180 + (c0 + 0.5) * res, res, res)
        self.meta = meta or ETOPO

    def diagonal_cuts(self):
        """{(i, j): "ad" | "bc"} for each lattice square (corners a = (i, j), b = (i, j+1),
        c = (i+1, j), d = (i+1, j+1)) whose diagonal the raw cells drain along (D8) and whose
        bilinear surface along that diagonal rises over both its ends."""
        if self._cuts is not None:
            return self._cuts
        import heapq
        v, nr, nc = self.v, self.nr, self.nc
        # a priority flood from the box's edge with 8 neighbours (Barnes, Lehman & Mulla 2014):
        # each cell's parent is the neighbour the flood reached it from, so following parents
        # is the way the raw cells drain out, a pit's spill over its lowest rim cell included
        recv = [None] * (nr * nc)
        seen = [i in (0, nr - 1) or j in (0, nc - 1) for i in range(nr) for j in range(nc)]
        fill = list(v)
        heap = [(fill[k], k) for k in range(nr * nc) if seen[k]]
        heapq.heapify(heap)
        while heap:
            h, k = heapq.heappop(heap)
            i, j = divmod(k, nc)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    ii, jj = i + di, j + dj
                    if (di or dj) and 0 <= ii < nr and 0 <= jj < nc and not seen[ii * nc + jj]:
                        q = ii * nc + jj
                        seen[q], recv[q] = True, k
                        fill[q] = max(fill[q], h)
                        heapq.heappush(heap, (fill[q], q))
        cuts = {}
        for i in range(nr - 1):
            for j in range(nc - 1):
                ia, ib, ic, id_ = i * nc + j, i * nc + j + 1, (i + 1) * nc + j, (i + 1) * nc + j + 1
                for kind, p, q, r, s in (("ad", ia, id_, ib, ic), ("bc", ib, ic, ia, id_)):
                    if recv[p] != q and recv[q] != p:
                        continue
                    a, d, bc = v[p], v[q], v[r] + v[s]
                    if min(a, d) <= -DATUM_OFFSET_M:
                        # water under the period's sea needs no way out, and a cut there would
                        # breach a land bridge between two diagonal stretches of sea
                        # (an isle off a Yucatán Channel harbour)
                        continue
                    # along the diagonal, bilinear is a + (bc - 2a) t + (a + d - bc) t^2
                    k1, k2 = bc - 2 * a, a + d - bc
                    t = -k1 / (2 * k2) if k2 < 0 else None
                    if t is not None and 0 < t < 1 and a + k1 * t + k2 * t * t > max(a, d) + 1e-6:
                        cuts[(i, j)] = kind
        self._cuts = cuts
        return cuts

    def centre(self, i, j):
        """(lat, lon) of cell (i, j)'s centre. ETOPO keeps its original global-index expression,
        bit for bit, so the ground every scene already builds is unchanged."""
        if self.meta is ETOPO:
            res = ETOPO["res_deg"]
            return -90 + (self.r0 + i + 0.5) * res, -180 + (self.c0 + j + 0.5) * res
        la0, lo0, dla, dlo = self.grid
        return la0 + i * dla, lo0 + j * dlo

    def at(self, lat, lon):
        la0, lo0, dla, dlo = self.grid
        if self.meta is ETOPO:                    # the global 15s lattice's own index arithmetic
            res = ETOPO["res_deg"]
            fr = (lat + 90.0) / res - 0.5 - self.r0
            fc = (lon + 180.0) / res - 0.5 - self.c0
        else:
            fr = (lat - la0) / dla
            fc = (lon - lo0) / dlo
        i = min(max(int(math.floor(fr)), 0), self.nr - 2)
        j = min(max(int(math.floor(fc)), 0), self.nc - 2)
        if fr < -1e-6 or fc < -1e-6 or fr > self.nr - 1 + 1e-6 or fc > self.nc - 1 + 1e-6:
            raise ValueError("(%.5f, %.5f) is outside the fetched DEM box" % (lat, lon))
        tr, tc = fr - i, fc - j
        v = self.v
        a, b = v[i * self.nc + j], v[i * self.nc + j + 1]
        c, d = v[(i + 1) * self.nc + j], v[(i + 1) * self.nc + j + 1]
        z = (a * (1 - tc) + b * tc) * (1 - tr) + (c * (1 - tc) + d * tc) * tr
        kind = self.drain and self.diagonal_cuts().get((i, j))
        if kind:
            if kind == "bc":                      # mirror the square so b-c is the a-d diagonal
                a, b, c, d, tc = b, a, d, c, 1 - tc
            off = abs(tr - tc) / DIAGONAL_CUT_WIDTH
            if off < 1:
                # min(tr, tc) * (1 - max(tr, tc)) is t(1 - t) on the diagonal, where bilinear
                # stands (b + c - a - d) t(1 - t) over the straight line a-d, and it is zero on
                # every edge of the square. The valley's floor is flat out to half its width,
                # so a grid sampled across it still finds the floor
                s = max(0.0, 2.0 * off - 1.0)
                w = 1.0 - s * s * (3.0 - 2.0 * s)
                z -= (b + c - a - d) * min(tr, tc) * (1 - max(tr, tc)) * w
        return z

    def z(self, lat, lon):
        return self.at(lat, lon) + DATUM_OFFSET_M

    def bounds(self):
        (la0, lo0), (la1, lo1) = self.centre(0, 0), self.centre(self.nr - 1, self.nc - 1)
        return (la0, la1, lo0, lo1)


def _cached_get(url, cache, fetch):
    """The raw bytes for ``url``: from the cache when its sidecar's sha256 still matches,
    otherwise fetched, written, and hashed. Returns (bytes, source record)."""
    import hashlib
    import json
    key = hashlib.sha1(url.encode()).hexdigest()[:16]
    raw, side = os.path.join(cache, key + ".raw"), os.path.join(cache, key + ".json")
    if os.path.exists(raw) and os.path.exists(side):
        with open(raw, "rb") as fh:
            data = fh.read()
        with open(side) as fh:
            meta = json.load(fh)
        if meta.get("url") == url and meta.get("sha256") == _sha256(data):
            return data, dict(meta, cache=raw)
    data = fetch(url)
    os.makedirs(cache, exist_ok=True)
    meta = {"url": url, "sha256": _sha256(data), "bytes": len(data),
            "fetched": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())}
    with open(raw + ".tmp", "wb") as fh:
        fh.write(data)
    os.replace(raw + ".tmp", raw)
    with open(side, "w") as fh:
        json.dump(meta, fh, indent=1)
    return data, dict(meta, cache=raw)


def dem_box(lat0, lat1, lon0, lon1, cache=None, fetch=None, sources=("erddap", "thredds")):
    """Fetch (or read from the cache) the ETOPO 2022 15s cells whose centres cover the box,
    plus one cell all round so the edges interpolate. ``fetch(url) -> bytes`` is injectable
    for tests; a source that raises is skipped for the next. Returns a Dem."""
    cache = cache or dem_cache_dir()
    fetch = fetch or _http_get
    r0, r1 = _row(min(lat0, lat1)) - 1, _row(max(lat0, lat1)) + 2
    c0, c1 = _col(min(lon0, lon1)) - 1, _col(max(lon0, lon1)) + 2
    errors = []

    def offline(url):
        raise OSError("not cached")

    # every source's cache first, so a box once fetched never touches the network again,
    # whichever host answered it; then the network, in the sources' order
    for src, get in [(s, offline) for s in sources] + [(s, fetch) for s in sources]:
        try:
            got, recs = {}, []
            urls = [_erddap_url(r0, r1, c0, c1)] if src == "erddap" else _thredds_requests(r0, r1, c0, c1)
            for url in urls:
                data, rec = _cached_get(url, cache, get)
                got.update(_parse_erddap_csv(data) if src == "erddap" else _parse_dods_ascii(data))
                recs.append(rec)
            res = ETOPO["res_deg"]
            nr, nc = r1 - r0 + 1, c1 - c0 + 1
            grid = {(_row(la + res / 2), _col(lo + res / 2)): z for (la, lo), z in got.items()}
            vals = []
            for i in range(nr):
                for j in range(nc):
                    z = grid.get((r0 + i, c0 + j))
                    if z is None:
                        raise ValueError("cell (%d, %d) missing from %s" % (r0 + i, c0 + j, src))
                    vals.append(z)
            return Dem(r0, c0, nr, nc, vals, recs)
        except Exception as ex:                     # noqa: BLE001 — try the next source
            if get is not offline:
                errors.append("%s: %s" % (src, ex))
    raise RuntimeError("no ETOPO 2022 source answered: " + "; ".join(errors))


# ── Copernicus GLO-30: the 30 m trial ─────────────────────────────────────
# The survey's §1 trial (docs/TOOLKIT_SURVEY_2026-12-27.md) named dem-stitcher, which needs
# rasterio; this host has GDAL's own Python bindings and no rasterio, and dem-stitcher's
# GLO-30 path is only "fetch the 1x1 degree COG tiles from the open AWS bucket and read
# them", so this does that directly, behind the same sha256 cache as ETOPO. Each tile's hash
# is PINNED below: a tile whose bytes differ from its pin is refused, never used, so a scene
# built on GLO-30 is reproducible byte for byte. An unpinned tile is refused too, until its
# hash is added here on purpose.
#
# Two caveats that decide where it can stand. It is a SURFACE model (TanDEM-X radar, 2011-15):
# roofs, crowns and monuments are in it, which ETOPO's 450 m cells mostly average away. And it
# is the modern landscape, like ETOPO. Vertical datum EGM2008, as ETOPO, so the -65 m period
# datum applies unchanged. Licence: free for any use with attribution (the Copernicus DEM
# licence, ESA); the attribution string is in GLO30["licence"].
GLO30 = {
    "dataset": "Copernicus DEM GLO-30 (2021 release)",
    "citekey": None,
    "doi": "10.5270/ESA-c5d3d65",
    "licence": ("Copernicus DEM licence: free, any use, attribution required — "
                "'produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus "
                "Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European "
                "Union and ESA; all rights reserved'"),
    "url": ("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_%s_DEM/"
            "Copernicus_DSM_COG_10_%s_DEM.tif"),
    "res_deg": 1.0 / 3600.0,
    "caveat": ("GLO-30 is a surface model of the modern landscape: buildings, trees and "
               "monuments stand in it (a trial source)"),
}
# tile name -> sha256 of the COG bytes the bucket served (fetched 2026-12-28)
GLO30_PINS = {
    "N29_00_E031_00": "88daaeb7722323e58aa9386fcd520fe6c46fcd6aacfffdb4025ab98bd0a77bc5",
    "N30_00_E031_00": "6c3d160e09942c9bf865e640ae2d21d436260c1929a3edb36c2bdea3bfb730b6",
}


def glo30_tile_name(lat_s, lon_w):
    """The tile whose SW corner is (lat_s, lon_w), whole degrees: N29_00_E031_00."""
    return "%s%02d_00_%s%03d_00" % ("N" if lat_s >= 0 else "S", abs(lat_s),
                                    "E" if lon_w >= 0 else "W", abs(lon_w))


def _glo30_read(path, lat0, lat1, lon0, lon1):
    """(lats, lons, rows) of the tile's samples inside the box, rows north first. GLO-30 is
    pixel-is-point: sample centres sit on whole arcseconds (gdalinfo's origin is half a pixel
    beyond the tile's NW corner)."""
    # raw bytes through ReadRaster, never ReadAsArray: the distro's osgeo.gdal_array is built
    # against NumPy 1.x and will not import beside NumPy 2 (the build host, 2026-12-28)
    from osgeo import gdal
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)      # GDAL 3.8's exceptions-default notice
        ds = gdal.Open(path)
    if ds is None:
        raise ValueError("GDAL cannot open %s" % path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    cx0, cy0 = x0 + dx / 2, y0 + dy / 2              # first sample's centre
    j0 = max(0, int(math.floor((lon0 - cx0) / dx)))
    j1 = min(ds.RasterXSize - 1, int(math.ceil((lon1 - cx0) / dx)))
    i0 = max(0, int(math.floor((lat1 - cy0) / dy)))   # dy < 0: north row first
    i1 = min(ds.RasterYSize - 1, int(math.ceil((lat0 - cy0) / dy)))
    if j1 < j0 or i1 < i0:
        return [], [], []
    w, h = j1 - j0 + 1, i1 - i0 + 1
    buf = array.array("f")
    buf.frombytes(ds.GetRasterBand(1).ReadRaster(j0, i0, w, h, buf_type=gdal.GDT_Float32))
    if sys.byteorder != "little":
        buf.byteswap()
    lats = [cy0 + (i0 + k) * dy for k in range(h)]
    lons = [cx0 + (j0 + k) * dx for k in range(w)]
    return lats, lons, [buf[k * w:(k + 1) * w].tolist() for k in range(h)]


def glo30_box(lat0, lat1, lon0, lon1, cache=None, fetch=None, stride=1, pins=None):
    """A Dem of Copernicus GLO-30 over the box (plus a margin), block-averaged ``stride`` x
    ``stride`` (1 keeps the native 1 arcsecond). Every tile comes through the sha256 cache
    and must match its pin in ``pins`` (default GLO30_PINS). Below 50 degrees latitude only:
    above it the tiles widen in longitude, which this does not stitch."""
    import numpy as np
    pins = GLO30_PINS if pins is None else pins
    cache = cache or os.path.join(os.path.dirname(dem_cache_dir()), "glo30")
    fetch = fetch or (lambda url: _http_get(url, timeout=300))
    if max(abs(lat0), abs(lat1)) >= 50:
        raise ValueError("glo30_box stitches tiles below 50 degrees latitude only")
    res = GLO30["res_deg"]
    m = res * (stride + 1)
    la0, la1, lo0, lo1 = min(lat0, lat1) - m, max(lat0, lat1) + m, min(lon0, lon1) - m, max(lon0, lon1) + m
    # global sample indices: centre lat = ia * res, lon = ja * res
    ia0, ia1 = int(math.floor(la0 / res)), int(math.ceil(la1 / res))
    ja0, ja1 = int(math.floor(lo0 / res)), int(math.ceil(lo1 / res))
    full = np.full((ia1 - ia0 + 1, ja1 - ja0 + 1), np.nan)
    recs = []
    for ts in range(int(math.floor(la0)), int(math.floor(la1)) + 1):
        for tw in range(int(math.floor(lo0)), int(math.floor(lo1)) + 1):
            name = glo30_tile_name(ts, tw)
            url = GLO30["url"] % (name, name)
            data, rec = _cached_get(url, cache, fetch)
            if pins.get(name) != rec["sha256"]:
                raise ValueError("GLO-30 tile %s has sha256 %s, pinned %s: refusing it (pin it in "
                                 "GLO30_PINS on purpose, or restore the cached bytes)"
                                 % (name, rec["sha256"], pins.get(name)))
            recs.append(rec)
            lats, lons, rows = _glo30_read(rec["cache"], la0, la1, lo0, lo1)
            for la, row in zip(lats, rows):
                i = int(round(la / res)) - ia0
                if not 0 <= i < full.shape[0]:
                    continue
                for lo, v in zip(lons, row):
                    j = int(round(lo / res)) - ja0
                    if 0 <= j < full.shape[1]:
                        full[i, j] = v
    nr, nc = full.shape[0] // stride, full.shape[1] // stride
    blk = full[:nr * stride, :nc * stride].reshape(nr, stride, nc, stride).mean(axis=(1, 3))
    if np.isnan(blk).any():
        raise ValueError("GLO-30 left %d cells of the box empty" % int(np.isnan(blk).sum()))
    off = (stride - 1) / 2.0
    grid = ((ia0 + off) * res, (ja0 + off) * res, res * stride, res * stride)
    meta = dict(GLO30, detail_m=30.0 * stride,
                resolution="%d arc-second%s (GLO-30%s)" % (
                    stride, "" if stride == 1 else "s",
                    "" if stride == 1 else ", block mean of %dx%d samples" % (stride, stride)))
    return Dem(ia0, ja0, nr, nc, [float(v) for v in blk.ravel()], recs, grid=grid, meta=meta)


class DemGround:
    """A site's real ground in its own (e, n) metre frame. ``to_latlon(e, n)`` is the plan's
    own conversion, so the DEM lines up with the plan's pins. ``z(e, n)`` is the DEM on the
    period's datum, bilinear; ``lowpass(f)`` turns a plan surface into what a 15s cell would
    have recorded of it (cell means at the DEM's own centres, then the same bilinear), so
    ``f - lowpass(f)`` is the plan's detail under 450 m and nothing above it."""

    def __init__(self, to_latlon, e_range, n_range, pad_m=1000.0, source="etopo", **kw):
        """``source`` is "etopo" (ETOPO 2022 15s, every scene's ground) or "glo30" (Copernicus
        GLO-30, on trial: ``glo30_box``; ``stride`` in ``kw`` block-averages it)."""
        self.to_latlon = to_latlon
        corners = [to_latlon(e, n) for e in (e_range[0] - pad_m, e_range[1] + pad_m)
                   for n in (n_range[0] - pad_m, n_range[1] + pad_m)]
        lats, lons = [c[0] for c in corners], [c[1] for c in corners]
        box = glo30_box if source == "glo30" else dem_box
        self.dem = box(min(lats), max(lats), min(lons), max(lons), **kw)

    def z(self, e, n):
        return self.dem.z(*self.to_latlon(e, n))

    def lowpass(self, f, to_en, sub=8):
        """A Dem-shaped grid of ``f``'s cell means (``sub``×``sub`` samples a cell), sampled
        bilinearly like the DEM. ``to_en(lat, lon)`` is the plan's inverse conversion."""
        D = self.dem
        dla, dlo = D.grid[2], D.grid[3]           # == ETOPO res_deg on ETOPO, bit for bit
        vals = []
        for i in range(D.nr):
            for j in range(D.nc):
                lat, lon = D.centre(i, j)
                acc = 0.0
                for a in range(sub):
                    for b in range(sub):
                        acc += f(*to_en(lat + dla * ((a + 0.5) / sub - 0.5),
                                        lon + dlo * ((b + 0.5) / sub - 0.5)))
                vals.append(acc / (sub * sub))
        L = Dem(D.r0, D.c0, D.nr, D.nc, vals, [], drain=False, grid=D.grid, meta=D.meta)
        return lambda e, n: L.at(*self.to_latlon(e, n))

    def provenance(self, detail):
        return dem_provenance(self.dem, detail)


def dem_provenance(dem, detail):
    """The scene's provenance block for real ground. ``detail`` is the plan's own statement of
    what it generates under 450 m; a plan that stands on the DEM without one is refused."""
    m = dem.meta
    detail_m = m.get("detail_m", DEM_DETAIL_M)
    if not detail or not str(detail).strip():
        raise ValueError("a plan on the DEM must say what it generates below %d m" % detail_m)
    out = {"dataset": m["dataset"], "citekey": m.get("citekey"), "doi": m["doi"],
           "licence": m["licence"],
           "resolution": m.get("resolution", "15 arc-seconds (1/240 deg)"),
           "vertical": "EGM2008 metres; scene z = height + %g (the scene's sea)" % DATUM_OFFSET_M,
           "bounds_latlon": [round(x, 6) for x in dem.bounds()],
           "sources": [{k: s[k] for k in ("url", "sha256", "bytes") if k in s} for s in dem.sources],
           "below_%d_m" % detail_m: str(detail).strip()}
    if m.get("caveat"):
        out["caveat"] = m["caveat"]
    return out


# ── tracing a height line out of the DEM ────────────────────────────────
# One implementation of what six plans' retrace() each wrote: walk transects across the
# plan's frame, take where the ground crosses a height and holds it, smooth the crossings
# along the line, simplify to a tolerance. Callers pass ``z(x, y)`` (DemGround.z, already on
# the -65 m datum: never add 65) so the core knows nothing of any one place.

def rdp(pts, eps, vertical=False):
    """Ramer-Douglas-Peucker. ``vertical=False`` drops vertices within ``eps`` metres
    (perpendicular) of the simplified line; ``vertical=True`` measures the second coordinate's
    gap at the first's position (for a line that is a function y(x), as yucatan_karst's
    shore is). Iterative, so a long trace cannot hit the recursion limit."""
    pts = [tuple(p) for p in pts]
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i0, i1 = stack.pop()
        (ax, ay), (bx, by) = pts[i0], pts[i1]
        best, bi = -1.0, i0
        if vertical:
            for i in range(i0 + 1, i1):
                x, y = pts[i]
                d = abs(y - (ay + (by - ay) * (x - ax) / (bx - ax))) if bx != ax else abs(y - ay)
                if d > best:
                    best, bi = d, i
        else:
            n = math.hypot(bx - ax, by - ay) or 1e-9
            for i in range(i0 + 1, i1):
                x, y = pts[i]
                d = abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / n
                if d > best:
                    best, bi = d, i
        if best > eps:
            keep[bi] = True
            stack += [(i0, bi), (bi, i1)]
    return [p for p, k in zip(pts, keep) if k]


def first_crossing(z, level, across, start, stop, step, hold_m=0.0, below=False, interp=False):
    """Walk the line ``across`` = const from ``start`` to ``stop`` (either direction) in
    ``step`` metres; the position where z first reaches ``level`` (``below``: drops under it)
    and stays so for ``hold_m`` metres. ``z(along, across)``. None if it never does.
    ``interp`` refines the position linearly between the last sample short of the level and
    the first at it (a hold of 0 only)."""
    sign = 1.0 if stop >= start else -1.0
    n = int(abs(stop - start) / step + 1e-9)
    hit, run, prev = None, 0.0, None
    for i in range(n + 1):
        s = start + sign * step * i
        v = z(s, across)
        ok = v < level if below else v >= level
        if ok:
            if hit is None:
                hit = s
                if interp and prev is not None and v != prev[1]:
                    hit = prev[0] + (s - prev[0]) * (level - prev[1]) / (v - prev[1])
            run += step
            if run >= hold_m:
                return hit
        else:
            hit, run = None, 0.0
        prev = (s, v)
    return None


def smooth_crossings(raw, window_m, how="mean"):
    """``raw`` [(across, along|None)] sorted by across; each value replaced by the mean (or
    median, the upper one on an even count) of the non-None values within ``window_m`` of it."""
    keys = [k for k, v in raw if v is not None]
    vals = {k: v for k, v in raw if v is not None}
    out = []
    for k in keys:
        near = sorted(vals[j] for j in keys if abs(j - k) <= window_m + 1e-6)
        out.append((k, near[len(near) // 2] if how == "median" else sum(near) / len(near)))
    return out


def trace_line(z, level, across_range, along_range, across_step, along_step, hold_m=0.0,
               smooth_m=0.0, smooth="mean", tol_m=0.0, below=False, interp=False, vertical=False):
    """The line where the ground crosses ``level``, as one call.

    ``across_range`` is the span the transects are spaced over (every ``across_step``);
    ``along_range`` is each transect's (start, stop), so (stop < start) walks the other way.
    Transects run ``smooth_m`` beyond the span so its ends are smoothed on both sides, then
    the result is clipped back to it. Returns a dict: ``raw`` [(across, along|None)],
    ``smoothed`` [(across, along)], ``line`` (the DP-simplified smoothed, (across, along))."""
    a0, a1 = across_range
    n0 = -int(smooth_m // across_step) if across_step else 0
    k = n0
    raw = []
    while True:
        a = a0 + across_step * k
        if a > a1 + smooth_m + 1e-6:
            break
        raw.append((a, first_crossing(lambda s, c: z(s, c), level, a, along_range[0],
                                      along_range[1], along_step, hold_m, below, interp)))
        k += 1
    sm = smooth_crossings(raw, smooth_m, smooth) if smooth_m else [(a, v) for a, v in raw if v is not None]
    sm = [(a, v) for a, v in sm if a0 - 1e-6 <= a <= a1 + 1e-6]
    return {"raw": raw, "smoothed": sm, "line": rdp(sm, tol_m, vertical) if tol_m else sm}


def polyline_offsets(pts, plan):
    """Distance from each of ``pts`` to the nearest point on the polyline ``plan``."""
    out = []
    for px, py in pts:
        best = float("inf")
        for (ax, ay), (bx, by) in zip(plan, plan[1:]):
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy
            t = 0.0 if not L else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
            best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
        out.append(best)
    return out


# ── declared scene parameters ────────────────────────────────────────────────
#
# A scene declares the knobs a run may turn, each typed and bounded, so an agent learns what a
# scene can vary from `--params --json` instead of reading the driver (the pattern is bloodshot's
# FilmParams). `--set name=value` (repeatable) and `--params-json FILE` override them for one run.
# A name the scene does not declare, a value of the wrong type, one outside min..max or one not
# among the choices is refused (exit 2) before anything is built.
#
# There are two kinds of parameter. One with a ``spec`` path ("sun.elevation_deg") is a look
# knob: the scene builds as always and the override is written into OUT/**/spec.json afterwards
# (``apply_params``), so the driver needs no code for it. One without is a build knob
# (a scene's season, another's grid step), which the driver reads with ``pick``. Every scene
# gets the kit's look knobs from ``look_params`` and adds its own build knobs.
#
# A run with no override writes spec.json byte for byte as before. A run with one records
# {"params": {"set": {...}}} in the spec, which also moves a render runner's --resume fingerprint.

PARAM_TYPES = ("int", "float", "str", "choice", "color", "bool")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class ParamError(ValueError):
    pass


class Param:
    """One declared knob: name, type (int | float | str | choice | color | bool), default,
    min/max (int, float) or choices (choice), unit, help, and ``spec``, the dotted path in
    spec.json a look knob writes to (None for a build knob the driver reads itself)."""

    def __init__(self, name, type, default=None, min=None, max=None, choices=None, unit="",
                 help="", spec=None):
        if type not in PARAM_TYPES:
            raise ValueError("param %s: unknown type %r" % (name, type))
        if type == "choice" and not choices:
            raise ValueError("param %s: a choice needs choices" % name)
        self.name, self.type, self.default = name, type, default
        self.min, self.max = min, max
        self.choices = tuple(choices) if choices else None
        self.unit, self.help, self.spec = unit, help, spec

    def parse(self, raw):
        """The value ``raw`` (a string from --set, or a JSON value) means, validated."""
        t, v = self.type, raw
        try:
            if t == "int":
                if isinstance(v, bool) or (isinstance(v, float) and v != int(v)):
                    raise ValueError
                v = int(v.strip(), 10) if isinstance(v, str) else int(v)
            elif t == "float":
                if isinstance(v, bool):
                    raise ValueError
                v = float(v)
                if v != v or v in (float("inf"), float("-inf")):
                    raise ValueError
            elif t == "bool":
                if isinstance(v, str):
                    low = v.strip().lower()
                    if low not in ("true", "false", "1", "0", "yes", "no", "on", "off"):
                        raise ValueError
                    v = low in ("true", "1", "yes", "on")
                elif not isinstance(v, bool):
                    raise ValueError
            elif not isinstance(v, str):
                raise ValueError
        except (TypeError, ValueError):
            raise ParamError("%s: %r is not a%s %s" % (self.name, raw, "n" if t == "int" else "", t))
        if t == "color" and not _HEX.match(v):
            raise ParamError("%s: %r is not a #rrggbb colour" % (self.name, raw))
        if t == "choice" and v not in self.choices:
            raise ParamError("%s: %r is not one of %s" % (self.name, raw, ", ".join(self.choices)))
        unit = (" " + self.unit) if self.unit else ""
        if self.min is not None and v < self.min:
            raise ParamError("%s: %s is below the minimum %s%s" % (self.name, v, self.min, unit))
        if self.max is not None and v > self.max:
            raise ParamError("%s: %s is above the maximum %s%s" % (self.name, v, self.max, unit))
        return v

    def as_dict(self):
        d = {"name": self.name, "type": self.type, "default": self.default}
        if self.min is not None:
            d["min"] = self.min
        if self.max is not None:
            d["max"] = self.max
        if self.choices:
            d["choices"] = list(self.choices)
        d.update(unit=self.unit, kind="look" if self.spec else "build", help=self.help)
        if self.spec:
            d["spec"] = self.spec
        return d


def look_params(sun=None, world=None, samples=40):
    """The look knobs every site scene has, with this scene's own defaults where it states them
    (``sun``/``world`` are the scene's SUN/WORLD dicts; otherwise site_scene_blender.py's own
    fallbacks). Azimuth is in the spec's frame, as the scene's SUN holds it."""
    sun, world = sun or {}, world or {}
    return [
        Param("sun_elevation", "float", sun.get("elevation_deg"), -10.0, 90.0, unit="deg",
              help="the sun's height above the horizon", spec="sun.elevation_deg"),
        Param("sun_azimuth", "float", sun.get("azimuth_deg"), 0.0, 360.0, unit="deg",
              help="the sun's bearing, in the spec's frame", spec="sun.azimuth_deg"),
        Param("sun_energy", "float", sun.get("energy", 7.0), 0.0, 50.0, unit="W/m2",
              help="the sun lamp's strength", spec="sun.energy"),
        Param("sun_color", "color", sun.get("color", "#ffffff"),
              help="the sun lamp's colour", spec="sun.color"),
        Param("world_color", "color", world.get("color", "#c9d3d6"),
              help="the sky and haze colour", spec="world.color"),
        Param("world_strength", "float", world.get("strength", 0.35), 0.0, 5.0,
              help="the sky light's strength", spec="world.strength"),
        Param("samples", "int", samples, 1, 4096, unit="samples",
              help="render samples (a render runner's own --samples still wins)", spec="render.samples"),
    ]


class SceneParams:
    """A scene's declaration and one run's overrides: ``set`` holds the overridden knobs only,
    ``get`` any knob's value for this run."""

    def __init__(self, decl):
        self.decl = list(decl)
        self.by_name = {}
        for p in self.decl:
            if p.name in self.by_name:
                raise ValueError("param %s declared twice" % p.name)
            self.by_name[p.name] = p
        self.set = {}

    def listing(self):
        return [p.as_dict() for p in self.decl]

    def override(self, pairs=(), from_json=None):
        """Apply a --params-json mapping, then each 'name=value' of --set (later wins).
        Raises ParamError on any bad name or value, and keeps nothing on a refusal."""
        items = list((from_json or {}).items())
        for s in pairs:
            if "=" not in s:
                raise ParamError("--set %r: expected name=value" % s)
            k, v = s.split("=", 1)
            items.append((k.strip(), v.strip()))
        got = {}
        for k, v in items:
            p = self.by_name.get(k)
            if p is None:
                raise ParamError("unknown parameter %r (this scene has: %s)"
                                 % (k, ", ".join(self.by_name)))
            got[k] = p.parse(v)
        self.set = got
        return got

    def get(self, name):
        return self.set.get(name, self.by_name[name].default)

    def pick(self, name, flag_value, flag_default=None):
        """A build knob that an older flag also sets (--season, --step): the override if there
        is one, else the flag. Both given and different is refused."""
        if name in self.set:
            if flag_value not in (None, flag_default) and flag_value != self.set[name]:
                raise ParamError("%s: --set says %r but the flag says %r"
                                 % (name, self.set[name], flag_value))
            return self.set[name]
        if flag_value is not None and flag_value != flag_default:
            return self.by_name[name].parse(flag_value)
        return flag_value

    def spec_overrides(self):
        return {self.by_name[k].spec: v for k, v in self.set.items() if self.by_name[k].spec}


def add_params_args(ap):
    """--params, --set NAME=VALUE (repeatable), --params-json FILE, and --json (for --params)."""
    g = ap.add_argument_group("scene parameters")
    g.add_argument("--params", action="store_true",
                   help="list this scene's declared parameters and exit (--json for JSON)")
    g.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                   help="override one declared parameter for this run (repeatable)")
    g.add_argument("--params-json", metavar="FILE",
                   help="a JSON object {name: value} of overrides; --set wins over it")
    if not any("--json" in x.option_strings for x in ap._actions):
        g.add_argument("--json", action="store_true", help="with --params: print JSON")


def print_params(listing, as_json, place=""):
    if as_json:
        print(json.dumps({"place": place, "params": listing}, indent=1))
        return
    for d in listing:
        if "choices" in d:
            lim = "|".join(d["choices"])
        elif "min" in d or "max" in d:
            lim = "%s..%s" % (d.get("min", ""), d.get("max", ""))
        else:
            lim = ""
        print("%-15s %-6s %-5s default=%-10s %-14s %s%s" % (
            d["name"], d["type"], d["kind"], d["default"], lim,
            "[%s] " % d["unit"] if d["unit"] else "", d["help"]))


def scene_params(a, decl, place=""):
    """Handle the parsed args: --params lists and exits 0; a refused override exits 2.
    Returns the run's SceneParams."""
    P = SceneParams(decl)
    if getattr(a, "params", False):
        print_params(P.listing(), getattr(a, "json", False), place)
        sys.exit(0)
    try:
        doc = None
        if getattr(a, "params_json", None):
            with open(a.params_json, encoding="utf-8") as fh:
                doc = json.load(fh)
            if not isinstance(doc, dict):
                raise ParamError("--params-json %s: expected a JSON object" % a.params_json)
        P.override(getattr(a, "set", None) or (), doc)
    except (ParamError, OSError, ValueError) as e:
        print("params: refused: %s" % e, file=sys.stderr)
        sys.exit(2)
    if P.set:
        print("params: %s" % ", ".join("%s=%s" % kv for kv in sorted(P.set.items())))
    return P


def param_flag(P, name, flag_value, flag_default=None):
    """``P.pick`` for a driver: a conflict exits 2 like any other refusal."""
    try:
        return P.pick(name, flag_value, flag_default)
    except ParamError as e:
        print("params: refused: %s" % e, file=sys.stderr)
        sys.exit(2)


def apply_params(out_dir, P):
    """Write P's look overrides into every spec.json at most two levels under ``out_dir``
    (a reef island's before/after and Yucatán's parts each have one). Returns the files written; none
    when nothing was overridden, so a plain run's spec.json is untouched."""
    if not P.set:
        return []
    over = P.spec_overrides()
    done = []
    base = os.path.abspath(out_dir).rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(out_dir):
        if os.path.abspath(root).count(os.sep) - base >= 2:
            dirs[:] = []
        if "spec.json" not in files:
            continue
        path = os.path.join(root, "spec.json")
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
        for dotted, v in over.items():
            node = spec
            *head, leaf = dotted.split(".")
            for k in head:
                node = node.setdefault(k, {})
            node[leaf] = v
        spec["params"] = {"set": dict(sorted(P.set.items()))}
        with open(path, "w") as fh:
            json.dump(spec, fh)
        done.append(path)
    return sorted(done)


# ── a Poly Haven sky ──────────────────────────────────────────────────────
# A scene may offer pinned CC0 HDRIs from the caller's polyhaven_pins.json as a ``sky`` build
# knob. Its default is "flat", the scene's own world colour, so a plain run writes spec.json
# byte for byte as before and no look changes until palette picks a sky. A chosen sky is
# fetched (or read from the cache) through polyhaven.py, checked against its pinned
# sha256, copied into OUT/assets/ so the spec folder stays self-contained (render kit, farm),
# and named in world.hdri with its provenance; its "Powered by Poly Haven" credit goes into
# meta.notes and meta.credits.

SKY_FLAT = "flat"


def sky_param(skies, default=SKY_FLAT):
    """The ``sky`` knob: "flat" or one of ``skies`` (Poly Haven ids pinned at 1k)."""
    return Param("sky", "choice", default, choices=(SKY_FLAT,) + tuple(skies),
                 help="the sky: the scene's flat world colour, or a pinned Poly Haven CC0 HDRI")


def sky_spec(out_dir, asset_id, res="1k", rotation_deg=0.0, strength=1.0, fetch=None):
    """Fetch the pinned HDRI ``asset_id@res``, copy it into ``out_dir``/assets/ and return the
    world.hdri dict. ``fetch(key) -> asset record`` is injectable for tests."""
    if fetch is None:
        import polyhaven
        fetch = polyhaven.fetch_pinned
    rec = fetch("%s@%s" % (asset_id, res))
    rec.setdefault("source", "polyhaven")
    refuse_unlicensed(rec)
    if rec.get("kind") != "hdri" or len(rec.get("files") or ()) != 1:
        raise ValueError("%s@%s is not a single-file HDRI" % (asset_id, res))
    f = rec["files"][0]
    rel = os.path.join("assets", os.path.basename(f["name"]))
    dst = os.path.join(out_dir, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(f["path"], dst)
    return {"file": rel.replace(os.sep, "/"), "source": "polyhaven", "id": asset_id, "res": res,
            "url": f.get("url"), "sha256": f["sha256"], "licence": rec.get("licence"),
            "page": rec.get("page"), "credit": rec.get("credit"),
            "rotation_deg": rotation_deg, "strength": strength}


def apply_sky(out_dir, P, rotation_deg=0.0, strength=1.0, fetch=None):
    """Write the run's ``sky`` into every spec.json at most two levels under ``out_dir`` (as
    apply_params walks). Returns the files written; none when the sky is flat."""
    sky = P.get("sky") if "sky" in P.by_name else SKY_FLAT
    if sky == SKY_FLAT:
        return []
    done = []
    for root, path in _spec_files(out_dir):
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
        hdri = sky_spec(root, sky, rotation_deg=rotation_deg, strength=strength, fetch=fetch)
        spec.setdefault("world", {})["hdri"] = hdri
        meta = spec.setdefault("meta", {})
        if isinstance(meta.get("notes"), str):
            meta["notes"] = [meta["notes"]]
        meta.setdefault("notes", []).append(
            "Sky: %s, a CC0 HDRI fetched by polyhaven.py (sha256 %s). %s"
            % (sky, hdri["sha256"], hdri["credit"]))
        credits = meta.setdefault("credits", [])
        if hdri["credit"] not in credits:
            credits.append(hdri["credit"])
        with open(path, "w") as fh:
            json.dump(spec, fh)
        done.append(path)
    return sorted(done)


def _spec_files(out_dir):
    """(folder, spec.json path) for every spec.json at most two levels under ``out_dir``, the
    same walk apply_params does (a reef island's before/after and Yucatán's parts each have one)."""
    base = os.path.abspath(out_dir).rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(out_dir):
        if os.path.abspath(root).count(os.sep) - base >= 2:
            dirs[:] = []
        if "spec.json" in files:
            yield root, os.path.join(root, "spec.json")


def refuse_unlicensed(rec):
    """Raise ValueError when a fetched HDRI or material may not ship (meshes.py
    ``pinned_asset_problems``: licence, credit, a sha256 on every file)."""
    import meshes
    bad = meshes.pinned_asset_problems(rec)
    if bad:
        raise ValueError("; ".join(bad))


# ── a pinned CC0 material ────────────────────────────────────────────────────
# A scene may offer pinned PBR materials for one of its palette keys (a stone, a timber) as a
# ``pbr_<key>`` build knob. A choice is ``ambientcg:<id>@<res>-<format>``, a row of
# the caller's ambientcg_pins.json (ambientcg.py). The default is "flat", the
# palette's own colour (or its Voronoi stone), so a plain run writes spec.json byte for byte as
# before and no look changes until the scene author picks a material. A chosen one is fetched (or read
# from the cache), checked against its pins and its licence, its maps copied into OUT/assets/
# so the spec folder stays self-contained, and named in spec["pbr"][key] with its provenance
# and ``tile_m``, the metres one repeat covers. site_scene_blender.py projects the maps from
# world position, so a wall, a post and a deck share one grain and nothing needs UVs.

PBR_FLAT = "flat"
PBR_SOURCES = ("ambientcg",)


def pbr_param(key, materials, default=PBR_FLAT):
    """The ``pbr_<key>`` knob: "flat" or one of ``materials`` (``ambientcg:<pin key>``)."""
    for m in materials:
        if ":" not in m or m.split(":", 1)[0] not in PBR_SOURCES:
            raise ValueError("pbr_%s: %r is not <source>:<pin key> with source in %s"
                             % (key, m, ", ".join(PBR_SOURCES)))
    return Param("pbr_" + key, "choice", default, choices=(PBR_FLAT,) + tuple(materials),
                 help="the %s surface: the palette's flat colour, or a pinned CC0 PBR material "
                      "(ambientCG)" % key)


def pbr_spec(out_dir, choice, fetch=None):
    """Fetch the pinned material ``choice`` (``ambientcg:<pin key>``), copy its maps into
    ``out_dir``/assets/ and return the spec["pbr"][key] dict. ``fetch(pin key) -> record`` is
    injectable for tests."""
    source, key = choice.split(":", 1)
    if source not in PBR_SOURCES:
        raise ValueError("unknown material source %r" % source)
    if fetch is None:
        import ambientcg
        fetch = ambientcg.fetch_pinned
    rec = fetch(key)
    rec.setdefault("source", source)
    refuse_unlicensed(rec)
    roles = {f["role"]: f for f in rec.get("files") or ()}
    if "color" not in roles:
        raise ValueError("%s has no colour map" % choice)
    if not rec.get("tile_m") or rec["tile_m"] <= 0:
        raise ValueError("%s: the pin records no tile_m" % choice)
    maps = {}
    for role, f in sorted(roles.items()):
        rel = os.path.join("assets", os.path.basename(f["name"]))
        dst = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(f["path"], dst)
        maps[role] = {"file": rel.replace(os.sep, "/"), "sha256": f["sha256"]}
    return {"source": source, "id": rec["id"], "key": key, "maps": maps,
            "tile_m": rec["tile_m"], "licence": rec.get("licence"), "page": rec.get("page"),
            "credit": rec.get("credit")}


def apply_pbr(out_dir, P, fetch=None):
    """Write the run's ``pbr_<key>`` choices into every spec.json under ``out_dir`` (as
    apply_sky walks). Returns the files written; none when every material is flat."""
    chosen = {n[len("pbr_"):]: P.get(n) for n in sorted(P.by_name)
              if n.startswith("pbr_") and P.get(n) != PBR_FLAT}
    if not chosen:
        return []
    done = []
    for root, path in _spec_files(out_dir):
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
        meta = spec.setdefault("meta", {})
        if isinstance(meta.get("notes"), str):
            meta["notes"] = [meta["notes"]]
        credits = meta.setdefault("credits", [])
        for key, choice in chosen.items():
            m = pbr_spec(root, choice, fetch=fetch)
            spec.setdefault("pbr", {})[key] = m
            meta.setdefault("notes", []).append(
                "Material %s: %s, a CC0 PBR material fetched by ambientcg.py "
                "(%s), %.2f m a repeat. %s" % (key, choice, ", ".join(
                    "%s %s" % (r, v["sha256"][:12]) for r, v in sorted(m["maps"].items())),
                    m["tile_m"], m["credit"]))
            if m["credit"] not in credits:
                credits.append(m["credit"])
        with open(path, "w") as fh:
            json.dump(spec, fh)
        done.append(path)
    return sorted(done)


# ── running Blender ─────────────────────────────────────────────────────────────────────

def find_blender():
    """$BLENDER, else the macOS app, else `blender` on PATH (on the build host, a wrapper in
    ~/.local/bin that sets LD_LIBRARY_PATH for a portable 4.2 LTS). None if there is none."""
    env = os.environ.get("BLENDER")
    if env:
        return env if (os.path.exists(env) or shutil.which(env)) else None
    if os.path.exists(MAC_BLENDER):
        return MAC_BLENDER
    return shutil.which("blender")


def run_blender(out_dir, no_render=False, quiet=True):
    """blender -b --factory-startup -P site_scene_blender.py -- OUT. Returns the exit code."""
    exe = find_blender()
    if not exe:
        print("no Blender found (set BLENDER=)")
        return 1
    cmd = [exe, "-b", "--factory-startup", "-P", os.path.join(HERE, "site_scene_blender.py"),
           "--", out_dir] + (["--no-render"] if no_render else [])
    env = dict(os.environ)
    if (sys.platform.startswith("linux") and not env.get("DISPLAY")
            and not env.get("SITE_SCENE_ENGINE")):
        env["SITE_SCENE_ENGINE"] = "CYCLES"           # EEVEE needs a GPU display; Cycles CPU does not
    return subprocess.call(cmd, stdout=subprocess.DEVNULL if quiet else None, env=env)


def git_sha():
    """The commit stamp a spec's meta records: ``groundup <version>``, plus ``+ <commit>`` of the
    caller's git work tree when the cwd is in one. Never fails outside git."""
    import _version
    ver = _version.__version__
    caller = paths.git_commit()
    return "groundup %s" % ver + (" + %s" % caller if caller else "")


if __name__ == "__main__":
    print(__doc__)
    sys.exit(0)
