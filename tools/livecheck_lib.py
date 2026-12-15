#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the live-site checks (tools/check_live_site.py, tools/check_images.py).

* published file list via `git ls-files -z` (NUL separated, UTF-8, never the
  core.quotePath "\\320\\260..." escaped form);
* correct URL encoding of site paths;
* a polite HTTP fetcher: limited request rate (token bucket), limited concurrency,
  Retry-After (seconds or HTTP-date) honoured, exponential backoff with jitter on
  429 / 5xx / network errors, bounded retries and a total time budget;
* an on-disk response cache so that the two live checks download each URL once.

Outcome categories used by the checks:
  ok             verified
  corrupted      real problem: HTTP 404/other 4xx, empty body, bytes differ from the
                 repository, wrong content type, image does not decode
  unverifiable   could not be checked: HTTP 429 / 5xx / network error persisted after all
                 retries, or the time budget ran out. NOT a pass.
"""
import email.utils
import hashlib
import json
import os
import random
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PREFIX = ("tools/", ".github/", "exports/")
SKIP = {".gitignore", ".nojekyll", "LICENSE"}
UA = "CriticsSteam-live-check (+https://github.com/CriticsSteam/CriticsSteam.github.io)"

OK, CORRUPTED, UNVERIFIABLE = "ok", "corrupted", "unverifiable"
EXIT_OK, EXIT_CORRUPTED, EXIT_UNVERIFIABLE, EXIT_USAGE = 0, 1, 2, 3
RETRY_STATUSES = {408, 425, 429, 500, 502, 503, 504}


def published_files(root=ROOT, ref=None):
    """Every file GitHub Pages publishes, from `git ls-files -z`. Paths are decoded as UTF-8
    and are never C-quoted, whatever core.quotePath is set to."""
    cmd = ["git", "ls-files", "-z"] if ref is None else ["git", "ls-tree", "-r", "-z", "--name-only", ref]
    out = subprocess.run(cmd, capture_output=True, cwd=root, check=True).stdout
    files = [p.decode("utf-8") for p in out.split(b"\0") if p]
    return [f for f in files if not f.startswith(SKIP_PREFIX) and f not in SKIP]


def live_url(base, path):
    """Site URL for a repo path: UTF-8 percent-encoding, '/' kept."""
    if not base.endswith("/"):
        base += "/"
    return base + urllib.parse.quote(path.lstrip("/"), safe="/")


def parse_retry_after(value, now=None):
    """Retry-After header -> seconds to wait (float >= 0), or None if absent/unparseable."""
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    try:
        return max(0.0, float(int(value)))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        import datetime
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    now = time.time() if now is None else now
    return max(0.0, dt.timestamp() - now)


class RateLimiter:
    """Token bucket shared by all worker threads: at most `rate` requests per second
    (burst <= `burst`), plus a global pause that any 429/503 can extend for everyone."""

    def __init__(self, rate=4.0, burst=None, clock=time.monotonic, sleep=time.sleep):
        self.rate = float(rate)
        self.capacity = float(burst if burst is not None else max(1.0, rate))
        self.tokens = self.capacity
        self.clock, self.sleep = clock, sleep
        self.updated = clock()
        self.paused_until = 0.0
        self.lock = threading.Lock()

    def pause(self, seconds):
        with self.lock:
            self.paused_until = max(self.paused_until, self.clock() + max(0.0, seconds))

    def acquire(self):
        while True:
            with self.lock:
                now = self.clock()
                if now < self.paused_until:
                    wait = self.paused_until - now
                    self.updated = now  # no burst of accumulated tokens after a 429 pause
                else:
                    self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                    self.updated = now
                    if self.tokens >= 1.0:
                        self.tokens -= 1.0
                        return
                    wait = (1.0 - self.tokens) / self.rate
            self.sleep(wait)


def backoff_delay(attempt, base=2.0, cap=60.0, rand=random.random):
    """Exponential backoff with jitter for retry number `attempt` (0-based):
    d = min(cap, base * 2**attempt); result in [d/2, d]  ("equal jitter")."""
    d = min(cap, base * (2 ** attempt))
    return d / 2 + rand() * d / 2


def urllib_transport(url, timeout):
    """GET url -> (status, headers dict (lower-case keys), body). Network errors raise."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        body = b""
        try:
            body = e.read()
        except Exception:
            pass
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, body


class Fetcher:
    """Polite GET with retries. fetch() returns a dict:
       {status, headers, body, attempts, retries_429, outcome, reason}
    outcome: 'response' (a final HTTP answer, including 404 etc.),
             'unverifiable' (429/5xx/network persisted or budget exhausted)."""

    def __init__(self, rate=4.0, retries=6, backoff_base=2.0, backoff_cap=60.0, max_retry_after=300.0,
                 budget=3300.0, timeout=60.0, transport=urllib_transport, limiter=None,
                 sleep=time.sleep, clock=time.monotonic, rand=random.random, wall=time.time):
        self.retries = retries
        self.backoff_base, self.backoff_cap = backoff_base, backoff_cap
        self.max_retry_after = max_retry_after
        self.timeout = timeout
        self.transport = transport
        self.sleep, self.clock, self.rand, self.wall = sleep, clock, rand, wall
        self.limiter = limiter or RateLimiter(rate, clock=clock, sleep=sleep)
        self.deadline = clock() + budget
        self.lock = threading.Lock()
        self.stats = {"requests": 0, "http_429": 0, "http_5xx": 0, "network_errors": 0, "retries": 0,
                      "cache_hits": 0, "wait_seconds": 0.0}

    def _count(self, key, n=1):
        with self.lock:
            self.stats[key] += n

    def _sleep(self, seconds):
        seconds = max(0.0, seconds)
        self._count("wait_seconds", seconds)
        self.sleep(seconds)

    def fetch(self, url):
        attempts, n429 = 0, 0
        last_status, last_reason, headers = 0, "", {}
        for attempt in range(self.retries + 1):
            if self.clock() >= self.deadline:
                return {"status": last_status, "headers": headers, "body": b"", "attempts": attempts,
                        "retries_429": n429, "outcome": UNVERIFIABLE,
                        "reason": f"time budget exhausted (last: {last_reason or last_status})"}
            self.limiter.acquire()
            attempts += 1
            self._count("requests")
            try:
                status, headers, body = self.transport(url, self.timeout)
            except Exception as e:  # timeout, reset, DNS
                status, headers, body = 0, {}, b""
                last_reason = f"network-{type(e).__name__}"
                self._count("network_errors")
            else:
                last_reason = f"http-{status}"
            last_status = status
            if status and status not in RETRY_STATUSES:
                return {"status": status, "headers": headers, "body": body, "attempts": attempts,
                        "retries_429": n429, "outcome": "response", "reason": ""}
            if status == 429:
                n429 += 1
                self._count("http_429")
            elif status >= 500:
                self._count("http_5xx")
            if attempt == self.retries:
                break
            delay = backoff_delay(attempt, self.backoff_base, self.backoff_cap, self.rand)
            ra = parse_retry_after(headers.get("retry-after"), self.wall()) if status in (429, 503) else None
            if ra is not None:
                delay = max(delay, min(ra, self.max_retry_after))
                if ra > self.max_retry_after:
                    last_reason += f" (Retry-After {ra:.0f}s exceeds limit)"
                    break
            if status in (429, 503):
                # slow down every worker, not only this one
                self.limiter.pause(delay)
            self._count("retries")
            self._sleep(delay)
        return {"status": last_status, "headers": headers, "body": b"", "attempts": attempts,
                "retries_429": n429, "outcome": UNVERIFIABLE,
                "reason": f"{last_reason} after {attempts} attempts"}


class ResponseCache:
    """On-disk cache of successful (HTTP 200) responses, keyed by URL. Lets the image check
    reuse the bytes already downloaded by the file check. Only complete 200 bodies are stored."""

    def __init__(self, directory):
        self.dir = Path(directory) if directory else None
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def _paths(self, url):
        h = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.dir / (h + ".body"), self.dir / (h + ".json")

    def get(self, url):
        if not self.dir:
            return None
        bp, mp = self._paths(url)
        try:
            meta = json.loads(mp.read_text(encoding="utf-8"))
            body = bp.read_bytes()
        except (OSError, ValueError):
            return None
        if meta.get("url") != url or hashlib.sha256(body).hexdigest() != meta.get("sha256"):
            return None
        return {"status": meta["status"], "headers": meta.get("headers", {}), "body": body,
                "attempts": 0, "retries_429": 0, "outcome": "response", "reason": "", "cached": True}

    def put(self, url, res):
        if not self.dir or res.get("outcome") != "response" or res.get("status") != 200:
            return
        bp, mp = self._paths(url)
        keep = {k: v for k, v in res.get("headers", {}).items()
                if k in ("content-type", "content-length", "etag", "last-modified", "x-cache", "age")}
        with self.lock:
            tmp = bp.with_suffix(".tmp")
            tmp.write_bytes(res["body"])
            os.replace(tmp, bp)
            mp.write_text(json.dumps({"url": url, "status": 200, "headers": keep,
                                      "sha256": hashlib.sha256(res["body"]).hexdigest()}), encoding="utf-8")


def get_cached(fetcher, cache, url):
    """Fetch url once: from the cache if a previous check stored it, else over HTTP."""
    if cache is not None:
        hit = cache.get(url)
        if hit is not None:
            fetcher._count("cache_hits")
            return hit
    res = fetcher.fetch(url)
    if cache is not None:
        cache.put(url, res)
    return res


def add_fetch_args(ap, default_budget=3300.0):
    ap.add_argument("--rate", type=float, default=4.0, help="max requests per second (default 4)")
    ap.add_argument("--workers", type=int, default=4, help="parallel downloads (default 4)")
    ap.add_argument("--retries", type=int, default=6, help="retries per URL after the first try (default 6)")
    ap.add_argument("--budget", type=float, default=default_budget,
                    help="total time budget in seconds; URLs not checked within it are 'unverifiable'")
    ap.add_argument("--cache-dir", default=os.environ.get("LIVE_CHECK_CACHE") or None,
                    help="directory for the shared response cache (env LIVE_CHECK_CACHE)")


def make_fetcher(a):
    return Fetcher(rate=a.rate, retries=a.retries, budget=a.budget)
