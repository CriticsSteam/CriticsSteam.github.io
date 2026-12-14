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
import argparse, collections, concurrent.futures as cf, json, subprocess, sys, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PREFIX = ("tools/", ".github/", "exports/")
SKIP = {".gitignore", ".nojekyll", "LICENSE"}


def published_files():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout.splitlines()
    return [f for f in out if f and not f.startswith(SKIP_PREFIX) and f not in SKIP]


def one(base, f):
    url = base + urllib.parse.quote(f)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CriticsSteam-live-check"})
        with urllib.request.urlopen(req, timeout=60) as r:
            b, st = r.read(), r.status
    except urllib.error.HTTPError as e:
        b, st = b"", e.code
    except Exception:
        b, st = b"", 0
    loc = (ROOT / f).read_bytes()
    if st != 200:
        return f, f"http-{st}"
    if b == loc:
        return f, "ok"
    if not b and loc:
        return f, "empty"
    return f, "differs"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://criticssteam.github.io/")
    ap.add_argument("--only", default="")
    ap.add_argument("--json")
    ap.add_argument("--workers", type=int, default=24)
    a = ap.parse_args()
    files = [f for f in published_files() if f.startswith(a.only)]
    with cf.ThreadPoolExecutor(a.workers) as ex:
        res = dict(ex.map(lambda f: one(a.base, f), files))
    by = collections.defaultdict(list)
    for f, r in res.items():
        by[r].append(f)
    print(f"{len(files)} files: " + ", ".join(f"{k} {len(v)}" for k, v in sorted(by.items())))
    for k, v in sorted(by.items()):
        if k != "ok":
            ext = collections.Counter(Path(f).suffix for f in v)
            print(f"  {k}: {dict(ext)} e.g. {sorted(v)[:8]}")
    if a.json:
        Path(a.json).write_text(json.dumps({k: sorted(v) for k, v in by.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if set(by) <= {"ok"} else 1


if __name__ == "__main__":
    sys.exit(main())
