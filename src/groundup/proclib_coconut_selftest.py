#!/usr/bin/env python3
"""Selftest for proclib_coconut.py: the coconut palm preset, without Blender.

Checks that a seed draws the same palm twice and different seeds differ, that every drawn number
stays in its range over 300 seeds with some shore palms among them, that the trunk's Bezier ends
at the drawn height and leans by the drawn angle with the bend toward the foot, that the preset
row resolves with its three burn states and no season, that the job and sidecar carry the
coconut and its drawn parameters, that the nuts survive the drop words only through the
preset's accent, and that the engine patches the factory before it imports the example module.
Exit 0 pass, 1 fail.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proclib as PL               # noqa: E402
import proclib_coconut as CN       # noqa: E402
import proclib_infinigen as ENG    # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def main():
    p = CN.PARAMS["coconut_palm"]
    check(CN.draw("coconut_palm", 3) == CN.draw("coconut_palm", 3), "seed 3 drew two palms")
    check(CN.draw("coconut_palm", 3) != CN.draw("coconut_palm", 4), "seeds 3 and 4 drew one palm")
    shore = 0
    for seed in range(1, 301):
        q = CN.draw("coconut_palm", seed)
        for k in ("height", "bow", "mid_z", "radius", "frond_scale", "nut_scale", "core_radius"):
            lo, hi = p[k]
            check(lo <= q[k] <= hi, "seed %d %s %.3f outside %s" % (seed, k, q[k], p[k]))
        for k in ("segments", "rings"):
            check(p[k][0] <= q[k] <= p[k][1] and isinstance(q[k], int), "seed %d %s" % (seed, k))
        rng = p["shore_deg"] if q["shore"] else p["lean_deg"]
        check(rng[0] <= q["lean_deg"] <= rng[1], "seed %d lean %.1f" % (seed, q["lean_deg"]))
        shore += q["shore"]
        start, mid, end = CN.trunk_points(q)
        check(start == (0.0, 0.0, 0.0), "seed %d trunk does not start at the origin" % seed)
        check(abs(end[2] - q["height"]) < 1e-9, "seed %d trunk top is not the height" % seed)
        lean = math.degrees(math.atan2(math.hypot(end[0], end[1]), end[2]))
        check(abs(lean - q["lean_deg"]) < 1e-6, "seed %d chord lean %.3f" % (seed, lean))
        off, moff = math.hypot(end[0], end[1]), math.hypot(mid[0], mid[1])
        # the bend: the control point is further out than the straight chord's at its height,
        # so the trunk leans at the foot and its crown lifts
        check(moff >= off * mid[2] / end[2] - 1e-9, "seed %d trunk bows the wrong way" % seed)
    check(0.15 * 300 < shore < 0.45 * 300, "%d of 300 palms are shore palms" % shore)
    try:
        CN.draw("sago", 1)
        check(False, "an unknown coconut drew")
    except ValueError:
        pass

    row = PL.PRESETS["coconut_palm"]
    check(row["coconut"] in CN.PARAMS, "the preset names no coconut in PARAMS")
    check(row["states"] == ["windthrown", "ash-dusted", "salt-killed"], "states %r" % row["states"])
    check(row["season"] is False, "the coconut takes a season")
    check(row["factory"].endswith("tropic_plants.CoconutTreeFactory"), "factory %s" % row["factory"])
    rec = PL.resolve("coconut_palm")
    check(PL.key_of("coconut_palm", rec["season"]) == "coconut_palm", "key is not coconut_palm")
    job = PL.job_for(rec, 2, "/nonexistent-lib")
    check(job["coconut"] == "coconut_palm", "the job does not carry the coconut")
    check("coconut" in job["accents"], "the job's accents drop the nuts")
    side = PL.sidecar(rec, job, {"coconut_params": CN.draw("coconut_palm", 2)}, 1.0, 1, "x", "y")
    check(side["coconut"] == "coconut_palm", "the sidecar does not name the coconut")
    check(side["coconut_params"] == CN.draw("coconut_palm", 2), "the sidecar lost the params")

    nut = "shader_coconut_green_shader"
    check(ENG.slot_of(nut, PL.FOLIAGE_WORDS, PL.DROP_WORDS, accents=[]) is None,
          "without the accent the nuts are not dropped (DROP_WORDS changed?)")
    check(ENG.slot_of(nut, PL.FOLIAGE_WORDS, PL.DROP_WORDS, accents=job["accents"]) == 2,
          "the coconut accent does not keep the nuts")
    check(ENG.slot_of("shader_leaf_material", PL.FOLIAGE_WORDS, PL.DROP_WORDS, accents=[]) == 1,
          "the frond is not foliage")
    check(ENG.slot_of("shader_trunk", PL.FOLIAGE_WORDS, PL.DROP_WORDS, accents=[]) == 0,
          "the trunk is not wood")

    import inspect
    src = inspect.getsource(ENG.generate)
    check(src.index("proclib_coconut.patch") < src.index("EXAMPLE_MODULE"),
          "the engine imports the example module before patching the coconut")

    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        print("proclib_coconut_selftest: %d failure(s)" % len(FAILS))
        return 1
    print("proclib_coconut_selftest: ok (300 seeds, preset, job, sidecar, slots, engine order)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
