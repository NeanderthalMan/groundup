#!/usr/bin/env python3
"""Selftest for clips.py — runs against recorded Commons API responses, never the network."""
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clips as C  # noqa: E402

BODY = b"fake-webm-bytes"
# Recorded 2026-11-06 from action=query&prop=imageinfo (trimmed to the fields read).
WATER = {"title": "File:Water monitor (Varanus salvator).webm", "imageinfo": [{
    "size": 35613193, "width": 1280, "height": 720, "duration": 29.771,
    "url": "https://upload.wikimedia.org/wikipedia/commons/5/5f/Water_monitor_%28Varanus_salvator%29.webm",
    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Water_monitor_(Varanus_salvator).webm",
    "sha1": hashlib.sha1(BODY).hexdigest(), "mime": "video/webm", "mediatype": "VIDEO",
    "extmetadata": {"LicenseShortName": {"value": "CC BY 2.0"}, "License": {"value": "cc-by-2.0"},
                    "Artist": {"value": "<a href=\"//commons.wikimedia.org/wiki/User:x\">Eric Gropp</a>"}}}]}
NC = {"title": "File:Some NC clip.webm", "imageinfo": [{
    "size": 10, "width": 1920, "height": 1080, "duration": 5, "url": "https://x/nc.webm",
    "descriptionurl": "https://x/nc", "sha1": "", "mime": "video/webm", "mediatype": "VIDEO",
    "extmetadata": {"LicenseShortName": {"value": "CC BY-NC-SA 4.0"}, "Artist": {"value": "A"}}}]}
TINY = {"title": "File:Varanus komodoensis3.ogv", "imageinfo": [{
    "size": 3000000, "width": 320, "height": 240, "duration": 14.0, "url": "https://x/k3.ogv",
    "descriptionurl": "https://x/k3", "sha1": "", "mime": "video/ogg", "mediatype": "VIDEO",
    "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 3.0"}, "Artist": {"value": "B"}}}]}
PAGES = {p["title"]: p for p in (WATER, NC, TINY)}

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def fake_api(params):
    if params.get("list") == "search":
        return {"query": {"search": [{"title": t} for t in PAGES]}}
    return {"query": {"pages": [PAGES[t] for t in params["titles"].split("|") if t in PAGES]}}


C._api = fake_api
C.SLEEP = lambda s: None

# licence classes
for short, want in [("CC0", "cc0"), ("Public domain", "pd"), ("PD-USGov", "pd"), ("CC BY 2.0", "by"),
                    ("CC BY-SA 3.0", "by-sa"), ("CC BY-SA 4.0", "by-sa"), ("CC BY-NC-SA 4.0", None),
                    ("CC BY-ND 4.0", None), ("GFDL", None), ("", None)]:
    check(f"classify {short!r} -> {want}", C.classify(short) == want)

with tempfile.TemporaryDirectory() as cache:
    hits = C.search("Varanus", min_px=480, cache=cache)
    titles = [h["title"] for h in hits]
    check("search keeps the CC BY clip", WATER["title"] in titles)
    check("search drops the NC clip", NC["title"] not in titles)
    check("search drops a clip under --min-px", TINY["title"] not in titles)
    check("search keeps it with --min-px 0", TINY["title"] in [h["title"] for h in C.search("V", min_px=0, cache=cache)])
    check("search --licence by-sa only drops CC BY", WATER["title"] not in
          [h["title"] for h in C.search("V", licences=("by-sa",), min_px=0, cache=cache)])
    check("author HTML is stripped", hits[0]["author"] == "Eric Gropp")

    calls = {"n": 0}

    def flaky(url, binary=False, tries=5):
        calls["n"] += 1
        return BODY
    C.http_get = flaky
    side = C.fetch(WATER["title"], cache, now=__import__("datetime").datetime(2026, 11, 6))
    check("fetch writes the clip", os.path.exists(side["file"]) and open(side["file"], "rb").read() == BODY)
    sc = json.load(open(side["file"] + ".json"))
    for k in ("title", "page", "author", "licence", "licence_class", "sha256", "duration_s", "size", "file", "fetched_at"):
        check(f"sidecar has {k}", k in sc)
    check("sidecar sha256 is the file's", sc["sha256"] == hashlib.sha256(BODY).hexdigest())
    check("sidecar fetched_at", sc["fetched_at"] == "2026-11-06T00:00:00Z")
    C.fetch(WATER["title"], cache)
    check("a cached clip is not downloaded again", calls["n"] == 1)
    check("search flags it cached", [h for h in C.search("V", cache=cache) if h["title"] == WATER["title"]][0]["cached"])
    try:
        C.fetch(NC["title"], cache)
        check("fetch refuses an NC licence", False)
    except PermissionError:
        check("fetch refuses an NC licence", True)
    PAGES[WATER["title"]]["imageinfo"][0]["sha1"] = "0" * 40
    os.remove(side["file"])
    try:
        C.fetch(WATER["title"], cache)
        check("fetch refuses a sha1 mismatch", False)
    except IOError:
        check("fetch refuses a sha1 mismatch", True)
    check("a refused download leaves no file", not os.path.exists(side["file"]))

# 429 backoff in the real http_get
import importlib  # noqa: E402
C2 = importlib.reload(C)
slept = []
C2.SLEEP = slept.append
seq = [urllib.error.HTTPError("u", 429, "Too Many", {"Retry-After": "7"}, io.BytesIO(b"")),
       urllib.error.HTTPError("u", 429, "Too Many", {}, io.BytesIO(b""))]


class R(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_open(req, timeout=0):
    if seq:
        raise seq.pop(0)
    return R(b'{"ok": 1}')


C2.urllib.request.urlopen = fake_open
check("http_get retries through two 429s", C2.http_get("https://x") == {"ok": 1})
check("honours Retry-After then backs off", slept == [7.0, 10.0])
check("safe_name", C2.safe_name("File:Water monitor (Varanus salvator).webm") == "Water_monitor_(Varanus_salvator).webm")

print(f"{'FAIL' if fails else 'PASS'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
