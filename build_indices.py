#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_indices.py — 指数监测仪表盘（独立页 + 主页入口）生成器

读取 data/monitor_indices.json（10 个监测指标 + 近一年月度序列），生成：

  1) indices.html        独立页面：完整仪表盘（汇总表 + 10 张 SVG 趋势图卡片 + 点评）
  2) index.html          主页只注入一个紧凑入口卡片（链接到 indices.html），
                         不把 10 张图全部铺在主页

主页注入标记（可重复运行、幂等）：
  <!-- INDICES_CSS_START --> ... <!-- INDICES_CSS_END -->
  <!-- INDICES_ENTRY_START --> ... <!-- INDICES_ENTRY_END -->

用法：
  python build_indices.py
"""
import html as _html
import io
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE, 'data', 'monitor_indices.json')
INDEX_PATH = os.path.join(BASE, 'index.html')
PAGE_PATH = os.path.join(BASE, 'indices.html')

ENTRY_START = '<!-- INDICES_ENTRY_START -->'
ENTRY_END = '<!-- INDICES_ENTRY_END -->'
CSS_START = '<!-- INDICES_CSS_START -->'
CSS_END = '<!-- INDICES_CSS_END -->'
# 兼容早期版本（整块仪表盘直接放在主页）的标记
OLD_SECTION_START = '<!-- INDICES_SECTION_START -->'
OLD_SECTION_END = '<!-- INDICES_SECTION_END -->'


def esc(s):
    return _html.escape(str(s), quote=True)


def fmt_val(v, decimals):
    return f'{float(v):,.{int(decimals)}f}'


def nice_range(values, thr):
    pts = [float(x) for x in values]
    if thr is not None:
        pts.append(float(thr))
    lo, hi = min(pts), max(pts)
    if hi == lo:
        pad = max(abs(hi) * 0.1, 1.0)
    else:
        pad = (hi - lo) * 0.14
    return lo - pad, hi + pad


def month_axis_labels(months):
    years = {m[:4] for m in months}
    same_year = len(years) == 1

    def lab(m):
        y, mo = m.split('-')
        return f'{int(mo)}月' if same_year else f'{int(y) % 100}/{int(mo)}'

    n = len(months)
    return [lab(months[0]), lab(months[(n - 1) // 2]), lab(months[-1])]


def render_svg(ind):
    months = ind['months']
    vals = [float(x) for x in ind['values']]
    n = len(vals)
    dec = ind.get('decimals', 2)
    unit = ind.get('chart_unit', '')
    thr = ind.get('threshold_value')
    mode = ind.get('threshold_mode', 'none')
    thr_for_range = thr if mode in ('upper', 'lower', 'ref') else None
    ymin, ymax = nice_range(vals, thr_for_range)

    W, H = 300, 108
    L, R, T, B = 12, 288, 12, 86

    def x(i):
        return L + (R - L) * (i / (n - 1)) if n > 1 else (L + R) / 2

    def y(v):
        return B - (v - ymin) / (ymax - ymin) * (B - T)

    pts = [(x(i), y(v)) for i, v in enumerate(vals)]
    line_d = 'M' + ' L'.join(f'{px:.1f},{py:.1f}' for px, py in pts)
    area_d = line_d + f' L{pts[-1][0]:.1f},{B:.1f} L{pts[0][0]:.1f},{B:.1f} Z'

    parts = [
        f'<svg class="idx-chart" viewBox="0 0 {W} {H}" role="img" '
        f'aria-label="{esc(ind["name_cn"])} 一年走势">'
    ]
    for gy in (T, (T + B) / 2, B):
        parts.append(f'<line class="idx-gridline" x1="{L}" y1="{gy:.1f}" x2="{R}" y2="{gy:.1f}"/>')
    if thr_for_range is not None:
        ty = y(float(thr))
        if T - 0.5 <= ty <= B + 0.5:
            parts.append(
                f'<line class="idx-thr-line" x1="{L}" y1="{ty:.1f}" x2="{R}" y2="{ty:.1f}"/>'
            )
            lab = ind.get('threshold_short') or ''
            if lab:
                # 标签固定放左侧，避免与右端最新数据点重叠
                ly = ty - 4 if ty > T + 12 else ty + 10
                parts.append(
                    f'<text class="idx-thr-lab" x="{L + 2}" y="{ly:.1f}" '
                    f'text-anchor="start">{esc(lab)}</text>'
                )
    parts.append(f'<path class="idx-area" d="{area_d}"/>')
    parts.append(f'<path class="idx-line" d="{line_d}"/>')
    for i, (px, py) in enumerate(pts):
        tip = f'{months[i]}：{fmt_val(vals[i], dec)}{unit}'
        if i == n - 1:
            parts.append(
                f'<circle class="idx-dot-last" cx="{px:.1f}" cy="{py:.1f}" r="3.4">'
                f'<title>{esc(tip)}</title></circle>'
            )
        parts.append(
            f'<circle class="idx-hit" cx="{px:.1f}" cy="{py:.1f}" r="6">'
            f'<title>{esc(tip)}</title></circle>'
        )
    parts.append('</svg>')
    return '\n'.join(parts)


def render_card(ind):
    st = ind.get('status', 'watch')
    ddir = ind.get('delta_dir', 'flat')
    axis = month_axis_labels(ind['months'])
    name_cn, name_jp = ind['name_cn'], ind.get('name_jp', ind['name_cn'])
    status_cn = ind.get('status_cn', '')
    status_jp = ind.get('status_jp', status_cn)
    thr_cn = ind.get('threshold_cn', '')
    thr_jp = ind.get('threshold_jp', thr_cn)
    gap_cn = ind.get('gap_cn', '')
    gap_jp = ind.get('gap_jp', gap_cn)
    memo_cn = ind.get('memo_cn', '')
    memo_jp = ind.get('memo_jp', memo_cn)
    delta_cn = ind.get('delta_cn', '')
    delta_jp = ind.get('delta_jp', delta_cn)
    cur_cn = ind.get('current', '')
    cur_jp = ind.get('current_jp', cur_cn)
    return f'''<article class="idx-card st-{st}">
  <div class="idx-card-head">
    <span class="idx-rank">{ind["rank"]:02d}</span>
    <span class="idx-name"><span class="lang-cn">{esc(name_cn)}</span><span class="lang-jp" data-jp="{esc(name_jp)}">{esc(name_jp)}</span></span>
    <span class="idx-status"><span class="lang-cn">{esc(status_cn)}</span><span class="lang-jp" data-jp="{esc(status_jp)}">{esc(status_jp)}</span></span>
  </div>
  <div class="idx-now">
    <span class="idx-val"><span class="lang-cn">{esc(cur_cn)}</span><span class="lang-jp" data-jp="{esc(cur_jp)}">{esc(cur_jp)}</span></span>
    <span class="idx-delta {ddir}"><span class="lang-cn">{esc(delta_cn)}</span><span class="lang-jp" data-jp="{esc(delta_jp)}">{esc(delta_jp)}</span></span>
  </div>
  <div class="idx-chart-wrap">
{render_svg(ind)}
  </div>
  <div class="idx-axis"><span>{esc(axis[0])}</span><span>{esc(axis[1])}</span><span>{esc(axis[2])}</span></div>
  <div class="idx-card-foot">
    <span class="idx-thr"><span class="lang-cn">警戒线：{esc(thr_cn)}</span><span class="lang-jp" data-jp="警戒線：{esc(thr_jp)}">警戒線：{esc(thr_jp)}</span></span>
    <span class="idx-gap"><span class="lang-cn">{esc(gap_cn)}</span><span class="lang-jp" data-jp="{esc(gap_jp)}">{esc(gap_jp)}</span></span>
  </div>
  <div class="idx-memo"><span class="lang-cn">{esc(memo_cn)}</span><span class="lang-jp" data-jp="{esc(memo_jp)}">{esc(memo_jp)}</span></div>
</article>'''


def render_row(ind):
    st = ind.get('status', 'watch')
    name_cn, name_jp = ind['name_cn'], ind.get('name_jp', ind['name_cn'])
    thr_cn = ind.get('threshold_cn', '')
    thr_jp = ind.get('threshold_jp', thr_cn)
    src_cn = ind.get('source_cn', '')
    src_jp = ind.get('source_jp', src_cn)
    cur_cn = ind.get('current', '')
    cur_jp = ind.get('current_jp', cur_cn)
    return f'''<tr class="st-{st}">
  <td class="idx-td-rank">{ind["rank"]:02d}</td>
  <td class="idx-td-name"><span class="idx-st-dot"></span><span class="lang-cn">{esc(name_cn)}</span><span class="lang-jp" data-jp="{esc(name_jp)}">{esc(name_jp)}</span></td>
  <td class="idx-td-cur"><span class="lang-cn">{esc(cur_cn)}</span><span class="lang-jp" data-jp="{esc(cur_jp)}">{esc(cur_jp)}</span></td>
  <td class="idx-td-thr"><span class="lang-cn">{esc(thr_cn)}</span><span class="lang-jp" data-jp="{esc(thr_jp)}">{esc(thr_jp)}</span></td>
  <td class="idx-td-src"><span class="lang-cn">{esc(src_cn)}</span><span class="lang-jp" data-jp="{esc(src_jp)}">{esc(src_jp)}</span></td>
</tr>'''


def _status_counts(inds):
    counts = {'safe': 0, 'watch': 0, 'alert': 0}
    for ind in inds:
        st = ind.get('status', 'watch')
        counts[st] = counts.get(st, 0) + 1
    return counts


def _legend(counts):
    labels = {'safe': ('安全', '安全'), 'watch': ('关注', '注意'), 'alert': ('警戒', '警戒')}
    out = ''
    for key in ('safe', 'watch', 'alert'):
        cn, jp = labels[key]
        out += (
            f'<span class="idx-pill {key}">'
            f'<span class="lang-cn">{cn} {counts[key]}</span>'
            f'<span class="lang-jp" data-jp="{jp} {counts[key]}">{jp} {counts[key]}</span></span>'
        )
    return out


def render_dashboard(data):
    """完整仪表盘内容（用于 indices.html 正文）。"""
    inds = data['indicators']
    counts = _status_counts(inds)
    rows = '\n'.join(render_row(i) for i in inds)
    cards = '\n'.join(render_card(i) for i in inds)
    title_cn = data.get('title_cn', '')
    title_jp = data.get('title_jp', title_cn)
    sub_cn = data.get('sub_cn', '')
    sub_jp = data.get('sub_jp', sub_cn)
    insight_cn = data.get('insight_cn', '')
    insight_jp = data.get('insight_jp', insight_cn)
    note_cn = data.get('note_cn', '')
    note_jp = data.get('note_jp', note_cn)
    upd_cn = data.get('updated_cn', '')
    upd_jp = data.get('updated_jp', upd_cn)
    kicker = data.get('kicker', 'MONTHLY WATCHLIST')

    return f'''<div class="idx-hero">
      <div class="idx-hero-main">
        <div class="idx-kicker">{esc(kicker)} · <span class="lang-cn">更新至 {esc(upd_cn)}</span><span class="lang-jp" data-jp="更新 {esc(upd_jp)}">更新 {esc(upd_jp)}</span></div>
        <h2 class="idx-title"><span class="lang-cn">{esc(title_cn)}</span><span class="lang-jp" data-jp="{esc(title_jp)}">{esc(title_jp)}</span></h2>
        <p class="idx-sub"><span class="lang-cn">{esc(sub_cn)}</span><span class="lang-jp" data-jp="{esc(sub_jp)}">{esc(sub_jp)}</span></p>
      </div>
      <div class="idx-legend">{_legend(counts)}</div>
    </div>

    <div class="idx-table-wrap">
      <table class="idx-table">
        <thead>
          <tr>
            <th>#</th>
            <th><span class="lang-cn">指标</span><span class="lang-jp" data-jp="指標">指標</span></th>
            <th><span class="lang-cn">当前</span><span class="lang-jp" data-jp="現在">現在</span></th>
            <th><span class="lang-cn">警戒线（触发即复盘）</span><span class="lang-jp" data-jp="警戒線（達したら見直し）">警戒線（達したら見直し）</span></th>
            <th><span class="lang-cn">出处</span><span class="lang-jp" data-jp="出所">出所</span></th>
          </tr>
        </thead>
        <tbody>
{rows}
        </tbody>
      </table>
    </div>

    <div class="idx-grid">
{cards}
    </div>

    <div class="idx-insight">
      <span class="idx-insight-tag">なるほど</span>
      <span class="lang-cn">{esc(insight_cn)}</span><span class="lang-jp" data-jp="{esc(insight_jp)}">{esc(insight_jp)}</span>
    </div>
    <p class="idx-note"><span class="lang-cn">{esc(note_cn)}</span><span class="lang-jp" data-jp="{esc(note_jp)}">{esc(note_jp)}</span></p>'''


def render_entry(data):
    """主页上的紧凑入口卡片（不展开 10 张图）。"""
    inds = data['indicators']
    counts = _status_counts(inds)
    title_cn = data.get('title_cn', '')
    title_jp = data.get('title_jp', title_cn)
    upd_cn = data.get('updated_cn', '')
    upd_jp = data.get('updated_jp', upd_cn)
    kicker = data.get('kicker', 'MONTHLY WATCHLIST')
    desc_cn = '政策利率、国债、房贷、地价、库存、倒闭、法拍与汇率——10 个核心指标的近一年走势与警戒线，一页看完。'
    desc_jp = '政策金利・国債・住宅ローン・地価・在庫・倒産・競売・為替——10の主要指標の直近1年の推移と警戒線を1ページで。'
    return f'''<section class="sec" id="indices">
    <div class="sec-head">
      <span class="sec-no"></span>
      <span class="sec-title"><span class="lang-cn">指数监测仪表盘</span><span class="lang-jp">指数モニタリング・ダッシュボード</span></span>
      <span class="sec-en">Monitor Dashboard</span>
    </div>
    <a class="idx-entry" href="indices.html">
      <div class="idx-entry-left">
        <div class="idx-entry-kicker">{esc(kicker)} · <span class="lang-cn">更新至 {esc(upd_cn)}</span><span class="lang-jp" data-jp="更新 {esc(upd_jp)}">更新 {esc(upd_jp)}</span></div>
        <h2 class="idx-entry-title"><span class="lang-cn">{esc(title_cn)}</span><span class="lang-jp" data-jp="{esc(title_jp)}">{esc(title_jp)}</span></h2>
        <p class="idx-entry-desc"><span class="lang-cn">{esc(desc_cn)}</span><span class="lang-jp" data-jp="{esc(desc_jp)}">{esc(desc_jp)}</span></p>
        <div class="idx-entry-meta">{_legend(counts)}<span class="idx-entry-n">10 <span class="lang-cn">个指标</span><span class="lang-jp">指標</span></span><span class="idx-entry-n">12 <span class="lang-cn">个月趋势</span><span class="lang-jp">か月推移</span></span></div>
        <span class="idx-entry-cta"><span class="lang-cn">打开仪表盘 →</span><span class="lang-jp">ダッシュボードを開く →</span></span>
      </div>
      <div class="idx-entry-right" aria-hidden="true">
        <div class="idx-ring"><span class="idx-ring-num">10</span><span class="idx-ring-lab"><span class="lang-cn">个指标</span><span class="lang-jp">指標</span></span></div>
        <div class="idx-ring-sub"><span class="lang-cn">12 个月 · 警戒线</span><span class="lang-jp">12か月・警戒線</span></div>
      </div>
    </a>
  </section>'''


def render_page(data, base_css):
    """独立页面 indices.html（沿用主页设计令牌与顶栏/页脚）。"""
    dash = render_dashboard(data)
    upd_cn = data.get('updated_cn', '')
    upd_jp = data.get('updated_jp', upd_cn)
    title_cn = data.get('title_cn', '指数监测仪表盘')
    title_jp = data.get('title_jp', title_cn)
    css = base_css + '\n' + INDICES_CSS
    return f'''<!DOCTYPE html>
<html lang="zh-CN" class="lang-cn">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>指数监测仪表盘 · {esc(title_cn)} · 大誠有限会社</title>
<meta name="description" content="大誠有限会社不动产指数监测仪表盘：政策利率、10年国债、房贷利率、都心6区中古挂牌价、库存、倒闭、法拍与汇率，10 个指标的近一年走势与警戒线。">
<style>{css}</style>
</head>
<body class="idx-page" data-pagefind-body>

<header class="topbar">
  <a class="brand" href="index.html">
    <span class="mark">TAISEI</span>
    <span class="co">大誠有限会社 · <span class="lang-cn">大诚不动产情报</span><span class="lang-jp">大誠不動産情報</span></span>
  </a>
  <div class="topbar-right">
    <a class="quick-link" href="index.html"><span class="lang-cn">返回主页</span><span class="lang-jp">ホームへ</span></a>
    <button type="button" class="theme-btn" id="themeBtn" onclick="toggleTheme()"><span class="lang-cn">暗色</span><span class="lang-jp">ダーク</span></button>
    <div class="lang-switch" id="langSwitch">
      <button type="button" class="lang-btn" data-lang="cn" onclick="setLang('cn')">中文</button>
      <button type="button" class="lang-btn" data-lang="jp" onclick="setLang('jp')">日本語</button>
    </div>
  </div>
</header>

<section class="masthead idx-masthead">
  <div class="masthead-in">
    <div class="kicker">Taisei Property Intelligence · 大誠有限会社</div>
    <h1><span class="lang-cn">指数监测仪表盘</span><span class="lang-jp">指数モニタリング・ダッシュボード</span></h1>
    <div class="titlerule"></div>
    <p class="lede"><span class="lang-cn">政策利率、国债、房贷、地价、库存、倒闭、法拍与汇率——10 个核心指标的近一年走势与警戒线，每月例会第一页。</span><span class="lang-jp">政策金利・国債・住宅ローン・地価・在庫・倒産・競売・為替——10の主要指標の直近1年の推移と警戒線。毎月の定例会の1ページ目に。</span></p>
    <div class="masthead-meta">
      <span><span class="lang-cn">更新至 {esc(upd_cn)}</span><span class="lang-jp">更新 {esc(upd_jp)}</span></span>
      <span class="dot"></span>
      <span>10 <span class="lang-cn">个指标</span><span class="lang-jp">指標</span></span>
      <span class="dot"></span>
      <span>12 <span class="lang-cn">个月趋势</span><span class="lang-jp">か月推移</span></span>
    </div>
  </div>
</section>

<div class="wrap">
  <section class="sec" id="indices">
{dash}
  </section>
</div>

<footer class="footer">
  <p><a href="https://www.taisei-r.com/" target="_blank" rel="noopener" class="footer-brand">大誠有限会社</a> · <span class="lang-cn">指数监测仪表盘</span><span class="lang-jp">指数モニタリング</span></p>
  <p class="sig"><span class="lang-cn">内容仅供参考，投资需谨慎</span><span class="lang-jp">内容は参考用です。投資は慎重に。</span></p>
  <p class="sig">Generated by Taisei AI · 2026年12月22日 · <span class="lang-cn">东京</span><span class="lang-jp">東京</span></p>
</footer>
<script>
function applyLang(lang){{
  document.querySelectorAll('.lang-btn').forEach(function(b){{
    b.classList.toggle('active', b.getAttribute('data-lang') === lang);
  }});
  document.documentElement.classList.toggle('lang-jp', lang === 'jp');
  document.documentElement.classList.toggle('lang-cn', lang !== 'jp');
  document.documentElement.lang = (lang === 'jp') ? 'ja' : 'zh-CN';
}}
function setLang(lang){{
  applyLang(lang);
  try {{ localStorage.setItem('taisei_lang', lang); }} catch(e) {{}}
}}
function applyTheme(mode){{
  var dark = (mode === 'dark');
  document.documentElement.classList.toggle('theme-dark', dark);
  var cn = document.querySelector('#themeBtn .lang-cn');
  var jp = document.querySelector('#themeBtn .lang-jp');
  if (cn) cn.textContent = dark ? '亮色' : '暗色';
  if (jp) jp.textContent = dark ? 'ライト' : 'ダーク';
  try {{ localStorage.setItem('taisei_theme', dark ? 'dark' : 'light'); }} catch(e) {{}}
}}
function toggleTheme(){{
  applyTheme(document.documentElement.classList.contains('theme-dark') ? 'light' : 'dark');
}}
document.addEventListener('DOMContentLoaded', function(){{
  var saved = null;
  try {{ saved = localStorage.getItem('taisei_lang'); }} catch(e) {{}}
  applyLang(saved || 'cn');
  var theme = null;
  try {{ theme = localStorage.getItem('taisei_theme'); }} catch(e) {{}}
  if (!theme) {{
    theme = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
  }}
  applyTheme(theme);
}});
</script>
</body>
</html>'''


INDICES_CSS = '''/* ===== 指数监测仪表盘（indices.html / 主页入口） ===== */
:root {
  --st-safe: #0f8a5f; --st-safe-bg: #e6f5ee;
  --st-watch: #b26a00; --st-watch-bg: #fdf1df;
  --st-alert: #d13b30; --st-alert-bg: #fdebe9;
  --idx-up: #d13b30; --idx-down: #0f8a5f;
}
html.theme-dark {
  --st-safe: #3ecf9a; --st-safe-bg: rgba(62,207,154,.14);
  --st-watch: #f0b24a; --st-watch-bg: rgba(240,178,74,.16);
  --st-alert: #f2685e; --st-alert-bg: rgba(242,104,94,.16);
  --idx-up: #f2685e; --idx-down: #3ecf9a;
}
.st-safe  { --st: var(--st-safe);  --st-bg: var(--st-safe-bg); }
.st-watch { --st: var(--st-watch); --st-bg: var(--st-watch-bg); }
.st-alert { --st: var(--st-alert); --st-bg: var(--st-alert-bg); }

/* 主页入口卡片 */
.idx-entry { display: flex; align-items: center; gap: 24px; min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 24px; padding: 26px 30px; text-decoration: none; box-shadow: var(--shadow); transition: box-shadow .16s, transform .16s, border-color .16s; }
.idx-entry:hover { box-shadow: 0 20px 48px rgba(13,78,168,.16); transform: translateY(-2px); border-color: var(--accent-2); }
html.theme-dark .idx-entry:hover { box-shadow: 0 20px 48px rgba(0,0,0,.42); }
.idx-entry-left { flex: 1 1 auto; min-width: 0; }
.idx-entry-kicker { font-size: 10px; font-weight: 800; letter-spacing: 3px; text-transform: uppercase; color: var(--accent); }
.idx-entry-title { font-size: clamp(20px, 2.6vw, 24px); font-weight: 800; color: var(--ink); line-height: 1.35; margin-top: 10px; }
.idx-entry-desc { font-size: 13.5px; color: var(--ink-2); line-height: 1.85; margin-top: 10px; max-width: 640px; }
.idx-entry-meta { display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap; margin-top: 14px; }
.idx-entry-n { font-size: 12px; font-weight: 800; color: var(--ink-3); }
.idx-entry-cta { display: inline-block; margin-top: 16px; font-size: 12px; font-weight: 800; letter-spacing: 1px; color: #fff; background: linear-gradient(100deg, var(--accent-deep), var(--accent-2)); border-radius: 999px; padding: 11px 24px; }
html.theme-dark .idx-entry-cta { color: #04121f; }
.idx-entry-right { flex: 0 0 auto; display: flex; flex-direction: column; align-items: center; gap: 8px; }
.idx-ring { width: 104px; height: 104px; border-radius: 50%; background: conic-gradient(from 210deg, var(--accent-deep), var(--accent-2), var(--accent-deep)); color: #fff; display: flex; flex-direction: column; align-items: center; justify-content: center; box-shadow: 0 14px 30px rgba(22,104,220,.28); line-height: 1.1; }
.idx-ring-num { font-size: 34px; font-weight: 800; letter-spacing: -1px; }
.idx-ring-lab { font-size: 11px; font-weight: 700; opacity: .92; }
.idx-ring-sub { font-size: 10.5px; font-weight: 700; color: var(--ink-4); letter-spacing: .5px; }

/* 独立页页头（复用主页 masthead，略收窄） */
.idx-masthead { padding: 42px 22px 34px; }
.idx-masthead h1 { font-size: clamp(26px, 5vw, 40px); }

/* 状态图例 */
.idx-hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px 22px; flex-wrap: wrap; margin-bottom: 16px; }
.idx-hero-main { min-width: 0; flex: 1 1 420px; }
.idx-kicker { font-size: 10px; font-weight: 800; letter-spacing: 3px; text-transform: uppercase; color: var(--accent); }
.idx-title { font-size: clamp(20px, 3vw, 26px); font-weight: 800; color: var(--ink); line-height: 1.35; margin-top: 6px; letter-spacing: -.2px; }
.idx-sub { font-size: 13px; color: var(--ink-2); line-height: 1.8; margin-top: 8px; max-width: 680px; }
.idx-legend { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.idx-pill { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 800; padding: 5px 12px; border-radius: 999px; white-space: nowrap; line-height: 1.2; color: var(--st, var(--ink-3)); background: var(--st-bg, var(--line)); }
.idx-pill.safe { --st: var(--st-safe); --st-bg: var(--st-safe-bg); }
.idx-pill.watch { --st: var(--st-watch); --st-bg: var(--st-watch-bg); }
.idx-pill.alert { --st: var(--st-alert); --st-bg: var(--st-alert-bg); }
.idx-pill::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }

/* 汇总表 */
.idx-table-wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow-sm); -webkit-overflow-scrolling: touch; }
.idx-table { width: 100%; border-collapse: collapse; min-width: 620px; font-size: 13px; }
.idx-table th { text-align: left; padding: 13px 16px 11px; font-size: 10.5px; font-weight: 800; letter-spacing: 1.2px; text-transform: uppercase; color: var(--ink-4); border-bottom: 2px solid var(--ink); white-space: nowrap; background: var(--surface); }
.idx-table td { padding: 11px 16px; border-bottom: 1px solid var(--line); color: var(--ink-2); vertical-align: middle; line-height: 1.6; }
.idx-table tbody tr:last-child td { border-bottom: 0; }
.idx-table tbody tr { transition: background .12s; }
.idx-table tbody tr:hover { background: #f3f8ff; }
html.theme-dark .idx-table tbody tr:hover { background: #14304e; }
.idx-td-rank { width: 38px; font-weight: 800; color: var(--ink-4); font-variant-numeric: tabular-nums; }
.idx-td-name { font-weight: 700; color: var(--ink); min-width: 190px; }
.idx-td-cur { font-weight: 800; color: var(--ink); white-space: nowrap; font-variant-numeric: tabular-nums; }
.idx-td-thr { white-space: nowrap; }
.idx-td-src { color: var(--ink-3); white-space: nowrap; font-size: 12px; }
.idx-st-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 8px; vertical-align: 1px; background: var(--st, var(--accent)); }

/* 趋势图卡片 */
.idx-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 16px; }
.idx-card { position: relative; display: flex; flex-direction: column; min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 18px; padding: 16px 18px 14px 20px; box-shadow: var(--shadow-sm); overflow: hidden; }
.idx-card::before { content: ''; position: absolute; left: 0; top: 14px; bottom: 14px; width: 3px; border-radius: 0 999px 999px 0; background: var(--st, var(--accent)); }
.idx-card-head { display: flex; align-items: center; gap: 8px; min-width: 0; }
.idx-rank { flex: 0 0 auto; font-size: 11px; font-weight: 800; color: var(--ink-4); font-variant-numeric: tabular-nums; letter-spacing: .5px; }
.idx-name { flex: 1 1 auto; min-width: 0; font-size: 13.5px; font-weight: 800; color: var(--ink); line-height: 1.4; }
.idx-status { flex: 0 0 auto; font-size: 10px; font-weight: 800; letter-spacing: .5px; padding: 3px 9px; border-radius: 999px; color: var(--st); background: var(--st-bg); white-space: nowrap; }
.idx-now { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin-top: 8px; }
.idx-val { font-size: 25px; font-weight: 800; color: var(--ink); line-height: 1.15; letter-spacing: -.5px; font-variant-numeric: tabular-nums; }
.idx-delta { font-size: 11.5px; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.idx-delta.up { color: var(--idx-up); background: var(--st-alert-bg); }
.idx-delta.down { color: var(--idx-down); background: var(--st-safe-bg); }
.idx-delta.flat { color: var(--ink-3); background: var(--line); }
.idx-chart-wrap { margin-top: 8px; }
.idx-chart { display: block; width: 100%; height: auto; overflow: visible; }
.idx-chart .idx-gridline { stroke: var(--line); stroke-width: 1; }
.idx-chart .idx-thr-line { stroke: var(--st-alert); stroke-width: 1.2; stroke-dasharray: 4 4; opacity: .8; }
.idx-chart .idx-thr-lab { fill: var(--st-alert); font-size: 8px; font-weight: 800; }
.idx-chart .idx-area { fill: var(--accent); opacity: .10; }
.idx-chart .idx-line { fill: none; stroke: var(--accent); stroke-width: 2.2; stroke-linejoin: round; stroke-linecap: round; }
.idx-chart .idx-hit { fill: transparent; cursor: crosshair; }
.idx-chart .idx-dot-last { fill: var(--accent); stroke: var(--surface); stroke-width: 1.5; }
.idx-axis { display: flex; justify-content: space-between; font-size: 10px; font-weight: 700; color: var(--ink-4); letter-spacing: .5px; margin-top: 2px; padding: 0 2px; }
.idx-card-foot { display: flex; align-items: center; justify-content: space-between; gap: 6px 12px; flex-wrap: wrap; margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--line); font-size: 11px; font-weight: 700; color: var(--ink-3); line-height: 1.5; }
.idx-card-foot .idx-gap { color: var(--st); font-weight: 800; }
.idx-memo { margin-top: 8px; font-size: 12px; color: var(--ink-2); line-height: 1.7; }
.idx-insight { margin-top: 16px; display: flex; align-items: flex-start; gap: 12px; background: #0e2740; color: #eaf2fb; border-radius: 16px; padding: 15px 18px; font-size: 13.5px; line-height: 1.8; }
html.theme-dark .idx-insight { border: 1px solid #25507a; }
.idx-insight-tag { flex: 0 0 auto; font-size: 11px; font-weight: 800; letter-spacing: 1px; color: #ffb86b; border: 1px solid rgba(255,184,107,.55); border-radius: 999px; padding: 2px 10px; margin-top: 2px; white-space: nowrap; }
.idx-insight .lang-cn, .idx-insight .lang-jp { flex: 1 1 auto; min-width: 0; }
.idx-note { margin-top: 10px; font-size: 11.5px; color: var(--ink-4); line-height: 1.7; }

@media (max-width: 640px) {
  .idx-page .topbar { flex-wrap: wrap; row-gap: 8px; padding: 10px 12px; }
  .idx-page .topbar-right { margin-left: auto; gap: 6px; }
  .idx-page .quick-link, .idx-page .theme-btn { padding: 5px 10px; }
  .idx-page .lang-btn { padding: 5px 10px; }
}
@media (max-width: 420px) {
  .idx-page .brand .mark { letter-spacing: 3px; font-size: 15px; }
  .idx-page .quick-link, .idx-page .theme-btn, .idx-page .lang-btn { font-size: 11px; padding: 4px 8px; }
}
@media (max-width: 900px) {
  .idx-entry { padding: 22px 22px; gap: 18px; }
  .idx-ring { width: 88px; height: 88px; }
  .idx-ring-num { font-size: 28px; }
}
@media (max-width: 760px) {
  .idx-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 640px) {
  .idx-entry { flex-direction: column; align-items: flex-start; padding: 20px 18px; border-radius: 18px; }
  .idx-entry-right { flex-direction: row; align-items: center; gap: 12px; }
  .idx-ring { width: 64px; height: 64px; }
  .idx-ring-num { font-size: 22px; }
  .idx-card { padding: 14px 14px 12px 16px; }
  .idx-val { font-size: 22px; }
  .idx-title { font-size: 19px; }
  .idx-table th, .idx-table td { padding: 10px 12px; }
  .idx-insight { padding: 13px 14px; font-size: 13px; }
}
'''


def _extract_base_css(index_html):
    m = re.search(r'<style>(.*?)</style>', index_html, re.S)
    return m.group(1) if m else ''


def inject_homepage(index_html, entry_html, css_block):
    # CSS 注入
    if CSS_START in index_html and CSS_END in index_html:
        index_html = re.sub(
            re.escape(CSS_START) + r'.*?' + re.escape(CSS_END),
            lambda m: CSS_START + '\n' + css_block + '\n' + CSS_END,
            index_html,
            flags=re.S,
        )
    else:
        index_html = index_html.replace(
            '</head>', CSS_START + '\n' + css_block + '\n' + CSS_END + '\n</head>', 1
        )

    # 入口区块：优先替换 ENTRY 标记；若还是旧版 SECTION 整块，则整块迁移成入口
    if ENTRY_START in index_html and ENTRY_END in index_html:
        index_html = re.sub(
            re.escape(ENTRY_START) + r'.*?' + re.escape(ENTRY_END),
            lambda m: ENTRY_START + '\n  ' + entry_html + '\n  ' + ENTRY_END,
            index_html,
            flags=re.S,
        )
    elif OLD_SECTION_START in index_html and OLD_SECTION_END in index_html:
        index_html = re.sub(
            re.escape(OLD_SECTION_START) + r'.*?' + re.escape(OLD_SECTION_END),
            lambda m: ENTRY_START + '\n  ' + entry_html + '\n  ' + ENTRY_END,
            index_html,
            flags=re.S,
        )
    else:
        raise SystemExit('[ERR] index.html 缺少 INDICES_ENTRY 标记，请先插入标记')
    return index_html


def main():
    with io.open(DATA_PATH, encoding='utf-8') as f:
        data = json.load(f)
    if len(data.get('indicators', [])) != 10:
        print('[WARN] 指标数量不是 10: %d' % len(data.get('indicators', [])))

    with io.open(INDEX_PATH, encoding='utf-8') as f:
        index_html = f.read()

    base_css = _extract_base_css(index_html)
    page_html = render_page(data, base_css)
    with io.open(PAGE_PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page_html)

    entry_html = render_entry(data)
    css_block = '<style id="indices-css">\n' + INDICES_CSS + '\n</style>'
    new_index = inject_homepage(index_html, entry_html, css_block)
    with io.open(INDEX_PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new_index)

    print('[OK] indices.html 已生成（%d 个指标 / %d 张趋势图）' % (
        len(data['indicators']), page_html.count('class="idx-chart"')))
    print('[OK] index.html 入口卡片已更新（%d 字节）' % len(new_index))


if __name__ == '__main__':
    main()
