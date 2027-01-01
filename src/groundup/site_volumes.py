#!/usr/bin/env python3
"""Smoke and haze for a site-kit job, written as OpenVDB files.

    python3 site_volumes.py JOB_DIR            # bakes every entry of spec["volumes"]

A spec's ``volumes`` list says what hangs in the air (render_kit/SPEC.md, volumes): a ``plume``
rises from a point and leans with the wind, a ``haze`` lies over the ground and thins with
height. ``bake`` writes JOB_DIR/volumes/<name>.vdb, or one file a frame when the job has
``render.frames`` and the volume moves, and puts each entry's ``file`` into spec.json.

**The plume** is a row of puffs, each let go at its own instant and then carried: it rises at
``rise_ms``, losing way with age, drifts with ``wind_ms``, and widens, its smoke thinning as it
does. A fixed noise carried along with the smoke breaks its edges. The whole is a function of the
time in seconds, so any frame can be baked alone and matches the run. **The haze** is an
exponential in height above ``base``, given as the distance one can see through it.

The grid's one channel, ``density``, is the extinction in 1/m. Arrays need numpy, and writing
needs OpenVDB's Python module (``pyopenvdb`` or ``openvdb``). Blender ships both, so when this
Python lacks either, ``bake`` runs this same file inside Blender. OpenVDB stamps a random id on
each file; it is replaced by one made from the contents, so one job bakes the same bytes twice.
"""
import hashlib
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import site_scene_kit as K  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None
try:
    import pyopenvdb as vdb
except ImportError:
    try:
        import openvdb as vdb
    except ImportError:
        vdb = None

MAX_VOXELS = 24_000_000
BLOBS = 5                          # lobes in one puff


def _noise(x, y, z, seed):
    """Smooth value noise in [0, 1], three octaves, at the given points (1 = one cell)."""
    def octave(x, y, z, s):
        i, j, k = np.floor(x), np.floor(y), np.floor(z)
        fx, fy, fz = x - i, y - j, z - k
        fx, fy, fz = (f * f * (3 - 2 * f) for f in (fx, fy, fz))
        i, j, k = (a.astype(np.int64) for a in (i, j, k))

        def at(di, dj, dk):
            h = ((i + di) * 73856093) ^ ((j + dj) * 19349663) ^ ((k + dk) * 83492791) ^ (s * 2654435761)
            h &= 0xFFFFFFFF
            h = ((h ^ (h >> 15)) * 2246822519) & 0xFFFFFFFF
            h = ((h ^ (h >> 13)) * 3266489917) & 0xFFFFFFFF
            return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0x1000000)
        c00 = at(0, 0, 0) * (1 - fx) + at(1, 0, 0) * fx
        c10 = at(0, 1, 0) * (1 - fx) + at(1, 1, 0) * fx
        c01 = at(0, 0, 1) * (1 - fx) + at(1, 0, 1) * fx
        c11 = at(0, 1, 1) * (1 - fx) + at(1, 1, 1) * fx
        return (c00 * (1 - fy) + c10 * fy) * (1 - fz) + (c01 * (1 - fy) + c11 * fy) * fz
    return (octave(x, y, z, seed) * 4 + octave(x * 2.1, y * 2.1, z * 2.1, seed + 1) * 2
            + octave(x * 4.3, y * 4.3, z * 4.3, seed + 2)) / 7.0


def _path(v, age):
    """(distance drifted, height risen, radius) of smoke ``age`` seconds old. The rise eases off
    so that it reaches ``height_m`` only in the limit."""
    up = v["height_m"] * (1.0 - np.exp(-age * v["rise_ms"] / v["height_m"]))
    speed = math.hypot(*v["wind_ms"])
    drift = speed * (age - 0.6 * (1.0 - np.exp(-age / 0.6)))     # it leaves the vent going straight up
    return drift, up, v["radius_m"] + v["spread"] * np.hypot(drift, up)


def plume_life(v):
    """Seconds until the smoke has thinned to a fiftieth or risen nine tenths of the way."""
    top = math.log(10.0) * v["height_m"] / v["rise_ms"]
    ages = np.linspace(0.0, top, 400)
    r = _path(v, ages)[2]
    thin = np.nonzero((v["radius_m"] / r) ** 2 < 0.02)[0]
    return float(ages[thin[0]]) if len(thin) else top


def plume(v, seconds):
    """(density [x, y, z], origin, voxel) of a plume at a time."""
    life, r0, seed = plume_life(v), v["radius_m"], v["seed"]
    gap = 0.9 * r0 / v["rise_ms"]                               # one puff every radius or so
    first, last = int(math.ceil((seconds - life) / gap)), int(math.floor(seconds / gap))
    speed = math.hypot(*v["wind_ms"])
    we, wn = (v["wind_ms"][0] / speed, v["wind_ms"][1] / speed) if speed else (0.0, 0.0)
    blobs = []
    for k in range(first, last + 1):
        rs = np.random.RandomState([seed & 0xFFFFFFFF, k + (1 << 31)])  # puff k is the same in every frame
        off, size, weight = rs.normal(size=(BLOBS, 3)), rs.uniform(0.55, 0.95, BLOBS), rs.uniform(0.6, 1.4, BLOBS)
        age = seconds - k * gap
        drift, up, r = (float(a) for a in _path(v, np.float64(age)))
        # mass is kept: the same smoke in a wider, slower or faster length of plume
        thin = (r0 / r) ** 2 * min(1.0, age / (2 * gap)) * min(1.0, 3.0 * (1.0 - age / life))
        for o, s, w in zip(off, size, weight):
            blobs.append((v["at"][0] + we * drift + o[0] * r * 0.45, v["at"][1] + wn * drift + o[1] * r * 0.45,
                          v["at"][2] + up + o[2] * r * 0.35, r * s, v["density"] * thin * w))
    vox = v["voxel_m"]
    B = np.array(blobs)
    lo = np.floor((B[:, :3] - 1.6 * B[:, 3:4]).min(0) / vox).astype(int)
    hi = np.ceil((B[:, :3] + 1.6 * B[:, 3:4]).max(0) / vox).astype(int) + 1
    size = hi - lo
    if int(size.prod()) > MAX_VOXELS:
        raise ValueError("volume %s needs %d x %d x %d voxels; raise voxel_m above %g"
                         % (v["name"], *size, vox))
    grid = np.zeros(size, np.float32)
    for x, y, z, r, d in blobs:
        a = np.maximum(np.floor((np.array((x, y, z)) - 1.6 * r) / vox).astype(int), lo)
        b = np.minimum(np.ceil((np.array((x, y, z)) + 1.6 * r) / vox).astype(int) + 1, hi)
        gx, gy, gz = (((np.arange(a[i], b[i]) * vox - c) / r) ** 2 for i, c in enumerate((x, y, z)))
        q = gx[:, None, None] + gy[None, :, None] + gz[None, None, :]
        part = d * np.clip(1.0 - q / 2.56, 0.0, None) ** 2         # 0 at 1.6 r, so no cut edge
        grid[tuple(slice(a[i] - lo[i], b[i] - lo[i]) for i in range(3))] += part.astype(np.float32)
    idx = np.nonzero(grid > 1e-5)
    X, Y, Z = ((idx[i] + lo[i]) * vox for i in range(3))
    cell = 1.1 * r0 + 0.25 * v["spread"] * v["height_m"]
    n = _noise((X - v["wind_ms"][0] * seconds) / cell, (Y - v["wind_ms"][1] * seconds) / cell,
               (Z - 0.6 * v["rise_ms"] * seconds) / cell, seed)
    t = v["turbulence"]
    keep = np.clip((n - 0.62 * t + 0.1) / 0.45, 0.0, 1.0) * (1 + t)
    grid[idx] *= ((1 - t) + t * keep).astype(np.float32)
    grid[grid < 1e-4] = 0.0
    return grid, tuple(lo * vox), (vox,) * 3


def haze(v, seconds=0.0):
    """(density, origin, voxel) of a haze over its ``bounds``: 3.912 / visibility at the base
    (Koschmieder's 2% contrast), falling off as exp(-h / falloff_m), its top edge uneven."""
    e0, n0, e1, n1 = v["bounds"]
    nx = ny = 48
    nz, top = 32, v["falloff_m"] * 5.0
    sx, sy, sz = (e1 - e0) / nx, (n1 - n0) / ny, top / nz
    x, y, z = np.meshgrid((np.arange(nx) + 0.5) * sx, (np.arange(ny) + 0.5) * sy, (np.arange(nz) + 0.5) * sz,
                          indexing="ij")
    wide = max(e1 - e0, n1 - n0) / 6.0
    n = _noise(x / wide, y / wide, np.zeros_like(z), v["seed"])
    d = 3.912 / v["visibility_m"] * np.exp(-z / (v["falloff_m"] * (1.0 + v["patchy"] * (n * 2.0 - 1.0))))
    d *= np.clip((top - z) / (0.3 * top), 0.0, 1.0)
    return d.astype(np.float32), (e0 + sx / 2, n0 + sy / 2, v["base"] + sz / 2), (sx, sy, sz)


def write_vdb(path, grid, origin, voxel, name="density"):
    """One float grid, its bytes a function of its values alone."""
    g = vdb.FloatGrid()
    g.copyFromArray(grid)
    g.name = name
    g.gridClass = vdb.GridClass.FOG_VOLUME
    m = [[voxel[0], 0, 0, 0], [0, voxel[1], 0, 0], [0, 0, voxel[2], 0], [*(float(o) for o in origin), 1]]
    g.transform = vdb.createLinearTransform(m)
    vdb.write(path, grids=[g])
    h = hashlib.sha256(grid.tobytes() + repr((grid.shape, origin, voxel)).encode()).hexdigest()
    ident = ("%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:32])).encode()
    with open(path, "r+b") as fh:
        head = fh.read(64)
        at = 21                                                # magic, version, library, offsets flag
        if not (head[1:4] == b"BDV" or head[:4] == b" BDV") or [head[at + i] for i in (8, 13, 18, 23)] != [45] * 4:
            raise RuntimeError("%s: not the VDB header this expects" % path)
        fh.seek(at)
        fh.write(ident)


def frames_of(spec, v):
    """The frames a volume needs a file for; None for a still one."""
    fr = (spec.get("render") or {}).get("frames")
    return range(fr[0], fr[1] + 1) if fr and v["kind"] == "plume" else None


def bake(job_dir, log=print):
    """Write every volume of the job and its ``file`` into spec.json. Returns the spec."""
    path = os.path.join(job_dir, "spec.json")
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    vols = K.render_rules()["volume_config"](spec)
    if not vols:
        return spec
    if np is None or vdb is None:
        exe = K.find_blender()
        if not exe:
            raise RuntimeError("baking volumes needs numpy and OpenVDB's Python module, or Blender (set $BLENDER)")
        p = subprocess.run([exe, "-b", "--factory-startup", "--python-exit-code", "1", "-P",
                            os.path.abspath(__file__), "--", job_dir], capture_output=True, text=True, errors="replace")
        if p.returncode:
            raise RuntimeError("baking volumes in Blender failed:\n" + (p.stdout + p.stderr)[-2000:])
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    out = os.path.join(job_dir, "volumes")
    os.makedirs(out, exist_ok=True)
    fps = (spec.get("render") or {}).get("fps", 24)
    for given, v in zip(spec["volumes"], vols):
        frames = frames_of(spec, v)
        stem, sha = v["name"], hashlib.sha256()
        for f in frames or (None,):
            file = os.path.join(out, stem + (".vdb" if f is None else ".%04d.vdb" % f))
            grid, origin, voxel = (plume if v["kind"] == "plume" else haze)(v, (f or 0) / float(fps))
            write_vdb(file, grid, origin, voxel)
            with open(file, "rb") as fh:
                sha.update(fh.read())
        given["file"] = "volumes/" + stem + (".vdb" if frames is None else ".####.vdb")
        given["sha256"] = sha.hexdigest()                      # of its files' bytes, in frame order
        log("[volumes] %s: %s, %d file(s), %s voxels" % (v["name"], v["kind"], len(frames or (0,)),
                                                        "x".join(map(str, grid.shape))))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=1, sort_keys=True)
    return spec


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    bake(argv[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]))
