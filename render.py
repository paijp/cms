"""記事ブロックの HTML 化（公開ページと管理画面プレビューで共用）

以前はブラウザ側の assets/cms-render.js で組み立てていたものを、サーバで行う。
JavaScript を動かさない検索エンジンにも本文が届くようにするため。
表示の決まりはこのファイル 1 か所にまとめ、管理画面のプレビューも /api/render 経由でここを使う。
"""
import re
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo


def esc(s):
    return (str(s if s is not None else '').replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def fmt_date(iso, tz='Asia/Tokyo'):
    if not iso:
        return ''
    try:
        d = datetime.fromisoformat(str(iso))
        if d.tzinfo is not None:
            d = d.astimezone(ZoneInfo(tz))
        return d.strftime('%Y/%m/%d')
    except (ValueError, KeyError):
        return ''


# ---------------------------------------------------------------- 文章（簡易 Markdown）

def bold_style_of(b):
    parts = []
    if b.get('bold_color'):
        parts.append('color:' + b['bold_color'])
    if b.get('bold_bg_color'):
        parts.append('background:' + b['bold_bg_color'])
    t = b.get('bold_ul_thick')
    if t and t != '0':
        parts += ['text-decoration:underline', 'text-decoration-thickness:' + t]
        if b.get('bold_ul_color'):
            parts.append('text-decoration-color:' + b['bold_ul_color'])
    return ';'.join(parts)


_BOLD_RE = re.compile(r'\*\*([^*\n]+?)\*\*')
_MDLINK_RE = re.compile(r'\[([^\]\n]+)\]\((https?://[^\s<>"\'()]+)\)')
_URL_RE = re.compile(r'https?://[^\s<>"\'()（）、。\x00]+')
_TRAIL_RE = re.compile(r'[.,!?;:)]+$')


def md_inline(t, bs=''):
    t = esc(t)
    sa = f' style="{esc(bs)}"' if bs else ''
    t = _BOLD_RE.sub(lambda m: f'<strong{sa}>{m.group(1)}</strong>', t)
    # [表示文字](URL) 形式のリンク。裸URLの自動リンクと二重にならないよう一旦退避する
    links = []

    def keep(m):
        links.append(f'<a href="{m.group(2)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>')
        return f'\x00{len(links) - 1}\x00'
    t = _MDLINK_RE.sub(keep, t)

    # http/https の裸URLを自動リンク化。行末の句読点や閉じ括弧は含めない
    def bare(m):
        u = m.group(0)
        tr = _TRAIL_RE.search(u)
        url, rest = (u[:tr.start()], tr.group(0)) if tr else (u, '')
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{url}</a>{rest}'
    t = _URL_RE.sub(bare, t)
    return re.sub(r'\x00(\d+)\x00', lambda m: links[int(m.group(1))], t)


_UL_RE = re.compile(r'^(\s*)([-*])\s+(.*)$')
_OL_RE = re.compile(r'^(\s*)(\d+)\.\s+(.*)$')


def md_text(text, bs=''):
    out, stack = [], []

    def close_to(d):
        while len(stack) > d:
            out.append('</' + stack.pop() + '>')
    for raw in str(text or '').split('\n'):
        m = _UL_RE.match(raw) or _OL_RE.match(raw)
        if m:
            depth = len(m.group(1)) // 2 + 1
            typ = 'ul' if _UL_RE.match(raw) else 'ol'
            if len(stack) >= depth:
                close_to(depth)
                if stack and stack[-1] != typ:
                    close_to(depth - 1)
            while len(stack) < depth:
                stack.append(typ)
                out.append(f'<{typ} style="margin:0 0 0 1.4em;padding:0">')
            out.append('<li>' + md_inline(m.group(3), bs) + '</li>')
        elif raw.strip() == '':
            close_to(0)
            out.append('<br>')
        else:
            close_to(0)
            out.append('<div>' + md_inline(raw, bs) + '</div>')
    close_to(0)
    return ''.join(out)


def plain_text(text, limit=120):
    """検索結果の説明文などに使う、記号を落とした本文"""
    t = _MDLINK_RE.sub(r'\1', str(text or ''))
    t = re.sub(r'\*\*|^\s*(?:[-*]|\d+\.)\s+', '', t, flags=re.M)
    t = re.sub(r'\s+', ' ', t).strip()
    return t[:limit] + '…' if len(t) > limit else t


# ---------------------------------------------------------------- 表（pdf-cms互換のmd表記法）
# 行 = 「|」で始まり「|」で終わる行。1行目がヘッダ、2行目の |---|---| は無視。
# セル内の前後空白で寄せを指定: |txt|=左 | txt|=右 | txt |=中央
# セル内容 '<' は左のセルと結合、'^' は上のセルと結合。'&br;' は改行

TABLE_STYLES = {
    'plain':       {'thBg': '#f0f0f0', 'thColor': '#000', 'border': '1px solid #888', 'stripe': None,      'firstLabel': False},
    'header-dark': {'thBg': '#333',    'thColor': '#fff', 'border': '1px solid #888', 'stripe': None,      'firstLabel': False},
    'striped':     {'thBg': '#333',    'thColor': '#fff', 'border': '1px solid #888', 'stripe': '#f7f7f7', 'firstLabel': False},
    'form':        {'thBg': '#f0f0f0', 'thColor': '#000', 'border': '1px solid #555', 'stripe': None,      'firstLabel': True},
    'borderless':  {'thBg': None,      'thColor': None,   'border': 'none',           'stripe': None,      'firstLabel': False},
}


def _parse_md_table(md):
    lines = [l.strip() for l in str(md or '').split('\n')]
    lines = [l for l in lines if len(l) >= 2 and l.startswith('|') and l.endswith('|')]
    if not lines:
        return None

    def align(inner):
        lead, trail = bool(re.match(r'^[ \t]', inner)), bool(re.search(r'[ \t]$', inner))
        return 'center' if lead and trail else 'right' if lead else 'left'

    def parse_row(l):
        return [(c.strip(), align(c)) for c in l[1:-1].split('|')]
    head = parse_row(lines[0])
    start = 2 if len(lines) > 1 and re.match(r'^\|(\s*:?-{2,}:?\s*\|)+$', lines[1]) else 1
    rows = [parse_row(l) for l in lines[start:]]
    return ([x[0] for x in head], [x[1] for x in head],
            [[x[0] for x in r] for r in rows], [[x[1] for x in r] for r in rows])


def _span_grid(rows, ncols):
    grid = [[r[i] if i < len(r) else '' for i in range(ncols)] for r in rows]
    owner = [[r * ncols + c for c in range(ncols)] for r in range(len(rows))]
    for r in range(len(rows)):
        for c in range(ncols):
            t = grid[r][c].strip()
            if t == '<' and c > 0:
                owner[r][c] = owner[r][c - 1]
            elif t == '^' and r > 0:
                owner[r][c] = owner[r - 1][c]
    return grid, owner


def _cell_span(owner, r, c, nrows, ncols):
    self_ = r * ncols + c
    cs = 1
    while c + cs < ncols and owner[r][c + cs] == self_:
        cs += 1
    rs = 1
    while r + rs < nrows and owner[r + rs][c] == self_:
        rs += 1
    return rs, cs


def table_html(md, style='plain'):
    parsed = _parse_md_table(md)
    if not parsed:
        return '<div style="color:#999;font-style:italic;">[空の表]</div>'
    header, aligns, rows, row_aligns = parsed
    ncols = max([len(header)] + [len(r) for r in rows] + [1])
    st = TABLE_STYLES.get(style) or TABLE_STYLES['plain']
    cell_css = f"border:{st['border']};padding:5px 8px;vertical-align:middle;"

    def cell(tag, text, al, rs, cs, extra=''):
        attrs = (f' rowspan="{rs}"' if rs > 1 else '') + (f' colspan="{cs}"' if cs > 1 else '')
        body = esc(text).replace('&amp;br;', '<br>')
        return f'<{tag}{attrs} style="{cell_css}text-align:{al};{extra}">{body}</{tag}>'
    out = ['<table style="width:100%;border-collapse:collapse;">']
    if style != 'form':
        hg, ho = _span_grid([header], ncols)
        out.append('<thead><tr>')
        th_extra = f"background:{st['thBg'] or 'transparent'};color:{st['thColor'] or 'inherit'};font-weight:bold;"
        for c in range(ncols):
            if ho[0][c] != c:
                continue
            rs, cs = _cell_span(ho, 0, c, 1, ncols)
            out.append(cell('th', hg[0][c], 'center', rs, cs, th_extra))
        out.append('</tr></thead>')
    else:
        rows, row_aligns = [header] + rows, [aligns] + row_aligns
    grid, owner = _span_grid(rows, ncols)
    out.append('<tbody>')
    for r in range(len(rows)):
        out.append('<tr>')
        for c in range(ncols):
            if owner[r][c] != r * ncols + c:
                continue
            rs, cs = _cell_span(owner, r, c, len(rows), ncols)
            al = (row_aligns[r][c] if r < len(row_aligns) and c < len(row_aligns[r]) else '') \
                or (aligns[c] if c < len(aligns) else '') or 'left'
            extra = ''
            if st['stripe'] and r % 2 == 1:
                extra += f"background:{st['stripe']};"
            if st['firstLabel'] and c % 2 == 0:
                extra = 'background:#f0f0f0;font-weight:bold;white-space:nowrap;'
            out.append(cell('td', grid[r][c], al, rs, cs, extra))
        out.append('</tr>')
    out.append('</tbody></table>')
    return ''.join(out)


# ---------------------------------------------------------------- ブロック

YOUTUBE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
CONTACT_THANKS_DEFAULT = ('**メッセージが送信されました。**\n\n'
                          '入力いただいたメールアドレス宛に、追ってご連絡を差し上げますので、お待ちください。\n'
                          'メールアドレスが間違っているなど、内容によってはご連絡できない場合があります。')


def youtube_html(vid, caption='', duration=''):
    if not YOUTUBE_ID_RE.match(vid or ''):
        return ''
    # 動画の長さは YouTube の埋め込みでは再生前に出ないので、手入力された値をキャプション行に添える
    dur = f'<span class="yt-duration">▶ {esc(duration)}</span>' if duration else ''
    html = (f'<div class="yt-frame"><iframe src="https://www.youtube-nocookie.com/embed/{vid}" '
            f'title="{esc(caption or "YouTube動画")}" loading="lazy" frameborder="0" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
            'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>')
    if caption or dur:
        html += f'<div class="yt-caption">{esc(caption)}{dur}</div>'
    return html


def _size_label(n):
    if not n:
        return ''
    return f'{n / 1048576:.1f}MB' if n >= 1048576 else f'{max(1, round(n / 1024))}KB'


def contact_form_html(block, n=0):
    """お問い合わせフォーム。送信・入力チェックは公開ページの JavaScript が担当する。
    送信後の文面はサーバで HTML にして template に入れておき、成功時に差し替える"""
    thanks = md_text(block.get('thanks') or CONTACT_THANKS_DEFAULT)
    return (f'<form class="contact-form" novalidate>'
            f'<label for="cfFrom{n}">お客様のメールアドレス</label>'
            f'<input type="email" id="cfFrom{n}" name="from" maxlength="200" autocomplete="email">'
            '<div class="cf-msg" data-for="from"></div>'
            f'<label for="cfBody{n}">本文</label>'
            f'<textarea id="cfBody{n}" name="body" rows="8" maxlength="5000"></textarea>'
            '<div class="cf-msg" data-for="body"></div>'
            '<div class="cf-error"></div>'
            '<button type="submit" class="cf-submit">送信</button>'
            '<noscript><div class="cf-error">送信には JavaScript を有効にしてください。</div></noscript>'
            f'</form><template class="cf-thanks-tpl"><div class="cf-thanks md-body">{thanks}</div></template>')


def block_html(b, n=0):
    """1 ブロック分の HTML。表示しないブロック（クロスリンク・固定リンクなど）は ''"""
    t = b.get('type')
    if t == 'heading':
        return f'<div class="block block-heading"><h2>{esc(b.get("content"))}</h2></div>'
    if t == 'text':
        return f'<div class="block block-text"><div class="md-body">{md_text(b.get("content"), bold_style_of(b))}</div></div>'
    if t == 'table':
        return f'<div class="block block-table">{table_html(b.get("markdown"), b.get("style") or "plain")}</div>'
    if t == 'image':
        phone = b.get('decoration') == 'phone-frame'
        cls = 'block block-image' + (' phone-frame' if phone else '')
        if not b.get('src'):
            return (f'<div class="{cls}"><div style="background:#eee;padding:2rem;text-align:center;'
                    'color:#aaa;border-radius:6px;">画像なし</div></div>')
        img = f'<img src="{esc(b["src"])}" alt="{esc(b.get("caption"))}" loading="lazy">'
        if phone:
            img = ('<div class="phone"><div class="phone-statusbar"><div class="dynamic-island"></div></div>'
                   f'<div class="phone-screen">{img}</div><div class="phone-indicator"><span></span></div></div>')
        cap = f'<div class="img-caption">{esc(b["caption"])}</div>' if b.get('caption') else ''
        return f'<div class="{cls}">{img}{cap}</div>'
    if t == 'youtube':
        h = youtube_html(b.get('video_id'), b.get('caption'), b.get('duration'))
        return f'<div class="block block-youtube">{h}</div>' if h else ''
    if t == 'file':
        if not b.get('src'):
            return ''
        name = b.get('name') or 'ダウンロード'
        size = _size_label(b.get('size'))
        fname = re.sub(r'[\\/:*?"<>|]', '_', name) + '.pdf'
        icon = (f'<img class="file-thumb" src="{esc(b["thumb"])}" alt="{esc(name)} 1ページ目" loading="lazy">'
                if b.get('thumb') else '<span class="file-icon">PDF</span>')
        return ('<div class="block block-file">'
                f'<a class="file-card" href="{esc(b["src"])}" target="_blank" rel="noopener">{icon}'
                f'<span class="file-meta"><span class="file-name">{esc(name)}</span>'
                f'<span class="file-size">PDF{" ・ " + size if size else ""}</span></span></a>'
                f'<a class="file-dl" href="{esc(b["src"])}" download="{esc(fname)}">ダウンロード</a></div>')
    if t == 'contact_form':
        return f'<div class="block block-contact">{contact_form_html(b, n)}</div>'
    return ''


def blocks_html(blocks):
    return ''.join(block_html(b, i) for i, b in enumerate(blocks or []))


def card_preview(b):
    """一覧カードの抜粋（list_articles が選んだ最初のブロック）"""
    t = (b or {}).get('type')
    if t == 'heading':
        return f'<strong>{esc(b.get("content"))}</strong>'
    if t == 'text':
        s = str(b.get('content') or '').replace('\n', ' ')
        return esc(s[:120] + '…' if len(s) > 120 else s)
    if t == 'image':
        return '<em style="color:#888">📷 画像</em>'
    if t == 'table':
        return '<em style="color:#888">📋 表</em>'
    return ''


def first_text(blocks):
    """説明文（meta description）用に、最初の文章ブロックの本文を取り出す"""
    for b in blocks or []:
        if b.get('type') == 'text' and str(b.get('content') or '').strip():
            return plain_text(b['content'])
    return ''


def qs_url(base, **params):
    """公開ページの URL。値が空のパラメータは付けない"""
    q = '&'.join(f'{k}={quote(str(v))}' for k, v in params.items() if v)
    return base + '/' + ('?' + q if q else '')
