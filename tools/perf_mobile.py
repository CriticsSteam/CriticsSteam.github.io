#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mobile performance measurement (Playwright + Chrome DevTools Protocol throttling).

    python3 tools/perf_mobile.py                       # serves this checkout locally (gzip, like GitHub Pages)
    python3 tools/perf_mobile.py --root /path/to/other/checkout
    python3 tools/perf_mobile.py --base https://criticssteam.github.io/
    CHROME_PATH=/usr/bin/google-chrome python3 tools/perf_mobile.py --json out.json

Profile: 390x844 @ DPR 3, Android Chrome UA, "slow 4G" (150 ms RTT, 1.6 Mbit/s down,
750 kbit/s up, the Lighthouse mobile preset) and 4x CPU slowdown, cold cache.
Per page: LCP, CLS, requests, transferred bytes (by type), DOM nodes, load time.
"""
import argparse, functools, gzip, http.server, json, os, socketserver, sys, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright

PAGES = ["index.html", "archive.html", "rubric/сюрреализм.html", "rubric/обзорызнаменитостей.html", "post/vk-1150.html"]
UA = "Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
GZ = (".html", ".js", ".css", ".json", ".xml", ".svg", ".txt")


def serve(root):
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send_head(self):
            path = self.translate_path(self.path)
            if os.path.isfile(path) and path.endswith(GZ) and "gzip" in self.headers.get("Accept-Encoding", ""):
                data = gzip.compress(Path(path).read_bytes(), 6)
                self.send_response(200)
                self.send_header("Content-Type", self.guess_type(path))
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                import io
                return io.BytesIO(data)
            return super().send_head()

    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), functools.partial(H, directory=str(root)))
    srv.handle_error = lambda *a: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


OBS = """
window.__lcp=0;window.__cls=0;
new PerformanceObserver(l=>{for(const e of l.getEntries())window.__lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});
new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.__cls+=e.value}).observe({type:'layout-shift',buffered:true});
"""


def measure(base, pages=PAGES, chrome=None, runs=1, width=390):
    out = {}
    with sync_playwright() as p:
        br = p.chromium.launch(**({"executable_path": chrome} if chrome else {}))
        for path in pages:
            vals = []
            for _ in range(runs):
                ctx = br.new_context(viewport={"width": width, "height": 844}, device_scale_factor=3,
                                     is_mobile=True, has_touch=True, user_agent=UA)
                pg = ctx.new_page()
                cdp = ctx.new_cdp_session(pg)
                cdp.send("Network.enable")
                cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
                cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150,
                         "downloadThroughput": 1.6 * 1024 * 1024 / 8, "uploadThroughput": 750 * 1024 / 8})
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
                reqs, types = {}, {}
                cdp.on("Network.responseReceived", lambda e: types.__setitem__(e["requestId"], e["type"]))
                cdp.on("Network.loadingFinished", lambda e: reqs.__setitem__(e["requestId"], e["encodedDataLength"]))
                cdp.on("Network.loadingFailed", lambda e: reqs.__setitem__(e["requestId"], 0))
                pg.add_init_script(OBS)
                t0 = time.time()
                pg.goto(base + path, wait_until="load", timeout=180000)
                load = time.time() - t0
                pg.wait_for_timeout(2500)  # settle: lazy images in the first viewport, late shifts
                m = pg.evaluate("()=>({lcp:window.__lcp,cls:window.__cls,dom:document.getElementsByTagName('*').length,"
                                "fcp:(performance.getEntriesByName('first-contentful-paint')[0]||{}).startTime||0})")
                by = {}
                for rid, n in reqs.items():
                    t = types.get(rid, "Other")
                    by[t] = by.get(t, 0) + n
                vals.append(dict(lcp_ms=round(m["lcp"]), fcp_ms=round(m["fcp"]), cls=round(m["cls"], 4), load_s=round(load, 2),
                                 requests=len(reqs), kb=round(sum(reqs.values()) / 1024), dom=m["dom"],
                                 kb_by_type={k: round(v / 1024) for k, v in sorted(by.items(), key=lambda x: -x[1])}))
                ctx.close()
            vals.sort(key=lambda v: v["lcp_ms"])
            out[path] = vals[len(vals) // 2]  # median run
            print(path, json.dumps(out[path], ensure_ascii=False), flush=True)
        br.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--base")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    srv = None
    base = a.base
    if not base:
        srv, base = serve(a.root)
    res = measure(base, chrome=os.environ.get("CHROME_PATH"), runs=a.runs)
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if srv:
        srv.shutdown()


if __name__ == "__main__":
    main()
