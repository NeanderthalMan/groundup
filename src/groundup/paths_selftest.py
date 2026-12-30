#!/usr/bin/env python3
"""Selftest for paths.py: package, project, cache and caller-file resolution, offline.

    python3 paths_selftest.py

Runs each case with its own environment: GROUNDUP_PROJECT_ROOT wins, then the git top level of
the cwd, then the cwd; GROUNDUP_CACHE_<NAME> beats GROUNDUP_CACHE, which beats ~/.cache/groundup;
a cache is made only when asked; caller_file reads its variable, then the older D5A_ spelling,
then the project root; and getenv prefers the new name to the old one.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402

FAILS = []
VARS = ("GROUNDUP_PROJECT_ROOT", "GROUNDUP_CACHE", "GROUNDUP_CACHE_DEM", "GROUNDUP_CACHE_PROCLIB",
        "GROUNDUP_POLYHAVEN_PINS", "D5A_POLYHAVEN_PINS", "GROUNDUP_SITE_LOOK", "D5A_SITE_LOOK", "HOME")


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def main():
    saved = {k: os.environ.get(k) for k in VARS}
    cwd = os.getcwd()
    tmp = tempfile.mkdtemp(prefix="groundup_paths_")
    try:
        for k in VARS[:-1]:
            os.environ.pop(k, None)
        os.environ["HOME"] = os.path.join(tmp, "home")
        check(paths.package_dir() == HERE, "package_dir is the library's own folder")
        check(os.path.isdir(paths.data_dir("climate_fixtures")), "data_dir finds the library's data")

        plain = os.path.join(tmp, "plain")
        os.makedirs(plain)
        os.chdir(plain)
        # a temp dir may itself sit inside some git work tree; compare with what git says
        top = paths._git_toplevel(plain)
        check(paths.project_root() == (top or os.getcwd()), "outside an override, the root is git's top level or the cwd")
        if shutil.which("git"):
            repo = os.path.join(tmp, "repo")
            os.makedirs(os.path.join(repo, "sub"))
            subprocess.run(["git", "init", "-q", repo], check=True)
            os.chdir(os.path.join(repo, "sub"))
            check(os.path.realpath(paths.project_root()) == os.path.realpath(repo),
                  "inside a git work tree the root is its top level")
            check(paths.git_commit() is None, "a work tree with no commit has no commit stamp")
        else:
            print("SKIP git cases: no git on PATH")
        os.environ["GROUNDUP_PROJECT_ROOT"] = os.path.join(tmp, "proj")
        check(paths.project_root() == os.path.join(tmp, "proj"), "GROUNDUP_PROJECT_ROOT wins")

        d = paths.cache_dir("dem", create=False)
        check(d == os.path.join(tmp, "home", ".cache", "groundup", "dem") and not os.path.exists(d),
              "the default cache is ~/.cache/groundup/<name>, not made unless asked")
        check(os.path.isdir(paths.cache_dir("dem")), "cache_dir makes it when asked")
        os.environ["GROUNDUP_CACHE"] = os.path.join(tmp, "cache")
        check(paths.cache_dir("proclib", create=False) == os.path.join(tmp, "cache", "proclib"),
              "GROUNDUP_CACHE is the parent of every cache")
        os.environ["GROUNDUP_CACHE_PROCLIB"] = os.path.join(tmp, "mylib")
        check(paths.cache_dir("proclib", create=False) == os.path.join(tmp, "mylib"),
              "GROUNDUP_CACHE_<NAME> beats GROUNDUP_CACHE")

        check(paths.caller_file("GROUNDUP_POLYHAVEN_PINS", "polyhaven_pins.json")
              == os.path.join(tmp, "proj", "polyhaven_pins.json"), "caller_file defaults under the project root")
        os.environ["D5A_POLYHAVEN_PINS"] = os.path.join(tmp, "old.json")
        check(paths.caller_file("GROUNDUP_POLYHAVEN_PINS", "x.json") == os.path.join(tmp, "old.json"),
              "the older D5A_ name is read when the new one is unset")
        os.environ["GROUNDUP_POLYHAVEN_PINS"] = os.path.join(tmp, "new.json")
        check(paths.caller_file("GROUNDUP_POLYHAVEN_PINS", "x.json") == os.path.join(tmp, "new.json"),
              "the GROUNDUP_ name beats the older one")
        os.environ["D5A_SITE_LOOK"] = "old"
        check(paths.getenv("GROUNDUP_SITE_LOOK") == "old", "getenv falls back to the older name")
        os.environ["GROUNDUP_SITE_LOOK"] = ""
        check(paths.getenv("GROUNDUP_SITE_LOOK") == "", "an empty new name still counts as set")
        check(paths.getenv("GROUNDUP_NOT_A_THING", "dflt") == "dflt", "getenv's default")
    finally:
        os.chdir(cwd)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
