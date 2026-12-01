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


def is_rubric(raw):
    t = raw.lstrip("#")
    if re.search(r"@criticssteam", t, re.I):
        return True
    return tag_key(t) in KNOWN_RUBRICS


def section_text(html):
    t = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    t = re.sub(r"</(p|blockquote|div|h\d)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return htmlmod.unescape(t)
