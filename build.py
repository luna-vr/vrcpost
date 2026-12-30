#!/usr/bin/env python3
"""VRCPost 静的サイトビルドスクリプト（Python標準ライブラリのみ）。

使い方: python3 build.py
posts/*.md を読み、dist/ に静的サイトを生成する。
"""
import hashlib
import html
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
ASSETS_DIR = ROOT / "assets"
DIST = ROOT / "dist"

SITE_NAME = "VRCPost"
SITE_URL = "https://vrcpost.vpop.site"
SITE_DESC = "VRChatのワールド・イベント・お得情報を、写真と短い紹介でお知らせするボードです。"
# プレビュー公開（形が定まるまで）: VRCPOST_PREVIEW=1 で全ページ検索除外にする
PREVIEW = os.environ.get("VRCPOST_PREVIEW") == "1"
JST = timezone(timedelta(hours=9))

# カテゴリ名 -> (URLスラッグ, スタンプの色クラス)
CATEGORIES = {
    "ワールド": ("world", "blue"),
    "イベント": ("event", ""),
    "お得情報": ("sale", "orange"),
    "その他": ("other", "mint"),
}
THUMB_CLASSES = ["t1", "t2", "t3", "t4", "t5", "t6"]


# ---------------------------------------------------------------- front matter
def parse_front_matter(text, path):
    if not text.startswith("---"):
        raise SystemExit(f"{path.name}: 先頭にフロントマター（---）がありません")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise SystemExit(f"{path.name}: フロントマターが閉じていません")
    meta = {}
    current_key = None
    for raw in parts[1].splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*-\s+(.*)$", line)
        if m and current_key:
            meta.setdefault(current_key, [])
            if isinstance(meta[current_key], list):
                meta[current_key].append(unquote(m.group(1).strip()))
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
        if not m:
            raise SystemExit(f"{path.name}: フロントマターの行が読めません: {line!r}")
        key, value = m.group(1), m.group(2).strip()
        current_key = key
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            meta[key] = [unquote(v.strip()) for v in inner.split(",") if v.strip()] if inner else []
        elif value == "":
            meta[key] = []
        else:
            meta[key] = unquote(value)
    return meta, parts[2].strip("\n")


def unquote(v):
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def load_post(path):
    text = path.read_text(encoding="utf-8")
    meta, body = parse_front_matter(text, path)
    for required in ("title", "date", "category"):
        if not meta.get(required) or isinstance(meta.get(required), list):
            raise SystemExit(f"{path.name}: {required} が必要です")
    if meta["category"] not in CATEGORIES:
        raise SystemExit(
            f"{path.name}: category は {' / '.join(CATEGORIES)} のどれかにしてください"
            f"（現在: {meta['category']}）")
    try:
        date = datetime.strptime(meta["date"], "%Y-%m-%d").date()
    except ValueError:
        raise SystemExit(f"{path.name}: date は YYYY-MM-DD 形式にしてください")
    for key in ("event_start", "event_end", "deadline"):
        if meta.get(key):
            try:
                datetime.fromisoformat(meta[key])
            except ValueError:
                raise SystemExit(f"{path.name}: {key} は 2026-12-30T21:00:00+09:00 形式にしてください")
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    slug = meta.get("slug") or path.stem
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", slug):
        raise SystemExit(f"{path.name}: slug は英数字とハイフンだけにしてください（現在: {slug}）")
    post = dict(meta)
    post.update({
        "slug": slug,
        "date_obj": date,
        "tags": tags,
        "body_md": body,
        "body_html": markdown_to_html(body),
        "body_text": markdown_to_text(body),
        "summary": meta.get("summary", "") if isinstance(meta.get("summary", ""), str) else "",
    })
    return post


# ---------------------------------------------------------------- markdown
def safe_url(url, allow_mailto=False):
    """危険なURL（javascript: 等）を弾く。安全ならURL、だめならNone。"""
    u = url.strip()
    if not u or any(c in u for c in ' \t\r\n<>"\''):
        return None
    # 制御文字や空白を混ぜた javascript: 対策
    compact = re.sub(r"[\x00-\x20]", "", u).lower()
    if compact.startswith(("javascript:", "data:", "vbscript:", "file:")):
        return None
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", u)
    if m:
        scheme = m.group(1).lower()
        allowed = {"http", "https"} | ({"mailto"} if allow_mailto else set())
        return u if scheme in allowed else None
    return u  # 相対パス・フラグメント


_URL = r"((?:[^()\s]+|\([^()\s]*\))+)"  # 括弧を含むURLにも対応
INLINE_RE = re.compile(
    r"`([^`]+)`"                      # code
    r"|!\[([^\]]*)\]\(" + _URL + r"\)"   # image
    r"|\[([^\]]+)\]\(" + _URL + r"\)"    # link
)


def render_inline(text):
    out = []
    pos = 0
    for m in INLINE_RE.finditer(text):
        out.append(render_emphasis(html.escape(text[pos:m.start()])))
        if m.group(1) is not None:
            out.append(f"<code>{html.escape(m.group(1))}</code>")
        elif m.group(3) is not None:  # image
            url = safe_url(m.group(3))
            alt = html.escape(m.group(2), quote=True)
            if url:
                out.append(f'<img src="{html.escape(url, quote=True)}" alt="{alt}" loading="lazy">')
            else:
                out.append(html.escape(m.group(2)))  # 危険な画像URLは代替テキストだけ残す
        else:  # link
            url = safe_url(m.group(5), allow_mailto=True)
            label = render_emphasis(html.escape(m.group(4)))
            if url:
                rel = ' rel="noopener noreferrer"' if url.startswith(("http://", "https://")) else ""
                out.append(f'<a href="{html.escape(url, quote=True)}"{rel}>{label}</a>')
            else:
                out.append(label)
        pos = m.end()
    out.append(render_emphasis(html.escape(text[pos:])))
    return "".join(out)


def render_emphasis(escaped):
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def join_lines(lines):
    s = ""
    for line in lines:
        if not s:
            s = line
        elif re.search(r"[぀-ヿ一-鿿]$", s) and re.match(r"[぀-ヿ一-鿿]", line):
            s += line
        else:
            s += " " + line
    return s


def markdown_to_html(md):
    lines = md.splitlines()
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.strip().startswith("```"):
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(buf))}</code></pre>")
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            level = {1: 2, 2: 2, 3: 3, 4: 4}[len(m.group(1))]
            out.append(f"<h{level}>{render_inline(m.group(2).strip())}</h{level}>")
            i += 1
            continue
        if re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith(">"):
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f"<blockquote><p>{render_inline(join_lines(buf))}</p></blockquote>")
            continue
        if re.match(r"^\s*[-*]\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*]\s+", "", lines[i]))
                i += 1
            out.append("<ul>" + "".join(f"<li>{render_inline(x)}</li>" for x in items) + "</ul>")
            continue
        if re.match(r"^\s*\d+[.)]\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+[.)]\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+[.)]\s+", "", lines[i]))
                i += 1
            out.append("<ol>" + "".join(f"<li>{render_inline(x)}</li>" for x in items) + "</ol>")
            continue
        buf = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{1,4}\s|```|\s*[-*]\s+|\s*\d+[.)]\s+|\s*>|\s*(-{3,}|\*{3,})\s*$)", lines[i]):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(join_lines(buf))}</p>")
    return "\n".join(out)


def markdown_to_text(md):
    text = re.sub(r"```.*?```", " ", md, flags=re.S)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#>*`~\-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- templates
def esc(v):
    return html.escape(str(v), quote=True)


def fmt_date(d):
    return f"{d.year}/{d.month}/{d.day}"


def fmt_dt(iso):
    dt = datetime.fromisoformat(iso)
    return f"{dt.month}/{dt.day} {dt.hour}:{dt.minute:02d}"


def tag_slug(tag):
    slug = re.sub(r"[^\w\-]+", "-", tag, flags=re.UNICODE).strip("-").lower()
    return slug or "tag"


def resolve_image(post, prefix):
    """記事画像のURL。なければ None（グラデーション表示）。"""
    img = post.get("image")
    if not img or not isinstance(img, str):
        return None
    url = safe_url(img)
    if not url:
        return None
    if url.startswith(("http://", "https://")):
        return url
    return prefix + url.lstrip("/")


def og_image_url(post):
    img = post.get("image") if post else None
    if img and isinstance(img, str) and safe_url(img):
        if img.startswith(("http://", "https://")):
            return img
        return f"{SITE_URL}/{img.lstrip('/')}"
    return f"{SITE_URL}/assets/megaphone-v1.webp"


def head_html(prefix, title, desc, canonical_path, og_type="website", post=None):
    canonical = f"{SITE_URL}/{canonical_path}"
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{'<meta name="robots" content="noindex, nofollow">' if PREVIEW else ''}
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="{og_type}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{esc(og_image_url(post))}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{prefix}assets/favicon.png" type="image/png">
<link rel="apple-touch-icon" href="{prefix}assets/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="{SITE_NAME}" href="{prefix}feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo+Black&family=Zen+Kaku+Gothic+New:wght@500;700;900&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{prefix}assets/style.css">
</head>
<body>
"""


def header_html(prefix):
    home = prefix if prefix else "./"
    return f"""<header><div class="wrap header-in">
  <a class="logo" href="{home}">VRC<span>Post</span></a>
  <div class="by">by VPOP</div>
</div></header>
"""


def footer_html(prefix):
    home = prefix if prefix else "./"
    return f"""<footer><div class="wrap">
  <a href="{home}">VRCPost</a> ― VRChatのお知らせボード ／
  <a href="{prefix}search/">検索</a> ／ <a href="{prefix}feed.xml">RSS</a>
</div></footer>
<script src="{prefix}assets/app.js" defer></script>
</body>
</html>
"""


def nav_html(prefix, current=None):
    home = prefix if prefix else "./"
    items = [f'<a href="{home}"{" class=\"on\"" if current is None else ""}>すべて</a>']
    for name, (slug, _cls) in CATEGORIES.items():
        on = ' class="on"' if current == name else ""
        items.append(f'<a href="{prefix}category/{slug}/"{on}>{esc(name)}</a>')
    items.append(f'<a href="{prefix}search/">検索</a>')
    return '<nav class="cats">' + "".join(items) + "</nav>"


def badge_attrs(post):
    return (f'data-category="{esc(post["category"])}"'
            f' data-event-start="{esc(post.get("event_start", ""))}"'
            f' data-event-end="{esc(post.get("event_end", ""))}"'
            f' data-deadline="{esc(post.get("deadline", ""))}"')


def card_meta(post):
    parts = [post["category"], fmt_date(post["date_obj"])]
    if post["category"] == "イベント" and post.get("event_start"):
        parts.append(f'開催 {fmt_dt(post["event_start"])}〜')
    if post["category"] == "お得情報" and post.get("deadline"):
        parts.append(f'期限 {fmt_dt(post["deadline"])}')
    return "・".join(parts)


def card_html(post, prefix, index):
    _slug, stamp_cls = CATEGORIES[post["category"]]
    url = f"{prefix}posts/{post['slug']}/"
    img = resolve_image(post, prefix)
    if img:
        thumb = f'<a class="thumb" href="{url}"><img src="{esc(img)}" alt="" loading="lazy"></a>'
    else:
        thumb = f'<a class="thumb {THUMB_CLASSES[index % len(THUMB_CLASSES)]}" href="{url}" aria-hidden="true" tabindex="-1"></a>'
    due = post.get("event_start") or post.get("deadline") or ""
    tags = "".join(
        f'<a href="{prefix}tags/{esc(tag_slug(t))}/">{esc(t)}</a>' for t in post["tags"])
    summary = f'<p class="note-summary">{esc(post["summary"])}</p>' if post["summary"] else ""
    # 記事ごとに決まるランダムな傾きとズレ（同じ記事はどのページでも同じ角度）
    h = hashlib.sha256(post["slug"].encode()).digest()
    tilt = (0.7 + (h[0] % 14) / 10) * (1 if h[1] % 2 else -1)  # ±0.7〜2.0度
    shift_x = (h[2] % 9) - 4   # -4〜4px
    shift_y = (h[3] % 9) - 3   # -3〜5px
    style = f"--tilt:{tilt:.1f}deg;--shift-x:{shift_x}px;--shift-y:{shift_y}px"
    return f"""<article class="note" style="{style}" data-date="{post['date_obj'].isoformat()}" data-due="{esc(due)}">
<span class="pin"></span>{thumb}
<span class="stamp js-badge {stamp_cls}" {badge_attrs(post)}>{esc(post['category'])}</span>
<h3><a href="{url}">{esc(post['title'])}</a></h3>
<p class="meta">{esc(card_meta(post))}</p>{summary}
<div class="tags">{tags}</div>
</article>"""


def board_html(posts, prefix, heading, sortable=False):
    cards = "\n".join(card_html(p, prefix, i) for i, p in enumerate(posts))
    if not posts:
        cards = '<p class="search-hint">まだ記事がありません。</p>'
    sort = ""
    if sortable:
        sort = ('<div class="sort-btns" role="group" aria-label="並び替え">'
                '<button type="button" data-sort="new" class="on">新しい順</button>'
                '<button type="button" data-sort="deadline">期限が近い順</button></div>')
    grid_attr = ' data-sortable="1"' if sortable else ""
    return f"""<section class="board">
<div class="board-head"><span class="tag">NEW</span><h2>{esc(heading)}</h2>{sort}</div>
<div class="grid"{grid_attr}>
{cards}
</div>
</section>"""


def list_page(prefix, title, desc, canonical, heading, posts, current_cat=None,
              hero=False, sortable=False):
    parts = [head_html(prefix, title, desc, canonical), header_html(prefix),
             '<div class="wrap">']
    if hero:
        parts.append(f"""<section class="hero">
<div>
<span class="kicker">VRCHATのお知らせボード</span>
<h1>気になるニュース、<br><span class="hl">ボードに貼って</span><br>お知らせします<span class="pink">。</span></h1>
<p class="hero-sub">ワールド・イベント・お得情報を、写真と短い紹介で。開催直前や終了間際のものは、スタンプで目立つように貼ります。</p>
</div>
<img class="hero-img" src="{prefix}assets/megaphone-v1.webp" alt="メガホンでお知らせするネコチヤン" width="1600" height="1600">
</section>""")
    parts.append(nav_html(prefix, current_cat))
    parts.append(board_html(posts, prefix, heading, sortable=sortable))
    parts.append("</div>")
    parts.append(footer_html(prefix))
    return "\n".join(parts)


def info_rows(post):
    rows = [("種類", post["category"]), ("掲載日", fmt_date(post["date_obj"]))]
    if post["category"] == "イベント":
        if post.get("event_start"):
            end = f" 〜 {fmt_dt(post['event_end'])}" if post.get("event_end") else ""
            rows.append(("開催日時", fmt_dt(post["event_start"]) + end))
        if post.get("organizer"):
            rows.append(("主催", post["organizer"]))
        if post.get("join"):
            rows.append(("参加方法", post["join"]))
    elif post["category"] == "お得情報":
        if post.get("deadline"):
            rows.append(("期限", fmt_dt(post["deadline"]) + " まで"))
        if post.get("price"):
            rows.append(("価格・割引", post["price"]))
    elif post["category"] == "ワールド":
        if post.get("author"):
            rows.append(("作者", post["author"]))
    return rows


def article_page(post):
    prefix = "../../"
    _slug, stamp_cls = CATEGORIES[post["category"]]
    desc = post["summary"] or SITE_DESC
    parts = [head_html(prefix, f"{post['title']} | {SITE_NAME}", desc,
                       f"posts/{post['slug']}/", og_type="article", post=post),
             header_html(prefix), '<div class="wrap">', nav_html(prefix, post["category"]),
             '<main class="article">']
    parts.append(f'<div class="article-head"><span class="stamp js-badge {stamp_cls}" '
                 f'{badge_attrs(post)}>{esc(post["category"])}</span>')
    parts.append(f"<h1>{esc(post['title'])}</h1>")
    if post["summary"]:
        parts.append(f'<p class="lead">{esc(post["summary"])}</p>')
    parts.append("</div>")
    img = resolve_image(post, prefix)
    if img:
        parts.append(f'<img class="article-img" src="{esc(img)}" alt="">')
    rows = "".join(
        f'<div class="row"><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>'
        for k, v in info_rows(post))
    parts.append(f'<div class="info-box"><dl>{rows}</dl></div>')
    link = post.get("link")
    if link and isinstance(link, str) and safe_url(link, allow_mailto=True):
        label = post.get("link_label") or "リンクを開く"
        parts.append(f'<a class="link-btn" href="{esc(link)}" rel="noopener noreferrer">{esc(label)}</a>')
    parts.append(f'<div class="body">\n{post["body_html"]}\n</div>')
    if post["tags"]:
        tags = "".join(
            f'<a href="{prefix}tags/{esc(tag_slug(t))}/">{esc(t)}</a>' for t in post["tags"])
        parts.append(f'<div class="tags">{tags}</div>')
    parts.append(f'<a class="back-link" href="{prefix}">← ボードに戻る</a>')
    parts.append("</main></div>")
    parts.append(footer_html(prefix))
    return "\n".join(parts)


def search_page(posts):
    prefix = "../"
    data = [{
        "title": p["title"],
        "summary": p["summary"],
        "category": p["category"],
        "tags": p["tags"],
        "date": fmt_date(p["date_obj"]),
        "url": f"../posts/{p['slug']}/",
        "text": p["body_text"][:2000],
    } for p in posts]
    # </script> 混入対策
    data_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    parts = [head_html(prefix, f"検索 | {SITE_NAME}", "VRCPostの記事検索", "search/"),
             header_html(prefix), '<div class="wrap">', nav_html(prefix),
             '<section class="board"><div class="board-head"><span class="tag">SEARCH</span>'
             "<h2>記事を探す</h2></div>",
             '<div class="search-box"><input id="search-input" type="search" '
             'placeholder="キーワード（例：DJ 撮影 セール）" aria-label="検索キーワード"></div>',
             '<div class="grid" id="search-results"></div></section></div>',
             f'<script type="application/json" id="search-data">{data_json}</script>',
             footer_html(prefix)]
    return "\n".join(parts), data


def not_found_page():
    prefix = ""
    return "\n".join([
        head_html(prefix, f"見つかりません | {SITE_NAME}", SITE_DESC, "404.html"),
        header_html(prefix), '<div class="wrap">', nav_html(prefix),
        '<section class="board"><div class="board-head"><span class="tag">404</span>'
        "<h2>このお知らせは見つかりませんでした</h2></div>"
        '<p style="font-weight:700">ボードに戻って、ほかのお知らせを見てみてください。</p>'
        '<p style="margin-top:18px"><a class="back-link" href="./">← ボードに戻る</a></p>'
        "</section></div>",
        footer_html(prefix)])


def rss_xml(posts):
    items = []
    for p in posts:
        link = f"{SITE_URL}/posts/{p['slug']}/"
        pub = datetime(p["date_obj"].year, p["date_obj"].month, p["date_obj"].day,
                       9, 0, tzinfo=JST)
        items.append(f"""<item>
<title>{esc(p['title'])}</title>
<link>{esc(link)}</link>
<guid isPermaLink="true">{esc(link)}</guid>
<pubDate>{format_datetime(pub)}</pubDate>
<category>{esc(p['category'])}</category>
<description>{esc(p['summary'])}</description>
</item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>{SITE_NAME}</title>
<link>{SITE_URL}/</link>
<description>{esc(SITE_DESC)}</description>
<language>ja</language>
{chr(10).join(items)}
</channel></rss>
"""


def sitemap_xml(entries):
    urls = []
    for path, lastmod in entries:
        lm = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        urls.append(f"<url><loc>{esc(SITE_URL + '/' + path)}</loc>{lm}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls) + "\n</urlset>\n")


# ---------------------------------------------------------------- build
def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main():
    post_files = sorted(POSTS_DIR.glob("*.md"))
    if not post_files:
        raise SystemExit("posts/ に記事（.md）がありません")
    posts = [load_post(p) for p in post_files]
    slugs = [p["slug"] for p in posts]
    if len(set(slugs)) != len(slugs):
        raise SystemExit(f"slug が重複しています: {slugs}")
    posts.sort(key=lambda p: (p["date_obj"], p["slug"]), reverse=True)

    if DIST.exists():
        if DIST.name != "dist" or DIST.parent != ROOT:
            raise SystemExit("dist の場所が想定と違うため中止しました")
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(ASSETS_DIR, DIST / "assets")

    sitemap = [("", posts[0]["date_obj"].isoformat())]

    # トップ
    write(DIST / "index.html", list_page(
        "", f"{SITE_NAME} ― VRChatのお知らせボード", SITE_DESC, "",
        "最近のお知らせ", posts, hero=True, sortable=True))

    # カテゴリ別
    for name, (slug, _cls) in CATEGORIES.items():
        cat_posts = [p for p in posts if p["category"] == name]
        write(DIST / "category" / slug / "index.html", list_page(
            "../../", f"{name} | {SITE_NAME}", f"VRCPostの{name}の記事一覧",
            f"category/{slug}/", f"{name}のお知らせ", cat_posts,
            current_cat=name, sortable=True))
        sitemap.append((f"category/{slug}/",
                        cat_posts[0]["date_obj"].isoformat() if cat_posts else None))

    # タグ別
    tags = {}
    for p in posts:
        for t in p["tags"]:
            tags.setdefault(t, []).append(p)
    for tag, tag_posts in sorted(tags.items()):
        slug = tag_slug(tag)
        write(DIST / "tags" / slug / "index.html", list_page(
            "../../", f"#{tag} | {SITE_NAME}", f"VRCPostの「{tag}」タグの記事一覧",
            f"tags/{slug}/", f"#{tag} のお知らせ", tag_posts, sortable=True))
        sitemap.append((f"tags/{slug}/", tag_posts[0]["date_obj"].isoformat()))

    # 記事
    for p in posts:
        write(DIST / "posts" / p["slug"] / "index.html", article_page(p))
        sitemap.append((f"posts/{p['slug']}/", p["date_obj"].isoformat()))

    # 検索・404・RSS・sitemap・CNAME
    search_html, search_data = search_page(posts)
    write(DIST / "search" / "index.html", search_html)
    write(DIST / "search.json", json.dumps(search_data, ensure_ascii=False, indent=1))
    sitemap.append(("search/", None))
    write(DIST / "404.html", not_found_page())
    write(DIST / "feed.xml", rss_xml(posts))
    write(DIST / "sitemap.xml", sitemap_xml(sitemap))
    if not PREVIEW:
        write(DIST / "CNAME", "vrcpost.vpop.site\n")
    if PREVIEW:
        write(DIST / "robots.txt", "User-agent: *\nDisallow: /\n")
    else:
        write(DIST / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")

    pages = sum(1 for _ in DIST.rglob("*.html"))
    print(f"OK: 記事{len(posts)}本 / HTML{pages}ページ / タグ{len(tags)}種 → {DIST}")


if __name__ == "__main__":
    sys.exit(main())
