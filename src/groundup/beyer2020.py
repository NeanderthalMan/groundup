#!/usr/bin/env python3
"""Beyer et al. 2020's modelled climate at one place and date, for the ecosystem layer.

Beyer, Krapp & Manica 2020 (Scientific Data 7:236, doi:10.1038/s41597-020-0552-1) give monthly
temperature and precipitation on a 0.5 degree grid for the last 120,000 years: HadCM3 snapshot
runs, downscaled and bias-corrected against modern observations. The file read here is pastclim's
repackaging of it (figshare 19723405, CC BY 4.0). It has one slice every 1,000 years over the
last 22,000.

The NetCDF is 1.5 GB, so it is never in git. `fetch()` downloads it once into the cache
(paths.cache_dir("beyer2020"); $BEYER2020_CACHE overrides it) and checks figshare's md5 and our
sha256. What the ecosystem model reads is a small JSON written from it per place,
beyer2020_<place>.json. The library's own bench fixture sits in data/climate_fixtures/; a
caller's places go in $GROUNDUP_CLIMATE_FIXTURES (default: climate_fixtures/ under the project
root), so a run on any host needs neither the download nor netCDF4. Regenerate a fixture with

    python3 beyer2020.py PLACE [--write]

A caveat the fixture repeats: the snapshots are equilibrium runs, and none carries the Younger
Dryas event (the meltwater pulse and the AMOC slowdown that made it). The 13 ka and 12 ka slices
on either side of 12,880 BP are the warmer Allerod and early-Holocene climate, not the Younger
Dryas. Read the figures as an upper bound on warmth and wetness at 12,880 BP.
"""
import hashlib
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paths  # noqa: E402

FIXTURES = paths.data_dir("climate_fixtures")      # the library's own (the bench)


def caller_fixtures():
    """The caller's fixture folder: $GROUNDUP_CLIMATE_FIXTURES, else climate_fixtures/ under the
    project root."""
    return paths.caller_file("GROUNDUP_CLIMATE_FIXTURES", "climate_fixtures")

SOURCE = {
    "citekey": "beyer-2020",
    "citation": "Beyer, Krapp & Manica 2020, High-resolution terrestrial climate, bioclimate and "
                "vegetation for the last 120,000 years, Scientific Data 7:236, "
                "doi:10.1038/s41597-020-0552-1",
    "file": "Beyer2020_all_vars_v1.0.0.nc",
    "url": "https://ndownloader.figshare.com/files/35116444",
    "repository": "figshare 19723405 v1 (pastclim's repackaging), doi:10.6084/m9.figshare.19723405.v1",
    "licence": "CC BY 4.0",
    "bytes": 1532743807,
    "md5": "79bd67e0c4d2ba07adfbe95fb691210e",
    "sha256": "bae5d4839296fdf51a65dec5782f617a09bbe4c9e6a638da7f5fa6a488628dd9",
}

CAVEAT = ("HadCM3 equilibrium snapshots: no slice carries the Younger Dryas event, so the figures "
          "at 12,880 BP interpolate between Allerod (13 ka) and early-Holocene (12 ka) climates and "
          "are an upper bound on warmth and wetness for that date")

# Each place: the point to read (lat, lon), the age, and where each comes from. The library
# holds only the bench; a caller registers its own places here before building their fixtures
# (``--sites MODULE`` imports a module that does, from the command line).
PLACES = {
    "bench": {"point": (41.412, 36.184),
              "point_from": "the bench's cell: a Black Sea upland at 41.4 N, 36.2 E",
              "bp": 12880, "bp_from": "12,880 BP, the bench's date"},
}


def cache_dir():
    """$BEYER2020_CACHE, else paths.cache_dir("beyer2020")."""
    env = os.environ.get("BEYER2020_CACHE")
    if env:
        return env
    return paths.cache_dir("beyer2020", create=False)


def _digests(path):
    md5, sha = hashlib.md5(), hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            md5.update(block)
            sha.update(block)
    return md5.hexdigest(), sha.hexdigest()


def fetch(log=print):
    """The cached NetCDF's path, downloading it if absent. Refuses a file whose digests differ."""
    path = os.path.join(cache_dir(), SOURCE["file"])
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        log("[fetch] %s -> %s (%.1f GB)" % (SOURCE["url"], path, SOURCE["bytes"] / 1e9))
        part = path + ".part"
        urllib.request.urlretrieve(SOURCE["url"], part)
        os.replace(part, path)
    md5, sha = _digests(path)
    if (md5, sha) != (SOURCE["md5"], SOURCE["sha256"]):
        raise ValueError("%s: md5 %s sha256 %s, expected %s / %s" % (path, md5, sha, SOURCE["md5"], SOURCE["sha256"]))
    return path


def time_weights(times, bp):
    """The two slices around `bp` years before present and their linear weights."""
    t = -float(bp)
    below = max(x for x in times if x <= t)
    above = min(x for x in times if x >= t)
    if below == above:
        return [(below, 1.0)]
    w = (t - below) / (above - below)
    return [(below, 1.0 - w), (above, w)]


def read_cell(path, lat, lon, bp):
    """Monthly temperature (C) and precipitation (mm), and the year's totals, at the nearest
    land cell to (lat, lon), interpolated linearly in time to `bp`. Sea and the masked internal
    seas (the Black Sea among them) are skipped for the nearest unmasked cell."""
    import netCDF4
    import numpy as np
    d = netCDF4.Dataset(path)
    try:
        la, lo = d.variables["latitude"][:], d.variables["longitude"][:]
        times = [int(x) for x in d.variables["time"][:]]
        tw = time_weights(times, bp)
        k0 = times.index(tw[0][0])
        mask = np.ma.getmaskarray(d.variables["BIO12"][k0, :, :])
        ii, jj = np.nonzero(~mask)
        dist = (la[ii] - lat) ** 2 + ((lo[jj] - lon) * np.cos(np.radians(lat))) ** 2
        n = int(np.argmin(dist))
        i, j = int(ii[n]), int(jj[n])
        slices = []
        T, P = np.zeros(12), np.zeros(12)
        for t, w in tw:
            k = times.index(t)
            tk = np.asarray(d.variables["temperature"][k, :, i, j], dtype=float)
            pk = np.asarray(d.variables["precipitation"][k, :, i, j], dtype=float)
            slices.append({"years_bp": -t, "weight": round(w, 4),
                           "t_monthly_c": [round(x, 2) for x in tk],
                           "p_monthly_mm": [round(x, 1) for x in pk],
                           "p_annual_mm": round(float(d.variables["BIO12"][k, i, j]), 1),
                           "t_annual_c": round(float(d.variables["BIO1"][k, i, j]), 2)})
            T += w * tk
            P += w * pk
        return {"cell": {"lat": float(la[i]), "lon": float(lo[j]), "size_deg": 0.5,
                         "km_from_point": round(float(np.sqrt(dist[n])) * 111.2, 1)},
                "slices": slices,
                "t_monthly_c": [round(x, 2) for x in T],
                "p_monthly_mm": [round(x, 1) for x in P],
                "t_jan_c": round(float(T[0]), 2), "t_jul_c": round(float(T[6]), 2),
                "p_annual_mm": round(float(P.sum()), 1)}
    finally:
        d.close()


def fixture_path(place):
    """The library's fixture for ``place`` when it ships one, else the caller's."""
    name = "beyer2020_%s.json" % place
    own = os.path.join(FIXTURES, name)
    return own if os.path.exists(own) else os.path.join(caller_fixtures(), name)


def build_fixture(place, path=None, log=print):
    pl = PLACES[place]
    path = path or fetch(log)
    cell = read_cell(path, pl["point"][0], pl["point"][1], pl["bp"])
    return {"place": place, "point": list(pl["point"]), "point_from": pl["point_from"],
            "years_bp": pl["bp"], "years_bp_from": pl["bp_from"],
            "interpolation": "linear in time between the two slices; nearest unmasked 0.5 deg cell",
            "source": SOURCE, "caveat": CAVEAT, **cell,
            "written_by": "beyer2020.py"}


def load(place):
    """The committed fixture for `place` (plain JSON; no numpy, no netCDF4)."""
    with open(fixture_path(place)) as f:
        return json.load(f)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sites", metavar="MODULE",
                    help="import MODULE first, so the places it registers in PLACES can be built")
    pre, _ = ap.parse_known_args(argv)
    if pre.sites:
        __import__(pre.sites)
    ap.add_argument("place", choices=sorted(PLACES))
    ap.add_argument("--write", action="store_true", help="write the fixture (else print it)")
    ap.add_argument("--nc", help="a local copy of the NetCDF instead of the cache")
    a = ap.parse_args(argv)
    fx = build_fixture(a.place, a.nc)
    text = json.dumps(fx, indent=1) + "\n"
    if a.write:
        os.makedirs(os.path.dirname(fixture_path(a.place)), exist_ok=True)
        with open(fixture_path(a.place), "w") as f:
            f.write(text)
        print("[wrote] %s" % fixture_path(a.place))
    else:
        sys.stdout.write(text)
    print("[cell] %.2f N %.2f E (%.1f km)  Jan %.1f C  Jul %.1f C  P %.0f mm"
          % (fx["cell"]["lat"], fx["cell"]["lon"], fx["cell"]["km_from_point"],
             fx["t_jan_c"], fx["t_jul_c"], fx["p_annual_mm"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
