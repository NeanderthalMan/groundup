#!/usr/bin/env python3
"""Cast shadows for the ecosystem layer: horizon angles on an erosion run's ground.

Ecosystem v1 (ecosystem_kit.insolation) lit every cell by its own slope and aspect alone, so a
deep, narrow gully's floor read as sunny as its own slope said. This module gives the layer the
terrain's horizon: for each of N azimuths, the angle above level at which the ground along that
bearing hides the sky (Dozier & Frew 1990's horizon angle, the quantity WhiteboxTools calls
HorizonAngle). ecosystem_kit.insolation then drops a sun position's beam on a cell when the sun
is lower than the horizon toward it. Diffuse light keeps v1's isotropic sky view.

Two backends compute the same field, in the grid's own frame (azimuth clockwise from the grid's
+y, which is the plan's +v):

    whitebox  WhiteboxTools open core (MIT, a single binary) HorizonAngle, once per azimuth, on
              the ground written as an ESRI ASCII grid (no GDAL needed). The binary is found as
              $WHITEBOX_TOOLS, `whitebox_tools` on PATH, or ~/tools/WBT/whitebox_tools; it is
              optional, and `find_whitebox()` is None without it
    numpy     the same march in numpy: out to ``max_dist`` along each bearing, one cell a step,
              bilinear in the ground, the steepest rise kept. Always available; the oracle the
              selftest holds WhiteboxTools to where the binary exists, and the fallback where it
              does not

Ground outside the grid is not there (no horizon from it), in both backends. ``max_dist`` bounds
how far a ridge can shade from: 3 km by default, past which a 200 m ridge raises the horizon
under 4 degrees. Everything here is GENERATED from the run's own ground, not canon.

``horizon(z, step, backend, azimuths, max_dist)`` returns {"az_deg": [...], "angle_deg": array
(n_az, ny, nx), "backend": ..., "version": ..., "max_dist_m": ...}; ecosystem_kit.run takes it
as ``horizon=``. ``lit(h, gu, gv, alt_deg)`` is the 0/1 mask for one sun position.
"""
import math
import os
import shutil
import subprocess
import tempfile

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

VERSION = 1
DEFAULT_AZIMUTHS = 36
DEFAULT_MAX_DIST_M = 3000.0
BACKENDS = ("whitebox", "numpy")


# ── WhiteboxTools ────────────────────────────────────────────────────────────────────────

def find_whitebox():
    """Path to the whitebox_tools binary, or None."""
    env = os.environ.get("WHITEBOX_TOOLS")
    if env and os.access(env, os.X_OK):
        return env
    on_path = shutil.which("whitebox_tools")
    if on_path:
        return on_path
    for p in ("~/tools/WBT/whitebox_tools", "~/tools/whitebox_tools", "~/.local/bin/whitebox_tools"):
        p = os.path.expanduser(p)
        if os.access(p, os.X_OK):
            return p
    return None


def whitebox_version(exe):
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return (out.strip().splitlines() or [None])[0]


def write_asc(path, z, step, nodata=-9999.0):
    """``z`` (row 0 = the grid's lowest y) as an ESRI ASCII grid, north (highest y) first."""
    ny, nx = z.shape
    with open(path, "w") as fh:
        fh.write("ncols %d\nnrows %d\nxllcorner 0.0\nyllcorner 0.0\ncellsize %r\nNODATA_value %r\n"
                 % (nx, ny, float(step), nodata))
        for row in z[::-1]:
            fh.write(" ".join("%.3f" % v for v in row))
            fh.write("\n")


def read_asc(path):
    """An ESRI ASCII grid back as an array with row 0 = lowest y; NODATA as NaN."""
    head = {}
    with open(path) as fh:
        for _ in range(6):
            k, v = fh.readline().split()
            head[k.lower()] = float(v)
        a = np.loadtxt(fh, dtype=np.float64, ndmin=2)
    a = a.reshape(int(head["nrows"]), int(head["ncols"]))
    nd = head.get("nodata_value")
    if nd is not None:
        a[a == nd] = np.nan
    return a[::-1].copy()


def horizon_whitebox(z, step, azimuths, max_dist, exe=None, log=None):
    exe = exe or find_whitebox()
    if not exe:
        raise RuntimeError("WhiteboxTools is not installed (set $WHITEBOX_TOOLS or put "
                           "whitebox_tools on PATH); --shadows numpy needs nothing")
    log = log or (lambda s: None)
    out = np.zeros((len(azimuths),) + z.shape)
    with tempfile.TemporaryDirectory(prefix="wbt-horizon-") as wd:
        write_asc(os.path.join(wd, "dem.asc"), z, step)
        for k, az in enumerate(azimuths):
            fn = "h%03d.asc" % k
            cmd = [exe, "-r=HorizonAngle", "--wd=%s" % wd, "--dem=dem.asc", "--output=%s" % fn,
                   "--azimuth=%r" % float(az), "--max_dist=%r" % float(max_dist)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(os.path.join(wd, fn)):
                raise RuntimeError("whitebox_tools HorizonAngle failed at azimuth %s: %s"
                                   % (az, (r.stderr or r.stdout).strip()[-400:]))
            out[k] = read_asc(os.path.join(wd, fn))
            log("whitebox HorizonAngle az %5.1f: max %.1f deg" % (az, np.nanmax(out[k])))
    # WhiteboxTools leaves the outermost ring NODATA; nothing beyond the grid casts a shadow
    return np.nan_to_num(out, nan=0.0)


# ── numpy ────────────────────────────────────────────────────────────────────────────────

def _bilinear(z, fx, fy):
    """z at fractional (column, row); NaN outside the grid."""
    ny, nx = z.shape
    ok = (fx >= 0) & (fx <= nx - 1) & (fy >= 0) & (fy <= ny - 1)
    x0 = np.clip(np.floor(fx).astype(int), 0, nx - 2)
    y0 = np.clip(np.floor(fy).astype(int), 0, ny - 2)
    tx, ty = np.clip(fx - x0, 0, 1), np.clip(fy - y0, 0, 1)
    v = (z[y0, x0] * (1 - tx) * (1 - ty) + z[y0, x0 + 1] * tx * (1 - ty)
         + z[y0 + 1, x0] * (1 - tx) * ty + z[y0 + 1, x0 + 1] * tx * ty)
    return np.where(ok, v, np.nan)


def horizon_numpy(z, step, azimuths, max_dist, log=None):
    log = log or (lambda s: None)
    ny, nx = z.shape
    jj, ii = np.mgrid[0:ny, 0:nx].astype(np.float64)
    nr = max(1, int(max_dist / step))
    out = np.zeros((len(azimuths),) + z.shape)
    for k, az in enumerate(azimuths):
        dx, dy = math.sin(math.radians(az)), math.cos(math.radians(az))
        best = np.zeros(z.shape)                        # tangent; 0 = level, as WhiteboxTools floors
        for r in range(1, nr + 1):
            zz = _bilinear(z, ii + dx * r, jj + dy * r)
            t = (zz - z) / (r * step)
            np.fmax(best, t, out=best)                  # NaN (off the grid) never wins
        out[k] = np.degrees(np.arctan(best))
        log("numpy horizon az %5.1f: max %.1f deg" % (az, out[k].max()))
    return out


# ── both ─────────────────────────────────────────────────────────────────────────────────

def horizon(z, step, backend="numpy", azimuths=DEFAULT_AZIMUTHS, max_dist=DEFAULT_MAX_DIST_M, log=None):
    if backend not in BACKENDS:
        raise ValueError("backend is one of %s" % (BACKENDS,))
    az = [360.0 * k / azimuths for k in range(azimuths)]
    if backend == "whitebox":
        exe = find_whitebox()
        ang = horizon_whitebox(z, step, az, max_dist, exe=exe, log=log)
        ver = whitebox_version(exe)
    else:
        ang = horizon_numpy(z, step, az, max_dist, log=log)
        ver = "ecosystem_shadow v%d" % VERSION
    return {"az_deg": az, "angle_deg": ang, "backend": backend, "version": ver,
            "max_dist_m": float(max_dist), "azimuths": azimuths}


def lit(h, gu, gv, alt_deg):
    """1 where a sun at grid-frame direction (gu, gv) and altitude ``alt_deg`` clears the
    horizon, 0 where the ground hides it; the horizon interpolated between the two azimuths
    either side of the sun's."""
    n = len(h["az_deg"])
    a = math.degrees(math.atan2(gu, gv)) % 360.0
    f = a / (360.0 / n)
    k0 = int(math.floor(f)) % n
    k1 = (k0 + 1) % n
    t = f - math.floor(f)
    hz = h["angle_deg"][k0] * (1 - t) + h["angle_deg"][k1] * t
    return (alt_deg > hz).astype(np.float64)


def provenance(h):
    return {"backend": h["backend"], "version": h["version"],
            "azimuths": h["azimuths"], "max_dist_m": h["max_dist_m"],
            "note": "beam light dropped where the sun is below the terrain's horizon toward it; "
                    "diffuse unchanged (v1 sky view). GENERATED from the run's ground, not canon"}


# ── before and after ─────────────────────────────────────────────────────────────────────

def compare(before, after, step, table, inside=None):
    """{community name: (ha before, ha after)} and the hectares whose community changed."""
    cell = step * step / 1e4
    m = np.ones(before["community"].shape, bool) if inside is None else inside
    ha = {c["name"]: (round(float(((before["community"] == c["code"]) & m).sum()) * cell, 1),
                      round(float(((after["community"] == c["code"]) & m).sum()) * cell, 1))
          for c in table}
    changed = round(float(((before["community"] != after["community"]) & m).sum()) * cell, 1)
    return ha, changed


def sheet(path, z, before, after, step, table, title="", panel_px=520, u_axis_en=(1.0, 0.0)):
    """Hillshade; growing-season insolation without and with cast shadows and the loss; the
    community map without and with them; and the cells whose community moved (magenta, the
    rest dimmed). The title says which compass bearing is up on the panels."""
    from PIL import Image, ImageDraw
    import erosion_kit as EK
    import ecosystem_kit as X
    up = math.degrees(math.atan2(-u_axis_en[1], u_axis_en[0])) % 360.0      # +v as a bearing
    title = "%s   [up on every panel: bearing %.0f deg]" % (title, up)
    hs = EK.hillshade(z, step, exag=2.0)
    a, b = after["insolation_grow"], before["insolation_grow"]
    moved = before["community"] != after["community"]
    grown = moved.copy()                                 # one cell wider, so a moved cell shows
    grown[1:] |= moved[:-1]
    grown[:-1] |= moved[1:]
    grown[:, 1:] |= moved[:, :-1]
    grown[:, :-1] |= moved[:, 1:]
    diff_rgb = np.where(grown[..., None], np.array([1.0, 0.1, 0.9]), 0.15 + 0.25 * hs[..., None])
    lost_g = b - a
    lost_y = before["insolation"] - after["insolation"]
    top = max(0.05, float(np.percentile(np.maximum(lost_y, lost_g), 99.9)))
    panels = [("hillshade", EK._img(hs, 0, 1)),
              ("insolation, growing season - v1, no shadows", EK._img(b, 0.6, 1.3, "heat")),
              ("insolation, growing season - cast shadows", EK._img(a, 0.6, 1.3, "heat")),
              ("lost to shadow, growing season (0 - %.2f of flat; max %.2f, clipped)"
               % (top, float(lost_g.max())), EK._img(lost_g, 0, top, "heat")),
              ("lost to shadow, whole year (0 - %.2f of flat; max %.2f, clipped)"
               % (top, float(lost_y.max())), EK._img(lost_y, 0, top, "heat")),
              ("communities - v1, no shadows", X.community_rgb(before["community"], table, hs)),
              ("communities - cast shadows", X.community_rgb(after["community"], table, hs)),
              ("cells that changed community, magenta (%.2f%%)" % (100.0 * moved.mean()), diff_rgb)]
    ny, nx = z.shape
    ims = []
    for label, im in panels:
        if im.dtype != np.uint8:
            im = (np.clip(im[::-1], 0, 1) * 255).astype(np.uint8)
        im = Image.fromarray(im)
        sc = panel_px / max(nx, ny)
        ims.append((label, im.resize((int(nx * sc), int(ny * sc)))))
    cols = 4
    w = max(i.size[0] for _, i in ims)
    h = max(i.size[1] for _, i in ims) + 22
    leg_h = 22 + 16 * len(table)
    W = cols * (w + 8) + 8
    H = 30 + ((len(ims) + cols - 1) // cols) * (h + 8) + leg_h
    out = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((8, 8), title, fill=(235, 235, 235))
    for k, (label, im) in enumerate(ims):
        r, c = divmod(k, cols)
        x, y = 8 + c * (w + 8), 30 + r * (h + 8)
        d.text((x, y + 4), label, fill=(220, 220, 220))
        out.paste(im, (x, y + 22))
    y = H - leg_h
    d.text((8, y + 2), "communities (where: GENERATED by this model, not canon)", fill=(220, 220, 220))
    for k, cm in enumerate(table):
        yy = y + 20 + 16 * k
        d.rectangle((8, yy, 22, yy + 12), fill=tuple(int(255 * v) for v in cm["colour"]))
        d.text((30, yy), "%d  %s" % (cm["code"], cm["name"]), fill=(220, 220, 220))
    out.save(path)
    return path
