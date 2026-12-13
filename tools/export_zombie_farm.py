#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export of the «Сюрреализм» rubric (= the «Зомби Ферма» universe).

Selection rule: a post belongs to the export if and only if it carries the
rubric hashtag #Сюрреализм (rubric key "сюрреализм"). No other criteria.

    python3 tools/export_zombie_farm.py                 # JSON only -> exports/zombie-farm/
    python3 tools/export_zombie_farm.py --with-media    # + copy media into exports/zombie-farm/media/
    python3 tools/export_zombie_farm.py --zip out.zip   # portable ZIP (JSON + media)
    python3 tools/export_zombie_farm.py --check         # verify an existing export

Nothing in the live site is moved or changed: media are copied, never moved.
See ZOMBIE_FARM_EXPORT_GUIDE.md in the repository root.
"""
import argparse, hashlib, json, mimetypes, os, shutil, subprocess, sys, tempfile, zipfile, datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
RUBRIC = "сюрреализм"
SCHEMA = "zombie-farm-export/1"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def load_arch():
    with tempfile.TemporaryDirectory() as td:
        dump = Path(td) / "arch.json"
        # read-only run of the generator: it stops right after loading the data
        # (before any page or data file is written); no .pyc files in the repo
        env = dict(os.environ, CS_DUMP_ARCH=str(dump), OUT_DIR=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, str(TOOLS / "build.py")], check=True, env=env, stdout=subprocess.DEVNULL)
        return json.loads(dump.read_text(encoding="utf-8"))


def image_entry(rel, site, remote=None):
    """rel = site path of the full image, e.g. img/vk/773_0.webp"""
    p = ROOT / rel
    stem = rel.rsplit(".", 1)[0]
    ext = "." + rel.rsplit(".", 1)[1]
    thumb = f"{stem}t{ext}"
    e = {
        "type": "image",
        "mime": mimetypes.guess_type(rel)[0] or "application/octet-stream",
        "path": f"media/{rel}",
        "site_path": rel,
        "url": f"{site}/{rel}",
        "bytes": p.stat().st_size if p.exists() else None,
        "sha256": sha256(p) if p.exists() else None,
        "exists": p.exists(),
    }
    try:
        from PIL import Image
        with Image.open(p) as im:
            e["width"], e["height"] = im.size
    except Exception:
        pass
    if (ROOT / thumb).exists():
        e["thumb"] = {"path": f"media/{thumb}", "site_path": thumb, "url": f"{site}/{thumb}",
                      "bytes": (ROOT / thumb).stat().st_size, "sha256": sha256(ROOT / thumb)}
    if remote:
        e["original_remote_url"] = remote  # CDN link from the import; may expire
    return e


def build_export(out_dir, with_media=False):
    data = load_arch()
    site = data["site"]
    posts = [p for p in data["posts"] if RUBRIC in (p.get("rubrics") or [])]
    items = []
    for p in posts:
        media = []
        remote = p.get("imgs_remote") or []
        for i, rel in enumerate(p.get("imgs") or []):
            media.append(image_entry(rel, site, remote[i] if i < len(remote) and rel.startswith(("img/vk/", "img/tg/")) else None))
        videos = []
        for v in p.get("videos") or []:
            ve = {"type": "video",
                  "provider": {"vk": "vk", "yt": "youtube", "tg": "telegram"}[v["kind"]],
                  "embed": v["src"] if v["kind"] != "tg" else f"https://t.me/{v['src']}?embed=1",
                  "poster": f"media/{v['poster']}" if v.get("poster") else None}
            if v["kind"] == "tg":
                ve["telegram_widget_post"] = v["src"]  # value for data-telegram-post
            videos.append(ve)
        if p["source"] == "vk":
            original_id = p["wall_ids"][0] if p.get("wall_ids") else None
        else:
            original_id = p.get("tg_id")
        items.append({
            "uid": p["id"],
            "source": p["source"],
            "source_name": "ВКонтакте" if p["source"] == "vk" else "Telegram",
            "original_id": original_id,
            "vk_wall_number": int(p["num"]) if p["source"] == "vk" else None,
            "original_url": p["orig"],
            "site_url": f"{site}/post/{p['id']}.html",
            "title": p["t"],
            "date": p["date"],
            "date_human": p.get("date_human"),
            "text": p["text"],
            "html": p["html"],
            "description": p.get("description"),
            "hashtags": p.get("hashtags") or [],
            "rubrics": p.get("rubrics") or [],
            "rubric_names": p.get("rubric_names") or {},
            "primary_rubric": p.get("primary"),
            "media": media,
            "videos": videos,
            "links": p.get("links") or [],
            "reposts": p.get("reposts") or [],
            "views": p.get("views") or None,
            "reply_to": p.get("reply_to"),
            "text_corrected_from_original": bool(p.get("corrected")),
        })
    items.sort(key=lambda x: (x["date"] or "", x["uid"]))
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": SCHEMA,
        "collection": "Зомби Ферма",
        "rubric": "Сюрреализм",
        "rubric_key": RUBRIC,
        "rule": "Все публикации с рубрикой #Сюрреализм. Рубрика «Сюрреализм» = вселенная «Зомби Ферма».",
        "source_site": site,
        # deterministic: re-running on the same archive gives a byte-identical file
        "archive_last_post_date": max((p["date"] or "") for p in data["posts"]),
        "count": len(items),
        "count_by_source": {s: sum(1 for x in items if x["source"] == s) for s in ("vk", "tg")},
        "posts": items,
    }
    (out_dir / "zombie-farm.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    media_files = sorted({m["site_path"] for x in items for m in x["media"]} |
                         {m["thumb"]["site_path"] for x in items for m in x["media"] if "thumb" in m} |
                         {v["poster"][len("media/"):] for x in items for v in x["videos"] if v.get("poster")})
    manifest = {
        "schema": SCHEMA,
        "count": len(items),
        "uids": [x["uid"] for x in items],
        "files": {f"media/{f}": {"bytes": (ROOT / f).stat().st_size, "sha256": sha256(ROOT / f)}
                  for f in media_files if (ROOT / f).exists()},
        "missing": [f for f in media_files if not (ROOT / f).exists()],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if with_media:
        for f in media_files:
            src = ROOT / f
            if src.exists():
                dst = out_dir / "media" / f
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)  # copy, never move
    return doc, manifest


def check(out_dir, expect_media=False):
    doc = json.loads((out_dir / "zombie-farm.json").read_text(encoding="utf-8"))
    man = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    errors = []
    uids = [x["uid"] for x in doc["posts"]]
    if len(uids) != len(set(uids)):
        errors.append("duplicate uids")
    if doc["count"] != len(uids) or man["count"] != len(uids) or man["uids"] != uids:
        errors.append("count / uid list mismatch between zombie-farm.json and manifest.json")
    for x in doc["posts"]:
        if RUBRIC not in x["rubrics"]:
            errors.append(f"{x['uid']} has no rubric {RUBRIC}")
        if not x["text"] and not x["media"]:
            errors.append(f"{x['uid']} has neither text nor media")
    # compare with the live archive: every post of the rubric must be exported
    bm = TOOLS / "build-manifest.json"
    if bm.exists():
        live = json.loads(bm.read_text(encoding="utf-8"))["surrealism_ids"]
        if sorted(live) != sorted(uids):
            errors.append(f"export differs from the site rubric: missing {sorted(set(live)-set(uids))}, extra {sorted(set(uids)-set(live))}")
    if man.get("missing"):
        errors.append(f"media missing in the site: {man['missing']}")
    if expect_media:
        for rel, meta in man["files"].items():
            f = out_dir / rel
            if not f.exists():
                errors.append(f"missing {rel}")
            elif sha256(f) != meta["sha256"]:
                errors.append(f"checksum mismatch {rel}")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "exports" / "zombie-farm"))
    ap.add_argument("--with-media", action="store_true")
    ap.add_argument("--zip", metavar="FILE")
    ap.add_argument("--check", action="store_true", help="only verify an existing export")
    a = ap.parse_args()
    out = Path(a.out)
    if a.check:
        errs = check(out, expect_media=(out / "media").exists())
        print("OK" if not errs else "\n".join(errs))
        sys.exit(1 if errs else 0)
    with_media = a.with_media or bool(a.zip)
    doc, man = build_export(out, with_media)
    errs = check(out, expect_media=with_media)
    print(f"exported {doc['count']} posts ({doc['count_by_source']}), {len(man['files'])} media files -> {out}")
    if a.zip:
        z = Path(a.zip)
        z.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in ["zombie-farm.json", "manifest.json"]:
                zf.write(out / f, f"zombie-farm/{f}")
            for rel in man["files"]:
                zf.write(out / rel, f"zombie-farm/{rel}", compress_type=zipfile.ZIP_STORED)
            guide = ROOT / "ZOMBIE_FARM_EXPORT_GUIDE.md"
            if guide.exists():
                zf.write(guide, "zombie-farm/ZOMBIE_FARM_EXPORT_GUIDE.md")
        print("zip:", z, z.stat().st_size, "bytes")
    if errs:
        print("INTEGRITY ERRORS:\n" + "\n".join(errs))
        sys.exit(1)
    print("integrity: OK")


if __name__ == "__main__":
    main()
