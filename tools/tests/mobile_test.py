#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mobile browser checks (Playwright): 360, 390 and 430 px wide Android Chrome profiles.

    CHROME_PATH=/usr/bin/google-chrome SHOTS=dir python3 tools/tests/mobile_test.py

Per width: vk-1150 (picture visible with reserved space, VK link «страницу» converted,
no raw markup / poll marker / horizontal overflow), the same page on throttled slow 4G
+ 4x CPU, image fallback when the chosen picture fails, home page without the 1.3 MB
PNG mask, archive «Показать ещё», a rubric page, no JavaScript errors.
Exit 1 on any failure.
"""
import json, os, sys, traceback
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_test import serve  # noqa: E402  (same static server: no-store, threaded)

SHOTS = os.environ.get("SHOTS")
CHROME = os.environ.get("CHROME_PATH")
UA = "Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
WIDTHS = ((360, 3.0), (390, 3.0), (430, 2.625))


class Fail(AssertionError):
    pass


def check(c, msg):
    if not c:
        raise Fail(msg)


def run():
    srv, B = serve()
    report, failures = {}, []
    with sync_playwright() as p:
        br = p.chromium.launch(**({"executable_path": CHROME} if CHROME else {}))
        for w, dpr in WIDTHS:
            def new(throttle=False):
                ctx = br.new_context(viewport={"width": w, "height": 800}, device_scale_factor=dpr,
                                     is_mobile=True, has_touch=True, user_agent=UA)
                pg = ctx.new_page()
                pg.set_default_timeout(30000)
                errs, reqs = [], []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.on("request", lambda r: reqs.append(r.url))
                if throttle:
                    cdp = ctx.new_cdp_session(pg)
                    cdp.send("Network.enable")
                    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150,
                             "downloadThroughput": 1.6 * 1024 * 1024 / 8, "uploadThroughput": 750 * 1024 / 8})
                    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
                return ctx, pg, errs, reqs

            def shot(pg, name):
                if SHOTS:
                    Path(SHOTS).mkdir(parents=True, exist_ok=True)
                    pg.screenshot(path=str(Path(SHOTS) / f"{w}_{name}.png"))

            def no_overflow(pg, where):
                sw = pg.evaluate("document.documentElement.scrollWidth")
                check(sw <= w + 1, f"{where}: horizontal overflow {sw}px > {w}px")

            def img_state(pg):
                return pg.evaluate("""()=>{const i=document.querySelector('.gal img');return i&&{ok:i.complete&&i.naturalWidth>0,
                    h:i.getBoundingClientRect().height,src:i.currentSrc,fail:i.classList.contains('img-fail')}}""")

            def s_vk1150():
                ctx, pg, errs, _ = new()
                pg.goto(B + "post/vk-1150.html", wait_until="load")
                pg.wait_for_function("()=>{const i=document.querySelector('.gal img');return i&&i.complete&&i.naturalWidth>0}")
                st = img_state(pg)
                check(st["ok"] and st["h"] > 100, f"image not shown: {st}")
                a = pg.locator(".body a", has_text="страницу")
                check(a.count() == 1, "link «страницу» missing")
                check(a.get_attribute("href") == "https://vk.com/criticssteam?w=wall-196461758_3557", a.get_attribute("href"))
                check(a.get_attribute("target") == "_blank" and "noopener" in (a.get_attribute("rel") or ""), "target/rel")
                body = pg.inner_text(".body")
                check("[https://" not in body and "|страницу]" not in body, "raw VK markup visible")
                check(pg.locator(".body s").count() == 0, "poll marker visible")
                check(pg.locator(".poll-note").count() == 1, "poll note missing")
                no_overflow(pg, "vk-1150")
                check(not errs, errs)
                pg.locator(".gal img").scroll_into_view_if_needed()
                shot(pg, "vk1150")
                ctx.close()

            def s_slow_4g():
                ctx, pg, errs, _ = new(throttle=True)
                pg.goto(B + "post/vk-1150.html", wait_until="domcontentloaded")
                h0 = pg.evaluate("document.querySelector('.gal img').getBoundingClientRect().height")
                check(h0 > 100, f"no space reserved for the picture before it loads ({h0}px)")
                pg.wait_for_function("()=>{const i=document.querySelector('.gal img');return i.complete&&i.naturalWidth>0}", timeout=60000)
                check(not errs, errs)
                shot(pg, "vk1150_slow4g")
                ctx.close()

            def s_fallback():
                ctx, pg, errs, _ = new()
                # the variant the browser picks first comes back empty (like the broken Pages deploy)
                pg.route("**/img/vk/1150_0.webp*", lambda r: r.fulfill(status=200, body=b"", content_type="image/webp"))
                pg.goto(B + "post/vk-1150.html", wait_until="load")
                pg.wait_for_function("()=>{const i=document.querySelector('.gal img');return i.complete&&i.naturalWidth>0}")
                st = img_state(pg)
                check(st["src"].split("?")[0].endswith("1150_0t.webp"), f"fallback did not switch variant: {st}")
                check(not errs, errs)
                shot(pg, "vk1150_fallback")
                ctx.close()

            def s_home():
                ctx, pg, errs, reqs = new()
                pg.goto(B + "index.html", wait_until="load")
                pg.wait_for_timeout(800)
                check(not any("hero-logo.png" in u for u in reqs), "home still downloads hero-logo.png")
                check(any("hero-logo-mask.webp" in u for u in reqs), "logo sheen mask not requested")
                check(pg.locator(".hero-logo img").is_visible(), "hero logo hidden")
                no_overflow(pg, "home")
                check(not errs, errs)
                shot(pg, "home")
                ctx.close()

            def s_archive_rubric():
                ctx, pg, errs, _ = new()
                pg.goto(B + "archive.html", wait_until="load")
                check(pg.locator("#ag .card").count() == 48, "archive cards")
                pg.click("#more")
                pg.wait_for_function("document.querySelectorAll('#ag .card').length===96")
                no_overflow(pg, "archive")
                pg.goto(B + quote("rubric/сюрреализм.html"), wait_until="load")
                check(pg.locator(".card").count() == 132, "rubric cards")
                first = pg.locator(".card img").first
                check(first.get_attribute("loading") == "eager", "first rubric card image not eager")
                no_overflow(pg, "rubric")
                check(not errs, errs)
                shot(pg, "rubric")
                ctx.close()

            for name, fn in (("vk1150", s_vk1150), ("slow_4g_cpu4x", s_slow_4g), ("image_fallback", s_fallback),
                             ("home", s_home), ("archive_rubric", s_archive_rubric)):
                try:
                    fn()
                    report[f"{w}px:{name}"] = "ok"
                except Exception as e:
                    report[f"{w}px:{name}"] = f"FAIL: {e}"
                    failures.append(f"{w}px:{name}: {e}\n{traceback.format_exc()}")
        br.close()
    srv.shutdown()
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if failures:
        print("\n".join(failures))
        sys.exit(1)


if __name__ == "__main__":
    run()
