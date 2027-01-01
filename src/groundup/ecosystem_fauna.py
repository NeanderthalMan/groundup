#!/usr/bin/env python3
"""Horses and wolves on an ecosystem run: models 6 and 7 of the ecosystem layer.

The ecosystem layer (ecosystem_kit) leaves a site's plant communities, tree cover,
forage (AET on grass ground) and saturated ground on the erosion run's grid. This module reads
those and the erosion run's slope, drainage area and riparian mask, and derives, for horses
(wild bands and herded horses alike: the model draws no line between them):

    horse_quality   0..1 grazing quality: the cell's growing-season AET as a share of the
                    grid's grass AET, times a weight for its community (grass full, sedge flats
                    and carr edges less), times a slope factor that falls to nil at the slope
                    limit
    water_points    1 on each watering point: a water cell (saturated, riparian, or a channel
                    with a real catchment) that touches grazable ground at an approachable
                    slope, thinned to one point per spacing
    water_cost      least-cost distance to the nearest watering point (cost-metres) over a
                    cost surface of slope, canopy and bare rock
    water_m         the same path's length on the ground (m)
    horse_range     1 where quality clears the range threshold and the walk to water is within
                    the reach a band's home range allows
    horse_paths     how many of the daily grazing-to-water paths cross the cell: each grazing
                    centre (the best range cell in each block of the lattice) traced down its
                    least-cost path to the nearest watering point; where they converge, the
                    count rises and that is a trail

and for wolves:

    wolf_hunt       0..1 hunting score: open grazing within reach of cover (the wood edge,
                    on both sides of it), plus the paths' pinch points, where a trail runs
                    through narrow open ground between steep or wooded sides
    wolf_ground     1 where the score clears the threshold

Every number is in PARAMS with where it comes from: a caller's cited source, a citekey in
CITATIONS, or GENERATED where neither gives one. Where any of this lies on the ground is this model's output,
GENERATED and not canon.

numpy only (no scipy): the least-cost search is a heap Dijkstra on the 8-connected grid.
Arrays are [row, col] = [y, x] on the erosion run's grid, as in ecosystem_kit.
"""
import heapq
import json
import math
import os

try:
    import numpy as np
except ImportError:
    np = None

FAUNA_VERSION = 1
GEN = "GENERATED"

# key: (value, source). A source naming a citekey is real science; GENERATED is this model's.
PARAMS = {
    # horses: what they graze
    "graze_weight_steppe": (1.0, "crane-1997-habitat: grass is the horse's forage"),
    "graze_weight_meadow": (1.0, "crane-1997-habitat: bog/meadow habitats preferentially selected (weight GENERATED)"),
    "graze_weight_marsh": (0.6, "crane-1997-habitat: sedges (Carex) an important forage (weight GENERATED)"),
    "graze_weight_riparian": (0.4, "crane-1997-habitat: streamsides preferentially selected; under alder and willow "
                                   "canopy the grazing is thinner (weight GENERATED)"),
    "graze_weight_birch": (0.25, GEN + ": birch and scrub edges carry some grass"),
    "slope_easy_deg": (12.0, GEN + ": full grazing below this slope"),
    "slope_max_deg": (28.0, GEN + ": no grazing at or above this slope"),
    "range_quality_min": (0.3, GEN + ": the grazing quality a cell needs to count as range"),
    # horses: water
    "water_channel_m2": (1e6, GEN + ": drainage area at which a channel still holds water in autumn"),
    "water_min_ha": (0.5, GEN + ": a seep or wet flat smaller than this is not a watering place"),
    "water_spacing_m": (400.0, GEN + ": one watering point per this spacing along the water"),
    "reach_m": (round(math.sqrt(12e6 / math.pi)),
                "ganskopp-1986-habitat: feral horse home ranges average 12 km2 (minimum convex polygon); "
                "the reach is that circle's radius (the derivation is GENERATED)"),
    "water_l_per_kg_day": (0.0644, "groenendyk-1988-water: 64.4 ml/kg a day, total water intake"),
    "horse_mass_kg": (427.0, "groenendyk-1988-water: the study horses' mean mass (that a site's horses weigh "
                             "the same is GENERATED)"),
    "trips_per_day": (2, "ganskopp-1986-habitat: watering most intense in the first and last periods of daylight"),
    "daily_travel_km": (15.9, "hampson-2010-feral: GPS-collared feral horses, 15.9 +/- 1.9 km a day (8.1-28.3)"),
    "herd_head": (0, "the caller's herd: how many head the site waters (0: none given, no herd water figure)"),
    # paths
    "cost_slope_deg": (15.0, GEN + ": cost per metre is 1 + (slope / this)^2"),
    "cost_cover": (2.0, GEN + ": extra cost per metre under full canopy (0.75)"),
    "cost_water": (0.5, GEN + ": extra cost per metre through wet ground"),
    "impassable_deg": (38.0, GEN + ": no path over ground this steep, nor over bare rock and cliff"),
    "path_spacing_m": (400.0, GEN + ": one grazing centre per block of this size"),
    "trail_min": (3, GEN + ": paths a cell must carry to count as a trail"),
    # wolves
    "wolf_cover_min": (0.4, "vanduyne-2009-wolf: foal kills closer to forest, under more forest cover; "
                             "hebblewhite-2005-spatial: encounters 1.3x in pine forest, 4.1x less in grassland "
                             "(the canopy threshold is GENERATED)"),
    "wolf_wood_min_ha": (1.0, GEN + ": a stand smaller than this is not cover a wolf works from"),
    "wolf_edge_m": (200.0, "vanduyne-2009-wolf: kills nearer the forest (the distance is GENERATED); "
                           "the score falls from 1 at the edge to 0 at this distance"),
    "pinch_radius_m": (100.0, "kauffman-2007-landscape: landscape features make hunting grounds "
                              "(the radius is GENERATED)"),
    "pinch_open_max": (0.55, GEN + ": a trail cell is a pinch when less than this share of the ground "
                                   "around it is open and easy"),
    "wolf_min": (0.5, GEN + ": the hunting score that counts as hunting ground"),
}

CITATIONS = {
    "hampson-2010-feral": "Hampson, Zabek, Pollitt & Nock 2010, Distances travelled by feral horses in "
                          "'outback' Australia, Equine Veterinary Journal 42(s38):582-586, "
                          "doi:10.1111/j.2042-3306.2010.00203.x",
    "ganskopp-1986-habitat": "Ganskopp & Vavra 1986, Habitat use by feral horses in the northern sagebrush "
                             "steppe, Journal of Range Management 39(3):207-212, doi:10.2307/3899050",
    "groenendyk-1988-water": "Groenendyk, English & Abetz 1988, External balance of water and electrolytes in "
                             "the horse, Equine Veterinary Journal 20(3):189-193, "
                             "doi:10.1111/j.2042-3306.1988.tb01497.x",
    "crane-1997-habitat": "Crane, Smith & Reynolds 1997, Habitat selection patterns of feral horses in "
                          "southcentral Wyoming, Journal of Range Management 50(4):374-380, doi:10.2307/4003303",
    "vanduyne-2009-wolf": "van Duyne, Ras, de Vos, de Boer, Henkens & Usukhjargal 2009, Wolf predation among "
                          "reintroduced Przewalski horses in Hustai National Park, Mongolia, Journal of Wildlife "
                          "Management 73(6):836-843, doi:10.2193/2008-027",
    "hebblewhite-2005-spatial": "Hebblewhite, Merrill & McDonald 2005, Spatial decomposition of predation risk "
                                "using resource selection functions: an example in a wolf-elk predator-prey "
                                "system, Oikos 111(1):101-111, doi:10.1111/j.0030-1299.2005.13858.x",
    "kauffman-2007-landscape": "Kauffman, Varley, Smith, Stahler, MacNulty & Boyce 2007, Landscape heterogeneity "
                               "shapes predation in a newly restored predator-prey system, Ecology Letters "
                               "10(8):690-700, doi:10.1111/j.1461-0248.2007.01059.x",
}

FIELDS = ("horse_quality", "horse_range", "water_points", "water_cost", "water_m", "horse_paths",
          "wolf_hunt", "wolf_ground")


def defaults():
    return {k: v for k, (v, _) in PARAMS.items()}


# ── grid helpers ─────────────────────────────────────────────────────────────────────────

_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _dilate(m, n):
    m = m.copy()
    for _ in range(int(n)):
        q = np.pad(m, 1)
        m = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
             | q[:-2, :-2] | q[:-2, 2:] | q[2:, :-2] | q[2:, 2:])
    return m


def _box_mean(a, r):
    """Mean of ``a`` over a (2r+1)^2 box, edges padded by reflection."""
    r = int(r)
    if r < 1:
        return a.astype(np.float64)
    q = np.pad(a.astype(np.float64), r, mode="reflect")
    c = np.cumsum(np.cumsum(q, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s / float(k * k)


def _dilate4(m):
    q = np.pad(m, 1)
    return q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]


def _dist_to(mask, step, limit_m):
    """Metres to the nearest True cell, capped at limit_m: dilation alternating the 8- and
    4-neighbourhoods, so the rings are octagons (within ~8 % of true distance), not squares."""
    d = np.full(mask.shape, float(limit_m))
    d[mask] = 0.0
    m = mask.copy()
    for k in range(1, int(limit_m / step) + 1):
        m2 = _dilate(m, 1) if k % 2 else _dilate4(m)
        d[m2 & ~m] = k * step
        m = m2
    return d


def least_cost(cost, sources, step):
    """Multi-source Dijkstra on the 8-connected grid. ``cost`` is per metre (inf = impassable).
    Returns (cost-distance, ground length in metres, parent flat index or -1)."""
    ny, nx = cost.shape
    N = ny * nx
    flat = cost.ravel()
    dist = np.full(N, np.inf)
    length = np.full(N, np.inf)
    parent = np.full(N, -1, dtype=np.int64)
    heap = []
    for j, i in sources:
        k = j * nx + i
        dist[k] = 0.0
        length[k] = 0.0
        heap.append((0.0, k))
    heapq.heapify(heap)
    steps = [(dj, di, step * math.hypot(dj, di)) for dj, di in _NB]
    done = np.zeros(N, dtype=bool)
    while heap:
        d, k = heapq.heappop(heap)
        if done[k]:
            continue
        done[k] = True
        j, i = divmod(k, nx)
        ck = flat[k]
        for dj, di, L in steps:
            jj, ii = j + dj, i + di
            if 0 <= jj < ny and 0 <= ii < nx:
                kk = jj * nx + ii
                if done[kk]:
                    continue
                c = flat[kk]
                if not math.isfinite(c):
                    continue
                nd = d + 0.5 * (ck + c) * L
                if nd < dist[kk]:
                    dist[kk] = nd
                    length[kk] = length[k] + L
                    parent[kk] = k
                    heapq.heappush(heap, (nd, kk))
    return dist.reshape(ny, nx), length.reshape(ny, nx), parent


def _drop_small(m, n):
    """``m`` without its 8-connected pieces of fewer than ``n`` cells (erosion_kit's)."""
    import erosion_kit as EK
    return EK._drop_small(m, n)


def _thin(cells, score, spacing_cells):
    """Greedy: the best-scored cell, then the next best at least ``spacing_cells`` from every kept one."""
    order = sorted(cells, key=lambda c: (-score[c], c))
    kept = []
    s2 = spacing_cells * spacing_cells
    for c in order:
        if all((c[0] - k[0]) ** 2 + (c[1] - k[1]) ** 2 >= s2 for k in kept):
            kept.append(c)
    return kept


# ── the model ────────────────────────────────────────────────────────────────────────────

def run(er, eco, step, table, params=None, log=None):
    """``er``: the erosion arrays (slope, area, and whichever of riparian, channels, rock, cliff
    the run wrote). ``eco``: the ecosystem arrays (community, cover, aet, saturated). ``table``:
    the place's community table (ecosystem_kit.communities_of(place)). Returns FIELDS arrays plus
    ``points`` (watering points, (row, col)), ``paths`` (each a list of (row, col) from the
    grazing centre to its water), ``figures`` and ``params``."""
    log = log or (lambda s: None)
    p = defaults()
    p.update(params or {})
    slope = er["slope"]
    ny, nx = slope.shape
    code = eco["community"]
    key_of = {c["code"]: c["key"] for c in table}
    zeros = np.zeros_like(slope)
    bare = (er.get("rock", zeros) > 0.5) | (er.get("cliff", zeros) > 0.5)

    # 1. grazing quality
    weight = np.zeros_like(slope)
    for c, k in key_of.items():
        w = p.get("graze_weight_" + k)
        if w:
            weight[code == c] = w
    grass = np.isin(code, [c for c, k in key_of.items() if k in ("steppe", "meadow")])
    aet = eco["aet"]
    ref = float(np.percentile(aet[grass], 95)) if grass.any() else float(np.percentile(aet, 95)) or 1.0
    s_fac = np.clip((p["slope_max_deg"] - slope) / (p["slope_max_deg"] - p["slope_easy_deg"]), 0.0, 1.0)
    quality = np.clip(aet / (ref or 1.0), 0.0, 1.0) * weight * s_fac
    quality[bare] = 0.0
    log("grazing: %.0f%% of the grid grazable, AET reference %.0f mm (95th pct on grass)"
        % (100 * (quality > 0).mean(), ref))

    # 2. water and the watering points
    seep = (eco["saturated"] > 0.5) | (er.get("riparian", zeros) > 0.5)
    seep = _drop_small(seep, int(round(p["water_min_ha"] * 1e4 / (step * step))))
    wet = seep | (er["area"] >= p["water_channel_m2"])
    approach = (slope < p["slope_max_deg"]) & ~bare
    near_graze = _dilate((quality > 0) & approach, 1)
    access = wet & near_graze & approach
    cells = list(zip(*np.nonzero(access)))
    score = np.log10(np.maximum(er["area"], 1.0)) + 2.0 * eco["saturated"]
    pts = _thin(cells, score, max(1, int(round(p["water_spacing_m"] / step))))
    water_points = np.zeros_like(slope)
    for j, i in pts:
        water_points[j, i] = 1.0
    log("water: %.1f%% of the grid wet, %d watering points" % (100 * wet.mean(), len(pts)))

    # 3. the cost surface and the least-cost distance to water
    cost = 1.0 + (slope / p["cost_slope_deg"]) ** 2 + p["cost_cover"] * np.clip(eco["cover"] / 0.75, 0, 1) \
        + p["cost_water"] * wet
    cost[(slope >= p["impassable_deg"]) | bare] = np.inf
    for j, i in pts:
        cost[j, i] = min(cost[j, i], 1.0 + p["cost_water"]) if math.isfinite(cost[j, i]) else 1.0
    wcost, wlen, parent = least_cost(cost, pts, step)

    # 4. the range: good grazing within a band's reach of water
    rng_ = (quality >= p["range_quality_min"]) & (wlen <= p["reach_m"])
    log("range: %.0f ha" % (rng_.sum() * step * step / 1e4))

    # 5. the daily paths: each lattice block's best range cell, down to its water
    traffic = np.zeros_like(slope)
    paths = []
    b = max(1, int(round(p["path_spacing_m"] / step)))
    for j0 in range(0, ny, b):
        for i0 in range(0, nx, b):
            blk = np.where(rng_[j0:j0 + b, i0:i0 + b], quality[j0:j0 + b, i0:i0 + b], -1.0)
            if blk.max() < 0:
                continue
            dj, di = np.unravel_index(int(np.argmax(blk)), blk.shape)
            k = (j0 + dj) * nx + (i0 + di)
            if not math.isfinite(wcost.ravel()[k]):
                continue
            path = []
            while k >= 0:
                j, i = divmod(int(k), nx)
                path.append((j, i))
                traffic[j, i] += 1.0
                k = parent[k]
            paths.append(path)
    lengths = [float(wlen[pa[0]]) for pa in paths]
    trails = traffic >= p["trail_min"]
    log("paths: %d, one-way %.0f m median, %.0f m longest; trails (>= %d paths) %.1f km"
        % (len(paths), float(np.median(lengths)) if lengths else 0.0, max(lengths) if lengths else 0.0,
           p["trail_min"], trails.sum() * step / 1000.0))

    # 6. wolves: the wood edge against open grazing, and the trails' pinch points
    woods = _drop_small(eco["cover"] >= p["wolf_cover_min"],
                        int(round(p["wolf_wood_min_ha"] * 1e4 / (step * step))))
    d_wood = _dist_to(woods, step, p["wolf_edge_m"] * 2)
    d_range = _dist_to(rng_, step, p["wolf_edge_m"] * 2)
    edge_open = rng_ & (d_wood <= p["wolf_edge_m"])
    edge_wood = woods & (d_range <= p["wolf_edge_m"])
    edge = np.where(edge_open, 1.0 - d_wood / p["wolf_edge_m"], 0.0)
    edge = np.maximum(edge, np.where(edge_wood, 1.0 - d_range / p["wolf_edge_m"], 0.0))
    open_easy = (~woods) & (slope < p["slope_easy_deg"]) & ~bare
    share = _box_mean(open_easy, max(1, int(round(p["pinch_radius_m"] / step))))
    pinch = (traffic >= 1) & (share < p["pinch_open_max"])
    pinch_score = np.where(pinch, np.clip(0.6 + 0.1 * traffic, 0.0, 1.0), 0.0)
    hunt = np.clip(np.maximum(edge, pinch_score), 0.0, 1.0)
    ground = hunt >= p["wolf_min"]
    log("wolves: wood edge %.0f ha, pinch points on the paths %.0f ha, hunting ground %.0f ha"
        % ((edge_open | edge_wood).sum() * step * step / 1e4, pinch.sum() * step * step / 1e4,
           ground.sum() * step * step / 1e4))

    out = {"horse_quality": quality, "horse_range": rng_.astype(np.float64), "water_points": water_points,
           "water_cost": np.where(np.isfinite(wcost), wcost, -1.0),
           "water_m": np.where(np.isfinite(wlen), wlen, -1.0), "horse_paths": traffic,
           "wolf_hunt": hunt, "wolf_ground": ground.astype(np.float64),
           "points": pts, "paths": paths, "params": p, "lengths": lengths, "trails": trails, "pinch": pinch}
    out["figures"] = figures(out, step)
    return out


def figures(res, step, inside=None):
    """The run's headline numbers, each marked with how it was made; areas over the boolean
    ``inside`` when given (the scene's box), else the whole grid."""
    p, lengths, trails, pinch = res["params"], res["lengths"], res["trails"], res["pinch"]
    cell = step * step / 1e4
    m = (lambda a: a) if inside is None else (lambda a: a & inside)
    rng_ = res["horse_range"] > 0.5
    pts = res["points"]
    if inside is not None:                   # count what starts inside the box
        pts = [c for c in pts if inside[c]]
        lengths = [ln for ln, pa in zip(lengths, res["paths"]) if inside[pa[0]]]
    L = sorted(lengths)
    need_l = p["water_l_per_kg_day"] * p["horse_mass_kg"]
    f = {
        "horse_range_ha": round(float(m(rng_).sum()) * cell, 1),
        "wolf_ground_ha": round(float(m(res["wolf_ground"] > 0.5).sum()) * cell, 1),
        "pinch_ha": round(float(m(pinch).sum()) * cell, 1),
        "water_points": len(pts),
        "paths": len(L),
        "path_m_median": round(L[len(L) // 2], 0) if L else 0.0,
        "path_m_mean": round(sum(L) / len(L), 0) if L else 0.0,
        "path_m_max": round(L[-1], 0) if L else 0.0,
        "trail_km": round(float(m(trails).sum()) * step / 1000.0, 2),
        "water_l_per_head_day": round(need_l, 1),
        "herd_water_m3_day": round(need_l * p["herd_head"] / 1000.0, 0) if p["herd_head"] else None,
        "round_trips_km_max": round(2 * p["trips_per_day"] * (L[-1] if L else 0.0) / 1000.0, 2),
        "daily_travel_km": p["daily_travel_km"],
    }
    f["how"] = {
        "horse_range_ha": GEN + " (this model on the cited and generated inputs)",
        "water_points": GEN, "paths": GEN, "trail_km": GEN, "wolf_ground_ha": GEN, "pinch_ha": GEN,
        "water_l_per_head_day": "groenendyk-1988-water at the study horses' mass (GENERATED for the site's horses)",
        "herd_water_m3_day": "groenendyk-1988-water x herd_head (the caller's)",
        "round_trips_km_max": "the longest path x 2 ways x trips_per_day (ganskopp-1986-habitat); compare "
                              "daily_travel_km (hampson-2010-feral)",
    }
    return f


# ── on disk ──────────────────────────────────────────────────────────────────────────────

def write(out_dir, res, provenance=None, sources=None, notes=None):
    """Write FIELDS as float32 beside the ecosystem run and add a ``fauna`` block to its
    ecosystem.json (the rest of the manifest is left as it was). ``sources`` ({param: source})
    replaces PARAMS' source for a parameter the caller set; ``notes`` ({ref: text}) is the
    caller's own record of what it rests on, copied as it is."""
    import hashlib
    files = {}
    for name in FIELDS:
        b = np.ascontiguousarray(res[name], dtype="<f4").tobytes()
        fn = name + ".f32"
        with open(os.path.join(out_dir, fn), "wb") as fh:
            fh.write(b)
        files[name] = {"file": fn, "sha256": hashlib.sha256(b).hexdigest()}
    path = os.path.join(out_dir, "ecosystem.json")
    with open(path) as fh:
        man = json.load(fh)
    man["fauna"] = {"kit": FAUNA_VERSION, "fields": files,
                    "params": {k: res["params"][k] for k in PARAMS},
                    "sources": dict({k: s for k, (_, s) in PARAMS.items()}, **(sources or {})),
                    "figures": res["figures"], "notes": notes or {}, "citations": CITATIONS,
                    "water_points": [[int(j), int(i)] for j, i in res["points"]],
                    "note": "Where the ranges, water, paths and hunting ground lie is GENERATED by this model.",
                    "provenance": provenance or {}}
    with open(path, "w") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man["fauna"]


# ── guides: the same answer as geometry ──────────────────────────────────────────────────

def outlines(mask):
    """The closed rings round a boolean grid's true cells, as (row, col) cell corners: outer rings
    run anticlockwise seen with rows going up, holes clockwise. Straight runs keep only their
    ends. Cells that touch at a corner alone are separate, and a ring may touch itself there."""
    m = np.pad(np.asarray(mask, bool), 1)
    nxt = {}
    for j, i in zip(*np.nonzero(m)):
        j, i = int(j), int(i)
        for (dj, di), a, b in (((-1, 0), (j, i), (j, i + 1)), ((0, 1), (j, i + 1), (j + 1, i + 1)),
                               ((1, 0), (j + 1, i + 1), (j + 1, i)), ((0, -1), (j + 1, i), (j, i))):
            if not m[j + dj, i + di]:
                nxt.setdefault(a, []).append(b)
    rings = []
    while nxt:
        start = min(nxt)
        ring, at, came = [], start, None
        while True:
            outs = nxt[at]
            if came is not None and len(outs) > 1:          # a corner two cells share: turn left, staying on one
                d = (at[0] - came[0], at[1] - came[1])
                outs.sort(key=lambda b: (b[0] - at[0], b[1] - at[1]) != (d[1], -d[0]))
            b = outs.pop(0)
            if not outs:
                del nxt[at]
            ring.append(at)
            came, at = at, b
            if at == start:
                break
        n = len(ring)
        keep = [ring[k] for k in range(n)
                if (ring[k][0] - ring[k - 1][0], ring[k][1] - ring[k - 1][1])
                != (ring[(k + 1) % n][0] - ring[k][0], ring[(k + 1) % n][1] - ring[k][1])]
        rings.append([(j - 1, i - 1) for j, i in keep])
    return rings


def guides(res, step, x0, y0, to_en=None, height=None, min_ha=1.0):
    """The run as points, curves and polygons for whoever animates the animals. ``to_en(u, v)``
    gives the scene's east and north for the grid's own metres (default: the same), ``height(u, v)``
    the ground there (default 0). Patches under ``min_ha`` are left out of the ranges.

        paths     [{"points": [[e, n, z]...], "traffic": [...], "length_m"}] from grazing to water,
                  traffic being how many of the paths share each point
        water     [[e, n, z]...]
        ranges    {"horse_range" | "wolf_ground": [[[e, n, z]...]...]}, closed rings; a ring that
                  runs clockwise is a hole
        counts    of each, the same numbers ``figures`` gives
    """
    to_en, height = to_en or (lambda u, v: (u, v)), height or (lambda u, v: 0.0)

    def at(j, i):                                            # a cell's centre; x0, y0 is cell 0's
        u, v = x0 + i * step, y0 + j * step
        return [round(float(c), 3) for c in (*to_en(u, v), height(u, v))]
    few = int(math.ceil(min_ha * 1e4 / (step * step)))
    g = {"paths": [{"points": [at(j, i) for j, i in pa], "traffic": [int(res["horse_paths"][j, i]) for j, i in pa],
                    "length_m": round(ln, 1)} for pa, ln in zip(res["paths"], res["lengths"])],
         "water": [at(j, i) for j, i in res["points"]],
         "ranges": {k: [[at(j - 0.5, i - 0.5) for j, i in ring]
                        for ring in outlines(_drop_small(res[k] > 0.5, few))] for k in ("horse_range", "wolf_ground")}}
    g["counts"] = dict({k: len(v) for k, v in g["ranges"].items()}, paths=len(g["paths"]), water_points=len(g["water"]))
    return g


def write_guides(job_dir, spec, g, source):
    """Put ``guides`` into a site-kit job: JOB_DIR/guides.json, named by spec["guides"]. They are
    for reading (the USD export writes them as guide prims); nothing renders them."""
    import hashlib
    b = json.dumps(g, sort_keys=True).encode()
    with open(os.path.join(job_dir, "guides.json"), "wb") as fh:
        fh.write(b)
    spec["guides"] = {"file": "guides.json", "sha256": hashlib.sha256(b).hexdigest(), "counts": g["counts"],
                      "source": source}
    return spec["guides"]


# ── the sheet ────────────────────────────────────────────────────────────────────────────

def sheet(path, z, eco, res, step, table, title="", panel_px=640):
    """Three panels over the shaded community map: horse grazing quality and range with the
    watering points; the daily paths and trails; the wolves' hunting ground."""
    from PIL import Image, ImageDraw
    import erosion_kit as EK
    import ecosystem_kit as X
    hs = EK.hillshade(z, step, exag=2.0)
    base = X.community_rgb(eco["community"], table, hs) * 0.55 + 0.25
    ny, nx = z.shape

    def tint(rgb, mask, col, a):
        rgb = rgb.copy()
        rgb[mask] = rgb[mask] * (1 - a) + np.array(col) * a
        return rgb

    q = res["horse_quality"]
    rng_ = res["horse_range"] > 0.5
    p1 = base.copy()
    p1 = tint(p1, rng_, (0.95, 0.75, 0.2), 0.55)
    p1 = tint(p1, (q > 0) & ~rng_, (0.9, 0.85, 0.6), 0.25)
    p2 = tint(base, rng_, (0.95, 0.75, 0.2), 0.25)
    tr = res["horse_paths"]
    p2 = tint(p2, tr >= 1, (0.55, 0.25, 0.1), 0.6)
    p2 = tint(p2, tr >= res["params"]["trail_min"], (0.85, 0.1, 0.05), 0.95)
    p3 = tint(base, rng_, (0.95, 0.75, 0.2), 0.2)
    h = res["wolf_hunt"]
    p3 = tint(p3, h > 0, (0.55, 0.1, 0.55), 0.35)
    p3 = tint(p3, res["wolf_ground"] > 0.5, (0.75, 0.0, 0.6), 0.75)
    f = res["figures"]
    panels = [("horse range (gold) and other grazing (pale); watering points (blue): %.0f ha, %d points"
               % (f["horse_range_ha"], f["water_points"]), p1),
              ("daily paths to water (brown), trails >= %d paths (red): %d paths, median %.0f m, max %.0f m"
               % (res["params"]["trail_min"], f["paths"], f["path_m_median"], f["path_m_max"]), p2),
              ("wolf hunting ground (magenta): wood edge and path pinches, %.0f ha" % f["wolf_ground_ha"], p3)]
    sc = panel_px / max(nx, ny)
    ims = []
    for label, a in panels:
        im = Image.fromarray((np.clip(a[::-1], 0, 1) * 255).astype(np.uint8)).resize((int(nx * sc), int(ny * sc)))
        d = ImageDraw.Draw(im)
        for j, i in res["points"]:
            px, py = (i + 0.5) * sc, (ny - 1 - j + 0.5) * sc
            r = 3 if label.startswith("horse range") else 2
            d.ellipse((px - r, py - r, px + r, py + r), fill=(30, 90, 230), outline=(255, 255, 255))
        ims.append((label, im))
    w = max(i.size[0] for _, i in ims)
    hh = max(i.size[1] for _, i in ims)
    leg = 22 + 16 * len(table)
    W = len(ims) * (w + 8) + 8
    H = 30 + 22 + hh + 8 + leg + 18
    out = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((8, 8), title, fill=(235, 235, 235))
    for k, (label, im) in enumerate(ims):
        x = 8 + k * (w + 8)
        d.text((x, 34), label, fill=(220, 220, 220))
        out.paste(im, (x, 52))
    y = 52 + hh + 8
    d.text((8, y), "ground: the community map (ecosystem_kit), shaded. Where all of this lies is GENERATED, "
                   "not canon; inputs and their sources are in ecosystem.json's fauna block.", fill=(220, 220, 220))
    for k, cm in enumerate(table):
        yy = y + 20 + 16 * k
        d.rectangle((8, yy, 22, yy + 12), fill=tuple(int(255 * (0.55 * v + 0.25)) for v in cm["colour"]))
        d.text((30, yy), "%d  %s" % (cm["code"], cm["name"]), fill=(220, 220, 220))
    out.save(path)
    return path
