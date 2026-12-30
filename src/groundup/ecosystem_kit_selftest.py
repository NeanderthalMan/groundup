#!/usr/bin/env python3
"""Selftest for ecosystem_kit: a synthetic 64 x 64 valley through the native erosion engine and
the ecosystem model, offline.

    python3 ecosystem_kit_selftest.py

An east-running valley, 30 m cells, eroded briefly on the native engine, then given the bench
site context (site_context.BENCH). Checks that the south-facing flank gets more growing-season
sun than flat ground and the north-facing flank less, that the noon sun at the solstice stands
at 90 - latitude + obliquity, that every cell gets a community from the table (or 0, none fits) and the shaded
flank carries more woodland cover than the sunny one, that the same input gives the same bytes,
and that write() and EcoField round-trip the run. Needs numpy; prints a SKIP line without it.
"""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


N, STEP = 64, 30.0


def valley(EK):
    np = EK.np
    y, x = (np.mgrid[0:N, 0:N] - N // 2) * STEP           # x east, y north, metres
    z = 220.0 * (np.abs(y) / 900.0) ** 1.5 - 0.004 * x + 30.0
    er = EK.erode(z, STEP, {"years": 10000.0, "dt": 1000.0, "cutoff_m": 600.0, "defacet_m": 0.0,
                            "noise_m": 1.0, "seed": 3}, engine="native")
    return er, y


def main():
    import erosion_kit as EK
    import ecosystem_kit as X
    import site_context as SC
    if X.np is None or EK.np is None:
        print("SKIP: numpy is not installed")
        return 0
    np = X.np
    er, y = valley(EK)
    res = X.run(er, STEP, "bench", (1.0, 0.0))
    south = (y < -250) & (y > -800)        # the valley's south side: its ground faces north
    north = (y > 250) & (y < 800)          # the north side faces south
    ins = res["insolation_grow"]
    check(ins[north].mean() > 1.0 > ins[south].mean(),
          "the south-facing flank gets more sun than flat ground, the north-facing less (%.3f / %.3f)"
          % (ins[north].mean(), ins[south].mean()))
    eps = SC.BENCH.orbit[0]
    pos = X.sun_positions(SC.BENCH.lat, SC.BENCH.orbit, 365, 1)
    alt = max(math.degrees(math.asin(su)) for _, _, su, _ in pos)
    check(abs(alt - (90 - SC.BENCH.lat + eps)) < 0.3,
          "the solstice noon sun stands at 90 - lat + obliquity (%.2f)" % alt)
    table = X.communities_of("bench")
    codes = {c["code"] for c in table}
    got = set(np.unique(res["community"]).astype(int))
    check(got <= codes | {0} and len(got - {0}) >= 3,
          "every cell's community is in the table or 0 (none fits), and several occur (%s)" % sorted(int(g) for g in got))
    check(float(res["cover"][south].mean()) > float(res["cover"][north].mean()),
          "the shaded flank carries more cover than the sunny one (%.2f / %.2f)"
          % (float(res["cover"][south].mean()), float(res["cover"][north].mean())))
    again = X.run(er, STEP, "bench", (1.0, 0.0))
    same = all(np.array_equal(res[k], again[k]) for k in X.FIELDS)
    check(same, "the same input gives the same fields")
    srcs = X.climate_sources("bench")
    check(all(isinstance(v, str) for v in srcs.values()), "climate_sources gives a source string per figure")
    with tempfile.TemporaryDirectory() as t:
        d1, d2 = os.path.join(t, "a"), os.path.join(t, "b")
        m1 = X.write(d1, res, -960.0, -960.0, STEP, "bench", {"tool": "ecosystem_kit_selftest.py"})
        m2 = X.write(d2, again, -960.0, -960.0, STEP, "bench", {"tool": "ecosystem_kit_selftest.py"})
        check(all(m1["fields"][k]["sha256"] == m2["fields"][k]["sha256"] for k in m1["fields"]),
              "two runs write the same bytes (community sha %s)" % m1["fields"]["community"]["sha256"][:12])
        f = X.EcoField(d1)
        i, j = 20, 45
        check(f.code(-960.0 + i * STEP, -960.0 + j * STEP) == int(res["community"][j, i]),
              "EcoField reads a cell's community back")
        check(f.key(-960.0 + i * STEP, -960.0 + j * STEP) in {c["key"] for c in table}, "and its key")
        check(f.provenance()["place"] == "bench", "the run's provenance names the context")
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
