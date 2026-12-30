#!/usr/bin/env python3
"""Selftest for beyer2020.py and the ecosystem model's climate sources.

Offline. The reader runs on a tiny synthetic NetCDF written here (skipped without netCDF4): it
must skip a masked sea cell for the nearest land cell and interpolate linearly in time. The
library's bench fixture must agree with itself and name the pinned file. The ecosystem
model must keep the table's climate by default and take Beyer's precipitation, as a year total or
as twelve months, when asked, citing it in climate_sources.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import beyer2020 as B  # noqa: E402

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def synthetic(path):
    import netCDF4
    import numpy as np
    d = netCDF4.Dataset(path, "w")
    d.createDimension("time", 3)
    d.createDimension("month", 12)
    d.createDimension("latitude", 3)
    d.createDimension("longitude", 3)
    d.createVariable("time", "i4", ("time",))[:] = [-14000, -13000, -12000]
    d.createVariable("latitude", "f4", ("latitude",))[:] = [40.75, 41.25, 41.75]
    d.createVariable("longitude", "f4", ("longitude",))[:] = [35.75, 36.25, 36.75]
    fill = -9e33
    T = d.createVariable("temperature", "f4", ("time", "month", "latitude", "longitude"), fill_value=fill)
    P = d.createVariable("precipitation", "f4", ("time", "month", "latitude", "longitude"), fill_value=fill)
    b12 = d.createVariable("BIO12", "f4", ("time", "latitude", "longitude"), fill_value=fill)
    b1 = d.createVariable("BIO1", "f4", ("time", "latitude", "longitude"), fill_value=fill)
    t = np.zeros((3, 12, 3, 3), "f4")
    p = np.zeros((3, 12, 3, 3), "f4")
    for k in range(3):
        t[k] = 10.0 * k                       # 0, 10, 20 C in every month and cell
        p[k] = 10.0 * (k + 1)                 # 10, 20, 30 mm a month
    sea = np.zeros((3, 3), bool)
    sea[2, :] = True                          # the top row is sea (masked), as the Black Sea is
    for k in range(3):
        for m in range(12):
            t[k, m][sea] = fill
            p[k, m][sea] = fill
    T[:] = t
    P[:] = p
    tot = p.sum(axis=1)
    tot[:, sea] = fill
    b12[:] = tot
    b1[:] = np.where(sea, fill, t.mean(axis=1))
    d.close()


def main():
    # 1. time weights
    tw = B.time_weights([-14000, -13000, -12000], 12880)
    check([s for s, _ in tw] == [-13000, -12000] and abs(tw[0][1] - 0.88) < 1e-9 and abs(tw[1][1] - 0.12) < 1e-9,
          "12,880 BP is 0.88 of the 13 ka slice and 0.12 of the 12 ka (%s)" % tw)
    check(B.time_weights([-13000, -12000], 13000) == [(-13000, 1.0)], "an exact slice takes weight 1")

    # 2. the reader, on a synthetic file
    try:
        import netCDF4  # noqa: F401
        have_nc = True
    except ImportError:
        have_nc = False
        print("SKIP reader: netCDF4 is not installed")
    if have_nc:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.nc")
            synthetic(path)
            c = B.read_cell(path, 41.70, 36.25, 12880)     # nearest cell is sea; the one below is land
            check((c["cell"]["lat"], c["cell"]["lon"]) == (41.25, 36.25),
                  "a point over a masked sea cell reads the nearest land cell (%s)" % c["cell"])
            check(abs(c["t_jan_c"] - (0.88 * 10 + 0.12 * 20)) < 1e-6,
                  "temperature is interpolated in time (%.2f)" % c["t_jan_c"])
            check(abs(c["p_annual_mm"] - 12 * (0.88 * 20 + 0.12 * 30)) < 1e-3,
                  "the year's precipitation is the interpolated months' sum (%.1f)" % c["p_annual_mm"])

    # 3. the committed fixture
    fx = B.load("bench")
    check(fx["source"]["sha256"] == B.SOURCE["sha256"] and fx["source"]["md5"] == B.SOURCE["md5"],
          "the fixture names the pinned file")
    check(abs(sum(fx["p_monthly_mm"]) - fx["p_annual_mm"]) < 1.0, "the fixture's months sum to its year")
    check(abs(sum(s["weight"] for s in fx["slices"]) - 1.0) < 1e-6 and len(fx["slices"]) == 2,
          "two slices whose weights sum to 1")
    interp = sum(s["weight"] * s["p_monthly_mm"][10] for s in fx["slices"])
    check(abs(interp - fx["p_monthly_mm"][10]) < 0.2, "the fixture's November is its slices' interpolation")
    check(fx["cell"]["km_from_point"] < 40 and "Younger Dryas" in fx["caveat"],
          "the cell is near the pin and the caveat is carried")

    # 4. the ecosystem model's climate sources
    try:
        import ecosystem_kit as X               # site_context registers the bench on import
    except Exception as e:                                    # numpy-free hosts still import it
        print("SKIP ecosystem: %s" % e)
        X = None
    if X is not None:
        t = X.climate("bench")
        check(t["p_mm"] == X.SC.get("bench").climate["p_mm"][0] and t["source"] == "table" and "p_monthly" not in t,
              "the default climate is the table's")
        b = X.climate("bench", "beyer2020")
        check(b["p_mm"] == fx["p_annual_mm"] and b["t_jan"] == t["t_jan"] and "p_monthly" not in b,
              "beyer2020 takes Beyer's year total and keeps the table's temperatures")
        m = X.climate("bench", "beyer2020-monthly")
        mc = X.monthly_climate(m)
        check([round(x, 1) for x in mc["P"]] == fx["p_monthly_mm"], "beyer2020-monthly uses Beyer's twelve months")
        mt = X.monthly_climate(b)
        check(abs(sum(mt["P"]) - fx["p_annual_mm"]) < 1e-6 and mt["P"].index(max(mt["P"])) in (5, 6),
              "beyer2020 spreads Beyer's total in the table's summer-peaked shape")
        s = X.climate_sources("bench", "beyer2020")
        check("beyer-2020" in s["p_mm"] and B.SOURCE["sha256"] in s["p_mm"], "climate_sources cites Beyer and the file")
        check(X.climate_sources("bench")["p_mm"] == X.SC.get("bench").climate["p_mm"][1],
              "the table's source is unchanged")
        try:
            X.climate("bench", "nonsense")
            check(False, "an unknown source is refused")
        except ValueError:
            check(True, "an unknown source is refused")

    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
