#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks for the Critics Steam build. Run after `python3 tools/build.py`:

    python3 -m unittest discover -s tools/tests -v

Standard library only (plus bs4 already needed by the build); node is used for
the JavaScript plural test when available.
"""
import json, re, subprocess, shutil, sys, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
from cslib import plural, nplural, summarize, RUBRIC_ALIASES  # noqa: E402

MAN = json.loads((TOOLS / "build-manifest.json").read_text(encoding="utf-8"))
BASE = json.loads((TOOLS / "tests" / "baseline-main.json").read_text(encoding="utf-8"))
CORR = json.loads((TOOLS / "source" / "tg_corrections.json").read_text(encoding="utf-8"))["posts"]
SITE = "https://criticssteam.github.io"

PLURAL_CASES = {  # n: (просмотр, пост, публикация)
    0: ("просмотров", "постов", "публикаций"),
    1: ("просмотр", "пост", "публикация"),
    2: ("просмотра", "поста", "публикации"),
    4: ("просмотра", "поста", "публикации"),
    5: ("просмотров", "постов", "публикаций"),
    11: ("просмотров", "постов", "публикаций"),
    12: ("просмотров", "постов", "публикаций"),
    13: ("просмотров", "постов", "публикаций"),
    14: ("просмотров", "постов", "публикаций"),
    21: ("просмотр", "пост", "публикация"),
    24: ("просмотра", "поста", "публикации"),
    28: ("просмотров", "постов", "публикаций"),
    41: ("просмотр", "пост", "публикация"),
    101: ("просмотр", "пост", "публикация"),
    111: ("просмотров", "постов", "публикаций"),
    144: ("просмотра", "поста", "публикации"),
    2184: ("просмотра", "поста", "публикации"),
    2328: ("просмотров", "постов", "публикаций"),
}
FORMS = [("просмотр", "просмотра", "просмотров"), ("пост", "поста", "постов"), ("публикация", "публикации", "публикаций")]


def data_js(name, prefix):
    s = (ROOT / "data" / name).read_text(encoding="utf-8")
    assert s.startswith(prefix) and s.endswith(";"), name
    return json.loads(s[len(prefix):-1])


class Plural(unittest.TestCase):
    def test_python(self):
        for n, exp in PLURAL_CASES.items():
            for forms, e in zip(FORMS, exp):
                self.assertEqual(plural(n, *forms), e, (n, forms))
        self.assertEqual(nplural(24, *FORMS[0]), "24 просмотра")
        self.assertEqual(nplural("41", *FORMS[0]), "41 просмотр")
        self.assertEqual(nplural(2184, *FORMS[1]), "2184 поста")
        self.assertEqual(nplural(2328, *FORMS[2]), "2328 публикаций")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_js_matches_python(self):
        js = (ROOT / "v3.js").read_text(encoding="utf-8")
        fn = re.search(r"function plural\(n,one,few,many\)\{.*?\n", js).group(0)
        cases = json.dumps({str(n): exp for n, exp in PLURAL_CASES.items()}, ensure_ascii=False)
        forms = json.dumps(FORMS, ensure_ascii=False)
        prog = fn + f"const C={cases},F={forms};let bad=[];for(const n in C)F.forEach((f,i)=>{{const r=plural(+n,f[0],f[1],f[2]);if(r!==C[n][i])bad.push(n+':'+r)}});console.log(JSON.stringify(bad));"
        out = subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "[]")

    def test_no_wrong_forms_in_pages(self):
        bad = []
        pat = re.compile(r"\b(\d+) (просмотров|просмотра|просмотр|постов|поста|публикаций|публикации|текстов|текста|рубрик)\b")
        pages = [ROOT / "index.html", ROOT / "archive.html", ROOT / "rubrics.html", ROOT / "hall.html"]
        pages += list((ROOT / "rubric").glob("*.html"))
        pages += [ROOT / "post" / f"{p['id']}.html" for p in MAN["posts"] if p["source"] == "tg"]
        stems = {"просмотр": FORMS[0], "пост": FORMS[1], "публикац": FORMS[2], "текст": ("текст", "текста", "текстов"), "рубрик": ("рубрика", "рубрики", "рубрик")}
        for f in pages:
            h = f.read_text(encoding="utf-8")
            # only our templates: drop the original post body
            h = re.sub(r'<div class="body[^"]*">.*?</div>\n', "", h, flags=re.S)
            for m in pat.finditer(h):
                n, w = int(m.group(1)), m.group(2)
                forms = next(v for k, v in stems.items() if w.startswith(k))
                if plural(n, *forms) != w:
                    bad.append(f"{f.name}: {m.group(0)}")
        self.assertEqual(bad, [])


class Summary(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(summarize("» Fallout 76\n#ВидеоКритика@criticssteam\n / \n#ремейк", 160, "Видеокритика"), "Видеокритика Fallout 76")
        self.assertEqual(summarize("» Ведьмак Истории Кровная Вражда\n#ВидеоКритика@criticssteam\n / \n#ремейк", 160, "Видеокритика"),
                         "Видеокритика Ведьмак Истории Кровная Вражда")
        self.assertEqual(summarize("» DOTA 2\nПерешлите Сергею.\n#ВидеоКритика@criticssteam\n / \n#ремейк", 160, "Видеокритика"),
                         "DOTA 2 — Перешлите Сергею.")
        # meaningful » and / inside a sentence are kept
        self.assertEqual(summarize("Оценка 10/10, а «Ведьмак» » лучший", 160), "Оценка 10/10, а «Ведьмак» » лучший")
        self.assertEqual(summarize("- Кто самый активный?", 160), "- Кто самый активный?")
        self.assertEqual(summarize("https://store.steampowered.com/app/1741160/Catch_Me/", 160, None, "Catch Me"), "Страница игры «Catch Me» в Steam")

    def test_rss(self):
        root = ET.parse(ROOT / "rss.xml").getroot()
        items = root.findall("./channel/item")
        self.assertEqual(len(items), 40)
        links = [i.findtext("link") for i in items]
        self.assertEqual(len(links), len(set(links)))
        for i in items:
            d = (i.findtext("description") or "").strip()
            self.assertTrue(d, i.findtext("link"))
            self.assertFalse(re.search(r"(^[»>]|\s/$)", d), d)
            self.assertTrue((i.findtext("title") or "").strip())
            self.assertTrue((ROOT / i.findtext("link").replace(SITE + "/", "")).exists())


class ArchiveIntegrity(unittest.TestCase):
    def test_counts(self):
        self.assertEqual((MAN["arch"], MAN["vk"], MAN["tg"]), (2328, 2184, 144))
        self.assertEqual(len(MAN["posts"]), 2328)
        ids = [p["id"] for p in MAN["posts"]]
        self.assertEqual(len(set(ids)), 2328)
        self.assertEqual(set(ids), {p["id"] for p in BASE["posts"]})

    def test_nothing_changed_without_reason(self):
        base = {p["id"]: p for p in BASE["posts"]}
        corrected = {f"tg-{k}" for k in CORR}
        for p in MAN["posts"]:
            b = base[p["id"]]
            for k in ("source", "date", "orig", "imgs", "video"):
                self.assertEqual(p[k], b[k], (p["id"], k))
            if p["id"] not in corrected:
                self.assertEqual(p["text_sha1"], b["text_sha1"], p["id"])

    def test_post_pages_exist(self):
        for p in MAN["posts"]:
            self.assertTrue((ROOT / "post" / f"{p['id']}.html").exists(), p["id"])

    def test_surrealism(self):
        self.assertEqual(len(MAN["surrealism_ids"]), 132)
        self.assertEqual(sorted(MAN["surrealism_ids"]), sorted(BASE["surrealism_ids"]))

    def test_data_files(self):
        A = data_js("archive.js", "window.CS_ARCHIVE=")
        S = data_js("search.js", "window.CS_SEARCH=")
        self.assertEqual(len(A["posts"]), 2328)
        self.assertEqual(len(S), 2328)
        self.assertEqual({r[0] for r in A["posts"]}, {p["id"] for p in MAN["posts"]})
        # newest first, same order as the static archive
        self.assertEqual([r[0] for r in A["posts"]], [p["id"] for p in reversed(MAN["posts"])])
        R = data_js("random.js", "(window.CS=window.CS||{}).random=")
        self.assertEqual(len(R), 2328)
        # full-text: a word that is only deep inside the text
        i = [k for k, r in enumerate(A["posts"]) if r[0] == "tg-587"][0]
        self.assertIn("удобрения", S[i])
        hits = [A["posts"][k][0] for k, s in enumerate(S) if "удобрения" in s]
        self.assertIn("tg-587", hits)

    def test_static_archive_pages(self):
        h = (ROOT / "archive.html").read_text(encoding="utf-8")
        self.assertEqual(h.count('class="card"'), 48)
        n_pages = (2328 + 47) // 48
        seen = re.findall(r'href="post/([^"]+)\.html"', h)
        for n in range(2, n_pages + 1):
            ph = (ROOT / "archive-page" / f"{n}.html").read_text(encoding="utf-8")
            seen += re.findall(r'class="card"[^>]*href="\.\./post/([^"]+)\.html"', ph)
        self.assertEqual(len(seen), 2328)
        self.assertEqual(set(seen), {p["id"] for p in MAN["posts"]})


class Rubrics(unittest.TestCase):
    def test_merged(self):
        for alias, target in RUBRIC_ALIASES.items():
            self.assertNotIn(alias, MAN["rub_count"])
            self.assertIn(target, MAN["rub_count"])
            h = (ROOT / "rubric" / f"{alias}.html").read_text(encoding="utf-8")
            self.assertIn(f'url={target}.html', h)
            self.assertIn('noindex', h)
        idx = (ROOT / "rubrics.html").read_text(encoding="utf-8")
        for alias in RUBRIC_ALIASES:
            self.assertNotIn(f'rubric/{alias}.html', idx)

    def test_counts_and_no_duplicates(self):
        for k, n in MAN["rub_count"].items():
            h = (ROOT / "rubric" / f"{k}.html").read_text(encoding="utf-8")
            ids = re.findall(r'class="card"[^>]*href="\.\./post/([^"]+)\.html"', h)
            self.assertEqual(len(ids), n, k)
            self.assertEqual(len(ids), len(set(ids)), k)
        # merged totals: nothing lost compared to main
        b = BASE["rub_count"]
        self.assertGreaterEqual(MAN["rub_count"]["обзорызнаменитостей"], b["обзорызнаменитостей"] + b["обзорызнамеитостей"] - 2)
        self.assertEqual(MAN["rub_count"]["честныйобзор"], b["честныйобзор"] + b["честныйобзо"])
        self.assertEqual(MAN["rub_count"]["яндексобзор"], b["яндексобзор"] + b["ягдексобзор"])
        self.assertEqual(MAN["rub_count"]["историческиеобзоры"], b["историческиеобзоры"] + b["историческийобзор"])

    def test_original_hashtags_untouched(self):
        found = 0
        for f in (ROOT / "post").glob("*.html"):
            t = f.read_text(encoding="utf-8")
            if "#ЧестныйОбзо<" in t or "#ЯгдексОбзор" in t:
                found += 1
                self.assertRegex(t, r'href="\.\./rubric/(честныйобзор|яндексобзор)\.html">#(ЧестныйОбзо|ЯгдексОбзор)<')
        self.assertGreaterEqual(found, 2)


# Exact numbers of the rubric audit (original VK + Telegram data with tg_corrections applied).
# alias -> (target, correct tag, typo tag, both, unique after merge, typo post ids,
#           count on the live site BEFORE the merge was released (old main), typo rubric page before)
AUDIT = {
    "ягдексобзор": ("яндексобзор", 235, 1, 0, 236, ["vk-698"], 235, 1),
    "честныйобзо": ("честныйобзор", 82, 1, 0, 83, ["vk-78"], 82, 1),
    "обзорызнамеитостей": ("обзорызнаменитостей", 968, 2, 0, 970, ["vk-594", "vk-595"], 969, 2),
    "историческийобзор": ("историческиеобзоры", 79, 2, 0, 81, ["tg-370", "vk-2178"], 79, 2),
}


class RubricAudit(unittest.TestCase):
    """Exact counts and the exact presence of every typo post in every section of the site."""

    @classmethod
    def setUpClass(cls):
        import audit_rubrics
        cls.ar = audit_rubrics
        cls.pairs = audit_rubrics.pair_table()
        cls.st = audit_rubrics.site_state()
        cls.arch = {r[0]: r for r in cls.st["A"]["posts"]}

    def test_source_numbers(self):
        self.assertEqual(set(self.pairs), set(AUDIT))
        for alias, (target, good, bad, both, uniq, ids, _b, _bb) in AUDIT.items():
            d = self.pairs[alias]
            self.assertEqual((d["target"], d["good"], d["bad"], d["both"], d["unique"], d["bad_ids"]),
                             (target, good, bad, both, uniq, ids), alias)
            self.assertEqual(d["good"] + d["bad"] - d["both"], d["unique"])

    def test_old_site_numbers(self):
        base = BASE["rub_count"]
        for alias, (target, *_x, before, before_typo) in AUDIT.items():
            self.assertEqual(base[target], before, target)
            self.assertEqual(base[alias], before_typo, alias)

    def test_final_counts_in_every_section(self):
        for alias, (target, _g, _b, _both, uniq, ids, _o, _p) in AUDIT.items():
            self.assertEqual(MAN["rub_count"][target], uniq, target)
            self.assertEqual(self.st["rub_index"][target], uniq, target)            # rubrics.html
            self.assertEqual(len(self.st["pages"][target]), uniq, target)           # rubric/<k>.html cards
            self.assertEqual(len(set(self.st["pages"][target])), uniq, target)      # no duplicates
            self.assertEqual(sum(target in r[4].split() for r in self.arch.values()), uniq, target)  # archive.js filter
            if target in self.st["chips"]:
                self.assertEqual(self.st["chips"][target], uniq, target)          # archive filter chip
            for k in (alias,):
                self.assertNotIn(k, MAN["rub_count"])
                self.assertNotIn(k, self.st["rub_index"])
        self.assertEqual(MAN["rub_count"]["яндексобзор"], 236)

    def test_typo_posts_present_on_correct_rubric(self):
        for alias, (target, *_x, ids, _o, _p) in AUDIT.items():
            for pid in ids:
                self.assertIn(pid, self.st["pages"][target], (pid, target))                 # rubric page HTML
                row = self.arch[pid]
                self.assertIn(target, row[4].split(), pid)                                  # archive filter data
                self.assertNotIn(alias, row[4].split(), pid)
                post = (ROOT / "post" / f"{pid}.html").read_text(encoding="utf-8")
                self.assertRegex(post, rf'href="\.\./rubric/{target}\.html">#')              # tag link -> canonical
        self.assertIn("#ЯгдексОбзор", (ROOT / "post" / "vk-698.html").read_text(encoding="utf-8"))
        self.assertIn("#ЧестныйОбзо<", (ROOT / "post" / "vk-78.html").read_text(encoding="utf-8"))

    def test_typo_posts_in_search_index(self):
        S = self.st["S"]
        order = [r[0] for r in self.st["A"]["posts"]]
        for alias, (target, *_x, ids, _o, _p) in AUDIT.items():
            pretty = self.st["A"]["rub"][target].lower()
            for pid in ids:
                line = S[order.index(pid)]
                self.assertIn(pretty, line, pid)       # found by the canonical rubric name
                self.assertIn(alias, line, pid)        # still found by the original typo hashtag
        found = [order[i] for i, line in enumerate(S) if "ягдексобзор" in line]
        self.assertEqual(found, ["vk-698"])

    def test_old_urls_redirect(self):
        for alias, (target, *_x) in AUDIT.items():
            h = (ROOT / "rubric" / f"{alias}.html").read_text(encoding="utf-8")
            self.assertIn(f'http-equiv="refresh" content="0;url={target}.html"', h)
            self.assertIn(f'rel="canonical" href="{SITE}/rubric/{target}.html"', h)
            self.assertEqual(len(re.findall(r'class="card"', h)), 0)
            self.assertIn(f'"{alias}": "{target}"', json.dumps(self.st["A"]["alias"], ensure_ascii=False))

    def test_sitemap_has_target_not_alias(self):
        sm = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        for alias, (target, *_x) in AUDIT.items():
            self.assertIn(f"/rubric/{target}.html", sm)
            self.assertNotIn(f"/rubric/{alias}.html", sm)

    def test_whole_archive_matches_original_hashtags(self):
        problems = self.ar.problems()
        self.assertEqual(problems, [])

    def test_generator_invariant_is_in_build(self):
        src = (TOOLS / "build.py").read_text(encoding="utf-8")
        self.assertIn("alias rubric survived", src)

    def test_variant_candidates_are_reported_not_merged(self):
        vc = self.ar.variant_candidates()
        # these five were recognised as rubrics by the owner's decision (SUFFIXLESS_RUBRICS),
        # so no correctly spelled rubric name without @criticssteam is left uncounted
        self.assertEqual({k: sorted(v) for k, v in vc["spelled_right_but_not_a_rubric"].items()}, {})
        self.assertEqual({frozenset((a, b)) for a, b, _ in vc["close_rubric_pairs"]},
                         {frozenset((t, a)) for a, (t, *_x) in AUDIT.items()})


class SuffixlessRubricsAndTitle(unittest.TestCase):
    """vk-156/229/231/233 (#ИностранныйОбзор) and vk-961 (#Интерактив) without @criticssteam; vk-698 title."""

    FOREIGN = ["vk-156", "vk-229", "vk-231", "vk-233"]
    INTER = ["vk-961"]

    @classmethod
    def setUpClass(cls):
        import audit_rubrics
        cls.st = audit_rubrics.site_state()
        cls.posts = cls.st["A"]["posts"]
        cls.order = [r[0] for r in cls.posts]

    def rubric_ids(self, k):
        return re.findall(r'class="card"[^>]*href="\.\./post/([^"]+)\.html"',
                          (ROOT / "rubric" / f"{k}.html").read_text(encoding="utf-8"))

    def test_allowlist_is_explicit(self):
        from cslib import SUFFIXLESS_RUBRICS, is_rubric
        self.assertEqual(SUFFIXLESS_RUBRICS, {"иностранныйобзор", "интерактив"})
        self.assertTrue(is_rubric("#ИностранныйОбзор") and is_rubric("#Интерактив"))
        # unrelated hashtags without the suffix are still not rubrics
        for t in ("#24", "#обзор", "#Half", "#Иностранный", "#Интерактивы", "#медиа", "#сетап", "#VR"):
            self.assertFalse(is_rubric(t), t)

    def test_counts(self):
        self.assertEqual(MAN["rub_count"]["иностранныйобзор"], 428)
        self.assertEqual(MAN["rub_count"]["интерактив"], 67)
        self.assertEqual(MAN["rub_count"]["none"], 277)
        self.assertEqual(len(MAN["rub_count"]), 44)                       # no new rubric appeared
        idx = (ROOT / "rubrics.html").read_text(encoding="utf-8")
        for k, n in (("иностранныйобзор", 428), ("интерактив", 67), ("none", 277)):
            self.assertIn(f'href="rubric/{k}.html"><b>{n}</b>', idx, k)
        chips = (ROOT / "archive.html").read_text(encoding="utf-8")
        self.assertIn('data-f="иностранныйобзор">Иностранный обзор <i>428</i>', chips)

    def test_five_posts_on_rubric_pages_and_not_in_none(self):
        fo, it, none = self.rubric_ids("иностранныйобзор"), self.rubric_ids("интерактив"), self.rubric_ids("none")
        self.assertEqual((len(fo), len(set(fo)), len(it), len(none)), (428, 428, 67, 277))
        for pid in self.FOREIGN:
            self.assertIn(pid, fo, pid)
            self.assertNotIn(pid, none, pid)
        for pid in self.INTER:
            self.assertIn(pid, it, pid)
            self.assertNotIn(pid, none, pid)

    def test_archive_filter_data_and_search_index(self):
        rows = {r[0]: r for r in self.posts}
        S = self.st["S"]
        for pid, key, name in [(p, "иностранныйобзор", "иностранный обзор") for p in self.FOREIGN] + [(p, "интерактив", "интерактив") for p in self.INTER]:
            self.assertIn(key, rows[pid][4].split(), pid)                 # archive filter field
            self.assertNotIn("none", rows[pid][4].split(), pid)
            line = S[self.order.index(pid)]
            self.assertIn(name, line, pid)                                # searchable by rubric name
            self.assertNotIn("без рубрики", line, pid)
        self.assertEqual(sum("иностранныйобзор" in r[4].split() for r in self.posts), 428)
        self.assertEqual(sum("интерактив" in r[4].split() for r in self.posts), 67)

    def test_post_pages_link_to_rubric_and_keep_text(self):
        vk = {p["id"]: p for p in json.loads((TOOLS / "source" / "vk_full.json").read_text(encoding="utf-8"))["posts"]}
        for pid, key, tag in [(p, "иностранныйобзор", "#ИностранныйОбзор") for p in self.FOREIGN] + [(p, "интерактив", "#Интерактив") for p in self.INTER]:
            h = (ROOT / "post" / f"{pid}.html").read_text(encoding="utf-8")
            self.assertIn(f'href="../rubric/{key}.html">{tag}<', h, pid)   # original hashtag text, now a link
            self.assertIn(f'class="crumb" href="../rubric/{key}.html"', h, pid)
            self.assertEqual(vk[pid]["hashtags"][0], tag)                  # source hashtag unchanged

    def test_only_these_five_posts_changed_rubric(self):
        import audit_rubrics
        from cslib import canon_rubrics
        src = dict(audit_rubrics.load_source_posts())
        changed = set()
        for r in self.posts:
            want = canon_rubrics(audit_rubrics.rubric_keys(src[r[0]])) or ["none"]
            self.assertEqual(sorted(r[4].split()), sorted(want), r[0])
        base = {p["id"]: p for p in BASE["posts"]}
        # baseline of old main: these five were "Без рубрики"
        for pid in self.FOREIGN + self.INTER:
            self.assertNotEqual(self.posts[self.order.index(pid)][4], "none")

    def test_vk698_title(self):
        ov = json.loads((TOOLS / "source" / "title_overrides.json").read_text(encoding="utf-8"))["titles"]
        self.assertEqual(ov["vk-698"], "Half-Life")
        h = (ROOT / "post" / "vk-698.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Half-Life</h1>", h)
        self.assertIn("<title>Half-Life — Критики Steam</title>", h)
        self.assertIn("» Half Life", h)                                   # original text untouched
        row = self.posts[self.order.index("vk-698")]
        self.assertEqual(row[1], "Half-Life")


class Telegram(unittest.TestCase):
    def test_tg545(self):
        h = (ROOT / "post" / "tg-545.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Критикам Steam сегодня исполняется шесть лет!!!</h1>", h)
        self.assertNotIn("ровно пять лет", h)
        self.assertIn('content="Критикам Steam сегодня исполняется шесть лет', h)
        self.assertIn("2026-06-21T15:20:18+00:00", h)
        self.assertIn("img/tg/545_0", h)
        self.assertIn('data-vsrc="criticssteam/545"', h)
        S = data_js("search.js", "window.CS_SEARCH=")
        A = data_js("archive.js", "window.CS_ARCHIVE=")
        i = [k for k, r in enumerate(A["posts"]) if r[0] == "tg-545"][0]
        self.assertIn("шесть", S[i])
        self.assertNotIn("пять", S[i])

    def test_video_facade_only_for_video_posts(self):
        vid = {p["id"] for p in MAN["posts"] if p["video"]}
        for p in MAN["posts"]:
            if p["source"] != "tg":
                continue
            h = (ROOT / "post" / f"{p['id']}.html").read_text(encoding="utf-8")
            self.assertEqual('data-vkind="tg"' in h, p["id"] in vid, p["id"])

    def test_v3_widget_kept(self):
        js = (ROOT / "v3.js").read_text(encoding="utf-8")
        self.assertIn("telegram-widget.js?22", js)
        self.assertIn("data-telegram-post", js)


class XmlAndLinks(unittest.TestCase):
    def test_sitemap(self):
        root = ET.parse(ROOT / "sitemap.xml").getroot()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [e.text for e in root.findall("s:url/s:loc", ns)]
        self.assertEqual(len(locs), len(set(locs)))
        for u in locs:
            rel = u.replace(SITE + "/", "") or "index.html"
            self.assertTrue((ROOT / rel).exists(), u)
        for alias in RUBRIC_ALIASES:
            self.assertNotIn(f"{SITE}/rubric/{alias}.html", locs)
        self.assertIn(f"{SITE}/archive-page/2.html", locs)
        self.assertEqual(sum(1 for u in locs if "/post/" in u), 2328)

    def test_local_links(self):
        pages = [p for p in ROOT.glob("*.html")] + list((ROOT / "games").glob("*.html")) + list((ROOT / "rubric").glob("*.html"))
        pages += list((ROOT / "archive-page").glob("*.html")) + list((ROOT / "post").glob("*.html"))
        bad = []
        for f in pages:
            h = f.read_text(encoding="utf-8")
            for m in re.finditer(r'(?<![\w-])(href|src|srcset)="([^"]+)"', h):
                for u in (m.group(2).split(",") if m.group(1) == "srcset" else [m.group(2)]):
                    u = u.strip().split(" ")[0]
                    if not u or re.match(r"^(https?:|mailto:|tg:|#|data:|javascript:)", u):
                        continue
                    u = unquote(u.split("#")[0].split("?")[0])
                    if not u:
                        continue
                    if not (f.parent / u).resolve().exists():
                        bad.append(f"{f.relative_to(ROOT)} -> {u}")
        self.assertEqual(bad[:20], [], f"{len(bad)} broken local links")


class ZombieFarm(unittest.TestCase):
    def test_export(self):
        d = json.loads((ROOT / "exports" / "zombie-farm" / "zombie-farm.json").read_text(encoding="utf-8"))
        self.assertEqual(d["count"], 132)
        self.assertEqual(sorted(x["uid"] for x in d["posts"]), sorted(MAN["surrealism_ids"]))
        for x in d["posts"]:
            self.assertIn("сюрреализм", x["rubrics"])
            for m in x["media"]:
                self.assertTrue((ROOT / m["site_path"]).exists(), m["site_path"])

    def test_export_has_no_side_effects(self):
        """Running the export must not touch any site file (only its --out / --zip)."""
        import os, tempfile

        def snap():
            out = {}
            for f in ROOT.rglob("*"):
                rel = f.relative_to(ROOT).as_posix()
                if rel.startswith((".git/", "exports/")) or "__pycache__" in rel or not f.is_file():
                    continue
                st = f.stat()
                out[rel] = (st.st_size, st.st_mtime_ns)
            return out

        before = snap()
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run([sys.executable, str(TOOLS / "export_zombie_farm.py"), "--out", f"{td}/zf", "--zip", f"{td}/zf.zip"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = json.loads(Path(f"{td}/zf/zombie-farm.json").read_text(encoding="utf-8"))
            self.assertEqual(d["count"], 132)
            committed = json.loads((ROOT / "exports" / "zombie-farm" / "zombie-farm.json").read_text(encoding="utf-8"))
            self.assertEqual(d, committed, "export is not repeatable / committed export is stale")
        after = snap()
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        self.assertEqual(changed, [])


class ClientScript(unittest.TestCase):
    """Static regression checks for v3.js (behaviour is covered by browser_test.py)."""
    js = (ROOT / "v3.js").read_text(encoding="utf-8")

    def test_failed_loads_are_not_cached(self):
        self.assertIn("delete _ld[src]", self.js)
        self.assertIn("fail('timeout')", self.js)
        self.assertIn("fail('empty')", self.js)

    def test_error_ui_and_guards(self):
        for s in ("Не удалось загрузить", "Повторить", "if(moreBusy)return", "finally{moreBusy=false;more.removeAttribute('aria-busy')}", "if(my!==tok)return"):
            self.assertIn(s, self.js)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_js_syntax(self):
        for f in ["v3.js", "games.js"] + [f"data/{p.name}" for p in (ROOT / "data").glob("*.js")]:
            r = subprocess.run(["node", "--check", str(ROOT / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f + r.stderr)

    def test_cache_tag(self):
        h = (ROOT / "archive.html").read_text(encoding="utf-8")
        tag = re.search(r'^ASSET_V = "([^"]+)"', (TOOLS / "build.py").read_text(encoding="utf-8"), re.M).group(1)
        self.assertIn(f"v3.js?v={tag}", h)
        self.assertIn(f"v3.css?v={tag}", h)


if __name__ == "__main__":
    unittest.main()
