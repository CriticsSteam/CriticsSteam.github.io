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


# --------------------------------------------- display cleanup of imported HTML
# Applied only when HTML pages / summaries are generated. The source JSON
# (tools/source/*.json) and the post text stored in the archive are never changed.
import html as _html

# VK wiki-markup links: [https://vk.com/...|text], [vk.com/...|text], [id123|Name], [club123|Name], ...
VK_MARKUP_RE = re.compile(
    r"\[((?:https?://|(?:m\.)?vk\.com/)[^\[\]|\s<>\"]+|(?:id|club|public|event)\d+)\|([^\[\]<>\n]{1,300})\]")
_BARE_URL_RE = re.compile(r"https?://[^\s<>\"\[\]|]+")
_TRAIL = ".,;:!?)»\"'"


def vk_markup_target(t):
    """Absolute http(s) URL for a VK markup target, or None if it is not safe to link."""
    t = _html.unescape(t)
    if re.fullmatch(r"(?:id|club|public|event)\d+", t):
        return "https://vk.com/" + t
    if re.match(r"(?:m\.)?vk\.com/", t):
        t = "https://" + t
    if not re.match(r"https?://[^\s/]+", t):
        return None
    return t


def _a(href, label_html):
    return (f'<a href="{_html.escape(href, quote=True)}" target="_blank" rel="noopener">'
            f'{label_html}</a>')


def _convert_text(seg, stats):
    """Convert VK markup and bare URLs in one text segment (outside any <a>)."""
    out, pos = [], 0
    combo = re.compile(VK_MARKUP_RE.pattern + r"|" + _BARE_URL_RE.pattern)
    for m in combo.finditer(seg):
        out.append(seg[pos:m.start()])
        if m.group(1):  # [target|label]
            href = vk_markup_target(m.group(1))
            label = _html.escape(_html.unescape(m.group(2)), quote=False)
            if href and not label.strip():
                # blank label ([id1| ]): an invisible mention; keep the whitespace, no empty link
                out.append(label)
                stats["blank_mentions"] = stats.get("blank_mentions", 0) + 1
            elif href:
                out.append(_a(href, label))
                stats["vk_links"] = stats.get("vk_links", 0) + 1
            else:
                out.append(m.group(0))
        else:  # bare URL in text
            url = m.group(0)
            tail = ""
            while url and url[-1] in _TRAIL:
                tail = url[-1] + tail
                url = url[:-1]
            if url.endswith("&amp") or len(url) < 12:
                out.append(m.group(0))
            else:
                out.append(_a(_html.unescape(url), url) + tail)
                stats["bare_urls"] = stats.get("bare_urls", 0) + 1
        pos = m.end()
    out.append(seg[pos:])
    return "".join(out)


POLL_NOTE = ('<p class="nt poll-note">📊 К публикации был прикреплён опрос ВКонтакте — '
             'в выгрузке архива сохранилась только отметка о нём.</p>')


def clean_post_html(h, gallery_remote=(), stats=None):
    """Display cleanup of one post's imported HTML (VK export or Telegram).

    Only confirmed technical leftovers are touched; the author's words stay as they are:
      * empty <a> wrappers pointing at a VK photo that is already shown in the gallery
        (the export's photo attachment link) are removed;
      * other empty links (only whitespace inside) are unwrapped, the whitespace stays;
      * the VK export marker <s>poll</s> becomes a short site note;
      * VK wiki-markup links [url|text], [id1|Name], [club1|Name] become real links;
      * bare http(s) URLs in the text become links (the visible text is the URL itself).
    """
    stats = {} if stats is None else stats
    if not h:
        return h
    remote = {_html.unescape(u) for u in gallery_remote}

    def empty_a(m):
        href = re.search(r'href="([^"]*)"', m.group(1))
        href = _html.unescape(href.group(1)) if href else ""
        if href in remote:
            stats["dup_photo_links"] = stats.get("dup_photo_links", 0) + 1
            return ""
        stats["empty_links"] = stats.get("empty_links", 0) + 1
        return m.group(2)

    h = re.sub(r"<a\b([^>]*)>(\s*)</a>", empty_a, h)
    n = len(re.findall(r"<s>poll</s>", h))
    if n:
        stats["poll_markers"] = stats.get("poll_markers", 0) + n
        h = h.replace("<s>poll</s>", POLL_NOTE)
    # text segments outside tags and outside <a>…</a>
    parts = re.split(r"(<[^>]+>)", h)
    depth = 0
    for i, part in enumerate(parts):
        if part.startswith("<"):
            if re.match(r"<a\b", part, re.I):
                depth += 1
            elif re.match(r"</a\s*>", part, re.I):
                depth = max(0, depth - 1)
            continue
        if depth == 0 and part:
            parts[i] = _convert_text(part, stats)
    return "".join(parts)


def display_text(text):
    """Plain text for summaries / search: VK markup [x|label] -> label, final 'poll' marker dropped."""
    t = VK_MARKUP_RE.sub(lambda m: m.group(2), text or "")
    t = re.sub(r"\n\s*poll\s*$", "\n", t)
    return t
