#!/usr/bin/env python3
"""Selftest for proclib_refs.py: Commons is stubbed, nothing touches the net.

    python3 proclib_refs_selftest.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clips as C       # noqa: E402
import proclib as P     # noqa: E402
import proclib_refs as R  # noqa: E402

FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def md(short, artist, lurl="https://creativecommons.org/licenses/by-sa/4.0"):
    return {"LicenseShortName": {"value": short}, "License": {"value": short.lower()},
            "Artist": {"value": artist}, "LicenseUrl": {"value": lurl}}


FILES = {
    "File:A.jpg": ("CC BY-SA 4.0", '<a href="//x">Jane &amp; Co</a>', "BITMAP"),
    "File:B.jpg": ("CC BY-NC 2.0", "Nope", "BITMAP"),
    "File:C.jpg": ("CC0", "Cee", "BITMAP"),
    "File:D.webm": ("CC BY 4.0", "Dee", "VIDEO"),
}


def api(params):
    if params.get("list") == "categorymembers":
        cat = params["cmtitle"]
        if params["cmtype"] == "subcat":
            return {"query": {"categorymembers": [{"title": "Category:Abies sub"}]}}
        if cat == "Category:Abies_balsamea":
            return {"query": {"categorymembers": [{"title": t} for t in FILES]}}
        return {"query": {"categorymembers": []}}
    if params.get("list") == "search":
        return {"query": {"search": [{"title": "File:A.jpg"}]}}
    pages = []
    for t in params["titles"].split("|"):
        s, a, mt = FILES[t]
        pages.append({"title": t, "imageinfo": [{
            "descriptionurl": "https://commons.wikimedia.org/wiki/" + t, "url": "https://u/" + t,
            "thumburl": "https://t/" + t, "mediatype": mt, "extmetadata": md(s, a, "" if s == "CC0" else "https://creativecommons.org/licenses/by-sa/4.0")}]})
    return {"query": {"pages": pages}}


C._api = api
rows, hints = R.candidates(["Abies_balsamea"], None, ("cc0", "pd", "by", "by-sa"), 12)
check([r["title"] for r in rows] == ["A", "C"], "NC licence and a video are filtered out")
check(rows[0]["author"] == "Jane & Co", "HTML stripped from the author: %r" % rows[0]["author"])
check(rows[1]["licence_url"] == R.CC0_URL, "CC0 without a licence url gets the CC0 deed")
rows2, _ = R.candidates(["Abies_balsamea"], None, ("cc0",), 12)
check([r["title"] for r in rows2] == ["C"], "--licences narrows to cc0")
check(len(R.candidates(["Abies_balsamea"], None, ("cc0", "pd", "by", "by-sa"), 1)[0]) == 1, "--n caps")
_, h = R.candidates(["Nothing_here"], None, ("by",), 12)
check(len(h) == 1 and "no files" in h[0] and "Abies sub" in h[0], "empty category hint names subcategories")

picks = R.parse_picks("1,2", ["1=a tall fir", "2=a fir in snow"], 2)
refs = R.build_refs(rows, picks)
check(len(refs) == 2 and set(refs[0]) == set(P.REF_KEYS), "rows carry the seven keys")
for bad, w in (("1", []), ("3", ["3=x"]), ("1", ["1=x", "2=y"]), ("1,1", ["1=x"]), ("x", [])):
    try:
        R.parse_picks(bad, w, 2)
        check(False, "pick %r %r refused" % (bad, w))
    except ValueError:
        check(True, "pick %r %r refused" % (bad, w))

with tempfile.TemporaryDirectory() as d:
    path = R.write_refs("fir", refs, d)
    check(len(P.load_refs(path)) == 2, "written file passes load_refs")
    try:
        R.write_refs("fir", refs, d)
        check(False, "overwrite refused")
    except ValueError:
        check(True, "overwrite refused")
    R.write_refs("fir", refs[:1], d, force=True)
    check(len(P.load_refs(path)) == 1, "--force replaces")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = R.main(["fir", "--category", "Abies_balsamea", "--pick", "1", "--what", "1=x",
                     "--write", "--refs-dir", d])
    check(rc == 2 and "exists" in buf.getvalue(), "CLI refuses before searching when file exists")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = R.main(["fir", "--category", "Abies_balsamea", "--montage", os.path.join(d, "m.png")])
    out = buf.getvalue()
    check(rc == 0 and " 1 " in out and "Jane & Co" in out, "CLI lists numbered candidates")
    # A season's own list: the sheet's refs_for reads <preset>-<season>.json first.
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = R.main(["larch-autumn", "--category", "Abies_balsamea", "--pick", "1",
                     "--what", "1=x", "--write", "--refs-dir", d])
    check(rc == 0 and os.path.exists(os.path.join(d, "larch-autumn.json")),
          "a season key writes <preset>-<season>.json: %r" % buf.getvalue())
    check(P.refs_for("larch-autumn", "larch", d) == os.path.join(d, "larch-autumn.json"),
          "the season's list is the one its sheet cites")
    for bad in ("larch-monsoon", "Larch", "larch-", "../fir", "larch-autumn-x"):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = R.main([bad, "--category", "Abies_balsamea"])
        check(rc == 2 and "preset key" in buf.getvalue(), "key %r refused" % bad)

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
