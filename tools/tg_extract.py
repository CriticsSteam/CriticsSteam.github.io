# -*- coding: utf-8 -*-
"""Correct extraction of one Telegram channel message from t.me HTML.

Why this exists
---------------
The original importer (scrape.py / tg_enrich.py, not in this repo) used
``m.select_one('.tgme_widget_message_text')``. When a post is a *reply* to an
older post, Telegram renders the quoted older post FIRST, also with the class
``tgme_widget_message_text`` (plus ``js-message_reply_text``). The importer
therefore stored the quoted text instead of the real one (tg-545 got the
five-year anniversary text instead of the six-year one).

Rules used here (use them for every future archive update):
* main text  = ``.tgme_widget_message_text.js-message_text`` that is NOT inside
  ``.tgme_widget_message_reply`` (the reply preview) and NOT inside
  ``.tgme_widget_message_link_preview`` (link preview card);
* reply      = ``a.tgme_widget_message_reply`` -> only the id of the replied
  post is kept (``reply_to``); its text is never copied into the post;
* forwarded  = ``.tgme_widget_message_forwarded_from`` -> name/url metadata;
* link preview title/description are metadata, never the post text;
* voice / audio / document are flagged so a caption-less post is not lost.

Works both for ``https://t.me/s/<channel>`` feed pages and for
``https://t.me/<channel>/<id>?embed=1&mode=tme`` single-post pages.
"""
import re
from bs4 import BeautifulSoup


def _inside(el, cls):
    p = el.parent
    while p is not None and getattr(p, "name", None):
        if cls in (p.get("class") or []):
            return True
        p = p.parent
    return False


def main_text_el(msg):
    for el in msg.select(".tgme_widget_message_text"):
        classes = el.get("class") or []
        if "js-message_reply_text" in classes:
            continue
        if _inside(el, "tgme_widget_message_reply") or _inside(el, "tgme_widget_message_link_preview"):
            continue
        return el
    return None


def extract_message(msg):
    """msg: BeautifulSoup element ``.tgme_widget_message`` (or the whole embed page)."""
    out = {"text": "", "html": "", "reply_to": None, "forwarded_from": None,
           "link_preview": None, "voice": None, "audio_title": None}
    t = main_text_el(msg)
    if t is not None:
        out["text"] = t.get_text("\n")
        out["html"] = t.decode_contents()
    rep = msg.select_one("a.tgme_widget_message_reply")
    if rep is not None:
        m = re.search(r"/(\d+)(?:\?|$)", rep.get("href") or "")
        out["reply_to"] = int(m.group(1)) if m else (rep.get("href") or True)
    fwd = msg.select_one(".tgme_widget_message_forwarded_from")
    if fwd is not None:
        a = fwd.select_one("a")
        out["forwarded_from"] = {"name": fwd.get_text(" ", strip=True), "url": a.get("href") if a else None}
    lp = msg.select_one(".tgme_widget_message_link_preview")
    if lp is not None:
        ttl = lp.select_one(".link_preview_title")
        dsc = lp.select_one(".link_preview_description")
        out["link_preview"] = {"url": lp.get("href"),
                               "title": ttl.get_text(" ", strip=True) if ttl else None,
                               "description": dsc.get_text("\n") if dsc else None}
    v = msg.select_one(".tgme_widget_message_voice_duration")
    if v is not None:
        out["voice"] = v.get_text(strip=True)
    d = msg.select_one(".tgme_widget_message_document_title")
    if d is not None:
        out["audio_title"] = d.get_text(" ", strip=True)
    return out


def extract_from_html(page_html):
    s = BeautifulSoup(page_html, "html.parser")
    msg = s.select_one(".tgme_widget_message") or s
    return extract_message(msg)
