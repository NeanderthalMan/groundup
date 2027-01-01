#!/usr/bin/env python3
"""ambientcg — fetch named CC0 PBR materials from the ambientCG API, with provenance and pins.

    python3 ambientcg.py search rock [--type Material] [--limit 40]
    python3 ambientcg.py info Rock030
    python3 ambientcg.py fetch Rock030 [--res 1K] [--format JPG] [--maps Color,NormalGL,Roughness]
    python3 ambientcg.py pin Rock030 --tile-m 2.0 --for "cove pbr_hold_granite"
    python3 ambientcg.py pinned [--fetch]       # every pin, and whether it is cached

ambientCG is the second CC0 source beside polyhaven.py, and the larger
of the two for surfaces: stone, plaster, ground, bark, planks, thatch. It works the same way as
polyhaven and shares its helpers, so the two caches, sidecars and pins read alike.

WHERE THE BYTES GO. $GROUNDUP_AMBIENTCG_CACHE, else ``paths.cache_dir("ambientcg")``, shared by
every checkout on a host. Layout: ``<cache>/<id>/<res>-<format>/<file>``. ambientCG
serves one zip per resolution and format; the zip is downloaded, its size checked against the
API's, its sha256 taken, and only the image maps are extracted. The zip's ``.blend``, ``.usdc``,
``.mtlx`` and ``.tres`` are never written to disk: a .blend can carry scripts, and nothing here
needs them. The zip itself is not kept. Nothing is committed and nothing is vaulted: ambientCG
is where the bytes come back from, as Poly Haven is for polyhaven.

THE SIDECARS. Next to every extracted map, ``<file>.json``: id, url (the zip), zip_sha256, map,
licence (CC0-1.0), sha256, bytes, fetched, page, credit. A cached map is reused only while its
sidecar's url and sha256 still match its bytes.

THE PINS. The caller's ``ambientcg_pins.json`` ($GROUNDUP_AMBIENTCG_PINS, else that name at the
project root) is committed in the caller's repo, one row per material a scene
offers, key ``<id>@<res>-<format>``: the zip's sha256, each map's sha256 and its role (color,
normal, roughness, displacement, ao), and ``tile_m``, the metres one repeat of the texture
covers in the world, so a material reads at the same scale in every scene. ``fetch_pinned(key)``
refuses bytes whose sha256 differs from the pin (exit 3): ambientCG re-processes assets now and
then, and a render should not change look silently. Re-pin on purpose with ``pin``.

THE CREDIT. ambientCG is CC0 and asks for no credit; ``CREDIT`` names it anyway, because a
release's credits page is where a reader learns what was not made here, and every scene that
uses a pinned material writes it into ``meta.credits``.

WHAT THIS DOES NOT DECIDE. Whether a material looks right is the scene author's call. A scene offers a
pinned material behind a knob whose default leaves the look as it was
(``site_scene_kit.pbr_param``).

Exit codes: 0 ok, 1 network or API failure, 2 bad arguments or unknown id, 3 pin mismatch.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.parse
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
import polyhaven as PH  # noqa: E402  (shared: sha256, sidecars, pin tables)

API = "https://ambientcg.com/api/v2/full_json"
PAGE = "https://ambientcg.com/a/%s"
LICENCE = "CC0-1.0"
LICENCE_URL = "https://docs.ambientcg.com/license/"
CREDIT = "ambientCG (ambientcg.com)"
UA = "groundup-ambientcg/1"
PINS = paths.caller_file("GROUNDUP_AMBIENTCG_PINS", "ambientcg_pins.json")
# A map's name in the zip ends _<Suffix>.<ext>; the role is what the scene kit wires it to.
ROLES = {"Color": "color", "NormalGL": "normal", "Roughness": "roughness",
         "Displacement": "displacement", "AmbientOcclusion": "ao", "Opacity": "opacity"}
DEFAULT_MAPS = ("Color", "NormalGL", "Roughness")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".exr")


class AmbientCGError(PH.PolyHavenError):
    code = 1


class PinMismatch(AmbientCGError):
    code = 3


class BadRequest(AmbientCGError):
    code = 2


def cache_dir():
    return paths.getenv("GROUNDUP_AMBIENTCG_CACHE") or paths.cache_dir("ambientcg", create=False)


def http_get(url, timeout=300):
    req = PH.urllib.request.Request(url, headers={"User-Agent": UA})
    with PH.urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def api_json(query, get=None):
    """The v2 full_json answer for ``query`` (a dict of URL parameters)."""
    get = get or http_get
    url = API + "?" + urllib.parse.urlencode(query)
    try:
        data = get(url)
    except Exception as e:
        raise AmbientCGError("ambientCG API %s: %s" % (url, e)) from e
    try:
        return json.loads(data)
    except ValueError as e:
        raise AmbientCGError("ambientCG API %s: not JSON" % url) from e


def info(asset_id, get=None):
    d = api_json({"id": asset_id, "include": "downloadData,tagData,displayData"}, get)
    for a in d.get("foundAssets") or ():
        if a.get("assetId") == asset_id:
            return a
    raise BadRequest("ambientCG has no asset %s" % asset_id)


def downloads(asset):
    """{attribute: download} for every zip the asset offers, e.g. {"1K-JPG": {...}}."""
    out = {}
    for folder in (asset.get("downloadFolders") or {}).values():
        for cat in (folder.get("downloadFiletypeCategories") or {}).values():
            for dl in cat.get("downloads") or ():
                if dl.get("attribute") and dl.get("downloadLink"):
                    out.setdefault(dl["attribute"], dl)
    return out


def credit_line(asset_id, name):
    return "%s — \"%s\", %s (%s)" % (CREDIT, name or asset_id, LICENCE, PAGE % asset_id)


def select_members(names, asset_id, attr, maps=None):
    """[(member, map suffix)] to extract from a zip's member names. Only flat image maps named
    ``<id>_<attr>_<Suffix>.<ext>`` are taken; anything else, and any path, is left in the zip."""
    want = list(maps) if maps else list(DEFAULT_MAPS)
    unknown = [m for m in want if m not in ROLES]
    if unknown:
        raise BadRequest("unknown map %s (know: %s)" % (", ".join(unknown), ", ".join(ROLES)))
    prefix = "%s_%s_" % (asset_id, attr)
    found = {}
    for n in names:
        base, ext = os.path.splitext(n)
        if n != os.path.basename(n) or "\\" in n or ext.lower() not in IMAGE_EXT \
                or not base.startswith(prefix):
            continue
        found[base[len(prefix):]] = n
    missing = [m for m in want if m not in found]
    if missing:
        raise BadRequest("%s %s has no %s map (has: %s)" % (asset_id, attr, ", ".join(missing),
                                                           ", ".join(sorted(found)) or "-"))
    return [(found[m], m) for m in want]


def fetch(asset_id, res="1K", fmt="JPG", maps=None, pin=None, cache=None, get=None, log=None):
    """Download (or reuse from the cache) one material's maps. Returns the asset record:
    {id, name, kind, res, format, attr, zip_sha256, files: [{name, map, role, path, url, sha256,
    bytes}], licence, page, credit}. ``pin`` is a pin row whose sha256s the bytes must match."""
    get = get or http_get
    log = log or (lambda s: None)
    attr = "%s-%s" % (res, fmt)
    asset = info(asset_id, get)
    dls = downloads(asset)
    if attr not in dls:
        raise BadRequest("%s offers no %s (has: %s)" % (asset_id, attr, ", ".join(sorted(dls))))
    dl = dls[attr]
    url = dl["downloadLink"]
    root = os.path.join(cache or cache_dir(), asset_id, attr)
    name = asset.get("displayName") or asset_id
    credit = credit_line(asset_id, name)
    want = list(maps) if maps else None
    if pin is not None:
        want = [m for m in ROLES if ROLES[m] in pin["maps"]]

    def from_cache():
        if want is None:
            names = [m for m in DEFAULT_MAPS]
        else:
            names = want
        rec = []
        for m in names:
            path = os.path.join(root, "%s_%s_%s" % (asset_id, attr, m))
            hit = [p for p in (path + e for e in (".jpg", ".png", ".exr", ".jpeg"))
                   if os.path.isfile(p)]
            side = PH._cached(hit[0], url) if hit else None
            if side is None:
                return None
            rec.append((os.path.basename(hit[0]), m, hit[0], side))
        return rec

    got = from_cache()
    if got is None:
        log("fetch %s" % url)
        try:
            data = get(url)
        except Exception as e:
            raise AmbientCGError("download %s: %s" % (url, e)) from e
        if dl.get("size") is not None and len(data) != dl["size"]:
            raise AmbientCGError("%s: %d bytes, ambientCG says %d" % (url, len(data), dl["size"]))
        zsha = PH.sha256_bytes(data)
        if pin is not None and pin.get("zip_sha256") not in (None, zsha):
            raise PinMismatch("%s@%s: zip sha256 %s, pinned %s — ambientCG has changed the file; "
                              "re-pin on purpose with `ambientcg.py pin`"
                              % (asset_id, attr, zsha, pin["zip_sha256"]))
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            raise AmbientCGError("%s is not a zip" % url) from e
        os.makedirs(root, exist_ok=True)
        got = []
        for member, m in select_members(z.namelist(), asset_id, attr, want):
            body = z.read(member)
            path = os.path.join(root, member)
            with open(path + ".tmp", "wb") as fh:
                fh.write(body)
            os.replace(path + ".tmp", path)
            side = {"id": asset_id, "url": url, "zip_sha256": zsha, "map": m, "licence": LICENCE,
                    "licence_url": LICENCE_URL, "sha256": PH.sha256_bytes(body), "bytes": len(body),
                    "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "page": PAGE % asset_id, "credit": credit,
                    "fetched_by": "ambientcg.py"}
            with open(path + ".json", "w", encoding="utf-8") as fh:
                json.dump(side, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            got.append((member, m, path, side))
    else:
        log("cached %s" % root)
    files = []
    for member, m, path, side in got:
        if pin is not None and pin["maps"].get(ROLES[m], {}).get("sha256") != side["sha256"]:
            raise PinMismatch("%s@%s %s: sha256 %s, pinned %s — re-pin on purpose with "
                              "`ambientcg.py pin`" % (asset_id, attr, member, side["sha256"],
                                                          pin["maps"].get(ROLES[m], {}).get("sha256")))
        files.append({"name": member, "map": m, "role": ROLES[m], "path": path, "url": url,
                      "sha256": side["sha256"], "bytes": side.get("bytes")})
    return {"id": asset_id, "name": name, "kind": "material", "res": res, "format": fmt,
            "attr": attr, "zip_sha256": got[0][3].get("zip_sha256") if got else None,
            "files": files, "licence": LICENCE, "page": PAGE % asset_id, "credit": credit,
            "source": "ambientcg"}


# ── pins ────────────────────────────────────────────────────────────────────────────────

def pin_key(asset_id, res="1K", fmt="JPG"):
    return "%s@%s-%s" % (asset_id, res, fmt)


def pin_asset(asset_id, res="1K", fmt="JPG", maps=None, tile_m=2.0, purpose="", pins_path=None,
              **kw):
    if not tile_m or tile_m <= 0:
        raise BadRequest("--tile-m must be a positive number of metres")
    rec = fetch(asset_id, res, fmt, maps, **kw)
    pins = PH.load_pins(pins_path or PINS)
    pins[pin_key(asset_id, res, fmt)] = {
        "id": asset_id, "name": rec["name"], "kind": "material", "res": res, "format": fmt,
        "zip_sha256": rec["zip_sha256"],
        "maps": {f["role"]: {"file": f["name"], "sha256": f["sha256"]} for f in rec["files"]},
        "tile_m": float(tile_m), "licence": LICENCE, "page": rec["page"], "credit": rec["credit"],
        "for": purpose, "pinned": time.strftime("%Y-%m-%d", time.gmtime())}
    PH.save_pins(pins, pins_path or PINS)
    return rec


def fetch_pinned(key, pins_path=None, **kw):
    """The pinned material ``key`` (``<id>@<res>-<format>``), read from the cache when every map
    there matches its pin (no network), else fetched and checked. Raises BadRequest for an
    unpinned key, PinMismatch on drift. The record carries the pin's ``tile_m``."""
    row = PH.load_pins(pins_path or PINS).get(key)
    if row is None:
        raise BadRequest("%s is not pinned in %s" % (key, PH._rel(pins_path or PINS)))
    attr = "%s-%s" % (row["res"], row["format"])
    root = os.path.join(kw.get("cache") or cache_dir(), row["id"], attr)
    files = []
    for role, m in row["maps"].items():
        path = os.path.join(root, m["file"])
        side = PH._read_sidecar(path)
        if not side or side.get("sha256") != m["sha256"] or not os.path.isfile(path) \
                or PH.sha256_file(path) != m["sha256"]:
            files = None
            break
        suffix = [s for s, r in ROLES.items() if r == role][0]
        files.append({"name": m["file"], "map": suffix, "role": role, "path": path,
                      "url": side.get("url"), "sha256": m["sha256"], "bytes": side.get("bytes")})
    if files is not None:
        rec = {"id": row["id"], "name": row.get("name"), "kind": "material", "res": row["res"],
               "format": row["format"], "attr": attr, "zip_sha256": row.get("zip_sha256"),
               "files": files, "licence": row.get("licence"), "page": row.get("page"),
               "credit": row.get("credit"), "source": "ambientcg"}
    else:
        rec = fetch(row["id"], row["res"], row["format"], pin=row, **kw)
        rec["licence"] = row.get("licence")
    rec["tile_m"] = row["tile_m"]
    return rec


# ── the command line ────────────────────────────────────────────────────────────────────

def _print_rec(rec):
    print("%s (%s, %s) — %s" % (rec["id"], rec["kind"], rec["attr"], rec["credit"]))
    for f in rec["files"]:
        print("  %-12s %s  %s  %s" % (f["role"], f["sha256"][:16], f["bytes"], f["path"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="list assets matching the words (ambientCG's own search)")
    s.add_argument("words", nargs="*")
    s.add_argument("--type", default="Material", help="Material (default), Atlas, Decal, ...")
    s.add_argument("--limit", type=int, default=40)
    i = sub.add_parser("info", help="one asset's metadata and the zips it offers")
    i.add_argument("id")
    for name, hlp in (("fetch", "download a material's maps into the cache, with sidecars"),
                      ("pin", "fetch, then record its sha256s in the pins table")):
        f = sub.add_parser(name, help=hlp)
        f.add_argument("id")
        f.add_argument("--res", default="1K", help="1K (default), 2K, 4K, 8K")
        f.add_argument("--format", default="JPG", help="JPG (default) or PNG")
        f.add_argument("--maps", default=None, help="maps, comma-separated (default %s; also %s)"
                       % (",".join(DEFAULT_MAPS), ",".join(m for m in ROLES if m not in DEFAULT_MAPS)))
        if name == "pin":
            f.add_argument("--tile-m", type=float, required=True,
                           help="metres of world one repeat of the texture covers")
            f.add_argument("--for", dest="purpose", required=True,
                           help="what uses it, e.g. 'cove_scene.py pbr_wall_granite'")
    p = sub.add_parser("pinned", help="every pin, and whether its maps are in the cache")
    p.add_argument("--fetch", action="store_true", help="fetch any pin that is not cached")
    a = ap.parse_args(argv)
    log = lambda s: print(s, file=sys.stderr)  # noqa: E731
    try:
        if a.cmd == "search":
            d = api_json({"q": " ".join(a.words), "type": a.type, "limit": a.limit,
                          "include": "tagData"})
            for x in d.get("foundAssets") or ():
                print("%-20s %-10s %-24s %s" % (x["assetId"], x.get("dataType", "?"),
                                               x.get("displayName", ""), ", ".join(x.get("tags") or [])))
            print("(%s found)" % d.get("numberOfResults"), file=sys.stderr)
            return 0
        if a.cmd == "info":
            x = info(a.id)
            print("%s — %s (%s, %s)" % (a.id, x.get("displayName"), x.get("dataType"),
                                       x.get("creationMethodName")))
            print("page %s · %s · %s" % (PAGE % a.id, LICENCE, CREDIT))
            print("tags: %s" % ", ".join(x.get("tags") or []))
            print("maps: %s" % ", ".join(x.get("maps") or []))
            for attr, dl in sorted(downloads(x).items()):
                print("  %-10s %10s bytes" % (attr, dl.get("size")))
            return 0
        if a.cmd in ("fetch", "pin"):
            maps = a.maps.split(",") if a.maps else None
            if a.cmd == "fetch":
                rec = fetch(a.id, a.res, a.format, maps, log=log)
            else:
                rec = pin_asset(a.id, a.res, a.format, maps, a.tile_m, a.purpose, log=log)
                print("pinned %s in %s" % (pin_key(a.id, a.res, a.format), PH._rel(PINS)))
            _print_rec(rec)
            return 0
        if a.cmd == "pinned":
            bad = 0
            for key, row in sorted(PH.load_pins(PINS).items()):
                try:
                    if a.fetch:
                        fetch_pinned(key, log=log)
                    root = os.path.join(cache_dir(), row["id"], "%s-%s" % (row["res"], row["format"]))
                    ok = all(os.path.isfile(os.path.join(root, m["file"])) and
                             PH.sha256_file(os.path.join(root, m["file"])) == m["sha256"]
                             for m in row["maps"].values())
                    state = "cached" if ok else "not cached"
                except PH.PolyHavenError as e:
                    state, bad = "FAILED: %s" % e, 1
                print("%-28s %-11s tile %.2f m  for: %s" % (key, state, row["tile_m"], row.get("for", "")))
            return bad
    except PH.PolyHavenError as e:
        print("ambientcg: %s" % e, file=sys.stderr)
        return e.code
    return 2


if __name__ == "__main__":
    sys.exit(main())
