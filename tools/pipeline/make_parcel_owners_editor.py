#!/usr/bin/env python3
"""生成「地块归属控制台」：dist/map-review/parcel_owners.html

交互（用户 2026-11-29 指定）：
- 左侧选国家；左键单击/长按滑动 = 把地块分配给该国
- 右键单击（不拖动）= 取消分配（无主）
- 右键/中键拖动 = 平移镜头；滚轮 = 缩放
数据：
- GET  /api/borders/load         -> claims（地块几何）
- GET  /api/nations/load         -> nations（国号/名字/颜色）
- GET  /api/parcel_owners/load   -> owners {p0001: {n:'qi'}}
- POST /api/parcel_owners/save   -> 写 data/map/parcel_owners.csv（带备份）

用法：
    & "<python>" tools/pipeline/make_parcel_owners_editor.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "dist" / "map-review" / "parcel_owners.html"

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>战国演义 · 地块归属控制台</title>
<style>
  :root{--paper:#f3e8cf;--ink:#2b2118;--muted:#756450;--line:#cdbb9a;--accent:#8b2e2e}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:#54483a;color:var(--ink);
    font:14px/1.5 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;overflow:hidden}
  #cv{position:absolute;inset:0;cursor:crosshair}
  #rail{position:absolute;left:12px;top:12px;width:250px;max-height:calc(100% - 24px);
    display:flex;flex-direction:column;gap:8px;background:rgba(251,246,234,.96);
    border:1px solid var(--line);border-radius:10px;padding:12px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
  #rail h1{font-size:15px;margin:0 0 2px}
  .sub{font-size:12px;color:var(--muted);margin-bottom:2px}
  #nations{overflow:auto;flex:1;display:flex;flex-direction:column;gap:3px;padding-right:2px}
  .nat{display:flex;align-items:center;gap:8px;padding:5px 7px;border-radius:6px;
    border:1px solid transparent;background:transparent;cursor:pointer;font-size:13px;text-align:left;width:100%}
  .nat:hover{background:#f0e2c4}
  .nat.sel{border-color:var(--accent);background:#f7e9cf}
  .sw{width:14px;height:14px;border-radius:3px;border:1px solid rgba(0,0,0,.25);flex:none}
  .nm{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ct{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums}
  .row{display:flex;gap:6px}
  button{font:inherit;font-size:12px;padding:5px 9px;border-radius:6px;border:1px solid var(--line);
    background:#f5ecd7;cursor:pointer}
  button:hover{background:#efe0bf}
  button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
  #status{position:absolute;left:50%;top:14px;transform:translateX(-50%);padding:6px 14px;
    background:rgba(40,26,12,.86);color:#f3e8cf;border-radius:7px;font-size:12px;opacity:0;transition:.2s;pointer-events:none}
  #status.on{opacity:1}
  #hint{position:absolute;right:12px;bottom:12px;max-width:520px;background:rgba(251,246,234,.94);
    border:1px solid var(--line);border-radius:8px;padding:8px 11px;font-size:12px;color:var(--muted)}
  #hover{position:absolute;left:12px;bottom:12px;background:rgba(251,246,234,.94);
    border:1px solid var(--line);border-radius:8px;padding:7px 11px;font-size:12px;min-width:220px}
  kbd{background:#e8d9b8;border-radius:3px;padding:0 4px;font-size:11px}
</style>
</head>
<body>
<canvas id="cv"></canvas>

<div id="rail">
  <h1>地块归属</h1>
  <div class="sub" id="fileLine">载入中…</div>
  <div id="nations"></div>
  <div class="sub" id="modeLine">国家层：选国 → 左键刷</div>
  <div id="factions"></div>
  <div class="row" style="align-items:center">
    <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);cursor:pointer">
      <input type="checkbox" id="showNames"> 显示地块名
    </label>
  </div>
  <div class="row">
    <button id="btnReload">重新载入</button>
    <button id="btnSave" class="primary">保存</button>
  </div>
  <div class="sub" id="dirty"></div>
</div>

<div id="status"></div>
<div id="hover">把鼠标移到地块上</div>
<div id="hint">
  左键单击 / 按住滑动 = 分配给所选国家；
  右键单击 = 取消分配；右键 / 中键拖动 = 平移；滚轮 = 缩放；<kbd>Ctrl</kbd>+<kbd>S</kbd> = 保存
</div>

<script>
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const $ = id => document.getElementById(id);
let W = 0, H = 0, dpr = 1;
let claims = [], nations = [], owners = {}, sel = '', hover = null;
let showNames = localStorage.getItem('po.showNames') === '1';
let s = 0.12, ox = 0, oy = 0;
let dragging = null;      // {mode:'paint'|'pan', x0,y0, moved}
let dirty = false, saveTimer = null, lastPaint = null, ownersFile = '';
let factions = [], selFaction = '', factionMode = false, factionsSaved = '';
let off = document.createElement('canvas'), offCtx = off.getContext('2d');

function toast(msg, ms){
  const t = $('status'); t.textContent = msg; t.classList.add('on');
  clearTimeout(toast._t); toast._t = setTimeout(()=>t.classList.remove('on'), ms || 1800);
}
function resize(){
  dpr = window.devicePixelRatio || 1;
  W = innerWidth; H = innerHeight;
  cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  cv.style.width = W + 'px'; cv.style.height = H + 'px';
  draw();
}
function bbox(ring){
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of ring){ if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0];
                         if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1]; }
  return [x0, y0, x1, y1];
}
function pointInPoly(p, ring){
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++){
    const xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
    if (((yi > p[1]) !== (yj > p[1])) && (p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi)) inside = !inside;
  }
  return inside;
}
function hit(wx, wy){
  for (let i = claims.length - 1; i >= 0; i--){
    const c = claims[i], b = c._bb;
    if (wx < b[0] || wx > b[2] || wy < b[1] || wy > b[3]) continue;
    if (!pointInPoly([wx, wy], c.ring)) continue;
    if (c.holes && c.holes.some(h => pointInPoly([wx, wy], h))) continue;
    return c;
  }
  return null;
}
function nationOf(id){
  const o = owners[id];
  if (!o || !o.n) return null;
  return nations.find(n => n.id === o.n) || null;
}
function colorOf(id){
  const f = factionOfParcel(id);              // 势力优先：分配了势力就按势力色画
  if (f) return factionColor(f, 0);
  const n = nationOf(id);
  return n ? n.color : '#c9b79a';
}
function screenToWorld(px, py){ return [(px - ox) / s, (py - oy) / s]; }

function tracePath(g, c){
  g.beginPath();
  const r = c.ring;
  g.moveTo(r[0][0] * s + ox, r[0][1] * s + oy);
  for (let i = 1; i < r.length; i++) g.lineTo(r[i][0] * s + ox, r[i][1] * s + oy);
  g.closePath();
  for (const h of (c.holes || [])){
    if (!h || h.length < 3) continue;
    g.moveTo(h[0][0] * s + ox, h[0][1] * s + oy);
    for (let i = 1; i < h.length; i++) g.lineTo(h[i][0] * s + ox, h[i][1] * s + oy);
    g.closePath();
  }
}
function draw(){
  if (!off.width || off.width !== cv.width || off.height !== cv.height){
    off.width = cv.width; off.height = cv.height;
  }
  const g = offCtx;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = '#f3e8cf'; g.fillRect(0, 0, off.width, off.height);
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  for (const c of claims){
    tracePath(g, c);
    g.fillStyle = colorOf(c.id);
    g.globalAlpha = owners[c.id] && owners[c.id].n ? 0.72 : 0.35;
    g.fill('evenodd');
  }
  g.globalAlpha = 1;
  g.lineWidth = 1; g.strokeStyle = 'rgba(60,40,20,.45)';
  for (const c of claims){ tracePath(g, c); g.stroke(); }

  if (showNames){
    g.font = '12px "Microsoft YaHei UI","PingFang SC",sans-serif';
    g.textAlign = 'center'; g.textBaseline = 'middle';
    for (const c of claims){
      const nm = (c.name || '').trim();
      if (!nm) continue;
      const b = c._bb;
      const w = (b[2] - b[0]) * s, h = (b[3] - b[1]) * s;
      if (w < 26 || h < 16) continue;               // 地块太小就不画，避免糊成一片
      const x = c._anchor[0] * s + ox, y = c._anchor[1] * s + oy;
      if (x < -40 || y < -20 || x > W + 40 || y > H + 20) continue;
      g.lineWidth = 3; g.strokeStyle = 'rgba(251,246,234,.92)';
      g.strokeText(nm, x, y);
      g.fillStyle = '#2b2118';
      g.fillText(nm, x, y);
    }
  }

  if (hover){
    tracePath(g, hover); g.lineWidth = 2.5; g.strokeStyle = '#8b2e2e'; g.stroke();
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.drawImage(off, 0, 0);
}
function scheduleDraw(){
  if (scheduleDraw._q) return;
  scheduleDraw._q = true;
  requestAnimationFrame(() => { scheduleDraw._q = false; draw(); });
}
function fit(){
  if (!claims.length) return;
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const c of claims){
    const b = c._bb;
    if (b[0] < x0) x0 = b[0]; if (b[1] < y0) y0 = b[1];
    if (b[2] > x1) x1 = b[2]; if (b[3] > y1) y1 = b[3];
  }
  const pad = 40;
  s = Math.min((W - pad * 2) / Math.max(1, x1 - x0), (H - pad * 2) / Math.max(1, y1 - y0));
  ox = (W - (x1 - x0) * s) / 2 - x0 * s;
  oy = (H - (y1 - y0) * s) / 2 - y0 * s;
  draw();
}

function shade(hex, k){
  const n = parseInt((hex || '#888888').replace('#',''), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map(v =>
    Math.max(0, Math.min(255, Math.round(k >= 0 ? v + (255 - v) * k : v * (1 + k)))));
  return '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
}
function factionColor(f, i){
  // 颜色由服务端按统一规则算好（和游戏里一致），没给就退回深浅变体
  if (f && f.color) return f.color;
  const nat = nations.find(n => n.id === f.nation);
  return shade(nat ? nat.color : '#888888', i % 2 === 0 ? 0.2 : -0.18);
}
function factionOfParcel(id){
  const o = owners[id];
  if (!o || !o.f) return null;
  return factions.find(f => f.id === o.f) || null;
}
function renderNations(){
  const box = $('nations'); box.innerHTML = '';
  const count = {};
  for (const c of claims){ const o = owners[c.id]; if (o && o.n) count[o.n] = (count[o.n] || 0) + 1; }
  const items = [{ id: '', name: '（无主 / 橡皮）', color: '#c9b79a' }].concat(nations);
  for (const n of items){
    const b = document.createElement('button');
    b.className = 'nat' + (!factionMode && n.id === sel ? ' sel' : '');
    b.innerHTML = '<span class="sw" style="background:' + (n.color || '#999') + '"></span>'
      + '<span class="nm">' + (n.name || n.id) + '</span>'
      + '<span class="ct">' + (count[n.id] || 0) + '</span>';
    b.onclick = () => { sel = n.id; factionMode = false; selFaction = ''; renderNations(); draw(); };
    box.appendChild(b);
  }
  renderFactions();
}
function renderFactions(){
  const box = $('factions'); box.innerHTML = '';
  const line = $('modeLine');
  if (!sel){ line.textContent = '先选一个国家，再选它的地方势力'; return; }
  const nat = nations.find(n => n.id === sel) || { name: sel };
  const mine = factions.filter(f => f.nation === sel);
  const fcount = {};
  for (const c of claims){ const o = owners[c.id]; if (o && o.n === sel && o.f) fcount[o.f] = (fcount[o.f] || 0) + 1; }
  line.textContent = (factionMode ? '势力层：' : '国家层：') + (nat.name || sel)
    + ' · ' + (factionMode ? '左键刷势力、右键清除' : '左键刷国家');
  const mk = (id, name, color, n) => {
    const b = document.createElement('button');
    b.className = 'nat' + (factionMode && id === selFaction ? ' sel' : '');
    b.innerHTML = '<span class="sw" style="background:' + color + '"></span>'
      + '<span class="nm">' + name + '</span><span class="ct">' + n + '</span>';
    b.onclick = () => { factionMode = true; selFaction = id; renderNations(); draw(); };
    return b;
  };
  box.appendChild(mk('', '（直辖）', shade((nations.find(x => x.id === sel) || {}).color || '#888', -0.45),
                     (countNation(sel) - Object.values(fcount).reduce((a, b2) => a + b2, 0))));
  mine.forEach((f, i) => {
    const b = mk(f.id, f.name, factionColor(f, i), fcount[f.id] || 0);
    const ed = document.createElement('span');
    ed.textContent = ' ✎'; ed.style.cursor = 'pointer'; ed.title = '重命名';
    ed.onclick = ev => { ev.stopPropagation(); const v = prompt('势力名', f.name); if (v && v.trim()){ f.name = v.trim(); factionsSaved = ''; scheduleSave(); renderNations(); } };
    b.appendChild(ed);
    box.appendChild(b);
  });
  const add = document.createElement('button');
  add.className = 'nat'; add.textContent = '＋ 新增势力';
  add.onclick = () => {
    const v = prompt('新势力名（如 田氏）'); if (!v || !v.trim()) return;
    const id = 'f' + String(factions.length + 1).padStart(3, '0') + Math.random().toString(36).slice(2, 5);
    factions.push({ id, name: v.trim(), nation: sel, tribute: 0.3 });
    factionsSaved = ''; scheduleSave(); renderNations();
  };
  box.appendChild(add);
}
function countNation(nid){
  let k = 0;
  for (const c of claims){ const o = owners[c.id]; if (o && o.n === nid) k++; }
  return k;
}

function setOwner(c, nationId, factionId){
  if (!c) return false;
  const o = owners[c.id] || {};
  const curN = o.n || '', curF = (factionMode ? (o.f || '') : '');
  if (curN === nationId && (!factionMode || curF === (factionId || ''))) return false;
  if (nationId){
    owners[c.id] = { n: nationId, f: factionMode ? (factionId || '') : (o.f || '') };
  } else delete owners[c.id];
  dirty = true;
  markDirty();
  return true;
}
function markDirty(){
  $('dirty').textContent = dirty ? '有未保存修改…' : '已保存';
  if (!dirty) return;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, 1200);
}
async function save(){
  clearTimeout(saveTimer);
  try{
    const res = await fetch('/api/parcel_owners/save', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ owners }) });
    const j = await res.json();
    if (!res.ok) throw new Error(j.error || ('HTTP ' + res.status));
    const fj = JSON.stringify({ version: 1, factions });
    if (fj !== factionsSaved){
      await fetch('/api/factions/save', { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: fj });
      factionsSaved = fj;
      // 保存后取回服务端算好的颜色（新建势力的颜色要等这一下）
      const fa = await fetch('/api/factions/load').then(r => r.json());
      factions = (fa && fa.factions) || factions;
      factionsSaved = JSON.stringify({ version: 1, factions });
    }
    dirty = false; markDirty(); renderNations();
    toast('已保存 ' + j.owned + ' 块 · ' + j.at);
  }catch(e){ toast('保存失败：' + e.message, 4000); }
}
async function reloadClaims(silent){
  try{
    const b = await fetch('/api/borders/load').then(r => r.json());
    const next = (b.claims || []).filter(c => c.ring && c.ring.length > 3)
      .sort((x, y) => (y.area || 0) - (x.area || 0));
    for (const c of next){
      c._bb = bbox(c.ring);
      c._anchor = (c.seed && c.seed.length === 2) ? c.seed
        : [(c._bb[0] + c._bb[2]) / 2, (c._bb[1] + c._bb[3]) / 2];
    }
    const before = claims.length;
    claims = next;
    $('fileLine').textContent = '地块 ' + claims.length + ' · 已归属 ' + Object.keys(owners).length
      + ' · ' + ownersFile;
    renderNations(); draw();
    if (!silent && before !== claims.length) toast('地块已同步：' + before + ' → ' + claims.length);
  }catch(e){ if (!silent) toast('同步地块失败：' + e.message, 4000); }
}

async function load(){
  try{
    const [b, n, o, fa] = await Promise.all([
      fetch('/api/borders/load').then(r => r.json()),
      fetch('/api/nations/load').then(r => r.json()),
      fetch('/api/parcel_owners/load').then(r => r.json()),
      fetch('/api/factions/load').then(r => r.json()),
    ]);
    factions = (fa && fa.factions) || [];
    factionsSaved = JSON.stringify({ version: 1, factions });
    claims = (b.claims || []).filter(c => c.ring && c.ring.length > 3)
      .sort((a, b2) => (b2.area || 0) - (a.area || 0));
    for (const c of claims){
      c._bb = bbox(c.ring);
      c._anchor = (c.seed && c.seed.length === 2) ? c.seed
        : [(c._bb[0] + c._bb[2]) / 2, (c._bb[1] + c._bb[3]) / 2];
    }
    nations = (n.nations || []).map(x => ({ id: x.id, name: x.name, color: x.color }));
    owners = o.owners || {};
    ownersFile = o.file || '';
    $('fileLine').textContent = '地块 ' + claims.length + ' · 已归属 ' + Object.keys(owners).length
      + ' · ' + ownersFile;
    sel = sel || (nations[0] && nations[0].id) || '';
    renderNations(); markDirty(); fit();
  }catch(e){ toast('载入失败：' + e.message, 5000); }
}

// ---- 交互 ----
cv.addEventListener('contextmenu', e => e.preventDefault());
cv.addEventListener('mousedown', e => {
  const [wx, wy] = screenToWorld(e.clientX, e.clientY);
  const c = hit(wx, wy);
  if (e.button === 0){
    if (setOwner(c, sel, selFaction)) { hover = c; scheduleDraw(); }
    dragging = { mode: 'paint', x0: e.clientX, y0: e.clientY };
  } else if (e.button === 1 || e.button === 2){
    dragging = { mode: 'pan', x0: e.clientX, y0: e.clientY, ox, oy, moved: false };
  }
});
cv.addEventListener('mousemove', e => {
  const [wx, wy] = screenToWorld(e.clientX, e.clientY);
  if (dragging && dragging.mode === 'pan'){
    const dx = e.clientX - dragging.x0, dy = e.clientY - dragging.y0;
    if (Math.abs(dx) + Math.abs(dy) > 3) dragging.moved = true;
    ox = dragging.ox + dx; oy = dragging.oy + dy; scheduleDraw();
    return;
  }
  if (dragging && dragging.mode === 'paint'){
    const c = hit(wx, wy);
    if (c && c !== lastPaint){ if (setOwner(c, sel, selFaction)) { hover = c; scheduleDraw(); } }
    lastPaint = c;
    return;
  }
  const c = hit(wx, wy);
  if (c !== hover){ hover = c; scheduleDraw(); }
  updateHover(c);
});
cv.addEventListener('mouseleave', () => { hover = null; scheduleDraw(); });
window.addEventListener('mouseup', e => {
  if (!dragging) return;
  const d = dragging; dragging = null; lastPaint = null;
  if (d.mode === 'pan' && e.button === 2 && !d.moved){
    const [wx, wy] = screenToWorld(e.clientX, e.clientY);
    const c = hit(wx, wy);
    if (setOwner(c, '')) { scheduleDraw(); updateHover(c); }
  }
});
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const [wx, wy] = screenToWorld(e.clientX, e.clientY);
  const k = Math.exp(-e.deltaY * 0.0015);
  const ns = Math.min(4, Math.max(0.02, s * k));
  ox = e.clientX - wx * ns; oy = e.clientY - wy * ns; s = ns;
  scheduleDraw();
}, { passive: false });
window.addEventListener('resize', resize);
window.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's'){ e.preventDefault(); save(); }
});
$('btnSave').onclick = save;
$('btnReload').onclick = () => { if (dirty && !confirm('有未保存修改，仍要重新载入？')) return; dirty = false; load(); };
$('showNames').checked = showNames;
$('showNames').onchange = e => {
  showNames = !!e.target.checked;
  localStorage.setItem('po.showNames', showNames ? '1' : '0');
  draw();
};

function updateHover(c){
  const box = $('hover');
  if (!c){ box.textContent = '把鼠标移到地块上'; return; }
  const n = nationOf(c.id);
  box.innerHTML = '<b>' + (c.id || '') + '</b>　' + (c.name || '（未命名）')
    + '<br>归属：' + (n ? n.name : '无主')
    + '<br>面积：' + Math.round(c.area || 0).toLocaleString() + ' px²';
}

resize();
load();

// 画完新地块切回来就自动同步：没保存的修改不覆盖
window.addEventListener('focus', () => { if (!dirty) reloadClaims(true); });
document.addEventListener('visibilitychange', () => { if (!document.hidden && !dirty) reloadClaims(true); });
</script>
</body>
</html>
"""


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(HTML, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
