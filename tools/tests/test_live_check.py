#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the live-site check (tools/check_live_site.py, tools/check_images.py,
tools/livecheck_lib.py). No network: the HTTP layer is mocked.

    python3 -m unittest discover -s tools/tests -v
"""
import contextlib, email.utils, io, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import livecheck_lib as lc  # noqa: E402
import check_live_site as cls  # noqa: E402
import check_images  # noqa: E402

BASE = "https://example.test/"
CYR = "rubric/анонсы.html"


class FakeClock:
    """Monotonic clock that only advances when something sleeps."""

    def __init__(self):
        self.t = 1000.0
        self.slept = []
        self.lock = threading.Lock()

    def clock(self):
        return self.t

    def sleep(self, s):
        with self.lock:
            self.slept.append(s)
            self.t += s


class FakeWall:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Transport:
    """Scripted HTTP layer: responses[url] is a list of answers consumed in order (last repeats).
    An answer is (status, headers) or an Exception instance. Records every request."""

    def __init__(self, responses=None, default=None, bodies=None):
        self.responses = {k: list(v) for k, v in (responses or {}).items()}
        self.default = default or (200, {})
        self.bodies = bodies or {}
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, url, timeout):
        with self.lock:
            self.calls.append(url)
            seq = self.responses.get(url)
            ans = seq.pop(0) if seq and len(seq) > 1 else (seq[0] if seq else self.default)
        if isinstance(ans, Exception):
            raise ans
        status, headers = ans
        body = self.bodies.get(url, b"body") if status == 200 else b""
        h = {k.lower(): v for k, v in headers.items()}
        if status == 200 and "content-type" not in h:
            ext = url.rsplit(".", 1)[-1].lower()
            h["content-type"] = {"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg",
                                 "html": "text/html", "js": "application/javascript"}.get(ext, "application/octet-stream")
        return status, h, body

    def count(self, url):
        return self.calls.count(url)


def fetcher(transport, clock=None, retries=6, budget=1e9, rate=1000.0, rand=lambda: 1.0, wall=None):
    clock = clock or FakeClock()
    lim = lc.RateLimiter(rate, clock=clock.clock, sleep=clock.sleep)
    f = lc.Fetcher(retries=retries, budget=budget, transport=transport, limiter=lim, sleep=clock.sleep,
                   clock=clock.clock, rand=rand, wall=wall or FakeWall())
    f.fake_clock = clock
    return f


class GitListingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        run = lambda *a: subprocess.run(["git", "-c", "core.quotePath=true", *a], cwd=self.repo, env=env,
                                        check=True, capture_output=True)
        run("init", "-q")
        for name in [CYR, "rubric/честныйобзор.html", "index.html", "tools/x.py"]:
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")
        run("add", "-A")
        self.run = run

    def tearDown(self):
        self.tmp.cleanup()

    def test_plain_ls_files_quotes_cyrillic_when_quotepath_is_on(self):
        # the bug from run 49225296839: plain 'git ls-files' prints "rubric/\320\260..."
        out = self.run("ls-files").stdout.decode()
        self.assertIn('"rubric/\\320', out)

    def test_ls_files_z_returns_real_utf8_names(self):
        files = lc.published_files(self.repo)
        self.assertIn(CYR, files)
        self.assertIn("rubric/честныйобзор.html", files)
        self.assertIn("index.html", files)
        self.assertNotIn("tools/x.py", files)
        for f in files:
            self.assertFalse(f.startswith('"'), f)
            self.assertNotIn("\\3", f)
            self.assertTrue((self.repo / f).is_file(), f)

    def test_repo_cyrillic_rubrics_are_listed_and_exist(self):
        files = lc.published_files()
        cyr = [f for f in files if not f.isascii()]
        self.assertGreater(len(cyr), 0)
        for f in cyr:
            self.assertFalse(f.startswith('"'))
            self.assertTrue((ROOT / f).is_file(), f)


class UrlEncodingTests(unittest.TestCase):
    def test_cyrillic_is_percent_encoded_utf8(self):
        self.assertEqual(lc.live_url(BASE, CYR), BASE + "rubric/%D0%B0%D0%BD%D0%BE%D0%BD%D1%81%D1%8B.html")

    def test_slash_kept_and_special_chars_encoded(self):
        self.assertEqual(lc.live_url(BASE, "img/vk/1150_0t.webp"), BASE + "img/vk/1150_0t.webp")
        self.assertEqual(lc.live_url(BASE.rstrip("/"), "a b/c?d#e.html"), BASE + "a%20b/c%3Fd%23e.html")
        self.assertEqual(lc.live_url(BASE, "100%.txt"), BASE + "100%25.txt")


class RetryAfterTests(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(lc.parse_retry_after("7"), 7.0)
        self.assertEqual(lc.parse_retry_after(" 0 "), 0.0)

    def test_http_date(self):
        now = 1_800_000_000.0
        hdr = email.utils.formatdate(now + 30, usegmt=True)
        self.assertAlmostEqual(lc.parse_retry_after(hdr, now), 30.0, delta=1.0)
        past = email.utils.formatdate(now - 30, usegmt=True)
        self.assertEqual(lc.parse_retry_after(past, now), 0.0)

    def test_absent_or_garbage(self):
        self.assertIsNone(lc.parse_retry_after(None))
        self.assertIsNone(lc.parse_retry_after("soon"))

    def test_429_waits_at_least_retry_after_seconds(self):
        url = BASE + "a"
        tr = Transport({url: [(429, {"Retry-After": "17"}), (200, {})]})
        f = fetcher(tr, rand=lambda: 0.0)  # backoff alone would be 1 s
        r = f.fetch(url)
        self.assertEqual((r["status"], r["outcome"]), (200, "response"))
        self.assertGreaterEqual(max(f.fake_clock.slept), 17.0)

    def test_429_waits_until_retry_after_http_date(self):
        url = BASE + "a"
        wall = FakeWall()
        hdr = email.utils.formatdate(wall.t + 25, usegmt=True)
        tr = Transport({url: [(429, {"Retry-After": hdr}), (200, {})]})
        f = fetcher(tr, rand=lambda: 0.0, wall=wall)
        r = f.fetch(url)
        self.assertEqual(r["status"], 200)
        self.assertGreaterEqual(max(f.fake_clock.slept), 24.0)

    def test_429_pauses_all_workers(self):
        url = BASE + "a"
        tr = Transport({url: [(429, {"Retry-After": "9"}), (200, {})]})
        f = fetcher(tr, rand=lambda: 0.0)
        f.fetch(url)
        self.assertGreater(f.limiter.paused_until, 0)


class BackoffTests(unittest.TestCase):
    def test_progression_without_jitter(self):
        got = [lc.backoff_delay(i, base=2, cap=60, rand=lambda: 1.0) for i in range(7)]
        self.assertEqual(got, [2, 4, 8, 16, 32, 60, 60])

    def test_jitter_bounds(self):
        for i in range(5):
            d = 2 * 2 ** i
            self.assertEqual(lc.backoff_delay(i, rand=lambda: 0.0), d / 2)
            for _ in range(20):
                self.assertTrue(d / 2 <= lc.backoff_delay(i) <= d)

    def test_repeated_429_backs_off_exponentially(self):
        url = BASE + "a"
        tr = Transport({url: [(429, {})] * 4 + [(200, {})]})
        f = fetcher(tr, rand=lambda: 1.0)
        r = f.fetch(url)
        self.assertEqual(r["status"], 200)
        waits = [s for s in f.fake_clock.slept if s >= 1]
        self.assertEqual(waits[:4], [2, 4, 8, 16])

    def test_rate_limiter_spaces_requests(self):
        c = FakeClock()
        lim = lc.RateLimiter(2.0, burst=1, clock=c.clock, sleep=c.sleep)
        for _ in range(5):
            lim.acquire()
        self.assertAlmostEqual(c.t - 1000.0, 2.0, places=6)  # 4 gaps of 0.5 s


class OutcomeTests(unittest.TestCase):
    """End-to-end through check_live_site.one / check_images with a mocked transport."""

    def run_files(self, tr, files, cache=None, retries=3):
        f = fetcher(tr, retries=retries)
        return [cls.one(f, cache, BASE, x) for x in files], f

    def test_ok_when_bytes_match(self):
        f0 = "index.html"
        tr = Transport(bodies={lc.live_url(BASE, f0): (ROOT / f0).read_bytes()})
        rows, _ = self.run_files(tr, [f0])
        self.assertEqual(rows[0][1:3], ("ok", lc.OK))

    def test_cyrillic_file_is_requested_encoded_and_ok(self):
        tr = Transport(bodies={lc.live_url(BASE, CYR): (ROOT / CYR).read_bytes()})
        rows, f = self.run_files(tr, [CYR])
        self.assertEqual(rows[0][1], "ok")
        self.assertEqual(tr.calls, [BASE + "rubric/%D0%B0%D0%BD%D0%BE%D0%BD%D1%81%D1%8B.html"])

    def test_corruption_is_detected(self):
        img = "img/vk/1150_0t.webp"
        bodies = {
            lc.live_url(BASE, "index.html"): b"",                                  # empty
            lc.live_url(BASE, "data/archive.js"): b"changed",                       # differs
            lc.live_url(BASE, img): b"RIFFxxxxWEBPbroken",                          # undecodable / differs
        }
        tr = Transport({lc.live_url(BASE, "post/vk-1150.html"): [(404, {})]}, bodies=bodies)
        rows, _ = self.run_files(tr, ["index.html", "data/archive.js", img, "post/vk-1150.html"])
        verdicts = {r[0]: (r[1], r[2]) for r in rows}
        self.assertEqual(verdicts["index.html"], ("empty", lc.CORRUPTED))
        self.assertEqual(verdicts["data/archive.js"], ("differs", lc.CORRUPTED))
        self.assertIn(verdicts[img][0], ("differs", "undecodable"))
        self.assertEqual(verdicts[img][1], lc.CORRUPTED)
        self.assertEqual(verdicts["post/vk-1150.html"], ("http-404", lc.CORRUPTED))
        self.assertEqual(tr.count(lc.live_url(BASE, "post/vk-1150.html")), 1)  # 404 is not retried

    def test_undecodable_image_bytes(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (4, 4)).save(buf, "PNG")
        good = buf.getvalue()
        self.assertIsNone(check_images.check_bytes("x.png", good)[0])
        self.assertIsNotNone(check_images.check_bytes("x.png", good[:20])[0])

    def test_429_exhausted_is_unverifiable_not_ok_and_not_corrupted(self):
        f0 = "img/avatar.jpg"
        tr = Transport({lc.live_url(BASE, f0): [(429, {"Retry-After": "1"})]})
        rows, f = self.run_files(tr, [f0], retries=3)
        self.assertEqual(rows[0][1:3], ("unverifiable", lc.UNVERIFIABLE))
        self.assertEqual(tr.count(lc.live_url(BASE, f0)), 4)  # first try + 3 retries, bounded

    def test_5xx_and_network_errors_exhausted_are_unverifiable(self):
        a, b = "index.html", "data/archive.js"
        tr = Transport({lc.live_url(BASE, a): [(503, {})], lc.live_url(BASE, b): [TimeoutError()]})
        rows, _ = self.run_files(tr, [a, b], retries=2)
        self.assertEqual([r[2] for r in rows], [lc.UNVERIFIABLE, lc.UNVERIFIABLE])

    def test_transient_429_then_success_is_ok(self):
        f0 = "img/avatar.jpg"
        url = lc.live_url(BASE, f0)
        tr = Transport({url: [(429, {}), (429, {}), (200, {})]}, bodies={url: (ROOT / f0).read_bytes()})
        rows, _ = self.run_files(tr, [f0])
        self.assertEqual(rows[0][1], "ok")

    def test_time_budget_exhausted_is_unverifiable(self):
        f0 = "index.html"
        tr = Transport()
        f = fetcher(tr, budget=-1)
        row = cls.one(f, None, BASE, f0)
        self.assertEqual(row[2], lc.UNVERIFIABLE)
        self.assertEqual(tr.calls, [])

    def test_exit_codes(self):
        self.assertEqual(cls.exit_code([lc.OK, lc.OK]), 0)
        self.assertEqual(cls.exit_code([lc.OK, lc.UNVERIFIABLE]), 2)
        self.assertEqual(cls.exit_code([lc.OK, lc.CORRUPTED]), 1)
        self.assertEqual(cls.exit_code([lc.UNVERIFIABLE, lc.CORRUPTED]), 1)

    def test_image_check_distinguishes_429_from_broken(self):
        refs = {"img/avatar.jpg": {"index.html"}, "img/favicon.png": {"index.html"}}
        a, b = lc.live_url(BASE, "img/avatar.jpg"), lc.live_url(BASE, "img/favicon.png")
        tr = Transport({a: [(429, {})], b: [(404, {})]})
        res = check_images.check_live(refs, fetcher=fetcher(tr, retries=2), base=BASE, workers=1)
        self.assertTrue(res["img/avatar.jpg"][0].startswith("unverifiable"))
        self.assertEqual(res["img/favicon.png"][0], "http-404")
        s = check_images.summarize(refs, res)
        self.assertEqual((s["broken"], s["unverifiable"], s["exit_code"]), (1, 1, 1))
        s2 = check_images.summarize({"img/avatar.jpg": set()}, {"img/avatar.jpg": res["img/avatar.jpg"]})
        self.assertEqual((s2["broken"], s2["unverifiable"], s2["exit_code"]), (0, 1, 2))


class DedupTests(unittest.TestCase):
    def test_image_fetched_once_across_both_checks(self):
        img = "img/avatar.jpg"
        url = lc.live_url(BASE, img)
        tr = Transport(bodies={url: (ROOT / img).read_bytes()})
        with tempfile.TemporaryDirectory() as d:
            cache = lc.ResponseCache(d)
            f = fetcher(tr)
            row = cls.one(f, cache, BASE, img)
            res = check_images.check_live({img: {"index.html"}}, fetcher=f, cache=cache, base=BASE, workers=1)
            self.assertEqual(row[1], "ok")
            self.assertIsNone(res[img][0])
            self.assertTrue(res[img][1]["cached"])
            self.assertEqual(tr.count(url), 1)
            self.assertEqual(f.stats["cache_hits"], 1)

    def test_failed_responses_are_not_cached(self):
        url = BASE + "x"
        tr = Transport({url: [(404, {})]})
        with tempfile.TemporaryDirectory() as d:
            cache = lc.ResponseCache(d)
            f = fetcher(tr)
            lc.get_cached(f, cache, url)
            lc.get_cached(f, cache, url)
            self.assertEqual(tr.count(url), 2)

    def test_corrupt_cache_entry_is_ignored(self):
        url = BASE + "y"
        tr = Transport(bodies={url: b"good"})
        with tempfile.TemporaryDirectory() as d:
            cache = lc.ResponseCache(d)
            f = fetcher(tr)
            lc.get_cached(f, cache, url)
            bp, _ = cache._paths(url)
            bp.write_bytes(b"tampered")
            r = lc.get_cached(f, cache, url)
            self.assertEqual(r["body"], b"good")
            self.assertEqual(tr.count(url), 2)


if __name__ == "__main__":
    unittest.main()
