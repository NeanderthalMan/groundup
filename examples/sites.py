"""The example sites: two synthetic grounds and one real DEM box, each with its site context.

Each site is a dict: ``ctx`` (a site_context.SiteContext), ``step`` (metres a cell), ``ground()``
returning (z0 as a [y, x] numpy grid, dem part or None, the grid's x0 and y0), ``erosion``
(erosion_kit parameters), ``sea`` (whether the scene has a sea at z = 0), a ``sun`` and the
``what`` line the README carries. Nothing here is anybody's canon: every figure's source string
says where it comes from.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import groundup  # noqa: E402,F401  (puts the library's folder on sys.path)
import site_context as SC  # noqa: E402

# Today's orbit (J2000: obliquity 23.44 deg, eccentricity 0.0167, longitude of perihelion
# 282.9 deg measured as site_context.sun_on_day expects, from the vernal equinox).
MODERN_ORBIT = (23.44, 0.0167, 282.9)


def _climate(lat, t_jan, t_jul, p_mm, p_summer, months, src):
    return {"lat": (lat, src), "t_jan": (t_jan, src), "t_jul": (t_jul, src), "p_mm": (p_mm, src),
            "p_summer": (p_summer, src), "growing_months": (months, src),
            "orbit": "today's orbit (J2000)"}


def _communities(label):
    keys = [c["key"] for c in SC.FOREST_STEPPE if "W" in c or "saturated" in c]
    return SC.communities_with(SC.FOREST_STEPPE, sources={k: "the library's generic "
                                                          "forest-steppe set (%s)" % label for k in keys})


# ── a synthetic coastal cove ──────────────────────────────────────────────────────────────

def cove_ground():
    import numpy as np
    n_, step = 96, 25.0
    x0 = y0 = -(n_ // 2) * step
    y, x = np.mgrid[0:n_, 0:n_] * step
    x, y = x + x0, y + y0
    z = 0.045 * (y + 900.0)                                   # rising north out of the sea
    z += 35.0 * np.exp(-((x - 650.0) ** 2 + (y - 350.0) ** 2) / (2 * 260.0 ** 2))   # a hill
    z += 22.0 * np.exp(-((x + 700.0) ** 2) / (2 * 140.0 ** 2)) * (y > -350)          # a headland ridge
    cove = np.exp(-((x + 50.0) ** 2 / (2 * 330.0 ** 2) + (y + 80.0) ** 2 / (2 * 360.0 ** 2)))
    z -= 48.0 * cove                                          # the cove, bitten into the coast
    return z, None, x0, y0


COVE = {
    "ctx": SC.SiteContext(
        name="coastal_cove", lat=50.2, orbit=MODERN_ORBIT,
        climate=_climate(50.2, 6.5, 16.5, 1050.0, 0.35, (3, 10),
                         "example: a mild, wet Atlantic coast at 50 N"),
        communities=_communities("coastal_cove example")),
    "step": 25.0, "ground": cove_ground, "sea": True,
    "erosion": {"years": 60000.0, "dt": 1000.0, "cutoff_m": 500.0, "defacet_m": 0.0, "seed": 4},
    "sun": {"date": "05-20", "hour": 9.0},                    # resolve_sun gives it a direction and a sky
    "what": "a synthetic cove bitten into a rising coast, with a hill and a headland ridge",
}


# ── a synthetic upland valley ─────────────────────────────────────────────────────────────

def valley_ground():
    import numpy as np
    n_, step = 96, 30.0
    x0 = y0 = -(n_ // 2) * step
    y, x = np.mgrid[0:n_, 0:n_] * step
    x, y = x + x0, y + y0
    meander = 120.0 * np.sin(x / 420.0)
    d = np.abs(y - meander)
    z = 420.0 + 260.0 * (d / 1300.0) ** 1.4 - 0.03 * x        # flanks, the floor falling east
    z += 18.0 * np.sin(x / 260.0) * np.cos(y / 310.0)         # spurs
    return z, None, x0, y0


VALLEY = {
    "ctx": SC.SiteContext(
        name="upland_valley", lat=46.5, orbit=MODERN_ORBIT,
        climate=_climate(46.5, -4.0, 17.5, 780.0, 0.55, (4, 9),
                         "example: a continental upland valley at 46.5 N, 400-700 m"),
        communities=_communities("upland_valley example")),
    "step": 30.0, "ground": valley_ground, "sea": False,
    "erosion": {"years": 80000.0, "dt": 1000.0, "cutoff_m": 600.0, "defacet_m": 0.0, "seed": 7},
    "sun": {"azimuth_deg": 160, "elevation_deg": 38},
    "what": "a synthetic meandering upland valley, its floor falling east, with no sea",
}


# ── a real DEM box: the east shore of the Bay of Cadiz ───────────────────────────────────
# ETOPO 2022 15-arcsec (NOAA, US public domain), read from the committed fixture in
# src/groundup/data/dem_fixtures, so it runs offline. Heights are modern, sea level at 0.

CADIZ_BOX = (36.525, 36.925, -6.88, -6.21)          # the fixture's box
CADIZ_CENTRE = (36.72, -6.37)


def cadiz_ground():
    import numpy as np
    import paths
    import site_scene_kit as K

    def refuse(url):
        raise OSError("offline example: %s" % url)

    dem = K.dem_box(*CADIZ_BOX, cache=paths.data_dir("dem_fixtures"), fetch=refuse)
    n_, step = 80, 150.0
    x0 = y0 = -(n_ // 2) * step
    lat0, lon0 = CADIZ_CENTRE
    m_lat, m_lon = 110860.0, 111320.0 * math.cos(math.radians(lat0))
    z = np.zeros((n_, n_))
    for j in range(n_):
        for i in range(n_):
            z[j, i] = dem.at(lat0 + (y0 + j * step) / m_lat, lon0 + (x0 + i * step) / m_lon)
    return z, z.copy(), x0, y0


CADIZ = {
    "ctx": SC.SiteContext(
        name="cadiz_bay", lat=36.72, orbit=MODERN_ORBIT,
        climate=_climate(36.72, 11.5, 25.5, 600.0, 0.05, (2, 11),
                         "example: rounded modern figures for the Cadiz coast"),
        communities=_communities("cadiz_bay example")),
    "step": 150.0, "ground": cadiz_ground, "sea": True,
    "erosion": {"years": 30000.0, "dt": 1000.0, "seed": 2},
    "exaggerate": 4.0,
    "sun": {"azimuth_deg": 140, "elevation_deg": 40},
    "what": "the east shore of the Bay of Cadiz from ETOPO 2022 (a committed NOAA fixture), "
            "12 km square at 150 m",
    "dem_citation": "NOAA National Centers for Environmental Information 2022, ETOPO 2022 15 Arc-Second "
                    "Global Relief Model, doi:10.25921/fd45-gt74 (US public domain)",
}

SITES = {"coastal_cove": COVE, "upland_valley": VALLEY, "cadiz_bay": CADIZ}
