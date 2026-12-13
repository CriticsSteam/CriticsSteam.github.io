#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit of merged hashtag rubrics (read-only).

    python3 tools/audit_rubrics.py          # table + variant candidates, exit 1 on any mismatch

Counts are computed from the ORIGINAL data (tools/source/vk_full.json, tg.json with
tg_corrections.json applied) by reading the raw hashtags in the post texts, and then
compared with what the generated site really contains: rubric pages, rubric index,
archive filter chips, data/archive.js, data/search.js, build-manifest.json and the
old (typo) URLs.  Nothing is written.
"""
import collections, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from cslib import TAG_RE, tag_key, is_rubric, RUBRIC_ALIASES  # noqa: E402

SRC = ROOT / "tools" / "source"


def load_source_posts():
    """[(id, text)] of every original post (VK + TG, Telegram corrections applied)."""
    vk = json.loads((SRC / "vk_full.json").read_text(encoding="utf-8"))["posts"]
    tg = json.loads((SRC / "tg.json").read_text(encoding="utf-8"))["posts"]
    corr = {int(k): v for k, v in json.loads((SRC / "tg_corrections.json").read_text(encoding="utf-8"))["posts"].items()}
    out = [(p["id"], p["text"] or "") for p in vk]
    out += [(f"tg-{p['id']}", (corr[p["id"]]["text"] if p["id"] in corr else p.get("text")) or "") for p in tg]
    return out


def rubric_keys(text):
    """Rubric keys of one post, straight from its raw hashtags (alias NOT applied)."""
    keys = []
    for name in TAG_RE.findall(text):
        t = "#" + name
        if is_rubric(t) and tag_key(t) not in keys:
            keys.append(tag_key(t))
    return keys


def pair_table(posts=None):
    """{alias: dict(target, good, bad, both, unique, bad_ids, both_ids)} from the original data."""
    posts = posts or load_source_posts()
    keys = {pid: set(rubric_keys(tx)) for pid, tx in posts}
    out = {}
    for alias, target in RUBRIC_ALIASES.items():
        good = {i for i, k in keys.items() if target in k}
        bad = {i for i, k in keys.items() if alias in k}
        out[alias] = dict(target=target, good=len(good), bad=len(bad), both=len(good & bad),
                          unique=len(good | bad), bad_ids=sorted(bad), both_ids=sorted(good & bad),
                          unique_ids=good | bad)
    return out


def _js(path):
    s = path.read_text(encoding="utf-8")
    return json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))


def site_state():
    """What the built site really says, per rubric key."""
    man = json.loads((ROOT / "tools" / "build-manifest.json").read_text(encoding="utf-8"))
    A = _js(ROOT / "data" / "archive.js")
    S = _js(ROOT / "data" / "search.js")
    rub_index = {k: int(n) for k, n in re.findall(r'href="rubric/([^"]+)\.html"><b>(\d+)</b>',
                                                 (ROOT / "rubrics.html").read_text(encoding="utf-8"))}
    chips = {k: int(n) for k, n in re.findall(r'data-f="([^"]+)">[^<]*<i>(\d+)</i>',
                                              (ROOT / "archive.html").read_text(encoding="utf-8"))}
    pages = {}
    for k in rub_index:
        h = (ROOT / "rubric" / f"{k}.html").read_text(encoding="utf-8")
        pages[k] = re.findall(r'class="card"[^>]*href="\.\./post/([^"]+)\.html"', h)
    return dict(man=man, A=A, S=S, rub_index=rub_index, chips=chips, pages=pages)


def problems():
    """List of human-readable inconsistencies (empty = everything agrees)."""
    st = site_state()
    A, S, man = st["A"], st["S"], st["man"]
    errs = []
    posts = A["posts"]
    by_rub = collections.defaultdict(list)
    for r in posts:
        for k in (r[4] or "none").split():
            by_rub[k].append(r[0])
    pairs = pair_table()
    # 1. alias keys must not survive as rubrics anywhere
    for alias in RUBRIC_ALIASES:
        for where, has in (("rubrics index", alias in st["rub_index"]), ("manifest", alias in man["rub_count"]),
                           ("archive chips", alias in st["chips"]), ("archive.js rubrics", alias in by_rub)):
            if has:
                errs.append(f"alias {alias} still present in {where}")
    # 2. every rubric: index == page cards == archive.js == manifest == chip, same id sets, no duplicates
    for k, n in st["rub_index"].items():
        ids = st["pages"][k]
        if not (len(ids) == len(set(ids)) == n == man["rub_count"].get(k) == len(by_rub[k])) or set(ids) != set(by_rub[k]):
            errs.append(f"{k}: index={n} page={len(ids)} uniq={len(set(ids))} archive={len(by_rub[k])} manifest={man['rub_count'].get(k)}")
        if k in st["chips"] and st["chips"][k] != n:
            errs.append(f"{k}: chip={st['chips'][k]} index={n}")
    # 3. merged pairs: exact union from the original data, every id present everywhere
    sidx = {r[0]: S[i] for i, r in enumerate(posts)}
    for alias, d in pairs.items():
        t = d["target"]
        if set(st["pages"][t]) != d["unique_ids"]:
            errs.append(f"{t}: page ids differ from source union: missing={sorted(d['unique_ids'] - set(st['pages'][t]))} extra={sorted(set(st['pages'][t]) - d['unique_ids'])}")
        for pid in d["bad_ids"]:
            r = next(x for x in posts if x[0] == pid)
            if t not in r[4].split() or alias in r[4].split():
                errs.append(f"{pid}: archive.js rubrics '{r[4]}' should contain {t} and not {alias}")
            pretty = A["rub"][t].lower().replace("ё", "е")
            if pretty not in sidx[pid]:
                errs.append(f"{pid}: search index lacks rubric name '{pretty}'")
            ph = (ROOT / "post" / f"{pid}.html").read_text(encoding="utf-8")
            if f'rubric/{t}.html">#' not in ph:
                errs.append(f"{pid}: post page has no link to rubric/{t}.html")
    # 4. every post's rubric set in archive.js == original hashtags (+aliases)
    src = dict(load_source_posts())
    from cslib import canon_rubrics
    for r in posts:
        want = canon_rubrics(rubric_keys(src[r[0]])) or ["none"]
        if sorted(r[4].split()) != sorted(want):
            errs.append(f"{r[0]}: archive rubrics {r[4]} != source hashtags {want}")
    return errs


def variant_candidates():
    """Likely typos / spelling variants that are NOT merged (report only, never auto-merged)."""
    posts = load_source_posts()
    rub = collections.Counter()
    raw = collections.defaultdict(collections.Counter)
    allk = collections.Counter()
    nonrub = collections.defaultdict(list)
    for pid, tx in posts:
        rk = set(rubric_keys(tx))
        for k in rk:
            rub[k] += 1
        for name in set(TAG_RE.findall(tx)):
            t = "#" + name
            k = tag_key(t)
            allk[k] += 1
            raw[k][name] += 1
            if k not in rk:
                nonrub[k].append(pid)

    def lev(a, b):
        d = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            p, d[0] = d[:], i
            for j, y in enumerate(b, 1):
                d[j] = min(p[j] + 1, d[j - 1] + 1, p[j - 1] + (x != y))
        return d[-1]

    close = [(a, b, lev(a, b)) for i, a in enumerate(rub) for b in list(rub)[i + 1:] if lev(a, b) <= 2]
    no_at = {k: ids for k, ids in nonrub.items() if k in rub}   # right spelling, but no @criticssteam suffix
    return dict(close_rubric_pairs=close, spelled_right_but_not_a_rubric=no_at,
                case_variants={k: dict(c) for k, c in raw.items() if k in rub and len(c) > 1})


def main():
    pairs = pair_table()
    st = site_state()
    print("Рубрика | Правильных | С опечаткой | Пересечений | Уникальных | На сайте (index)")
    for alias, d in pairs.items():
        print(f"{d['target']} <- {alias} | {d['good']} | {d['bad']} | {d['both']} | {d['unique']} | {st['rub_index'][d['target']]} | typo ids: {d['bad_ids']}")
    vc = variant_candidates()
    print("close rubric pairs:", vc["close_rubric_pairs"])
    print("right spelling, no @criticssteam (not counted as rubric):", vc["spelled_right_but_not_a_rubric"])
    errs = problems()
    print("PROBLEMS:" if errs else "OK: all sections agree with the original hashtags")
    for e in errs:
        print(" -", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
