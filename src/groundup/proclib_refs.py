#!/usr/bin/env python3
"""proclib.py refs — find licensed Commons photos for a preset and write its proclib_refs JSON.

    proclib.py refs PRESET (--category NAME ... | --search TEXT) [--licences cc0,pd,by,by-sa]
                        [--n 12] [--pick 1,4,7 --what 1="what it shows" ...] [--write [--force]]

Without --pick: a numbered candidate list (licence, author as plain text, title) and the path of
a labelled montage PNG of the thumbs, so the choice is made by looking. With --pick: the
<refs dir>/<PRESET>.json rows (the refs dir is $GROUNDUP_PROCLIB_REFS, else the library's
data/proclib_refs/), checked by ``load_refs`` itself; every pick
needs a ``--what N=TEXT`` (what the photo shows is the one field only a person can write).
--write saves them and refuses to overwrite an existing list unless --force. Candidate numbers
are the list order of the same --category/--search/--licences/--n, so pass them unchanged.
PRESET may also be a seasonal preset's library key (larch-autumn, birch-winter): that season's
sheet cites its own list before the preset's (``refs_for``). The Commons client is clips.py's (licence classes, User-Agent, 429 backoff).
"""
import argparse
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clips as C  # noqa: E402
import paths  # noqa: E402

# The reference-photo lists (Commons metadata only) for the library presets ship in
# data/proclib_refs/; $GROUNDUP_PROCLIB_REFS points at a caller's own folder instead.
REFS_DIR = paths.getenv("GROUNDUP_PROCLIB_REFS") or paths.data_dir("proclib_refs")
CACHE = os.environ.get("PROCLIB_REFS_CACHE") or paths.cache_dir("proclib_refs", create=False)
THUMB_W = 960
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")
# A preset key, or a seasonal preset's library key (``<preset>-<season>``): the sheet's
# refs_for reads ``<key>.json`` first, so a season can cite its own photos.
KEY_RE = re.compile(r"^[a-z0-9_]+(-(summer|autumn|winter|spring))?$")


def plain(text):
    """Commons metadata (Artist, descriptions) comes as HTML: tags gone, entities decoded."""
    return re.sub(r"\s+", " ", C._strip(text)).strip()


def _imageinfo(titles):
    out = {}
    for i in range(0, len(titles), 40):
        j = C._api({"action": "query", "titles": "|".join(titles[i:i + 40]), "prop": "imageinfo",
                    "iiprop": "url|size|mime|mediatype|extmetadata", "iiurlwidth": str(THUMB_W)})
        for p in j.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            if ii:
                out[p["title"]] = ii
    return out


def _row(title, ii):
    md = ii.get("extmetadata", {})
    val = lambda k: (md.get(k) or {}).get("value", "")  # noqa: E731
    short = plain(val("LicenseShortName"))
    cls = C.classify(short, val("License"))
    page = ii.get("descriptionurl", "")
    lurl = plain(val("LicenseUrl")) or (CC0_URL if cls == "cc0" else page)
    name = title.split(":", 1)[-1]
    return {
        "title": plain(val("ObjectName")) or os.path.splitext(name)[0].replace("_", " "),
        "url": page, "thumb": ii.get("thumburl") or ii.get("url", ""),
        "author": plain(val("Artist")) or "unknown", "licence": short, "licence_url": lurl,
        "class": cls, "image": ii.get("mediatype") == "BITMAP" or
        name.lower().endswith(IMAGE_EXT),
    }


def candidates(categories=(), search=None, licences=C.ALLOWED, n=12):
    """(rows, hints). Rows are licensed bitmap files, in Commons' own order, at most n."""
    titles, hints = [], []
    for cat in categories:
        cat = re.sub(r"^category:", "", cat.strip(), flags=re.I).replace(" ", "_")
        j = C._api({"action": "query", "list": "categorymembers", "cmtitle": "Category:" + cat,
                    "cmtype": "file", "cmlimit": "100"})
        got = [m["title"] for m in j.get("query", {}).get("categorymembers", [])]
        if not got:
            sj = C._api({"action": "query", "list": "categorymembers", "cmtitle": "Category:" + cat,
                         "cmtype": "subcat", "cmlimit": "12"})
            subs = [m["title"] for m in sj.get("query", {}).get("categorymembers", [])]
            hints.append("category %s holds no files%s; try --search TEXT" % (
                cat, " (subcategories: %s)" % ", ".join(s.split(":", 1)[1] for s in subs)
                if subs else ""))
        titles += got
    if search:
        j = C._api({"action": "query", "list": "search", "srsearch": search + " filetype:bitmap",
                    "srnamespace": "6", "srlimit": "50"})
        titles += [h["title"] for h in j.get("query", {}).get("search", [])]
    titles = list(dict.fromkeys(titles))
    infos = _imageinfo(titles) if titles else {}
    rows, dropped = [], 0
    for t in titles:
        r = _row(t, infos[t]) if t in infos else None
        if r and r["image"] and r["class"] in licences:
            rows.append(r)
        else:
            dropped += 1
        if len(rows) >= n:
            break
    if titles and not rows:
        hints.append("%d file(s) found, none a bitmap under --licences %s" % (
            len(titles), ",".join(licences)))
    return rows, hints


def montage(rows, out, cols=4, cell=320):
    """A PNG of the thumbs with their numbers drawn on, or None when PIL is missing."""
    try:
        from PIL import Image, ImageDraw
        import io
    except ImportError:
        return None
    rws = (len(rows) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rws * cell), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(rows):
        x, y = (i % cols) * cell, (i // cols) * cell
        try:
            im = Image.open(io.BytesIO(C.http_get(r["thumb"], binary=True))).convert("RGB")
            im.thumbnail((cell - 4, cell - 4))
            sheet.paste(im, (x + 2, y + 2))
        except Exception as ex:  # one bad thumb must not lose the sheet
            d.text((x + 8, y + 40), "no thumb: %s" % ex, fill="red")
        d.rectangle((x, y, x + 34, y + 22), fill="black")
        d.text((x + 8, y + 5), str(i + 1), fill="white")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sheet.save(out)
    return out


def parse_picks(pick, whats, count):
    """--pick 1,3 and --what 1=text 3=text -> [(index0, what)], every pick needing its words."""
    try:
        idx = [int(x) for x in pick.split(",") if x.strip()]
    except ValueError:
        raise ValueError("--pick is numbers from the list, e.g. 1,4,7")
    if not idx or len(set(idx)) != len(idx):
        raise ValueError("--pick needs distinct numbers")
    bad = [i for i in idx if not 1 <= i <= count]
    if bad:
        raise ValueError("--pick %s is outside 1-%d" % (",".join(map(str, bad)), count))
    wh = {}
    for w in whats or []:
        m = re.match(r"^(\d+)=(.+)$", w.strip(), re.S)
        if not m:
            raise ValueError("--what is N=TEXT, got %r" % w)
        wh[int(m.group(1))] = m.group(2).strip()
    stray = sorted(set(wh) - set(idx))
    if stray:
        raise ValueError("--what for %s, which is not picked" % ",".join(map(str, stray)))
    lack = [i for i in idx if not wh.get(i)]
    if lack:
        raise ValueError("every pick needs --what N=TEXT (what the photo shows); missing: %s"
                         % ",".join(map(str, lack)))
    return [(i - 1, wh[i]) for i in idx]


def build_refs(rows, picks):
    out = [{"url": rows[i]["url"], "thumb": rows[i]["thumb"], "title": rows[i]["title"],
            "author": rows[i]["author"], "licence": rows[i]["licence"],
            "licence_url": rows[i]["licence_url"], "what": w} for i, w in picks]
    # The sheet's own reader decides whether a list is acceptable.
    import proclib as P
    fd, tmp = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out, fh)
        P.load_refs(tmp)
    finally:
        os.unlink(tmp)
    return out


def write_refs(preset, refs, refs_dir=REFS_DIR, force=False):
    path = os.path.join(refs_dir, preset + ".json")
    if os.path.exists(path) and not force:
        raise ValueError("%s exists; --force replaces it" % path)
    os.makedirs(refs_dir, exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump(refs, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(path + ".part", path)
    return path


def main(argv, prog="proclib.py refs"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n")[0])
    ap.add_argument("preset")
    ap.add_argument("--category", action="append", default=[], metavar="NAME")
    ap.add_argument("--search", metavar="TEXT")
    ap.add_argument("--licences", default=",".join(C.ALLOWED),
                    help="cc0,pd,by,by-sa (default all four)")
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--pick", metavar="N,N,...")
    ap.add_argument("--what", action="append", metavar="N=TEXT")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--montage", help="PNG path (default under the proclib_refs cache)")
    ap.add_argument("--refs-dir", default=REFS_DIR)
    a = ap.parse_args(argv)
    try:
        if not KEY_RE.match(a.preset):
            raise ValueError("PRESET is a preset key like fir or pine_scots, or a season's "
                             "library key like larch-autumn")
        if not a.category and not a.search:
            raise ValueError("give --category NAME or --search TEXT")
        if a.write and not a.pick:
            raise ValueError("--write needs --pick")
        lic = tuple(x.strip() for x in a.licences.split(",") if x.strip())
        if not lic or any(x not in C.ALLOWED for x in lic):
            raise ValueError("--licences is some of %s" % ",".join(C.ALLOWED))
        if a.write and not a.force and os.path.exists(os.path.join(a.refs_dir, a.preset + ".json")):
            raise ValueError("%s exists; --force replaces it"
                             % os.path.join(a.refs_dir, a.preset + ".json"))
        rows, hints = candidates(a.category, a.search, lic, a.n)
        if not a.pick:
            for i, r in enumerate(rows, 1):
                print("%2d  %-9s %-28.28s %s" % (i, r["licence"], r["author"], r["title"]))
            for h in hints:
                print("hint: " + h)
            if not rows:
                print("no licensed candidates")
                return 1
            out = a.montage or os.path.join(CACHE, "%s.png" % a.preset)
            m = montage(rows, out)
            print("[montage] %s" % m if m else "[montage] skipped (PIL missing)")
            return 0
        refs = build_refs(rows, parse_picks(a.pick, a.what, len(rows)))
        if a.write:
            print("wrote %s (%d photo(s))" % (write_refs(a.preset, refs, a.refs_dir, a.force),
                                              len(refs)))
        else:
            print(json.dumps(refs, indent=1, ensure_ascii=False))
        return 0
    except ValueError as ex:
        print("refused: %s" % ex)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], prog="proclib_refs.py"))
