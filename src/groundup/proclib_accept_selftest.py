#!/usr/bin/env python3
"""Selftest for proclib.py accept, with a stub engine, no Blender.

    python3 proclib_accept_selftest.py

Covers resume (a killed run, rerun, bakes only what is missing), over-budget, a miss, waiting
on --need-gb, and the output paths (sheets in --out DIR, the library's shared _sheets/
untouched).
"""
import contextlib
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proclib as P              # noqa: E402
import proclib_accept as A       # noqa: E402

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


class Stub:
    def __init__(self):
        self.baked, self.sheets, self.state_sheets, self.free = [], [], [], [64.0]
        self.over, self.miss, self.die_after = set(), set(), None
        self.waits = 0

    def run_job(self, recipe, job, keep_work=False, cap_gb=None):
        if self.die_after is not None and len(self.baked) >= self.die_after:
            raise KeyboardInterrupt("killed partway")
        self.baked.append(job["name"])
        if job["name"] in self.miss:
            return {"ok": False, "error": "stub miss", "log": "x"}, 1.0, 100
        os.makedirs(os.path.dirname(job["out_glb"]), exist_ok=True)
        with open(job["out_glb"], "wb") as fh:
            fh.write(b"glb")
        tris = job["budget"] + 5 if job["name"] in self.over else job["budget"] - 5
        return {"ok": True, "tris_before": tris * 3, "tris_after": tris, "size_m": [1, 1, 5],
                "log": "x"}, 2.0, 2048

    def sheet(self, ns):
        self.sheets.append(ns.out)
        os.makedirs(os.path.dirname(ns.out), exist_ok=True)
        open(ns.out, "wb").write(b"png")
        return 0

    def mem(self):
        if len(self.free) > 1:
            self.waits += 1
            return self.free.pop(0)
        return self.free[0]


def run(stub, tmp, argv):
    P.run_job, P.sheet = stub.run_job, stub.sheet
    P.mem_available_gb = stub.mem
    P.ROOT = tmp
    P.git_short = lambda path: "abc1234"
    P.ENGINE_SRC = {k: tmp for k in P.ENGINE_SRC}
    A.LOCK = os.path.join(tmp, "accept.lock")
    A.POLL_S = 0
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            rc = A.main(argv)
        except KeyboardInterrupt:
            rc = "killed"
    return rc, out.getvalue()


def main():
    preset = next(k for k, v in P.PRESETS.items() if v.get("season") and not v.get("patch"))
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib")
        os.makedirs(os.path.join(lib, "_sheets", "states"))
        fir_sheet = os.path.join(lib, "_sheets", "states", "burnt.png")
        open(fir_sheet, "wb").write(b"fir")
        base = [preset, "--seasons", "summer,winter", "--n", "2", "--lib", lib, "--out", os.path.join(tmp, "out"),
                "--need-gb", "8", "--wait-max", "1"]
        s = Stub()
        s.die_after = 3
        rc, out = run(s, tmp, base)
        check(rc == "killed" and len(s.baked) == 3, "a run killed partway has baked 3 of 4")
        s2 = Stub()
        rc, out = run(s2, tmp, base)
        check(len(s2.baked) == 1, "rerun bakes only the missing variant (%s)" % s2.baked)
        check(out.count("skipped-exists") == 3 and "landed" in out, "rerun reports 3 skipped, 1 landed")
        check("[verdict] done 4/4" in out and rc == 0, "verdict done 4/4, exit 0")
        packet = os.path.join(tmp, "out")
        check(sorted(os.path.basename(x) for x in s2.sheets) ==
              ["%s-summer.png" % preset, "%s-winter.png" % preset], "one sheet per season key")
        check(all(os.path.dirname(x) == packet for x in s2.sheets), "sheets land in the run's --out folder")
        check(open(fir_sheet, "rb").read() == b"fir" and not any(x.startswith(os.path.join(lib, "_sheets"))
                                                                  for x in s2.sheets),
              "the library's shared _sheets/ is left alone")
        check("tris=" in out and "/" in out and "peak=" in out, "bake lines carry tris/budget and peak")
        # over-budget and miss
        s3 = Stub()
        s3.over = {"%s-summer-s1" % preset}
        s3.miss = {"%s-winter-s2" % preset}
        rc, out = run(s3, tmp, base + ["--force"])
        check("over-budget %s-summer-s1" % preset in out and "miss %s-winter-s2" % preset in out,
              "over-budget and miss are reported")
        check(rc == 1 and "2 sheet" not in out and "1 over budget, 1 missed" in out,
              "exit 1 and the verdict counts them")
        # waiting
        s4 = Stub()
        s4.free = [2.0, 3.0, 64.0]
        rc, out = run(s4, tmp, base + ["--force", "--n", "1", "--seasons", "summer"])
        check("waiting: 2.0 GB free, need 8.0" in out and s4.waits >= 2 and len(s4.baked) == 1,
              "under --need-gb it waits instead of baking")
        s5 = Stub()
        s5.free = [1.0]
        rc, out = run(s5, tmp, base + ["--force", "--wait-max", "0"])
        check(rc == 3 and not s5.baked and "gave-up-waiting" in out and not s5.sheets,
              "wait ran out: nothing baked, exit 3")
        # state sheets go to --out, never the shared _sheets/states/
        calls = []
        P.state_cmd = lambda ns: calls.append(("make", ns.state, ns.keys)) or 0
        P.state_sheet_cmd = lambda ns: calls.append(("sheet", ns.state, ns.out)) or 0
        st = P._states()
        state = next((x for x in st.STATES if x in st.takes(P.resolve(preset, "summer"))), None)
        if state:
            rc, out = run(Stub(), tmp, base + ["--states", state])
            sheets = [c for c in calls if c[0] == "sheet"]
            check(len(sheets) == 1 and sheets[0][2] == os.path.join(packet, "states-%s.png" % state),
                  "the %s state sheet goes into --out" % state)
            check(calls[0][0] == "make" and calls[0][2] == ["%s-summer" % preset],
                  "states are made from the summer key")
        rc, out = run(Stub(), tmp, [preset, "--seasons", "monsoon", "--lib", lib])
        check(rc == 2 and "refused" in out, "an unknown season is refused")
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
