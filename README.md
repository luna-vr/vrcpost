# VRCPost サイト本体

VRChatのワールド・イベント・お得情報を、ニュースをボードにピンで止めていく感じで表示する静的サイトです。
公開アドレスは `vrcpost.vpop.site`（GitHub Pages想定）。このフォルダをそのままリポジトリにできます。

## ビルド方法

```bash
cd site
python3 build.py
```

- Python 3 の標準ライブラリだけで動きます（追加インストール不要）
- `posts/*.md` を読んで `dist/` にサイト一式を生成します
- 確認は `dist/index.html` をブラウザで開いてください（相対リンクなのでファイルのまま開けます）

生成されるもの:

- `dist/index.html` トップ（お知らせボード、カテゴリ絞り込み、並び替え）
- `dist/category/<種類>/` カテゴリ別一覧
- `dist/tags/<タグ>/` タグ別一覧
- `dist/posts/<slug>/` 記事ページ
- `dist/search/` 検索ページ（`dist/search.json` も生成）
- `dist/feed.xml` RSS、`dist/sitemap.xml`、`dist/404.html`、`dist/robots.txt`、`dist/CNAME`

## 記事の書き方

`posts/` に Markdown ファイルを1つ置きます。ファイル名（拡張子なし）がURLになります。
例: `posts/2026-12-30-dj-event.md` → `/posts/2026-12-30-dj-event/`

先頭にフロントマター（`---` で囲んだ項目）を書き、その下に本文を書きます。

```markdown
---
title: 今夜21時からDJイベント
date: 2026-12-30
category: イベント
tags: [DJ, 音楽]
summary: 今夜21時から始まるDJイベントのお知らせです。
image: https://example.com/photo.webp
link: https://example.com/
link_label: 公式ページを見る
organizer: 主催者名
join: フレンド＋
event_start: 2026-12-30T21:00:00+09:00
event_end: 2026-12-30T23:00:00+09:00
---

本文をここに書きます。
```

### フロントマター項目

| 項目 | 必須 | 説明 |
|---|---|---|
| `title` | ○ | 記事タイトル |
| `date` | ○ | 掲載日 `YYYY-MM-DD` |
| `category` | ○ | `ワールド` / `イベント` / `お得情報` / `その他` のどれか |
| `tags` | | タグ。`[DJ, 音楽]` の形で複数付けられます |
| `summary` | | 短い紹介文（一覧カードとOGPに使われます） |
| `image` | | アイキャッチ画像URL。なければ色のグラデーション表示 |
| `link` | | 行き先リンク（ワールド・公式ページ・セール会場など） |
| `link_label` | | リンクボタンの文字（省略時は「リンクを開く」） |
| `author` | | ワールドの作者名（ワールド記事用） |
| `organizer` | | 主催者名（イベント記事用） |
| `join` | | 参加方法（イベント記事用） |
| `event_start` / `event_end` | | 開催日時（イベント記事用）`2026-12-30T21:00:00+09:00` 形式 |
| `deadline` | | 期限（お得情報記事用）同上 |
| `price` | | 価格・割引内容（お得情報記事用） |
| `slug` | | URLをファイル名と変えたいときだけ（英数字とハイフン） |

### 期限バッジ（自動表示）

読む人のブラウザ側で現在時刻と比べて、スタンプ表示が自動で切り替わります。

- イベント: 開催24時間前から「開催直前！」→ 開催中は「開催中」→ 終了後は「終了」
- お得情報: 期限3日前から「まもなく終了」→ 24時間前から「終了間際！」→ 過ぎたら「終了」

一覧では「新しい順」と「期限が近い順」で並び替えできます。

### 本文で使えるMarkdown

見出し（`##`）、段落、箇条書き（`-` / `1.`）、リンク、画像、**太字**、*斜体*、~~取り消し~~、引用（`>`）、コード（`` ` `` と ` ``` `）、区切り線（`---`）。

安全のため、生HTMLはそのまま表示されず、`javascript:` のような危険なリンクは無効になります。リンクは `https://` / `http://` / `mailto:` / 相対パスだけ使えます。

## 構成

```
site/
├── build.py          ビルドスクリプト（標準ライブラリのみ）
├── posts/            記事Markdown
├── assets/
│   ├── style.css     デザイン（VPOP公式サイト風＋お知らせボード）
│   ├── app.js        期限バッジ判定・並び替え・検索
│   ├── megaphone-v1.webp  メガホンネコチヤン
│   ├── favicon.png / apple-touch-icon.png
└── dist/             生成結果（GitHub Pagesに載せるもの）
```

## まだやっていないこと

- GitHubリポジトリ作成・Pages公開・DNS設定
- 管理画面（Cloudflare）と画像置き場（R2）。記事追加は当面Markdownファイルで行います
- 運営者表示・問い合わせ先（フッターは最小限です）
