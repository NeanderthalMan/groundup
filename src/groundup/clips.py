#!/usr/bin/env python3
"""clips — search and fetch licensed Wikimedia Commons animal video into one cache.

Animal-motion reference video must be CC0, CC BY, CC BY-SA or public domain, so every clip
is kept with its licence record. This does the search, the fetch, the backoff on HTTP 429 and
the cache in one place.

    python3 clips.py search Varanus walking [--licence cc0,by,by-sa,pd] [--min-px 480] [--limit 30] [--json]
    python3 clips.py fetch "File:Water monitor (Varanus salvator).webm" [...]
    python3 clips.py sheet "File:Water monitor (Varanus salvator).webm" [--fps 1] [--start S] [--end S]
    python3 clips.py list                     # what the cache already holds

Cache: paths.cache_dir("clips"), i.e. $GROUNDUP_CACHE_CLIPS, else $GROUNDUP_CACHE/clips, else
~/.cache/groundup/clips (--cache overrides all three).
Each clip lands as <safe name> beside <safe name>.json, the sidecar the behaviour library
already reads: title, page, author, licence, licence_class, sha256, duration_s, size, file,
url, fetched_at. `sheet` writes <safe name>_sheet.jpg (the name earlier sessions used).

search drops every hit whose licence is not in --licence (default all four allowed classes);
a hit marked `cached` is already on disk. fetch refuses a disallowed licence (exit 2) and
backs off on HTTP 429 (Retry-After, else 5 s doubling, 5 tries). Exit 0 ok, 1 nothing found
or a fetch failed, 2 refused.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

API = "https://commons.wikimedia.org/w/api.php"
UA = "groundup-clips/1.0 (animal-motion reference fetcher)"
DEFAULT_CACHE = paths.cache_dir("clips", create=False)
ALLOWED = ("cc0", "pd", "by", "by-sa")
SLEEP = time.sleep  # patched by the selftest


def classify(short, long_=""):
    """Licence class for a Commons LicenseShortName: cc0, pd, by, by-sa, or None (refused)."""
    s = f"{short or ''} {long_ or ''}".lower()
    if not s.strip():
        return None
    if re.search(r"\bnc\b|non-?commercial|\bnd\b|no-?deriv", s):
        return None
    if "cc0" in s or "cc-zero" in s or "zero" in s.split():
        return "cc0"
    if "public domain" in s or re.search(r"\bpd\b", s) or s.startswith("pd-"):
        return "pd"
    if re.search(r"cc[ -]by[ -]sa|cc-by-sa|attribution[- ]share ?alike", s):
        return "by-sa"
    if re.search(r"cc[ -]by\b|cc-by-\d|\battribution\b", s):
        return "by"
    return None


def safe_name(title):
    t = title.split(":", 1)[1] if title.lower().startswith("file:") else title
    return re.sub(r"[^A-Za-z0-9._()\-]", "_", t.replace(" ", "_"))


def _strip(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h or "")).strip()


def http_get(url, binary=False, tries=5):
    """GET with 429/503 backoff. Returns bytes (binary) or parsed JSON."""
    wait = 5.0
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            return data if binary else json.loads(data.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == tries - 1:
                raise
            ra = e.headers.get("Retry-After") if e.headers else None
            delay = float(ra) if ra and ra.isdigit() else wait
            print(f"clips: HTTP {e.code}, waiting {delay:.0f} s", file=sys.stderr)
            SLEEP(delay)
            wait *= 2
    raise RuntimeError("unreachable")


def _api(params):
    params = dict(params, format="json", formatversion="2")
    return http_get(API + "?" + urllib.parse.urlencode(params))


def info(titles):
    """imageinfo for File: titles -> {title: record}."""
    out = {}
    for i in range(0, len(titles), 40):
        chunk = titles[i:i + 40]
        j = _api({"action": "query", "titles": "|".join(chunk), "prop": "imageinfo",
                  "iiprop": "url|size|mime|mediatype|extmetadata|sha1"})
        for p in j.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            if not ii:
                continue
            md = ii.get("extmetadata", {})
            short = md.get("LicenseShortName", {}).get("value", "")
            out[p["title"]] = {
                "title": p["title"],
                "page": ii.get("descriptionurl", ""),
                "url": ii.get("url", ""),
                "author": _strip(md.get("Artist", {}).get("value", "")),
                "licence": _strip(short),
                "licence_class": classify(_strip(short), md.get("License", {}).get("value", "")),
                "size": [ii.get("width", 0), ii.get("height", 0)],
                "duration_s": ii.get("duration"),
                "bytes": ii.get("size", 0),
                "mime": ii.get("mime", ""),
                "mediatype": ii.get("mediatype", ""),
                "sha1": ii.get("sha1", ""),
            }
    return out


def search(query, licences=ALLOWED, min_px=0, limit=30, cache=DEFAULT_CACHE):
    j = _api({"action": "query", "list": "search", "srsearch": f"{query} filetype:video",
              "srnamespace": "6", "srlimit": str(limit)})
    titles = [h["title"] for h in j.get("query", {}).get("search", [])]
    recs = info(titles) if titles else {}
    hits = []
    for t in titles:
        r = recs.get(t)
        if not r or r["licence_class"] not in licences:
            continue
        if max(r["size"]) < min_px:
            continue
        r["cached"] = os.path.exists(os.path.join(cache, safe_name(t)))
        hits.append(r)
    return hits


def fetch(title, cache=DEFAULT_CACHE, licences=ALLOWED, now=None):
    if not title.lower().startswith("file:"):
        title = "File:" + title
    r = info([title]).get(title)
    if not r:
        # the API normalises titles (underscores -> spaces); take the one record back
        got = info([title])
        r = next(iter(got.values()), None)
    if not r:
        raise LookupError(f"no such file on Commons: {title}")
    if r["licence_class"] not in licences:
        raise PermissionError(f"{r['title']}: licence {r['licence']!r} is not CC0/BY/BY-SA/PD")
    os.makedirs(cache, exist_ok=True)
    dest = os.path.join(cache, safe_name(r["title"]))
    if not os.path.exists(dest):
        data = http_get(r["url"], binary=True)
        if r.get("sha1") and hashlib.sha1(data).hexdigest() != r["sha1"]:
            raise IOError(f"{r['title']}: download does not match Commons sha1 {r['sha1']}")
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dest)
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    side = {k: r[k] for k in ("title", "page", "author", "licence", "licence_class",
                              "duration_s", "size", "url")}
    side["sha256"] = h.hexdigest()
    side["file"] = dest
    side["fetched_at"] = (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(dest + ".json", "w") as f:
        json.dump(side, f, indent=1)
    return side


def sheet(path, fps=1.0, start=None, end=None, cols=6, width=320):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    out = path + "_sheet.jpg"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip() or 0)
    span = (end or dur) - (start or 0)
    n = max(1, min(60, int(span * fps + 0.999)))
    rows = (n + cols - 1) // cols
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if end:
        cmd += ["-t", str(span)]
    vf = (f"fps={fps},scale={width}:-2,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=14:"
          f"fontcolor=white:box=1:boxcolor=black@0.5,tile={cols}x{rows}")
    cmd += ["-vf", vf, "-frames:v", "1", out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        # drawtext needs a font build; fall back to a sheet without timestamps
        cmd[cmd.index("-vf") + 1] = f"fps={fps},scale={width}:-2,tile={cols}x{rows}"
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(p.stderr.strip())
    return out


def _line(r):
    d = f"{r['duration_s']:.0f}s" if r.get("duration_s") else "?s"
    mb = f"{r.get('bytes', 0) / 1e6:.0f}MB"
    c = " cached" if r.get("cached") else ""
    return f"{r['title']}\t{r['licence']}\t{r['size'][0]}x{r['size'][1]}\t{d}\t{mb}{c}"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="clips.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query", nargs="+")
    s.add_argument("--licence", default=",".join(ALLOWED))
    s.add_argument("--min-px", type=int, default=480)
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--json", action="store_true")
    f = sub.add_parser("fetch")
    f.add_argument("titles", nargs="+")
    f.add_argument("--sheet", action="store_true", help="also write a contact sheet")
    sh = sub.add_parser("sheet")
    sh.add_argument("title")
    sh.add_argument("--fps", type=float, default=1.0)
    sh.add_argument("--start", type=float)
    sh.add_argument("--end", type=float)
    sub.add_parser("list")
    a = ap.parse_args(argv)

    if a.cmd == "search":
        lic = tuple(x.strip().lower() for x in a.licence.split(",") if x.strip())
        bad = [x for x in lic if x not in ALLOWED]
        if bad:
            print(f"clips: licence class {bad} is not allowed (only {', '.join(ALLOWED)})", file=sys.stderr)
            return 2
        hits = search(" ".join(a.query), lic, a.min_px, a.limit, a.cache)
        if a.json:
            print(json.dumps(hits, indent=1))
        else:
            for r in hits:
                print(_line(r))
            print(f"{len(hits)} licensed hit(s)", file=sys.stderr)
        return 0 if hits else 1
    if a.cmd == "fetch":
        rc = 0
        for i, t in enumerate(a.titles):
            if i:
                SLEEP(2)
            try:
                side = fetch(t, a.cache)
                print(f"{side['file']}\t{side['licence']}\t{side['sha256'][:12]}")
                if a.sheet:
                    print(sheet(side["file"]))
            except PermissionError as e:
                print(f"clips: refused: {e}", file=sys.stderr)
                rc = max(rc, 2)
            except Exception as e:  # noqa: BLE001 - report and carry on with the rest
                print(f"clips: {t}: {e}", file=sys.stderr)
                rc = max(rc, 1)
        return rc
    if a.cmd == "sheet":
        p = a.title if os.path.exists(a.title) else os.path.join(a.cache, safe_name(a.title))
        print(sheet(p, a.fps, a.start, a.end))
        return 0
    if a.cmd == "list":
        if not os.path.isdir(a.cache):
            return 1
        for n in sorted(os.listdir(a.cache)):
            if n.endswith(".json"):
                try:
                    j = json.load(open(os.path.join(a.cache, n)))
                except ValueError:
                    continue
                print(f"{j.get('title')}\t{j.get('licence')}\t{j.get('file')}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
