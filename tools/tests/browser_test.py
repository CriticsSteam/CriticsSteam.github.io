#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Browser regression tests (Playwright) for the archive, search and filters.

    pip install playwright && python3 -m playwright install chromium
    python3 tools/tests/browser_test.py            # SHOTS=dir to keep screenshots
    CHROME_PATH=/usr/bin/google-chrome python3 tools/tests/browser_test.py

Starts its own static server on a free port, runs every scenario on a desktop
and a mobile viewport, prints a JSON report and exits 1 on any failure.
Scenarios: load-more, full-text search, combined filters + URL, reset,
slow connection (delayed data), concurrent "Показать ещё", filter change
during a pending load, archive/search-index load failure + retry, stale
search results, Telegram video facade, static pagination, merged-rubric presence of the typo posts, JS errors.
"""
import functools, http.server, json, os, socketserver, sys, threading, time, traceback
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SHOTS = os.environ.get("SHOTS")
CHROME = os.environ.get("CHROME_PATH")
ARCH = "**/data/archive.js*"
IDX = "**/data/search.js*"


DELAY = {}  # file name -> seconds; simulates a slow connection on the server side


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        name = self.path.split("?")[0].rsplit("/", 1)[-1]
        if DELAY.get(name):
            time.sleep(DELAY[name])
        return super().do_GET()

    def end_headers(self):
        # no HTTP cache, so every scenario really goes to the (slow / failing) network
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    srv.handle_error = lambda *a: None  # aborted requests (route.abort) -> broken pipes, expected
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


class Fail(AssertionError):
    pass


def check(cond, msg):
    if not cond:
        raise Fail(msg)


def run_all():
    srv, B = serve()
    report, failures = {}, []
    with sync_playwright() as p:
        br = p.chromium.launch(**({"executable_path": CHROME} if CHROME else {}))
        for vp, size, mobile in (("desktop", {"width": 1366, "height": 900}, False), ("mobile", {"width": 390, "height": 844}, True)):
            ctx = br.new_context(viewport=size, is_mobile=mobile, has_touch=mobile)
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.set_default_timeout(20000)

            def shot(name):
                if SHOTS:
                    Path(SHOTS).mkdir(parents=True, exist_ok=True)
                    pg.screenshot(path=str(Path(SHOTS) / f"{vp}_{name}.png"))

            def cnt():
                return pg.locator("#cnt").inner_text()

            def cards():
                return pg.locator("#ag .card").count()

            def ids():
                return pg.eval_on_selector_all("#ag .card", "els=>els.map(e=>e.getAttribute('href'))")

            def wait_cnt(prefix):
                pg.wait_for_function("p=>document.getElementById('cnt').textContent.startsWith(p)", arg=prefix)

            def fresh(path="archive.html"):
                pg.unroute_all() if hasattr(pg, "unroute_all") else None
                pg.goto(B + path, wait_until="load")

            def scenario(name, fn):
                errs.clear()
                try:
                    fn()
                    check(not errs, f"JS errors: {errs}")
                    report[f"{vp}:{name}"] = "ok"
                except Exception as e:
                    report[f"{vp}:{name}"] = f"FAIL: {e}"
                    failures.append(f"{vp}:{name}: {e}\n{traceback.format_exc()}")
                    shot(f"FAIL_{name}")

            def s_load_more():
                fresh()
                check(cards() == 48 and cnt() == "Показано 48 из 2328", f"initial {cards()} {cnt()}")
                pg.click("#more"); pg.wait_for_function("document.querySelectorAll('#ag .card').length===96")
                check(pg.get_attribute("#more", "aria-busy") is None, "aria-busy left set")
                check(len(set(ids())) == 96, "duplicate cards after load-more")

            def s_search():
                fresh()
                pg.fill("#q", "удобрения"); wait_cnt("Найдено: 1 ")
                check(ids() == ["post/tg-587.html"], ids())
                check("q=" in pg.url, pg.url)
                pg.fill("#q", "Fallout 76"); pg.wait_for_function("document.getElementById('cnt').textContent.startsWith('Найдено') && !document.getElementById('cnt').textContent.includes(' 1 публикация')")
                pg.fill("#q", ""); wait_cnt("Показано 48")
                pg.click(".chip[data-s=tg]"); wait_cnt("Найдено: 144 ")
                pg.click(".chip[data-y='2026']"); pg.click(".chip[data-f='сюрреализм']"); wait_cnt("Найдено: 4 ")
                pg.fill("#q", "грибах"); wait_cnt("Найдено: 1 ")
                check(all(k in pg.url for k in ("src=tg", "y=2026", "r=", "q=")), pg.url)
                pg.reload(wait_until="load"); wait_cnt("Найдено: 1 ")  # state restored from URL
                pg.click("#filtReset"); wait_cnt("Показано 48 из 2328")
                check(cards() == 48, cards())

            def s_slow():
                fresh()
                DELAY["archive.js"] = 1.5
                # three clicks in the same tick (el.click() bypasses the CSS pointer-events guard)
                pg.evaluate("()=>{const m=document.getElementById('more');m.click();m.click();m.click()}")
                check(pg.get_attribute("#more", "aria-busy") == "true", "aria-busy not set during load")
                pg.wait_for_function("!document.getElementById('more').hasAttribute('aria-busy')", timeout=15000)
                check(cards() == 96, f"concurrent load-more rendered {cards()} cards")
                shot("slow_loaded")

            def s_filter_during_load():
                fresh()
                DELAY["archive.js"] = 1.5
                pg.evaluate("()=>document.getElementById('more').click()")
                pg.click(".chip[data-s=tg]")  # filter while "Показать ещё" is pending
                check(cnt() == "Загрузка…", cnt())
                wait_cnt("Найдено: 144 ")
                pg.wait_for_timeout(300)
                srcs = set(pg.eval_on_selector_all("#ag .card", "els=>els.map(e=>e.dataset.s)"))
                check(srcs == {"tg"} and cards() == 48, f"stale load-more corrupted state: {srcs} {cards()}")
                check(pg.get_attribute("#more", "aria-busy") is None, "aria-busy left set")

            def s_stale_search():
                fresh()
                DELAY["search.js"] = 1.2
                pg.fill("#q", "грибах"); pg.wait_for_timeout(300)
                pg.fill("#q", "удобрения")
                wait_cnt("Найдено: 1 "); pg.wait_for_timeout(1500)
                check(ids() == ["post/tg-587.html"] and "удобрения" in pg.input_value("#q"), ids())

            def s_fail_archive():
                fresh()
                pg.route(ARCH, lambda r: r.abort())
                pg.click(".chip[data-s=tg]")
                pg.wait_for_selector("#loadErr", state="visible")
                check("Не удалось загрузить архив" in pg.inner_text("#loadErr"), pg.inner_text("#loadErr"))
                check(cnt() == "Ошибка загрузки", cnt())
                shot("error_archive")
                pg.click("#more")  # load-more also fails, aria-busy must be cleared
                pg.wait_for_function("!document.getElementById('more').hasAttribute('aria-busy')")
                pg.unroute(ARCH)
                pg.click("#loadRetry")
                pg.wait_for_function("document.getElementById('cnt').textContent.indexOf('Найдено')===0||document.getElementById('cnt').textContent.indexOf('Показано')===0")
                check(pg.locator("#loadErr").is_hidden(), "error box still visible after retry")
                # retry repeats the last failed action; filters are still tg
                pg.click(".chip[data-s=tg]"); wait_cnt("Найдено: 144 ")
                shot("retry_ok")

            def s_fail_index():
                fresh()
                pg.route(IDX, lambda r: r.abort())
                pg.fill("#q", "удобрения")
                pg.wait_for_selector("#loadErr", state="visible")
                check("поисковый индекс" in pg.inner_text("#loadErr"), pg.inner_text("#loadErr"))
                shot("error_search_index")
                pg.unroute(IDX)
                pg.click("#loadRetry"); wait_cnt("Найдено: 1 ")
                check(ids() == ["post/tg-587.html"], ids())
                shot("retry_search_ok")

            def s_fail_deeplink():
                pg.route(ARCH, lambda r: r.abort())
                pg.goto(B + "archive.html?r=" + quote("ягдексобзор"), wait_until="load")
                pg.wait_for_selector("#loadErr", state="visible")
                pg.unroute(ARCH)
                pg.click("#loadRetry"); wait_cnt("Найдено: 236 ")

            # rubric merges: alias -> (target, unique count after merge, typo post ids)
            MERGED = {"ягдексобзор": ("яндексобзор", 236, ["vk-698"]),
                      "честныйобзо": ("честныйобзор", 83, ["vk-78"]),
                      "обзорызнамеитостей": ("обзорызнаменитостей", 970, ["vk-594", "vk-595"]),
                      "историческийобзор": ("историческиеобзоры", 81, ["tg-370", "vk-2178"])}

            def load_all_in_archive(path):
                pg.goto(B + path, wait_until="load")
                pg.wait_for_function("document.getElementById('cnt').textContent.startsWith('Найдено')")
                for _ in range(30):
                    if not pg.locator("#more").is_visible():
                        break
                    pg.click("#more")
                    pg.wait_for_function("!document.getElementById('more').hasAttribute('aria-busy')")
                return ids()

            def s_merged_rubrics():
                for alias, (target, n, typo) in MERGED.items():
                    # 1. the static rubric page really lists (and shows) every typo post
                    pg.goto(B + quote(f"rubric/{target}.html"), wait_until="load")
                    hrefs = pg.eval_on_selector_all(".card", "els=>els.map(e=>e.getAttribute('href'))")
                    check(len(hrefs) == n and len(set(hrefs)) == n, f"{target}: {len(hrefs)} cards, expected {n}")
                    for pid in typo:
                        c = pg.locator(f".card[href='../post/{pid}.html']")
                        check(c.count() == 1 and c.first.is_visible(), f"{pid} missing/hidden on rubric/{target}.html")
                    # 2. archive filter by the canonical key and by the old key (deep link) gives the same full list
                    for key in (target, alias):
                        got = load_all_in_archive("archive.html?r=" + quote(key))
                        check(cnt().startswith(f"Найдено: {n} "), f"archive r={key}: {cnt()}")
                        check(len(got) == n and len(set(got)) == n, f"archive r={key}: {len(got)} cards")
                        for pid in typo:
                            check(f"post/{pid}.html" in got, f"{pid} missing in archive r={key}")
                    # 3. the old typo URL redirects to the canonical rubric
                    pg.goto(B + quote(f"rubric/{alias}.html"), wait_until="load")
                    pg.wait_for_url(lambda u: u.endswith(quote(f"rubric/{target}.html")), timeout=10000)
                # 4. search by the original typo hashtag finds the post; by the rubric name finds all
                got = load_all_in_archive("archive.html?q=" + quote("ягдексобзор"))
                check(got == ["post/vk-698.html"], got)
                got = load_all_in_archive("archive.html?q=" + quote("яндексобзор"))
                check(len(got) == 236 and "post/vk-698.html" in got, f"search яндексобзор: {len(got)}")
                # 5. rubric index shows the merged counts and no typo rubrics
                pg.goto(B + "rubrics.html", wait_until="load")
                txt = pg.inner_text("body")
                for alias, (target, n, _t) in MERGED.items():
                    check(pg.locator(f"a[href='rubric/{quote(target)}.html'] b, a[href='rubric/{target}.html'] b").first.inner_text() == str(n), f"index count of {target}")
                    check(pg.locator(f"a[href='rubric/{quote(alias)}.html'], a[href='rubric/{alias}.html']").count() == 0, f"typo rubric {alias} listed in index")
                shot("merged_rubrics")

            def s_suffixless_rubrics():
                for key, n, want in (("иностранныйобзор", 428, ["vk-156", "vk-229", "vk-231", "vk-233"]), ("интерактив", 67, ["vk-961"])):
                    pg.goto(B + quote(f"rubric/{key}.html"), wait_until="load")
                    hrefs = pg.eval_on_selector_all(".card", "els=>els.map(e=>e.getAttribute('href'))")
                    check(len(hrefs) == n and len(set(hrefs)) == n, f"{key}: {len(hrefs)} cards, expected {n}")
                    for pid in want:
                        c = pg.locator(f".card[href='../post/{pid}.html']")
                        check(c.count() == 1 and c.first.is_visible(), f"{pid} missing on rubric/{key}.html")
                    got = load_all_in_archive("archive.html?r=" + quote(key))
                    check(cnt().startswith(f"Найдено: {n} ") and len(got) == n, f"archive r={key}: {cnt()} / {len(got)}")
                    for pid in want:
                        check(f"post/{pid}.html" in got, f"{pid} missing in archive r={key}")
                    pg.goto(B + "rubrics.html", wait_until="load")
                    check(pg.locator(f"a[href='rubric/{key}.html'] b").first.inner_text() == str(n), f"index count of {key}")
                pg.goto(B + quote("rubric/none.html"), wait_until="load")
                none = pg.eval_on_selector_all(".card", "els=>els.map(e=>e.getAttribute('href'))")
                check(len(none) == 277, f"Без рубрики: {len(none)}")
                for pid in ("vk-156", "vk-229", "vk-231", "vk-233", "vk-961"):
                    check(f"../post/{pid}.html" not in none, f"{pid} still in Без рубрики")
                pg.goto(B + "post/vk-698.html", wait_until="load")
                check(pg.locator("h1").inner_text().strip() == "Half-Life", pg.locator("h1").inner_text())
                shot("suffixless_rubrics")

            def s_pages():
                for path in ("index.html", "archive-page/2.html", "rubric/сюрреализм.html", "games/igra.html", "404.html"):
                    r = pg.goto(B + quote(path), wait_until="load")
                    check(r.status == 200, path)
                pg.goto(B + "archive-page/2.html")
                check(pg.locator(".pager a[rel=next]").count() == 1, "pager")
                pg.goto(B + "post/tg-545.html", wait_until="load")
                pg.route("https://telegram.org/**", lambda r: r.fulfill(status=200, body="", content_type="text/javascript"))
                pg.click(".vfacade")
                check(pg.locator(".video-frame script[data-telegram-post='criticssteam/545']").count() == 1, "tg widget")

            for name, fn in (("load_more", s_load_more), ("search_filters_url_reset", s_search), ("slow_concurrent_more", s_slow),
                             ("filter_during_pending_more", s_filter_during_load), ("stale_search", s_stale_search),
                             ("archive_load_failure_retry", s_fail_archive), ("search_index_failure_retry", s_fail_index),
                             ("deeplink_failure_retry", s_fail_deeplink), ("merged_rubrics", s_merged_rubrics), ("suffixless_rubrics", s_suffixless_rubrics),
                             ("pages_pager_tg_video", s_pages)):
                scenario(name, fn)
                DELAY.clear()
                try:
                    pg.unroute_all()
                except Exception:
                    pass
            ctx.close()
        br.close()
    srv.shutdown()
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if failures:
        print("\n".join(failures))
        sys.exit(1)


if __name__ == "__main__":
    run_all()
