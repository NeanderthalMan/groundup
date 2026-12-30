#!/usr/bin/env python3
"""proclib.py accept: a preset's whole season-by-seed matrix, its sheets and its budget, in one call.

    python3 proclib.py accept PRESET [PRESET ...] [--seasons all|summer,winter]
        [--n 4] [--seed 1] [--lib DIR] [--out DIR] [--states burnt,ash-dusted]
        [--need-gb G] [--wait-max MIN] [--mem-cap GB] [--force] [--json]

One variant at a time, under a host-wide flock, each waiting until --need-gb is
free before it starts. A variant whose GLB and sidecar both exist is skipped, so a run the host
reaped is resumed by running the same command again. Every sheet goes into the run's output folder,
--out DIR (default <lib>/_accept/): <key>.png per season key, states-<state>.png per state. The shared
<lib>/_sheets/ (fir's states, anyone's season sheets) is never written.

Lines: [bake] landed|skipped-exists|over-budget|miss <key>-s<seed> tris=<n>/<budget> peak=<GB> <secs>s
       [sheet] <png> ...     [verdict] done N/M ... | gave-up-waiting
Exit 0 all variants within budget, 1 an over-budget or missed variant or sheet, 2 refused,
3 the host never had --need-gb free within --wait-max.
"""
import argparse
import fcntl
import json
import os
import sys
import time
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as P  # noqa: E402

LOCK = "/tmp/proclib_accept.lock"
POLL_S = 10


def seasons_of(arg):
    if arg in (None, "all"):
        return list(P.SEASONS)
    out = [s.strip() for s in arg.split(",") if s.strip()]
    bad = [s for s in out if s not in P.SEASONS]
    if bad:
        raise ValueError("unknown season %s (seasons: %s)" % (",".join(bad), ", ".join(P.SEASONS)))
    return out


def keys_of(presets, seasons):
    """(preset, season-or-None, key) for every key the matrix covers."""
    rows = []
    for p in presets:
        if p not in P.PRESETS:
            raise ValueError("no preset %r (proclib.py presets lists them)" % p)
        for s in (seasons if P.PRESETS[p].get("season") else [None]):
            rows.append((p, s, P.key_of(p, s)))
    return rows


def wait_for_memory(need_gb, wait_max_min, sleep=time.sleep, now=time.time):
    """Block until MemAvailable >= need_gb. False when --wait-max ran out. A host that reports
    nothing (the Mac) counts as ready."""
    deadline = now() + wait_max_min * 60.0
    told = False
    while True:
        free = P.mem_available_gb()
        if free is None or free >= need_gb:
            return True
        if now() >= deadline:
            return False
        if not told:
            print("[bake] waiting: %.1f GB free, need %.1f" % (free, need_gb), flush=True)
            told = True
        sleep(POLL_S)


def existing(job):
    """The sidecar of a finished variant, or None unless GLB and sidecar both stand."""
    sc_path = job["out_glb"][:-4] + ".json"
    if not (os.path.exists(job["out_glb"]) and os.path.exists(sc_path)):
        return None
    try:
        with open(sc_path, encoding="utf-8") as fh:
            sc = json.load(fh)
    except (OSError, ValueError):
        return None
    return sc if isinstance(sc, dict) and sc.get("tris_after") is not None else None


def line(state, name, tris, budget, peak_mb, secs):
    return "[bake] %s %s tris=%s/%s peak=%.1f %ss" % (
        state, name, tris if tris is not None else "?", budget,
        (peak_mb or 0) / 1024.0, int(secs or 0))


def bake_matrix(rows, a, lib):
    """Every variant, one at a time. Returns (results, gave_up)."""
    results, tool_commit = [], P.git_short(P.ROOT)
    for recipe_key in rows:
        p, s, key = recipe_key
        r = P.resolve(p, s)
        cap = P.cap_gb_of(r, a.mem_cap)
        eng_commit = None
        for seed in range(a.seed, a.seed + a.n):
            job = P.job_for(r, seed, lib)
            sc = None if a.force else existing(job)
            if sc:
                print(line("skipped-exists", job["name"], sc["tris_after"], job["budget"],
                           sc.get("peak_rss_mb"), sc.get("wall_s")), flush=True)
                results.append({"name": job["name"], "key": key, "state": "skipped-exists",
                                "tris": sc["tris_after"], "budget": job["budget"],
                                "ok": bool(sc.get("under_budget"))})
                continue
            if not wait_for_memory(a.need_gb, a.wait_max):
                print("[bake] miss %s gave-up-waiting (%.1f GB wanted)" % (job["name"], a.need_gb))
                results.append({"name": job["name"], "key": key, "state": "gave-up-waiting",
                                "ok": False})
                return results, True
            if eng_commit is None:
                eng_commit = P.git_short(P.ENGINE_SRC[r["engine"]])
            res, wall, peak_mb = P.run_job(r, job, False, cap)
            if not res.get("ok"):
                print("[bake] miss %s tris=?/%d peak=%.1f %ds  (%s)" % (
                    job["name"], job["budget"], peak_mb / 1024.0, wall, res.get("error", "?")),
                    flush=True)
                results.append({"name": job["name"], "key": key, "state": "miss", "ok": False})
                continue
            sc = P.sidecar(r, job, res, wall, peak_mb, eng_commit, tool_commit)
            with open(job["out_glb"][:-4] + ".json", "w", encoding="utf-8") as fh:
                json.dump(sc, fh, indent=1)
            state = "landed" if sc["under_budget"] else "over-budget"
            print(line(state, job["name"], sc["tris_after"], job["budget"], peak_mb, wall),
                  flush=True)
            results.append({"name": job["name"], "key": key, "state": state,
                            "tris": sc["tris_after"], "budget": job["budget"],
                            "peak_gb": round(peak_mb / 1024.0, 2),
                            "ok": bool(sc["under_budget"])})
    return results, False


def accept(argv):
    ap = argparse.ArgumentParser(prog="proclib.py accept", description=__doc__.split("\n")[0])
    ap.add_argument("presets", nargs="+")
    ap.add_argument("--seasons", default="all")
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--lib")
    ap.add_argument("--out", help="folder for this run's sheets (default <lib>/_accept/)")
    ap.add_argument("--states", default="", help="comma list, e.g. burnt,ash-dusted")
    ap.add_argument("--need-gb", type=float, default=10.0)
    ap.add_argument("--wait-max", type=float, default=120.0, metavar="MIN")
    ap.add_argument("--mem-cap", type=float, metavar="GB")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.n < 1:
            raise ValueError("--n must be at least 1")
        rows = keys_of(a.presets, seasons_of(a.seasons))
        states = [s for s in a.states.split(",") if s]
        if states:
            known = P._states().STATES
            bad = [s for s in states if s not in known]
            if bad:
                raise ValueError("unknown state %s (states: %s)" % (",".join(bad), ", ".join(known)))
    except ValueError as ex:
        print("refused: %s" % ex)
        return 2
    lib = os.path.abspath(a.lib or P.default_lib())
    out_dir = os.path.abspath(a.out) if a.out else os.path.join(lib, "_accept")  # never the shared _sheets
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(lib, exist_ok=True)

    with open(LOCK, "w") as lockfh:
        t0 = time.time()
        while True:
            try:
                fcntl.flock(lockfh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() - t0 > a.wait_max * 60.0:
                    print("[verdict] gave-up-waiting (another accept holds %s)" % LOCK)
                    return 3
                time.sleep(POLL_S)
        print("[accept] %d key(s) x %d seed(s) into %s; out %s"
              % (len(rows), a.n, lib, out_dir), flush=True)
        results, gave_up = bake_matrix(rows, a, lib)
        P.build_index(lib)
        bad_sheet = 0
        if not gave_up:
            for p, s, key in rows:
                out = os.path.join(out_dir, key + ".png")
                ns = SimpleNamespace(key=key, refs=None, lib=lib, out=out, blender=None,
                                     samples=24, elevation=None)
                try:
                    rc = P.sheet(ns)
                except ValueError as ex:
                    print("[sheet] %s refused: %s" % (key, ex))
                    rc = 2
                bad_sheet += 1 if rc else 0
            st = P._states() if states else None
            for state in states:
                keys = []
                for p, s, key in rows:
                    if s in (None, "summer") or not P.PRESETS[p].get("season"):
                        if state in st.takes(P.resolve(p, s)):
                            keys.append(key)
                if not keys:
                    print("[sheet] no preset of %s takes %s" % (",".join(a.presets), state))
                    continue
                ns = SimpleNamespace(state=state, keys=keys, form=None, seed=None, size=420,
                                     samples=24, lib=lib, force=False,
                                     out=os.path.join(out_dir, "states-%s.png" % state))
                P.state_cmd(SimpleNamespace(state=[state], keys=keys, form=None, seed=None,
                                            lib=lib, force=False, json=False))
                #                    # makes the state variants, apart from the sheet
                try:
                    rc = P.state_sheet_cmd(ns)
                except ValueError as ex:
                    print("[sheet] states-%s refused: %s" % (state, ex))
                    rc = 2
                bad_sheet += 1 if rc else 0
    good = sum(1 for r in results if r["ok"])
    over = sum(1 for r in results if r["state"] == "over-budget" or
               (r["state"] == "skipped-exists" and not r["ok"]))
    missed = sum(1 for r in results if r["state"] in ("miss", "gave-up-waiting"))
    print("[verdict] %s %d/%d%s" % (
        "gave-up-waiting" if gave_up else "done", good, len(results),
        "" if good == len(results) and not bad_sheet else
        " (%d over budget, %d missed, %d sheet(s) failed)" % (over, missed, bad_sheet)))
    if a.json:
        print(json.dumps(results, indent=1))
    if gave_up:
        return 3
    return 0 if good == len(results) and not bad_sheet else 1


def main(argv):
    return accept(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
