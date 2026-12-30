#!/usr/bin/env python3
"""Selftest for erosion_kit on the native engine: a synthetic 64 x 64 ground, offline.

    python3 erosion_kit_selftest.py

A tilted plane with a ridge across it, 30 m cells, eroded for 20 kyr with the numpy-only native
engine. Checks that the same seed gives the same bytes twice and a different seed different
ones, that every field comes back on the grid, that locked cells keep their height, that the
large shapes stay within the nudge's reach of the input, that drainage area grows downhill,
that write() and ErodedField round-trip the run, and that every named preset resolves. Needs
numpy; prints a SKIP line without it.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import erosion_kit as EK  # noqa: E402

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


N, STEP = 64, 30.0
PARAMS = {"years": 20000.0, "dt": 1000.0, "cutoff_m": 600.0, "defacet_m": 0.0, "noise_m": 2.0}


def ground(np):
    y, x = np.mgrid[0:N, 0:N] * STEP
    ridge = 40.0 * np.exp(-((y - 0.6 * N * STEP) / 250.0) ** 2)
    return 0.05 * x + 0.02 * y + ridge + 10.0


def run(np, seed=1, lock=None):
    p = dict(PARAMS, seed=seed)
    return EK.erode(ground(np), STEP, p, lock=lock, engine="native")


def main():
    if EK.np is None:
        print("SKIP: numpy is not installed")
        return 0
    np = EK.np
    a, b, c = run(np), run(np), run(np, seed=2)
    za, zb = a["z"].astype("<f4").tobytes(), b["z"].astype("<f4").tobytes()
    check(za == zb, "same seed, same bytes (sha %s)" % EK._sha(za)[:12])
    check(za != c["z"].astype("<f4").tobytes(), "a different seed gives different ground")
    for f in ("z", "delta", "area", "slope", "wetness", "curvature"):
        check(f in a and a[f].shape == (N, N) and np.isfinite(a[f]).all(), "field %s is on the grid and finite" % f)
    z0 = ground(np)
    check(np.allclose(a["delta"], a["z"] - z0), "delta is the change against the input")
    big = EK.lowpass(a["z"], STEP, PARAMS["cutoff_m"]) - EK.lowpass(z0, STEP, PARAMS["cutoff_m"])
    check(float(np.abs(big).max()) < 5.0, "the nudge keeps the large shapes (max drift %.2f m)" % float(np.abs(big).max()))
    check(float(a["area"].min()) >= STEP * STEP * 0.999, "every cell drains at least itself")
    check(float(a["area"][:, :8].mean()) > float(a["area"][:, -8:].mean()),
          "drainage area gathers on the low (west) side")
    lock = np.zeros((N, N))
    lock[20:30, 20:30] = 1.0
    d = run(np, lock=lock)
    check(float(np.abs(d["z"][20:30, 20:30] - z0[20:30, 20:30]).max()) < 1e-6, "locked cells keep their height")
    with tempfile.TemporaryDirectory() as t:
        man = EK.write(t, a, -960.0, -960.0, STEP, {"engine": "native", "tool": "erosion_kit_selftest.py"})
        check(man["nx"] == N and man["ny"] == N and "delta" in man["fields"], "write() records the grid and fields")
        f = EK.ErodedField(t, fields=("delta", "z"))
        x, y = -960.0 + 17 * STEP, -960.0 + 41 * STEP
        check(abs(f.at("z", x, y) - float(a["z"][41, 17])) < 1e-3, "ErodedField reads a cell back")
        check(f.at("delta", -5000.0, 0.0) == 0.0, "outside the run reads as 0")
        check(f.provenance()["delta_sha256"] == man["fields"]["delta"]["sha256"], "provenance carries the delta's sha256")
    for name in EK.PRESETS:
        try:
            EK.preset_params(name)
            ok = True
        except Exception as e:      # noqa: BLE001
            ok = False
            print("  %s: %s" % (name, e))
        check(ok, "preset %s resolves" % name)
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
