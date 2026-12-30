#!/usr/bin/env python3
"""Run every *_selftest.py in the groundup package, one subprocess each.

    python3 tools/run_selftests.py [NAME ...] [--timeout S]

Prints one line per selftest: its exit code, its time and the last line it printed. A selftest
that needs something this host lacks (Blender, Infinigen, numpy, netCDF4, GDAL) prints a SKIP
line and exits 0, so it counts as passed. Exits 1 when any selftest fails or times out.
NAME limits the run to the selftests whose file name contains it.
"""

import argparse
import glob
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "src", "groundup")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--timeout", type=float, default=900.0)
    a = ap.parse_args(argv)
    tests = sorted(glob.glob(os.path.join(PKG, "**", "*_selftest.py"), recursive=True))
    if a.names:
        tests = [t for t in tests if any(n in os.path.basename(t) for n in a.names)]
    if not tests:
        print("no selftests found under %s" % PKG)
        return 1
    env = dict(os.environ)
    env["PYTHONPATH"] = PKG + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    failed = 0
    for t in tests:
        name = os.path.relpath(t, PKG)
        t0 = time.time()
        try:
            p = subprocess.run([sys.executable, t], cwd=PKG, env=env, capture_output=True,
                               text=True, timeout=a.timeout)
            rc, out = p.returncode, (p.stdout + p.stderr)
        except subprocess.TimeoutExpired as e:
            rc, out = "timeout", ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes)
                                  else (e.stdout or ""))
        lines = [ln for ln in out.splitlines() if ln.strip()]
        skips = sum(1 for ln in lines if ln.lstrip().startswith("SKIP"))
        last = lines[-1].strip() if lines else ""
        ok = rc == 0
        failed += 0 if ok else 1
        print("%-4s rc=%-7s %6.1fs %-36s %s%s" % ("ok" if ok else "FAIL", rc, time.time() - t0, name,
                                               last[:110], "  (%d SKIP)" % skips if skips else ""),
              flush=True)
        if not ok:
            for ln in lines[-15:]:
                print("      | " + ln[:200])
    print("[selftests] %d run, %d failed" % (len(tests), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
