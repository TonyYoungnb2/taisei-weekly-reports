#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_map.py — 生成房地产情报平台地图页（Phase 0.5）。
纯静态：把 data/projects.json 内联进 HTML，本地 vendor Leaflet + GSI 国土地理院瓦片。
零后端、零 API key、国内/微信可开（不引 CDN 外链）。
用法: python build_map.py  -> 写入 map.html
"""
import io, os, json, sys
import _analytics as _an
import _theme

BASE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.join(BASE, 'data', 'projects.json')
NEWS_DIR = os.path.join(BASE, 'data', 'news')
OUT = os.path.join(BASE, 'map.html')


def load_news():
    news = []
    if not os.path.isdir(NEWS_DIR):
        return news
    for root, _, fnames in os.walk(NEWS_DIR):
        for fn in fnames:
            if not fn.endswith('.json'):
                continue
            try:
                d = json.load(io.open(os.path.join(root, fn), encoding='utf-8'))
            except Exception:
                continue
            if isinstance(d, list):
                news.extend(d)
            elif isinstance(d, dict) and 'news' in d:
                news.extend(d['news'])
    return news


def load_projects():
    return json.load(io.open(PROJ, encoding='utf-8'))


def region_stats(projects):
    """按 city 聚合区域开发热度。

    圆的大小 = 项目总数；颜色 = 加权开发热度。
    完工权重低（0.35），开发中 1.0，规划/計画 0.85 —— 让热度反映
    "哪里正在发生开发"，而不是单纯"哪里项目多"。
    中心点取该区域所有已定位项目坐标的均值（代用坐标本身即为区中心，聚合合理）。
    """
    groups = {}
    for p in projects:
        name = p.get('city') or '未分类'
        st = p.get('status') or ''
        w = 0.35 if st == '完工' else (0.85 if st in ('规划', '計画') else 1.0)
        g = groups.setdefault(name, {
            'name': name, 'count': 0, 'score': 0.0,
            'done': 0, 'active': 0, 'lat': 0.0, 'lng': 0.0,
        })
        g['count'] += 1
        g['score'] += w
        g['done' if st == '完工' else 'active'] += 1
        g['lat'] += p['latitude']
        g['lng'] += p['longitude']
    out = []
    for g in groups.values():
        n = g['count']
        out.append({
            'name': g['name'], 'count': n, 'score': round(g['score'], 2),
            'done': g['done'], 'active': g['active'],
            'lat': round(g['lat'] / n, 6), 'lng': round(g['lng'] / n, 6),
        })
    return sorted(out, key=lambda x: -x['score'])


def build_html():
    data = load_projects()
    projects = [p for p in data.get('projects', []) if p.get('latitude') and p.get('longitude')]
    regions = region_stats(projects)
    news = load_news()
    # 内联数据（避免跨文件加载 / 404）
    inline = json.dumps(projects, ensure_ascii=False)
    regions_inline = json.dumps(regions, ensure_ascii=False)
    news_inline = json.dumps(news, ensure_ascii=False)

    # 仅供 Pagefind 索引的隐藏文本（项目名/别名/开发商/地区）
    _dump = ['<div id="pf-index-dump" aria-hidden="true">']
    for p in projects:
        _bits = [p.get('name', ''), p.get('developer', ''), p.get('prefecture', ''), p.get('category', '')]
        _bits += list(p.get('aliases', []) or [])
        _txt = ' '.join([b for b in _bits if b])
        if _txt:
            _dump.append('<span>%s</span>' % _txt.replace('<', '&lt;').replace('>', '&gt;'))
    _dump.append('</div>')
    indexable_projects = ''.join(_dump)
    lats = [p['latitude'] for p in projects]
    lngs = [p['longitude'] for p in projects]
    # 计算所有点的边界，用于载入时自适应框选（fitBounds）
    if lats:
        min_lat, max_lat = min(lats), max(lats)
        min_lng, max_lng = min(lngs), max(lngs)
        center = [(min_lat + max_lat) / 2, (min_lng + max_lng) / 2]
        bounds = '[[%s, %s], [%s, %s]]' % (min_lat, min_lng, max_lat, max_lng)
    else:
        center = [36.5, 138.5]
        bounds = 'null'
    zoom = 5

    return '''<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>大誠 · 東京不動產情報地図</title>
<link rel="stylesheet" href="vendor/leaflet/leaflet.css">
<link rel="stylesheet" href="/pagefind/pagefind-ui.css">
<style>__THEME_TOKENS__
  .pf-search{position:relative;z-index:30;max-width:340px;margin:8px 16px 4px auto;padding:0 4px;}
  .pf-search .pagefind-ui{--pagefind-ui-scale:0.82;--pagefind-ui-primary:#0f3460;--pagefind-ui-text:#1a1a2e;--pagefind-ui-background:#ffffff;--pagefind-ui-border:#d7dce5;--pagefind-ui-tag:#eef1f7;--pagefind-ui-border-width:1px;--pagefind-ui-border-radius:10px;--pagefind-ui-font:inherit;}
  .pf-search .pagefind-ui__drawer{position:relative;z-index:31;}
  @media (max-width:640px){.pf-search{max-width:none;margin:8px 12px 8px;}}
  #pf-index-dump{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;}
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }
  #top { position: sticky; top: 0; z-index: 1000; background: #0b3d91; color: #fff; padding: 12px 16px;
         display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  #top h1 { font-size: 17px; margin: 0; font-weight: 600; min-width: 0; overflow: hidden;
            text-overflow: ellipsis; white-space: nowrap; }
  #top .meta { font-size: 12px; opacity: .85; flex: 0 0 auto; white-space: nowrap; }
  #top .t-left { display: flex; align-items: center; gap: 12px; min-width: 0; }
  #top .home-btn { flex: 0 0 auto; background: rgba(255,255,255,.16); color: #fff; text-decoration: none;
                   font-size: 12px; font-weight: 700; letter-spacing: 1px; padding: 5px 12px;
                   border-radius: 8px; white-space: nowrap; }
  #top .home-btn:hover { background: rgba(255,255,255,.3); }
  @media (max-width: 640px) {
    #top { padding: 8px 12px; }
    #top h1 { font-size: 14px; }
    #top .meta { display: none; }
    #map { height: calc(100vh - 45px); }
  }
  #map { height: calc(100vh - 52px); width: 100%; }
  .leaflet-popup-content { font-size: 13px; line-height: 1.55; }
  .leaflet-popup-content b { font-size: 14px; color: #0b3d91; }
  .pop-news { margin-top: 6px; }
  .pop-news a { color: #0b3d91; text-decoration: none; }
  .pop-news a:hover { text-decoration: underline; }
  /* 水滴地图针（teardrop pin）：经典地图标记形态，白描边 + 淡投影，针尖对准坐标
     状态色：完工=青绿(teal) #0d9488 / 未完工=紫罗兰(violet) #7c3aed
     —— 均非东京地铁线路色（绿=千代田线、橙=银座线），且色盲可区分 */
  .proj-pin { background: none; border: none; box-shadow: none; }
  .proj-pin .pin-inner {
    position: absolute; left: 50%; top: 50%; width: 70.7%; height: 70.7%;
    transform: translate(-50%,-50%) rotate(-45deg);
    background: #7c3aed; border: 2px solid #fff; box-sizing: border-box;
    border-radius: 50% 50% 50% 0;
    box-shadow: 0 2px 4px rgba(0,0,0,0.35);
    display: flex; align-items: center; justify-content: center;
    transition: transform .12s ease;
  }
  .proj-pin .pin-dot { width: 32%; height: 32%; background: #fff; border-radius: 50%; }
  .proj-pin.st-done   .pin-inner { background: #0d9488; }
  .proj-pin.st-undone .pin-inner { background: #7c3aed; }
  .proj-pin:hover .pin-inner { transform: translate(-50%,-50%) rotate(-45deg) scale(1.15); }


  
  .proj-halo { display: none; }
  #legend { background:rgba(255,255,255,.92); border:1px solid #e3e8f2; border-radius:8px; padding:8px 10px; font-size:11px; line-height:1.8; color:#1a2233; box-shadow:0 2px 8px rgba(0,0,0,.12); }
  #legend .row { display:flex; align-items:center; gap:6px; }
  #legend .dot { width:10px; height:10px; display:inline-block; box-sizing:border-box; border:1.5px solid #fff; border-radius:50% 50% 50% 0; transform:rotate(-45deg); box-shadow:0 1px 2px rgba(0,0,0,.25); }
  #legend .d-done   { background:#0d9488; border-color:#fff; }
  #legend .d-undone { background:#7c3aed; border-color:#fff; }
  #legend .heat-row { display:flex; align-items:center; gap:7px; }
  #legend .heat-sw { width:13px; height:13px; border-radius:50%; border:1px solid rgba(0,0,0,.15); flex:none; }
  #legend .heat-note { opacity:.75; font-size:10px; margin-top:4px; line-height:1.5; }
  #heatBtn.on { background:#D85A30; color:#fff; border-color:#D85A30; }
  .heat-circle { cursor:pointer; }
  #sidePanel { position:fixed; top:var(--toph,56px); right:0; bottom:0; width:340px; z-index:950;
    background:var(--surface); border-left:1px solid var(--line); display:none;
    flex-direction:column; box-shadow:-4px 0 16px rgba(0,0,0,.1); }
  #sidePanel.open { display:flex; }
  .sp-head { display:flex; justify-content:space-between; align-items:center; padding:14px 16px 8px; }
  .sp-title { font-size:15px; font-weight:700; color:var(--ink); }
  .sp-close { background:none; border:none; font-size:20px; color:var(--ink-3); cursor:pointer; line-height:1; padding:0 4px; }
  .sp-stat { font-size:11px; color:var(--ink-3); padding:0 16px 10px; }
  .sp-filters { display:flex; gap:5px; padding:0 16px 10px; }
  .sp-filters button { font-size:11px; padding:3px 9px; border-radius:6px; border:0.5px solid var(--line-2);
    background:transparent; color:var(--ink-2); cursor:pointer; }
  .sp-filters button.on { background:var(--accent); color:#fff; border-color:var(--accent); }
  .sp-list { flex:1; overflow-y:auto; padding:0 8px 12px; }
  .sp-item { padding:9px 8px; border-bottom:0.5px solid var(--line); cursor:pointer; border-radius:6px; }
  .sp-item:hover { background:var(--paper); }
  .sp-nm { font-size:12px; color:var(--ink); line-height:1.4; font-weight:600; }
  .sp-meta { font-size:11px; color:var(--ink-3); margin-top:4px; }
  .sp-tag { display:inline-block; font-size:10px; padding:1px 5px; border-radius:4px; margin-right:5px; }
  .sp-tag.t-done { background:#E1F5EE; color:#0F6E56; }
  .sp-tag.t-active { background:#E6F1FB; color:#185FA5; }
  .sp-tag.t-plan { background:#FAEEDA; color:#854F0B; }
  @media (max-width:640px){#sidePanel{top:auto;left:0;width:100%;height:62vh;border-left:none;border-top:1px solid var(--line);}}
  .proj-label { background: rgba(11,61,145,.9); color:#fff; border:none; border-radius:4px;
    padding:1px 6px; font-size:11px; font-weight:600; white-space:nowrap; box-shadow:0 1px 3px rgba(0,0,0,.3); }
  .proj-label::before { display:none; }
  #zoomhint { position:absolute; right:10px; bottom:10px; z-index:1000; background:rgba(0,0,0,.55);
              color:#fff; font-size:11px; padding:5px 9px; border-radius:6px; }
  #empty { position: absolute; inset: var(--toph, 56px) 0 0 0; display: flex; align-items: center; justify-content: center;
           color: #888; font-size: 14px; }
__RESKIN__
</style>
</head>
<body>
__NAV__
<div id="map" data-pagefind-body>__INDEXABLE_PROJECTS__</div>
<div id="empty" style="display:none">暂无已定位的项目</div>
<div class="pf-search" data-pagefind-ignore>
  <div id="pfsearch"></div>
</div>
<script src="/pagefind/pagefind-ui.js"></script>
<script>
  window.addEventListener("DOMContentLoaded", function () {
    new PagefindUI({ element: "#pfsearch", showSubResults: true });
  });
</script>
<script src="vendor/leaflet/leaflet.js"></script>
<script>
var PROJECTS = __DATA__;
var NEWS = __NEWS__;
var REGIONS = __REGIONS__;
var map = L.map('map').setView([__CENTER__], __ZOOM__);
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/std/{z}/{x}/{y}.png', {
  attribution: '© 国土地理院',
  maxZoom: 18
}).addTo(map);

// 载入时自适应框选所有项目（而不是死盯日本中心）
var BOUNDS = __BOUNDS__;
if (BOUNDS) { map.fitBounds(BOUNDS, { padding: [40, 40] }); }

if (!PROJECTS.length) {
  document.getElementById('empty').style.display = 'flex';
}

// 仅两状态：完工=done / 未完工=undone
function doneKey(p){ return (p.status==='完工') ? 'done' : 'undone'; }
// 水滴针尺寸随缩放放大：zoom 越大针越大（修复“放大后针变小”的观感）
function pinSize(zoom) {
  var s = 22 + (zoom - 5) * 2.0;            // 针高随缩放增大
  if (s < 18) s = 18;
  if (s > 56) s = 56;
  return s;
}
// 水滴针图标 HTML（teardrop：方形圆角旋转45°，底部尖端对准坐标）
function pinHtml() { return '<div class="pin-inner"><div class="pin-dot"></div></div>'; }

var markers = [];
var pinLayer = L.layerGroup().addTo(map);
PROJECTS.forEach(function(p) {
  var z0 = map.getZoom();
  var s = pinSize(z0);
  var dot = L.divIcon({ className: 'proj-pin st-' + doneKey(p),
    html: pinHtml(),
    iconSize: [s, s], iconAnchor: [s/2, s] });
  var mk = L.marker([p.latitude, p.longitude], { icon: dot }).addTo(pinLayer);
  // 关联新闻：弹窗列出（至多3条）
  var news = (typeof NEWS !== 'undefined' ? NEWS : []).filter(function(n){ return n.project_id === p.id; })
    .sort(function(a,b){ return (b.publish_date||'').localeCompare(a.publish_date||''); });
  var newsHtml = news.length ? news.slice(0,3).map(function(n){
      var link = n.url ? ' <a href="' + n.url + '" target="_blank" rel="noopener">[' + (n.url_text || '链接') + ']</a>' : '';
      return '・' + n.title + link;
    }).join('<br>') : '(暂无关联新闻)';
  var html = '<b>' + p.name + '</b><br>' +
    '开发商: ' + (p.developer || '-') + '<br>' +
    '类型: ' + (p.category || '-') + ' ／ 状态: ' + (p.status || '-') + '<br>' +
    '地区: ' + [p.prefecture, p.city, p.district].filter(Boolean).join(' ') + '<br>' +
    '引用: ' + (p.source_name || '-') + (p.source_url ? ' <a href="' + p.source_url + '" target="_blank" rel="noopener">[リンク]</a>' : '') + '<br>' +
    '<div class="pop-news">相关新闻 (' + news.length + ' 篇):<br>' + newsHtml + '</div>';
  mk.bindPopup(html);
  // 悬停显示项目名标签
  var label = L.tooltip({
    permanent: false, direction: 'top', className: 'proj-label', opacity: 1
  }).setContent(p.name);
  mk.bindTooltip(label);
  markers.push({ dot: mk, news: p.news_count, r: s, p: p });
});

// 缩放时重算所有针大小，保持“放大→针变大”
function rescale() {
  var z = map.getZoom();
  markers.forEach(function(m) {
    var s = pinSize(z);
    m.dot.setIcon(L.divIcon({ className: 'proj-pin st-' + doneKey(m.p),
      html: pinHtml(),
      iconSize: [s, s], iconAnchor: [s/2, s] }));
  });
}
map.on('zoomend', rescale);
rescale();

// ===== 区域开发热度层 =====
// 圆大小 = 项目数；颜色 = 加权开发热度（完工权重 0.35，开发中 1.0，规划 0.85）
function heatTier(score) {
  if (score >= 15) return '#A32D2D';
  if (score >= 8)  return '#D85A30';
  if (score >= 4)  return '#EF9F27';
  if (score >= 2)  return '#5DCAA5';
  return '#85B7EB';
}
function heatRadius(count) { return Math.min(55, 10 + Math.sqrt(count) * 5); }

var heatLayer = L.layerGroup();
REGIONS.forEach(function(r) {
  var c = L.circleMarker([r.lat, r.lng], {
    radius: heatRadius(r.count),
    color: '#fff', weight: 1.5, opacity: 0.9,
    fillColor: heatTier(r.score), fillOpacity: 0.55,
    className: 'heat-circle'
  });
  var tip = '<b>' + r.name + '</b><br>项目 ' + r.count + ' 件 ／ 开发中 ' + r.active +
            ' ／ 完工 ' + r.done + '<br>点击看项目列表';
  c.bindTooltip(tip, { direction: 'top', className: 'proj-label', opacity: 1 });
  c.on('click', function(){ openRegionPanel(r.name); });
  heatLayer.addLayer(c);
});

var heatOn = false;
function toggleHeat() {
  heatOn = !heatOn;
  var btn = document.getElementById('heatBtn');
  if (heatOn) {
    map.removeLayer(pinLayer);
    heatLayer.addTo(map);
    btn.classList.add('on');
    btn.textContent = '返回点阵';
  } else {
    map.removeLayer(heatLayer);
    pinLayer.addTo(map);
    btn.classList.remove('on');
    btn.textContent = '区域热度';
  }
  renderLegend();
  renderHint();
  closeRegionPanel();
}

// ===== 区域项目列表侧栏 =====
function escHtml(s){ return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
function statusTag(st){
  if (st === '完工') return '<span class="sp-tag t-done">完工</span>';
  if (st === '规划' || st === '計画') return '<span class="sp-tag t-plan">规划</span>';
  return '<span class="sp-tag t-active">开发中</span>';
}
function regionProjects(name){ return PROJECTS.filter(function(p){ return (p.city || '未分类') === name; }); }
function openRegionPanel(name){
  var panel = document.getElementById('sidePanel');
  if (!panel) { panel = document.createElement('div'); panel.id = 'sidePanel'; document.body.appendChild(panel); }
  var list = regionProjects(name);
  var done = list.filter(function(p){ return p.status === '完工'; }).length;
  panel.innerHTML =
    '<div class="sp-head"><span class="sp-title">' + escHtml(name) + '</span>' +
      '<button type="button" class="sp-close" onclick="closeRegionPanel()" aria-label="关闭">×</button></div>' +
    '<div class="sp-stat">' + list.length + ' 个项目 · 开发中 ' + (list.length - done) + ' · 完工 ' + done + '</div>' +
    '<div class="sp-filters">' +
      '<button type="button" class="on" data-f="all" onclick="filterRegion(\\'' + escHtml(name) + '\\',\\'all\\',this)">全部 ' + list.length + '</button>' +
      '<button type="button" data-f="active" onclick="filterRegion(\\'' + escHtml(name) + '\\',\\'active\\',this)">开发中 ' + (list.length - done) + '</button>' +
      '<button type="button" data-f="done" onclick="filterRegion(\\'' + escHtml(name) + '\\',\\'done\\',this)">完工 ' + done + '</button>' +
    '</div><div class="sp-list" id="spList"></div>';
  panel.classList.add('open');
  filterRegion(name, 'all', null);
}
function closeRegionPanel(){
  var panel = document.getElementById('sidePanel');
  if (panel) panel.classList.remove('open');
}
function filterRegion(name, filter, btn){
  var list = regionProjects(name);
  if (filter === 'active') list = list.filter(function(p){ return p.status !== '完工'; });
  if (filter === 'done') list = list.filter(function(p){ return p.status === '完工'; });
  list.sort(function(a,b){
    var wa = (a.status === '完工') ? 1 : 0, wb = (b.status === '完工') ? 1 : 0;
    if (wa !== wb) return wa - wb;
    return (a.completion_year || 9999) - (b.completion_year || 9999);
  });
  var el = document.getElementById('spList');
  if (el) el.innerHTML = list.map(function(p){
    return '<div class="sp-item" onclick="focusProject(\\'' + p.id + '\\')">' +
      '<div class="sp-nm">' + escHtml(p.name) + '</div>' +
      '<div class="sp-meta">' + statusTag(p.status) + escHtml(p.category || '-') +
      ' · ' + (p.completion_year || '年份未定') + '</div></div>';
  }).join('');
  if (btn) {
    var sibs = btn.parentNode.querySelectorAll('button');
    for (var i = 0; i < sibs.length; i++) sibs[i].classList.remove('on');
    btn.classList.add('on');
  }
}
function focusProject(id){
  var p = null;
  for (var i = 0; i < PROJECTS.length; i++) { if (PROJECTS[i].id === id) { p = PROJECTS[i]; break; } }
  if (!p) return;
  if (heatOn) toggleHeat();
  map.flyTo([p.latitude, p.longitude], Math.max(map.getZoom(), 14), { duration: 0.7 });
  for (var j = 0; j < markers.length; j++) {
    if (markers[j].p.id === id) {
      (function(mk){ setTimeout(function(){ mk.dot.openPopup(); }, 780); })(markers[j]);
      break;
    }
  }
}

// 缩放提示
function renderHint() {
  var d = document.getElementById('zoomhint');
  if (d) d.innerHTML = heatOn ? '滚轮放大 · 悬停看区域明细' : '🔍 滚轮放大 · 点越大';
}
var hint = L.control({ position: 'bottomright' });
hint.onAdd = function() { var d = L.DomUtil.create('div'); d.id = 'zoomhint';
  d.innerHTML = '🔍 滚轮放大 · 点越大'; return d; };
hint.addTo(map);

// 图例：随模式切换内容
function renderLegend() {
  var d = document.getElementById('legend');
  if (!d) return;
  if (heatOn) {
    d.innerHTML = '<div style="font-weight:700;margin-bottom:5px">区域开发热度</div>' +
      '<div class="heat-row"><span class="heat-sw" style="background:#A32D2D"></span>高 · 15 以上</div>' +
      '<div class="heat-row"><span class="heat-sw" style="background:#D85A30"></span>8 – 15</div>' +
      '<div class="heat-row"><span class="heat-sw" style="background:#EF9F27"></span>4 – 8</div>' +
      '<div class="heat-row"><span class="heat-sw" style="background:#5DCAA5"></span>2 – 4</div>' +
      '<div class="heat-row"><span class="heat-sw" style="background:#85B7EB"></span>低 · 2 以下</div>' +
      '<div class="heat-note">圆大小 = 项目数<br>颜色 = 开发热度（完工权重较低）</div>';
  } else {
    d.innerHTML = '<div class="row"><span class="dot d-done"></span>完工</div>' +
      '<div class="row"><span class="dot d-undone"></span>未完工</div>';
  }
}
var legend = L.control({ position: 'bottomleft' });
legend.onAdd = function() { var d = L.DomUtil.create('div'); d.id = 'legend'; return d; };
legend.addTo(map);
renderLegend();
</script>
__NAV_JS__
</body>
</html>
'''.replace('__DATA__', inline).replace('__REGIONS__', regions_inline).replace('__NEWS__', news_inline).replace('__CENTER__', '%s, %s' % (center[0], center[1])).replace('__ZOOM__', str(zoom)).replace('__COUNT__', str(len(projects))).replace('__BOUNDS__', bounds).replace('__INDEXABLE_PROJECTS__', indexable_projects).replace('__THEME_TOKENS__', _theme.TOKENS).replace('__RESKIN__', _theme.RESKIN_MAP).replace('__NAV_JS__', _theme.NAV_JS).replace('__NAV__', _theme.nav_html('大誠 · 東京不動產情報地図', '項目数: ' + str(len(projects)) + ' ｜ 国土地理院地図').replace(
    '<button type="button" class="pill-btn" id="themeBtn"',
    '<button type="button" class="pill-btn" id="heatBtn" onclick="toggleHeat()">区域热度</button><button type="button" class="pill-btn" id="themeBtn"')).replace('</head>', _an.snippet() + '</head>')


def main():
    html = build_html()
    io.open(OUT, 'w', encoding='utf-8').write(html)
    print('[OK] 地图页已生成: map.html (%d 个已定位项目)' % len(
        [p for p in load_projects().get('projects', []) if p.get('latitude')]))


if __name__ == '__main__':
    main()
