#!/usr/bin/env python3
"""The ecosystem layer on an erosion run: sun, soil, water, plant communities.

An erosion run (erosion_kit) leaves a site's ground grown to 10 m detail plus its
masks: slope, curvature, drainage area, topographic wetness, rock, talus, deposition. This
module reads those and the site's climate and writes four physically grounded fields, then
one derived from them:

    1. insolation   potential clear-sky radiation on each cell's slope and aspect, as a ratio
                    to flat ground at the same latitude: the year's total and the growing
                    season's (sun positions from the site context's latitude and orbit:
                    obliquity, eccentricity and perihelion, so each
                    day's sun is weighted by its Earth-Sun distance; beam through a simple
                    transmittance, isotropic diffuse by sky view; no cast shadows in v1
                    unless run() is given ``horizon=``, ecosystem_shadow's horizon angles,
                    which drop the beam where the terrain hides the sun)
    2. soil depth   on convex ground, the steady state of exponential soil production against
                    diffusive transport (Heimsath et al. 1997): h = h0 ln(P0 / E), E the
                    lowering the run's own diffusivity gives that curvature; hollows carry the
                    hollow depth plus what the run deposited; exposed rock carries none, talus
                    a coarse skin. An engine that tracks soil (Landlab) is used as it is
    3. moisture     a monthly bucket water balance per cell (Thornthwaite PET scaled by the
                    cell's own growing-season insolation, snow held below 0 C and melted
                    above it, storage = soil depth x plant-available water), then TOPMODEL's
                    lateral redistribution by wetness index (Beven & Kirkby 1979): local
                    deficit D_i = D_bucket_i + m (mean TWI - TWI_i); saturated where D_i <= 0.
                    It also gives actual evapotranspiration (AET), the classic proxy for
                    primary production (Rosenzweig 1968), so grazing land has a number
    4. community    which plant community holds each cell: a suitability score per community
                    (trapezoid niches on moisture, soil depth, insolation and slope, plus the
                    rock and talus masks), the best one taken, then a cellular automaton that
                    lets a cell join its neighbours' community where it is nearly as suitable,
                    so stands come out as patches, not salt and pepper
    5. cover        tree canopy share of the cell (the community's typical cover times how
                    well it suits the cell); what the scene's scatter draws trees from

The place comes in as a site context (site_context.SiteContext, or the name of a registered
one): its latitude and orbit, its climate table and the plant communities it can
hold. Each community and each climate figure carries the caller's own source string, which this
module copies into ecosystem.json unread. Where each community grows inside the scene is this
model's, GENERATED. The caller supplies its places as site contexts (site_context.py).

numpy is needed to run a model; the scene side reads the result through EcoField (plain
Python), so a scene's spec still builds without numpy. Arrays are [row, col] = [y, x] on the
erosion run's own grid and frame (the plan's u, v for the first site).
"""
import json
import math
import os

try:
    import numpy as np
except ImportError:
    np = None

import erosion_kit as EK
import site_context as SC

KIT_VERSION = 1

CITATIONS = {
    "heimsath1997": "Heimsath, Dietrich, Nishiizumi & Finkel 1997, The soil production function and "
                    "landscape equilibrium, Nature 388:358-361, doi:10.1038/41056",
    "bevenkirkby1979": "Beven & Kirkby 1979, A physically based, variable contributing area model of "
                       "basin hydrology, Hydrological Sciences Bulletin 24(1):43-69, "
                       "doi:10.1080/02626667909491834",
    "thornthwaite1948": "Thornthwaite 1948, An approach toward a rational classification of climate, "
                        "Geographical Review 38(1):55-94, doi:10.2307/210739",
    "rosenzweig1968": "Rosenzweig 1968, Net primary productivity of terrestrial communities: prediction "
                      "from climatological data, American Naturalist 102(923):67-74, doi:10.1086/282523",
    "roering1999": "Roering, Kirchner & Dietrich 1999, Evidence for nonlinear, diffusive sediment "
                   "transport on hillslopes and implications for landscape morphology, Water Resources "
                   "Research 35(3):853-870, doi:10.1029/1998WR900090",
    "bergerloutre1991": "Berger & Loutre 1991, Insolation values for the climate of the last 10 million "
                        "years, Quaternary Science Reviews 10(4):297-317, doi:10.1016/0277-3791(91)90033-Q",
    "laskar2004": "Laskar, Robutel, Joutel, Gastineau, Correia & Levrard 2004, A long-term numerical "
                  "solution for the insolation quantities of the Earth, A&A 428:261-285, "
                  "doi:10.1051/0004-6361:20041335 (the orbit at 12,880 BP)",
    "vondrak2011": "Vondrak, Capitaine & Wallace 2011, New precession expressions, valid for long time "
                   "intervals, A&A 534:A22, doi:10.1051/0004-6361/201117274 (the obliquity at 12,880 BP)",
    "kopplean2011": "Kopp & Lean 2011, A new, lower value of total solar irradiance, GRL 38:L01706, "
                    "doi:10.1029/2010GL045777",
}

# ── climate, from the site context ───────────────────────────────────────────────────────
# A context's climate table: t_jan / t_jul are monthly means (C); p_mm the year's
# precipitation; p_summer how much more falls at the summer peak than the mean (0 = even);
# growing_months (first, last). Each is (value, source); a bare string is a note copied as it is.

# Where the precipitation comes from. "table" is the context's table as written. The
# two beyer2020 sources read Beyer et al. 2020 at the context's fixture (beyer2020.py):
# "beyer2020" takes its year's total and keeps the table's seasonal shape; "beyer2020-monthly"
# takes its twelve months as they are. Temperatures stay the table's in every source; Beyer's
# snapshots carry no Younger Dryas cooling (beyer2020.CAVEAT).
CLIMATE_SOURCES = ("table", "beyer2020", "beyer2020-monthly")


def _beyer(place):
    import beyer2020
    ctx = SC.get(place)
    if not ctx.beyer_fixture:
        raise ValueError("site %r has no Beyer 2020 fixture: use climate source 'table'" % ctx.name)
    return beyer2020.load(ctx.beyer_fixture)


def climate(place, source="table"):
    """The climate the model runs on: the context's table values, its orbit, its latitude (the
    table's own ``lat`` wins when it has one) and, for a beyer2020 source, Beyer's rainfall."""
    if source not in CLIMATE_SOURCES:
        raise ValueError("climate source %r: one of %s" % (source, ", ".join(CLIMATE_SOURCES)))
    ctx = SC.get(place)
    c = {k: v[0] for k, v in ctx.climate.items() if isinstance(v, tuple)}
    c["orbit"] = ctx.orbit                   # the one source for the tilt and the orbit
    if "lat" not in c:
        c["lat"] = ctx.lat
    c["source"] = source
    if source != "table":
        fx = _beyer(place)
        c["p_mm"] = fx["p_annual_mm"]
        if source == "beyer2020-monthly":
            c["p_monthly"] = list(fx["p_monthly_mm"])
    return c


def climate_sources(place, source="table"):
    s = {k: (v[1] if isinstance(v, tuple) else v) for k, v in SC.get(place).climate.items()}
    if source != "table":
        fx = _beyer(place)
        where = ("Beyer et al. 2020 [%s], 0.5 deg cell %.2f N %.2f E (%.1f km from the pin), "
                 "linear in time to %d BP; file sha256 %s; %s"
                 % (fx["source"]["citekey"], fx["cell"]["lat"], fx["cell"]["lon"],
                    fx["cell"]["km_from_point"], fx["years_bp"], fx["source"]["sha256"], fx["caveat"]))
        s["p_mm"] = where
        if source == "beyer2020-monthly":
            s["p_summer"] = "unused: the twelve months are Beyer's (p_monthly)"
            s["p_monthly"] = where
    return s


def communities_of(place):
    """The plant-community table of a context (or of a registered name)."""
    return SC.get(place).communities


# ── model parameters, each with why ──────────────────────────────────────────────────────

DEFAULTS = {
    # insolation
    "tau": 0.72,          # clear-sky beam transmittance at zenith (a typical continental figure)
    "diffuse": 0.18,      # diffuse share of zenith beam on a horizontal surface, clear sky
    "days": 24,           # days sampled across the year (every ~15 days)
    "hours": 48,          # half-hourly sun positions per day
    "s0_w_m2": 1361.0,    # total solar irradiance at mean distance (Kopp & Lean 2011); only the
                          # absolute flat-ground totals use it, the ratios do not
    # soil (Heimsath et al. 1997: P0 ~0.08 mm/yr, h0 ~0.5 m on the Tennessee Valley hillslopes)
    "p0_m_yr": 8e-5, "h0_m": 0.5, "rock_ratio": 2.0,   # rho_rock / rho_soil
    "soil_max_m": 2.5, "talus_soil_m": 0.15, "rock_soil_m": 0.02,
    "hill_scale_m": 40.0,    # curvature read at this wavelength: a hillslope's, not the grid's
    "crit_slope_deg": 38.0,  # Roering et al. 1999's critical slope, a soil-mantled hill's ~35-40 deg
    "hollow_m": 1.6,         # soil in a full hollow (colluvium ~1-2 m in Heimsath's hollows)
    "hollow_curv": 4e-3,     # concavity (1/m) at which a hollow is full
    "dep_share": 0.5,     # share of the run's deposition that counts as soil (the rest is gravel)
    # water
    "awc": 0.15,          # plant-available water per metre of soil (a loam's ~0.15 m/m)
    "awc_min_mm": 15.0,   # a thin skin still holds a little
    "melt_mm_c": 30.0,    # snowmelt per degree-month over 0 C (a degree-day factor ~1 mm/C/day)
    "spinup_years": 3,
    # TOPMODEL's recession parameter m, mm (decay of transmissivity with deficit). 25 mm put
    # reed beds in 8% of the first site's box, every flat gully bottom; 15 mm keeps them to ~2.5%
    "topmodel_m_mm": 15.0,
    # communities
    "ca_iters": 4, "ca_keep": 0.8, "seed": 7,
}


# ── 1. insolation ────────────────────────────────────────────────────────────────────────

def normals_en(z, step, u_axis_en):
    """Unit surface normals as (e, n, up), from a grid whose +x is the plan's +u (``u_axis_en``,
    a unit EN vector) and whose +y is +v, 90 degrees anticlockwise of it."""
    zy, zx = np.gradient(z, step)
    ue, un = u_axis_en
    ve, vn = -un, ue
    nx, ny, nz = -zx, -zy, np.ones_like(z)
    L = np.sqrt(nx * nx + ny * ny + 1.0)
    return (nx * ue + ny * ve) / L, (nx * un + ny * vn) / L, nz / L


def sun_positions(lat, orbit, days, hours, months=None):
    """[(s_e, s_n, s_up, flux)] for the sampled sun, above the horizon only. ``orbit`` is
    (obliquity, eccentricity, perihelion longitude), the context's; ``flux`` is that
    day's (a/r)^2, top-of-atmosphere irradiance over its mean-distance value. ``months``
    (first, last) keeps those months' days only, on the modern calendar (site_context.sun_on_day)."""
    phi = math.radians(lat)
    out = []
    for k in range(days):
        d = (k + 0.5) * 365.0 / days
        month = int(d / 365.0 * 12) + 1
        if months and not (months[0] <= month <= months[1]):
            continue
        dec_deg, _, flux = SC.sun_on_day(d, orbit)
        dec = math.radians(dec_deg)
        for h in range(hours):
            H = (h + 0.5) / hours * 2 * math.pi - math.pi
            se = -math.cos(dec) * math.sin(H)
            sn = math.sin(dec) * math.cos(phi) - math.cos(dec) * math.cos(H) * math.sin(phi)
            su = math.sin(dec) * math.sin(phi) + math.cos(dec) * math.cos(H) * math.cos(phi)
            if su > 0.01:
                out.append((se, sn, su, flux))
    return out


def insolation(z, step, lat, u_axis_en, p, months=None, horizon=None):
    """Potential clear-sky radiation on each cell as a ratio to flat ground (1 = as flat).
    ``horizon`` (ecosystem_shadow.horizon's dict, in the grid's frame) drops the beam where
    the terrain hides the sun; the ratio stays against open flat ground."""
    ne, nn, nu = normals_en(z, step, u_axis_en)
    sky = (1.0 + nu) / 2.0
    tot = np.zeros_like(z)
    flat = 0.0
    if horizon is not None:
        import ecosystem_shadow as SH
        ue, un = u_axis_en
        ve, vn = -un, ue
    for se, sn, su, f in sun_positions(lat, p["orbit"], p["days"], p["hours"], months):
        beam = p["tau"] ** (1.0 / su)
        direct = np.maximum(ne * se + nn * sn + nu * su, 0.0)
        if horizon is not None:
            direct = direct * SH.lit(horizon, se * ue + sn * un, se * ve + sn * vn,
                                     math.degrees(math.asin(min(su, 1.0))))
        tot += f * (beam * direct + p["diffuse"] * su * sky)
        flat += f * (beam * su + p["diffuse"] * su)
    return tot / flat


def flat_insolation_mj(lat, p, months=None):
    """Clear-sky radiation on flat ground at ``lat`` (MJ/m^2) over the year, or over
    ``months`` — the absolute figure the slope ratios are taken against. Plain Python."""
    dt = 365.0 / p["days"] * 86400.0 / p["hours"]
    return sum(f * p["s0_w_m2"] * (p["tau"] ** (1.0 / su) * su + p["diffuse"] * su) * dt
               for _, _, su, f in sun_positions(lat, p["orbit"], p["days"], p["hours"], months)) / 1e6


# ── 2. soil depth ────────────────────────────────────────────────────────────────────────

def soil_depth(er, p):
    if "soil_depth" in er:
        return np.clip(er["soil_depth"], 0.0, p["soil_max_m"])
    kd = er["params"]["kd"]
    step = er["_step"]
    # curvature at the hillslope's own scale, so the answer does not move with the grid
    curv = EK.laplacian(EK.lowpass(er["z"], step, p["hill_scale_m"]), step)
    # Roering et al. 1999: transport runs away near the critical slope, so soil thins there
    s = np.tan(np.radians(np.minimum(er["slope"], 89.0))) / math.tan(math.radians(p["crit_slope_deg"]))
    run = 1.0 / np.maximum(1.0 - s * s, 0.05)
    lower = np.maximum(-curv, 0.0) * kd * p["rock_ratio"] * run      # E on convex ground, m/yr
    h = p["h0_m"] * np.log(np.maximum(p["p0_m_yr"] / np.maximum(lower, 1e-12), 1.0))
    h = np.minimum(h, p["hollow_m"])
    # hollows and footslopes gather what the slopes above shed: the hollow depth, plus a share
    # of what the run deposited (capped: below ~2 m it is gravel and alluvium, not rooting soil)
    hol = np.clip(curv / p["hollow_curv"], 0.0, 1.0)
    h = np.maximum(h, hol * p["hollow_m"])
    h = h + np.minimum(p["dep_share"] * np.maximum(er.get("deposition", 0.0), 0.0), 1.0)
    h = h / run                                                    # and thin on the steep
    h = np.where(er["slope"] > 40.0, np.minimum(h, 0.2), h)          # nothing stays on a crag
    if "talus" in er:
        h = np.where(er["talus"] > 0.5, p["talus_soil_m"], h)
    for k in ("rock", "cliff"):
        if k in er:
            h = np.where(er[k] > 0.5, p["rock_soil_m"], h)
    return np.clip(h, 0.0, p["soil_max_m"])


# ── 3. water ─────────────────────────────────────────────────────────────────────────────

def monthly_climate(c):
    """Per month (1-12): mean T (a sine between January's and July's), precipitation (mm) with
    the summer peak, day length (h) at the latitude, Thornthwaite PET on flat ground (mm).
    Day length follows the context's orbit, whose eccentricity moves the solstices in the calendar;
    Thornthwaite itself has no radiation term (its temperatures carry the sun), so the orbit's
    distance reaches PET through the cells' insolation ratio in water_balance, not here."""
    T = [(c["t_jan"] + c["t_jul"]) / 2 - (c["t_jul"] - c["t_jan"]) / 2 * math.cos(2 * math.pi * (m - 1) / 12)
         for m in range(1, 13)]
    if c.get("p_monthly"):
        P = [float(x) for x in c["p_monthly"]]
    else:
        w = [1 + c["p_summer"] * math.cos(2 * math.pi * (m - 6.5) / 12) for m in range(1, 13)]
        P = [c["p_mm"] * x / sum(w) for x in w]
    phi = math.radians(c["lat"])
    N = []
    for m in range(1, 13):
        d = (m - 0.5) * 365.0 / 12
        dec = math.radians(SC.sun_on_day(d, c["orbit"])[0])
        x = max(-1.0, min(1.0, -math.tan(phi) * math.tan(dec)))
        N.append(24.0 / math.pi * math.acos(x))
    I = sum((t / 5.0) ** 1.514 for t in T if t > 0) or 1.0
    a = 6.75e-7 * I ** 3 - 7.71e-5 * I ** 2 + 1.792e-2 * I + 0.49239
    PET = [16.0 * (10.0 * t / I) ** a * (n / 12.0) * (30.4 / 30.0) if t > 0 else 0.0 for t, n in zip(T, N)]
    return {"T": T, "P": P, "daylen": N, "PET": PET}


def water_balance(soil, ins_grow, twi, mc, p, months):
    """Monthly bucket per cell, spun up; then TOPMODEL redistribution. Returns (moisture 0..1,
    saturated 0/1, AET mm over the growing season, deficit mm)."""
    awc = np.maximum(soil * p["awc"] * 1000.0, p["awc_min_mm"])
    S = awc.copy()
    snow = np.zeros_like(S)
    grow = range(months[0] - 1, months[1])
    for yr in range(p["spinup_years"] + 1):
        last = yr == p["spinup_years"]
        if last:
            aet = np.zeros_like(S)
            rel = np.zeros_like(S)
        for m in range(12):
            t, pr = mc["T"][m], mc["P"][m]
            if t <= 0:
                snow = snow + pr
                water = np.zeros_like(S)
            else:
                melt = np.minimum(snow, p["melt_mm_c"] * t)
                snow = snow - melt
                water = pr + melt
            pet = mc["PET"][m] * ins_grow
            S = S + water
            # actual ET falls off as the bucket dries (a linear stress below full)
            et = np.minimum(pet * np.clip(S / awc, 0.0, 1.0), S)
            S = np.minimum(S - et, awc)
            if last and m in grow:
                aet += et
                rel += S / awc
    rel /= len(grow)
    d_bucket = awc * (1.0 - rel)
    land = np.isfinite(twi)
    lam = float(np.mean(twi[land]))
    d = d_bucket + p["topmodel_m_mm"] * (lam - twi)
    sat = (d <= 0.0).astype(np.float64)
    moist = np.clip(1.0 - d / awc, 0.0, 1.0)
    return moist, sat, aet, d


# ── 4. communities ───────────────────────────────────────────────────────────────────────

def trap(x, a, b, c, d):
    """0 below a, rising to 1 at b, 1 to c, falling to 0 at d."""
    up = np.clip((x - a) / max(b - a, 1e-9), 0.0, 1.0)
    dn = np.clip((d - x) / max(d - c, 1e-9), 0.0, 1.0)
    return np.minimum(up, dn)


# Each community: code, key, name, source, its niche on moisture (W), soil depth (m), growing-season
# insolation ratio (sun) and slope (deg) as trapezoids, a prior weight, the tree canopy it
# carries, and its ground colour on the sheet. The tables are the site context's
# (site_context.FOREST_STEPPE is the generic one).


def suitability(comm, F):
    """One community's 0..1 suitability grid over the fields F."""
    if "mask" in comm:
        m = np.zeros_like(F["slope"])
        for k in (comm["mask"],) + (("cliff",) if comm["mask"] == "rock" else ()):
            if k in F:
                m = np.maximum(m, (F[k] > 0.5).astype(np.float64))
        return m * 3.0                                   # bare ground wins where it is bare
    s = trap(F["slope"], *comm["slope"])
    if comm.get("saturated"):
        return s * F["saturated"] * comm["prior"]
    s = s * trap(F["moisture"], *comm["W"]) * trap(F["soil"], *comm["soil"]) * trap(F["insolation_grow"], *comm["sun"])
    if "area_m2" in comm:
        s = s * np.clip(np.log10(np.maximum(F["area"], 1.0) / comm["area_m2"]) + 1.0, 0.0, 1.0)
    return s * comm["prior"]


def communities(F, table, p):
    """(community code grid, cover grid, the suitability stack)."""
    codes = np.array([c["code"] for c in table])
    S = np.stack([suitability(c, F) for c in table])
    best = S.argmax(0)
    rng = np.random.default_rng(p["seed"])
    ny, nx = best.shape
    for _ in range(p["ca_iters"]):
        # votes: each community's count among the 8 neighbours plus the cell itself twice
        votes = np.zeros_like(S)
        q = np.pad(best, 1, mode="edge")
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nb = q[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx]
                for k in range(len(table)):
                    votes[k] += (nb == k) * (2.0 if dy == dx == 0 else 1.0)
        votes += rng.random(votes.shape) * 0.5            # seeded tie-break
        cand = votes.argmax(0)
        own = np.take_along_axis(S, best[None], 0)[0]
        theirs = np.take_along_axis(S, cand[None], 0)[0]
        best = np.where((cand != best) & (theirs >= p["ca_keep"] * own) & (theirs > 0.05), cand, best)
    score = np.take_along_axis(S, best[None], 0)[0]
    code = np.where(score > 0.02, codes[best], 0)
    canopy = np.array([c.get("canopy", 0.0) for c in table])[best]
    prior = np.array([max(c.get("prior", 1.0), 1e-6) for c in table])[best]
    cover = np.where(code > 0, canopy * np.clip(score / prior, 0.0, 1.0), 0.0)
    return code.astype(np.float64), cover, S


# ── the whole model ──────────────────────────────────────────────────────────────────────

FIELDS = ("insolation", "insolation_grow", "soil", "moisture", "saturated", "aet", "deficit",
          "community", "cover", "forage")


def run(er, step, place, u_axis_en, params=None, log=None, climate_source="table", horizon=None):
    """``er`` is an erosion result: a dict of arrays (z, slope, curvature, area, wetness and
    whatever masks the run wrote) plus ``params`` (the run's). Returns a dict of FIELDS arrays
    plus ``climate``, ``monthly``, ``params``. ``climate_source`` is one of CLIMATE_SOURCES.
    ``horizon`` (ecosystem_shadow.horizon) casts the terrain's shadows on both insolation
    fields and so on everything downstream of them; None is v1, unshaded."""
    log = log or (lambda s: None)
    c = climate(place, climate_source)
    p = dict(DEFAULTS)
    p["orbit"] = c["orbit"]
    p.update(params or {})
    months = tuple(c["growing_months"])
    z = er["z"]
    out = {}
    out["insolation"] = insolation(z, step, c["lat"], u_axis_en, p, horizon=horizon)
    out["insolation_grow"] = insolation(z, step, c["lat"], u_axis_en, p, months=months, horizon=horizon)
    log("insolation: year %.2f-%.2f, growing season %.2f-%.2f of flat" % (
        np.percentile(out["insolation"], 1), np.percentile(out["insolation"], 99),
        np.percentile(out["insolation_grow"], 1), np.percentile(out["insolation_grow"], 99)))
    out["flat_mj"] = {"year": flat_insolation_mj(c["lat"], p), "grow": flat_insolation_mj(c["lat"], p, months)}
    log("insolation on flat ground (clear sky): year %.0f MJ/m2, growing season %.0f MJ/m2" % (
        out["flat_mj"]["year"], out["flat_mj"]["grow"]))
    out["soil"] = soil_depth(dict(er, _step=step), p)
    log("soil: median %.2f m, 90th %.2f m" % (np.median(out["soil"]), np.percentile(out["soil"], 90)))
    mc = monthly_climate(c)
    log("climate: lat %.2f, P %.0f mm, PET %.0f mm (flat)" % (c["lat"], sum(mc["P"]), sum(mc["PET"])))
    twi = er["wetness"]
    out["moisture"], out["saturated"], out["aet"], out["deficit"] = water_balance(
        out["soil"], out["insolation_grow"], twi, mc, p, months)
    log("moisture: median %.2f, saturated %.1f%%" % (np.median(out["moisture"]), 100 * out["saturated"].mean()))
    F = dict(er)
    F.update(out)
    table = communities_of(place)
    out["community"], out["cover"], _ = communities(F, table, p)
    grass = np.isin(out["community"], [c_["code"] for c_ in table if c_["key"] in ("steppe", "meadow")])
    out["forage"] = np.where(grass, out["aet"], 0.0)
    out["climate"] = c
    out["monthly"] = mc
    out["params"] = p
    return out


def areas(res, step, table, inside=None):
    """{community name: hectares} over the grid (or over the boolean ``inside``)."""
    cell = step * step / 1e4
    m = res["community"] if inside is None else np.where(inside, res["community"], -1)
    return {c["name"]: round(float((m == c["code"]).sum()) * cell, 1) for c in table}


# ── on disk, read back without numpy ─────────────────────────────────────────────────────

def write(out_dir, res, x0, y0, step, place, provenance):
    os.makedirs(out_dir, exist_ok=True)
    ny, nx = res["community"].shape
    files = {}
    for name in FIELDS:
        b = np.ascontiguousarray(res[name], dtype="<f4").tobytes()
        fn = name + ".f32"
        with open(os.path.join(out_dir, fn), "wb") as fh:
            fh.write(b)
        files[name] = {"file": fn, "sha256": EK._sha(b)}
    table = [{k: v for k, v in c.items() if k != "colour"} for c in communities_of(place)]
    man = {"kit": KIT_VERSION, "x0": x0, "y0": y0, "step": step, "nx": nx, "ny": ny,
           "place": SC.get(place).name,
           "fields": files, "params": res["params"], "climate": res["climate"],
           "flat_insolation_mj": res.get("flat_mj"),
           "climate_sources": climate_sources(place, res["climate"].get("source", "table")),
           "monthly": res["monthly"],
           "communities": table, "citations": CITATIONS, "provenance": provenance}
    with open(os.path.join(out_dir, "ecosystem.json"), "w") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man


class EcoField(EK.ErodedField):
    """An ecosystem run read back in plain Python: ``at(name, x, y)`` bilinear, ``code(x, y)``
    the community at the nearest cell (codes do not interpolate)."""

    MANIFEST = "ecosystem.json"

    def __init__(self, out_dir, fields=("community", "cover", "moisture")):
        EK.ErodedField.__init__(self, out_dir, fields=fields, manifest=self.MANIFEST)
        self.by_code = {c["code"]: c for c in self.man["communities"]}
        self.by_key = {c["key"]: c["code"] for c in self.man["communities"]}

    def code(self, x, y):
        i = int(round((x - self.x0) / self.step))
        j = int(round((y - self.y0) / self.step))
        if not (0 <= i < self.nx and 0 <= j < self.ny):
            return 0
        return int(self.data["community"][j * self.nx + i])

    def key(self, x, y):
        c = self.by_code.get(self.code(x, y))
        return c["key"] if c else None

    def provenance(self):
        m = self.man
        return {"ecosystem_kit": m["kit"], "place": m["place"], "climate": m["climate"],
                "climate_sources": m["climate_sources"], "params": m["params"],
                "community_sha256": m["fields"]["community"]["sha256"],
                "erosion": m["provenance"].get("erosion"), "citations": m["citations"]}


# ── the sheet ────────────────────────────────────────────────────────────────────────────

def community_rgb(code, table, shade=None):
    rgb = np.zeros(code.shape + (3,)) + 0.12
    for c in table:
        rgb[code == c["code"]] = c["colour"]
    if shade is not None:
        rgb = rgb * (0.55 + 0.45 * shade[..., None])
    return rgb


def sheet(path, z, res, step, table, title="", points=None, panel_px=520):
    """Hillshade, insolation, soil, moisture, AET, community map with legend, cover, and (with
    ``points``, [(x, y, rgb)] in the grid's frame) the scene's scatter drawn over the community
    map, so the sheet shows what the layer drove."""
    from PIL import Image, ImageDraw
    hs = EK.hillshade(z, step, exag=2.0)
    panels = [("hillshade", EK._img(hs, 0, 1)),
              ("insolation, growing season (ratio to flat)", EK._img(res["insolation_grow"], 0.6, 1.3, "heat")),
              ("soil depth (m, 0-1.5)", EK._img(res["soil"], 0, 1.5, "heat")),
              ("moisture (0 dry - 1 saturated)", EK._img(res["moisture"], 0, 1, "water")),
              ("AET, growing season (mm)", EK._img(res["aet"], None, None, "heat")),
              ("communities", community_rgb(res["community"], table, hs)),
              ("tree cover (0-0.75)", EK._img(res["cover"], 0, 0.75, "grey"))]
    if points is not None:
        base = community_rgb(res["community"], table, hs) * 0.7 + 0.3
        panels.append(("the scene's scatter on the communities (%d points)" % len(points), base))
    ims = []
    ny, nx = z.shape
    for label, a in panels:
        if a.dtype != np.uint8:                          # our own float RGB, not yet flipped
            a = (np.clip(a[::-1], 0, 1) * 255).astype(np.uint8)
        im = Image.fromarray(a)
        sc = panel_px / max(nx, ny)
        im = im.resize((int(nx * sc), int(ny * sc)))
        if label.startswith("the scene's scatter"):
            d = ImageDraw.Draw(im)
            for x, y, col in points:
                px, py = x / step * sc, (ny - 1 - y / step) * sc
                d.point((px, py), fill=tuple(int(255 * k) for k in col))
        ims.append((label, im))
    cols = 4
    w = max(i.size[0] for _, i in ims)
    h = max(i.size[1] for _, i in ims) + 22
    leg_h = 22 + 16 * len(table)
    W = cols * (w + 8) + 8
    H = 30 + ((len(ims) + cols - 1) // cols) * (h + 8) + leg_h
    out = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((8, 8), title, fill=(235, 235, 235))
    for k, (label, im) in enumerate(ims):
        r, c = divmod(k, cols)
        x, y = 8 + c * (w + 8), 30 + r * (h + 8)
        d.text((x, y + 4), label, fill=(220, 220, 220))
        out.paste(im, (x, y + 22))
    y = H - leg_h
    d.text((8, y + 2), "communities (where: GENERATED by this model; what: the source named in ecosystem.json)",
           fill=(220, 220, 220))
    for k, cm in enumerate(table):
        yy = y + 20 + 16 * k
        d.rectangle((8, yy, 22, yy + 12), fill=tuple(int(255 * v) for v in cm["colour"]))
        d.text((30, yy), "%d  %s" % (cm["code"], cm["name"]), fill=(220, 220, 220))
    out.save(path)
    return path
