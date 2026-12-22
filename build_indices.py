#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_indices.py — 指数监测仪表盘（独立页 + 主页入口）生成器

读取 data/monitor_indices.json（10 个监测指标 + 近一年月度序列），生成：

  1) indices.html   独立页面：汇总表（可点击行）+ 一张可切换指标的大趋势图
                    （顶部 10 个指标标签切换；悬停精确到月份，显示数值/环比/距警戒线）
  2) index.html     主页只注入一个紧凑入口卡片（链接到 indices.html）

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


def render_row(ind, idx):
    st = ind.get('status', 'watch')
    name_cn, name_jp = ind['name_cn'], ind.get('name_jp', ind['name_cn'])
    thr_cn = ind.get('threshold_cn', '')
    thr_jp = ind.get('threshold_jp', thr_cn)
    src_cn = ind.get('source_cn', '')
    src_jp = ind.get('source_jp', src_cn)
    cur_cn = ind.get('current', '')
    cur_jp = ind.get('current_jp', cur_cn)
    active = ' active' if idx == 0 else ''
    return f'''<tr class="idx-row st-{st}{active}" data-idx="{idx}" tabindex="0" role="button" aria-label="查看{esc(name_cn)}走势">
  <td class="idx-td-rank">{ind["rank"]:02d}</td>
  <td class="idx-td-name"><span class="idx-st-dot"></span><span class="lang-cn">{esc(name_cn)}</span><span class="lang-jp" data-jp="{esc(name_jp)}">{esc(name_jp)}</span></td>
  <td class="idx-td-cur"><span class="lang-cn">{esc(cur_cn)}</span><span class="lang-jp" data-jp="{esc(cur_jp)}">{esc(cur_jp)}</span></td>
  <td class="idx-td-thr"><span class="lang-cn">{esc(thr_cn)}</span><span class="lang-jp" data-jp="{esc(thr_jp)}">{esc(thr_jp)}</span></td>
  <td class="idx-td-src"><span class="lang-cn">{esc(src_cn)}</span><span class="lang-jp" data-jp="{esc(src_jp)}">{esc(src_jp)}</span></td>
</tr>'''


def render_panel(data):
    """大趋势图面板：指标标签 + 当前指标详情 + 可交互 SVG 图表。"""
    inds = data['indicators']
    tabs = []
    infos = []
    js_data = []
    for i, ind in enumerate(inds):
        st = ind.get('status', 'watch')
        active = ' active' if i == 0 else ''
        short_cn = ind.get('short_cn') or ind['name_cn']
        short_jp = ind.get('short_jp') or short_cn
        tabs.append(
            f'<button type="button" class="idx-tab st-{st}{active}" data-idx="{i}" role="tab" '
            f'aria-selected="{"true" if i == 0 else "false"}">'
            f'<span class="idx-tab-rank">{ind["rank"]:02d}</span>'
            f'<span class="idx-tab-name"><span class="lang-cn">{esc(short_cn)}</span>'
            f'<span class="lang-jp" data-jp="{esc(short_jp)}">{esc(short_jp)}</span></span>'
            f'<span class="idx-tab-dot"></span></button>'
        )
        name_cn, name_jp = ind['name_cn'], ind.get('name_jp', ind['name_cn'])
        status_cn = ind.get('status_cn', '')
        status_jp = ind.get('status_jp', status_cn)
        cur_cn = ind.get('current', '')
        cur_jp = ind.get('current_jp', cur_cn)
        delta_cn = ind.get('delta_cn', '')
        delta_jp = ind.get('delta_jp', delta_cn)
        ddir = ind.get('delta_dir', 'flat')
        thr_cn = ind.get('threshold_cn', '')
        thr_jp = ind.get('threshold_jp', thr_cn)
        gap_cn = ind.get('gap_cn', '')
        gap_jp = ind.get('gap_jp', gap_cn)
        src_cn = ind.get('source_cn', '')
        src_jp = ind.get('source_jp', src_cn)
        per_cn = ind.get('period_cn', '')
        per_jp = ind.get('period_jp', per_cn)
        memo_cn = ind.get('memo_cn', '')
        memo_jp = ind.get('memo_jp', memo_cn)
        _is_warn = ind.get('threshold_mode') in ('upper', 'lower')
        thr_lab_cn = '警戒线' if _is_warn else '参考线'
        thr_lab_jp = '警戒線' if _is_warn else '参考線'
        ds = ind.get('data_status', 'verified')
        ds_cn = {'verified': '月度序列：已核实', 'partial': '月度序列：部分月份待核实', 'pending': '月度序列：待核实（仅现值）'}.get(ds, '月度序列：已核实')
        ds_jp = {'verified': '月次：確認済', 'partial': '月次：一部未確認', 'pending': '月次：未確認（現値のみ）'}.get(ds, '月次：確認済')
        srcnote_cn = ind.get('source_note_cn', '')
        srcnote_jp = ind.get('source_note_jp', srcnote_cn)
        sleg = ''
        if ind.get('chart_type') == 'bar' and ind.get('series'):
            _parts = []
            for _k, _s in enumerate(ind['series']):
                _scn = _s.get('name_cn', '')
                _sjp = _s.get('name_jp', _scn)
                _parts.append(
                    f'<span class="idx-sleg"><i class="idx-sleg-chip s{_k + 1}"></i>'
                    f'<span class="lang-cn">{esc(_scn)}</span>'
                    f'<span class="lang-jp" data-jp="{esc(_sjp)}">{esc(_sjp)}</span></span>'
                )
            sleg = f'\n      <div class="idx-sleg-row">{"".join(_parts)}</div>'
        infos.append(f'''<div class="idx-info st-{st}{active}" data-idx="{i}">
      <div class="idx-info-head">
        <div class="idx-info-title">
          <span class="idx-rank">{ind["rank"]:02d}</span>
          <span class="idx-name"><span class="lang-cn">{esc(name_cn)}</span><span class="lang-jp" data-jp="{esc(name_jp)}">{esc(name_jp)}</span></span>
          <span class="idx-status"><span class="lang-cn">{esc(status_cn)}</span><span class="lang-jp" data-jp="{esc(status_jp)}">{esc(status_jp)}</span></span>
        </div>
        <div class="idx-info-now">
          <span class="idx-val"><span class="lang-cn">{esc(cur_cn)}</span><span class="lang-jp" data-jp="{esc(cur_jp)}">{esc(cur_jp)}</span></span>
          <span class="idx-delta {ddir}"><span class="lang-cn">{esc(delta_cn)}</span><span class="lang-jp" data-jp="{esc(delta_jp)}">{esc(delta_jp)}</span></span>
        </div>
      </div>
      <div class="idx-info-meta">
        <span><span class="lang-cn">{thr_lab_cn}：{esc(thr_cn)}</span><span class="lang-jp" data-jp="{thr_lab_jp}：{esc(thr_jp)}">{thr_lab_jp}：{esc(thr_jp)}</span></span>
        <span class="idx-gap"><span class="lang-cn">{esc(gap_cn)}</span><span class="lang-jp" data-jp="{esc(gap_jp)}">{esc(gap_jp)}</span></span>
        <span><span class="lang-cn">出处：{esc(src_cn)}</span><span class="lang-jp" data-jp="出所：{esc(src_jp)}">出所：{esc(src_jp)}</span></span>
        <span><span class="lang-cn">区间：{esc(per_cn)}</span><span class="lang-jp" data-jp="期間：{esc(per_jp)}">期間：{esc(per_jp)}</span></span>
        <span class="idx-dstatus ds-{ds}"><span class="lang-cn">{ds_cn}</span><span class="lang-jp" data-jp="{ds_jp}">{ds_jp}</span></span>
      </div>
      <p class="idx-memo"><span class="lang-cn">{esc(memo_cn)}</span><span class="lang-jp" data-jp="{esc(memo_jp)}">{esc(memo_jp)}</span></p>{sleg}
      <p class="idx-srcnote"><span class="lang-cn">数据来源：{esc(srcnote_cn)}</span><span class="lang-jp" data-jp="出典：{esc(srcnote_jp)}">出典：{esc(srcnote_jp)}</span></p>
    </div>''')
        js_data.append({
            'rank': ind['rank'],
            'name_cn': name_cn,
            'name_jp': name_jp,
            'short_cn': short_cn,
            'short_jp': short_jp,
            'decimals': ind.get('decimals', 2),
            'chart_unit': ind.get('chart_unit', ''),
            'diff_unit': ind.get('diff_unit', ind.get('chart_unit', '')),
            'threshold_value': ind.get('threshold_value'),
            'threshold_mode': ind.get('threshold_mode', 'none'),
            'threshold_short': ind.get('threshold_short', ''),
            'threshold_short_jp': ind.get('threshold_short_jp', ind.get('threshold_short', '')),
            'data_status': ind.get('data_status', 'verified'),
            'chart_type': ind.get('chart_type', 'line'),
            'series': ind.get('series', []),
            'months': ind['months'],
            'values': ind['values'],
        })

    json_data = json.dumps(js_data, ensure_ascii=False).replace('</', '<\\/')
    return f'''<div class="idx-panel" id="idxPanel">
  <div class="idx-tabs" id="idxTabs" role="tablist" aria-label="选择指标">
    {''.join(tabs)}
  </div>
  <div class="idx-infos" id="idxInfos">
{''.join(infos)}
  </div>
  <div class="idx-chartbox">
    <svg id="idxBigChart" class="idx-bigchart" viewBox="0 0 900 380" role="img" aria-label="指数一年走势图"></svg>
    <div class="idx-tooltip" id="idxTooltip" hidden></div>
    <noscript><p class="idx-note">请启用 JavaScript 查看交互式趋势图。</p></noscript>
  </div>
  <div class="idx-chart-legend">
    <span class="idx-lg"><i class="idx-lg-line"></i><span class="lang-cn">所选指标（月度）</span><span class="lang-jp" data-jp="選択指標（月次）">選択指標（月次）</span></span>
    <span class="idx-lg"><i class="idx-lg-dash"></i><span class="lang-cn">警戒线 / 参考线</span><span class="lang-jp" data-jp="警戒線・参考線">警戒線・参考線</span></span>
    <span class="idx-lg-hint"><span class="lang-cn">点击上方指标或表格行切换；鼠标移到图上查看每月数值</span><span class="lang-jp" data-jp="上のタブまたは表の行で切替。グラフにカーソルを合わせると月次の値が表示されます。">上のタブまたは表の行で切替。グラフにカーソルを合わせると月次の値が表示されます。</span></span>
  </div>
</div>
<script type="application/json" id="idxData">{json_data}</script>
<script>
{CHART_JS}
</script>'''


def render_dashboard(data):
    """完整仪表盘内容（用于 indices.html 正文）。"""
    inds = data['indicators']
    counts = _status_counts(inds)
    rows = '\n'.join(render_row(ind, i) for i, ind in enumerate(inds))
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

    {render_panel(data)}

    <div class="idx-insight">
      <p class="idx-insight-line">不用预测市场，只要比别人早一个月看到拐点。</p>
    </div>
    <p class="idx-note"><span class="lang-cn">{esc(note_cn)}</span><span class="lang-jp" data-jp="{esc(note_jp)}">{esc(note_jp)}</span></p>'''


def render_entry(data):
    """主页上的紧凑入口卡片（不展开图表）。"""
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


CHART_JS = r'''(function () {
  var dataEl = document.getElementById('idxData');
  var svg = document.getElementById('idxBigChart');
  if (!dataEl || !svg) return;
  var IND = JSON.parse(dataEl.textContent);
  var box = svg.parentNode;
  var tooltip = document.getElementById('idxTooltip');
  var tabs = [].slice.call(document.querySelectorAll('.idx-tab'));
  var infos = [].slice.call(document.querySelectorAll('.idx-info'));
  var rows = [].slice.call(document.querySelectorAll('.idx-row'));
  var NS = 'http://www.w3.org/2000/svg';
  var cur = 0;
  var geo = null;

  function isJP() { return document.documentElement.classList.contains('lang-jp'); }

  function fmt(v, dec) {
    var n = Number(v);
    var s = Math.abs(n).toFixed(dec);
    var p = s.split('.');
    p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (n < 0 ? '\u2212' : '') + p.join('.');
  }

  function niceNum(range, round) {
    if (range <= 0) return 1;
    var exp = Math.floor(Math.log(range) / Math.LN10);
    var f = range / Math.pow(10, exp);
    var nf;
    if (round) nf = f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10;
    else nf = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
    return nf * Math.pow(10, exp);
  }

  function scaleFor(d) {
    var pts = d.values.filter(function (v) { return v !== null && v !== undefined && !isNaN(v); });
    if (d.chart_type === 'bar' && d.series && d.series.length) {
      pts = [];
      d.series.forEach(function (s) {
        (s.values || []).forEach(function (v) {
          if (v !== null && v !== undefined && !isNaN(v)) pts.push(v);
        });
      });
      pts.push(0);
    }
    if (d.threshold_value !== null && d.threshold_value !== undefined && d.threshold_mode !== 'none') {
      pts.push(d.threshold_value);
    }
    var lo = Math.min.apply(null, pts), hi = Math.max.apply(null, pts);
    if (hi === lo) { var pad = Math.max(Math.abs(lo) * 0.1, 1); lo -= pad; hi += pad; }
    var step = niceNum(niceNum(hi - lo, false) / 4, true);
    var min = Math.floor(lo / step) * step;
    var max = Math.ceil(hi / step) * step;
    var ticks = [];
    for (var v = min; v <= max + step * 0.5; v += step) ticks.push(Number(v.toFixed(10)));
    return { min: min, max: max, step: step, ticks: ticks };
  }

  function tickDec(step) {
    if (step >= 1) return (Math.abs(step % 1) > 1e-9) ? 1 : 0;
    return Math.min(4, Math.max(0, Math.ceil(-Math.log(step) / Math.LN10)));
  }

  function monthShort(m, sameYear) {
    var y = m.slice(2, 4), mo = String(parseInt(m.slice(5, 7), 10));
    return sameYear ? mo + '\u6708' : y + '/' + mo;
  }
  function monthFull(m) {
    return m.slice(0, 4) + '\u5e74' + parseInt(m.slice(5, 7), 10) + '\u6708';
  }
  function el(tag, attrs, cls) {
    var e = document.createElementNS(NS, tag);
    if (cls) e.setAttribute('class', cls);
    for (var k in attrs) if (attrs.hasOwnProperty(k)) e.setAttribute(k, attrs[k]);
    return e;
  }

  function render(idx) {
    cur = idx;
    tooltip.hidden = true;
    var d = IND[idx];
    tabs.forEach(function (t, i) {
      t.classList.toggle('active', i === idx);
      t.setAttribute('aria-selected', i === idx ? 'true' : 'false');
    });
    infos.forEach(function (n, i) { n.classList.toggle('active', i === idx); });
    rows.forEach(function (r, i) { r.classList.toggle('active', i === idx); });

    var W = Math.max(320, Math.floor(box.clientWidth));
    var narrow = W < 560;
    var H = narrow ? 300 : 380;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    var vals = d.values, months = d.months, n = vals.length;
    var isBar = (d.chart_type === 'bar') && d.series && d.series.length > 0;
    var nums = vals.filter(function (v) { return v !== null && v !== undefined && !isNaN(v); });
    if (isBar) {
      nums = [];
      d.series.forEach(function (s) {
        (s.values || []).forEach(function (v) {
          if (v !== null && v !== undefined && !isNaN(v)) nums.push(v);
        });
      });
    }
    if (!nums.length) {
      geo = { hasSeries: false };
      var PH = 200;
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + PH);
      var msg = el('text', { x: W / 2, y: PH / 2 - 8, 'text-anchor': 'middle' }, 'idx-empty');
      msg.textContent = isJP() ? '月次データは未確認です（現値のみ表示）' : '月度历史数据待核实，仅展示现值';
      svg.appendChild(msg);
      var msg2 = el('text', { x: W / 2, y: PH / 2 + 16, 'text-anchor': 'middle' }, 'idx-empty-sub');
      msg2.textContent = isJP() ? '確認できた月次系列のみグラフ化しています' : '仅绘制已核实到公开来源的月度序列';
      svg.appendChild(msg2);
      return;
    }
    var sc = scaleFor(d);
    var L = narrow ? 46 : 62, R = W - 16, T = 20, B = H - 44;
    var band = (R - L) / n;
    function X(i) { return isBar ? (L + band * (i + 0.5)) : (L + (R - L) * (i / (n - 1))); }
    function Y(v) { return B - (v - sc.min) / (sc.max - sc.min) * (B - T); }
    geo = { hasSeries: true, X: X, Y: Y, L: L, R: R, T: T, B: B, W: W, H: H, band: band, bar: isBar, series: isBar ? d.series : null, vals: vals, months: months, d: d };

    var mode = d.threshold_mode, thr = d.threshold_value;
    var hasThr = thr !== null && thr !== undefined && mode !== 'none';

    if (hasThr) {
      var ty = Y(thr);
      var bandY = (mode === 'lower') ? ty : T;
      var bandH = (mode === 'lower') ? (B - ty) : (ty - T);
      if (bandH > 0 && mode !== 'ref') svg.appendChild(el('rect', { x: L, y: bandY, width: R - L, height: bandH }, 'idx-thr-band'));
    }

    var tdec = tickDec(sc.step);
    sc.ticks.forEach(function (t) {
      var yy = Y(t);
      svg.appendChild(el('line', { x1: L, y1: yy, x2: R, y2: yy }, 'idx-gridline'));
      var tx = el('text', { x: L - 8, y: yy + 4, 'text-anchor': 'end' }, 'idx-ylab');
      tx.textContent = fmt(t, tdec);
      svg.appendChild(tx);
    });

    if (hasThr) {
      var tyy = Y(thr);
      svg.appendChild(el('line', { x1: L, y1: tyy, x2: R, y2: tyy }, 'idx-thr-line'));
      var lab = isJP() ? (d.threshold_short_jp || d.threshold_short) : d.threshold_short;
      if (lab) {
        var lt = el('text', { x: L + 4, y: tyy - 6 }, 'idx-thr-lab');
        var isRef = (mode === 'ref');
        lt.textContent = (isJP()
          ? (isRef ? '\u53c2\u8003\u7dda ' : '\u8b66\u6212\u7dda ')
          : (isRef ? '\u53c2\u8003\u7ebf ' : '\u8b66\u6212\u7ebf ')) + lab;
        svg.appendChild(lt);
      }
    }

    var sameYear = months[0].slice(0, 4) === months[n - 1].slice(0, 4);
    months.forEach(function (m, i) {
      if (narrow && ((n - 1 - i) % 2 === 1)) return;
      var tx = el('text', { x: X(i), y: B + 22, 'text-anchor': 'middle' }, 'idx-xlab');
      tx.textContent = monthShort(m, sameYear);
      svg.appendChild(tx);
    });

    if (isBar) {
      var ns = d.series.length;
      var bw = Math.min(band * (ns > 1 ? 0.34 : 0.5), narrow ? 11 : 22);
      var bgap = Math.max(1.5, bw * 0.2);
      var totW = ns * bw + (ns - 1) * bgap;
      d.series.forEach(function (s, si) {
        (s.values || []).forEach(function (v, i) {
          if (v === null || v === undefined || isNaN(v)) return;
          var x0 = L + band * i + (band - totW) / 2 + si * (bw + bgap);
          var y0 = Y(v);
          var h = Math.max(1.5, B - y0);
          var rect = el('rect', {
            x: x0.toFixed(1), y: y0.toFixed(1), width: bw.toFixed(1), height: h.toFixed(1),
            rx: Math.min(3, bw / 3)
          }, 'idx-bar s' + (si + 1));
          rect.setAttribute('data-m', i);
          rect.setAttribute('data-s', si);
          svg.appendChild(rect);
          if (!narrow) {
            var bl = el('text', { x: (x0 + bw / 2).toFixed(1), y: (y0 - 5).toFixed(1), 'text-anchor': 'middle' }, 'idx-barlab');
            bl.textContent = fmt(v, d.decimals);
            svg.appendChild(bl);
          }
        });
      });
    } else {
    var lineD = '';
    var seg = [];
    vals.forEach(function (v, i) {
      if (v === null || v === undefined || isNaN(v)) {
        if (seg.length) { lineD += (lineD ? ' ' : '') + 'M' + seg.join(' L'); seg = []; }
        return;
      }
      seg.push(X(i).toFixed(1) + ',' + Y(v).toFixed(1));
    });
    if (seg.length) lineD += (lineD ? ' ' : '') + 'M' + seg.join(' L');
    if (lineD) svg.appendChild(el('path', { d: lineD }, 'idx-line'));

    vals.forEach(function (v, i) {
      if (v === null || v === undefined || isNaN(v)) return;
      var isLast = (i === n - 1);
      svg.appendChild(el('circle', {
        cx: X(i), cy: Y(v),
        r: isLast ? (narrow ? 4.5 : 5.2) : (narrow ? 3 : 3.6)
      }, isLast ? 'idx-pt-last' : 'idx-pt'));
    });

    if (!narrow) {
      vals.forEach(function (v, i) {
        if (v === null || v === undefined || isNaN(v)) return;
        var px = X(i), py = Y(v);
        var below = (py - 12) < (T + 10);
        var anchor = (i === 0) ? 'start' : (i === n - 1) ? 'end' : 'middle';
        var tx = el('text', {
          x: px, y: below ? py + 20 : py - 11, 'text-anchor': anchor
        }, 'idx-plab');
        tx.textContent = fmt(v, d.decimals);
        svg.appendChild(tx);
      });
    }
    }

    var hline = el('line', { x1: 0, y1: T, x2: 0, y2: B }, 'idx-hover-line');
    hline.setAttribute('id', 'idxHoverLine');
    hline.style.display = 'none';
    svg.appendChild(hline);
    var hdot = el('circle', { cx: 0, cy: 0, r: 6.5 }, 'idx-hover-dot');
    hdot.setAttribute('id', 'idxHoverDot');
    hdot.style.display = 'none';
    svg.appendChild(hdot);
  }

  function showBar(i) {
    var d = geo.d, m = geo.months[i], jp = isJP();
    var px = geo.X(i);
    var hl = svg.querySelector('#idxHoverLine'), hd = svg.querySelector('#idxHoverDot');
    if (hl) { hl.setAttribute('x1', px); hl.setAttribute('x2', px); hl.style.display = ''; }
    if (hd) hd.style.display = 'none';
    var html = '<div class="idx-tt-month">' + monthFull(m) + '</div>';
    var hiV = null;
    d.series.forEach(function (s, si) {
      var v = (s.values || [])[i];
      var has = v !== null && v !== undefined && !isNaN(v);
      var name = jp ? (s.short_jp || s.name_jp || '') : (s.short_cn || s.name_cn || '');
      var cell = has ? (fmt(v, d.decimals) + (d.chart_unit || '')) : '—';
      var diffTxt = '';
      if (has && i > 0) {
        var pv = (s.values || [])[i - 1];
        if (pv !== null && pv !== undefined && !isNaN(pv)) {
          var df = v - pv;
          if (Math.abs(df) > 1e-9) {
            diffTxt = '<em class="idx-tt-diff">' + (df > 0 ? '+' : '') + fmt(df, d.decimals) + (d.diff_unit || d.chart_unit || '') + '</em>';
          }
        }
      }
      if (has && (hiV === null || v > hiV)) hiV = v;
      html += '<div class="idx-tt-row"><span><i class="idx-tt-chip s' + (si + 1) + '"></i>' + name + '</span><b>' + cell + diffTxt + '</b></div>';
    });
    if (hiV !== null && d.threshold_value !== null && d.threshold_value !== undefined && d.threshold_mode !== 'none') {
      var thr = d.threshold_value, gap, reached = false;
      if (d.threshold_mode === 'lower') { gap = hiV - thr; reached = gap <= 0; }
      else if (d.threshold_mode === 'upper') { gap = thr - hiV; reached = gap <= 0; }
      if (d.threshold_mode === 'ref') {
        html += '<div class="idx-tt-row"><span>' + (jp ? '\u53c2\u8003\u7dda' : '\u53c2\u8003\u7ebf') + '</span><b>'
              + (jp ? (d.threshold_short_jp || d.threshold_short) : d.threshold_short) + '</b></div>';
      } else {
        html += '<div class="idx-tt-row"><span>' + (jp ? '\u8b66\u6212\u7dda\u307e\u3067' : '\u8ddd\u8b66\u6212\u7ebf') + '</span><b>'
              + (reached ? (jp ? '\u5230\u9054' : '\u5df2\u89e6\u53ca') : fmt(Math.abs(gap), d.decimals) + (d.diff_unit || d.chart_unit || ''))
              + '</b></div>';
      }
    }
    tooltip.innerHTML = html;
    tooltip.hidden = false;
    var boxRectB = box.getBoundingClientRect();
    var svgRectB = svg.getBoundingClientRect();
    var pxPixB = svgRectB.left - boxRectB.left + px * (svgRectB.width / geo.W);
    var pyPixB = svgRectB.top - boxRectB.top + geo.T * (svgRectB.height / geo.H);
    var twB = tooltip.offsetWidth, thB = tooltip.offsetHeight;
    var leftB = pxPixB + 14;
    if (leftB + twB > boxRectB.width - 4) leftB = pxPixB - twB - 14;
    if (leftB < 4) leftB = 4;
    var topB = pyPixB - thB - 8;
    if (topB < 4) topB = pyPixB + 16;
    if (topB + thB > boxRectB.height - 4) topB = boxRectB.height - thB - 4;
    tooltip.style.left = leftB + 'px';
    tooltip.style.top = topB + 'px';
  }

  function showAt(i) {
    if (!geo || !geo.hasSeries || i < 0 || i >= geo.vals.length) return;
    if (geo.bar) { showBar(i); return; }
    var d = geo.d, v = geo.vals[i], m = geo.months[i];
    var missing = (v === null || v === undefined || isNaN(v));
    var px = geo.X(i), py = missing ? geo.B : geo.Y(v);
    var hl = svg.querySelector('#idxHoverLine'), hd = svg.querySelector('#idxHoverDot');
    if (hl) { hl.setAttribute('x1', px); hl.setAttribute('x2', px); hl.style.display = ''; }
    if (hd) { hd.setAttribute('cx', px); hd.setAttribute('cy', py); hd.style.display = ''; }

    var jp = isJP();
    var html = '<div class="idx-tt-month">' + monthFull(m) + '</div>';
    if (missing) {
      html += '<div class="idx-tt-val">—</div>';
      html += '<div class="idx-tt-row"><span>' + (jp ? '状態' : '状态') + '</span><b>' + (jp ? '月次未確認' : '该月未核实') + '</b></div>';
      tooltip.innerHTML = html;
      tooltip.hidden = false;
      var boxRect0 = box.getBoundingClientRect();
      var svgRect0 = svg.getBoundingClientRect();
      var pxPix0 = svgRect0.left - boxRect0.left + px * (svgRect0.width / geo.W);
      var pyPix0 = svgRect0.top - boxRect0.top + py * (svgRect0.height / geo.H);
      var tw0 = tooltip.offsetWidth, th0 = tooltip.offsetHeight;
      var left0 = pxPix0 + 14;
      if (left0 + tw0 > boxRect0.width - 4) left0 = pxPix0 - tw0 - 14;
      if (left0 < 4) left0 = 4;
      var top0 = pyPix0 - th0 - 12;
      if (top0 < 4) top0 = pyPix0 + 16;
      tooltip.style.left = left0 + 'px';
      tooltip.style.top = top0 + 'px';
      return;
    }
    html += '<div class="idx-tt-val">' + fmt(v, d.decimals) + '<span>' + (d.chart_unit || '') + '</span></div>';
    if (i > 0 && geo.vals[i - 1] !== null && geo.vals[i - 1] !== undefined) {
      var diff = v - geo.vals[i - 1];
      var sign = diff > 0 ? '+' : '';
      var du = d.diff_unit || d.chart_unit || '';
      html += '<div class="idx-tt-row"><span>' + (jp ? '\u524d\u6708\u6bd4' : '\u8f83\u4e0a\u6708') + '</span><b>'
            + (diff === 0 ? '0' : sign + fmt(diff, d.decimals)) + du + '</b></div>';
    }
    if (d.threshold_value !== null && d.threshold_value !== undefined && d.threshold_mode !== 'none') {
      var thr = d.threshold_value, gap, reached = false;
      if (d.threshold_mode === 'lower') { gap = v - thr; reached = gap <= 0; }
      else if (d.threshold_mode === 'upper') { gap = thr - v; reached = gap <= 0; }
      if (d.threshold_mode === 'ref') {
        html += '<div class="idx-tt-row"><span>' + (jp ? '\u53c2\u8003\u7dda' : '\u53c2\u8003\u7ebf') + '</span><b>'
              + (jp ? (d.threshold_short_jp || d.threshold_short) : d.threshold_short) + '</b></div>';
      } else {
        html += '<div class="idx-tt-row"><span>' + (jp ? '\u8b66\u6212\u7dda\u307e\u3067' : '\u8ddd\u8b66\u6212\u7ebf') + '</span><b>'
              + (reached ? (jp ? '\u5230\u9054' : '\u5df2\u89e6\u53ca') : fmt(Math.abs(gap), d.decimals) + (d.diff_unit || d.chart_unit || ''))
              + '</b></div>';
      }
    }
    tooltip.innerHTML = html;
    tooltip.hidden = false;

    var boxRect = box.getBoundingClientRect();
    var svgRect = svg.getBoundingClientRect();
    var pxPix = svgRect.left - boxRect.left + px * (svgRect.width / geo.W);
    var pyPix = svgRect.top - boxRect.top + py * (svgRect.height / geo.H);
    var tw = tooltip.offsetWidth, th = tooltip.offsetHeight;
    var left = pxPix + 14;
    if (left + tw > boxRect.width - 4) left = pxPix - tw - 14;
    if (left < 4) left = 4;
    var top = pyPix - th - 12;
    if (top < 4) top = pyPix + 16;
    if (top + th > boxRect.height - 4) top = boxRect.height - th - 4;
    tooltip.style.left = left + 'px';
    tooltip.style.top = top + 'px';
  }

  function hideHover() {
    var hl = svg.querySelector('#idxHoverLine'), hd = svg.querySelector('#idxHoverDot');
    if (hl) hl.style.display = 'none';
    if (hd) hd.style.display = 'none';
    tooltip.hidden = true;
  }

  function idxFromEvent(e) {
    if (!geo) return -1;
    var rect = svg.getBoundingClientRect();
    var x = (e.clientX - rect.left) * (geo.W / rect.width);
    var n = geo.vals.length;
    var i;
    if (geo.bar) {
      i = Math.floor((x - geo.L) / geo.band);
    } else {
      i = Math.round((x - geo.L) / (geo.R - geo.L) * (n - 1));
    }
    if (i < 0) i = 0;
    if (i > n - 1) i = n - 1;
    return i;
  }

  svg.addEventListener('pointermove', function (e) { showAt(idxFromEvent(e)); });
  svg.addEventListener('pointerdown', function (e) { showAt(idxFromEvent(e)); });
  svg.addEventListener('pointerleave', hideHover);

  function select(i, scroll) {
    render(i);
    if (scroll) {
      var panel = document.getElementById('idxPanel');
      if (panel && panel.scrollIntoView) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }
  tabs.forEach(function (t) {
    t.addEventListener('click', function () {
      select(parseInt(t.getAttribute('data-idx'), 10), false);
    });
  });
  rows.forEach(function (r) {
    r.addEventListener('click', function () {
      select(parseInt(r.getAttribute('data-idx'), 10), true);
    });
    r.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        select(parseInt(r.getAttribute('data-idx'), 10), true);
      }
    });
  });

  var rt;
  window.addEventListener('resize', function () {
    clearTimeout(rt);
    rt = setTimeout(function () { render(cur); }, 150);
  });

  var lastJP = isJP();
  new MutationObserver(function () {
    if (isJP() !== lastJP) { lastJP = isJP(); render(cur); }
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });

  render(0);
})();'''


def render_page(data, base_css):
    """独立页面 indices.html（沿用主页设计令牌与顶栏/页脚）。"""
    dash = render_dashboard(data)
    upd_cn = data.get('updated_cn', '')
    upd_jp = data.get('updated_jp', upd_cn)
    title_cn = data.get('title_cn', '指数监测仪表盘')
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
  --idx-s1: #1f5fa8; --idx-s2: #d98a00;
}
html.theme-dark {
  --st-safe: #3ecf9a; --st-safe-bg: rgba(62,207,154,.14);
  --st-watch: #f0b24a; --st-watch-bg: rgba(240,178,74,.16);
  --st-alert: #f2685e; --st-alert-bg: rgba(242,104,94,.16);
  --idx-up: #f2685e; --idx-down: #3ecf9a;
  --idx-s1: #6aa9e8; --idx-s2: #f0b24a;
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

/* 标题区 / 状态图例 */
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

/* 汇总表（行可点击切换） */
.idx-table-wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow-sm); -webkit-overflow-scrolling: touch; }
.idx-table { width: 100%; border-collapse: collapse; min-width: 620px; font-size: 13px; }
.idx-table th { text-align: left; padding: 13px 16px 11px; font-size: 10.5px; font-weight: 800; letter-spacing: 1.2px; text-transform: uppercase; color: var(--ink-4); border-bottom: 2px solid var(--ink); white-space: nowrap; background: var(--surface); }
.idx-table td { padding: 11px 16px; border-bottom: 1px solid var(--line); color: var(--ink-2); vertical-align: middle; line-height: 1.6; }
.idx-table tbody tr:last-child td { border-bottom: 0; }
.idx-table tbody tr { transition: background .12s; }
.idx-table tbody tr:hover { background: #f3f8ff; }
.idx-table tbody tr.idx-row { cursor: pointer; }
.idx-table tbody tr.idx-row.active { background: #e9f3ff; box-shadow: inset 3px 0 0 var(--accent); }
.idx-table tbody tr.idx-row:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
html.theme-dark .idx-table tbody tr:hover { background: #14304e; }
html.theme-dark .idx-table tbody tr.idx-row.active { background: #17334f; }
.idx-td-rank { width: 38px; font-weight: 800; color: var(--ink-4); font-variant-numeric: tabular-nums; }
.idx-td-name { font-weight: 700; color: var(--ink); min-width: 190px; }
.idx-td-cur { font-weight: 800; color: var(--ink); white-space: nowrap; font-variant-numeric: tabular-nums; }
.idx-td-thr { white-space: nowrap; }
.idx-td-src { color: var(--ink-3); white-space: nowrap; font-size: 12px; }
.idx-st-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 8px; vertical-align: 1px; background: var(--st, var(--accent)); }

/* 大趋势图面板 */
.idx-panel { margin-top: 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow-sm); padding: 16px 18px 14px; scroll-margin-top: 70px; }
.idx-tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.idx-tab { display: inline-flex; align-items: center; gap: 6px; background: transparent; border: 1px solid var(--line); color: var(--ink-2); font-family: inherit; font-size: 12px; font-weight: 700; padding: 6px 11px; border-radius: 999px; cursor: pointer; line-height: 1.2; transition: background .15s, border-color .15s, color .15s; }
.idx-tab:hover { border-color: var(--accent-2); color: var(--ink); }
.idx-tab.active { background: var(--accent); border-color: var(--accent); color: #fff; }
.idx-tab-rank { font-size: 10px; font-weight: 800; opacity: .7; font-variant-numeric: tabular-nums; }
.idx-tab-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--st, var(--accent)); flex: 0 0 auto; }
.idx-tab.active .idx-tab-dot { background: #fff; opacity: .9; }
html.theme-dark .idx-tab.active { color: #04121f; }
html.theme-dark .idx-tab.active .idx-tab-dot { background: #04121f; }

.idx-infos { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
.idx-info { display: none; }
.idx-info.active { display: block; }
.idx-info-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 8px 18px; flex-wrap: wrap; }
.idx-info-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
.idx-info-title .idx-rank { font-size: 11px; font-weight: 800; color: var(--ink-4); font-variant-numeric: tabular-nums; }
.idx-info-title .idx-name { font-size: 16px; font-weight: 800; color: var(--ink); line-height: 1.4; }
.idx-status { flex: 0 0 auto; font-size: 10px; font-weight: 800; letter-spacing: .5px; padding: 3px 9px; border-radius: 999px; color: var(--st); background: var(--st-bg); white-space: nowrap; }
.idx-info-now { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.idx-val { font-size: 30px; font-weight: 800; color: var(--ink); line-height: 1.15; letter-spacing: -.5px; font-variant-numeric: tabular-nums; }
.idx-delta { font-size: 11.5px; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.idx-delta.up { color: var(--idx-up); background: var(--st-alert-bg); }
.idx-delta.down { color: var(--idx-down); background: var(--st-safe-bg); }
.idx-delta.flat { color: var(--ink-3); background: var(--line); }
.idx-info-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 8px; font-size: 12px; font-weight: 700; color: var(--ink-3); line-height: 1.6; }
.idx-info-meta .idx-gap { color: var(--st); font-weight: 800; }
.idx-dstatus { font-weight: 800; font-size: 11px; padding: 1px 8px; border-radius: 999px; border: 1px solid transparent; }
.idx-dstatus.ds-verified { color: var(--st-safe); background: var(--st-safe-bg); }
.idx-dstatus.ds-partial { color: var(--st-watch); background: var(--st-watch-bg); }
.idx-dstatus.ds-pending { color: var(--st-alert); background: var(--st-alert-bg); }
.idx-srcnote { margin-top: 4px; font-size: 11px; color: var(--ink-4); line-height: 1.65; }
.idx-memo { margin-top: 8px; font-size: 12.5px; color: var(--ink-2); line-height: 1.75; }

.idx-chartbox { position: relative; margin-top: 6px; }
.idx-bigchart { display: block; width: 100%; height: auto; overflow: visible; touch-action: pan-y; }
.idx-bigchart .idx-gridline { stroke: var(--line); stroke-width: 1; }
.idx-bigchart .idx-ylab { fill: var(--ink-4); font-size: 11px; font-weight: 700; font-variant-numeric: tabular-nums; }
.idx-bigchart .idx-xlab { fill: var(--ink-3); font-size: 11px; font-weight: 700; }
.idx-bigchart .idx-thr-band { fill: var(--st-alert); opacity: .05; }
.idx-bigchart .idx-thr-line { stroke: var(--st-alert); stroke-width: 1.4; stroke-dasharray: 5 5; opacity: .85; }
.idx-bigchart .idx-thr-lab { fill: var(--st-alert); font-size: 11px; font-weight: 800; }
.idx-bigchart .idx-area { fill: var(--accent); opacity: .10; }
.idx-bigchart .idx-line { fill: none; stroke: var(--accent); stroke-width: 2.8; stroke-linejoin: round; stroke-linecap: round; }
.idx-bigchart .idx-pt { fill: var(--accent); stroke: var(--surface); stroke-width: 2; }
.idx-bigchart .idx-pt-last { fill: var(--accent); stroke: var(--surface); stroke-width: 2.5; }
.idx-bigchart .idx-empty { fill: var(--ink-3); font-size: 14px; font-weight: 800; }
.idx-bigchart .idx-empty-sub { fill: var(--ink-4); font-size: 11.5px; font-weight: 600; }
.idx-bigchart .idx-plab { fill: var(--ink-2); font-size: 10.5px; font-weight: 800; font-variant-numeric: tabular-nums; paint-order: stroke; stroke: var(--surface); stroke-width: 3px; stroke-linejoin: round; }
.idx-bigchart .idx-hover-line { stroke: var(--ink-3); stroke-width: 1; stroke-dasharray: 3 3; opacity: .75; }
.idx-bigchart .idx-hover-dot { fill: var(--accent); stroke: var(--surface); stroke-width: 2.5; }
.idx-bigchart .idx-bar { stroke: none; }
.idx-bigchart .idx-bar.s1 { fill: var(--idx-s1); }
.idx-bigchart .idx-bar.s2 { fill: var(--idx-s2); }
.idx-bigchart .idx-bar.s1.hi, .idx-bigchart .idx-bar.s2.hi { opacity: 1; }
.idx-bigchart .idx-barlab { fill: var(--ink-2); font-size: 9.5px; font-weight: 700; font-variant-numeric: tabular-nums; paint-order: stroke; stroke: var(--surface); stroke-width: 2.5px; stroke-linejoin: round; }
.idx-sleg-row { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 8px; }
.idx-sleg { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 700; color: var(--ink-2); }
.idx-sleg-chip { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
.idx-sleg-chip.s1 { background: var(--idx-s1); }
.idx-sleg-chip.s2 { background: var(--idx-s2); }
.idx-tt-chip { width: 9px; height: 9px; border-radius: 2px; display: inline-block; margin-right: 5px; vertical-align: middle; }
.idx-tt-chip.s1 { background: #6aa9e8; }
.idx-tt-chip.s2 { background: #f0b24a; }

.idx-tooltip { position: absolute; z-index: 5; pointer-events: none; background: #0e2740; color: #eaf2fb; border-radius: 12px; padding: 9px 12px; font-size: 12px; line-height: 1.55; box-shadow: 0 10px 26px rgba(3,10,20,.28); min-width: 132px; max-width: 240px; }
.idx-tooltip[hidden] { display: none; }
html.theme-dark .idx-tooltip { border: 1px solid #25507a; }
.idx-tt-month { font-size: 11px; font-weight: 700; color: #9fc4e8; letter-spacing: .5px; }
.idx-tt-val { font-size: 20px; font-weight: 800; line-height: 1.25; margin: 1px 0 3px; font-variant-numeric: tabular-nums; }
.idx-tt-val span { font-size: 11px; font-weight: 700; margin-left: 3px; opacity: .8; }
.idx-tt-row { display: flex; justify-content: space-between; gap: 12px; font-size: 11px; color: #b9d2ea; }
.idx-tt-row b { color: #fff; font-weight: 800; }
.idx-tt-diff { font-style: normal; font-weight: 700; font-size: 10px; opacity: .78; margin-left: 5px; }

.idx-chart-legend { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 18px; margin-top: 8px; padding-top: 10px; border-top: 1px dashed var(--line); font-size: 11px; font-weight: 700; color: var(--ink-3); }
.idx-lg { display: inline-flex; align-items: center; gap: 6px; }
.idx-lg-line { display: inline-block; width: 18px; height: 0; border-top: 3px solid var(--accent); border-radius: 2px; }
.idx-lg-dash { display: inline-block; width: 18px; height: 0; border-top: 2px dashed var(--st-alert); }
.idx-lg-hint { margin-left: auto; color: var(--ink-4); font-weight: 600; }

.idx-insight { margin-top: 16px; display: flex; align-items: center; justify-content: center; background: #0e2740; color: #eaf2fb; border-radius: 16px; padding: 18px 20px; font-size: 14px; line-height: 1.8; }
html.theme-dark .idx-insight { border: 1px solid #25507a; }
.idx-insight-line { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: .3px; text-align: center; }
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
@media (max-width: 640px) {
  .idx-entry { flex-direction: column; align-items: flex-start; padding: 20px 18px; border-radius: 18px; }
  .idx-entry-right { flex-direction: row; align-items: center; gap: 12px; }
  .idx-ring { width: 64px; height: 64px; }
  .idx-ring-num { font-size: 22px; }
  .idx-title { font-size: 19px; }
  .idx-table th, .idx-table td { padding: 10px 12px; }
  .idx-panel { padding: 13px 12px 12px; }
  .idx-val { font-size: 25px; }
  .idx-lg-hint { margin-left: 0; flex: 1 1 100%; }
  .idx-insight { padding: 13px 14px; font-size: 13px; }
}
'''


def _extract_base_css(index_html):
    m = re.search(r'<style>(.*?)</style>', index_html, re.S)
    return m.group(1) if m else ''


def inject_homepage(index_html, entry_html, css_block):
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

    print('[OK] indices.html 已生成（%d 个指标 / 大趋势图 + 可点击表）' % len(data['indicators']))
    print('[OK] index.html 入口卡片已更新（%d 字符）' % len(new_index))


if __name__ == '__main__':
    main()
