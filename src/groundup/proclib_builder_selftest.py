#!/usr/bin/env python3
"""Selftest for proclib_builder.py: a stub builder registers itself in a temp copy.

Copies the proclib scripts to a temp dir, scaffolds a stub module with --write, and in a fresh
interpreter there checks that proclib_patch.py (never edited) finds it, merges its PATCHES
and MATS, lays it out through the patch path's layout(), and that the whole file is untouched.
Also: --check passes on the real tree and fails on a module with builders and no marker, and
two scaffolded modules share no line in proclib_patch.py.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def run(args, cwd):
    return subprocess.run([sys.executable] + args, cwd=cwd, capture_output=True, text=True)


def main():
    tmp = tempfile.mkdtemp(prefix="proclib_builder_")
    try:
        for f in glob.glob(os.path.join(HERE, "proclib*.py")):
            shutil.copy(f, tmp)
        before = open(os.path.join(tmp, "proclib_patch.py")).read()
        tool = os.path.join(tmp, "proclib_builder.py")
        r = run([tool, "--check"], tmp)
        check(r.returncode == 0, "--check passes on the real tree: " + r.stdout[-200:])
        r = run([tool, "zzstub", "--builders", "zzone,zztwo", "--like", "sagopalm"], tmp)
        check(r.returncode == 0 and "dry run" in r.stdout and not os.path.exists(
            os.path.join(tmp, "proclib_zzstub.py")), "dry run writes nothing")
        r = run([tool, "zzstub", "--builders", "zzone,zztwo", "--like", "sagopalm", "--write"], tmp)
        check(r.returncode == 0 and '"zzone"' in r.stdout, "--write prints a PRESETS skeleton")
        r = run([tool, "zzstub", "--builders", "zzone", "--write"], tmp)
        check(r.returncode == 2, "a second --write refuses to overwrite")
        r = run([tool, "zzmore", "--builders", "zzthree", "--write"], tmp)
        check(r.returncode == 0, "a second module scaffolds")
        check(open(os.path.join(tmp, "proclib_patch.py")).read() == before,
              "proclib_patch.py is byte-identical after both")
        code = ("import proclib_patch as P\n"
                "assert 'zzone' in P.PATCHES and 'zzthree' in P.PATCHES\n"
                "assert 'zzstub_leaf' in P.ALL_MATS and 'zzmore_leaf' in P.ALL_MATS\n"
                "L = P.layout('zzone', 'summer', 1, 20000)\n"
                "assert 0 < L['tris'] <= 20000 and L['height_m'] > 0\n"
                "assert P.layout('zzthree', 'summer', 2, 20000)['tris'] > 0\n"
                "assert 'sagopalm' in P.BUILDER_MODULES and 'bamboo' in P.BUILDER_MODULES\n"
                "print('registered')\n")
        r = run(["-c", code], tmp)
        check("registered" in r.stdout, "patch path finds, merges and lays out the stubs: " + r.stderr[-300:])
        for m in ("zzstub", "zzmore"):
            r = run(["proclib_%s_selftest.py" % m], tmp)
            check(r.returncode == 0, "the scaffolded %s selftest passes: %s" % (m, r.stdout[-200:]))
        marked = os.path.join(tmp, "proclib_zzstub.py")
        src = open(marked).read().replace("PROCLIB_BUILDER = True", "X = 1")
        open(marked, "w").write(src)
        r = run([tool, "--check"], tmp)
        check(r.returncode == 1 and "zzstub" in r.stdout, "--check exits 1 on an unmarked builder module")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
