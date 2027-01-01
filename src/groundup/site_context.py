"""The site context: everything a layer needs to know about a place, handed in by the caller.

The layers (erosion_kit, ecosystem_kit and the ones after them) know no place. A caller builds a
``SiteContext`` for its site and either passes it to a layer directly or ``register``s it, so a
layer given a place name can look it up. Nothing in this module or in the layers holds a
real place's figures; the one place defined here is ``bench``, the synthetic test ground.

The rule for every figure a context carries: a ``(value, source)`` pair, where ``source`` is a
free string the layers copy into their manifests unread. A caller that takes a figure from its
own canon cites it there; the layers never judge or rewrite it.

Fields:

    name          the key a layer's manifest records ("place")
    lat           latitude, degrees north
    orbit         (obliquity deg, eccentricity, perihelion longitude deg) for the sun
    climate       the climate table, {key: (value, source) | source string}; ecosystem_kit reads
                  t_jan, t_jul, p_mm, p_summer, growing_months and, if present, lat
    communities   the plant communities the site may hold (ecosystem_kit's table format)
    beyer_fixture the name of a committed Beyer et al. 2020 fixture (beyer2020.load), or None
    extra         anything else a later layer reads (a pressure plan, a frame), by key

Plain Python. ``sun_on_day`` is the solar geometry the ecosystem layer needs, kept here so no
layer imports a caller's own astronomy module.
"""

import math

VERNAL_EQUINOX_DOY = 79.0          # the modern calendar's March equinox, day of year (0 = 1 Jan)
TROPICAL_YEAR_DAYS = 365.2422


def sun_on_day(doy, orbit):
    """(solar declination deg, Sun ecliptic longitude deg, (a/r)^2) on day of year ``doy``
    (0 = 1 January, fractional), on a Keplerian orbit timed so the vernal equinox falls on
    VERNAL_EQUINOX_DOY, the modern calendar convention, which is what lets a month name mean the
    same season at any epoch. (a/r)^2 is the top-of-atmosphere flux over its mean-distance
    value. ``orbit`` is (obliquity deg, eccentricity, perihelion longitude deg)."""
    eps, e, varpi = orbit

    def mean_from_true(nu):
        E = 2.0 * math.atan(math.sqrt((1 - e) / (1 + e)) * math.tan(nu / 2.0))
        return E - e * math.sin(E)
    M = mean_from_true(math.radians(-varpi)) + 2 * math.pi * (doy - VERNAL_EQUINOX_DOY) / TROPICAL_YEAR_DAYS
    E = M
    for _ in range(8):
        E -= (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    nu = 2.0 * math.atan2(math.sqrt(1 + e) * math.sin(E / 2), math.sqrt(1 - e) * math.cos(E / 2))
    lam = (math.degrees(nu) + varpi) % 360.0
    dec = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(lam))))
    flux = ((1 + e * math.cos(nu)) / (1 - e * e)) ** 2
    return dec, lam, flux


class SiteContext:
    def __init__(self, name, lat, orbit, climate, communities, beyer_fixture=None, extra=None):
        self.name = name
        self.lat = float(lat)
        self.orbit = tuple(orbit)
        self.climate = climate
        self.communities = communities
        self.beyer_fixture = beyer_fixture
        self.extra = dict(extra or {})

    def __repr__(self):
        return "SiteContext(%r)" % (self.name,)


_REGISTRY = {}


def register(ctx):
    """Make ``ctx`` findable by name; returns it. A later registration of the same name wins."""
    _REGISTRY[ctx.name] = ctx
    return ctx


def get(place):
    """A SiteContext as given, or the registered one by name."""
    if isinstance(place, SiteContext):
        return place
    try:
        return _REGISTRY[place]
    except KeyError:
        raise KeyError("no site context %r: register one first (known: %s)"
                       % (place, ", ".join(sorted(_REGISTRY)) or "none")) from None


def names():
    return sorted(_REGISTRY)


MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def day_of_year(date):
    """Day of year (0 = 1 January) from "MM-DD" on the modern calendar, or a plain number."""
    if isinstance(date, (int, float)) and not isinstance(date, bool):
        if not 0 <= date < 366:
            raise ValueError("a day of the year runs from 0 to 365, not %r" % (date,))
        return float(date)
    try:
        month, day = (int(x) for x in str(date).split("-"))
    except ValueError:
        raise ValueError("a date is MM-DD or a day of the year, not %r" % (date,)) from None
    if not (1 <= month <= 12 and 1 <= day <= MONTH_DAYS[month - 1]):
        raise ValueError("no such date: %r" % (date,))
    return float(sum(MONTH_DAYS[:month - 1]) + day - 1)


def sun_at(lat, orbit, date, hour):
    """Where the sun stands at ``hour`` of local solar time (12 = it crosses the meridian) on
    ``date`` (day_of_year): azimuth_deg clockwise from north, elevation_deg (no refraction),
    declination_deg and flux, that day's (a/r)^2."""
    if not 0 <= hour <= 24:
        raise ValueError("the hour runs from 0 to 24, not %r" % (hour,))
    dec_deg, _, flux = sun_on_day(day_of_year(date) + hour / 24.0, orbit)
    dec, phi, H = math.radians(dec_deg), math.radians(lat), math.radians(15.0 * (hour - 12.0))
    e = -math.cos(dec) * math.sin(H)
    n = math.sin(dec) * math.cos(phi) - math.cos(dec) * math.cos(H) * math.sin(phi)
    up = math.sin(dec) * math.sin(phi) + math.cos(dec) * math.cos(H) * math.cos(phi)
    return {"azimuth_deg": math.degrees(math.atan2(e, n)) % 360.0,
            "elevation_deg": math.degrees(math.asin(max(-1.0, min(1.0, up)))),
            "declination_deg": dec_deg, "flux": flux}


# ── generic plant communities ─────────────────────────────────────────────────────────────
# A temperate forest-steppe set: code, key, name, the niche on moisture (W), soil depth (m),
# growing-season insolation ratio (sun) and slope (deg) as trapezoids, a prior weight, the tree
# canopy it carries, and its ground colour on the sheets. The niches were tuned on a real
# forest-steppe margin site; a caller takes this table and overlays its own sources (and, if it
# must, its own niches) with ``communities_with``.

FOREST_STEPPE = [
    {"code": 1, "key": "rock", "name": "bare rock", "mask": "rock",
     "source": "erosion run's rock and cliff masks", "colour": (0.55, 0.52, 0.5)},
    {"code": 2, "key": "scree", "name": "scree and block field", "mask": "talus",
     "source": "erosion run's talus mask", "colour": (0.68, 0.64, 0.56)},
    {"code": 3, "key": "steppe", "name": "tall-grass steppe with wormwood",
     "source": "generic forest-steppe set",
     "W": (-1, -1, 0.68, 0.82), "soil": (-1, 0.05, 9, 9), "sun": (0.85, 1.0, 9, 9), "slope": (-1, -1, 30, 40),
     "prior": 1.0, "canopy": 0.0, "colour": (0.78, 0.72, 0.45)},
    {"code": 4, "key": "meadow", "name": "damp meadow grass",
     "source": "generic forest-steppe set",
     "W": (0.72, 0.86, 0.94, 0.98), "soil": (0.15, 0.3, 9, 9), "sun": (-1, -1, 9, 9), "slope": (-1, -1, 15, 25),
     "prior": 0.9, "canopy": 0.0, "colour": (0.52, 0.66, 0.35)},
    {"code": 5, "key": "oakwood", "name": "oak, beech and hornbeam (charcoal woods)",
     "source": "generic forest-steppe set",
     "W": (0.52, 0.66, 0.95, 1.01), "soil": (0.3, 0.6, 9, 9), "sun": (-1, -1, 0.96, 1.04), "slope": (2, 7, 32, 40),
     "prior": 1.05, "canopy": 0.75, "colour": (0.22, 0.38, 0.2)},
    {"code": 6, "key": "pinewood", "name": "pine on the thin upland soils",
     "source": "generic forest-steppe set",
     "W": (0.28, 0.4, 0.65, 0.8), "soil": (0.08, 0.2, 0.7, 1.4), "sun": (-1, -1, 9, 9), "slope": (4, 10, 38, 45),
     "prior": 0.8, "canopy": 0.5, "colour": (0.3, 0.42, 0.32)},
    {"code": 7, "key": "birch", "name": "birch and scrub (edges, regrowth)",
     "source": "generic forest-steppe set",
     "W": (0.5, 0.62, 0.85, 0.95), "soil": (0.1, 0.25, 9, 9), "sun": (-1, -1, 9, 9), "slope": (-1, -1, 30, 40),
     "prior": 0.45, "canopy": 0.3, "colour": (0.45, 0.55, 0.3)},
    {"code": 8, "key": "riparian", "name": "alder and willow by the water",
     "source": "generic forest-steppe set",
     "W": (0.82, 0.95, 9, 9), "soil": (0.2, 0.4, 9, 9), "sun": (-1, -1, 9, 9), "slope": (-1, -1, 12, 20),
     "area_m2": 3e4, "prior": 1.2, "canopy": 0.6, "colour": (0.18, 0.45, 0.3)},
    {"code": 9, "key": "marsh", "name": "reed and sedge (saturated flats)",
     "source": "generic forest-steppe set",
     "saturated": True, "slope": (-1, -1, 2, 4), "area_m2": 1e5, "prior": 1.4, "canopy": 0.0, "colour": (0.35, 0.55, 0.55)},
]


def communities_with(base, sources=None, overrides=None):
    """A copy of the community table ``base`` with ``sources`` ({key: source}) and ``overrides``
    ({key: {field: value}}) applied. Keys must exist in ``base``."""
    sources, overrides = sources or {}, overrides or {}
    known = {c["key"] for c in base}
    bad = (set(sources) | set(overrides)) - known
    if bad:
        raise KeyError("communities_with: unknown keys %s" % sorted(bad))
    out = []
    for c in base:
        c = dict(c)
        if c["key"] in sources:
            c["source"] = sources[c["key"]]
        c.update(overrides.get(c["key"], {}))
        out.append(c)
    return out


# ── the bench: a synthetic ground for selftests and preset comparisons ───────────────────
# Its figures are a cold continental forest-steppe at the latitude its niches were tuned at,
# under the 12,880 BP orbit (obliquity per Vondrak et al. 2011, eccentricity and perihelion per
# Laskar et al. 2004). It holds no place.

BENCH_ORBIT = (24.084254819835284, 0.019648, 67.08)

BENCH = register(SiteContext(
    name="bench",
    lat=41.4,
    orbit=BENCH_ORBIT,
    climate={
        "lat": (41.4, "bench: a Black Sea upland's latitude"),
        "t_jan": (-18.0, "bench"), "t_jul": (21.5, "bench"), "p_mm": (520.0, "bench"),
        "p_summer": (0.5, "bench"), "growing_months": ((4, 9), "bench"),
        "orbit": "the 12,880 BP orbit (BENCH_ORBIT)",
    },
    communities=FOREST_STEPPE,
    beyer_fixture="bench",
))
