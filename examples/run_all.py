#!/usr/bin/env python3
"""Build every example site: ground, erosion, ecosystem and a scene spec, into examples/out/.

    python3 examples/run_all.py [--out DIR] [--render] [--stills DIR]

Spec only by default: nothing here needs Blender. ``--render`` also renders each scene with
Blender ($BLENDER), one site at a time, and copies each site's oblique still to ``--stills``
(default examples/sheets/). Exits 1 if any site fails.
"""

import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_site as B  # noqa: E402
import sites as S  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--stills", default=os.path.join(HERE, "sheets"))
    ap.add_argument("--sites", help="comma list (default: all)")
    a = ap.parse_args(argv)
    if B.EK.np is None:
        print("numpy is needed for the erosion and ecosystem layers")
        return 2
    names = a.sites.split(",") if a.sites else list(S.SITES)
    bad = 0
    for name in names:
        try:
            rc = B.build(name, a.out, render=a.render)
        except Exception as e:      # noqa: BLE001  (report every site, then fail)
            print("[site] %s FAILED: %s: %s" % (name, type(e).__name__, e))
            rc = 1
        bad += 1 if rc else 0
        if a.render and rc == 0:
            src = os.path.join(a.out, name, "scene", "render_oblique.png")
            if os.path.exists(src):
                os.makedirs(a.stills, exist_ok=True)
                shutil.copyfile(src, os.path.join(a.stills, "%s.png" % name))
                print("[still] %s" % os.path.join(a.stills, "%s.png" % name))
    print("[examples] %d site(s), %d failed; outputs in %s" % (len(names), bad, a.out))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
