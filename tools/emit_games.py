# -*- coding: utf-8 -*-
"""Emit games hub, game pages, quiz redirect, data.js payload pieces."""
import json, re
from pathlib import Path

def playable(p):
    return bool(p) and "сюрреализм" not in (p.get("rubrics") or [])

BAD_NAME = re.compile(
    r"(критики\s*steam|t\.me/|https?://|канал:|чат:|подписаться|рассылк|спокойной ночи|"
    r"доброй ночи|спасибо|напоминаем|поддержать сообщество|спонсор|телеграм|"
    r"переезж|вконтакте\s+и|дорогие друзья|активность|фактограф)",
    re.I,
)

def clean_name(name):
    name = re.sub(r"\s+", " ", name or "").strip(" »>•\"«\t-–—")
    name = re.sub(r"\s*\(.*\)\s*$", "", name).strip()
    name = re.sub(r"[™®]", "", name).strip()
    return name

def good_name(name, catalog=None):
    if not name or not (2 <= len(name) <= 70):
        return False
    if name.startswith("#") or "http" in name.lower():
        return False
    if BAD_NAME.search(name):
        return False
    if name.endswith(":"):
        return False
    if name.endswith((".", ",", ";")) and not name.endswith(("!", "?", "...")):
        if name.endswith(".") and len(name.split()) >= 2:
            return False
    words = name.split()
    if len(words) >= 10:
        return False
    if name[:1].islower() or name.startswith(("или ", "и ", "а ", "но ", "что ", "как ", "Итак", "В ", "На ", "По ")):
        return False
    if catalog is not None and name.lower() in catalog:
        return True
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", name)
    latin = len(re.findall(r"[A-Za-z]", name))
    # Russian sentences: many lowercase cyrillic words
    cyr_lower = len(re.findall(r"[а-яё]{3,}", name))
    if cyr_lower >= 3 and latin < 3:
        return False
    if letters and (latin / max(1, len(letters))) >= 0.55:
        return True
    # short title-like Russian (ГВИНТ, Ведьмак, etc.)
    if 1 <= len(words) <= 6 and name[0].isupper():
        return True
    return False

def first_content_line(t):
    for line in (t or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#") or s == "poll":
            continue
        if re.match(r"^\([^)]{3,24}\)\s*:", s):  # (Английский):
            continue
        return s
    return ""

def extract_game_name(p, catalog=None):
    """Identify the reviewed game from typographic titles, answers, Steam slugs, 'на …', or a title-like first line."""
    t = p.get("text") or ""

    def take(raw):
        name = clean_name(raw)
        return name if good_name(name, catalog) else None

    for m in re.finditer(r"(?m)^\s*(?:»|>>)\s*([^\n#]{2,70}?)\s*$", t):
        name = take(m.group(1))
        if name:
            return name
    m = re.search(
        r"(?i)(?:верный|правильный)\s+ответ(?:\s+конечно\s+же)?\s*[:—–\-]\s*([^\n#]{2,70})",
        t,
    )
    if m:
        name = take(m.group(1))
        if name:
            return name
    m = re.search(r"(?i)конечно\s+же\s+([A-ZА-ЯЁ][^\n#]{1,70})", t)
    if m:
        name = take(m.group(1))
        if name:
            return name
    m = re.search(r"store\.steampowered\.com/app/\d+/([A-Za-z0-9_\-]+)", t)
    if m:
        name = take(m.group(1).replace("_", " ").replace("-", " "))
        if name:
            return name
    m = re.search(r"(?im)^#\S+\s+на\s+([^\n#]+?)(?:\s+от\s+|\s*$)", t)
    if m:
        name = take(m.group(1))
        if name:
            return name
    # hashtag line plus a leftover Latin/title fragment on the same line
    m = re.search(r"(?im)^#\S+(?:\s+#\S+)*\s+([A-ZА-ЯЁ][^\n#]{1,60}?)\s*$", t)
    if m:
        name = take(m.group(1))
        if name:
            return name
    fl = first_content_line(t)
    fl = re.sub(r"^(?:»|>>)\s*", "", fl)
    name = take(fl)
    if name:
        return name
    return None

def hide_name(text, name):
    if not name or not text:
        return text or ""
    variants = {name, re.sub(r"[™®]", "", name).strip()}
    out = text
    for v in sorted((x for x in variants if len(x) >= 2), key=len, reverse=True):
        out = re.sub(re.escape(v), "…", out, flags=re.I)
    return out

def hide_year(text, year):
    t = text or ""
    y = str(year)
    t = re.sub(r"\b" + re.escape(y) + r"\b", "…", t)
    t = re.sub(r"\b\d{1,2}[./]\d{1,2}[./]" + re.escape(y) + r"\b", "…", t)
    return t

def clue_body(p, game=None):
    """Review text with title lines, hashtags and URLs removed; game name masked."""
    chunks = []
    for line in (p.get("text") or "").splitlines():
        s = line.strip()
        if not s or s == "poll":
            continue
        if s.startswith("#"):
            continue
        if re.match(r"^(?:»|>>)\s*", s):
            continue
        if game and re.fullmatch(re.escape(game), s, re.I):
            continue
        chunks.append(s)
    body = " ".join(chunks)
    body = re.sub(r"https?://\S+", "", body)
    if game:
        body = hide_name(body, game)
    body = re.sub(r"\s+", " ", body).strip()
    return body

ANNOUNCE_RE = re.compile(
    r"переезж|дорогие друзья|подписаться на|t\.me/|пока есть Вы|топ-10 самых активных|фактограф",
    re.I,
)
SKIP_RUBRICS = {"топлояльных", "итогилояльности"}

def parse_celeb_quote(p, game):
    """Only when a celebrity name and a quote are written in the post text — never invented from the image."""
    t = p.get("text") or ""
    if re.search(r"(?m)^\s*\((Английский|Турецкий|Японский|Немецкий|Китайский|Испанский|Французский|Итальянский|Польский|Корейский)", t):
        return None, None
    for line in t.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("»") or s.startswith(">>"):
            continue
        if game and re.fullmatch(re.escape(game), s, re.I):
            continue
        m = re.match(
            r"^([A-ZА-ЯЁ][A-Za-zА-Яа-яЁё\-\.]+\s+[A-ZА-ЯЁ][A-Za-zА-Яа-яЁё\-\.]+(?:\s+[A-ZА-ЯЁ][A-Za-zА-Яа-яЁё\-\.]+)?)\s*[—–\-]\s+(.+)$",
            s,
        )
        if not m:
            continue
        name, quote = m.group(1).strip(), m.group(2).strip(" «»\"'")
        if not (5 <= len(name) <= 40 and len(quote) >= 8):
            continue
        if re.search(r"критики|подпис|рубрик|http|обзор|друзья|напомина", name, re.I):
            continue
        if name.lower() in quote.lower():
            quote = hide_name(quote, name)
        if name.lower() in quote.lower() or len(quote) < 8:
            continue
        return name, quote
    return None, None

def src_of(pid):
    s = str(pid)
    if s.startswith("vk") or s.startswith("vk-"):
        return "vk"
    return "tg"

def run(ctx):
    OUT = ctx["OUT"]
    SITE = ctx["SITE"]
    arch = ctx["arch"]
    byid = ctx["byid"]
    celebs = ctx["celebs"]
    page = ctx["page"]
    esc = ctx["esc"]
    excerpt = ctx["excerpt"]
    rd = ctx["rd"]
    GAMES_NAV = ctx["GAMES_NAV"]
    PRAVDA_FAKES = ctx["PRAVDA_FAKES"]

    play = [p for p in arch if playable(p)]

    # high-confidence catalog helps accept Russian / short titles later
    catalog = set()
    for p in play:
        g = extract_game_name(p)
        if g:
            catalog.add(g.lower())

    celeb_rows = []
    seen_celeb = set()
    for c in celebs:
        pid = "tg-%s" % c["id"]
        p = byid.get(pid)
        if not playable(p):
            continue
        img = "img/tg/%s_0.webp" % c["id"]
        if not (OUT / img).exists():
            img = "img/tg/%s_0.jpg" % c["id"]
            if not (OUT / img).exists():
                continue
        row = dict(c)
        row["img"] = img
        row["post"] = "post/tg-%s.html" % c["id"]
        celeb_rows.append(row)
        seen_celeb.add(pid)

    for p in play:
        if "обзорызнаменитостей" not in (p.get("rubrics") or []):
            continue
        if p["id"] in seen_celeb:
            continue
        if not p.get("imgs"):
            continue
        game = extract_game_name(p, catalog)
        celeb, quote = parse_celeb_quote(p, game)
        if not (game and celeb and quote):
            continue
        celeb_rows.append({
            "id": p["id"],
            "celeb": celeb,
            "game": game,
            "verdict": "",
            "quote": quote,
            "note": "",
            "img": p["imgs"][0],
            "post": "post/%s.html" % p["id"],
        })
        seen_celeb.add(p["id"])

    igra = []
    seen_pair = set()
    for p in play:
        game = extract_game_name(p, catalog)
        if not game:
            continue
        if any(k in (p.get("rubrics") or []) for k in SKIP_RUBRICS):
            continue
        raw = clue_body(p, game)
        if not raw:
            continue
        if game.lower() in raw.lower():
            continue
        if len(re.sub(r"\s+", "", raw)) < 40:
            continue
        if ANNOUNCE_RE.search(raw):
            continue
        if len(raw) > 260:
            raw = raw[:260].rstrip() + "…"
        key = (game.lower(), raw[:80])
        if key in seen_pair:
            continue
        seen_pair.add(key)
        igra.append({"game": game, "excerpt": raw, "post": "post/%s.html" % p["id"], "id": p["id"]})

    year_items = []
    for p in play:
        if not p.get("date") or len(p["date"]) < 4:
            continue
        year = p["date"][:4]
        raw = hide_year(excerpt(p["text"], 240), year)
        if year in raw:
            continue
        if len(re.sub(r"\s+", "", raw)) < 40:
            continue
        title = p.get("t") or ""
        if year in title:
            title = hide_year(title, year)
            if year in title:
                title = ""
        year_items.append({
            "year": year,
            "when": rd(p["date"]),
            "excerpt": raw,
            "title": title,
            "post": "post/%s.html" % p["id"],
            "id": p["id"],
        })

    pravda = []
    for p in play:
        ex = excerpt(p["text"], 220)
        if len(ex) < 70:
            continue
        if ANNOUNCE_RE.search(ex):
            continue
        pravda.append({"text": ex, "real": True, "post": "post/%s.html" % p["id"], "id": p["id"]})
    for fx in PRAVDA_FAKES:
        pravda.append({"text": fx, "real": False, "post": "", "id": None})

    times = []
    for p in play:
        if not p.get("date"):
            continue
        times.append({
            "id": p["id"],
            "title": p["t"],
            "when": rd(p["date"]),
            "year": p["date"][:4],
            "excerpt": excerpt(p["text"], 200) or p["t"],
            "img": p["imgs"][0] if p["imgs"] else "",
            "post": "post/%s.html" % p["id"],
            "src": p["source"],
        })

    games_payload = {"igra": igra, "year": year_items, "pravda": pravda, "times": times}
    (OUT / "games").mkdir(parents=True, exist_ok=True)

    def strip_tags(s):
        return re.sub(r"<[^>]+>", "", s or "")

    def game_page(path, kick, title, lede, inner, typ="Quiz", extra_js="games.js"):
        back = "../games.html" if path.startswith("games/") else "games.html"
        body = (
            '<section class="pg quizp"><div class="ph1"><span class="kick">%s</span>\n'
            "<h1>%s</h1>\n"
            '<p class="lede">%s</p>\n'
            '<p class="nt">В испытаниях нет текстов рубрики #Сюрреализм — их лучше читать целиком, а не по обрывкам. Ответы ведут к настоящим страницам архива.</p></div>\n'
            '<div class="game-stage">%s</div>\n'
            '<p style="margin-top:36px"><a class="ghost sm" href="%s">%s Все испытания</a></p>\n'
            "</section>"
        ) % (esc(kick), title, lede, inner, back, "\u2190")
        ld = {
            "@context": "https://schema.org",
            "@type": typ,
            "name": strip_tags(title),
            "description": strip_tags(lede)[:300],
            "url": "%s/%s" % (SITE, path),
            "inLanguage": "ru",
            "isPartOf": {"@type": "WebSite", "name": "Критики Steam", "url": SITE},
        }
        depth = 1 if path.startswith("games/") else 0
        (OUT / path).write_text(
            page(path, "%s \u2014 Критики Steam" % strip_tags(title),
                 strip_tags(lede)[:180], body, depth=depth, typ="website", ld=ld, extra_js=extra_js),
            encoding="utf-8",
        )

    cards = []
    for i, (u, n, s) in enumerate(GAMES_NAV[1:], start=1):
        cards.append(
            '<a class="gcard" href="%s"><span class="mono">0%d / испытание</span><h2>%s</h2><p>%s</p></a>'
            % (u, i, esc(n), esc(s))
        )
    hub = (
        '<section class="pg"><div class="ph1"><span class="kick">Кабинет критика</span>\n'
        "<h1>Испытания</h1>\n"
        '<p class="lede">Пять игр по настоящему архиву ВКонтакте и Telegram. Никаких выдуманных фактов о проекте: вопросы берутся из опубликованных постов, кроме рубрики #Сюрреализм \u2014 её мы оставляем для чтения, не для викторины.</p></div>\n'
        '<div class="ghub">%s</div></section>'
    ) % "".join(cards)
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "Испытания критика",
        "description": "Пять игр по архиву Критиков Steam.",
        "url": SITE + "/games.html",
        "inLanguage": "ru",
    }
    (OUT / "games.html").write_text(
        page(
            "games.html",
            "Испытания критика \u2014 Критики Steam",
            "Пять испытаний по архиву Критиков Steam: знаменитости, игры, годы, правда или выдумка и машина времени.",
            hub,
            ld=ld,
        ),
        encoding="utf-8",
    )

    game_page(
        "games/znamenitost.html",
        "Испытание · 01",
        "Угадай знаменитость",
        "Перед вами настоящий обзор из Steam, опубликованный Критиками. Кому из знаменитостей его \u00abприписали\u00bb?",
        '<div class="quiz" id="quiz"><div class="qh"><span id="qn">1/10</span><span id="qs">Счёт: 0</span></div>\n'
        '<div class="qgame" id="qg"></div><blockquote id="qq"></blockquote><div class="qo" id="qo"></div><div class="qr" id="qr"></div></div>',
        extra_js="games.js",
    )
    game_page(
        "games/igra.html",
        "Испытание · 02",
        "Что за игра?",
        "Обрывок настоящего текста из архива. Название игры из него убрано. Сможете узнать, о чём речь?",
        '<div class="quiz" id="game-igra"><div class="qh"><span id="gi-n">1/10</span><span id="gi-s">Счёт: 0</span></div>\n'
        '<blockquote id="gi-q"></blockquote><div class="qo" id="gi-o"></div><div class="qr" id="gi-r"></div></div>',
    )
    game_page(
        "games/leto.html",
        "Испытание · 03",
        "Год в летописи",
        "Проекту уже шестой год. Текст перед вами вышел в один из них. Какой?",
        '<div class="quiz" id="game-leto"><div class="qh"><span id="gy-n">1/10</span><span id="gy-s">Счёт: 0</span></div>\n'
        '<p class="qgame" id="gy-t"></p><blockquote id="gy-q"></blockquote><div class="qo" id="gy-o"></div><div class="qr" id="gy-r"></div></div>',
    )
    game_page(
        "games/pravda.html",
        "Испытание · 04",
        "Правда или выдумка",
        "Одна строка \u2014 из архива Критиков. Другая сочинена только для этого испытания и в летописи не существует. Отличите живой текст от подделки.",
        '<div class="quiz" id="game-pravda"><div class="qh"><span id="gp-n">1/10</span><span id="gp-s">Счёт: 0</span></div>\n'
        '<blockquote id="gp-q"></blockquote><div class="qo" id="gp-o"></div><div class="qr" id="gp-r"></div></div>',
    )
    game_page(
        "games/mashina.html",
        "Испытание · 05",
        "Машина времени",
        "Один ход \u2014 и вы оказываетесь в случайном дне проекта, кроме публикаций #Сюрреализм. Можно прыгать снова и снова.",
        '<div id="game-mashina"><p class="lede">Машина не угадывает \u2014 она переносит. Запускайте, когда будете готовы.</p>\n'
        '<div class="game-actions"><button class="btn" id="tm-go">Перенестись</button></div>\n'
        '<div id="tm-stage"></div></div>',
        typ="WebPage",
    )

    redir_head = '<meta http-equiv="refresh" content="0;url=games/znamenitost.html">'
    redir_body = (
        '<section class="pg"><div class="ph1"><span class="kick">Испытания</span>\n'
        "<h1>Угадай знаменитость</h1>\n"
        '<p class="lede">Это испытание живёт в кабинете критика.</p>\n'
        '<p><a class="btn" href="games/znamenitost.html">Перейти к игре \u2192</a></p></section>'
    )
    (OUT / "quiz.html").write_text(
        page(
            "games/znamenitost.html",
            "Угадай знаменитость \u2014 Критики Steam",
            "Угадайте, какой знаменитости Критики Steam приписали реальный обзор из Steam.",
            redir_body,
            extra_head=redir_head,
        ),
        encoding="utf-8",
    )

    return {
        "celebs": celeb_rows,
        "games": games_payload,
        "counts": {
            "igra": len(igra),
            "year": len(year_items),
            "pravda": len(pravda),
            "times": len(times),
            "celebs": len(celeb_rows),
            "igra_vk": sum(1 for x in igra if src_of(x["id"])=="vk"),
            "igra_tg": sum(1 for x in igra if src_of(x["id"])=="tg"),
            "year_vk": sum(1 for x in year_items if src_of(x["id"])=="vk"),
            "year_tg": sum(1 for x in year_items if src_of(x["id"])=="tg"),
            "pravda_vk": sum(1 for x in pravda if x.get("id") and src_of(x["id"])=="vk"),
            "pravda_tg": sum(1 for x in pravda if x.get("id") and src_of(x["id"])=="tg"),
            "times_vk": sum(1 for x in times if src_of(x["id"])=="vk"),
            "times_tg": sum(1 for x in times if src_of(x["id"])=="tg"),
            "celebs_vk": sum(1 for x in celeb_rows if src_of(x.get("id") or x.get("post",""))=="vk" or str(x.get("post","")).startswith("post/vk")),
            "celebs_tg": sum(1 for x in celeb_rows if not (src_of(x.get("id") or x.get("post",""))=="vk" or str(x.get("post","")).startswith("post/vk"))),
        },
    }
