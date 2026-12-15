#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare the published site with this checkout, file by file (read-only).

    python3 tools/check_live_site.py                          # https://criticssteam.github.io/
    python3 tools/check_live_site.py --only img/ --json out.json
    python3 tools/check_live_site.py --cache-dir /tmp/live-cache --images-json live-images.json

Every file that GitHub Pages publishes (git ls-files -z minus tools/, .github/, exports/)
is downloaded politely (rate limit, limited concurrency, Retry-After, backoff) and compared
byte for byte with the local copy; images are also decoded. Reports HTTP errors, EMPTY
responses (0 bytes although the repository file is not empty) and other differences.
Successful responses can be stored in --cache-dir so that the image check reuses them.

With --images-json the referenced-image audit of tools/check_images.py --live is done in the
same run, on the same downloaded bytes (each image is downloaded once).

Outcomes and exit codes:
    0  OK             every file verified: HTTP 200, non-empty, byte-identical, images decode
    1  CORRUPTED      at least one real problem (404/other HTTP error, empty, differs,
                      undecodable, wrong content type), even if other files are unverifiable
    2  UNVERIFIABLE   no real problem found, but at least one file could not be verified
                      because of HTTP 429 / 5xx / network errors after all retries or the
                      time budget. Not a pass: the job fails with a distinct message.
    3  ERROR          the check itself could not run (e.g. git failed, local file missing)
"""
import argparse, collections, concurrent.futures as cf, hashlib, io, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import livecheck_lib as lc  # noqa: E402
import check_images  # noqa: E402

ROOT = lc.ROOT
IMG_EXT = {".webp", ".png", ".jpg", ".jpeg", ".gif", ".ico"}


def one(fetcher, cache, base, f):
    """Returns (file, verdict, category, info). Verdicts: ok, empty, differs, http-NNN,
    undecodable, unverifiable."""
    url = lc.live_url(base, f)
    r = lc.get_cached(fetcher, cache, url)
    st, b, h = r["status"], r["body"], r["headers"]
    loc = (ROOT / f).read_bytes()
    info = {"status": st, "len": len(b), "sha": hashlib.sha256(b).hexdigest()[:16], "repo_len": len(loc),
            "attempts": r.get("attempts"), "cached": bool(r.get("cached")),
            "etag": h.get("etag"), "x-cache": h.get("x-cache"), "age": h.get("age")}
    if r["outcome"] == lc.UNVERIFIABLE:
        info["reason"] = r.get("reason")
        return f, "unverifiable", lc.UNVERIFIABLE, info
    if st != 200:
        return f, f"http-{st}", lc.CORRUPTED, info
    if not b and loc:
        return f, "empty", lc.CORRUPTED, info
    if b != loc:
        return f, "differs", lc.CORRUPTED, info
    if Path(f).suffix.lower() in IMG_EXT:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(b)) as im:
                im.load()
        except Exception:
            return f, "undecodable", lc.CORRUPTED, info
    return f, "ok", lc.OK, info


def exit_code(categories):
    cats = set(categories)
    if lc.CORRUPTED in cats:
        return lc.EXIT_CORRUPTED
    if lc.UNVERIFIABLE in cats:
        return lc.EXIT_UNVERIFIABLE
    return lc.EXIT_OK


VERDICT = {0: "OK", 1: "FAILED (corrupted files)", 2: "INCOMPLETE (unverifiable files, not a pass)"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://criticssteam.github.io/")
    ap.add_argument("--only", default="")
    ap.add_argument("--json")
    ap.add_argument("--images-json", help="also audit referenced images (tools/check_images.py --live) in this run")
    lc.add_fetch_args(ap)
    a = ap.parse_args(argv)
    try:
        files = [f for f in lc.published_files() if f.startswith(a.only)]
    except Exception as e:
        print(f"::error::cannot list repository files: {e}")
        return lc.EXIT_USAGE
    missing = [f for f in files if not (ROOT / f).is_file()]
    if missing:
        print(f"::error::local files missing: {missing[:5]}")
        return lc.EXIT_USAGE

    fetcher = lc.make_fetcher(a)
    cache = lc.ResponseCache(a.cache_dir) if a.cache_dir else None
    with cf.ThreadPoolExecutor(max(1, a.workers)) as ex:
        rows = list(ex.map(lambda f: one(fetcher, cache, a.base, f), files))

    res = {f: (v, c) for f, v, c, _ in rows}
    by = collections.defaultdict(list)
    for f, (v, c) in res.items():
        by[v].append(f)
    cats = [c for _, c in res.values()]
    n_ok = sum(1 for c in cats if c == lc.OK)
    n_bad = sum(1 for c in cats if c == lc.CORRUPTED)
    n_unv = sum(1 for c in cats if c == lc.UNVERIFIABLE)
    detail = ", ".join(f"{k} {len(v)}" for k, v in sorted(by.items()) if k != "ok")
    line = f"{len(files)} files: ok {n_ok}, corrupted {n_bad}, unverifiable {n_unv}" + (f" [{detail}]" if detail else "")
    print(line)
    for k, v in sorted(by.items()):
        if k != "ok":
            ext = collections.Counter(Path(f).suffix for f in v)
            print(f"  {k}: {dict(ext)} e.g. {sorted(v)[:8]}")

    img_code = 0
    if a.images_json:
        refs = check_images.collect()
        ires = check_images.check_live(refs, fetcher=fetcher, cache=cache, base=a.base, workers=a.workers)
        _s, img_code = check_images.report(refs, ires, True, a.images_json)
        cats.append({0: lc.OK, 1: lc.CORRUPTED, 2: lc.UNVERIFIABLE}[img_code])

    st = fetcher.stats
    stat_line = (f"HTTP: requests {st['requests']}, cache hits {st['cache_hits']}, 429 responses {st['http_429']}, "
                 f"5xx {st['http_5xx']}, network errors {st['network_errors']}, retries {st['retries']}")
    print(stat_line)
    code = exit_code(cats)
    verdict = VERDICT[code]
    print(f"result: {verdict}, exit code {code}")

    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"### Published site vs repository\n\n**{verdict}**: {line}\n\n{stat_line}\n\n")
            for k, v in sorted(by.items()):
                if k != "ok":
                    cat = "unverifiable" if k == "unverifiable" else "corrupted"
                    fh.write(f"- **{k}** ({cat}): {len(v)} files, e.g. " + ", ".join(chr(96) + x + chr(96) for x in sorted(v)[:10]) + "\n")
            fh.write("\n")
    if os.environ.get("GITHUB_ACTIONS"):
        if n_bad:
            print(f"::error title=Published site is corrupted or differs from the repository::{line}")
        if n_unv:
            print(f"::error title=Live check incomplete: files unverifiable (rate limit / server errors)::{n_unv} of {len(files)} files could not be verified after retries; this is NOT a pass")
    if a.json:
        out = {k: sorted(v) for k, v in by.items()}
        out["_summary"] = {"total": len(files), "ok": n_ok, "corrupted": n_bad, "unverifiable": n_unv,
                           "exit_code": code, "stats": st}
        out["_info"] = {f: i for f, _, _, i in rows if res[f][0] != "ok"}
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
