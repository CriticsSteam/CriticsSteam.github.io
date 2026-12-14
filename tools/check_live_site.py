#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare the published site with this checkout, file by file (read-only).

    python3 tools/check_live_site.py                      # https://criticssteam.github.io/
    python3 tools/check_live_site.py --only img/ --json out.json

Every file that GitHub Pages publishes (git ls-files minus tools/, .github/, exports/)
is downloaded and compared byte for byte with the local copy. Reports HTTP errors,
EMPTY responses (0 bytes although the repository file is not empty) and other
differences. Exit 1 if anything does not match. Run it after a deploy: on 13.12.2026
a Pages deployment served 2575 files (HTML, data/*.js, images) as 0-byte responses
although the uploaded artifact was complete.
"""
import argparse, collections, concurrent.futures as cf, hashlib, io, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PREFIX = ("tools/", ".github/", "exports/")
SKIP = {".gitignore", ".nojekyll", "LICENSE"}


def published_files():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout.splitlines()
    return [f for f in out if f and not f.startswith(SKIP_PREFIX) and f not in SKIP]


IMG_EXT = {".webp", ".png", ".jpg", ".jpeg", ".gif", ".ico"}


def fetch(url, tries=3):
    """(status, body, headers). Network errors (status 0) are retried, HTTP answers are not."""
    err = ""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CriticsSteam-live-check"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, b"", dict(e.headers or {})
        except Exception as e:  # timeout, reset, DNS: transient, retry
            err = type(e).__name__
            time.sleep(1 + i)
    return 0, b"", {"x-error": err}


def one(base, f):
    """Returns (file, verdict, info). Verdicts: ok, empty, differs, http-NNN, undecodable."""
    st, b, h = fetch(base + urllib.parse.quote(f))
    loc = (ROOT / f).read_bytes()
    info = {"status": st, "len": len(b), "sha": hashlib.sha256(b).hexdigest()[:16], "repo_len": len(loc),
            "etag": h.get("etag") or h.get("ETag"), "x-cache": h.get("x-cache"), "age": h.get("age")}
    if st != 200:
        return f, f"http-{st}", info
    if not b and loc:
        return f, "empty", info
    if b != loc:
        return f, "differs", info
    if Path(f).suffix.lower() in IMG_EXT:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(b)) as im:
                im.load()
        except Exception:
            return f, "undecodable", info
    return f, "ok", info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://criticssteam.github.io/")
    ap.add_argument("--only", default="")
    ap.add_argument("--json")
    ap.add_argument("--workers", type=int, default=24)
    a = ap.parse_args()
    files = [f for f in published_files() if f.startswith(a.only)]
    with cf.ThreadPoolExecutor(a.workers) as ex:
        rows = list(ex.map(lambda f: one(a.base, f), files))
    res = {f: v for f, v, _ in rows}
    by = collections.defaultdict(list)
    for f, r in res.items():
        by[r].append(f)
    line = f"{len(files)} files: " + ", ".join(f"{k} {len(v)}" for k, v in sorted(by.items()))
    print(line)
    for k, v in sorted(by.items()):
        if k != "ok":
            ext = collections.Counter(Path(f).suffix for f in v)
            print(f"  {k}: {dict(ext)} e.g. {sorted(v)[:8]}")
    bad = {k: v for k, v in by.items() if k != "ok"}
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write(f"### Published site vs repository\n\n{'FAILED' if bad else 'OK'}: {line}\n\n")
            for k, v in sorted(bad.items()):
                fh.write(f"- **{k}**: {len(v)} files, e.g. `{'`, `'.join(sorted(v)[:10])}`\n")
    if bad and os.environ.get("GITHUB_ACTIONS"):
        print(f"::error title=Published site does not match the repository::{line}")
    if a.json:
        out = {k: sorted(v) for k, v in by.items()}
        out["_info"] = {f: i for f, _, i in rows if res[f] != "ok"}
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
