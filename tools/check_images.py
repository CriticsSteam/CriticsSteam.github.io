#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Image audit of the generated site (read-only).

    python3 tools/check_images.py                 # local: every image referenced by the built HTML / data
    python3 tools/check_images.py --live          # same list, fetched from https://criticssteam.github.io
    python3 tools/check_images.py --live --json out.json

Collects every image URL the published pages can request: <img src>, srcset candidates,
<source srcset>, og:image, inline style url(...), and the card images that v3.js renders
from data/archive.js. For each image checks: the file exists with exactly this
(case-sensitive) path, the magic bytes match the extension (RIFF/WEBP, JPEG, PNG, GIF),
the file is not empty / not a Git LFS pointer / not HTML, and Pillow can fully decode it.
With --live: HTTP status, Content-Type and that the downloaded bytes equal the local file.
Live downloads are polite (rate limit, limited concurrency, Retry-After, backoff; see
tools/livecheck_lib.py) and reuse responses stored in --cache-dir by check_live_site.py.
Exit codes: 0 OK; 1 broken images (real problem); 2 no broken image, but some images could
not be checked because HTTP 429 / 5xx / network errors persisted after all retries
(unverifiable, not a pass).
"""
import argparse, collections, concurrent.futures as cf, io, json, os, re, sys, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import livecheck_lib as lc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://criticssteam.github.io/"
IMG_EXT = (".webp", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".avif")


def _js(path):
    s = path.read_text(encoding="utf-8")
    return json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))


def collect():
    """{site-relative path: set(page or data file that references it)}"""
    refs = collections.defaultdict(set)
    attr = re.compile(r'''(?:src|srcset|content|href|poster|data-src)="([^"]+)"''')
    style = re.compile(r'url\(([^)]+)\)')
    for f in ROOT.rglob("*.html"):
        rel = f.relative_to(ROOT)
        if rel.parts[0] in (".git", "exports", "node_modules", "tools", "browser-shots"):
            continue
        h = f.read_text(encoding="utf-8", errors="replace")
        cands = []
        for v in attr.findall(h):
            cands += [c.strip().split(" ")[0] for c in v.split(",")] if " " in v else [v]
        cands += [u.strip("'\" ") for u in style.findall(h)]
        for u in cands:
            u = u.replace("&amp;", "&")
            path = urllib.parse.urlparse(u).path
            if not path.lower().endswith(IMG_EXT):
                continue
            if u.startswith(SITE):
                key = urllib.parse.unquote(path.lstrip("/"))
            elif re.match(r"^[a-z]+:", u) or u.startswith("//"):
                continue  # external image
            else:
                key = urllib.parse.unquote(str((Path(rel.parent) / path).as_posix()))
                key = str(Path(key).as_posix())
                parts = []
                for p in key.split("/"):
                    if p == "..":
                        parts.pop()
                    elif p not in ("", "."):
                        parts.append(p)
                key = "/".join(parts)
            refs[key].add(str(rel))
    # cards rendered by v3.js from data/archive.js
    A = _js(ROOT / "data" / "archive.js")
    for r in A["posts"]:
        img, imgf = r[8], r[9]
        if not img:
            continue
        ext = ".webp" if imgf in ("w", "W") else ".jpg"
        th = imgf in ("w", "j")
        if th:
            refs[img + "t" + ext].add("data/archive.js:" + r[0])
        refs[img + ext].add("data/archive.js:" + r[0])
    return refs


def sniff(b):
    if not b:
        return "empty"
    if b.startswith(b"version https://git-lfs"):
        return "lfs-pointer"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if b[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if b.lstrip()[:1] == b"<":
        return "svg" if b"<svg" in b[:500] else "html"
    return "unknown"


EXPECT = {".webp": "webp", ".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".gif": "gif", ".svg": "svg"}


def check_bytes(key, b):
    """Return (reason or None, info)."""
    kind = sniff(b)
    ext = Path(key).suffix.lower()
    if kind in ("empty", "lfs-pointer", "html", "unknown"):
        return kind, {}
    if EXPECT.get(ext) != kind:
        return f"ext-{ext[1:]}-but-{kind}", {}
    if kind == "svg":
        return None, {"bytes": len(b)}
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(b))
        im.load()
        return None, {"bytes": len(b), "w": im.width, "h": im.height}
    except Exception as e:  # truncated / corrupt
        return f"decode-error", {"error": str(e)[:120]}


def exact_case_exists(key):
    p = ROOT
    for part in key.split("/"):
        try:
            names = {c.name for c in p.iterdir()} if p.is_dir() else set()
        except OSError:
            return False
        if part not in names:
            return False
        p = p / part
    return p.is_file()


def check_local(refs):
    res = {}
    dir_cache = {}
    for key in sorted(refs):
        f = ROOT / key
        d = str(f.parent)
        if d not in dir_cache:
            dir_cache[d] = {c.name for c in f.parent.iterdir()} if f.parent.is_dir() else set()
        if f.name not in dir_cache[d]:
            low = {n.lower(): n for n in dir_cache[d]}
            res[key] = ("case-mismatch" if f.name.lower() in low else "missing", {})
            continue
        res[key] = check_bytes(key, f.read_bytes())
    return res


UNVERIFIABLE_PREFIX = "unverifiable"


def check_live(refs, fetcher=None, cache=None, base=SITE, workers=4):
    """{key: (reason or None, info)}. reason 'unverifiable-...' = could not be checked."""
    fetcher = fetcher or lc.Fetcher()
    res = {}

    def one(key):
        r = lc.get_cached(fetcher, cache, lc.live_url(base, key))
        st, ct, b = r["status"], r["headers"].get("content-type", ""), r["body"]
        if r["outcome"] == lc.UNVERIFIABLE:
            return key, (f"unverifiable-{r.get('reason', '').split(' ')[0] or 'unknown'}",
                         {"status": st, "reason": r.get("reason"), "attempts": r.get("attempts")})
        if st != 200:
            return key, (f"http-{st}", {"ct": ct})
        reason, info = check_bytes(key, b)
        want = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml"}.get(Path(key).suffix.lower())
        if not reason and want and not ct.startswith(want):
            reason = f"content-type-{ct}"
        local = ROOT / key
        if not reason and local.is_file() and local.read_bytes() != b:
            reason = "live-differs-from-repo"
        info.update({"status": st, "ct": ct, "cached": bool(r.get("cached"))})
        return key, (reason, info)

    with cf.ThreadPoolExecutor(max(1, workers)) as ex:
        for key, r in ex.map(one, sorted(refs)):
            res[key] = r
    return res


def summarize(refs, res):
    bad = {k: v for k, v in res.items() if v[0]}
    by = collections.defaultdict(list)
    for k, (reason, _i) in bad.items():
        by[reason].append(k)
    unver = {k for k, v in bad.items() if v[0].startswith(UNVERIFIABLE_PREFIX)}
    sizes = [v[1].get("bytes", 0) for v in res.values() if not v[0]]
    big = sorted(((v[1].get("bytes", 0), k) for k, v in res.items() if not v[0]), reverse=True)[:10]
    out = {"total": len(res), "ok": len(res) - len(bad), "broken": len(bad) - len(unver),
           "unverifiable": len(unver),
           "by_reason": {r: sorted(ks) for r, ks in by.items()},
           "posts_affected": sorted({x.split(":")[-1].replace("post/", "").replace(".html", "")
                                     for k in bad if k not in unver for x in refs[k]}),
           "total_bytes_ok": sum(sizes), "largest": big}
    out["exit_code"] = 1 if out["broken"] else (2 if out["unverifiable"] else 0)
    return out


def report(refs, res, live, json_path=None):
    s = summarize(refs, res)
    code = s["exit_code"]
    verdict = {0: "OK", 1: "FAILED (broken images)", 2: "INCOMPLETE (unverifiable images, not a pass)"}[code]
    line = (f"{'live' if live else 'local'}: {s['total']} images referenced, ok {s['ok']}, "
            f"broken {s['broken']}, unverifiable {s['unverifiable']}")
    print(line)
    for r, ks in s["by_reason"].items():
        print(f"  {r}: {len(ks)}  e.g. {ks[:5]}")
    if s["broken"]:
        print("  posts affected:", s["posts_affected"][:50])
    print("  largest:", [(k, b) for b, k in s["largest"][:5]])
    if live:
        print(f"images result: {verdict}, exit code {code}")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"### Images ({'live' if live else 'local'})\n\n**{verdict}**: "
                     f"{s['total']} referenced, ok {s['ok']}, broken {s['broken']}, unverifiable {s['unverifiable']}\n\n")
            for r, ks in s["by_reason"].items():
                cat = "unverifiable" if r.startswith(UNVERIFIABLE_PREFIX) else "broken"
                fh.write(f"- **{r}** ({cat}): {len(ks)}, e.g. " + ", ".join(chr(96) + str(x) + chr(96) for x in ks[:8]) + "\n")
            fh.write("\n")
    if os.environ.get("GITHUB_ACTIONS"):
        if s["broken"]:
            print(f"::error title=Broken images::{s['broken']} of {s['total']} referenced images are broken")
        if s["unverifiable"]:
            print(f"::error title=Image check incomplete: images unverifiable (rate limit / server errors)::"
                  f"{s['unverifiable']} of {s['total']} referenced images could not be checked after retries; this is NOT a pass")
    if json_path:
        Path(json_path).write_text(json.dumps({"summary": s, "results": res, "refs": {k: sorted(v) for k, v in refs.items()}},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
    return s, code


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("--base", default=SITE)
    lc.add_fetch_args(ap)
    a = ap.parse_args(argv)
    refs = collect()
    if a.live:
        cache = lc.ResponseCache(a.cache_dir) if a.cache_dir else None
        res = check_live(refs, fetcher=lc.make_fetcher(a), cache=cache, base=a.base, workers=a.workers)
    else:
        res = check_local(refs)
    _s, code = report(refs, res, a.live, a.json)
    return code


if __name__ == "__main__":
    sys.exit(main())
