#!/usr/bin/env python3
"""生成「地图工序看板」dist/map-review/pipeline.html（横着的一条流水线）。

六步：画地块 → 分配归属 → 烘焙 ID → 距离场 → 同步到运行时 → 启动舆图。
每步显示状态（最新/落后/未做）与一个按钮；状态来自 /api/pipeline/status，
按钮打 /api/pipeline/run。数据都从本地服务来，页面本身无状态。

用法：
    & "<python>" tools/pipeline/make_pipeline_page.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "dist" / "map-review" / "pipeline.html"

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>战国演义 · 地图工序</title>
<style>
  :root{--paper:#f3e8cf;--card:#faf3e2;--ink:#2b2118;--muted:#756450;--line:#cdbb9a;--accent:#8b2e2e}
  *{box-sizing:border-box}
  body{margin:0;padding:28px 24px 40px;background:var(--paper);color:var(--ink);
    font:14px/1.55 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;min-height:100vh}
  h1{font-size:21px;margin:0 0 2px}
  .sub{color:var(--muted);font-size:12px;margin-bottom:18px}
  .flow{display:flex;align-items:stretch;gap:0;overflow-x:auto;padding-bottom:8px}
  .step{flex:0 0 230px;background:var(--card);border:1px solid var(--line);border-radius:12px;
    padding:12px 14px;display:flex;flex-direction:column;gap:6px;position:relative}
  .step h2{font-size:14px;margin:0;display:flex;align-items:center;gap:7px}
  .num{width:20px;height:20px;border-radius:50%;background:var(--ink);color:var(--paper);
    font-size:11px;display:inline-flex;align-items:center;justify-content:center;flex:none}
  .meta{font-size:12px;color:var(--muted);min-height:32px}
  .chip{font-size:11px;padding:1px 7px;border-radius:9px;border:1px solid var(--line);align-self:flex-start}
  .chip.ok{background:#e3efdf;border-color:#9dbb94;color:#2f5a2a}
  .chip.stale{background:#f8e2d2;border-color:#d8a17f;color:#7a3418}
  .chip.idle{background:#eee6d2;color:#6b5b45}
  .step button{font:inherit;font-size:12px;padding:5px 10px;border-radius:7px;
    border:1px solid var(--line);background:#f5ecd7;cursor:pointer;margin-top:auto}
  .step button:hover{background:#efe0bf}
  .step button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
  .step button:disabled{opacity:.5;cursor:default}
  .arrow{flex:0 0 30px;display:flex;align-items:center;justify-content:center;
    color:#b09a76;font-size:18px}
  .step a{color:var(--accent);text-decoration:none;font-size:12px}
  .step a:hover{text-decoration:underline}
  #logbox{margin-top:18px;background:#20180f;color:#d9f2d0;border-radius:10px;padding:12px 14px;
    font:12px/1.55 Consolas,monospace;white-space:pre-wrap;max-height:300px;overflow:auto;display:none}
  .hint{margin-top:14px;font-size:12px;color:var(--muted);max-width:980px}
  kbd{background:#e8d9b8;border-radius:3px;padding:0 4px;font-size:11px}
</style>
</head>
<body>
<h1>地图工序 · 一条流水线</h1>
<div class="sub">画完地块 / 改完归属，按顺序看哪一格是橙色（落后），点那一格的按钮就行。</div>

<div class="flow" id="flow"></div>

<div id="logbox"></div>
<div class="hint">
  规则：<b>只改归属</b> → 第 5 步（其实保存时会自动跑）；<b>画了新地块/改边界</b> → 第 3、4 步都要跑；
  最后由启动台的「构建 + 启动」看效果。第 5 步就是把 <code>data/map/parcel_owners.csv</code> 翻成游戏读的
  <code>assets/map/parcel_owners.csv</code>——你之前"重启没变化"就是漏了这一步。
</div>

<script>
const STEPS = [
  { key: 'draw',  num: 1, title: '画地块',   link: '../lords/parcel_editor.html',  action: null,
    meta: st => `${st.claims} 块` },
  { key: 'own',   num: 2, title: '分配归属', link: 'parcel_owners.html',  action: null,
    meta: st => `${st.owned} / ${st.claims} 已归属` },
  { key: 'id',    num: 3, title: '烘焙地块号',  action: 'id',
    meta: st => st.steps.id.at ? `产物 ${st.steps.id.at}` : '还没烘过' },
  { key: 'dist',  num: 4, title: '距离场 / 拾取', action: 'dist',
    meta: st => st.steps.dist.at ? `产物 ${st.steps.dist.at}` : '还没烘过' },
  { key: 'owners',num: 5, title: '同步到运行时', action: 'owners',
    meta: st => st.steps.owners.at ? `产物 ${st.steps.owners.at}` : '还没同步过' },
  { key: 'run',   num: 6, title: '启动舆图', action: null,
    meta: () => '启动台 → 舆图 · 新 → 构建 + 启动' },
];

const flow = document.getElementById('flow');
const logbox = document.getElementById('logbox');
let status = null;
let busy = '';

function chipFor(step, st){
  if (step.action == null) return '';
  const s = st.steps[step.action];
  if (st.running === step.action || busy === step.action) return '<span class="chip idle">运行中…</span>';
  if (!s.at) return '<span class="chip idle">未做</span>';
  return s.stale ? '<span class="chip stale">落后</span>' : '<span class="chip ok">最新</span>';
}

function render(){
  flow.innerHTML = '';
  STEPS.forEach((step, i) => {
    const el = document.createElement('div');
    el.className = 'step';
    const st = status || { claims: 0, owned: 0, steps: { id:{}, dist:{}, owners:{} }, running: '' };
    el.innerHTML =
      `<h2><span class="num">${step.num}</span>${step.title}</h2>` +
      `<div class="meta">${step.meta(st)}</div>` +
      chipFor(step, st) +
      (step.link ? `<a href="${step.link}">打开 →</a>` : '') +
      (step.action ? `<button data-step="${step.action}" class="${step.action === 'owners' ? 'primary' : ''}">${
          step.action === 'owners' ? '同步到游戏' : '运行'}</button>` : '');
    flow.appendChild(el);
    if (i < STEPS.length - 1) {
      const ar = document.createElement('div');
      ar.className = 'arrow';
      ar.textContent = '→';
      flow.appendChild(ar);
    }
  });
  flow.querySelectorAll('button[data-step]').forEach(b => {
    b.onclick = () => runStep(b.dataset.step);
    b.disabled = !!busy;
  });
}

async function refresh(){
  try{
    status = await fetch('/api/pipeline/status').then(r => r.json());
    if (status.error) throw new Error(status.error);
  }catch(e){ logbox.style.display = 'block'; logbox.textContent = '取状态失败：' + e.message; }
  render();
}

async function runStep(step){
  busy = step;
  render();
  logbox.style.display = 'block';
  logbox.textContent = '正在跑 ' + step + '…';
  try{
    const res = await fetch('/api/pipeline/run', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ step }) });
    const j = await res.json();
    logbox.textContent = (j.ok ? '✓ 完成 ' + (j.at || '') : '✗ ' + (j.error || '失败')) + '\n\n' + (j.log || '');
  }catch(e){
    logbox.textContent = '请求失败：' + e.message;
  }finally{
    busy = '';
    await refresh();
  }
}

refresh();
setInterval(() => { if (!busy) refresh(); }, 4000);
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
