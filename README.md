# CMS

PHP + JSONファイルで動く、データベース不要のシンプルなCMSです。

- **閲覧ページ:** `/`（PHP。サイト設定を読み込んで表示）
- **管理画面:** `/cms/`（管理者トークン→Cookieセッションで保護）
- **API:** `/api/articles`

## 動作環境

| 項目 | 内容 |
|------|------|
| Web サーバー | nginx（リバースプロキシ） |
| アプリ | Python 3 + Flask（`app.py`） |
| 画像処理 | `imgsize.py`（アップロード画像の形式・サイズ判定。標準ライブラリだけで、画像は展開しない） |
| データ保存 | JSONファイル（下書きと公開版の2面） |

## ファイル構成

```
.
├── app.py                  # アプリ本体（公開ページ・管理画面・API）
├── imgsize.py              # 画像の形式と縦横の大きさをヘッダーから読む
├── templates/
│   ├── index.html          # 閲覧用フロントエンド（SPA）
│   └── cms.html            # 管理画面フロントエンド（SPA）
├── assets/
│   └── cms-render.js       # md/表レンダラ（閲覧・管理プレビュー共用）
├── site.json.example       # サイト固有設定のサンプル
├── tools/                  # アクセスログ集計・short_id 採番などの補助スクリプト
└── data/articles/          # サンプル記事データ
```

## 起動

```
CMS_CONFIG=/path/to/data/site.json CMS_PORT=5090 python3 app.py
```

127.0.0.1:5090 で待ち受けるので、nginx から `/`・`/cms`・`/api/`・`/assets/` を
プロキシする。systemd で常駐させる例:

```ini
[Service]
WorkingDirectory=/path/to/cms
Environment=CMS_CONFIG=/path/to/data/site.json
Environment=CMS_PORT=5090
ExecStart=/usr/bin/python3 /path/to/cms/app.py
Restart=on-failure
```

## ジャンル設定

管理画面の「⚙ ジャンル設定」で、タブの表示名・並び順・展開表示の有無を変更し、
ジャンルを追加・削除できる（記事が残っているジャンルは削除不可。キーは作成後変更不可）。
設定は `site.json` と同じディレクトリの `genres.json` に保存され、`site.json` の
`genres` より優先される。保存するとすぐ公開ページに反映される。

## サブパスへの配置（1台に複数のCMS）

`site.json` に `"base_path": "/kex"` を書き、別ポート（`CMS_PORT`）で起動すると、
`https://example.com/kex/` 配下で独立したCMSとして動く。nginx は接頭辞を残したまま転送する:

```nginx
location /kex/ {
    proxy_pass http://127.0.0.1:5091;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 30m;
}
location = /kex { return 301 /kex/; }
```

ログインCookieは名前とパスがサブパスごとに分かれるので、同じホスト上の他のCMSとは干渉しない。

## サイト固有設定（site.json）

サイト名・ジャンル・データ置き場などサイト固有の値は、リポジトリに
**含めない** 設定ファイル1つ（`site.json`）に集約します。
`site.json.example` をコピーして作成し、`data/site.json` として置いてください
（環境変数 `CMS_CONFIG` で変更可）。
`data/` 以下だけをバックアップすれば、記事本体と設定の両方が保存される。

## 認証

- 管理者トークン（`token_file` のファイル内容）を `?token=` に付けて `/cms/` へ
  アクセスすると、セッションキーを Cookie（HttpOnly / Secure）にセットして
  トークンなしの URL にリダイレクトする。以降は Cookie でアクセスできる。
- API の GET は公開。POST / DELETE は管理者のみ
  （Cookie セッション、または `X-Admin-Token` ヘッダ）。

## 下書きと公開

- 管理画面での保存・削除・並べ替えはすべて **下書き**（`drafts_dir`）に反映される。
- 管理者ログイン中の閲覧ページは下書き版、未ログインは公開版（`data_dir`）を表示。
- 管理画面の「公開」ボタンで下書きと公開版の **テキスト差分（unified diff）** を
  確認してから、公開版へ同期する。

## 記事データのJSON構造

```json
{
  "id": "news-001",
  "genre": "news",
  "title": "記事タイトル",
  "sort": 10,
  "created_at": "2025-06-01T09:00:00+09:00",
  "updated_at": "2025-06-01T09:00:00+09:00",
  "blocks": [
    { "type": "heading", "content": "見出しテキスト" },
    { "type": "text",    "content": "本文（md書式対応）", "bold_color": "#c00" },
    { "type": "table",   "markdown": "|列1|列2|\n|A|B|", "style": "plain" },
    { "type": "image",   "src": "https://example.com/image.jpg", "caption": "キャプション" }
  ]
}
```

- `sort` は表示順（昇順）。未設定の記事は作成日の新しい順で後ろに並ぶ。

### 文章ブロックの md 書式

- `**テキスト**` = 強調（表示方法は `bold_color` / `bold_bg_color` /
  `bold_ul_thick` / `bold_ul_color` で指定）
- `- ` / `* ` = 箇条書き（行頭2スペースごとにネスト）、`1. ` = 番号付き
- 空行 = 1行分の空き

### 表ブロックの md 表記法

- 行 = `|` で始まり `|` で終わる行。1行目がヘッダ（`|---|` 区切り行は無視）
- セル内の前後空白で寄せを指定: `|x|`=左 / `| x|`=右 / `| x |`=中央
- セル内容 `<` = 左のセルと結合、`^` = 上のセルと結合、`&br;` = セル内改行
- `style`: `plain` / `header-dark` / `striped` / `form` / `borderless`

## nginx 設定例

```nginx
location = /        { proxy_pass http://127.0.0.1:5090; }
location = /index.php { proxy_pass http://127.0.0.1:5090; }
location /cms       { proxy_pass http://127.0.0.1:5090; }
location /api/      { proxy_pass http://127.0.0.1:5090; client_max_body_size 30m; }
location /assets/   { proxy_pass http://127.0.0.1:5090; }
location /uploads/  { alias /path/to/uploads/; }
```

プロキシ先には `proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto $scheme;` を付ける。

## バックアップ対象

- **`data/` ディレクトリのみ**（`site.json` + `articles/` + `drafts/` が入っている）
- 管理者トークンは再発行できるので不要。セッションディレクトリも不要。
- nginx のサイト設定は環境依存なので、必要なら別途保存。

## お問い合わせフォーム

記事に「お問い合わせフォーム」ブロックを置くと、メールアドレス・本文の入力欄と送信ボタンが表示されます。

- 送信内容は `contact_log`（既定は site.json と同じフォルダの `contactlog.txt`、パーミッション 0600）に追記されます。日時・IP・User-Agent も記録します。
- `zulip_webhook_url` を設定すると、同じ内容を `{"text": ...}` の JSON で POST します（バックグラウンドで最大10回再試行）。
- 同一IPからの送信は10分に5回まで。
- メールアドレスに「@」がない送信は、画面側では alert で止めます。サーバに届いた場合は JavaScript を実行しないボットとみなし、成功を返しつつ通知はしません（ログには `[@なし・未通知]` の印付きで記録）。
- ブロックの「送信完了メッセージ」で送信後の文面を変更できます（空欄なら標準文面）。

## PDFファイル

記事に「PDFファイル」ブロックを置き、PDFをアップロード（または「選択」でアップロード済みのものを指定）すると、
公開ページにファイル名・サイズとダウンロードボタンが表示されます。誰でも閲覧・ダウンロードできます。

- PDF は画像と同じ `upload_dir` に保存されます（中身が `%PDF-` で始まるもののみ受け付け、上限は画像と同じ 25MB）。
- 「表示名」がダウンロード時のファイル名（`表示名.pdf`）になります。カード部分を押すとブラウザで開きます。
- PDF を指定すると、管理者のブラウザで1ページ目を画像化（pdf.js、`assets/pdfjs/` に同梱）して画像としてアップロードし、
  公開ページのプレビューに使います。サーバ側では PDF を開きません。画像化できない PDF は PDF アイコンを表示します。
  既存ブロックは「プレビューを作り直す」で作成できます。

## 文章ブロックのリンク

- `https://...` の URL はそのままリンクになります。
- `[表示文字](https://...)` と書くと、表示文字がリンクになります（http/https のみ）。

## ヘッダーの電話番号

`site.json` に `"header_tel": "0120-000-000"` を書くと、ヘッダーのサイト名の横に電話番号が表示されます（スマホでは押すと発信できる `tel:` リンク）。
`"header_align": "right"` でサイト名と電話番号を右寄せにできます。

## アクセスログの週ごと保存

nginx のログは数日〜数週間で消えるため、管理画面のアクセスログ（集計後の文章）を週ごとに保存できます。

- `python3 app.py --save-accesslog [日数]`（既定7日）で、直近の集計を `accesslog/YYYY-MM-DD.txt`（site.json と同じフォルダ。`accesslog_dir` で変更可）に保存します。
- cron や systemd timer で週1回実行してください。保存した分は管理画面の「アクセスログ」で選んで表示できます。
- 環境変数 `CMS_ACCESS_LOG` で nginx のログの場所を変えられます（既定 `/var/log/nginx/access.log`）。

## YouTube動画ブロック

記事に「YouTube動画」ブロックを置き、YouTube の URL（`watch?v=`、`youtu.be/`、`shorts/`、`live/`、YouTube Studio の `studio.youtube.com/video/…` など）を貼り付けると、動画が埋め込まれます。
保存されるのは動画IDだけで、埋め込みはプライバシー強化モード（youtube-nocookie.com）を使います。画面幅に合わせて 16:9 で表示されます。「動画の長さ」を入力すると、キャプションの横に「▶ 3:25」のように表示されます（YouTube の埋め込みでは再生前に長さが出ないため手入力）。

## 公開ページの表示（サーバ側で HTML を作成）

公開ページは、サーバが記事の本文入りの HTML を作って返します（`render.py`）。JavaScript を動かさない検索エンジンにも本文が届き、回線が不安定でも「読み込み中」で止まりません。

- ジャンルのタブ・記事カード・「一覧へ」などは普通のリンクです。URL の形（`?g=…&id=…`、`?g=…&link=…`、`?topic=…`）は従来どおりです。
- JavaScript を使うのはお問い合わせフォームの送信と入力チェックだけです。
- CSS は `assets/site.css`（`Cache-Control: no-cache`）。ページを開くたびに確認の通信が起きる（変更がなければ 304）ので、アクセスログでは各ページの後に `css` と表示されます。HTML だけを取得するボットには `css` が付きません。
- 記事ページの `<title>` は「記事名 | サイト名」、本文の冒頭を説明文（meta description）にします。
- `sitemap.xml`（サブパス配置なら `/sub/sitemap.xml`）に公開中のジャンルと記事の URL を出します。Google Search Console / Bing Webmaster Tools で登録してください。
- `site.json` の `public_url` を設定すると、canonical とサイトマップの URL がそのドメインになります（同じ内容が複数のドメインで見える場合に、正式な方を検索エンジンに伝えます）。
- 管理画面の編集中プレビューも `/api/render` 経由で同じ `render.py` を使います。新しいブロックの種類は `render.py` の `block_html` に追加してください。

管理画面のアクセスログでは、User-Agent でボットと名乗る訪問（`[bot]`）と、最初の3件に `css` がない訪問を淡色で表示します（`[admin]` と `contact:sent` のある行、`css` の記録を始める前の行は除く）。

外部サイトから来たアクセスは、`[www.google.com]top/0` のように Referer のドメインをページの前に表示します（訪問の途中でも）。Referer は偽装できるので、`css` を読んでいるかも合わせて見てください。
`[www.google.com?]css` のように `?` が付くのは推測です。Chrome の先読みではページだけ別の IP で記録されるため、直前の先読みと User-Agent が一致する場合に表示します。
自サイトのドメインは `public_url` で判断します。
