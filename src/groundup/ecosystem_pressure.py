#!/usr/bin/env python3
"""Woodland pressure on an ecosystem run: what people and horses left of the woods.

ecosystem_kit gives the woods nature would grow. A settlement with herds and a fuel-hungry
trade, worked for generations, would have grazed, coppiced and cut the woods near it. This
module turns each potential woodland cell into one of four states by how far it is from the
settlement and its paths:

    1 standing   the woods as the model grew them
    2 coppiced   broadleaf stools cut on a round for poles, wattle and firewood
    3 cut        felled and regrowing: stumps, slash, birch and scrub coming back
    4 pasture    cleared and grazed, or mown for hay
    0            not woodland (steppe, meadow, reed, rock, scree): the layer leaves it alone

"How far" is the walk, not the crow's line: a cost distance over the run's own ground by
Tobler's hiking function (Tobler 1993), averaged over the way out and the way back and given
in metres of flat walking, so a wood behind a steep ridge is further than one along the floor.
The walk starts from the plan's settlement rings, from its camps and from its paths, the
camps and paths with a head start that makes their reach shorter than the settlement's. A
smooth seeded noise roughens the bands' edges. Then:

    walk < pasture_m and slope < pasture_slope_deg   pasture
    walk < coppice_m                                 coppiced (cut, for a conifer: pine
                                                     does not coppice)
    walk < cut_m                                     cut
    beyond                                           standing

The plan's own ground wins over the bands: its ``pasture`` rings are pasture wherever they
reach, and its ``exempt`` rings stay standing as the plan draws them.

Every distance and threshold here is GENERATED, not canon, and ecosystem.json says so under
"pressure". Each default carries the reason it was chosen. A scene reads the state through
``state_at`` and draws coppice, cut-over and pasture with ``trees``/``ZONES``; proclib's ``coppice`` and ``stump`` plant
states are what those stand for once a scene can draw them.

numpy is needed to run it; ``state_at`` works on an EcoField in plain Python.
"""
import heapq
import json
import math
import os

try:
    import numpy as np
except ImportError:
    np = None

VERSION = 1

STANDING, COPPICED, CUT, PASTURE = 1, 2, 3, 4
STATE_NAMES = {0: "not woodland", STANDING: "standing", COPPICED: "coppiced", CUT: "cut", PASTURE: "pasture"}
STATE_RGB = {0: (0.16, 0.16, 0.16), STANDING: (0.13, 0.36, 0.15), COPPICED: (0.55, 0.62, 0.2),
             CUT: (0.72, 0.5, 0.3), PASTURE: (0.85, 0.82, 0.5)}
# proclib_states.STATES each pressured state stands for
PROCLIB_STATES = {COPPICED: "coppice", CUT: "stump"}

WOODLAND = ("oakwood", "pinewood", "birch", "riparian")   # ecosystem_kit community keys
CONIFER = ("pinewood",)

# (value, why). All GENERATED, not canon.
DEFAULTS = {
    "pasture_m": (900.0, "about ten minutes' walk out from the settlement: the near ground the "
                         "herds and the hay carts work daily (meadow within an hour)"),
    "coppice_m": (1800.0, "about twenty minutes: poles, wattle and kindling cut on a short round "
                          "and carried home on the back, from the steeper wooded slopes"),
    "cut_m": (2600.0, "about half an hour: building timber felled and dragged down, the ground "
                      "left to regrow; beyond it the woods stand, and the charcoal comes from the "
                      "plan's woods 8-30 km out"),
    "road_head_m": (600.0, "a road starts the walk this far 'out': it draws the cutting a third "
                           "as far either side as the vale does (pasture within ~300 m of a road)"),
    "camp_head_m": (300.0, "the traders' camp is seasonal: it grazes and burns, a little less "
                           "than the vale"),
    "pasture_slope_deg": (18.0, "horses graze and hay is mown on gentler ground; a steeper near "
                                "slope is coppiced instead"),
    "edge_noise_m": (300.0, "how far the bands' edges wander, so they read as worked ground and "
                            "not as rings"),
    "edge_noise_wavelength_m": (900.0, "the size of those wanders"),
    "seed": (23, "the noise's seed"),
}

CITATIONS = {
    "tobler1993": "Tobler 1993, Three presentations on geographical analysis and modeling: "
                  "non-isotropic geographic modeling, NCGIA Technical Report 93-1 (the hiking "
                  "function v = 6 exp(-3.5 |dh/dx + 0.05|) km/h)",
}


def params(over=None):
    p = {k: v[0] for k, v in DEFAULTS.items()}
    p.update(over or {})
    return p


# ── geometry on the grid ─────────────────────────────────────────────────────────────────

def inside_poly(x, y, ring):
    """Even-odd point-in-polygon over grids x, y."""
    m = np.zeros(x.shape, dtype=bool)
    n = len(ring)
    for k in range(n):
        (x1, y1), (x2, y2) = ring[k], ring[(k + 1) % n]
        if y1 == y2:
            continue
        hit = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
        m ^= hit
    return m


def dist_to_line(x, y, line):
    d = np.full(x.shape, np.inf)
    for (x1, y1), (x2, y2) in zip(line[:-1], line[1:]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy or 1e-9
        t = np.clip(((x - x1) * dx + (y - y1) * dy) / L2, 0.0, 1.0)
        d = np.minimum(d, np.hypot(x - x1 - t * dx, y - y1 - t * dy))
    return d


def smooth_noise(shape, step, wavelength, seed):
    """Seeded noise, -1..1, smoothed to about ``wavelength`` metres by repeated box blurs."""
    rng = np.random.default_rng(seed)
    a = rng.standard_normal(shape)
    r = max(1, int(round(wavelength / step / 4)))
    for _ in range(3):
        for ax in (0, 1):
            c = np.cumsum(np.pad(a, [(r + 1, r) if i == ax else (0, 0) for i in (0, 1)], mode="wrap"), axis=ax)
            hi = c.take(range(2 * r + 1, c.shape[ax]), axis=ax)
            lo = c.take(range(0, c.shape[ax] - 2 * r - 1), axis=ax)
            a = (hi - lo) / (2 * r + 1)
    s = a.std() or 1.0
    return np.clip(a / (2.0 * s), -1.0, 1.0)


# ── the walk ─────────────────────────────────────────────────────────────────────────────

V_FLAT = 6.0 * math.exp(-3.5 * 0.05)          # Tobler's speed on the flat, km/h (5.04)


def walk_distance(z, step, start):
    """Cost distance (flat-walking metres) from cells whose ``start`` is finite (their head
    start, m), over 8-neighbour moves costed by Tobler's hiking function on ``z``."""
    ny, nx = z.shape
    zf = z.ravel()
    dist = np.where(np.isfinite(start), start, np.inf).ravel().astype(np.float64)
    heap = [(float(dist[i]), int(i)) for i in np.flatnonzero(np.isfinite(dist))]
    heapq.heapify(heap)
    moves = [(dy, dx, step * math.hypot(dy, dx)) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
    vf, e = V_FLAT, math.exp
    D = dist.tolist()
    Z = zf.tolist()
    while heap:
        d, i = heapq.heappop(heap)
        if d > D[i]:
            continue
        j, k = divmod(i, nx)
        zi = Z[i]
        for dy, dx, L in moves:
            jj, kk = j + dy, k + dx
            if not (0 <= jj < ny and 0 <= kk < nx):
                continue
            n = jj * nx + kk
            s = (Z[n] - zi) / L
            c = L * 0.5 * (vf / (6.0 * e(-3.5 * abs(s + 0.05))) + vf / (6.0 * e(-3.5 * abs(-s + 0.05))))
            nd = d + c
            if nd < D[n]:
                D[n] = nd
                heapq.heappush(heap, (nd, n))
    return np.array(D).reshape(ny, nx)


# ── the plan's sources ───────────────────────────────────────────────────────────────────
# A place's plan comes from its site context: ``extra["pressure_plan"]``, a function returning
# {"settlement": [rings], "paths": [lines], "camps": [rings], "pasture": [rings],
#  "exempt": [rings], "sources": {key: source}} in the erosion run's own frame. The caller's
# plans live with its site contexts.

def plan_of(place):
    """The pressure plan of a context (or of a registered name), or None when it has none."""
    import site_context as SC
    f = SC.get(place).extra.get("pressure_plan")
    return f() if f else None


def _fill(x, y, polys):
    m = np.zeros(x.shape, dtype=bool)
    for ring in polys:
        m |= inside_poly(x, y, ring)
    return m


def apply(res, er, x0, y0, step, table, plan, over=None, log=None):
    """Per-cell state and walk distance over the ecosystem result ``res`` (ecosystem_kit.run)
    on the erosion fields ``er``. ``plan`` is plan_of(place) (or a test's own)."""
    log = log or (lambda s: None)
    p = params(over)
    z = er["z"]
    ny, nx = z.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    x, y = x0 + xx * step, y0 + yy * step
    start = np.full(z.shape, np.inf)
    start[_fill(x, y, plan.get("settlement", []))] = 0.0
    for ring in plan.get("camps", []):
        start = np.where(inside_poly(x, y, ring), np.minimum(start, p["camp_head_m"]), start)
    for line in plan.get("paths", []):
        start = np.where(dist_to_line(x, y, line) <= step * 0.75, np.minimum(start, p["road_head_m"]), start)
    if not np.isfinite(start).any():
        raise ValueError("ecosystem_pressure: no settlement, camp or path on the grid")
    walk = walk_distance(z, step, start)
    walk_n = walk + p["edge_noise_m"] * smooth_noise(z.shape, step, p["edge_noise_wavelength_m"], p["seed"])
    log("walk: %.0f m median, %.0f m max (flat-walking metres, Tobler)" % (np.median(walk), walk.max()))
    by_code = {c["code"]: c["key"] for c in table}
    code = res["community"].astype(int)
    keys = np.vectorize(lambda c: by_code.get(c, ""), otypes=[object])(code)
    wood = np.isin(keys, WOODLAND)
    conifer = np.isin(keys, CONIFER)
    slope = er["slope"]
    st = np.zeros(z.shape, dtype=np.int32)
    st[wood] = STANDING
    st[wood & (walk_n < p["cut_m"])] = CUT
    st[wood & (walk_n < p["coppice_m"]) & ~conifer] = COPPICED
    st[wood & (walk_n < p["pasture_m"]) & (slope < p["pasture_slope_deg"])] = PASTURE
    st[wood & _fill(x, y, plan.get("pasture", []))] = PASTURE
    st[wood & _fill(x, y, plan.get("exempt", []))] = STANDING
    return {"state": st.astype(np.float64), "walk": walk, "params": p, "plan": plan}


def areas(pr, res, step, table, inside=None):
    """{state name: ha} and {community name: {state name: ha}} over the grid (or ``inside``)."""
    cell = step * step / 1e4
    st = pr["state"] if inside is None else np.where(inside, pr["state"], -1)
    by_state = {STATE_NAMES[k]: round(float((st == k).sum()) * cell, 1) for k in (STANDING, COPPICED, CUT, PASTURE)}
    by_comm = {}
    for c in table:
        if c["key"] not in WOODLAND:
            continue
        m = res["community"] == c["code"]
        by_comm[c["name"]] = {STATE_NAMES[k]: round(float(((st == k) & m).sum()) * cell, 1)
                              for k in (STANDING, COPPICED, CUT, PASTURE)}
    return by_state, by_comm


def write(out_dir, pr, ha_state, ha_comm, place):
    """Add state.f32 and walk.f32 to an ecosystem run and a "pressure" block to its
    ecosystem.json. The run's other fields are left as they were."""
    import erosion_kit as EK
    path = os.path.join(out_dir, "ecosystem.json")
    with open(path) as fh:
        man = json.load(fh)
    for name, a in (("state", pr["state"]), ("walk", pr["walk"])):
        b = np.ascontiguousarray(a, dtype="<f4").tobytes()
        with open(os.path.join(out_dir, name + ".f32"), "wb") as fh:
            fh.write(b)
        man["fields"][name] = {"file": name + ".f32", "sha256": EK._sha(b)}
    plan = pr["plan"]
    man["pressure"] = {
        "version": VERSION, "place": getattr(place, "name", place),
        "status": "GENERATED, not canon: every distance, slope and noise figure below is this "
                  "model's, chosen for the reason given; none is in the caller's sources or the plan",
        "params": {k: {"value": pr["params"][k], "why": DEFAULTS[k][1], "status": "GENERATED"} for k in DEFAULTS},
        "states": {str(k): v for k, v in STATE_NAMES.items()},
        "proclib_states": {STATE_NAMES[k]: v for k, v in PROCLIB_STATES.items()},
        "woodland_communities": list(WOODLAND), "no_coppice": list(CONIFER),
        "walk": "cost distance by Tobler's hiking function, out and back averaged, in flat-walking metres",
        "sources": plan.get("sources", {}),
        "areas_ha_scene_box": ha_state, "areas_ha_by_community": ha_comm,
        "citations": CITATIONS,
    }
    with open(path, "w") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man


# ── reading it back, in plain Python (the scene) ─────────────────────────────────────────

def has_state(eco):
    return "state" in eco.data


def state_at(eco, x, y):
    """The state at the nearest cell of an EcoField loaded with the "state" field; 0 without it."""
    if "state" not in eco.data:
        return 0
    i = int(round((x - eco.x0) / eco.step))
    j = int(round((y - eco.y0) / eco.step))
    if not (0 <= i < eco.nx and 0 <= j < eco.ny):
        return 0
    return int(eco.data["state"][j * eco.nx + i])


# How a scene draws each state. Ground: the terrain zone that replaces the community's
# (in the reference scene's zone numbering, 11 damp meadow, 14 birch-and-scrub ground); coppice
# keeps the woods' own litter. Trees: coppice keeps the community's kinds as low regrowth on
# thinner cover; cut-over is birch and scrub coming back. GENERATED, illustrative.
ZONES = {CUT: 14, PASTURE: 11}
COPPICE_COVER, COPPICE_H = 0.8, (2.5, 6.0)
CUT_COVER = 0.25
CUT_TABLE = [("birch", 0.5, (1.5, 4.0)), ("scrub", 0.5, (1.0, 2.5))]
PASTURE_BUSH = ([("scrub", 0.8, (0.8, 2.0)), ("birch", 0.2, (2.0, 4.0))], 0.02)


def trees(state, table, cover):
    """(pick table, cover) for a woodland cell in ``state``; None for pasture (draw it as open
    ground with PASTURE_BUSH)."""
    if state == PASTURE:
        return None
    if state == COPPICED:
        return [(k, w, h if k == "scrub" else COPPICE_H) for k, w, h in table], cover * COPPICE_COVER
    if state == CUT:
        return CUT_TABLE, cover * CUT_COVER
    return table, cover


def scene_provenance(eco):
    p = dict(eco.man.get("pressure", {}))
    p["state_sha256"] = eco.man["fields"]["state"]["sha256"]
    p.pop("areas_ha_by_community", None)
    return p


# ── the sheet ────────────────────────────────────────────────────────────────────────────

def sheet(path, z, res, pr, step, table, title="", panel_px=520):
    """Before (the communities nature would grow), the state map, after (pasture drawn as the
    meadow's colour, cut-over as birch-and-scrub's) and the walk distance."""
    from PIL import Image, ImageDraw
    import ecosystem_kit as X
    import erosion_kit as EK
    hs = EK.hillshade(z, step, exag=2.0)
    st = pr["state"].astype(int)
    by_key = {c["key"]: c["code"] for c in table}
    after = res["community"].copy()
    after[st == PASTURE] = by_key.get("meadow", 0)
    after[st == CUT] = by_key.get("birch", 0)
    srgb = np.zeros(st.shape + (3,))
    for k, col in STATE_RGB.items():
        srgb[st == k] = col
    srgb = srgb * (0.55 + 0.45 * hs[..., None])
    p = pr["params"]
    panels = [("before: communities as nature grows them", X.community_rgb(res["community"], table, hs)),
              ("woodland state (GENERATED falloffs)", srgb),
              ("after: pasture as meadow, cut-over as birch/scrub", X.community_rgb(after, table, hs)),
              ("walk from the vale and roads (flat m, 0-%d)" % int(p["cut_m"] * 1.5),
               EK._img(pr["walk"], 0, p["cut_m"] * 1.5, "heat"))]
    ny, nx = z.shape
    ims = []
    for label, a in panels:
        if a.dtype != np.uint8:
            a = (np.clip(a[::-1], 0, 1) * 255).astype(np.uint8)
        im = Image.fromarray(a)
        sc = panel_px / max(nx, ny)
        ims.append((label, im.resize((int(nx * sc), int(ny * sc)))))
    w = max(i.size[0] for _, i in ims)
    h = max(i.size[1] for _, i in ims) + 22
    leg = ["%s  %s" % (STATE_NAMES[k], {STANDING: "", COPPICED: "(proclib coppice)", CUT: "(proclib stump)",
                                         PASTURE: ""}[k]) for k in (STANDING, COPPICED, CUT, PASTURE)]
    leg.append("falloffs (flat-walking m, GENERATED): pasture < %d (slope < %d deg), coppice < %d, cut < %d; "
               "road head start %d, camp %d, edge noise +-%d"
               % (p["pasture_m"], p["pasture_slope_deg"], p["coppice_m"], p["cut_m"], p["road_head_m"],
                  p["camp_head_m"], p["edge_noise_m"]))
    W = 2 * (w + 8) + 8
    H = 30 + 2 * (h + 8) + 22 + 16 * len(leg)
    out = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((8, 8), title, fill=(235, 235, 235))
    for k, (label, im) in enumerate(ims):
        r, c = divmod(k, 2)
        x, y = 8 + c * (w + 8), 30 + r * (h + 8)
        d.text((x, y + 4), label, fill=(220, 220, 220))
        out.paste(im, (x, y + 22))
    y = H - 16 * len(leg) - 8
    for k, line in enumerate(leg):
        if k < 4:
            col = STATE_RGB[(STANDING, COPPICED, CUT, PASTURE)[k]]
            d.rectangle((8, y + 16 * k, 22, y + 16 * k + 12), fill=tuple(int(255 * v) for v in col))
        d.text((30, y + 16 * k), line, fill=(220, 220, 220))
    out.save(path)
    return path
