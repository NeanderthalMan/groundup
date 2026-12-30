#!/usr/bin/env python3
"""polyhaven — fetch named CC0 HDRIs, textures and models from the Poly Haven API, with provenance.

    python3 polyhaven.py search overcast --type hdris [--category "pure skies"]
    python3 polyhaven.py info kloofendal_overcast_puresky
    python3 polyhaven.py fetch kloofendal_overcast_puresky [--res 1k] [--format exr]
    python3 polyhaven.py fetch rocky_terrain_02 --maps Diffuse,nor_gl,Rough
    python3 polyhaven.py pin kloofendal_overcast_puresky --for "cove sky=overcast"
    python3 polyhaven.py pinned [--fetch]       # every pin, and whether it is cached

The route by which a Poly Haven asset enters the render kit and the site scenes. Everything on Poly Haven is CC0, so nothing is
refused on licence; what this adds is the record of exactly which bytes a render used.

WHERE THE BYTES GO. $GROUNDUP_POLYHAVEN_CACHE, else ``paths.cache_dir("polyhaven")``, so every
checkout on a host shares one cache.
Layout: ``<cache>/<id>/<res>/<file>``; a model's glTF keeps its own ``textures/`` subfolder.
The bytes are never committed and never vaulted: Poly Haven is where they come back from.

THE SIDECARS. Next to every cached file, ``<file>.json``: id, url, licence (CC0-1.0), sha256,
md5 (Poly Haven's own, checked on download), bytes, fetched, page, authors, credit. The same
shape as the DEM cache's sidecars in site_scene_kit.py. A cached file is reused
only while its sidecar's url and sha256 still match its bytes; otherwise it is fetched again.

THE PINS. The caller's ``polyhaven_pins.json`` ($GROUNDUP_POLYHAVEN_PINS, else that name at the
project root) is committed in the caller's repo: one row per asset a scene uses,
key ``<id>@<res>``, holding the files and their sha256. ``fetch_pinned(key)`` refuses bytes
whose sha256 differs from the pin (exit 3 from the CLI): Poly Haven re-uploads assets now and
then, and a render should not change look silently. Re-pin on purpose with ``pin``.

THE CREDIT. Poly Haven asks API users to show "Powered by Poly Haven". ``CREDIT`` holds that
line; every sidecar and every scene that uses an asset carries it (``asset["credit"]``), and a
site scene writes it into its spec's ``meta.notes`` and ``meta.credits``.

WHAT THIS DOES NOT DECIDE. Whether an asset looks right in a scene is the scene author's call. A scene
offers a pinned asset behind a knob whose default leaves the look as it was.

Exit codes: 0 ok, 1 network or API failure, 2 bad arguments or unknown id, 3 pin mismatch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paths  # noqa: E402

API = "https://api.polyhaven.com"
PAGE = "https://polyhaven.com/a/%s"
LICENCE = "CC0-1.0"
LICENCE_URL = "https://polyhaven.com/license"
CREDIT = "Powered by Poly Haven (polyhaven.com)"
UA = "groundup-polyhaven/1"
PINS = paths.caller_file("GROUNDUP_POLYHAVEN_PINS", "polyhaven_pins.json")
TYPES = {0: "hdri", 1: "texture", 2: "model"}
TYPE_ARG = {"hdris": 0, "textures": 1, "models": 2}
DEFAULT_FORMAT = {"hdri": "exr", "texture": "jpg", "model": "gltf"}
DEFAULT_MAPS = ("Diffuse", "nor_gl", "Rough", "Displacement")


class PolyHavenError(RuntimeError):
    code = 1


class PinMismatch(PolyHavenError):
    code = 3


class BadRequest(PolyHavenError):
    code = 2


def cache_dir():
    return paths.getenv("GROUNDUP_POLYHAVEN_CACHE") or paths.cache_dir("polyhaven", create=False)


def _rel(path):
    """``path`` relative to the project root, for messages."""
    return os.path.relpath(path, paths.project_root())


def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def api_json(path, get=None):
    get = get or http_get
    try:
        data = get(API + path)
    except Exception as e:  # urllib's errors, timeouts, an injected test failure
        if getattr(e, "code", None) == 404:
            raise BadRequest("Poly Haven has no %s" % path) from e
        raise PolyHavenError("Poly Haven API %s: %s" % (path, e)) from e
    return json.loads(data)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def credit_line(asset_id, name, authors):
    who = ", ".join(sorted(authors or {})) or "Poly Haven"
    return "%s — \"%s\" by %s, %s (%s)" % (CREDIT, name or asset_id, who, LICENCE, PAGE % asset_id)


def select_files(kind, files, res, fmt=None, maps=None):
    """[(relname, url, md5, size)] for one asset at one resolution, from /files/<id>."""
    fmt = fmt or DEFAULT_FORMAT[kind]
    out = []

    def leaf(node, where):
        if not isinstance(node, dict) or "url" not in node:
            raise BadRequest("no %s in this asset's files (have: %s)"
                             % (where, ", ".join(sorted(node)) if isinstance(node, dict) else "-"))
        return node

    def at(*keys):
        node = files
        for i, k in enumerate(keys):
            if not isinstance(node, dict) or k not in node:
                raise BadRequest("no %s in this asset's files (have: %s)"
                                 % ("/".join(keys[:i + 1]),
                                    ", ".join(sorted(node)) if isinstance(node, dict) else "-"))
            node = node[k]
        return leaf(node, "/".join(keys))

    if kind == "hdri":
        n = at("hdri", res, fmt)
        out.append((os.path.basename(urllib.parse.urlparse(n["url"]).path), n["url"], n.get("md5"),
                    n.get("size")))
    elif kind == "texture":
        want = list(maps) if maps else [m for m in DEFAULT_MAPS if m in files]
        for m in want:
            n = at(m, res, fmt)
            out.append((os.path.basename(urllib.parse.urlparse(n["url"]).path), n["url"],
                        n.get("md5"), n.get("size")))
    elif kind == "model":
        n = at("gltf", res, "gltf")
        out.append((os.path.basename(urllib.parse.urlparse(n["url"]).path), n["url"], n.get("md5"),
                    n.get("size")))
        for rel, inc in sorted((n.get("include") or {}).items()):
            out.append((rel, inc["url"], inc.get("md5"), inc.get("size")))
    else:
        raise BadRequest("unknown asset type %r" % kind)
    for rel, *_ in out:
        if os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
            raise BadRequest("refusing a file path outside the asset folder: %r" % rel)
    return out


def _read_sidecar(path):
    try:
        with open(path + ".json", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _cached(path, url):
    """The sidecar if the cached file is still the bytes it records, else None."""
    side = _read_sidecar(path)
    if not side or side.get("url") != url or not os.path.isfile(path):
        return None
    return side if sha256_file(path) == side.get("sha256") else None


def fetch(asset_id, res="1k", fmt=None, maps=None, pin=None, cache=None, get=None, log=None):
    """Download (or reuse from the cache) one asset's files. Returns the asset record:
    {id, name, kind, res, format, files: [{name, path, url, sha256, md5, bytes}], licence,
    page, authors, credit}. ``pin`` is a {relname: sha256} map the bytes must match."""
    get = get or http_get
    log = log or (lambda s: None)
    info = api_json("/info/%s" % urllib.parse.quote(asset_id), get)
    kind = TYPES.get(info.get("type"))
    if kind is None:
        raise BadRequest("%s: unknown asset type %r" % (asset_id, info.get("type")))
    files = api_json("/files/%s" % urllib.parse.quote(asset_id), get)
    fmt = fmt or DEFAULT_FORMAT[kind]
    picked = select_files(kind, files, res, fmt, maps)
    if pin is not None and sorted(pin) != sorted(rel for rel, *_ in picked):
        raise PinMismatch("%s@%s: the pin names %s but the selection is %s"
                          % (asset_id, res, sorted(pin), sorted(rel for rel, *_ in picked)))
    root = os.path.join(cache or cache_dir(), asset_id, res)
    authors = info.get("authors") or {}
    credit = credit_line(asset_id, info.get("name"), authors)
    rec_files = []
    for rel, url, md5, size in picked:
        path = os.path.join(root, rel)
        side = _cached(path, url)
        if side is None:
            log("fetch %s" % url)
            try:
                data = get(url)
            except Exception as e:
                raise PolyHavenError("download %s: %s" % (url, e)) from e
            if md5 and hashlib.md5(data).hexdigest() != md5:
                raise PolyHavenError("%s: md5 %s, Poly Haven says %s"
                                     % (url, hashlib.md5(data).hexdigest(), md5))
            if size is not None and len(data) != size:
                raise PolyHavenError("%s: %d bytes, Poly Haven says %d" % (url, len(data), size))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "wb") as fh:
                fh.write(data)
            os.replace(path + ".tmp", path)
            side = {"id": asset_id, "url": url, "licence": LICENCE, "licence_url": LICENCE_URL,
                    "sha256": sha256_bytes(data), "md5": md5, "bytes": len(data),
                    "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "page": PAGE % asset_id, "authors": authors, "credit": credit,
                    "files_hash": info.get("files_hash"), "fetched_by": "polyhaven.py"}
            with open(path + ".json", "w", encoding="utf-8") as fh:
                json.dump(side, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
        else:
            log("cached %s" % path)
        if pin is not None and pin[rel] != side["sha256"]:
            raise PinMismatch("%s@%s %s: sha256 %s, pinned %s — Poly Haven has changed the file; "
                              "re-pin on purpose with `polyhaven.py pin`"
                              % (asset_id, res, rel, side["sha256"], pin[rel]))
        rec_files.append({"name": rel, "path": path, "url": url, "sha256": side["sha256"],
                          "md5": side.get("md5"), "bytes": side.get("bytes")})
    return {"id": asset_id, "name": info.get("name"), "kind": kind, "res": res, "format": fmt,
            "maps": list(maps) if maps else None, "files": rec_files, "licence": LICENCE,
            "page": PAGE % asset_id, "authors": authors, "credit": credit}


# ── pins ────────────────────────────────────────────────────────────────────────────────

def load_pins(path=None):
    try:
        with open(path or PINS, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def save_pins(pins, path=None):
    with open(path or PINS, "w", encoding="utf-8") as fh:
        json.dump(dict(sorted(pins.items())), fh, indent=1, ensure_ascii=False)
        fh.write("\n")


def pin_key(asset_id, res):
    return "%s@%s" % (asset_id, res)


def pin_asset(asset_id, res="1k", fmt=None, maps=None, purpose="", pins_path=None, **kw):
    rec = fetch(asset_id, res, fmt, maps, **kw)
    pins = load_pins(pins_path)
    pins[pin_key(asset_id, res)] = {
        "id": asset_id, "name": rec["name"], "kind": rec["kind"], "res": res,
        "format": rec["format"], "maps": rec["maps"],
        "files": {f["name"]: f["sha256"] for f in rec["files"]},
        "licence": LICENCE, "page": rec["page"], "authors": rec["authors"],
        "credit": rec["credit"], "for": purpose,
        "pinned": time.strftime("%Y-%m-%d", time.gmtime())}
    save_pins(pins, pins_path)
    return rec


def fetch_pinned(key, pins_path=None, **kw):
    """The pinned asset ``key`` (``<id>@<res>``), fetched or read from the cache and checked
    against the pin's sha256s. Raises BadRequest for an unpinned key, PinMismatch on drift."""
    row = load_pins(pins_path).get(key)
    if row is None:
        raise BadRequest("%s is not pinned in %s" % (key, _rel(pins_path or PINS)))
    cache = kw.get("cache") or cache_dir()
    # Offline first: when every pinned file is cached with a matching sidecar, use it as is.
    root = os.path.join(cache, row["id"], row["res"])
    hit = []
    for rel, want in row["files"].items():
        path = os.path.join(root, rel)
        side = _read_sidecar(path)
        if not side or side.get("sha256") != want or not os.path.isfile(path) \
                or sha256_file(path) != want:
            hit = None
            break
        hit.append({"name": rel, "path": path, "url": side.get("url"), "sha256": want,
                    "md5": side.get("md5"), "bytes": side.get("bytes")})
    if hit is not None:
        return {"id": row["id"], "name": row.get("name"), "kind": row["kind"], "res": row["res"],
                "format": row.get("format"), "maps": row.get("maps"), "files": hit,
                "licence": row.get("licence", LICENCE), "page": row.get("page"),
                "authors": row.get("authors"), "credit": row.get("credit")}
    return fetch(row["id"], row["res"], row.get("format"), row.get("maps"), pin=row["files"], **kw)


# ── the command line ────────────────────────────────────────────────────────────────────

def _print_rec(rec):
    print("%s (%s, %s, %s) — %s" % (rec["id"], rec["kind"], rec["res"], rec["format"], rec["credit"]))
    for f in rec["files"]:
        print("  %s  %s  %s" % (f["sha256"][:16], f["bytes"], f["path"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="list assets whose id, name, tags or categories match")
    s.add_argument("words", nargs="*")
    s.add_argument("--type", choices=sorted(TYPE_ARG), default=None)
    s.add_argument("--category", default=None, help='a Poly Haven category, e.g. "pure skies"')
    s.add_argument("--limit", type=int, default=40)
    i = sub.add_parser("info", help="one asset's metadata and the files it offers")
    i.add_argument("id")
    for name, hlp in (("fetch", "download an asset into the cache, with sidecars"),
                      ("pin", "fetch, then record its sha256s in the pins table")):
        f = sub.add_parser(name, help=hlp)
        f.add_argument("id")
        f.add_argument("--res", default="1k")
        f.add_argument("--format", default=None, help="exr|hdr (hdri), jpg|png|exr (texture)")
        f.add_argument("--maps", default=None, help="texture maps, comma-separated (default %s)"
                       % ",".join(DEFAULT_MAPS))
        if name == "pin":
            f.add_argument("--for", dest="purpose", required=True,
                           help="what uses it, e.g. 'cove_scene.py sky=overcast'")
    p = sub.add_parser("pinned", help="every pin, and whether its bytes are in the cache")
    p.add_argument("--fetch", action="store_true", help="fetch any pin that is not cached")
    a = ap.parse_args(argv)
    log = lambda s: print(s, file=sys.stderr)  # noqa: E731
    try:
        if a.cmd == "search":
            q = "/assets" + ("?t=%s" % a.type if a.type else "")
            if a.category:
                q += ("&" if "?" in q else "?") + "c=" + urllib.parse.quote(a.category)
            assets = api_json(q)
            words = [w.lower() for w in a.words]
            n = 0
            for aid, v in sorted(assets.items()):
                hay = " ".join([aid, v.get("name", "")] + v.get("tags", []) + v.get("categories", [])).lower()
                if all(w in hay for w in words):
                    print("%-40s %-8s %s" % (aid, TYPES.get(v.get("type"), "?"),
                                             ", ".join(v.get("categories", []))))
                    n += 1
                    if n >= a.limit:
                        break
            return 0
        if a.cmd == "info":
            info = api_json("/info/%s" % urllib.parse.quote(a.id))
            files = api_json("/files/%s" % urllib.parse.quote(a.id))
            print("%s — %s (%s) by %s" % (a.id, info.get("name"), TYPES.get(info.get("type")),
                                          ", ".join(info.get("authors") or {})))
            print("page %s · %s · %s" % (PAGE % a.id, LICENCE, CREDIT))
            print("categories: %s" % ", ".join(info.get("categories", [])))
            for k, v in sorted(files.items()):
                if isinstance(v, dict):
                    print("  %-14s %s" % (k, ", ".join(sorted(v))))
            return 0
        if a.cmd in ("fetch", "pin"):
            maps = a.maps.split(",") if a.maps else None
            if a.cmd == "fetch":
                rec = fetch(a.id, a.res, a.format, maps, log=log)
            else:
                rec = pin_asset(a.id, a.res, a.format, maps, a.purpose, log=log)
                print("pinned %s in %s" % (pin_key(a.id, a.res), _rel(PINS)))
            _print_rec(rec)
            return 0
        if a.cmd == "pinned":
            bad = 0
            for key, row in sorted(load_pins().items()):
                try:
                    if a.fetch:
                        fetch_pinned(key, log=log)
                    root = os.path.join(cache_dir(), row["id"], row["res"])
                    ok = all(os.path.isfile(os.path.join(root, r)) and
                             sha256_file(os.path.join(root, r)) == s for r, s in row["files"].items())
                    state = "cached" if ok else "not cached"
                except PolyHavenError as e:
                    state, bad = "FAILED: %s" % e, 1
                print("%-44s %-10s %-11s for: %s" % (key, row["kind"], state, row.get("for", "")))
            return bad
    except PolyHavenError as e:
        print("polyhaven: %s" % e, file=sys.stderr)
        return e.code
    return 2


if __name__ == "__main__":
    sys.exit(main())
