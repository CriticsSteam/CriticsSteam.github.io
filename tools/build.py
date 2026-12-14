#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, re, os, html, sys
from pathlib import Path
from datetime import datetime
from collections import Counter, OrderedDict
from bs4 import BeautifulSoup
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from cslib import (TAG_RE, is_rubric, tag_key, tag_name, section_text,
                   plural, nplural, RUBRIC_ALIASES, canon_rubric, canon_rubrics, summarize,
                   clean_post_html, display_text)

OUT = Path(os.environ.get("OUT_DIR") or TOOLS.parent)
SRC = TOOLS / "source"
# cache-busting tags: bump ASSET_V whenever v3.css / v3.js / games.js change
ASSET_V = "m4"
HERO_V = "lg5"
SITE = os.environ.get("SITE_URL", "https://criticssteam.github.io")
M = ["января","февраля","марта","апреля","мая","июня","июля","августа","сентября","октября","ноября","декабря"]

PRETTY = {
    "сюрреализм": "Сюрреализм",
    "обзорызнаменитостей": "Обзоры знаменитостей",
    "обзорызнамеитостей": "ОбзорыЗнамеитостей",
    "иностранныйобзор": "Иностранный обзор",
    "яндексобзор": "ЯндексОбзор",
    "ягдексобзор": "ЯгдексОбзор",
    "угадайигрупообзору": "Угадай игру по обзору",
    "угадайигрупообзоруanswer": "Угадай игру по обзору (ответ)",
    "мобильныекритики": "Мобильные критики",
    "честныйобзор": "Честный обзор",
    "честныйобзо": "ЧестныйОбзо",
    "историческиеобзоры": "Исторические обзоры",
    "историческийобзор": "Исторический обзор",
    "топлояльных": "Топ лояльных",
    "интерактив": "Интерактив",
    "вашикомментарии": "Ваши комментарии",
    "итогилояльности": "Итоги лояльности",
    "рекомендации": "Рекомендации",
    "оффтоп": "Оффтоп",
    "юмореска": "Юмореска",
    "афоризмы": "Афоризмы",
    "хьюмор": "Хьюмор",
    "видеокритика": "Видеокритика",
    "халява": "Халява",
    "steamevents": "Steam Events",
    "опросы": "Опросы",
    "фактография": "Фактография",
    "ремейк": "Ремейк",
    "мета": "Мета",
    "мысли": "Мысли",
    "анонсы": "Анонсы",
    "юбилей": "Юбилей",
    "другое": "Другое",
    "пополнения": "Пополнения",
    "разработчики": "Разработчики",
    "вопросдня": "Вопрос дня",
    "ивент": "Ивент",
    "цитатник": "Цитатник",
    "ответразработчика": "Ответ разработчика",
    "критикикинематографа": "Критики кинематографа",
    "артефактыизвосточнойевропы": "Артефакты из Восточной Европы",
    "артефактыизяпонскойимперии": "Артефакты из японской империи",
    "музыкальныеобзоры": "Музыкальные обзоры",
    "банобзор": "БанОбзор",
    "честноеруководство": "Честное руководство",
    "безумие": "Безумие",
    "пушкин": "Пушкин",
    "youtube": "YouTube",
    "критикистрим": "КритикиСтрим",
    "сгенерированныйобзор": "Сгенерированный обзор",
    "none": "Без рубрики",
}

def pretty(k):
    return PRETTY.get(k, k[:1].upper() + k[1:] if k else k)

def rd(iso):
    if not iso: return ""
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{t.day} {M[t.month-1]} {t.year}"

def esc(x):
    return html.escape(str(x or ""), quote=True)

SERVICE_RE = re.compile(
    r"^\s*(Channel\s+(created|photo updated|video updated|name was changed|description updated|deleted)|"
    r".+\s+pinned\s+(a photo|a video|a message|«|\"|“)|"
    r".+\s+unpinned\s+)",
    re.I | re.S,
)

def is_junk_tg(raw):
    if raw.get("service"):
        return True
    text = (raw.get("text") or "").strip()
    if SERVICE_RE.search(text):
        return True
    if not text and not raw.get("imgs") and not raw.get("video") and not raw.get("poll") and not raw.get("document") and not raw.get("voice"):
        return True
    return False

# First genuine Critics Steam review in TG is post 355 (29 June 2024, "Первый постик…").
# Post 353 (28 June 2024) is the rebrand announcement — keep it. Never drop #Сюрреализм.
CS_TG_START_ID = 355
CS_TG_REBRAND_KEEP = {353}

def is_faktografia_tg(raw):
    tid = raw.get("id")
    text = raw.get("text") or ""
    if re.search(r"#сюрреализм", text, re.I):
        return False
    if tid in CS_TG_REBRAND_KEEP:
        return False
    if tid is not None and tid < CS_TG_START_ID:
        return True
    return False

def is_halyava(text, rubrics=None):
    if any("халяв" in str(r).lower() for r in (rubrics or [])):
        return True
    if re.search(r"#халяв", text or "", re.I):
        return True
    if re.search(r"100%\s*скидк\w*\s+в\s+steam", text or "", re.I):
        return True
    return False

GAMES_NAV = [
    ("games.html", "Все испытания", "Пять игр по архиву ВКонтакте и Telegram"),
    ("games/znamenitost.html", "Угадай знаменитость", "Кому «приписали» этот обзор?"),
    ("games/igra.html", "Что за игра?", "Узнайте игру по обрывку текста"),
    ("games/leto.html", "Год в летописи", "В каком году это вышло?"),
    ("games/pravda.html", "Правда или выдумка", "Из архива или сочинено для испытания?"),
    ("games/mashina.html", "Машина времени", "Случайный день из жизни проекта"),
]

PRAVDA_FAKES = [
    "Провёл в главном меню сорок часов и ни о чём не жалею: оттуда лучше всего видно закат.",
    "Игра сама себя сохранила, когда я пошёл за чаем. Видимо, тоже устала.",
    "Туториал длился дольше, чем моя карьера в большом спорте. Рекомендую только терпеливым.",
    "На десятой концовке понял, что персонаж всё это время был моим холодильником.",
    "Открытый мир прекрасный, но все жители просят вернуть кастрюлю, которой у меня нет.",
    "Собрал все достижения, кроме одного: «выйти погулять». Оно, кажется, заблокировано навсегда.",
    "Система крафта позволяет сделать что угодно, кроме нормального стула. Стул — платная подписка.",
    "Босc извиняется перед каждым ударом. Я чуть не поставил «в основном положительные» только за манеры.",
    "Мультиплеер замечательный, пока никто не заходит. Как только заходит друг, сервер вспоминает про дела.",
    "Карта такая большая, что я завёл в игре вторую работу — просто чтобы оплачивать дорогу до сюжета.",
    "После патча лошади стали вежливее, а торговцы — наоборот. Баланс, говорят, сохранился.",
    "Стеalth работает идеально, если враги спят. Если не спят, игра предлагает вам тоже прилечь.",
    "Провёл ночь в очереди на ивентовый меч. Меч оказался ложкой. Ложка легендарного качества.",
    "Сюжет объяснили в двухчасовом ролике после титров. Титры я пропустил, ролик — тоже, но дух уловил.",
    "Экономика в игре настолько живая, что мои монеты ушли в отпуск без меня.",
    "Перепрошёл кампанию за антагониста и понял, что он просто хотел тишины в чате.",
    "Редактор персонажа позволил сделать точную копию соседа. Сосед теперь не здоровается.",
    "Сложность «кошмар» отличается от «лёгкой» только тем, что интерфейс начинает вами гордиться.",
    "Нашёл секретную концовку: игра предлагает удалить себя и начать читать бумажную книгу.",
    "Кооператив на четверых работает, если трое из вас — очень дисциплинированные стулья.",
    "Достижение «не умереть ни разу» я получил за то, что игра забыла загрузить меня на уровень.",
    "В инвентаре триста камней и одна надежда. Надежду нельзя положить на верстак.",
    "Разработчики написали, что баг с летающими рыбами — теперь особенность мира. Рыбы согласны.",
    "Система диалогов умная: на любую реплику НПС отвечает «понял, бро», и жизнь становится проще.",
    "Я защищал деревню семнадцать часов. Деревня построила памятник и переехала без меня.",
    "Саундтрек настолько хороший, что я остановился в меню и прожил там маленькую жизнь.",
    "Победил финального босса взглядом. В патчноуте это назвали «непредвиденным использованием камеры».",
    "В тизере обещали космос, в релизе дали очень большой подвал. Подвал, надо признать, звёздный.",
    "Друг сказал, что это лучшая стратегия года. Друг оказался ботом из обучающей миссии.",
    "Я поставил игре плюс за честность: в главном меню написано «сохранения могут исчезнуть». Они исчезли.",
]

def clean_tg(h):
    if not h: return ""
    s = BeautifulSoup(h, "html.parser")
    for e in s.select("i.emoji"):
        e.unwrap()
    for e in s.find_all(True):
        if e.name not in ("a","b","strong","i","em","br","code","pre","blockquote","u","s"):
            e.unwrap(); continue
        href = e.get("href"); e.attrs = {}
        if href and href.startswith("?q="):
            href = "https://t.me/s/criticssteam" + href
        if e.name == "a" and href:
            e["href"] = href; e["target"] = "_blank"; e["rel"] = "noopener"
    return str(s)

# Owner-requested title fixes (tools/source/title_overrides.json): title only, text untouched.
TITLE_OVR = {}
if (SRC / "title_overrides.json").exists():
    TITLE_OVR = json.load(open(SRC / "title_overrides.json", encoding="utf-8"))["titles"]

def title_of(p):
    t = display_text(p["text"] or "")
    m = re.search(r"(?:»|>>)\s*([^\n#]{2,80})", t)
    if m and len(m.group(1).strip()) > 1:
        return m.group(1).strip(" »>")
    m = re.search(r"store\.steampowered\.com/app/\d+/([^/?\s]+)", t)
    if m:
        return m.group(2).replace("_", " ") if False else m.group(1).replace("_", " ")
    lines = [l.strip() for l in t.split("\n") if len(re.sub(r"[\W_]", "", l)) > 2]
    # drop pure hashtag lines
    lines = [l for l in lines if not re.fullmatch(r"[#@\wА-Яа-яЁё\s/]+", l) or not l.startswith("#")]
    if not lines:
        if re.search(r"(?m)^\s*poll\s*$", p["text"] or ""):  # the VK export left only its poll marker
            return "Опрос ВКонтакте"
        if p.get("voice"):
            return "Голосовое сообщение"
        if p.get("vk_num"):
            return f"Пост №{p['vk_num']}"
        return f"Пост {p['id']}"
    s = lines[0]
    return (s[:80] + "…") if len(s) > 80 else s

def excerpt(t, n=160):
    t = re.sub(r"#\S+", "", t or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:n] + "…") if len(t) > n else t

KIND_LABEL = {
    "видеокритика": "Видеокритика",
    "обзорызнаменитостей": "Обзор знаменитости:",
}

def describe(p, n=160):
    """Clean short description for cards / RSS / meta (see cslib.summarize)."""
    prim = p.get("primary") or "none"
    label = KIND_LABEL.get(prim) or (f"{pretty(prim)}:" if prim != "none" else None)
    d = summarize(display_text(p.get("text") or ""), n, kind_label=label, title=p.get("t"))
    if not d and p.get("voice"):
        d = f"Голосовое сообщение ({p['voice']})"
    return d

YT_ID_RE = re.compile(r"(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})")

def clean_vk_embed(src):
    from urllib.parse import urlparse, parse_qs, urlencode
    src = (src or "").replace("&amp;", "&")
    if "video_ext.php" not in src:
        return None
    q = parse_qs(urlparse(src).query)
    oid = (q.get("oid") or [""])[0]
    vid = (q.get("id") or [""])[0]
    hsh = (q.get("hash") or [""])[0]
    if not oid or not vid:
        return None
    params = {"oid": oid, "id": vid, "hd": "2"}
    if hsh:
        params["hash"] = hsh
    return "https://vk.com/video_ext.php?" + urlencode(params)

def video_facade(kind, src, poster, pre=""):
    img = ""
    if poster:
        img = f'<img class="vfacade-poster" src="{pre}{esc(poster)}" alt="" loading="lazy">'
    return (
        f'<button type="button" class="vfacade" data-vkind="{esc(kind)}" data-vsrc="{esc(src)}" aria-label="Смотреть видео">'
        f'{img}<span class="vfacade-play" aria-hidden="true"></span>'
        f'<span class="vfacade-label">Смотреть видео</span></button>'
    )

def yt_poster(yid):
    for stem in (f"img/yt/{yid}", f"img/yt/{yid}t"):
        for ext in (".webp", ".jpg"):
            if (OUT / f"{stem}{ext}").exists():
                return f"{stem}{ext}"
    return None

def video_list(p):
    """[(kind, src, poster)] for a post: VK / YouTube / Telegram video embeds."""
    bits, seen = [], set()
    yids = list(p.get("youtube") or [])
    vk_embeds = []
    for src in p.get("iframes") or []:
        src = (src or "").replace("&amp;", "&")
        m = YT_ID_RE.search(src)
        if m:
            yids.append(m.group(1))
            continue
        vk = clean_vk_embed(src)
        if vk:
            vk_embeds.append(vk)
    hashes = {}
    for src in vk_embeds:
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(src).query)
        key = ((q.get("oid") or [""])[0], (q.get("id") or [""])[0])
        if q.get("hash"):
            hashes[key] = q["hash"][0]
    for v in p.get("vk_videos") or []:
        oid, vid = str(v.get("oid") or ""), str(v.get("id") or "")
        if not oid or not vid:
            continue
        params = {"oid": oid, "id": vid, "hd": "2"}
        if hashes.get((oid, vid)):
            params["hash"] = hashes[(oid, vid)]
        from urllib.parse import urlencode
        vk_embeds.append("https://vk.com/video_ext.php?" + urlencode(params))
    poster0 = (p.get("imgs") or [None])[0]
    for vk in vk_embeds:
        if vk in seen:
            continue
        seen.add(vk)
        bits.append(("vk", vk, poster0))
    for yid in list(dict.fromkeys(yids)):
        if yid in seen:
            continue
        seen.add(yid)
        bits.append(("yt", f"https://www.youtube-nocookie.com/embed/{yid}?autoplay=1", yt_poster(yid) or poster0))
    if p.get("source") == "tg" and p.get("video"):
        tid = p.get("tg_id")
        if not tid and str(p.get("id", "")).startswith("tg-"):
            tid = str(p["id"])[3:]
        if tid:
            key = f"tg:{tid}"
            if key not in seen:
                seen.add(key)
                bits.append(("tg", f"criticssteam/{tid}", poster0))
    return bits

def iframe_html(p, pre="../"):
    return "\n".join(video_facade(k, src, poster, pre) for k, src, poster in video_list(p))

def media_rel(stem):
    """Return an existing full-size media path for a stem like 'img/vk/1_0', preferring WebP."""
    for ext in (".webp", ".jpg"):
        if (OUT / f"{stem}{ext}").exists():
            return f"{stem}{ext}"
    return None

def media_stem(rel):
    for suf in (".webp", ".jpg", ".jpeg", ".png"):
        if rel.endswith(suf):
            return rel[:-len(suf)]
    return rel

# ---------------- load ----------------
vk = json.load(open(SRC / "vk_full.json", encoding="utf-8"))
tg = json.load(open(SRC / "tg.json", encoding="utf-8"))
celebs = json.load(open(SRC / "celebs.json", encoding="utf-8"))
info = tg.get("info", {})
counters = info.get("counters", {})

arch = []

def _vk_rubrics(p):
    """Rubric keys of a VK post, in order of appearance, from its hashtags (alias not applied)."""
    rubs = []
    for t in p["hashtags"]:
        k = tag_key(t)
        if is_rubric(t) and k not in rubs:
            rubs.append(k)
    return rubs


# VK posts
for p in vk["posts"]:
    imgs = []
    for i, _u in enumerate(p["imgs_remote"]):
        rel = media_rel(f"img/vk/{p['vk_num']}_{i}")
        if rel:
            imgs.append(rel)
    # youtube thumbs as fallback/extra
    for yid in p.get("youtube") or []:
        rel = media_rel(f"img/yt/{yid}")
        if rel and rel not in imgs:
            imgs.append(rel)
    item = {
        "id": p["id"],              # vk-123
        "num": p["vk_num"],
        "source": "vk",
        "date": p["date"],
        "text": p["text"],
        "html": p["html"],
        "imgs": imgs,
        "video": bool(p.get("iframes") or p.get("youtube") or p.get("vk_videos")),
        "iframes": p.get("iframes") or [],
        "youtube": p.get("youtube") or [],
        "hashtags": p["hashtags"],
        # rubrics from the post's own hashtags with the current rubric rules (the importer's stored
        # "rubrics" used the old rule, where a known name without @criticssteam was not a rubric)
        "rubrics": canon_rubrics(_vk_rubrics(p)),
        "primary": canon_rubric(_vk_rubrics(p)[0]) if _vk_rubrics(p) else "none",
        "views": "",
        "wall_ids": p.get("wall_ids") or [],
        "text_chars": p.get("text_chars") or re.sub(r"\s+", "", p["text"]),
        "orig": f"https://vk.com/wall-196461758_{p['wall_ids'][0]}" if p.get("wall_ids") else "https://vk.com/criticssteam",
        "poll": None,
        "document": None,
        "imgs_remote": p.get("imgs_remote") or [],
        "links": p.get("links") or [],
        "reposts": p.get("reposts") or [],
    }
    item["t"] = TITLE_OVR.get(item["id"]) or title_of(item)
    item["vk_videos"] = p.get("vk_videos") or []
    if is_halyava(item["text"], item["rubrics"]):
        continue
    arch.append(item)

# Verified corrections of the Telegram import (see tools/tg_verify.py, tools/tg_extract.py).
# Only the post's own text is restored; date, id and media stay as imported.
TG_CORR = {}
if (SRC / "tg_corrections.json").exists():
    TG_CORR = {int(k): v for k, v in json.load(open(SRC / "tg_corrections.json", encoding="utf-8"))["posts"].items()}

# TG posts
for p in tg["posts"]:
    if p["id"] in TG_CORR:
        c = TG_CORR[p["id"]]
        p = dict(p, text=c["text"], html=c["html"], reply_to=c.get("reply_to"), voice=c.get("voice"))
    tags = ["#" + t for t in TAG_RE.findall(p.get("text") or "")]
    rubs, seen = [], set()
    for t in tags:
        k = canon_rubric(tag_key(t))
        if is_rubric(t) and k not in seen:
            rubs.append(k); seen.add(k)
    imgs = []
    for i, _u in enumerate(p.get("imgs") or []):
        rel = media_rel(f"img/tg/{p['id']}_{i}")
        if rel:
            imgs.append(rel)
    html_c = clean_tg(p.get("html") or "")
    text = p.get("text") or ""
    item = {
        "id": f"tg-{p['id']}",
        "tg_id": p["id"],
        "num": p["id"],
        "source": "tg",
        "date": p.get("date") or "",
        "text": text,
        "html": html_c,
        "imgs": imgs,
        "video": bool(p.get("video")),
        "iframes": [],
        "youtube": [],
        "hashtags": tags,
        "rubrics": rubs,
        "primary": rubs[0] if rubs else "none",
        "views": p.get("views") or "",
        "wall_ids": [],
        "text_chars": re.sub(r"\s+", "", text),
        "orig": f"https://t.me/criticssteam/{p['id']}",
        "reply_to": p.get("reply_to"),
        "voice": p.get("voice"),
        "imgs_remote": p.get("imgs") or [],
        "links": p.get("links") or [],
        "corrected": p["id"] in TG_CORR,
    }
    item["t"] = TITLE_OVR.get(item["id"]) or title_of(item)
    item["poll"] = p.get("poll")
    item["document"] = p.get("document")
    item["vk_videos"] = []
    if is_junk_tg(p) or is_faktografia_tg(p) or is_halyava(item["text"], item["rubrics"]):
        continue
    arch.append(item)

arch.sort(key=lambda p: (p["date"] or "", p["id"]))
byid = {p["id"]: p for p in arch}

# Rubric-merge invariant (see tools/audit_rubrics.py): every rubric hashtag in the original text
# must end up in the post's rubric list under its canonical name, and no typo variant (alias)
# may survive as a rubric of its own. Fails the build instead of silently shipping a split rubric.
for _p in arch:
    _want = canon_rubrics([tag_key("#" + n) for n in TAG_RE.findall(_p["text"] or "") if is_rubric("#" + n)])
    assert sorted(_p["rubrics"]) == sorted(_want), f'{_p["id"]}: rubrics {_p["rubrics"]} != hashtags {_want}'
    assert not set(_p["rubrics"]) & set(RUBRIC_ALIASES), f'{_p["id"]}: alias rubric survived {_p["rubrics"]}'
    assert canon_rubric(_p["primary"]) == _p["primary"], f'{_p["id"]}: non-canonical primary {_p["primary"]}'

def write_data(name, var_js):
    """Write data/<name> and return its URL with a content-hash cache tag."""
    (OUT / "data").mkdir(exist_ok=True)
    (OUT / "data" / name).write_text(var_js, encoding="utf-8")
    return f"data/{name}?v=" + __import__("hashlib").sha1(var_js.encode("utf-8")).hexdigest()[:10]

# tools/export_zombie_farm.py runs this script with CS_DUMP_ARCH=<file> to reuse
# exactly the same loading / correction / classification logic, then stops here.
if os.environ.get("CS_DUMP_ARCH"):
    dump = []
    for p in arch:
        q = dict(p)
        q["videos"] = [{"kind": k, "src": src, "poster": poster} for k, src, poster in video_list(p)]
        q["rubric_names"] = {k: pretty(k) for k in (p["rubrics"] or ["none"])}
        q["date_human"] = rd(p["date"])
        q["description"] = describe(p, 300)
        dump.append(q)
    Path(os.environ["CS_DUMP_ARCH"]).write_text(json.dumps({"site": SITE, "posts": dump}, ensure_ascii=False), encoding="utf-8")
    sys.exit(0)

RANDOM_JS = write_data("random.js", "(window.CS=window.CS||{}).random=" + json.dumps([p["id"] for p in arch], separators=(",", ":")) + ";")

# rubric index: all posts that carry the hashtag (not only primary)
rub_posts = OrderedDict()
for p in arch:
    keys = p["rubrics"] or ["none"]
    for k in keys:
        rub_posts.setdefault(k, []).append(p)
# include none only if needed
if "none" not in rub_posts:
    rub_posts["none"] = []

# counts (post may appear in several rubrics)
rub_count = {k: len(v) for k, v in rub_posts.items()}
# order: surrealism first among specials, then by count
special = ["сюрреализм","обзорызнаменитостей","видеокритика","халява","историческиеобзоры","историческийобзор","яндексобзор","угадайигрупообзору","steamevents"]
rest = sorted((k for k in rub_posts if k not in special and k != "none"), key=lambda k: (-rub_count[k], k))
rub_order = [k for k in special if k in rub_posts] + rest + (["none"] if "none" in rub_posts else [])

n_vk = sum(1 for p in arch if p["source"]=="vk")
n_tg = sum(1 for p in arch if p["source"]=="tg")
n_sur = rub_count.get("сюрреализм", 0)
print("arch", len(arch), "vk", n_vk, "tg", n_tg, "sur", n_sur)

# ---------------- layout ----------------

def nav_html(path, pre):
    def mark(u):
        return " class=on" if path == u else ""
    bits = []
    for u, n in (("story.html", "История и смысл"), ("hall.html", "Зал славы"), ("rubric/сюрреализм.html", "Сюрреализм")):
        bits.append(f'<a href="{pre}{u}"{mark(u)}>{n}</a>')
    links = []
    for u, n, s in GAMES_NAV:
        cls = " class=on" if path == u else ""
        links.append(f'<a href="{pre}{u}"{cls}><span class="nd-k">{esc(n)}</span><span class="nd-s">{esc(s)}</span></a>')
    gon = " class=\"nav-drop-t on\"" if (path == "games.html" or path.startswith("games/")) else " class=\"nav-drop-t\""
    bits.append(
        f'<div class="nav-drop"><a href="{pre}games.html"{gon}>Испытания</a>'
        f'<button type="button" class="nav-drop-btn" aria-label="Список испытаний" aria-expanded="false">▾</button>'
        f'<div class="nav-drop-l" role="menu">{"".join(links)}</div></div>'
    )
    for u, n in (("archive.html", "Архив"),):
        bits.append(f'<a href="{pre}{u}"{mark(u)}>{n}</a>')
    return "".join(bits)

_DIMS = {}


def img_dims(rel):
    """Intrinsic (width, height) of a local image, read from the file header (cached)."""
    if rel not in _DIMS:
        try:
            from PIL import Image
            with Image.open(OUT / rel) as im:
                _DIMS[rel] = im.size
        except Exception:
            _DIMS[rel] = None
    return _DIMS[rel]


def picture(rel, alt, pre="", sizes="(max-width:800px) 100vw, 420px", eager=False):
    """rel is 'img/vk/1_0.webp' (or .jpg). Emits a single WebP srcset: thumb 640w + full 1600w.

    width/height = intrinsic size of the full image, so the browser reserves the space
    before the file arrives (no collapse to 0 px / layout shift on slow mobile networks).
    eager=True for the first image of a page (likely LCP): no lazy-loading, high priority.
    """
    if not rel:
        return ""
    base = media_stem(rel)
    has_w = (OUT / f"{base}.webp").exists()
    has_tw = (OUT / f"{base}t.webp").exists()
    load = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    if has_w:
        ext, has_t = ".webp", has_tw
    else:  # last-resort JPEG if a WebP sibling is missing
        ext, has_t = ".jpg", (OUT / f"{base}t.jpg").exists()
    src = f"{pre}{base}t{ext}" if has_t else f"{pre}{base}{ext}"
    srcset = []
    if has_t:
        srcset.append(f"{pre}{base}t{ext} 640w")
    srcset.append(f"{pre}{base}{ext} 1600w")
    d = img_dims(f"{base}{ext}")
    wh = f' width="{d[0]}" height="{d[1]}"' if d else ""
    return (
        f'<img {load} decoding="async" class="picimg" src="{src}" '
        f'srcset="{esc(", ".join(srcset))}" sizes="{esc(sizes)}"{wh} alt="{esc(alt)}">'
    )

# which data files each page needs (everything else needs none; the random-post
# button loads data/random.js on click, the archive loads its data on demand)
DATA_FOR = {
    "hall.html": ["celebs"],
    "games/znamenitost.html": ["celebs"],
    "games/igra.html": ["game-igra"],
    "games/leto.html": ["game-year"],
    "games/pravda.html": ["game-pravda"],
    "games/mashina.html": ["game-times"],
}
DATA_FILES = {}  # key -> "data/<file>?v=<hash>", filled when the files are written

def page(path, ttl, desc, body, img="img/og.jpg", depth=0, typ="website", ld=None, extra_js=None, extra_head="", canonical=None):
    pre = "../" * depth
    nav = nav_html(path, pre)
    ldj = f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>' if ld else ""
    can = canonical if canonical is not None else f"{SITE}/{path}"
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(ttl)}</title><meta name="description" content="{esc((desc or "")[:160])}"><link rel="canonical" href="{esc(can)}">
<meta name="theme-color" content="#0a0c10">
<meta property="og:type" content="{typ}"><meta property="og:site_name" content="Критики Steam">
<meta property="og:title" content="{esc(ttl)}"><meta property="og:description" content="{esc((desc or "")[:200])}">
<meta property="og:image" content="{SITE}/{img}"><meta property="og:url" content="{SITE}/{path}">
<meta property="og:locale" content="ru_RU"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="{pre}img/favicon.png">
<link rel="apple-touch-icon" href="{pre}img/apple-touch.png">
<link rel="alternate" type="application/rss+xml" title="Критики Steam" href="{SITE}/rss.xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,700;0,9..144,900;1,9..144,400&family=Manrope:wght@400;600;800&family=JetBrains+Mono:wght@400;600&family=Oswald:ital,wght@1,600;1,700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{pre}v3.css?v={ASSET_V}">{extra_head}{ldj}</head><body>
<header class="top"><a class="brand" href="{pre}index.html"><img src="{pre}img/avatar.jpg" alt="Критики Steam"><span>Критики<em>Steam</em></span></a>
<nav id="nav">{nav}</nav>
<div class="tr"><button class="rnd" data-pre="{pre}" data-src="{pre}{RANDOM_JS}" title="Случайный пост">🎲 <span>Случайный</span></button>
<a class="tg" href="https://t.me/criticssteam" target="_blank" rel="noopener">Telegram ↗</a>
<button class="burger" aria-label="Меню" onclick="document.body.classList.toggle('menu')">☰</button></div></header>
<main>{body}</main>
<footer class="foot"><div class="fw"><div><b class="ff">Критики Steam</b>
<p>Легендарная критика с 21 июня 2020 года. ВКонтакте → Telegram.</p></div>
<div class="fl"><a href="{pre}archive.html">Архив</a>
<a href="{pre}rubrics.html">Все рубрики</a></div></div>
<p class="fine"><a href="https://nomberprojects.github.io/" rel="author noopener" target="_blank">Создатель проекта — Nomber</a></p>
<p class="fine">Обзоры принадлежат их авторам в Steam. Изображения знаменитостей использованы в пародийно-юмористическом контексте.</p></footer>
{"".join(f'<script src="{pre}__DATA_{k}__"></script>' for k in DATA_FOR.get(path, []))}<script src="{pre}v3.js?v={ASSET_V}"></script>{f'<script src="{pre}{extra_js}?v={ASSET_V}"></script>' if extra_js else ''}</body></html>'''

def media_block(p, pre="", eager=False):
    if p["imgs"]:
        vid = " vid" if p["video"] else ""
        return f'<div class="cimg{vid}">{picture(p["imgs"][0], p["t"], pre, eager=eager)}</div>'
    # designed text cover — NEVER a blank/striped box
    q = describe(p, 180) or p["t"]
    vid = " vid" if p["video"] else ""
    return f'<div class="cover{vid}"><span class="lbl">{esc(pretty(p["primary"]))}</span><p class="q">{esc(q)}</p></div>'

def card(p, pre="", eager=False):
    src = "vk" if p["source"] == "vk" else "tg"
    srcn = "ВК" if src == "vk" else "TG"
    views = f' · {p["views"]} 👁' if p["views"] else ""
    return (
        f'<a class="card" data-r="{" ".join(p["rubrics"] or ["none"])}" data-y="{p["date"][:4]}" data-s="{p["source"]}" href="{pre}post/{p["id"]}.html">'
        f'{media_block(p, pre, eager)}<div class="cb"><span class="lbl">{esc(pretty(p["primary"]))}</span>'
        f'<span class="badge-src {src}">{srcn}</span>'
        f'<h3>{esc(p["t"])}</h3><p>{esc(describe(p, 130))}</p>'
        f'<span class="mt">{rd(p["date"])}{views}</span></div></a>'
    )

# ---------------- post pages ----------------
(OUT / "post").mkdir(parents=True, exist_ok=True)
(OUT / "rubric").mkdir(parents=True, exist_ok=True)

DISPLAY_FIXES = {}  # category -> [post ids] (display-only cleanup, see cslib.clean_post_html)

# neighbors within full archive (by date)
for i, p in enumerate(arch):
    imgs = "".join(picture(u, p["t"], "../", sizes="(max-width:900px) 100vw, 860px", eager=(j == 0)) for j, u in enumerate(p["imgs"]))
    is_sur = "сюрреализм" in p["rubrics"]
    body_cls = "body surreal" if is_sur else "body"
    # full HTML — never truncated
    _st = {}
    content = clean_post_html(p["html"], p.get("imgs_remote") or (), _st) if p["html"] else esc(p["text"]).replace("\n", "<br>\n")
    for _k in _st:
        DISPLAY_FIXES.setdefault(_k, []).append(p["id"])
    extra = iframe_html(p, pre="../")
    crumb = pretty(p["primary"])
    crumb_href = f"../rubric/{p['primary']}.html"
    srcn = "ВКонтакте" if p["source"] == "vk" else "Telegram"
    orig_label = "оригинал во ВКонтакте ↗" if p["source"] == "vk" else "оригинал в Telegram ↗"
    # if we don't have a precise wall id, still link to the community
    orig_note = ""
    if p["source"] == "vk" and not p["wall_ids"]:
        orig_note = f' · №{p["num"]} в выгрузке стены'
    nav = ""
    if i > 0:
        nav += f'<a href="{arch[i-1]["id"]}.html">← {esc(arch[i-1]["t"])}</a>'
    else:
        nav += "<span></span>"
    if i < len(arch) - 1:
        nav += f'<a class="r" href="{arch[i+1]["id"]}.html">{esc(arch[i+1]["t"])} →</a>'
    tags = " ".join(
        f'<a href="../rubric/{canon_rubric(tag_key(t)) if is_rubric(t) else p["primary"]}.html">#{esc(tag_name(t))}</a>'
        if is_rubric(t) else f'<span>#{esc(tag_name(t))}</span>'
        for t in p["hashtags"]
    )
    # celebrity card button if in hall
    celeb_btn = ""
    views = f' · {nplural(p["views"], "просмотр", "просмотра", "просмотров")}' if p["views"] else ""
    reply_note = ""
    if p.get("reply_to"):
        rp = byid.get(f"tg-{p['reply_to']}")
        rlink = f'<a href="{rp["id"]}.html">публикацию от {rd(rp["date"])}</a>' if rp else f'<a href="https://t.me/criticssteam/{p["reply_to"]}" target="_blank" rel="noopener">публикацию №{p["reply_to"]}</a>'
        reply_note = f'<p class="nt reply-to">↩ Ответ на {rlink}</p>'
    if p.get("voice") and not p["text"]:
        content = f'<p>🎙 Голосовое сообщение ({esc(p["voice"])}) — <a href="{esc(p["orig"])}" target="_blank" rel="noopener">слушать в Telegram ↗</a></p>'
    html_page = f'''<article class="art" data-src="{p['source']}" data-sid="{p['id']}">
<div class="ah"><a class="crumb" href="{crumb_href}">{esc(crumb)}</a>
<span class="badge-src {p['source']}">{srcn}</span>
<h1>{esc(p["t"])}</h1>
<div class="mt">{rd(p["date"])}{views}{orig_note} · <a href="{esc(p["orig"])}" target="_blank" rel="noopener">{orig_label}</a></div></div>
{reply_note}<div class="gal">{imgs}</div>
{extra}
<div class="{body_cls}">{content}</div>
{f'<p class="tags" style="margin-top:28px">{tags}</p>' if tags else ""}
<div class="pn">{nav}</div></article>'''
    ogimg = p["imgs"][0] if p["imgs"] else "img/og.jpg"
    ld = {"@context":"https://schema.org","@type":"BlogPosting","headline":p["t"],
          "datePublished":p["date"],"url":f"{SITE}/post/{p['id']}.html",
          "publisher":{"@type":"Organization","name":"Критики Steam"},
          "sameAs": p["orig"]}
    (OUT / "post" / f"{p['id']}.html").write_text(
        page(f"post/{p['id']}.html", f"{p['t']} — Критики Steam",
             describe(p, 200) or p["t"], html_page, ogimg, 1, "article", ld),
        encoding="utf-8")

# ---------------- rubric pages ----------------
for k in rub_order:
    ps = list(reversed(rub_posts[k]))  # new first
    desc = {
        "сюрреализм": "Собственная рубрика Критиков: длинные сюрреалистические тексты. Здесь они собраны целиком, без сокращений — как были опубликованы.",
        "обзорызнаменитостей": "Реальный обзор из Steam, приписанный знаменитости. Смех рождается из диссонанса, а за ним часто прячется культурная отсылка.",
        "халява": "Раздачи игр в Steam со скидкой 100%.",
        "видеокритика": "Короткие видео-обзоры и мемы.",
        "none": "Посты без рубричного хэштега: первые дни паблика и публикации вне рубрик.",
    }.get(k, f"Все публикации с рубричным хэштегом «{pretty(k)}». Рубрика определяется только хэштегом в тексте поста.")
    lead = f'<p class="lede">{esc(desc)}</p>'
    # surrealism: emphasize completeness
    extra = ""
    if k == "сюрреализм":
        extra = f'<p class="nt">В рубрике {nplural(len(ps), "текст", "текста", "текстов")} из ВКонтакте и Telegram. На странице каждого поста — полный оригинальный текст, включая переносы строк, эмодзи и репосты.</p>'
    body = f'''<section class="pg"><div class="ph1"><span class="kick">Рубрика · {len(ps)}</span>
<h1>{esc(pretty(k))}</h1>{lead}{extra}
<p><a class="ghost sm" href="../rubrics.html">Все рубрики</a></p></div>
<div class="grid">{"".join(card(p, "../", eager=j < 2) for j, p in enumerate(ps))}</div></section>'''
    (OUT / "rubric" / f"{k}.html").write_text(
        page(f"rubric/{k}.html", f"{pretty(k)} — Критики Steam", desc, body, depth=1),
        encoding="utf-8")

# old URLs of merged rubrics (hashtag typos) -> redirect to the canonical rubric
for alias, target in RUBRIC_ALIASES.items():
    t_url = f"{target}.html"
    rbody = (
        f'<section class="pg"><div class="ph1"><span class="kick">Рубрика</span>'
        f'<h1>{esc(pretty(alias))}</h1>'
        f'<p class="lede">Этот хэштег — вариант написания рубрики «{esc(pretty(target))}». '
        f'Публикации с ним теперь собраны там.</p>'
        f'<p><a class="btn" href="{esc(t_url)}">Перейти в рубрику «{esc(pretty(target))}» →</a></p></div></section>'
    )
    (OUT / "rubric" / f"{alias}.html").write_text(
        page(f"rubric/{alias}.html", f"{pretty(alias)} → {pretty(target)} — Критики Steam",
             f"Рубрика «{pretty(alias)}» объединена с рубрикой «{pretty(target)}».", rbody, depth=1,
             extra_head=f'<meta http-equiv="refresh" content="0;url={esc(t_url)}"><meta name="robots" content="noindex">',
             canonical=f"{SITE}/rubric/{target}.html"),
        encoding="utf-8")

# rubrics index
items = []
for k in rub_order:
    items.append(f'<a href="rubric/{k}.html"><b>{rub_count[k]}</b><h3>{esc(pretty(k))}</h3></a>')
body = f'''<section class="pg"><div class="ph1"><span class="kick">{nplural(len(rub_order), "рубрика", "рубрики", "рубрик")}</span>
<h1>Рубрики</h1><p class="lede">Рубрика каждого поста задаётся только его хэштегом. Посты без рубричного хэштега собраны в «Без рубрики».</p></div>
<div class="rub-index">{"".join(items)}</div></section>'''
(OUT / "rubrics.html").write_text(page("rubrics.html", "Рубрики — Критики Steam", "Все рубрики Критиков Steam по хэштегам.", body), encoding="utf-8")

# ---------------- archive ----------------
years = sorted({p["date"][:4] for p in arch if p["date"]}, reverse=True)
# chips: top rubrics + link to all
top_chips = [k for k in rub_order if k != "none"][:14]
chips = "".join(f'<button class="chip" data-f="{k}">{esc(pretty(k))} <i>{rub_count[k]}</i></button>' for k in top_chips)
chips += f'<a class="chip" href="rubrics.html">Все рубрики →</a>'
ych = "".join(f'<button class="chip y" data-y="{y}">{y}</button>' for y in years)
vk_posts_all = [p for p in arch if p["source"] == "vk"]
vk_first = min(vk_posts_all, key=lambda p: p["date"]) if vk_posts_all else None
vk_last = max(vk_posts_all, key=lambda p: p["date"]) if vk_posts_all else None
vk_era = ""
if vk_first and vk_last:
    vk_era = (
        f'<div class="era-vk" id="vkEra" hidden>'
        f'<span class="kick">{rd(vk_first["date"])} — {rd(vk_last["date"])} · {nplural(len(vk_posts_all), "пост", "поста", "постов")}</span>'
        f'<h2>Эпоха ВКонтакте</h2>'
        f'<p class="lede">Полная стена паблика, выгруженная владельцем. Первый пост — {rd(vk_first["date"])}, «{esc(vk_first["t"])}». Последний — {rd(vk_last["date"])}.</p>'
        f'<p class="nt">Нумерация в выгрузке: №1–№{max((p.get("num") or 0) for p in vk_posts_all)} (пропусков нет).</p></div>'
    )
# Archive: the first ARCH_PAGE cards are static HTML (fast first paint, crawlable);
# the rest is reachable via "Показать ещё" (JS, data/archive.js) and via static
# pages archive-page/N.html (no-JS + search engines). Filters and search always
# work on the whole archive (data/archive.js + data/search.js, loaded on demand).
ARCH_PAGE = 48
arch_new = list(reversed(arch))
n_pages = (len(arch_new) + ARCH_PAGE - 1) // ARCH_PAGE

def img_code(rel):
    """Compact image reference for data/archive.js: (stem, flag). Mirrors picture()."""
    if not rel:
        return "", ""
    base = media_stem(rel)
    if (OUT / f"{base}.webp").exists():
        return base, ("w" if (OUT / f"{base}t.webp").exists() else "W")
    return base, ("j" if (OUT / f"{base}t.jpg").exists() else "J")

def norm_search(t):
    """Search index entry: lower-case, ё->е, URLs dropped, punctuation -> space,
    each distinct word once (order kept). The client normalises queries the
    same way and requires every query word to occur as a substring."""
    t = re.sub(r"https?://\S+", " ", t or "")
    t = t.lower().replace("ё", "е")
    words = re.sub(r"[\W_]+", " ", t).split()
    return " ".join(dict.fromkeys(words))

arch_rows, search_rows = [], []
for p in arch_new:
    stem, flag = img_code(p["imgs"][0] if p["imgs"] else "")
    arch_rows.append([
        p["id"], p["t"], describe(p, 130), p["primary"], " ".join(p["rubrics"] or ["none"]),
        (p["date"] or "")[:10], p["views"] or "", 1 if p["video"] else 0, stem, flag,
        "" if p["imgs"] else (describe(p, 180) or p["t"]),
    ])
    tags = " ".join(tag_name(t) for t in p["hashtags"])
    rubn = " ".join(pretty(k) for k in (p["rubrics"] or ["none"]))
    search_rows.append(norm_search(f'{p["t"]} \n {display_text(p["text"])} \n {tags} {rubn}'))

arch_payload = {
    "rub": {k: pretty(k) for k in rub_order},
    "alias": RUBRIC_ALIASES,
    "page": ARCH_PAGE,
    "cols": ["id", "t", "d", "primary", "rubrics", "date", "views", "video", "img", "imgf", "cover"],
    "posts": arch_rows,
}
ARCH_JS = write_data("archive.js", "window.CS_ARCHIVE=" + json.dumps(arch_payload, ensure_ascii=False, separators=(",", ":")) + ";")
SEARCH_JS = write_data("search.js", "window.CS_SEARCH=" + json.dumps(search_rows, ensure_ascii=False, separators=(",", ":")) + ";")

def pager(cur, pre):
    def href(n):
        return f"{pre}archive.html" if n == 1 else f"{pre}archive-page/{n}.html"
    bits = []
    if cur > 1:
        bits.append(f'<a class="ghost sm" rel="prev" href="{href(cur-1)}">← Новее</a>')
    nums = []
    for n in range(1, n_pages + 1):
        if n == cur:
            nums.append(f'<b aria-current="page">{n}</b>')
        else:
            nums.append(f'<a href="{href(n)}">{n}</a>')
    bits.append(f'<span class="pager-n">{"".join(nums)}</span>')
    if cur < n_pages:
        bits.append(f'<a class="ghost sm" rel="next" href="{href(cur+1)}">Старше →</a>')
    return f'<nav class="pager" aria-label="Страницы архива">{"".join(bits)}</nav>'

n_vk_all = sum(1 for p in arch if p["source"] == "vk")
n_tg_all = sum(1 for p in arch if p["source"] == "tg")
body = f'''<section class="pg"><div class="ph1"><span class="kick">{nplural(len(arch), "публикация", "публикации", "публикаций")} · ВК + Telegram</span>
<h1>Архив</h1>
<p class="lede">Полный архив: {nplural(n_vk_all, "пост", "поста", "постов")} из ВКонтакте (2020–2025) и {n_tg_all} из Telegram. Эпоху ВКонтакте можно открыть фильтром площадки ниже.</p></div>
<div class="filters" id="filters"><div class="filters-top"><input id="q" class="search" type="search" aria-label="Поиск по всему архиву" placeholder="Поиск: игра, знаменитость, слово…" autocomplete="off">
<button type="button" class="ghost sm filt-reset" id="filtReset" hidden>Сбросить</button>
<button type="button" class="ghost sm filt-toggle" id="filtToggle" aria-expanded="true">Свернуть теги</button></div>
<div class="chip-rows" id="chipRows">
<div class="chips"><button class="chip on" data-f="all">Все <i>{len(arch)}</i></button>{chips}</div>
<div class="chips src-filters">
<button class="chip s on" data-s="all">Все площадки</button>
<button class="chip s" data-s="vk">ВКонтакте <i>{n_vk_all}</i></button>
<button class="chip s" data-s="tg">Telegram <i>{n_tg_all}</i></button>
</div>
<div class="chips"><button class="chip y on" data-y="all">Все годы</button>{ych}</div>
</div>
{vk_era}
<p class="mt" id="cnt" aria-live="polite">Показано {min(ARCH_PAGE, len(arch))} из {len(arch)}</p></div>
<div class="grid" id="ag" data-arch="{ARCH_JS}" data-idx="{SEARCH_JS}" data-page="{ARCH_PAGE}">{"".join(card(p, eager=j < 2) for j, p in enumerate(arch_new[:ARCH_PAGE]))}</div>
<p class="more-wrap"><a class="btn" id="more" href="archive-page/2.html">Показать ещё</a></p>
<noscript>{pager(1, "")}</noscript></section>'''
(OUT / "archive.html").write_text(page("archive.html", "Архив публикаций — Критики Steam",
    "Полный архив Критиков Steam: ВКонтакте и Telegram, все рубрики по хэштегам.", body), encoding="utf-8")

# static, crawlable archive pages 2..N
(OUT / "archive-page").mkdir(exist_ok=True)
for n in range(2, n_pages + 1):
    chunk = arch_new[(n - 1) * ARCH_PAGE: n * ARCH_PAGE]
    pbody = f'''<section class="pg"><div class="ph1"><span class="kick">Архив · страница {n} из {n_pages}</span>
<h1>Архив</h1>
<p class="lede">Публикации с {rd(chunk[-1]["date"])} по {rd(chunk[0]["date"])}. Поиск и фильтры по всему архиву — на <a href="../archive.html">главной странице архива</a>.</p></div>
<div class="grid">{"".join(card(p, "../", eager=j < 2) for j, p in enumerate(chunk))}</div>
{pager(n, "../")}</section>'''
    (OUT / "archive-page" / f"{n}.html").write_text(
        page(f"archive-page/{n}.html", f"Архив публикаций, страница {n} — Критики Steam",
             f"Архив Критиков Steam, страница {n} из {n_pages}: публикации с {rd(chunk[-1]['date'])} по {rd(chunk[0]['date'])}.",
             pbody, depth=1),
        encoding="utf-8")

# ---------------- VK era: keep old URL, redirect into the archive filter ----------------
vk_redir_head = '<meta http-equiv="refresh" content="0;url=archive.html?src=vk">'
vk_redir_body = (
    '<section class="pg"><div class="ph1"><span class="kick">Архив</span>'
    "<h1>Эпоха ВКонтакте</h1>"
    '<p class="lede">Этот раздел теперь живёт внутри архива: откройте фильтр «ВКонтакте».</p>'
    '<p><a class="btn" href="archive.html?src=vk">Перейти к эпохе ВК →</a></p></section>'
)
(OUT / "vk.html").write_text(
    page(
        "vk.html",
        "Эпоха ВКонтакте — Критики Steam",
        "Эпоха ВКонтакте перенесена внутрь архива публикаций.",
        vk_redir_body,
        extra_head=vk_redir_head,
        canonical=f"{SITE}/archive.html?src=vk",
    ),
    encoding="utf-8",
)


cmap = {c["id"]: c for c in celebs}
hc = ""
for c in celebs:
    pid = f"tg-{c['id']}"
    p = byid.get(pid)
    if not p or not p["imgs"]:
        continue
    q = f'<blockquote>«{esc(c["quote"])}»</blockquote>' if c.get("quote") else ""
    hc += f'''<div class="hof"><a href="post/{pid}.html" class="hi">{picture(p["imgs"][0], c["celeb"]+" про "+c["game"], sizes="(max-width:800px) 100vw, 560px")}</a>
    <div class="hb"><span class="mt">{rd(p["date"])} · Telegram</span><h3>{esc(c["celeb"])}</h3>
    <p class="game">про «{esc(c["game"])}» · <i class="{"neg" if "Not" in c.get("verdict","") else "pos"}">{esc(c.get("verdict",""))}</i></p>
    {q}{f'<p class="nt">🔎 {esc(c["note"])}</p>' if c.get("note") else ""}
    <div class="ha">{f'<button class="btn sm" data-card="{c["id"]}">Карточка ⤓</button>' if c.get("quote") else ""}
    <a class="ghost sm" href="{p["orig"]}" target="_blank" rel="noopener">Telegram ↗</a></div></div></div>'''

# VK-era gallery (no invented celebrity names)
vk_celeb = [p for p in reversed(arch) if p["source"]=="vk" and "обзорызнаменитостей" in p["rubrics"] and p["imgs"]]
vk_gal = "".join(card(p) for p in vk_celeb[:24])
body = f'''<section class="pg"><div class="ph1"><span class="kick">Зал славы</span>
<h1>Обзоры знаменитостей</h1>
<p class="lede">Флагман Критиков с 21 августа 2020 года (первый пост с хэштегом #ОбзорыЗнаменитостей во ВК — №401). Во ВКонтакте рубрика насчитывает {nplural(sum(1 for p in arch if p["source"]=="vk" and "обзорызнаменитостей" in p["rubrics"]), "публикацию", "публикации", "публикаций")} с этим хэштегом, в Telegram — продолжение той же серии.</p></div>
<div class="hofs">{hc}</div>
<h2 style="margin:70px 0 10px">Из стены ВКонтакте</h2>
<p class="lede">Подписи взяты из текста постов. Имена знаменитостей на картинках мы не подписывали, если их нет в самом тексте.</p>
<div class="grid">{vk_gal}</div>
<p style="margin-top:20px"><a href="rubric/обзорызнаменитостей.html">Все {nplural(rub_count.get("обзорызнаменитостей",0), "обзор", "обзора", "обзоров")} знаменитостей →</a></p>
</section>'''
(OUT / "hall.html").write_text(page("hall.html", "Зал славы: обзоры знаменитостей — Критики Steam",
    "Обзоры знаменитостей Критиков Steam: ВКонтакте с 2020 года и Telegram.", body), encoding="utf-8")

# ---------------- games (see generate_games() later, after data helpers) ----------------

# ---------------- story ----------------
def Q(pid, txt):
    return f'<blockquote class="sq">«{esc(txt)}»<a href="post/{pid}.html">пост →</a></blockquote>'

def fig(pid, cap):
    p = byid.get(pid)
    if not p or not p["imgs"]:
        return ""
    return f'<figure class="sf"><img loading="lazy" src="{p["imgs"][0]}" alt=""><figcaption>{esc(cap)}</figcaption></figure>'

# quotes from known posts (verbatim from data)
p2184 = byid.get("vk-2184")
p2182 = byid.get("vk-2182")
p1 = byid.get("vk-1")

ch = [
("I", "21 июня 2020", "Рождение во ВКонтакте",
 f'''<p>21 июня 2020 года в 12:54 UTC в паблике «Критики Steam» вышел первый пост. В выгрузке стены он значится как №1, и в нём всего название игры — «{esc(p1["t"] if p1 else "Legion TD 2")}». В тот же день вышли ещё несколько таких же коротких постов: Tactical Monsters Rumble Arena, SpeedRunners, Orcs Must Die!, Northgard, Grim Dawn, Don't Starve Together. Хэштегов у них ещё не было.</p>
<blockquote class="sq">«Добро пожаловать в мир чистой критики от пользователей самой популярной игровой платформы в абсолютном разнообразии сюрреалистических интерпретаций и представлений в реализации превосходного развлекательно-интеллектуального контента в мироздании, по крайней мере, в исследованных просторах Вселенной».<span style="display:block;font:600 12px var(--mono);font-style:normal;margin-top:8px;text-transform:uppercase;color:var(--mut)">описание паблика ВК, снимок Web Archive 2022</span></blockquote>'''),
("II", "июнь–август 2020", "Появляются рубрики",
 f'''<p>Уже 24 июня 2020 года в стене появляется первый рубричный хэштег — #УгадайИгруПоОбзору (пост №50). 27 июня — #ИностранныйОбзор и #ЧестныйОбзор. 21 августа 2020 года (пост №401) впервые ставится хэштег #ОбзорыЗнаменитостей — тот самый формат, который станет флагом проекта. 30 июля стартует #ЯндексОбзор; в текстах этой рубрики нумерация доходит до №235 (30 декабря 2023).</p>
<p>28 ноября 2020 года (пост №773) появляется #Сюрреализм. За эпоху ВК в этой рубрике выйдет {sum(1 for p in arch if p["source"]=="vk" and "сюрреализм" in p["rubrics"])} текстов.</p>'''),
("III", "2020–2023", "Стена растёт",
 f'''<p>По годам в выгрузке: 954 поста в 2020, 881 в 2021, 166 в 2022, 141 в 2023. На снимке стены из Web Archive за 5 сентября 2022 года у паблика было 880 подписчиков, а в одном из постов уже стоял #ЯндексОбзор №232.</p>
<p>Параллельно, 17 июля 2023 года, автор запускает в Telegram канал «Фактография» — тот самый канал, в который позже переедут Критики.</p>'''),
("IV", "21 июня 2024", "Четыре года и шаг в Telegram",
 (Q("vk-2184", "Что ж, дорогие друзья, конечно же мы все помним эту дату - 21 июня, ведь ровно четыре года назад и был создан наш легендарный паблик, посвященный профессиональной критике Steam.") if p2184 else "")
 + '''<p>В том же посте (№2184) сказано прямо: «Мы намерены продолжить нашу деятельность, и более активно, на новой площадке, речь естественно идёт о Телеграме, какое-то время мы еще побудем здесь, но со временем перейдём полностью». К посту приложены ссылки на t.me/criticssteam и чат.</p>'''),
("V", "28 июня — 1 сентября 2024", "Слияние и полный переезд",
 Q("tg-353", "Предугадав ваши предположения: нет, мы не продались.")
 + '''<p>28 июня 2024 года Telegram-канал «Фактография» объединяется с Критиками Steam. 29 июня выходит первый классический пост в новом месте — Карл Урбан и Just Cause 2: Multiplayer Mod.</p>'''
 + (Q("vk-2182", "Что ж, дорогие друзья, как и было объявлено ранее, мы полносью переезжаем в телеграм, давно пора признать, что ВК как платформа морально устарела") if p2182 else "")
 + '''<p>1 сентября 2024 года во ВК выходит объявление о полном переезде (пост №2182). После этого в стене остаётся ещё один пост: 6 февраля 2025 года (№2183) — репост из другого сообщества, без собственного текста.</p>'''),
("VI", "2025–2026", "Пять лет и ренессанс",
 Q("tg-417", "Критики Steam всегда был проектом для души, и Я очень рад, что есть с кем его разделить. … пока есть Вы, будут и Критики Steam.")
 + '''<p>21 июня 2025 года проекту исполняется пять лет. В канале появляются #халява, #SteamEvents, #ВидеоКритика, авторские эссе. В октябре 2026-го объявлены «новая эпоха сюрреализма», контент «ориентировочно раз в два дня» и «ренессанс». 17–18 октября выходит анонс бота @DownGrabBot. #Сюрреализм возвращается в Telegram — уже с историями «Зомби Фермы».</p>'''
 + Q("tg-577", "Критиков Steam тоже ждёт ренессанс, мы возвращаемся.")),
]
toc = "".join(f'<a href="#ch{n}"><i>{n}</i>{esc(t)}</a>' for n, y, t, _ in ch)
chs = "".join(f'<section class="chap" id="ch{n}"><div class="cn"><span>{n}</span><em>{y}</em></div><div class="cc"><h2>{t}</h2>{b}</div></section>' for n, y, t, b in ch)
body = f'''<section class="pg story"><div class="ph1"><span class="kick">Лонгрид · 6 глав</span>
<h1>История и смысл</h1>
<p class="lede">Как паблик, начавшийся 21 июня 2020 года с поста «Legion TD 2», шесть лет оставался «проектом для души». Все даты и цитаты — из самой стены и канала, без домыслов.</p>
<nav class="toc">{toc}</nav></div>{chs}
<section class="chap fin"><div class="cn"><span>∞</span></div><div class="cc"><h2>Смысл</h2>
<p>Критики Steam смотрят на Steam как на огромную народную литературу. Тысячи людей пишут обзоры, и среди них встречаются маленькие шедевры абсурда. Проект их находит, сохраняет и дарит им лицо.</p>
<p>#Сюрреализм — культурный феномен проекта. Он неожиданно появился в ноябре 2020 года, и вдохновил его абсурд диалогов из чата игры «Зомби Ферма». Из этих разговоров выросла собственная лиминальная вселенная со своей внутренней логикой, персонажами, историческим влиянием и собственной мифологией, и всё это собрано здесь целиком.</p>
<a class="btn" href="rubric/сюрреализм.html">Читать сюрреализм</a> <a class="ghost" href="hall.html">В зал славы</a></div></section></section>'''
(OUT / "story.html").write_text(page("story.html", "История и смысл — Критики Steam",
    "История Критиков Steam с 21 июня 2020 года: ВКонтакте, рубрики, переезд в Telegram и ренессанс 2026.", body, "img/hero.jpg"), encoding="utf-8")

# ---------------- index ----------------
# hall preview from celebs with images
tops = []
for c in celebs:
    pid = f"tg-{c['id']}"
    if c.get("quote") and byid.get(pid) and byid[pid]["imgs"]:
        tops.append((c, byid[pid]))
hof3 = "".join(
    f'<a class="hcard" href="post/{p["id"]}.html"><img loading="lazy" src="{p["imgs"][0]}" alt=""><div><b>{esc(c["celeb"])}</b><span>{esc(c["game"])}</span></div></a>'
    for c, p in tops[:6]
)
latest = "".join(card(p) for p in list(reversed(arch))[:8] if p["primary"] != "none" or p["imgs"])
# if not 8, pad
if latest.count("class=\"card\"") < 8:
    latest = "".join(card(p) for p in list(reversed(arch))[:8])

n_vk = sum(1 for p in arch if p["source"]=="vk")
n_tg = sum(1 for p in arch if p["source"]=="tg")
n_sur = rub_count.get("сюрреализм", 0)
yrs = 2026 - 2020
subs = counters.get("subscribers", "390")

hero_html = ((SRC / "hero.inc.html").read_text(encoding="utf-8")
             .replace("__YRS__", str(yrs)).replace("__V__", HERO_V))
body = hero_html + f'''
<section class="pg nums">
<div><b>{yrs}</b><span>{plural(yrs, "год", "года", "лет")} проекту</span></div>
<div><b>{esc(subs)}</b><span>{plural(int(subs) if str(subs).isdigit() else 5, "подписчик", "подписчика", "подписчиков")} в Telegram</span></div>
<div><b>{n_vk}</b><span>{plural(n_vk, "пост", "поста", "постов")} из ВКонтакте</span></div>
<div><b>{n_tg}</b><span>{plural(n_tg, "пост", "поста", "постов")} из Telegram</span></div>
<div><b>{n_sur}</b><span>{plural(n_sur, "текст", "текста", "текстов")} сюрреализма</span></div>
</section>
<section class="pg feats">
<a class="feat f1" href="games.html"><span class="mono">01 / игра</span><h2>Испытания критика</h2><p>Пять игр по настоящему архиву. Сюрреализм в них не входит — его лучше читать целиком.</p></a>
<a class="feat f3" href="story.html"><span class="mono">02 / лонгрид</span><h2>История и смысл</h2><p>От поста №1 «Legion TD 2» до ренессанса 2026.</p></a>
<a class="feat f3" href="rubric/сюрреализм.html" style="background:linear-gradient(160deg,#1a2430,#12161d)"><span class="mono">03 / тексты</span><h2>Сюрреализм</h2><p>{n_sur} {plural(n_sur, "полный текст", "полных текста", "полных текстов")}, без сокращений.</p></a>
<a class="feat f4" href="archive.html"><span class="mono">04 / летопись</span><h2>Полный архив</h2><p>ВКонтакте и Telegram, рубрики только по хэштегам.</p></a>
</section>
<section class="pg"><div class="sh"><h2>Зал славы</h2><a href="hall.html">Все обзоры знаменитостей →</a></div>
<div class="hgrid">{hof3}</div></section>
<section class="pg manif"><span class="kick">Манифест</span>
<p class="big">«…откровенно смешные/ироничные обзоры на продукты массовой медиа, в основном на игры, зачастую с площадки Steam, приписанные к каким-либо личностям».</p>
<p class="lede">Рядом с ними — #Сюрреализм: собственные длинные тексты, которые мы бережём целиком. <a href="story.html">Читать историю →</a></p></section>
<section class="pg"><div class="sh"><h2>Свежее</h2><a href="archive.html">Весь архив →</a></div>
<div class="grid">{latest}</div></section>
<section class="pg join"><img src="img/avatar.jpg" alt="Критики Steam">
<h2>«Пока есть Вы, будут и&nbsp;Критики&nbsp;Steam»</h2>
<p>Небольшое, дружное, душевное сообщество. Заходите.</p>
<div class="cta"><a class="btn" href="https://t.me/criticssteam" target="_blank" rel="noopener">Telegram</a>
<a class="ghost" href="https://vk.com/criticssteam" target="_blank" rel="noopener">ВКонтакте</a></div></section>'''
ld = {"@context":"https://schema.org","@type":"Organization","name":"Критики Steam","url":SITE,
      "logo":f"{SITE}/img/avatar.jpg","foundingDate":"2020-06-21",
      "sameAs":["https://t.me/criticssteam","https://vk.com/criticssteam"]}
(OUT / "index.html").write_text(page("", "Критики Steam — легендарная критика с 2020 года",
    "Реальные абсурдные обзоры из Steam, приписанные знаменитостям. Архив ВКонтакте и Telegram, сюрреализм и испытания критика.",
    body, "img/og.jpg", ld=ld), encoding="utf-8")

# ---------------- games + data.js ----------------
import emit_games
gret = emit_games.run(dict(
    OUT=OUT, SITE=SITE, arch=arch, byid=byid, celebs=celebs,
    page=page, esc=esc, excerpt=excerpt, rd=rd,
    GAMES_NAV=GAMES_NAV, PRAVDA_FAKES=PRAVDA_FAKES,
))
# Data split (was one 2 MB data.js on every page). Each page loads only what it uses;
# see DATA_FOR above. data.js is still written for backward compatibility
# (old cached pages / external links) but no page includes it any more.
data = {
    "celebs": gret["celebs"],
    "random": [p["id"] for p in arch],
    "games": gret["games"],
}
(OUT / "data.js").write_text("window.CS=" + json.dumps(data, ensure_ascii=False) + ";", encoding="utf-8")
def _dj(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
DATA_FILES["celebs"] = write_data("celebs.js", "(window.CS=window.CS||{}).celebs=" + _dj(gret["celebs"]) + ";")
for g in ("igra", "year", "pravda", "times"):
    DATA_FILES["game-" + g] = write_data(f"game-{g}.js",
        "(function(C){(C.games=C.games||{})." + g + "=" + _dj(gret["games"][g]) + ";})(window.CS=window.CS||{});")
print("games pools", gret["counts"])

# ---------------- sitemap / robots / rss ----------------
urls = ["", "story.html", "hall.html", "games.html", "archive.html", "rubrics.html"]
urls += [u for u, _, _ in GAMES_NAV if u != "games.html"]
urls = list(dict.fromkeys(urls))
urls += [f"rubric/{k}.html" for k in rub_order]
urls += [f"archive-page/{n}.html" for n in range(2, n_pages + 1)]
urls += [f"post/{p['id']}.html" for p in arch]
(OUT / "sitemap.xml").write_text(
    '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<url><loc>{SITE}/{u}</loc></url>" for u in urls) + "</urlset>", encoding="utf-8")
(OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")
from email.utils import format_datetime
rss_items = []
for p in reversed(arch):
    if not p["date"]: continue
    if p["primary"] == "none" and not p["text"]: continue
    try:
        pub = format_datetime(datetime.fromisoformat(p["date"].replace("Z", "+00:00")))
    except Exception:
        continue
    rss_items.append(f"<item><title>{esc(p['t'])}</title><link>{SITE}/post/{p['id']}.html</link><guid>{SITE}/post/{p['id']}.html</guid><pubDate>{pub}</pubDate><description>{esc(describe(p, 300) or p['t'])}</description></item>")
    if len(rss_items) >= 40: break
(OUT / "rss.xml").write_text(
    '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Критики Steam</title>'
    f"<link>{SITE}</link><description>Легендарная критика только здесь</description><language>ru</language>"
    + "".join(rss_items) + "</channel></rss>", encoding="utf-8")

# save manifest for checks
manifest = {
    "arch": len(arch), "vk": n_vk, "tg": n_tg,
    "rub_count": rub_count,
    "display_fixes": {k: sorted(set(v)) for k, v in sorted(DISPLAY_FIXES.items())},
    "surrealism_ids": [p["id"] for p in arch if "сюрреализм" in p["rubrics"]],
    # per-post fingerprint used by tools/tests to prove nothing was lost
    "posts": [
        {"id": p["id"], "source": p["source"], "date": p["date"], "orig": p["orig"],
         "imgs": p["imgs"], "video": p["video"],
         "text_sha1": __import__("hashlib").sha1((p["text"] or "").encode("utf-8")).hexdigest()}
        for p in arch
    ],
}
(TOOLS / "build-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
print("built", len(arch), "pages; vk", n_vk, "tg", n_tg, "rubrics", len(rub_order), "surrealism", n_sur)
print("primary/all rubric counts:")
for k in rub_order:
    print(f"  {rub_count[k]:5d}  {k}")

keep_posts = {f"{p['id']}.html" for p in arch}
for f in (OUT / "post").glob("*.html"):
    if f.name not in keep_posts:
        # never delete archive pages automatically; report instead
        print("WARNING: post page not produced by this build:", f.name)
if (OUT / "free.html").exists():
    (OUT / "free.html").unlink()
    print("removed free.html")

# 404 with the same nav
notfound = """<section class="pg"><div class="ph1"><span class="kick">404</span>
<h1>Этой страницы нет в архиве</h1>
<p class="lede">Возможно, ссылка устарела или адрес написан с ошибкой. Можно вернуться на главную, открыть летопись или заглянуть в испытания.</p>
<p><a class="btn" href="index.html">На главную</a> <a class="ghost" href="archive.html">Архив</a> <a class="ghost" href="games.html">Испытания</a></p>
</div></section>"""
(OUT / "404.html").write_text(page(
    "404.html",
    "Страница не найдена — Критики Steam",
    "Этой страницы нет в архиве Критиков Steam.",
    notfound,
    extra_head='<meta name="robots" content="noindex">',
), encoding="utf-8")


# resolve data-file placeholders (pages are written before the data hashes are known)
for f in sorted(set(OUT.glob("*.html")) | set((OUT / "games").glob("*.html"))):
    if "__DATA_" not in f.read_text(encoding="utf-8"):
        continue
    h = f.read_text(encoding="utf-8")
    for k, v in DATA_FILES.items():
        h = h.replace(f"__DATA_{k}__", v)
    assert "__DATA_" not in h, f
    f.write_text(h, encoding="utf-8")
