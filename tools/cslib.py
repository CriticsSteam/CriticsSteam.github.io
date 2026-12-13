# -*- coding: utf-8 -*-
"""Shared helpers for the Critics Steam build (hashtag parsing).

TAG_RE / tag_name / tag_key / is_rubric / section_text are copied verbatim from the
original importer (parse_vk.py) so that the build classifies posts exactly as before.
"""
import re
import html as htmlmod

KNOWN_RUBRICS = {
    "сюрреализм", "халява", "опросы", "фактография", "steamevents",
    "видеокритика", "обзорызнаменитостей", "историческийобзор",
    "историческиеобзоры", "ремейк", "мета", "мысли", "анонсы",
    "юбилей", "другое", "пополнения", "разработчики",
}

TAG_RE = re.compile(r"#([\wА-Яа-яЁё@]+)", re.UNICODE)


def tag_name(raw):
    """Strip # and @channel, return original casing of the name part."""
    t = raw.lstrip("#")
    return re.sub(r"@.*", "", t, flags=re.I)


def tag_key(raw):
    return tag_name(raw).casefold()


# Rubric names that are rubrics even WITHOUT the @criticssteam suffix. Explicit allowlist:
# only these two names, so unrelated hashtags never become rubrics.
# (vk-156, vk-229, vk-231, vk-233 use "#ИностранныйОбзор", vk-961 uses "#Интерактив".)
SUFFIXLESS_RUBRICS = {"иностранныйобзор", "интерактив"}


def is_rubric(raw):
    t = raw.lstrip("#")
    if re.search(r"@criticssteam", t, re.I):
        return True
    k = tag_key(t)
    return k in KNOWN_RUBRICS or k in SUFFIXLESS_RUBRICS


def section_text(html):
    t = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    t = re.sub(r"</(p|blockquote|div|h\d)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return htmlmod.unescape(t)


# ---------------------------------------------------------------- plural forms
def plural(n, one, few, many):
    """Russian noun form after a number: plural(1,'пост','поста','постов') -> 'пост'.

    1, 21, 101 -> one; 2-4, 22-24 -> few; 0, 5-20, 11-14, 25-30, 111 -> many.
    """
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def nplural(n, one, few, many):
    """'24 просмотра'. Non-integer counters such as '1.2K' keep the genitive plural."""
    s = str(n).strip()
    if re.fullmatch(r"\d+", s):
        return f"{s} {plural(int(s), one, few, many)}"
    return f"{s} {many}"


# ------------------------------------------------------------- rubric aliases
# Hashtag typos / spelling variants that produced separate rubrics.
# Key = tag_key() of the wrong variant, value = canonical rubric key.
# The original hashtag text inside the post is never changed.
RUBRIC_ALIASES = {
    "обзорызнамеитостей": "обзорызнаменитостей",
    "честныйобзо": "честныйобзор",
    "ягдексобзор": "яндексобзор",
    "историческийобзор": "историческиеобзоры",
}


def canon_rubric(key):
    return RUBRIC_ALIASES.get(key, key)


def canon_rubrics(keys):
    out = []
    for k in keys or []:
        c = canon_rubric(k)
        if c not in out:
            out.append(c)
    return out


# -------------------------------------------------------- clean short summary
_SEP_ONLY = re.compile(r"^[\s/|\\·•\-–—_~:;,.]*$")
_TITLE_MARK = re.compile(r"^\s*(?:»|>>|&gt;&gt;)\s*")
_TRAIL_SEP = re.compile(r"[\s/|\\·•\-–—_~]+$")
_LEAD_SEP = re.compile(r"^[\s/|\\·•]+")
_STEAM_APP = re.compile(r"store\.steampowered\.com/app/\d+/([^/?\s]+)")


def _clip(t, n):
    t = t.strip()
    return (t[:n] + "…") if len(t) > n else t


def summarize(text, n=160, kind_label=None, title=None):
    """Clean one-line description for cards, RSS and meta tags.

    Removes only technical leftovers of Telegram/VK formatting:
    hashtags, bare URLs, lines that consist solely of separators (" / "),
    the typographic title marker (» or >>) at the START of a line, and
    separators dangling at the very end. Meaningful text is kept verbatim;
    » or / inside a sentence stay.
    If only game titles remain (e.g. "» Fallout 76"), returns
    "<kind_label> Fallout 76" when a label is given.
    The original post text is never modified - this only builds a summary.
    """
    raw = text or ""
    lines = []
    pending_mark = False
    for line in raw.split("\n"):
        s = re.sub(r"#[^\s#]+", " ", line)
        s = re.sub(r"https?://\S+", " ", s)
        s = re.sub(r"[ \t\u00a0]+", " ", s).strip()
        if not s or _SEP_ONLY.match(s):
            continue
        is_title = bool(_TITLE_MARK.match(s)) or pending_mark
        pending_mark = False
        if is_title:
            s = _TITLE_MARK.sub("", s).strip()
            s = _TRAIL_SEP.sub("", s).strip()
            if not s:
                # a lone "»" line: Telegram puts the marker and the title on separate lines
                pending_mark = True
                continue
        lines.append((is_title, s))
    if not lines:
        m = _STEAM_APP.search(raw)
        if m and title:
            return _clip(f"Страница игры «{title}» в Steam", n)
        return ""
    titles = [s for t, s in lines if t]
    if titles and len(titles) == len(lines):
        body = ", ".join(titles)
        return _clip(f"{kind_label} {body}" if kind_label else body, n)
    out = ""
    prev_title = False
    for is_title, s in lines:
        if not out:
            out = s
        elif prev_title and not re.search(r"[.!?…:;,—-]$", out):
            out += " — " + s
        else:
            out += " " + s
        prev_title = is_title
    out = _TRAIL_SEP.sub("", out)
    out = _LEAD_SEP.sub("", out)
    out = re.sub(r"\s+", " ", out).strip()
    return _clip(out, n)
