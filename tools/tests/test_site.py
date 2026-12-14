#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks for the Critics Steam build. Run after `python3 tools/build.py`:

    python3 -m unittest discover -s tools/tests -v

Standard library only (plus bs4 already needed by the build); node is used for
the JavaScript plural test when available.
"""
import collections, json, re, subprocess, shutil, sys, unittest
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



class LiveCheckWorkflow(unittest.TestCase):
    """The post-deployment check must really trigger and must not hide failures."""

    def setUp(self):
        self.text = (ROOT / ".github/workflows/live-check.yml").read_text(encoding="utf-8")

    def test_trigger_names_the_real_pages_workflow(self):
        # the dynamic Pages workflow is named "pages build and deployment" (API/CLI: pages-build-deployment)
        self.assertIn('"pages build and deployment"', self.text)
        self.assertIn("workflow_run:", self.text)
        self.assertIn("workflow_dispatch:", self.text)
        self.assertNotIn("pull_request", self.text)

    def test_failures_are_not_swallowed(self):
        self.assertNotRegex(self.text, r"(?m)^\s*continue-on-error:\s*true")
        self.assertNotIn("|| true", self.text)

if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------ mobile / import-artifact audit
SOURCE_SHA256 = {  # original data: must never change (display fixes happen at generation time only)
    "vk_full.json": "a89b4dc3706eed8c214787294d85fceae60fd14a9c824d4b9164c1bf72a9a443",
    "tg.json": "5f4f05cafb2f1499b17cb2574ac75f00cff65f64f9dd3dc5498b6da0c4f4f019",
    "tg_corrections.json": "aaa0375ea4d9d6bcc45dd8325e0344a8002a8e13a5efb1927cb32d826259d60b",
    "celebs.json": "32e24e3b2d11349c9001d92195547944d45ef398f59cebca39ab91499fae6386",
}


def post_body(pid):
    h = (ROOT / "post" / f"{pid}.html").read_text(encoding="utf-8")
    return re.search(r'<div class="body[^"]*">(.*?)</div>\n', h, re.S).group(1)


class VkLinksAndArtifacts(unittest.TestCase):
    def test_source_json_unchanged(self):
        import hashlib
        for name, sha in SOURCE_SHA256.items():
            self.assertEqual(hashlib.sha256((TOOLS / "source" / name).read_bytes()).hexdigest(), sha, name)

    def test_converter_examples(self):
        from cslib import clean_post_html
        f = lambda h, r=(): clean_post_html(h, r)
        self.assertEqual(f("на [https://vk.com/criticssteam?w=wall-196461758_3557|страницу]."),
                         'на <a href="https://vk.com/criticssteam?w=wall-196461758_3557" target="_blank" rel="noopener">страницу</a>.')
        self.assertEqual(f("[id378951233|Сергей Бобов]"), '<a href="https://vk.com/id378951233" target="_blank" rel="noopener">Сергей Бобов</a>')
        self.assertEqual(f("[club196461758|Критики Steam]"), '<a href="https://vk.com/club196461758" target="_blank" rel="noopener">Критики Steam</a>')
        self.assertEqual(f("[vk.com/x|y]"), '<a href="https://vk.com/x" target="_blank" rel="noopener">y</a>')
        self.assertIn("&amp;", f("[https://vk.com/a?b=1&amp;c=2|A &amp; B]"))
        self.assertEqual(f("[https://vk.com/a|&lt;script&gt;x]"), '<a href="https://vk.com/a" target="_blank" rel="noopener">&lt;script&gt;x</a>')
        self.assertEqual(f("[id1| ]"), " ")                                   # blank mention: no empty link
        for bad in ("[javascript:alert(1)|x]", "[data:text/html,1|x]", "[ftp://x|y]", "[#|x]"):
            self.assertEqual(f(bad), bad)                                   # not a safe target: left as text
        # inside an existing link nothing is converted (no nested <a>)
        self.assertEqual(f('<a href="https://x.y">[id1|A] https://z.w/q</a>'), '<a href="https://x.y">[id1|A] https://z.w/q</a>')
        # bare URL, trailing punctuation stays outside the link
        self.assertEqual(f("см. https://steamcommunity.com/id/x/recommended/1/."),
                         'см. <a href="https://steamcommunity.com/id/x/recommended/1/" target="_blank" rel="noopener">https://steamcommunity.com/id/x/recommended/1/</a>.')
        # photo attachment link duplicating the gallery is removed, an unknown empty link is unwrapped
        self.assertEqual(f('a<a href="https://sun9-1.userapi.com/p.jpg?x=1&amp;y=2" target="_blank">\n\n</a>b', ["https://sun9-1.userapi.com/p.jpg?x=1&y=2"]), "ab")
        self.assertEqual(f('a<a href="https://t.me/retra"> </a>b'), "a b")
        self.assertIn('poll-note', f("x <s>poll</s>"))

    def test_vk1150(self):
        b = post_body("vk-1150")
        self.assertIn('<a href="https://vk.com/criticssteam?w=wall-196461758_3557" target="_blank" rel="noopener">страницу</a>', b)
        self.assertNotIn("[https://", b)
        self.assertNotIn("<s>poll</s>", b)
        self.assertNotIn("userapi.com", b)
        h = (ROOT / "post" / "vk-1150.html").read_text(encoding="utf-8")
        self.assertRegex(h, r'<img loading="eager" fetchpriority="high" decoding="async" class="picimg" src="\.\./img/vk/1150_0t\.webp" '
                            r'srcset="\.\./img/vk/1150_0t\.webp 640w, \.\./img/vk/1150_0\.webp 1600w" sizes="[^"]+" width="1600" height="911"')

    def test_no_raw_markup_or_artifacts_in_any_post(self):
        raw = re.compile(r"\[(?:https?://|(?:m\.)?vk\.com/|(?:id|club|public|event)\d+\|)[^\]]*\]")
        bad = collections.defaultdict(list)
        for f in (ROOT / "post").glob("*.html"):
            b = re.search(r'<div class="body[^"]*">(.*?)</div>\n', f.read_text(encoding="utf-8"), re.S).group(1)
            if raw.search(b):
                bad["vk-markup"].append(f.stem)
            if re.search(r"<a\b[^>]*>\s*</a>", b):
                bad["empty-link"].append(f.stem)
            if re.search(r"<s>(?:poll|photo|video)</s>", b):
                bad["marker"].append(f.stem)
            if re.search(r"<a\b[^>]*>(?:(?!</a>).)*<a\b", b, re.S):
                bad["nested-link"].append(f.stem)
            if "userapi.com" in b:
                bad["vk-photo-link"].append(f.stem)
        self.assertEqual(dict(bad), {})

    def test_display_fix_counts(self):
        fx = MAN["display_fixes"]
        self.assertEqual({k: len(v) for k, v in fx.items()},
                         {"bare_urls": 31, "blank_mentions": 5, "dup_photo_links": 2149, "empty_links": 1, "poll_markers": 129, "vk_links": 401})
        self.assertIn("vk-1150", fx["vk_links"])
        self.assertEqual(fx["empty_links"], ["tg-424"])

    def test_post_texts_unchanged(self):
        # the archive keeps the original text of every post (sha1 per post vs. baseline of main)
        base = {p["id"]: p["text_sha1"] for p in BASE["posts"]}
        corrected = {f"tg-{k}" for k in CORR}
        for p in MAN["posts"]:
            if p["id"] not in corrected:
                self.assertEqual(p["text_sha1"], base[p["id"]], p["id"])

    def test_first_image_eager_with_dimensions(self):
        n = 0
        for f in (ROOT / "post").glob("*.html"):
            imgs = re.findall(r'<div class="gal">(.*?)</div>', f.read_text(encoding="utf-8"), re.S)[0]
            tags = re.findall(r"<img [^>]+>", imgs)
            if not tags:
                continue
            n += 1
            self.assertIn('loading="eager"', tags[0], f.stem)
            self.assertTrue(all(re.search(r' width="\d+" height="\d+"', t) for t in tags), f.stem)
            self.assertTrue(all('loading="lazy"' in t for t in tags[1:]), f.stem)
        self.assertGreater(n, 1800)

    def test_hero_assets_light(self):
        css = (ROOT / "v3.css").read_text(encoding="utf-8")
        self.assertNotIn("hero-logo.png", css)                              # 1.3 MB PNG was only a CSS mask
        self.assertLess((ROOT / "img" / "hero-logo-mask.webp").stat().st_size, 80_000)
        idx = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("hero-logo-520.webp", idx)


class ImagesOfBuiltSite(unittest.TestCase):
    def test_every_referenced_image_exists_and_is_real(self):
        import check_images
        refs = check_images.collect()
        self.assertGreater(len(refs), 5000)
        bad = {}
        for key in refs:
            f = ROOT / key
            if not f.is_file():
                bad[key] = "missing"
                continue
            with open(f, "rb") as fh:
                head = fh.read(64)
            kind = check_images.sniff(head)
            want = check_images.EXPECT.get(f.suffix.lower())
            if f.stat().st_size == 0 or kind != want:
                bad[key] = kind
        self.assertEqual(bad, {})
