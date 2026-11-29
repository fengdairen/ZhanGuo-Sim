# -*- coding: utf-8 -*-
"""生成国界绘制器 dist/map-review/border_editor.html。

思路与河流描迹器一致：画边界线（吸附到海岸/河流/湖泊/其他边界线），
选中数条边界线后，自动用周围水系（海岸、河流、湖泊）补全成封闭疆域，
疆域指定国家后，其内部城邑自动改变归属。

产物：data/map/borders.json（边界线 + 疆域）
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "dist" / "map-review" / "border_editor.html"
BORDERS = ROOT / "data" / "map" / "borders.json"
W, H = 9101, 8509

PALETTE = ["#c0392b", "#2980b9", "#27ae60", "#8e44ad", "#d35400",
           "#16a085", "#2c3e50", "#c2185b", "#7f8c8d", "#f39c12",
           "#5d6d7e", "#a04000", "#1abc9c", "#9b59b6", "#e67e22"]


def read(name):
    p = ROOT / "data" / "map" / name
    return list(csv.DictReader(p.open(encoding="utf-8-sig"))) if p.exists() else []


def main():
    cities = [{"id": r["id"], "name": r["name"], "kind": r["kind"],
               "x": float(r["x"]), "y": float(r["y"]),
               "pop": float(r.get("pop") or 0)} for r in read("nodes.csv")]
    # 部族：和城邑同构，可归属、计人口
    regions = []
    try:
        for r in read("regions.csv"):
            regions.append({"id": r["id"], "name": r["name"],
                            "x": float(r["x"]), "y": float(r["y"]),
                            "pop": float(r.get("pop") or 0)})
    except Exception as _e:
        print("regions.csv 读取失败：", _e)
    nations = []
    sp = ROOT / "data" / "state.json"
    if sp.exists():
        st = json.loads(sp.read_text(encoding="utf-8"))
        nations = [{"id": n["id"], "name": n["name"], "color": PALETTE[i % len(PALETTE)]}
                   for i, n in enumerate(st.get("nations", []))]

    state = {"version": 1, "canvas": [W, H], "edges": [], "realms": []}
    if BORDERS.exists():
        try:
            state = json.loads(BORDERS.read_text(encoding="utf-8-sig"))
        except Exception:
            pass

    owner = {}
    for r in read("ownership.csv"):
        if r.get("owner"):
            owner[r["city_id"]] = r["owner"]

    data = {"cities": cities, "regions": regions, "nations": nations, "owner": owner,
            "borders": state, "palette": PALETTE, "size": [W, H]}

    html = (TPL.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
               .replace("W_PX", str(W)).replace("H_PX", str(H)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    import shutil
    _tex = ROOT / "assets" / "source" / "山地纹理.png"
    if _tex.exists():
        shutil.copy2(_tex, OUT.parent / "mount.png")
    shutil.copy2(ROOT / "tools" / "pipeline" / "geom.js",
                 OUT.parent / "geom.js")
    shutil.copy2(ROOT / "tools" / "pipeline" / "face_worker.js",
                 OUT.parent / "face_worker.js")
    print(f"城邑 {len(cities)} · 国家 {len(nations)} · 边界 {len(state.get('edges', []))} "
          f"· 疆域 {len(state.get('realms', []))} → {OUT} {round(OUT.stat().st_size/1024)} KB")


TPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>战国演义 · 国界绘制器</title>
<style>
  :root{--paper:#f3e8cf;--card:#faf3e2;--ink:#33241a;--line:rgba(120,90,56,.28);
        --accent:#2d5d80;--desk:#54483a}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;overflow:hidden;
    font:14px/1.6 "Songti SC","SimSun",serif;color:var(--ink);background:var(--desk)}
  body{display:flex;flex-direction:column}
  .panel{position:absolute;background:rgba(250,243,226,.97);border:1px solid var(--line);
    border-radius:8px;box-shadow:0 6px 22px rgba(40,26,12,.25)}
  button{font:inherit;font-size:13px;padding:6px 11px;border-radius:6px;cursor:pointer;
    border:1px solid var(--line);background:var(--card);color:var(--ink)}
  button:hover{border-color:var(--accent)}
  button.on{background:var(--accent);border-color:var(--accent);color:#fff}
  button:disabled{opacity:.45;cursor:default}
  input,select{font:inherit;font-size:13px;padding:5px 8px;border-radius:6px;
    border:1px solid var(--line);background:#fffdf6;color:inherit;min-width:0}
  #cv{flex:1;display:block;width:100%;height:100%;background:#e9dbb8}
  #rail{top:12px;left:12px;width:64px;padding:6px 5px;display:flex;flex-direction:column;gap:5px;z-index:7}
  #rail button{width:100%;padding:9px 0;letter-spacing:1px}
  #bar{top:12px;left:88px;right:348px;padding:8px 10px;display:flex;align-items:center;
    gap:8px;z-index:6;flex-wrap:wrap}
  #bar .sp{flex:1}
  #layers{top:58px;left:88px;width:238px;padding:8px 10px;display:none;z-index:8;font-size:12.5px}
  #layers.on{display:block}
  #more{top:56px;right:12px;width:112px;padding:6px;display:none;z-index:9}
  #more.on{display:block}
  #more button{width:100%;margin:3px 0;padding:7px 0}
  #layers label{display:flex;align-items:center;gap:6px;margin:5px 0;cursor:pointer}
  #layers label input[type=checkbox]{margin:0;flex:none}
  #layers label input[type=range]{flex:1;min-width:0;height:14px;accent-color:#7a5a2a}
  #layers .pc{width:26px;text-align:right;color:#8a7350;font-size:11px;flex:none}
  #side{top:12px;right:12px;width:326px;bottom:52px;overflow:auto;padding:0 0 10px;z-index:6}
  #listBox{max-height:300px;overflow:auto;padding-right:4px}
  #side h2{font-size:12px;letter-spacing:2px;color:#8a7350;font-weight:400;
    margin:0;padding:10px 14px 6px;border-bottom:1px solid var(--line)}
  .fld{display:flex;align-items:center;gap:8px;padding:6px 14px}
  .fld > span:first-child{width:56px;color:#7a6547;font-size:12.5px;flex:none}
  .fld input,.fld select{flex:1}
  .hint{padding:4px 14px 10px;color:#9a8464;font-size:12px;line-height:1.7}
  .hint b{color:var(--accent)}
  #status{bottom:12px;left:12px;padding:6px 12px;font-size:12px;color:#5d4c37;z-index:6}
  #status b{color:var(--accent)}
  .erow{display:flex;align-items:center;gap:6px;padding:5px 14px;font-size:12.5px;
    border-bottom:1px solid rgba(120,90,56,.10)}
  .erow:last-child{border-bottom:none}
  .erow .x{color:#a05040;cursor:pointer;margin-left:auto;padding:0 4px;font-size:13px}
  .erow.sel{background:rgba(45,93,128,.07)}
  .tag{font-size:11px;padding:0 6px;border-radius:8px;border:1px solid var(--line);color:#8a7350}
  #mgr{position:fixed;inset:0;background:rgba(30,20,10,.45);display:none;
    align-items:center;justify-content:center;z-index:30}
  #mgr.on{display:flex}
  #mgrBox{background:var(--paper);border:1px solid var(--line);border-radius:10px;
    width:min(680px,92vw);max-height:80vh;overflow:auto;padding:18px 20px}
  #mgrBox h2{font-size:15px;margin:0 0 10px;letter-spacing:2px;color:var(--accent)}
  .mrow{display:flex;align-items:center;gap:6px;margin:6px 0}
  .mrow input[type=text]{flex:1;min-width:0}
  .mrow input[type=color]{width:32px;height:28px;padding:0;border:1px solid var(--line);border-radius:5px}
  .mrow .x{color:#a05040;cursor:pointer;padding:0 4px}
  .mhead{display:flex;gap:6px;font-size:11.5px;color:#8a7350;padding:0 2px}
  .mhead span:nth-child(1){width:32px}
  .mhead span:nth-child(2){flex:1}
  .mhead span:nth-child(3){flex:1}
  .mhead span:nth-child(4){width:14px}
  .mfoot{margin-top:14px;text-align:right}
  #toast{position:absolute;left:50%;top:70px;transform:translateX(-50%);padding:8px 16px;
    background:rgba(40,26,12,.86);color:#f3e8cf;border-radius:7px;font-size:13px;
    opacity:0;transition:.2s;pointer-events:none;z-index:30}
  #toast.on{opacity:1}
  /* 生成地块后的命名弹窗 */
  #nameModal{position:fixed;inset:0;background:rgba(24,16,8,.45);display:none;
    align-items:center;justify-content:center;z-index:80}
  #nameModal.on{display:flex}
  #nameModal .nc{background:#fbf6ea;border:1px solid #cdbb9a;border-radius:10px;padding:16px 18px;
    width:min(560px,92vw);box-shadow:0 18px 48px rgba(0,0,0,.35)}
  #nameModal h3{margin:0 0 4px;font-size:16px}
  #nameModal .meta{font-size:12px;color:#756450;margin-bottom:10px}
  #nameList{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:6px;
    max-height:260px;overflow:auto;margin-bottom:10px}
  #nameList button{font:inherit;font-size:13px;padding:6px 8px;border:1px solid #cdbb9a;
    border-radius:6px;background:#f5ecd7;cursor:pointer;text-align:left;overflow:hidden;
    text-overflow:ellipsis;white-space:nowrap}
  #nameList button:hover{background:#efe0bf}
  #nameList button.on{border-color:#8b2e2e;background:#f7e9cf}
  #nameModal .other{display:flex;gap:8px;align-items:center;margin-bottom:12px}
  #nameModal .other input{flex:1;font:inherit;padding:6px 8px;border:1px solid #cdbb9a;
    border-radius:6px;background:#fffdf7;color:#2b2118}
  #nameModal .foot{display:flex;justify-content:flex-end;gap:8px}
  #nameModal .foot button{font:inherit;padding:6px 14px;border-radius:6px;
    border:1px solid #cdbb9a;background:#f5ecd7;cursor:pointer}
  #nameModal .foot button.primary{background:#8b2e2e;border-color:#8b2e2e;color:#fff}
</style>
</head>
<body>
<canvas id="cv"></canvas>
<div id="logBox" style="display:none;position:fixed;left:12px;bottom:56px;width:640px;max-height:320px;
  overflow:auto;background:rgba(20,20,20,.92);color:#b9f6ca;font:12px/1.5 Consolas,monospace;
  padding:10px 12px;border-radius:10px;white-space:pre-wrap;z-index:50"></div>

<div id="rail" class="panel">
  <button class="mode on" data-m="sel" title="选择 / 拖动 / 框选">选择</button>
  <button class="mode" data-m="draw" title="普通边界线：起止点必须落在海岸/河流/湖泊/其他边界线上">画边界</button>
  <button class="mode" data-m="river" title="沿水系取段：在河流或海岸线上点两点，这段水系直接成为边界线（两条水系相接时可一次跨过去）">沿水系</button>
  <button class="mode" data-m="loop" title="闭环边界线：首尾自己咬上，端点不受水系约束">闭环</button>
  <button class="mode" data-m="parcel" title="生成地块：先选边界线再点这里，或直接点一个已闭合的面；生成后自动上色并给唯一编号（5）">生成地块</button>
</div>

<div id="bar" class="panel">
  <input id="q" placeholder="搜索城邑名，回车定位">
  <button id="bFit">全图</button>
  <button id="bLayers">图层 ▾</button>
  <span class="sp"></span>
  <button id="bUndo" title="Ctrl+Z">撤销</button>
  <button id="bRedo">重做</button>
  <label style="display:flex;align-items:center;gap:4px;font-size:12px;white-space:nowrap"
         title="开：只用选中的边界线闭合，缺口 ≤24 世界 px 用直线接上；关：允许沿水系自动找路补全">
    <input type="checkbox" id="bStrict">严格闭环
  </label>
  <button id="bSave">存盘</button>
  <button id="bMore" title="更多：日志 / 国家 / 清空">⋯</button>
</div>

<div id="more" class="panel">
  <button id="bLog" title="查看/导出操作日志">日志</button>
  <button id="bNations" title="国号、政权名与配色">国家…</button>
  <button id="bNuke" title="清空全部边界线、地块与城邑归属（不可撤销）">清空全部</button>
</div>

<div id="layers" class="panel">
  <label><input type="checkbox" id="lSat" checked>卫星底图<input type="range" id="aSat" min="0" max="100" value="85"><span class="pc" id="pSat">85</span></label>
  <label><input type="checkbox" id="lSea" checked>海面<input type="range" id="aSea" min="0" max="100" value="100"><span class="pc" id="pSea">100</span></label>
  <label><input type="checkbox" id="lLake" checked>湖泽<input type="range" id="aLake" min="0" max="100" value="100"><span class="pc" id="pLake">100</span></label>
  <label><input type="checkbox" id="lCoast" checked>海岸线<input type="range" id="aCoast" min="0" max="100" value="100"><span class="pc" id="pCoast">100</span></label>
  <label><input type="checkbox" id="lRiver" checked>河网<input type="range" id="aRiver" min="0" max="100" value="100"><span class="pc" id="pRiver">100</span></label>
  <label><input type="checkbox" id="lMount" checked>山地纹理<input type="range" id="aMount" min="0" max="100" value="100"><span class="pc" id="pMount">100</span></label>
  <label><input type="checkbox" id="lRegion" checked>部族</label>
  <label><input type="checkbox" id="lEdge" checked>边界线<input type="range" id="aEdge" min="0" max="100" value="100"><span class="pc" id="pEdge">100</span></label>
  <label><input type="checkbox" id="lFill" checked>疆域填充<input type="range" id="aFill" min="0" max="100" value="100"><span class="pc" id="pFill">100</span></label>
  <label><input type="checkbox" id="lCity" checked>城邑<input type="range" id="aCity" min="0" max="100" value="100"><span class="pc" id="pCity">100</span></label>
  <label><input type="checkbox" id="lFace">面（平面划分）</label>
  <label title="关（默认）：只有你用「沿水系」画过的河段才算边界，没画过的河不切地块；开：河流/海岸/湖泽全部参与切面（旧行为，会把横穿的河也算成边界）"><input type="checkbox" id="lSliceWater">水系全参与切面</label>
  <label><input type="checkbox" id="lName" checked>城名</label>
</div>

<div id="side" class="panel">
  <h2>边界线</h2>
  <div id="edgeBox"><div class="hint">「画边界」逐点画；「沿水系」直接点河/海岸取一段。每条线的两端必须落在<b>海岸线 / 河流 / 湖泊 / 其他边界线</b>上。</div></div>
  <h2>地块</h2>
  <div id="realmBox"><div class="hint">选中若干边界线后点「生成地块」（或按 <b>5</b>）；也可以直接点一个已闭合的面。开「严格闭环」就不用算法自己找路。</div></div>
  <h2>地块清单</h2>
  <div id="listBox"><div class="hint">还没有地块。</div></div>
</div>

<div id="mgr"><div id="mgrBox">
  <h2>国家</h2>
  <div class="hint" style="padding:0 0 8px">
    国号 = 齐、赵、魏（地图上标的名字）；国家 = 姜氏齐国、田氏齐国（同一国号的不同政权，各用各的数据）；
    颜色 = 地图疆域配色。
  </div>
  <div id="mgrNations"></div>
  <div class="mrow" style="margin-top:10px"><button id="bAddNation">＋ 新增国家</button></div>
  <div class="mfoot"><button id="bMgrClose">关闭</button></div>
</div></div>

<div id="status" class="panel">
  边界 <b id="sEdge">0</b> · 疆域 <b id="sRealm">0</b> · 选中 <b id="sSel">0</b> ·
  缩放 <b id="sZoom">—</b> · <span id="sSave">—</span>
</div>
<div id="toast"></div>

<div id="nameModal">
  <div class="nc">
    <h3>给地块命名</h3>
    <div class="meta" id="nameMeta"></div>
    <div id="nameList"></div>
    <div class="other">
      <span style="font-size:12px;color:#756450">其他</span>
      <input id="nameInput" maxlength="16" placeholder="自定义地块名（也可直接改上面的选择）">
    </div>
    <div class="foot">
      <button id="nameSkip">先不命名</button>
      <button id="nameOk" class="primary">确定</button>
    </div>
  </div>
</div>

<script src="geom.js"></script>
<script>
const DATA = __DATA__;
const W = W_PX, H = H_PX;

let edges  = (DATA.borders.edges  || []).map(e => Object.assign({}, e));
let realms = (DATA.borders.realms || []).map(r => Object.assign({}, r));
let claims = (DATA.borders.claims || []).map(c => Object.assign({}, c));   // {seed,nation,faction,note}
let facesReady = false;
let faceBusy = false;
const PALETTE = DATA.palette || ['#c0392b','#2980b9','#27ae60','#8e44ad','#d35400'];
let nations = (DATA.nations || []).map(n => ({
  id: n.id, name: n.name || n.id, state: n.state || '', color: n.color || '#7a6248'
}));
let selRealmNation = null;   // 当前选中地块所属国家（同国一起高亮）
let nationsSaved = JSON.stringify(nations);
const cities = DATA.cities;
const regions = DATA.regions || [];
let owner = {};
for (const k in DATA.owner) owner[k] = { n: DATA.owner[k], f: '' };

const S = {
  mode:'sel', selEdge:new Set(), selRealm:null,
  layers:{sea:1,lake:1,mount:1,coast:1,river:1,edge:1,fill:1,city:1,region:1,name:1,face:0,sat:1},
  alpha:{sat:0.85,sea:1,lake:1,coast:1,river:1,mount:1,edge:1,fill:1,city:1},
  V:{sea:[],rivers:[],lakes:[],coasts:[]},
  scale:0.15, tx:0, ty:0, drag:null, box:null, cursor:null,
  draft:null, drawTarget:null,
  riverAnchor:null, riverHover:null, strict:false, layersOpen:false,
  // 水系是否参与切面：默认关——只有你用「沿水系」画过的河段才算边界，
  // 没画过的河不切地块（这正是"沿水系"存在的意义）。老存档迁移时会临时打开一次。
  sliceByWater:false
};

// ---- 使用习惯：图层开关 / 透明度 / 严格闭环 / 图层面板是否展开，记在本机 ----
const PREF_KEY = 'bordereditor.prefs.v1';
function loadPrefs(){
  try{
    const raw = (typeof localStorage !== 'undefined') && localStorage.getItem(PREF_KEY);
    if (!raw) return;
    const p = JSON.parse(raw);
    if (p.layers) for (const k in p.layers) if (k in S.layers) S.layers[k] = p.layers[k] ? 1 : 0;
    if (p.alpha) for (const k in p.alpha) if (k in S.alpha){
      const v = +p.alpha[k];
      if (isFinite(v)) S.alpha[k] = Math.max(0, Math.min(1, v));
    }
    if (typeof p.strict === 'boolean') S.strict = p.strict;
    if (typeof p.layersOpen === 'boolean') S.layersOpen = p.layersOpen;
    if (typeof p.sliceByWater === 'boolean') S.sliceByWater = p.sliceByWater;
  }catch(_){}
}
function savePrefs(){
  try{
    if (typeof localStorage === 'undefined') return;
    localStorage.setItem(PREF_KEY, JSON.stringify({
      layers: S.layers, alpha: S.alpha, strict: !!S.strict,
      layersOpen: !!S.layersOpen, sliceByWater: !!S.sliceByWater
    }));
  }catch(_){}
}
loadPrefs();

const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const $ = id => document.getElementById(id);
let dpr = Math.min(2, window.devicePixelRatio || 1);
let vw = 0, vh = 0;

/* ================= 视图 ================= */
function resize(){ vw = cv.clientWidth; vh = cv.clientHeight;
  cv.width = Math.round(vw*dpr); cv.height = Math.round(vh*dpr); draw(); }
function w2s(x,y){ return [x*S.scale + S.tx, y*S.scale + S.ty]; }
function s2w(x,y){ return [(x - S.tx)/S.scale, (y - S.ty)/S.scale]; }
function fit(){ S.scale = Math.min(vw/W, vh/H)*0.96;
  S.tx = (vw - W*S.scale)/2; S.ty = (vh - H*S.scale)/2; draw(); }
function center(x,y,sc){ if (sc) S.scale = sc;
  S.tx = vw/2 - x*S.scale; S.ty = vh/2 - y*S.scale; draw(); }

/* ================= 图形数据 → 网络图 =================
   把海岸线、河流、湖泊边界、边界线都当成图的边；
   距离很近的端点自动焊接，于是"补全"就是在这张图上找最短路。 */
function flatten(a){ return (a.length && Array.isArray(a[0])) ? a.flat() : a; }
function flatToPts(f){ const p=[]; for(let i=0;i<f.length;i+=2) p.push([f[i],f[i+1]]); return p; }

let NET = null;

/* 把端点"焊"到网络上：在每条折线上插入端点投影点，再把折线拆成图边。
   extra 是必须先落到网络上的点（边界线的两端）。 */
function buildNet(extra, exclude){
  exclude = exclude || new Set();
  // 所有边界线的端点都要焊到水系上：之前只焊"选中的那几条"，
  // 于是别的边界线端点离水 0.04px 也连不上，补全自然找不到路。
  const weld = (extra || []).slice();
  for (const e of edges){
    { const eb = bboxOf(e.pts); if (!inView(eb[0], eb[1], eb[2], eb[3], 20/S.scale)) continue; }
    if (!e.pts || e.pts.length < 2) continue;
    weld.push(e.pts[0], e.pts[e.pts.length - 1]);
  }
  extra = weld;
  const nodes = [], adj = [], grid = new Map();
  const CELL = 24;
  function idx(p){
    const cx = Math.floor(p[0]/CELL), cy = Math.floor(p[1]/CELL);
    let best = -1, bd = 1e9;
    for (let dx=-1; dx<=1; dx++) for (let dy=-1; dy<=1; dy++){
      const cell = grid.get((cx+dx)+','+(cy+dy));
      if (!cell) continue;
      for (const i of cell){
        const d = Math.hypot(nodes[i][0]-p[0], nodes[i][1]-p[1]);
        if (d < bd){ bd = d; best = i; }
      }
    }
    if (best >= 0 && bd <= 1.5) return best;
    const i = nodes.length; nodes.push([p[0], p[1]]); adj.push([]);
    const k = cx+','+cy;
    if (!grid.has(k)) grid.set(k, []);
    grid.get(k).push(i);
    return i;
  }
  function addLine(pts){
    // 先算出这条折线上要插入的投影点
    const ins = [];
    for (let i=0;i+1<pts.length;i++){
      const [x1,y1] = pts[i], [x2,y2] = pts[i+1];
      const dx = x2-x1, dy = y2-y1, L2 = dx*dx + dy*dy;
      if (L2 < 1e-9) continue;
      for (const q of extra){
        let t = ((q[0]-x1)*dx + (q[1]-y1)*dy) / L2;
        if (t <= 0.0001 || t >= 0.9999) continue;
        const px = x1+t*dx, py = y1+t*dy;
        const d = Math.hypot(px-q[0], py-q[1]);
        if (d <= 6) ins.push({i, t, pt:[px,py]});
      }
    }
    const out = [];
    for (let i=0;i+1<pts.length;i++){
      out.push(pts[i]);
      const here = ins.filter(x => x.i === i).sort((a,b) => a.t - b.t);
      for (const x of here) out.push(x.pt);
    }
    out.push(pts[pts.length-1]);

    const ids = out.map(idx);
    for (let i=0;i+1<ids.length;i++){
      const a = ids[i], b = ids[i+1];
      if (a === b) continue;
      const w = Math.hypot(nodes[a][0]-nodes[b][0], nodes[a][1]-nodes[b][1]);
      adj[a].push({to:b,w}); adj[b].push({to:a,w});
    }
  }
  for (const e of S.V.rivers) addLine(flatToPts(e.slice(1)));
  for (const c of S.V.coasts) addLine(flatToPts(c.pts));
  for (const l of S.V.lakes)  addLine(flatToPts(l.pts));
  // 选中的边界线不参与补全，否则补线就是那条线本身
  for (const e of edges) if (!exclude.has(e.id) && e.pts && e.pts.length > 1) addLine(e.pts);
  // 端点互连：相邻两段边界线共享端点时，那段几何被排除，
  // 端点之间就断开了——这里把 8px 内的端点直接接上（零权重）
  const eps = [];
  for (const q of extra){
    const i = idx(q);
    if (!eps.includes(i)) eps.push(i);
  }
  for (let i=0;i<eps.length;i++){
    for (let j=i+1;j<eps.length;j++){
      const A = nodes[eps[i]], B = nodes[eps[j]];
      if (Math.hypot(A[0]-B[0], A[1]-B[1]) <= 8){
        adj[eps[i]].push({to:eps[j], w:0.001});
        adj[eps[j]].push({to:eps[i], w:0.001});
      }
    }
  }

  NET = {nodes, adj, idx};
  return NET;
}

function dijkstra(a, b){
  const {nodes, adj} = NET;
  const n = nodes.length;
  const dist = new Float64Array(n).fill(Infinity);
  const prev = new Int32Array(n).fill(-1);
  const done = new Uint8Array(n);
  dist[a] = 0;
  const pq = [[0, a]];
  const push = (d,i) => { pq.push([d,i]); let k=pq.length-1;
    while(k>0){ const p=(k-1)>>1; if(pq[p][0]<=pq[k][0]) break; [pq[p],pq[k]]=[pq[k],pq[p]]; k=p; } };
  const pop = () => { const top=pq[0], last=pq.pop();
    if (pq.length){ pq[0]=last; let k=0;
      for(;;){ let l=2*k+1, r=l+1, m=k;
        if(l<pq.length&&pq[l][0]<pq[m][0]) m=l;
        if(r<pq.length&&pq[r][0]<pq[m][0]) m=r;
        if(m===k) break; [pq[m],pq[k]]=[pq[k],pq[m]]; k=m; } }
    return top; };
  while (pq.length){
    const [d,u] = pop();
    if (done[u]) continue;
    done[u] = 1;
    if (u === b) break;
    for (const e of adj[u]){
      if (dist[u] + e.w < dist[e.to]){ dist[e.to] = dist[u] + e.w; prev[e.to] = u; push(dist[e.to], e.to); }
    }
  }
  if (!isFinite(dist[b])) return null;
  const path = []; let cur = b;
  while (cur !== -1){ path.push(nodes[cur]); cur = prev[cur]; }
  return {pts: path.reverse(), len: dist[b]};
}

/* 端点吸附：必须落在海岸线/河流/湖泊/其他边界线上 */
function snapTarget(wx, wy, tolPx, excludeEdgeId){
  const tol = tolPx / S.scale;
  let best = null;
  const consider = (kind, id, pts) => {
    for (let i=0;i<pts.length;i++){
      const d = Math.hypot(pts[i][0]-wx, pts[i][1]-wy);
      if (d <= tol && (!best || d < best.d)) best = {kind, id, idx:i, d, x:pts[i][0], y:pts[i][1]};
    }
    // 线段上（不是顶点）也可以
    for (let i=0;i+1<pts.length;i++){
      const [x1,y1]=pts[i], [x2,y2]=pts[i+1];
      const dx=x2-x1, dy=y2-y1, L2=dx*dx+dy*dy;
      if (!L2) continue;
      let t = ((wx-x1)*dx + (wy-y1)*dy) / L2;
      t = Math.max(0, Math.min(1, t));
      const px = x1+t*dx, py = y1+t*dy;
      const d = Math.hypot(px-wx, py-wy);
      if (d <= tol && (!best || d < best.d)) best = {kind, id, idx:i, t, d, x:px, y:py, onSeg:true};
    }
  };
  for (const c of S.V.coasts) consider('coast', c.id, flatToPts(c.pts));
  for (const l of S.V.lakes)  consider('lake',  l.id, flatToPts(l.pts));
  for (let i=0;i<S.V.rivers.length;i++) consider('river', 'r'+i, flatToPts(S.V.rivers[i].slice(1)));
  for (const e of edges){
    if (e.id === excludeEdgeId) continue;      // 别吸到自己身上
    consider('edge', e.id, e.pts);
  }
  return best;
}

/* ================= 沿水系取段（河道 / 海岸线） =================
   目的：地块的边直接取一段水系，而不是"点几个点 → 让算法沿着水系自己找路"。
   寻路结果不唯一（同级分支/绕行都可能），用户要的那块地未必被生成出来。
   取段是确定的：你点了哪两点，边就是这两点之间那段水系（含中间所有采样点）。
   河道与海岸线共用同一套取段逻辑，两条水系在汇流口/河口相接时可以一次跨过去。 */

// 取某条水系的点列：kind = 'river' | 'coast'，fi = 该数组里的序号
function featPts(kind, fi){
  if (kind === 'coast'){
    const c = S.V.coasts[fi];
    if (!c) return [];
    return flatToPts(c.pts);
  }
  const r = S.V.rivers[fi];
  return r ? flatToPts(r.slice(1)) : [];
}
function featId(kind, fi){
  if (kind === 'coast') return (S.V.coasts[fi] && S.V.coasts[fi].id) || ('c' + fi);
  return 'r' + fi;
}
function riverPts(ri){ return featPts('river', ri); }

// 兼容旧锚点：{ri:..} → {kind:'river', fi:..}
function normAnchor(a){
  if (!a) return null;
  if (a.kind) return a;
  if (a.ri != null) return Object.assign({}, a, { kind:'river', fi:a.ri });
  return a;
}

// 命中最近的水系位置：{kind, fi, seg, t, pt, d}，seg = 段序号（第 seg 点到第 seg+1 点之间）
function hitWaterPoint(wx, wy, tolPx, kinds){
  const tol = (tolPx || 16) / S.scale;
  let best = null;
  const scan = (kind, fi) => {
    const pts = featPts(kind, fi);
    if (pts.length < 2) return;
    const bb = bboxOf(pts);
    if (wx < bb[0]-tol || wx > bb[2]+tol || wy < bb[1]-tol || wy > bb[3]+tol) return;
    for (let i = 0; i + 1 < pts.length; i++){
      const [x1,y1] = pts[i], [x2,y2] = pts[i+1];
      const dx = x2-x1, dy = y2-y1, L2 = dx*dx + dy*dy;
      if (!L2) continue;
      let t = ((wx-x1)*dx + (wy-y1)*dy) / L2;
      t = Math.max(0, Math.min(1, t));
      const px = x1 + t*dx, py = y1 + t*dy;
      const d = Math.hypot(px-wx, py-wy);
      if (d <= tol && (!best || d < best.d)) best = { kind, fi, seg:i, t, pt:[px, py], d };
    }
  };
  const want = kinds || ['river', 'coast'];
  if (want.indexOf('river') >= 0) for (let i = 0; i < S.V.rivers.length; i++) scan('river', i);
  if (want.indexOf('coast') >= 0) for (let i = 0; i < S.V.coasts.length; i++) scan('coast', i);
  return best;
}

// 兼容旧接口：只找河道
function hitRiverPoint(wx, wy, tolPx){
  const h = hitWaterPoint(wx, wy, tolPx, ['river']);
  return h ? Object.assign({ ri: h.fi }, h) : null;
}

// A → B 方向的切片（假定 A 在 B 之前，且同一条水系）
function featForward(A, B){
  const pts = featPts(A.kind, A.fi);
  const out = [A.pt.slice()];
  for (let i = A.seg + 1; i <= B.seg && i < pts.length; i++) out.push(pts[i].slice());
  out.push(B.pt.slice());
  const ded = [];
  for (const p of out){
    const q = ded[ded.length-1];
    if (q && Math.hypot(q[0]-p[0], q[1]-p[1]) < 0.01) continue;
    ded.push(p);
  }
  return ded;
}

// 取 a → b 的水系段（自动判断方向）；同一条水系才有效
function featSlice(a, b){
  if (!a || !b || a.kind !== b.kind || a.fi !== b.fi) return null;
  const fwd = (a.seg < b.seg) || (a.seg === b.seg && a.t <= b.t);
  const pts = fwd ? featForward(a, b) : featForward(b, a).reverse();
  return pts.length >= 2 ? pts : null;
}
function riverSlice(a, b){ return featSlice(normAnchor(a), normAnchor(b)); }

// 顶点锚点：保证端点正好落在某个采样点上
function vertexAnchor(kind, fi, i){
  const pts = featPts(kind, fi);
  if (pts.length < 2) return null;
  if (i >= pts.length - 1) return { kind, fi, seg: pts.length - 2, t: 1, pt: pts[pts.length - 1] };
  return { kind, fi, seg: i, t: 0, pt: pts[i] };
}

// 点到线段的投影
function projectOn(p, a, b){
  const dx = b[0]-a[0], dy = b[1]-a[1], L2 = dx*dx + dy*dy;
  if (!L2) return { t:0, pt:[a[0], a[1]], d: Math.hypot(p[0]-a[0], p[1]-a[1]) };
  let t = ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / L2;
  t = Math.max(0, Math.min(1, t));
  const pt = [a[0] + t*dx, a[1] + t*dy];
  return { t, pt, d: Math.hypot(pt[0]-p[0], pt[1]-p[1]) };
}

// 两条水系之间的相接处（河-河汇流、河-海岸河口、海岸-海岸拼接）
// 返回 {a:{seg,t,pt}, b:{seg,t,pt}, d}；按水系对缓存，鼠标移动不重复扫
const _junctionCache = new Map();
const JUNCTION_TOL = 8;   // 世界 px

function waterJunction(a, b){
  const key = a.kind + ':' + a.fi + '|' + b.kind + ':' + b.fi;
  if (_junctionCache.has(key)) return _junctionCache.get(key);
  const A = featPts(a.kind, a.fi), B = featPts(b.kind, b.fi);
  let best = null, bestScore = Infinity;
  const consider = (ai, at, bi, bt, d) => {
    if (d > JUNCTION_TOL) return;
    const score = Math.abs(ai - a.seg) + Math.abs(bi - b.seg);
    if (score < bestScore || (score === bestScore && (!best || d < best.d))){
      bestScore = score;
      best = { ai, at, bi, bt, d };
    }
  };
  // A 的顶点投到 B 的段上
  for (let i = 0; i < A.length; i++){
    for (let j = 0; j + 1 < B.length; j++){
      const q = projectOn(A[i], B[j], B[j+1]);
      consider(i, 0, j, q.t, q.d);
    }
  }
  // B 的顶点投到 A 的段上
  for (let j = 0; j < B.length; j++){
    for (let i = 0; i + 1 < A.length; i++){
      const q = projectOn(B[j], A[i], A[i+1]);
      consider(i, q.t, j, 0, q.d);
    }
  }
  if (!best){ _junctionCache.set(key, null); return null; }
  // 锚点：at===0 表示第 ai 个顶点；否则是该段上 t 处的投影点
  const aPt = best.at === 0
    ? A[best.ai].slice()
    : [A[best.ai][0] + best.at * (A[best.ai+1][0] - A[best.ai][0]),
       A[best.ai][1] + best.at * (A[best.ai+1][1] - A[best.ai][1])];
  const bPt = best.bt === 0
    ? B[best.bi].slice()
    : [B[best.bi][0] + best.bt * (B[best.bi+1][0] - B[best.bi][0]),
       B[best.bi][1] + best.bt * (B[best.bi+1][1] - B[best.bi][1])];
  const res = {
    a: { kind:a.kind, fi:a.fi, seg:best.ai, t:best.at, pt:aPt },
    b: { kind:b.kind, fi:b.fi, seg:best.bi, t:best.bt, pt:bPt },
    d: best.d
  };
  _junctionCache.set(key, res);
  return res;
}

// 取段主体：同一条水系直接切片；不同水系则经最近相接处拼成一条折线
function buildChainPts(a0, b0){
  const a = normAnchor(a0), b = normAnchor(b0);
  if (a.kind === b.kind && a.fi === b.fi){
    const pts = featSlice(a, b);
    return pts ? { pts, legs: 1 } : null;
  }
  const j = waterJunction(a, b);
  if (!j) return null;
  const mid = [ (j.a.pt[0] + j.b.pt[0]) / 2, (j.a.pt[1] + j.b.pt[1]) / 2 ];
  const s1 = featSlice(a, j.a);
  const s2 = featSlice(j.b, b);
  if (!s1 || !s2) return null;
  s1[s1.length-1] = mid.slice();
  s2[0] = mid.slice();
  return { pts: s1.concat(s2.slice(1)), legs: 2, junction: mid,
           from: a, to: b };
}

// 生成一条"沿水系"边界线；src 记下来源（单条或跨水系），水系数据变了可以重取
function makeWaterEdge(a0, b0){
  const a = normAnchor(a0), b = normAnchor(b0);
  const chain = buildChainPts(a, b);
  if (!chain || !chain.pts || chain.pts.length < 2) return null;
  const pts = chain.pts;
  const bothRivers = a.kind === 'river' && b.kind === 'river';
  const src = chain.legs === 1
    ? Object.assign({ type:'water', kind:a.kind, fi:a.fi,
        a:{ seg:+a.seg, t:+a.t.toFixed(4) }, b:{ seg:+b.seg, t:+b.t.toFixed(4) } },
        a.kind === 'river' ? { ri:a.fi } : {})
    : Object.assign({
        type: bothRivers ? 'river-chain' : 'water-chain',
        features: [{ kind:a.kind, fi:a.fi }, { kind:b.kind, fi:b.fi }],
        junction: chain.junction.map(v => Math.round(v*100)/100),
        a:{ kind:a.kind, fi:a.fi, seg:+a.seg, t:+a.t.toFixed(4) },
        b:{ kind:b.kind, fi:b.fi, seg:+b.seg, t:+b.t.toFixed(4) }
      }, bothRivers ? { rivers:[a.fi, b.fi] } : {});
  return {
    id: nextEdgeId(),
    pts,
    ends: [
      { kind:a.kind, id:featId(a.kind, a.fi), idx:a.seg, x:pts[0][0], y:pts[0][1] },
      { kind:b.kind, id:featId(b.kind, b.fi), idx:b.seg, x:pts[pts.length-1][0], y:pts[pts.length-1][1] }
    ],
    src
  };
}
function makeRiverEdge(a, b){ return makeWaterEdge(a, b); }

/* ================= 疆域生成 =================
   1) 选中的边界线两两比较端点；
   2) 端点之间用网络最短路补全（缺口靠海岸/河流/湖泊）；
   3) 形成一个环：边界线 → 补线 → 边界线 → … → 回到起点。 */
function buildRealm(edgeIds){
  const sel = edges.filter(e => edgeIds.includes(e.id) && e.pts && e.pts.length > 1);
  if (!sel.length) return {error:'没有可用的边界线'};
  const extra = [];
  for (const e of sel){ extra.push(e.pts[0]); extra.push(e.pts[e.pts.length-1]); }
  // 只有"单线闭环"才把这条线排除在外（否则补线就是它自己）；
  // 多线成环时必须保留它们的几何，否则端点落在另一条选中线中间就断开了
  // 严格闭环：不建水网、不寻路，缺口靠"端点重合"判定（见下面的 STRICT_TOL）
  NET = S.strict ? { nodes:[], adj:[], idx:()=>-1 }
                 : buildNet(extra, sel.length === 1 ? new Set([sel[0].id]) : new Set());

  // 端点节点集
  const ends = [];
  for (const e of sel){
    const a = e.pts[0], b = e.pts[e.pts.length-1];
    ends.push({edge:e.id, side:0, pt:a, node: S.strict ? -1 : NET.idx(a)});
    ends.push({edge:e.id, side:1, pt:b, node: S.strict ? -1 : NET.idx(b)});
  }
  // 端点两两最短路（不同边界线之间；同一线两端=闭环路径）
  const n = ends.length;
  const W = [], P = [];
  for (let i=0;i<n;i++){ W.push(new Array(n).fill(Infinity)); P.push(new Array(n).fill(null)); }
  const STRICT_TOL = 24;   // 严格模式：允许 ≤24 世界 px 的缺口，用直线接上，不沿水系绕路
  for (let i=0;i<n;i++){
    for (let j=i+1;j<n;j++){
      if (ends[i].edge === ends[j].edge && sel.length > 1) continue;
      if (S.strict){
        const d = Math.hypot(ends[i].pt[0]-ends[j].pt[0], ends[i].pt[1]-ends[j].pt[1]);
        if (d <= STRICT_TOL){
          W[i][j] = W[j][i] = d;
          P[i][j] = [ends[i].pt, ends[j].pt];
          P[j][i] = [ends[j].pt, ends[i].pt];
        }
        continue;
      }
      const r = dijkstra(ends[i].node, ends[j].node);
      if (r){ W[i][j] = W[j][i] = r.len; P[i][j] = r.pts; P[j][i] = r.pts.slice().reverse(); }
    }
  }

  // 最小权完美匹配：贪心会把端点配错、留下配不上的，改用位掩码 DP
  const link = new Array(n).fill(null);
  if (n <= 18){
    const memo = new Map(), pick = new Map();
    const solve = (mask) => {
      if (mask === (1 << n) - 1) return 0;
      if (memo.has(mask)) return memo.get(mask);
      let i = 0; while (mask & (1 << i)) i++;
      let best = Infinity, bj = -1;
      for (let j = i + 1; j < n; j++){
        if (mask & (1 << j)) continue;
        if (!isFinite(W[i][j])) continue;
        const sub = solve(mask | (1 << i) | (1 << j));
        if (sub + W[i][j] < best){ best = sub + W[i][j]; bj = j; }
      }
      memo.set(mask, best); pick.set(mask, bj);
      return best;
    };
    const total = solve(0);
    if (!isFinite(total)) {
      S.dbg = { ends: n, pairs: 0 };
      return {error:'端点之间找不到通路（附近没有水系，或边界线没接上）'};
    }
    let mask = 0;
    while (mask !== (1 << n) - 1){
      let i = 0; while (mask & (1 << i)) i++;
      const j = pick.get(mask);
      link[i] = { other:j, pts:P[i][j] };
      link[j] = { other:i, pts:P[j][i] };
      mask |= (1 << i) | (1 << j);
    }
  }else{
    // 端点太多：退回贪心
    const order = [];
    for (let i=0;i<n;i++) for (let j=i+1;j<n;j++)
      if (isFinite(W[i][j])) order.push({i, j, len:W[i][j]});
    order.sort((a,b) => a.len - b.len);
    for (const p2 of order){
      if (link[p2.i] || link[p2.j]) continue;
      link[p2.i] = { other:p2.j, pts:P[p2.i][p2.j] };
      link[p2.j] = { other:p2.i, pts:P[p2.j][p2.i] };
    }
  }
  const lonely = link.filter(x => !x).length;
  S.dbg = { ends:n, linked: link.filter(Boolean).length, lonely };
  if (lonely) return {error:'有 ' + lonely + ' 个端点接不上（附近没有水系，或相邻边界线没接上）'};

  // 沿环走：边 → 补线 → 边 … → 回到起点
  const byId = {}; for (const e of sel) byId[e.id] = e;
  const idxOf = (edgeId, side) => ends.findIndex(x => x.edge === edgeId && x.side === side);
  const ring = [];
  const visited = new Set();
  let curEdge = sel[0], curEnd = 0;
  for (let guard = 0; guard <= sel.length + 1; guard++){
    const pts = curEnd === 0 ? curEdge.pts : curEdge.pts.slice().reverse();
    for (const p of pts) ring.push(p);
    visited.add(curEdge.id);

    const bEnd = idxOf(curEdge.id, 1 - curEnd);
    const L = link[bEnd];
    if (!L) return {error:'边界线未能闭合成环'};
    for (let i=1;i<L.pts.length;i++) ring.push(L.pts[i]);

    const next = ends[L.other];
    if (!next) return {error:'补线端点丢失'};
    if (next.edge === sel[0].id && next.side === 0) break;   // 回到起点，闭环
    if (visited.has(next.edge)) return {error:'边界线成环时提前重复，可能是两条线互相补成了同一条路'};
    curEdge = byId[next.edge]; curEnd = next.side;
    if (!curEdge) return {error:'找不到下一条边界线'};
  }
  if (ring.length < 4) return {error:'生成的环太小'};

  // 闭合与面积
  const first = ring[0], last = ring[ring.length-1];
  if (Math.hypot(first[0]-last[0], first[1]-last[1]) > 1) ring.push([first[0], first[1]]);
  let area = 0;
  for (let i=0;i+1<ring.length;i++) area += ring[i][0]*ring[i+1][1] - ring[i+1][0]*ring[i][1];
  area = Math.abs(area)/2;
  if (area < 500) return {error:'面积太小（' + Math.round(area) + ' px²），可能没围出区域'};
  return {ring, area, used:sel.map(e => e.id)};
}

// 点是否深入多边形内部（离边界 > tol 才算）
function insideDeep(p, ring, tol){
  if (!pointInPoly(p, ring)) return false;
  for (let i=0;i+1<ring.length;i++){
    const [x1,y1] = ring[i], [x2,y2] = ring[i+1];
    const dx = x2-x1, dy = y2-y1, L2 = dx*dx+dy*dy || 1e-9;
    let t = ((p[0]-x1)*dx + (p[1]-y1)*dy)/L2; t = Math.max(0, Math.min(1, t));
    if (Math.hypot(x1+t*dx-p[0], y1+t*dy-p[1]) < tol) return false;
  }
  return true;
}
// 一块地的顶点有多少比例深入另一块内部
function distToRing(p, ring){
  let best = 1e9;
  for (let i=0;i+1<ring.length;i++){
    const [x1,y1] = ring[i], [x2,y2] = ring[i+1];
    const dx = x2-x1, dy = y2-y1, L2 = dx*dx+dy*dy || 1e-9;
    let t = ((p[0]-x1)*dx + (p[1]-y1)*dy)/L2; t = Math.max(0, Math.min(1, t));
    best = Math.min(best, Math.hypot(x1+t*dx-p[0], y1+t*dy-p[1]));
  }
  return best;
}
function insideRatio(A, B, tol){
  tol = tol || 10;
  let hit = 0;
  for (const p of A) if (insideDeep(p, B, tol)) hit++;
  return hit / Math.max(1, A.length - 1);
}
// 只有"真的被包住"才算重叠；贴边共线不算
function ringsOverlap(A, B){
  return insideRatio(A, B) > 0.2 || insideRatio(B, A) > 0.2;
}

function pointInPoly(p, poly){
  let c = false;
  for (let i=0, j=poly.length-1; i<poly.length; j=i++){
    const [x1,y1]=poly[i], [x2,y2]=poly[j];
    if (((y1>p[1]) !== (y2>p[1])) && (p[0] < (x2-x1)*(p[1]-y1)/(y2-y1) + x1)) c = !c;
  }
  return c;
}

/* ================= 绘制 ================= */
const COL = { sea:'#b2c4cb', lake:'#8ec3d8', lakeEdge:'#3e7ca6', coast:'#40606f', river:'#2e7fb0',
              edge:'#7a2e1e', city:'#6b4a2f' };
function pathOf(a){ const f = flatten(a); const p = new Path2D();
  p.moveTo(f[0], f[1]); for (let i=2;i<f.length;i+=2) p.lineTo(f[i], f[i+1]); return p; }

const MOUNT = (typeof Image !== 'undefined') ? new Image() : { complete:false, naturalWidth:0 };
if (typeof Image !== 'undefined'){
  MOUNT.onload = () => { bgKey = ''; if (typeof draw === 'function') draw(); };
  MOUNT.src = 'mount.png';
}
// 卫星底图：与画布同坐标（0,0)-(9101,8509)，由 tools/pipeline/make_satellite_layer.py 生成
const SAT = (typeof Image !== 'undefined') ? new Image() : { complete:false, naturalWidth:0 };
if (typeof Image !== 'undefined'){
  SAT.onload = () => { bgKey = ''; if (typeof draw === 'function') draw(); };
  SAT.src = 'satellite.jpg';
}
function drawSatellite(g){
  if (!SAT.complete || !SAT.naturalWidth) return;
  g.save(); g.globalAlpha = S.alpha.sat;
  g.drawImage(SAT, 0, 0, W, H);
  g.restore();
}
function drawMountains(g){
  if (!MOUNT.complete || !MOUNT.naturalWidth) return;
  g.save(); g.globalAlpha = 0.9 * S.alpha.mount;
  g.drawImage(MOUNT, 0, 0, W, H);
  g.restore();
}

let bgCanvas = null, bgKey = '';
function bgState(){ return [S.scale,S.tx,S.ty,vw,vh,
  S.layers.sea?1:0,S.layers.lake?1:0,S.layers.coast?1:0,S.layers.river?1:0,S.layers.mount?1:0,
  S.layers.sat?1:0,
  S.alpha.sat,S.alpha.sea,S.alpha.lake,S.alpha.coast,S.alpha.river,S.alpha.mount].join('|'); }
function drawBg(){
  const key = bgState();
  if (bgCanvas && key === bgKey){ ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.drawImage(bgCanvas,0,0,vw,vh); return; }
  bgKey = key;
  if (!bgCanvas) bgCanvas = document.createElement('canvas');
  bgCanvas.width = Math.round(vw*dpr); bgCanvas.height = Math.round(vh*dpr);
  const g = bgCanvas.getContext('2d');
  g.setTransform(dpr,0,0,dpr,0,0); g.fillStyle = '#e9dbb8'; g.fillRect(0,0,vw,vh);
  g.setTransform(dpr*S.scale,0,0,dpr*S.scale,dpr*S.tx,dpr*S.ty);
  if (S.layers.sat) drawSatellite(g);
  if (S.layers.sea){
    g.globalAlpha = S.alpha.sea;
    // 海面要挖掉闭合海岸线圈出来的小岛，否则海水会盖住岛（岛上没有陆地色）
    const sp = new Path2D();
    for (const f of S.V.sea){ const fp = pathOf(f); sp.addPath(fp); }
    for (const c of S.V.coasts){
      if (!c.closed) continue;
      const cp = pathOf(c.pts); cp.closePath(); sp.addPath(cp);
    }
    g.fillStyle = COL.sea;
    g.fill(sp, 'evenodd');
    g.globalAlpha = 1;
  }
  if (S.layers.lake){ g.globalAlpha = S.alpha.lake; g.strokeStyle = COL.lakeEdge; g.lineWidth = 2.2/S.scale; g.fillStyle = COL.lake;
    for (const l of S.V.lakes){
      const bb = bboxOf(l.pts); if (!inView(bb[0],bb[1],bb[2],bb[3], 40/S.scale)) continue;
      const p = pathOf(l.pts); p.closePath(); g.fill(p); g.stroke(p); }
    g.globalAlpha = 1; }
  if (S.layers.coast){ g.globalAlpha = S.alpha.coast; g.strokeStyle = COL.coast; g.lineWidth = Math.max(1,4/S.scale); g.lineCap='round';
    for (const c of S.V.coasts){
      const bb = bboxOf(c.pts); if (!inView(bb[0],bb[1],bb[2],bb[3], 40/S.scale)) continue;
      const p = pathOf(c.pts); if (c.closed) p.closePath(); g.stroke(p); }
    g.globalAlpha = 1; }
  if (S.layers.mount) drawMountains(g);
  if (S.layers.river){ g.globalAlpha = S.alpha.river; g.strokeStyle = COL.river; g.lineJoin='round';
    for (const e of S.V.rivers){
      const bb = bboxOf(e, 1); if (!inView(bb[0],bb[1],bb[2],bb[3], 40/S.scale)) continue;
      const p = new Path2D(); p.moveTo(e[1],e[2]);
      for (let i=3;i<e.length;i+=2) p.lineTo(e[i],e[i+1]);
      g.lineWidth = Math.max(1.2/S.scale, e[0]); g.stroke(p); }
    g.globalAlpha = 1; }
  ctx.setTransform(dpr,0,0,dpr,0,0); ctx.drawImage(bgCanvas,0,0,vw,vh);
}

// ---- 视野裁剪 ----
const _holeCache = { faces: null, map: new Map() };
function bboxOutside(bb, ab){
  return bb[2] < ab[0] || bb[0] > ab[2] || bb[3] < ab[1] || bb[1] > ab[3];
}
let VIEW = {x0:0,y0:0,x1:0,y1:0};
const _bbox = new WeakMap();
function bboxOf(arr, from){
  let b = _bbox.get(arr);
  if (b) return b;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const start = from || 0;
  for (let i = start; i < arr.length; i++){
    const p = arr[i];
    const x = Array.isArray(p) ? p[0] : p, y = Array.isArray(p) ? p[1] : p;
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  b = [x0, y0, x1, y1];
  _bbox.set(arr, b);
  return b;
}
function inView(x0, y0, x1, y1, pad){
  const p = pad || 0;
  return !(x1 < VIEW.x0 - p || x0 > VIEW.x1 + p || y1 < VIEW.y0 - p || y0 > VIEW.y1 + p);
}
function updateView(){
  VIEW.x0 = (0 - S.tx) / S.scale;
  VIEW.y0 = (0 - S.ty) / S.scale;
  VIEW.x1 = (vw - S.tx) / S.scale;
  VIEW.y1 = (vh - S.ty) / S.scale;
}
// 帧内合并：pointermove 只登记、一帧画一次；高回报率鼠标不再一帧画几十次
let _rafId = 0;
function scheduleDraw(){
  if (_rafId) return;
  _rafId = requestAnimationFrame(() => { _rafId = 0; draw(); });
}
function draw(){
  S.draws = (S.draws||0)+1;
  const _t0 = (typeof performance !== 'undefined' ? performance.now() : 0);
  updateView();
  drawBg();

  // 疆域填充
  if (S.layers.fill){
    ctx.globalAlpha = S.alpha.fill;
    ctx.setTransform(dpr*S.scale,0,0,dpr*S.scale,dpr*S.tx,dpr*S.ty);
    // 按面积从大到小画：小地块后画，永远压在大地块上面
    const drawList = realms.slice().sort((x, y) => (y.area || 0) - (x.area || 0));
    for (const r of drawList){
      if (!r.ring || r.ring.length < 3) continue;
      const rb = bboxOf(r.ring);
      if (!inView(rb[0], rb[1], rb[2], rb[3], 20/S.scale)) continue;
      const nat = nations.find(n => n.id === r.nation);
      const p = patchPath(r);
      const sameNation = r.nation && selRealmNation && r.nation === selRealmNation;
      // 有国家的用国色；还没定归属的地块用自己的编号色（黄金角），一眼能看出"这块已经生成了"
      const base0 = nat ? nat.color : (r.color || parcelColor(r.id));
      const base = terrainBase(base0, r.terrain || 'plain');
      ctx.fillStyle = base + '2e';
      fillPatch(r, ctx.fillStyle);
      ctx.strokeStyle = base;
      ctx.lineWidth = (sameNation ? 4.5 : 2.5) / S.scale;
      ctx.stroke(p);
    }
    ctx.globalAlpha = 1;
  }

  // 面
  if (S.layers.face && FACES){
    ctx.setTransform(dpr*S.scale,0,0,dpr*S.scale,dpr*S.tx,dpr*S.ty);
    for (const f of FACES){
      const fb = bboxOf(f.ring);
      if (!inView(fb[0], fb[1], fb[2], fb[3], 20/S.scale)) continue;
      const on = selFace && selFace.id === f.id;
      const p = pathOf(f.ring); p.closePath();
      if (f.holes) for (const h of f.holes){ const hp = pathOf(h); hp.closePath(); p.addPath(hp); }
      ctx.fillStyle = on ? 'rgba(211,84,0,.18)' : 'rgba(45,93,128,.05)';
      ctx.fill(p, 'evenodd');
      ctx.strokeStyle = on ? 'rgba(211,84,0,.9)' : 'rgba(45,93,128,.28)';
      ctx.lineWidth = (on ? 2.6 : 1.0) / S.scale;
      ctx.stroke(p);
    }
    ctx.setTransform(dpr,0,0,dpr,0,0);
  }

  // 调试：把"这个点被画了几层"直接标在图上
  if (window.__probePoint){
    const [px, py] = window.__probePoint;
    const hits = realms.filter(r => r.ring && inPatch(px, py, r));
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.font = 'bold 26px sans-serif';
    ctx.fillStyle = 'rgba(0,0,0,.85)';
    const txt = '该点命中 ' + hits.length + ' 层: ' +
      hits.map(r => (r.nation || '?') + Math.round(r.area)).join(' ');
    ctx.fillText(txt, 24, 40);
  }

  // 边界线
  ctx.setTransform(dpr,0,0,dpr,0,0);
  if (S.layers.edge){
    ctx.globalAlpha = S.alpha.edge;
    for (const e of edges){
      const sel = S.selEdge.has(e.id);
      ctx.beginPath();
      for (let i=0;i<e.pts.length;i++){
        const [sx,sy] = w2s(e.pts[i][0], e.pts[i][1]);
        i ? ctx.lineTo(sx,sy) : ctx.moveTo(sx,sy);
      }
      ctx.strokeStyle = sel ? '#d35400' : COL.edge;
      if (e.closed) ctx.closePath();
      ctx.lineWidth = sel ? 5.5 : 3.8; ctx.lineCap='round'; ctx.lineJoin='round'; ctx.stroke();
      if (sel){
        for (const pt of e.pts){
          const [vx,vy] = w2s(pt[0], pt[1]);
          ctx.beginPath(); ctx.arc(vx,vy,3.2,0,6.283);
          ctx.fillStyle = '#fff8e6'; ctx.fill();
          ctx.strokeStyle = '#d35400'; ctx.lineWidth = 1.6; ctx.stroke();
        }
      }
      for (const at of (e.ends || [])){
        const [sx,sy] = w2s(at.x, at.y);
        ctx.beginPath(); ctx.arc(sx,sy,3.4,0,6.283);
        ctx.fillStyle = at.ok ? '#3f8f6a' : '#b0503c'; ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }

  // 沿河取段：高亮悬停的河道 + 已落脚点 + 待取段预览
  if (S.mode === 'river' && (S.riverHover || S.riverAnchor)){
    ctx.setTransform(dpr,0,0,dpr,0,0);
    const strokeRiver = (kind, fi, color, width) => {
      const pts = featPts(kind, fi);
      if (pts.length < 2) return;
      ctx.beginPath();
      for (let i=0;i<pts.length;i++){
        const [sx,sy] = w2s(pts[i][0], pts[i][1]);
        i ? ctx.lineTo(sx,sy) : ctx.moveTo(sx,sy);
      }
      ctx.strokeStyle = color; ctx.lineWidth = width;
      ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.stroke();
    };
    if (S.riverHover) strokeRiver(S.riverHover.kind, S.riverHover.fi, 'rgba(211,84,0,.30)', 8);
    if (S.riverAnchor){
      const [ax,ay] = w2s(S.riverAnchor.pt[0], S.riverAnchor.pt[1]);
      ctx.beginPath(); ctx.arc(ax,ay,5,0,6.283);
      ctx.fillStyle = '#d35400'; ctx.fill();
      if (S.riverHover){
        const chain = buildChainPts(S.riverAnchor, S.riverHover);
        const seg = chain && chain.pts;
        if (seg && seg.length > 1){
          ctx.beginPath();
          for (let i=0;i<seg.length;i++){
            const [sx,sy] = w2s(seg[i][0], seg[i][1]);
            i ? ctx.lineTo(sx,sy) : ctx.moveTo(sx,sy);
          }
          ctx.strokeStyle = 'rgba(211,84,0,.95)'; ctx.lineWidth = 4;
          ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.stroke();
        }
      }
    }
  }

  // 草稿线：已确定的顶点连线 + 光标预览
  if (S.draft && S.draft.pts.length){
    ctx.beginPath();
    for (let i=0;i<S.draft.pts.length;i++){
      const [sx,sy] = w2s(S.draft.pts[i][0], S.draft.pts[i][1]);
      i ? ctx.lineTo(sx,sy) : ctx.moveTo(sx,sy);
    }
    ctx.strokeStyle = 'rgba(211,84,0,.9)'; ctx.lineWidth = 2.2; ctx.stroke();
    // 顶点
    for (const pt of S.draft.pts){
      const [sx,sy] = w2s(pt[0], pt[1]);
      ctx.beginPath(); ctx.arc(sx,sy,3,0,6.283); ctx.fillStyle = '#d35400'; ctx.fill();
    }
    // 到光标的预览
    const cur = S.draft.cursor;
    if (cur){
      const [ax,ay] = w2s(S.draft.pts[S.draft.pts.length-1][0], S.draft.pts[S.draft.pts.length-1][1]);
      const [bx,by] = w2s(cur[0], cur[1]);
      ctx.beginPath(); ctx.moveTo(ax,ay); ctx.lineTo(bx,by);
      ctx.setLineDash([5,5]); ctx.strokeStyle = 'rgba(211,84,0,.6)';
      ctx.lineWidth = 1.6; ctx.stroke(); ctx.setLineDash([]);
    }
  }
  // 吸附点提示
  if (S.drawTarget){
    const [sx,sy] = w2s(S.drawTarget.x, S.drawTarget.y);
    ctx.beginPath(); ctx.arc(sx,sy,5,0,6.283);
    ctx.strokeStyle = '#2d5d80'; ctx.lineWidth = 1.8; ctx.stroke();
  }

  // 部族
  if (S.layers.region && regions.length){
    const showName = S.layers.name && S.scale > 0.28;
    ctx.font = '10px "Songti SC","SimSun",serif'; ctx.textBaseline='middle';
    for (const g of regions){
      const [sx,sy] = w2s(g.x, g.y);
      if (sx<-20||sy<-20||sx>vw+20||sy>vh+20) continue;
      const ow = owner[g.id];
      ctx.beginPath();
      ctx.moveTo(sx, sy-3.5); ctx.lineTo(sx+3.5, sy); ctx.lineTo(sx, sy+3.5); ctx.lineTo(sx-3.5, sy);
      ctx.closePath();
      ctx.fillStyle = ow ? (nations.find(n=>n.id===ow.n) || {}).color || '#7a6248' : 'rgba(122,98,72,.45)';
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,252,240,.85)'; ctx.lineWidth = 1; ctx.stroke();
      if (showName){
        ctx.fillStyle = 'rgba(60,42,26,.8)';
        ctx.fillText(g.name, sx+6, sy+1);
      }
    }
  }

  // 城邑
  if (S.layers.city){
    ctx.globalAlpha = S.alpha.city;
    const showName = S.layers.name && S.scale > 0.32;
    ctx.font = '11px "Songti SC","SimSun",serif'; ctx.textBaseline='middle';
    for (const c of cities){
      const [sx,sy] = w2s(c.x, c.y);
      if (sx<-20||sy<-20||sx>vw+20||sy>vh+20) continue;
      const ow = owner[c.id];
      const nat = ow && ow.n ? nations.find(n => n.id === ow.n) : null;
      ctx.beginPath(); ctx.arc(sx,sy, c.kind==='都'?3.6:2.4, 0, 6.283);
      ctx.fillStyle = nat ? nat.color : COL.city; ctx.fill();
      if (showName){
        ctx.lineWidth = 3; ctx.strokeStyle = 'rgba(246,238,216,.9)';
        ctx.strokeText(c.name, sx+5, sy+1);
        ctx.fillStyle = 'rgba(60,45,30,.9)'; ctx.fillText(c.name, sx+5, sy+1);
      }
    }
    ctx.globalAlpha = 1;
  }

  if (S.box){
    const x = Math.min(S.box.x0,S.box.x1), y = Math.min(S.box.y0,S.box.y1);
    const w = Math.abs(S.box.x1-S.box.x0), h = Math.abs(S.box.y1-S.box.y0);
    ctx.fillStyle = 'rgba(45,93,128,.12)'; ctx.fillRect(x,y,w,h);
    ctx.strokeStyle = 'rgba(45,93,128,.85)'; ctx.lineWidth = 1; ctx.strokeRect(x,y,w,h);
  }
  S.drawMs = (typeof performance !== 'undefined' ? performance.now() : 0) - _t0;
  updateStatus();
}

/* ================= 交互 ================= */
function polyArea(ring){
  let a = 0;
  for (let i=0;i+1<ring.length;i++) a += ring[i][0]*ring[i+1][1] - ring[i+1][0]*ring[i][1];
  return Math.abs(a)/2;
}
function isClosedRing(pts){
  return pts.length >= 4 && Math.hypot(pts[0][0]-pts[pts.length-1][0], pts[0][1]-pts[pts.length-1][1]) <= 2;
}
// 顶点命中：选中的边界线优先
function vertexAt(wx, wy, px){
  const tol = (px||8)/S.scale;
  let best = null;
  const scan = (e) => {
    for (let i=0;i<e.pts.length;i++){
      const d = Math.hypot(e.pts[i][0]-wx, e.pts[i][1]-wy);
      if (d <= tol && (!best || d < best.d)) best = {edge:e, idx:i, d};
    }
  };
  for (const e of edges) if (S.selEdge.has(e.id)) scan(e);
  for (const e of edges) if (!S.selEdge.has(e.id)) scan(e);
  return best;
}

// 边界线改动后：受影响疆域重算几何 + 城邑归属
async function syncRealmsForEdge(edgeId){
  const e = edges.find(x => x.id === edgeId);
  if (!e) return;
  let touched = [], wrote = false;
  for (const r of realms){
    if (!r.edges || !r.edges.includes(edgeId)) continue;
    const oldRing = r.ring;
    if (r.edges.length === 1 && isClosedRing(e.pts)){
      r.ring = e.pts.slice();
      r.area = polyArea(r.ring);
    }else{
      const res = buildRealm(r.edges);
      if (res.error){ toast('疆域「' + (r.name || r.id) + '」重算失败：' + res.error); continue; }
      r.ring = res.ring; r.area = res.area;
    }
    touched.push(r);
    if (r.nation){
      for (const c of cities){
        const wasIn = oldRing ? pointInPoly([c.x, c.y], oldRing) : false;
        const nowIn = pointInPoly([c.x, c.y], r.ring);
        if (nowIn) { owner[c.id] = { n: r.nation, f:'' }; wrote = true; }
        else if (wasIn && owner[c.id] && owner[c.id].n === r.nation) { delete owner[c.id]; wrote = true; }
      }
    }
  }
  if (touched.length){
    draw(); renderSel(); renderList(); scheduleSave(); bgKey = '';
    if (wrote){
      const ok = await saveOwnership();
      if (ok === true) toast('疆域与城邑归属已跟随更新');
      else toast('疆域已更新，但归属写盘失败：' + ok);
    }
  }
}

// 环 + 洞 的组合路径（evenodd 填充即挖洞）
function patchPath(r){
  const p = pathOf(r.ring);
  p.closePath();
  for (const h of (r.holes || [])){
    const hp = pathOf(h);
    hp.closePath();
    p.addPath(hp);
  }
  return p;
}
// 带洞的面：离屏先填外环，再用 destination-out 擦掉洞。
// 不用 evenodd —— 洞一旦重叠/共边，奇偶翻转会把洞填实，同一块地出现两种深浅。
// 2026-11-22 性能：离屏只按"面的设备像素包围盒"开窗口。
// 原实现每个面一次全屏 clearRect + 全屏 drawImage，289 面 = 289 次全屏合成/帧；
// 地块贴满整张图，改成包围盒后总像素量约等于 1 张画布，而不是 N 张。
let _pcv = null, _pct = null;
function fillPatch(r, style){
  const bb = bboxOf(r.ring);
  const s = S.scale;
  let x0 = Math.floor((bb[0]*s + S.tx) * dpr) - 4;   // 外扩 4 设备 px，覆盖描边/抗锯齿
  let y0 = Math.floor((bb[1]*s + S.ty) * dpr) - 4;
  let x1 = Math.ceil ((bb[2]*s + S.tx) * dpr) + 4;
  let y1 = Math.ceil ((bb[3]*s + S.ty) * dpr) + 4;
  x0 = Math.max(0, x0); y0 = Math.max(0, y0);
  x1 = Math.min(cv.width, x1); y1 = Math.min(cv.height, y1);
  const w = x1 - x0, h = y1 - y0;
  if (w <= 0 || h <= 0) return;                       // 整块在视口外
  if (!_pcv){ _pcv = document.createElement('canvas'); _pct = _pcv.getContext('2d'); }
  if (_pcv.width  < w) _pcv.width  = w;               // 只增不减，避免反复重分配
  if (_pcv.height < h) _pcv.height = h;
  _pct.setTransform(1,0,0,1,0,0);
  _pct.clearRect(0, 0, w, h);
  _pct.setTransform(dpr*s, 0, 0, dpr*s, dpr*S.tx - x0, dpr*S.ty - y0);
  _pct.fillStyle = style;
  const op = pathOf(r.ring); op.closePath();
  _pct.fill(op);
  const holes = r.holes || [];
  if (holes.length){
    _pct.globalCompositeOperation = 'destination-out';
    _pct.fillStyle = '#000';
    for (const hh of holes){
      const hp = pathOf(hh); hp.closePath();
      _pct.fill(hp);
    }
    _pct.globalCompositeOperation = 'source-over';
  }
  ctx.setTransform(1,0,0,1,0,0);
  ctx.drawImage(_pcv, 0, 0, w, h, x0, y0, w, h);
  ctx.setTransform(dpr*s,0,0,dpr*s,dpr*S.tx,dpr*S.ty);
}

function inPatch(wx, wy, r){
  if (!r.ring || !pointInPoly([wx, wy], r.ring)) return false;
  for (const h of (r.holes || [])) if (pointInPoly([wx, wy], h)) return false;
  return true;
}
// 新环与已有地块的冲突处理：完全在内部的挖洞，部分相交的吸收
function resolveClash(ring){
  const clash = realms.filter(x => x.ring && x.ring.length > 2 && ringsOverlap(ring, x.ring));
  const holes = [], absorbed = [];
  for (const x of clash){
    const fully = x.ring.every(pt => insideDeep(pt, ring, 2) || distToRing(pt, ring) < 3);
    if (fully) holes.push(x.ring.slice());
    else absorbed.push(x.id);
  }
  return { holes, absorbed };
}
function hitRealm(wx, wy){
  for (let i = realms.length-1; i >= 0; i--){
    const r = realms[i];
    if (r.ring && r.ring.length > 2 && inPatch(wx, wy, r)) return r;
  }
  return null;
}
function hitEdge(wx, wy, px){
  const tol = (px||8)/S.scale;
  for (let i=edges.length-1;i>=0;i--){
    const e = edges[i];
    for (let k=0;k+1<e.pts.length;k++){
      const [x1,y1]=e.pts[k], [x2,y2]=e.pts[k+1];
      const dx=x2-x1, dy=y2-y1, L2=dx*dx+dy*dy || 1;
      let t = ((wx-x1)*dx + (wy-y1)*dy)/L2; t = Math.max(0,Math.min(1,t));
      if (Math.hypot(x1+t*dx-wx, y1+t*dy-wy) <= tol) return e;
    }
  }
  return null;
}

cv.addEventListener('contextmenu', e => e.preventDefault());
cv.addEventListener('pointerdown', e => {
  try{ cv.setPointerCapture(e.pointerId); }catch(_){}
  const r = cv.getBoundingClientRect();
  const mx = e.clientX-r.left, my = e.clientY-r.top;
  const [wx,wy] = s2w(mx,my);

  if (e.button === 1 || e.button === 2 || e.code === 'Space'){ S.drag = {type:'pan', mx, my, tx:S.tx, ty:S.ty}; return; }

  if (S.mode === 'parcel'){
    // 1) 选中了边界线：用它们闭合成地块
    if (S.selEdge.size){ doBuildRealm(); return; }
    // 2) 没选线：直接点一个已经闭合的面，生成地块
    if (!FACES){ toast('正在算面，稍等…'); computeFaces(); return; }
    const f = faceAt(wx, wy);
    if (!f){
      log('生成地块失败：这里没有闭合面', { x: Math.round(wx), y: Math.round(wy), 面数: (FACES || []).length });
      toast('这里没有闭合的面。要么先框选围着这块地的边界线再按 5，要么把缺口用「沿水系」补上');
      return;
    }
    createParcelFromFace(f);
    return;
  }

  if (S.mode === 'river'){
    const hit = hitWaterPoint(wx, wy, 16);
    if (!hit){ toast('没点到水系：请点在河流或海岸线上'); return; }
    if (!S.riverAnchor){ S.riverAnchor = hit; draw(); return; }
    const cross = hit.kind !== S.riverAnchor.kind || hit.fi !== S.riverAnchor.fi;
    const e = makeWaterEdge(S.riverAnchor, hit);
    if (!e){
      toast(cross ? '这两条水系没有直接相接（河口/汇流口离得太远），请分段取' : '两点几乎重合，没有生成');
      return;
    }
    snap();
    edges.push(e);
    S.riverAnchor = null;
    S.selEdge = new Set([e.id]); S.selRealm = null;
    FACES = null; facesReady = false;          // 边变了，平面划分要重算
    log('沿水系取段', { 边: e.id, 起点: e.ends[0].kind + ':' + e.ends[0].id, 点数: e.pts.length });
    scheduleSave(); scheduleFaces(); renderSel(); renderList(); draw();
    toast((cross ? '跨水系取段：' : '已取水系段：') + e.pts.length + ' 个点');
    return;
  }

  if (S.mode === 'loop'){
    if (!S.draft){
      const t = snapTarget(wx, wy, 16);
      S.draft = { pts:[[wx, wy]], loop:true, startSnap:t, cursor:null };
      draw(); return;
    }
    const first = S.draft.pts[0];
    const nearStart = Math.hypot(wx-first[0], wy-first[1]) <= 12/S.scale;
    if (S.draft.pts.length >= 3 && nearStart){ commitLoop(); return; }
    S.draft.pts.push([wx, wy]);
    S.draft.cursor = null;
    draw(); return;
  }

  if (S.mode === 'draw'){
    const t = snapTarget(wx, wy, 16);
    if (!S.draft){
      if (!t){ toast('起点必须落在海岸线 / 河流 / 湖泊 / 其他边界线上'); return; }
      S.draft = {pts:[[t.x, t.y]], start:t, end:null};
      draw(); return;
    }
    // 每点一次加一个顶点
    S.draft.pts.push(t ? [t.x, t.y] : [wx, wy]);
    S.draft.end = t || null;
    S.draft.cursor = null;
    draw(); return;
  }

  // 选择模式：顶点 → 边界线 → 疆域内部
  const v = vertexAt(wx, wy);
  if (v){
    snap();
    S.selEdge = new Set([v.edge.id]);
    S.selRealm = null;
    const n = v.edge.pts.length;
    const isEnd = !v.edge.closed && (v.idx === 0 || v.idx === n - 1);
    S.drag = { type:'vertex', edge:v.edge, idx:v.idx, moved:false,
               isEnd, orig:[v.edge.pts[v.idx][0], v.edge.pts[v.idx][1]] };
    renderSel(); draw(); return;
  }
  const ed = hitEdge(wx, wy);
  if (ed){
    if (e.shiftKey) S.selEdge.has(ed.id) ? S.selEdge.delete(ed.id) : S.selEdge.add(ed.id);
    else S.selEdge = new Set([ed.id]);
    S.selRealm = null;
    renderSel(); draw(); return;
  }
  if (S.layers.face && FACES){
    const f = faceAt(wx, wy);
    if (f){
      selFace = f;
      const nCity = cities.filter(c => window.Arrangement.contains(f, c.x, c.y)).length;
      toast((f.outer ? '外部面（线没闭合，这里连通到图外）' : f.id) +
            ' · ' + Math.round(f.area).toLocaleString() + ' px² · ' + nCity + ' 城');
      draw(); renderList(); return;
    }
  }
  const rp = hitRealm(wx, wy);
  if (rp){
    S.selEdge = new Set(rp.edges || []);
    S.selRealm = rp.id;
    renderSel(); renderList(); draw();
    return;
  }
  // shift+框选：在现有选择上追加，不清空
  const addBox = e.shiftKey;
  S.box = {x0:mx, y0:my, x1:mx, y1:my, add:addBox};
  if (!addBox){ S.selEdge = new Set(); }
  S.selRealm = null;
  renderSel(); draw();
});

cv.addEventListener('pointermove', e => {
  const r = cv.getBoundingClientRect();
  const mx = e.clientX-r.left, my = e.clientY-r.top;
  const [wx,wy] = s2w(mx,my);
  S.cursor = [mx,my];
  if (S.drag && S.drag.type === 'pan'){
    S.tx = S.drag.tx + (mx - S.drag.mx); S.ty = S.drag.ty + (my - S.drag.my); scheduleDraw(); return;
  }
  if (S.mode === 'river'){
    S.riverHover = hitWaterPoint(wx, wy, 16);
    scheduleDraw(); return;
  }
  if (S.mode === 'loop'){
    if (S.draft) S.draft.cursor = [wx, wy];
    scheduleDraw(); return;
  }
  if (S.mode === 'draw'){
    const t = snapTarget(wx, wy, 16);
    S.drawTarget = t;
    if (S.draft){ S.draft.cursor = t ? [t.x, t.y] : [wx, wy]; }
    scheduleDraw(); return;
  }
  if (S.drag && S.drag.type === 'vertex'){
    const e = S.drag.edge;
    if (S.drag.isEnd){
      // 端点：只能落在水系/其他边界线上
      const t = snapTarget(wx, wy, 26, S.drag.edge.id);
      S.drawTarget = t;
      S.drag.snap = t;
      e.pts[S.drag.idx] = t ? [t.x, t.y] : [wx, wy];
    }else{
      e.pts[S.drag.idx] = [Math.round(wx*10)/10, Math.round(wy*10)/10];
    }
    S.drag.moved = true;
    scheduleDraw(); return;
  }
  if (S.box){ S.box.x1 = mx; S.box.y1 = my; scheduleDraw(); }
});

cv.addEventListener('pointerup', () => {
  if (S.drag && S.drag.type === 'vertex'){
    const d = S.drag, e = d.edge;
    S.drag = null; S.drawTarget = null;

    if (e.closed){
      // 闭环：首尾是同一个点，拖哪头都同步，且不需要吸附
      const n = e.pts.length;
      if (d.idx === 0) e.pts[n-1] = e.pts[0].slice();
      if (d.idx === n-1) e.pts[0] = e.pts[n-1].slice();
    }else if (d.isEnd){
      if (!d.snap){
        e.pts[d.idx] = d.orig;                 // 没吸上 → 还原
        toast('端点必须落在海岸线 / 河流 / 湖泊 / 其他边界线上，已还原');
        draw(); renderSel();
        return;
      }
      // 更新端点记录
      const k = d.idx === 0 ? 0 : 1;
      e.ends = e.ends || [{}, {}];
      e.ends[k] = {kind:d.snap.kind, id:d.snap.id, idx:d.snap.idx,
                   x:e.pts[d.idx][0], y:e.pts[d.idx][1], ok:true};
    }
    if (d.moved){ FACES = null; facesReady = false; computeFaces(); }
    else draw();
    return;
  }
  if (S.box){
    const [ax,ay] = s2w(Math.min(S.box.x0,S.box.x1), Math.min(S.box.y0,S.box.y1));
    const [bx,by] = s2w(Math.max(S.box.x0,S.box.x1), Math.max(S.box.y0,S.box.y1));
    const got = edges.filter(e => e.pts.some(p => p[0]>=ax&&p[0]<=bx&&p[1]>=ay&&p[1]<=by)).map(e => e.id);
    if (S.box.add){
      const next = new Set(S.selEdge);
      for (const id of got) next.add(id);
      S.selEdge = next;
    }else{
      S.selEdge = new Set(got);
    }
    S.box = null; renderSel(); draw();
  }
  S.drag = null;
});

cv.addEventListener('wheel', e => {
  e.preventDefault();
  const r = cv.getBoundingClientRect();
  const mx = e.clientX-r.left, my = e.clientY-r.top;
  const [wx,wy] = s2w(mx,my);
  const k = Math.exp(-e.deltaY*0.0016);
  S.scale = Math.max(0.04, Math.min(6, S.scale*k));
  S.tx = mx - wx*S.scale; S.ty = my - wy*S.scale;
  bgKey = ''; draw();
}, {passive:false});

cv.addEventListener('dblclick', e => { if (S.mode === 'draw' && S.draft) commitDraft(); });

window.addEventListener('keydown', e => {
  const t = e.target;
  if (t && (t.tagName==='INPUT'||t.tagName==='SELECT'||t.tagName==='TEXTAREA')) return;
  // 工具快捷键：1 选择 / 2 画边界 / 3 沿水系 / 4 闭环 / 5 生成地块
  const MODE_KEYS = { '1':'sel', '2':'draw', '3':'river', '4':'loop', '5':'parcel' };
  if (!e.ctrlKey && !e.metaKey && !e.altKey && MODE_KEYS[e.key]){ e.preventDefault(); setMode(MODE_KEYS[e.key]); return; }
  // 地形快捷键：Q 普通 / W 山地 / E 河道 / R 湖泊（选中地块时）
  if (S.selRealm && !e.ctrlKey && !e.metaKey && !e.altKey){
    const T = { q:'plain', w:'mountain', e:'river', r:'lake' }[String(e.key).toLowerCase()];
    const rr = T && realms.find(x => x.id === S.selRealm);
    if (rr){ e.preventDefault(); setTerrain(rr, T); return; }
  }
  if (e.key === 'Escape'){ S.draft = null; S.riverAnchor = null; S.selEdge = new Set(); S.selRealm = null; renderSel(); draw(); }
  if (e.key === 'Enter'){
    if (S.draft){ S.mode === 'loop' ? commitLoop() : commitDraft(); return; }
    // 没有草稿时：取消当前选择（选中了边界线或地块）
    if (S.selEdge.size || S.selRealm){
      e.preventDefault();
      S.selEdge = new Set(); S.selRealm = null;
      renderSel(); renderList(); draw();
      return;
    }
  }
  if (e.key === 'Delete' || e.key === 'Backspace'){
    if (S.draft){
      e.preventDefault();
      if (S.draft.pts.length > 1){ S.draft.pts.pop(); S.draft.end = null; }
      else { S.draft = null; }
      draw();
      return;
    }
    if (S.selEdge.size || S.selRealm){ e.preventDefault(); deleteSelection(); }
    return;
  }
  if ((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='z'){ e.preventDefault(); undo(); }
  if (e.key === '0') fit();
});

// 删除当前选中：优先边界线，其次地块
function deleteSelection(){
  if (S.selEdge.size){
    snap();
    const n = S.selEdge.size;
    edges = edges.filter(e => !S.selEdge.has(e.id));
    S.selEdge = new Set(); FACES = null; facesReady = false;
    scheduleSave(); scheduleFaces(); renderSel(); renderList(); draw();
    toast('已删除 ' + n + ' 条边界线');
    return;
  }
  if (S.selRealm){
    const r = realms.find(x => x.id === S.selRealm);
    if (!r) { S.selRealm = null; return; }
    if (!confirm('删除地块「' + (r.name || r.id) + '」？')) return;
    dropRealm(r);
  }
}

/* ================= 草稿 ================= */
// 地块地形：普通 / 山地 / 河道 / 湖泊
// 河道与湖泊同属"水域"，后续按可通船处理；它们的块由水系数据自动切分（见 docs），
// 这里保留手工标定的能力，方便先把河道附近的陆地标成"河道"做试验。
const TERRAIN_NAME = { plain:'普通', mountain:'山地', river:'河道', lake:'湖泊' };
function hex2rgb(h){
  const m = /^#?([0-9a-f]{6})$/i.exec(h || '');
  if (!m) return [128, 128, 128];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function rgb2hex(r, g, b){
  const to = v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0');
  return '#' + to(r) + to(g) + to(b);
}
function mixHex(a, b, k){
  const A = hex2rgb(a), B = hex2rgb(b);
  return rgb2hex(A[0]*(1-k)+B[0]*k, A[1]*(1-k)+B[1]*k, A[2]*(1-k)+B[2]*k);
}
// 双名法：专名 + 类别（临淄·都 / 夜·邑 / 淮北·地）。老数据只有整名，加载时拆一次
const NAME_KINDS = ['都','邑','地','城','山','部','关','津'];
function splitPlaceName(full){
  const s = (full || '').trim();
  if (!s || s === '未命名') return { name:'', kind:'' };
  const last = s.slice(-1);
  if (s.length > 1 && NAME_KINDS.indexOf(last) >= 0) return { name: s.slice(0, -1), kind: last };
  return { name: s, kind: '' };
}
function placeName(r){ return ((r && r.name) || '') + ((r && r.kind) || ''); }
// claim → {name, kind}：带 kind 字段的按原样，老数据（只有整名）拆一次
function nameFields(c){
  if (c && typeof c.kind === 'string') return { name: c.name || '', kind: c.kind };
  return splitPlaceName(c && c.name);
}
function terrainBase(base, terrain){
  if (terrain === 'lake') return '#8ec3d8';
  if (terrain === 'river') return '#7fb6cc';
  if (terrain === 'mountain') return mixHex(base, '#7d6a52', 0.5);
  return base;
}
// 设置地块地形（右侧下拉与 Q/W/E 共用）
function setTerrain(r, t){
  if (!r || !TERRAIN_NAME[t]) return;
  r.terrain = t;
  if (r._claim) r._claim.terrain = t;
  scheduleSave(); draw(); renderList();
  toast('「' + (r.name || r.id) + '」地形：' + TERRAIN_NAME[t]);
}

// 地块编号：唯一、只增不减；格式 p0001
function nextRealmId(){
  let max = 0;
  for (const r of realms){
    const m = /^[pq](\d+)$/.exec(r.id || '');
    if (m) max = Math.max(max, +m[1]);
  }
  return 'p' + String(max + 1).padStart(4, '0');
}

// 地块配色：黄金角均匀散开，同一编号永远同一颜色
function hslHex(h, s, l){
  s /= 100; l /= 100;
  const c = (1 - Math.abs(2*l - 1)) * s;
  const hp = h / 60, x = c * (1 - Math.abs(hp % 2 - 1));
  let r = 0, g = 0, b = 0;
  if (hp < 1){ r = c; g = x; }
  else if (hp < 2){ r = x; g = c; }
  else if (hp < 3){ g = c; b = x; }
  else if (hp < 4){ g = x; b = c; }
  else if (hp < 5){ r = x; b = c; }
  else { r = c; b = x; }
  const m = l - c / 2;
  const to = v => Math.round((v + m) * 255).toString(16).padStart(2, '0');
  return '#' + to(r) + to(g) + to(b);
}
function parcelColor(id){
  const m = /(\d+)/.exec(id || '');
  const n = m ? +m[1] : 0;
  return hslHex((n * 137.508) % 360, 45, 60);
}

// 环的代表点：面积重心；落在环外就沿边找内侧点（不依赖 geom.js，单测也能跑）
function ringRep(ring){
  if (!ring || ring.length < 4) return ring && ring[0] ? ring[0].slice() : [0,0];
  let a = 0, cx = 0, cy = 0;
  for (let i = 0; i + 1 < ring.length; i++){
    const cr = ring[i][0]*ring[i+1][1] - ring[i+1][0]*ring[i][1];
    a += cr; cx += (ring[i][0]+ring[i+1][0])*cr; cy += (ring[i][1]+ring[i+1][1])*cr;
  }
  a /= 2;
  if (Math.abs(a) > 1e-6){
    const c = [cx/(6*a), cy/(6*a)];
    if (pointInPoly(c, ring)) return c;
  }
  for (let i = 0; i + 1 < ring.length; i++){
    const p = ring[i], q = ring[i+1];
    const dx = q[1]-p[1], dy = -(q[0]-p[0]);
    const L = Math.hypot(dx, dy) || 1;
    for (const d of [2, 5, 10, 20]){
      const x = (p[0]+q[0])/2 + dx/L*d, y = (p[1]+q[1])/2 + dy/L*d;
      if (pointInPoly([x, y], ring)) return [x, y];
    }
  }
  return ring[0].slice();
}
function repairRealmIds(){
  const seen = new Set();
  let n = 0;
  for (const r of realms){
    if (!seen.has(r.id)){ seen.add(r.id); continue; }
    r.id = nextRealmId(); seen.add(r.id); n++;
    if (S.selRealm === r.id) S.selRealm = r.id;
  }
  return n;
}

// 编号：取现有最大数字后缀 + 1，删过线也不会撞号
// 修复历史数据里的重复编号（同 id 的第二条起重新编号）
function repairEdgeIds(){
  const seen = new Set();
  let n = 0;
  for (const e of edges){
    if (!seen.has(e.id)){ seen.add(e.id); continue; }
    e.id = nextEdgeId(); seen.add(e.id); n++;
  }
  return n;
}

function nextEdgeId(){
  let max = 0;
  for (const e of edges){
    const m = /^b(\d+)$/.exec(e.id || '');
    if (m) max = Math.max(max, +m[1]);
  }
  return 'b' + String(max + 1).padStart(3, '0');
}

function commitDraft(){
  const d = S.draft;
  if (!d || d.pts.length < 2){ toast('至少要两个点'); return; }
  if (!d.start){ toast('起点没有吸附到水系上'); return; }
  if (!d.end){ toast('终点必须吸附到海岸线 / 河流 / 湖泊 / 其他边界线上'); return; }
  if (d.pts.length < 2) return;
  snap();
  const id = nextEdgeId();
  edges.push({ id, pts:d.pts.map(p => [Math.round(p[0]*10)/10, Math.round(p[1]*10)/10]),
               ends:[{kind:d.start.kind, id:d.start.id, idx:d.start.idx, x:d.start.x, y:d.start.y, ok:true},
                     {kind:d.end.kind, id:d.end.id, idx:d.end.idx, x:d.end.x, y:d.end.y, ok:true}] });
  S.draft = null; scheduleSave(); renderSel(); draw();
}

// 闭环工具：首尾自己咬上就成环；起点如果落在已知点上，拒绝生成
function commitLoop(){
  const d = S.draft;
  if (!d || d.pts.length < 3){ toast('闭环至少要三个点'); return; }
  if (d.startSnap){
    toast('起点落在已知点（' + d.startSnap.kind + '）上，请改用「画边界」');
    S.draft = null; draw(); return;
  }
  const ring = d.pts.concat([[d.pts[0][0], d.pts[0][1]]]).map(
    p => [Math.round(p[0]*10)/10, Math.round(p[1]*10)/10]);
  const area = polyArea(ring);
  if (area < 500){ toast('这个环太小（' + Math.round(area) + ' px²）'); return; }
  snap();
  const id = nextEdgeId();
  edges.push({ id, closed:true, pts:ring, ends:[] });
  S.draft = null; FACES = null; facesReady = false;
  log('闭环边界线', { id, 点数: ring.length, 面积: Math.round(area) });
  scheduleSave(); renderSel(); scheduleFaces(); draw();
  toast('闭环边界线已生成：' + Math.round(area).toLocaleString() + ' px²');
}

/* ================= 侧栏 ================= */
function renderSel(){
  const box = $('edgeBox');
  const ids = [...S.selEdge];
  $('sSel').textContent = ids.length;
  if (!ids.length){
    box.innerHTML = '<div class="hint">「画边界」逐点画；「沿水系」直接点河/海岸取一段。<br>画完框选多条线，按 <b>5</b> 生成地块。</div>';
    renderRealmBox();
    return;
  }
  box.innerHTML = ids.map(id => {
    const e = edges.find(x => x.id === id);
    const a = e.ends ? e.ends[0] : null, b = e.ends ? e.ends[1] : null;
    const lab = x => x ? (x.kind === 'river' ? '河' : x.kind === 'coast' ? '岸' : x.kind === 'lake' ? '湖' : '界') : '—';
    return '<div class="erow" data-id="' + id + '"><span class="tag">' + id + '</span>' +
      '长 ' + Math.round(polyLen(e.pts)) + 'px · ' + e.pts.length + ' 点 · ' +
      (e.closed ? '闭环' : ('两端 ' + lab(a) + '/' + lab(b))) +
      '<span class="x">✕</span></div>';
  }).join('') +
  '<div class="fld"><button id="bDelEdge" style="flex:1">删除选中的 ' + ids.length + ' 条边界线</button></div>';
  box.querySelectorAll('.erow').forEach(row => {
    row.querySelector('.x').onclick = () => {
      snap(); edges = edges.filter(e => e.id !== row.dataset.id);
      S.selEdge.delete(row.dataset.id); scheduleSave(); renderSel(); draw();
    };
  });
  $('bDelEdge').onclick = () => {
    snap(); edges = edges.filter(e => !S.selEdge.has(e.id));
    S.selEdge = new Set(); scheduleSave(); renderSel(); draw();
  };
  renderRealmBox();
}
function polyLen(pts){ let s=0; for(let i=0;i+1<pts.length;i++) s += Math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1]); return s; }

function renderRealmBox(){
  const box = $('realmBox');
  const ids = [...S.selEdge];
  if (S.selRealm){
    const r = realms.find(x => x.id === S.selRealm);
    if (!r){ S.selRealm = null; return renderRealmBox(); }
    box.innerHTML =
      '<div class="fld"><span>编号</span><span class="tag">' + r.id + '</span></div>' +
      '<div class="fld"><span>前缀</span><input id="rName" value="' + esc(r.name||'') + '" placeholder="例：临淄"></div>' +
      '<div class="fld"><span>后缀</span><input id="rKind" list="kindList" value="' + esc(r.kind||'') + '" placeholder="例：都 / 邑 / 地"></div>' +
      '<datalist id="kindList">' + NAME_KINDS.map(k => '<option value="' + k + '">').join('') + '</datalist>' +
      '<div class="fld"><span>地形</span><select id="rTerrain">' +
        ['plain','mountain','river','lake'].map(t =>
          '<option value="' + t + '"' + ((r.terrain||'plain') === t ? ' selected' : '') + '>' +
          TERRAIN_NAME[t] + '</option>').join('') +
      '</select></div>' +
      '<div class="fld"><span>备注</span><input id="rNote" value="' + esc(r.note||'') + '" placeholder="写点只有你看得懂的说明"></div>' +
      '<div class="fld"><span>国家</span><input id="rNation" list="natList" placeholder="选或直接输入国名"' +
        ' value="' + esc((nations.find(n => n.id === r.nation) || {}).name || '') + '"></div>' +
      '<datalist id="natList">' + nations.map(n =>
        '<option value="' + esc(n.name) + '">' + esc(n.state || '') + '</option>').join('') + '</datalist>' +
      '<div class="fld"><span>地方</span><input id="rFaction" value="' + esc(r.faction||'') + '" placeholder="留空 = 中央直辖"></div>' +
      '<div class="fld"><span>面积</span><span class="tag">' + Math.round(r.area||0).toLocaleString() + ' px²</span></div>' +
      '<div class="fld"><span>城邑</span><span id="rCount" class="tag">—</span></div>' +
      '<div class="fld"><span></span><button id="bApply">应用归属</button><button id="bDelRealm">删除地块</button></div>';
    $('rName').oninput = e => { r.name = e.target.value; scheduleSave(); renderList(); };
    $('rKind').oninput = e => { r.kind = e.target.value.trim(); scheduleSave(); renderList(); };
    $('rTerrain').onchange = e => { setTerrain(r, e.target.value); };
    $('rNote').oninput = e => { r.note = e.target.value; scheduleSave(); renderList(); };
    $('rNation').onchange = e => {
      const txt = (e.target.value || '').trim();
      if (!txt){ r.nation = ''; }
      else {
        let hit = nations.find(n => n.name === txt || n.state === txt || n.id === txt);
        if (!hit){
          hit = { id: 'N' + Date.now().toString(36), name: txt, state: '',
                  color: PALETTE[nations.length % PALETTE.length] };
          nations.push(hit);
          toast('已新建国家「' + txt + '」，可在「国家…」里补全称');
          if ($('mgr').classList.contains('on')) renderMgr();
        }
        r.nation = hit.id;
      }
      if (r._claim) r._claim.nation = r.nation;
      scheduleSave(); draw(); renderList(); fillRealmCount(r);
      renderRealmBox();
    };
    log('选中地块', { id: r.id, nation: r.nation || '', faction: r.faction || '',
                     面积: Math.round(r.area || 0), 洞: (r.holes || []).length,
                     seed: (r.seed || []).map(v => Math.round(v)) });
    $('rFaction').oninput = e => {
      r.faction = e.target.value;
      if (r._claim) r._claim.faction = r.faction;     // 数据源是 claims，必须写回去
      scheduleSave(); renderList();
    };
    $('bApply').onclick = () => applyRealm(r);
    $('bDelRealm').onclick = () => {
      if (!confirm('删除疆域？里面的城邑会变回无归属。')) return;
      dropRealm(r);
    };
    fillRealmCount(r);
    // 每次换选地块，把侧边栏滚到"地块"这一段（清单太长，否则要手动往回滚）
    if (S._shownRealm !== r.id){
      S._shownRealm = r.id;
      requestAnimationFrame(() => {
        const side = $('side'); if (!side) return;
        side.scrollTo({ top: Math.max(0, box.offsetTop - 8), behavior: 'smooth' });
      });
    }
    return;
  }
  S._shownRealm = null;
  if (!ids.length){ box.innerHTML = '<div class="hint">选中若干边界线后按 <b>5</b>（生成地块），系统会用周围水系补全缺口；开「严格闭环」则只认你画的边。</div>'; return; }
  box.innerHTML = '<div class="hint">已选 <b>' + ids.length + '</b> 条边界线。按 <b>5</b> 生成地块。</div>';
}
function fillRealmCount(r){
  const el = $('rCount'); if (!el || !r.ring) return;
  const inIt = o => inPatch(o.x, o.y, r);
  const cs = cities.filter(inIt), gs = regions.filter(inIt);
  const pop = cs.reduce((a, c) => a + (c.pop || 0), 0) + gs.reduce((a, g) => a + (g.pop || 0), 0);
  el.textContent = cs.length + ' 城 · ' + gs.length + ' 部族 · ' + pop.toFixed(1) + ' 万人';
}
function renderList(){
  const box = $('listBox');
  if (!realms.length){ box.innerHTML = '<div class="hint">还没有疆域。</div>'; return; }
  box.innerHTML = '<div class="fld" style="padding:0 0 8px"><button id="bClearClaims" style="flex:1">清空全部地块（' + realms.length + '）</button></div>' +
    realms.map(r => {
    const nat = nations.find(n => n.id === r.nation);
    const label = nat ? (nat.state ? (nat.name + '·' + nat.state) : nat.name) : '未定';
    return '<div class="erow" data-id="' + r.id + '">' +
      '<span class="tag">' + r.id + '</span> ' +
      '<b>' + esc(placeName(r) || '未命名') + '</b> <span class="tag">' + label + '</span> ' +
      (r.terrain && r.terrain !== 'plain' ? '<span class="tag">' + (TERRAIN_NAME[r.terrain] || '') + '</span> ' : '') +
      (r.note ? esc(r.note) : '') +
      ' <span class="tag">' + Math.round(r.area || 0).toLocaleString() + ' px²</span>' +
      '<span class="x">✕</span></div>';
  }).join('');
  if ($('bClearClaims')) $('bClearClaims').onclick = () => {
    if (!confirm('清空全部地块？城邑归属会一并清空。')) return;
    snap();
    claims = [];
    realms = [];
    S.selRealm = null; S.selRealmNation = null;
    for (const k in owner) delete owner[k];
    scheduleSave(); saveOwnership(); renderSel(); renderList(); draw();
    toast('已清空全部地块');
  };
  box.querySelectorAll('.erow').forEach(row => {
    row.onclick = ev => {
      if (ev.target.classList.contains('x')) return;
      S.selRealm = row.dataset.id;
      const r = realms.find(x => x.id === S.selRealm);
      if (r && r.ring) center(r.ring[0][0], r.ring[0][1], Math.max(S.scale, 0.5));
      renderSel(); draw();
    };
    row.querySelector('.x').onclick = () => {
      const r = realms.find(x => x.id === row.dataset.id);
      if (r && confirm('删除疆域「' + (r.name || r.id) + '」？里面的城邑会变回无归属。')) dropRealm(r);
    };
  });
}

/* ================= 生成 & 应用 ================= */
function doBuildRealm(){
  const ids = [...S.selEdge];
  if (!ids.length){ toast('先选中边界线'); return; }

  // 单条自身闭合的边界线：直接当疆域，不需要补全
  if (ids.length === 1){
    const e = edges.find(x => x.id === ids[0]);
    const a0 = e.pts[0], a1 = e.pts[e.pts.length-1];
    if (e.pts.length >= 4 && (e.closed || Math.hypot(a0[0]-a1[0], a0[1]-a1[1]) <= 2)){
      const ring = e.pts.slice();
      let area = 0;
      for (let i=0;i+1<ring.length;i++) area += ring[i][0]*ring[i+1][1] - ring[i+1][0]*ring[i][1];
      area = Math.abs(area)/2;
      if (area < 500){ toast('这个环太小（' + Math.round(area) + ' px²）'); return; }
      const { holes: holes0, absorbed: absorbed0 } = resolveClash(ring);
      if (absorbed0.length) realms = realms.filter(x => !absorbed0.includes(x.id));
      snap();
      const id = nextRealmId();
      realms.push({ id, name:'', kind:'', note:'', nation:'', faction:'', edges:[e.id], ring, holes:holes0, area,
                    color: parcelColor(id) });
      S.selRealm = id;
      toast('闭合边界线已转为地块：' + Math.round(area).toLocaleString() + ' px²' +
            (absorbed0.length ? ('；吸收 ' + absorbed0.join('、')) : ''));
      scheduleSave(); renderSel(); renderList(); draw();
      return;
    }
  }

  const r = buildRealm(ids);
  if (r.error){ toast(r.error); return; }

  // 相交处理：完全在内部的邻居 → 挖洞保留；部分相交的才吸收
  const { holes, absorbed } = resolveClash(r.ring);
  if (absorbed.length) realms = realms.filter(x => !absorbed.includes(x.id));
  snap();
  const id = nextRealmId();
  const realm = { id, name:'', kind:'', nation:'', edges:r.used, ring:r.ring, holes, area:r.area,
                  color: parcelColor(id) };
  realms.push(realm);
  S.selRealm = id;
  toast('地块 ' + id + ' 已生成：' + Math.round(r.area).toLocaleString() + ' px²' +
        (holes.length ? ('；挖出 ' + holes.length + ' 个洞') : '') +
        (absorbed.length ? ('；吸收 ' + absorbed.join('、')) : ''));
  scheduleSave(); renderSel(); renderList(); draw();
  openNameDialog(realm);
}

// 从一个已闭合的面直接生成地块（点面即生成）；生成后上色并给唯一编号
function createParcelFromFace(f){
  if (!f || !f.ring || f.ring.length < 4){ toast('这个面不完整，没法生成地块'); return; }
  const ring = f.ring.slice();
  const rep = ringRep(ring);
  const dup = realms.find(r => r.ring && r.ring.length > 2 && inPatch(rep[0], rep[1], r));
  if (dup){
    S.selRealm = dup.id; renderSel(); renderList(); draw();
    toast('这块已经生成过了：' + dup.id);
    return;
  }
  const area = polyArea(ring);
  if (area < 300){ toast('这块太小（' + Math.round(area) + ' px²）'); return; }
  snap();
  const id = nextRealmId();
  const realm = { id, name:'', kind:'', note:'', nation:'', faction:'',
                  edges:[...S.selEdge], ring, holes:(f.holes || []).slice(), area,
                  color: parcelColor(id) };
  realms.push(realm);
  S.selRealm = id;
  log('生成地块', { id, 面积: Math.round(area), 洞: realm.holes.length });
  scheduleSave(); renderSel(); renderList(); draw();
  toast('地块 ' + id + ' 已生成：' + Math.round(area).toLocaleString() + ' px²' +
        (realm.holes.length ? ('；' + realm.holes.length + ' 个洞') : ''));
  openNameDialog(realm);
}

async function saveOwnership(){
  try{
    const res = await fetch('/api/ownership/save', { method:'POST',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify({ owner }) });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return true;
  }catch(e){ return e.message; }
}

async function applyRealm(r){
  if (!r.nation){ toast('先指定国家'); return; }
  snap();
  let n = 0, skipped = 0;
  const others = realms.filter(x => x !== r && x.nation && x.nation !== r.nation && x.ring);
  for (const c of cities){
    if (!inPatch(c.x, c.y, r)) continue;
    if (others.some(x => pointInPoly([c.x, c.y], x.ring))){ skipped++; continue; }  // 真在别国地块里才跳过
    owner[c.id] = { n: r.nation, f: r.faction || '' }; n++;
  }
    let ng = 0;
  for (const g of regions){
    if (!inPatch(g.x, g.y, r)) continue;
    if (others.some(x => pointInPoly([g.x, g.y], x.ring))) continue;
    owner[g.id] = { n: r.nation, f: r.faction || '' }; ng++;
  }
const nm = (nations.find(x => x.id === r.nation) || {}).name || r.nation;
  draw();
  const ok = await saveOwnership();
  const skipTxt = skipped ? ('；' + skipped + ' 座城已属他国，未覆盖') : '';
  const gTxt = ng ? ('、' + ng + ' 个部族') : '';
  toast(ok === true ? (n + ' 个城邑已归入 ' + nm + skipTxt)
                    : (n + ' 个城邑已归入 ' + nm + skipTxt + '（写盘失败：' + ok + '）'));
}

// 删疆域 → 里面的城池变无归属
async function dropRealm(r){
  snap();
  let n = 0;
  for (const c of cities){
    if (inPatch(c.x, c.y, r) && owner[c.id] && owner[c.id].n === r.nation){
      delete owner[c.id]; n++;
    }
  }
  // 真正的数据是 claims：按 seed 删掉对应那条
  if (r._claim) claims = claims.filter(c => c !== r._claim);
  else claims = claims.filter(c => !(c.seed && r.seed && c.seed[0] === r.seed[0] && c.seed[1] === r.seed[1]));
    for (const g of regions){
    if (inPatch(g.x, g.y, r) && owner[g.id] && owner[g.id].n === r.nation){
      delete owner[g.id]; n++;
    }
  }
realms = realms.filter(x => x !== r);
  if (S.selRealm === r.id) S.selRealm = null;
  draw(); renderSel(); renderList(); scheduleSave();
  const ok = await saveOwnership();
  toast(ok === true ? ('疆域已删除，' + n + ' 个城邑改为无归属')
                    : ('疆域已删除，' + n + ' 城改无归属（写盘失败：' + ok + '）'));
}

/* ================= 存盘 ================= */
let saveTimer=null, saving=false, lastSave='';
function scheduleSave(){ clearTimeout(saveTimer); saveTimer = setTimeout(pushSave, 700); }
async function pushSave(){
  if (saving) return; saving = true;
  try{
    // 地块只存种子点，几何由面推导
    const outClaims = realms.map(r => ({
      seed: r.seed || (r.ring && ringRep(r.ring)),
      id: r.id || '', name: r.name || '', kind: r.kind || '', color: r.color || '',
      terrain: r.terrain || 'plain',
      nation: r.nation || '', faction: r.faction || '', note: r.note || '',
      ring: r.ring || null, holes: r.holes || [], area: Math.round(r.area || 0)
    })).filter(c => c.seed || c.ring);
    // 保底：没被映射成地块的老认领（只有种子点）原样留在文件里，
    // 免得一次"按面重算"就把数据从存档里抹掉
    for (const c of claims){
      if (Array.isArray(c.ring) && c.ring.length >= 4) continue;
      const dup = outClaims.some(x =>
        (c.id && x.id === c.id) ||
        (c.seed && x.seed && Math.hypot(x.seed[0] - c.seed[0], x.seed[1] - c.seed[1]) < 1));
      if (!dup) outClaims.push(Object.assign({}, c));
    }
    claims = outClaims;          // 内存也同步：迁移写回的几何下一轮就能直接用
    const body = JSON.stringify({version:2, canvas:[W,H], edges, claims: outClaims});   // nations 单独存 nations.json
    try{
      // 只有国家表真的改了才写：否则每次存边界都会把 nations.json 用内存里的旧色盖回去
      const nj = JSON.stringify(nations);
      if (nj !== nationsSaved){
        await fetch('/api/nations/save', {method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({version:1, nations})});
        nationsSaved = nj;
      }
    }catch(_){}
    const r = await fetch('/api/borders/save', {method:'POST',
      headers:{'Content-Type':'application/json'}, body});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    lastSave = new Date().toLocaleTimeString();
  }catch(e){ lastSave = '存盘失败：' + e.message; }
  finally{ saving = false; updateStatus(); }
}

/* ================= 撤销 ================= */
const hist = [], fut = [];
// 快照必须包含 realms：地块是内存对象，只存 edges/claims 会在撤销时把它们全丢掉
function snapshot(){
  return JSON.stringify({
    edges, claims, owner,
    realms: realms.map(r => ({
      id:r.id, name:r.name || '', note:r.note || '', terrain:r.terrain || 'plain',
      color:r.color || '', nation:r.nation || '', faction:r.faction || '',
      edges:r.edges || [], ring:r.ring, holes:r.holes || [], area:r.area, seed:r.seed || null
    }))
  });
}
function snap(){ hist.push(snapshot()); if (hist.length>60) hist.shift(); fut.length = 0; }
function applyState(s){
  const o = JSON.parse(s);
  edges = o.edges || [];
  claims = o.claims || [];
  owner = o.owner || {};
  // 有 realms 就直接还原；老快照（没有 realms 字段）才退回"按面重算"
  const hadRealms = Array.isArray(o.realms);
  if (hadRealms) realms = o.realms.map(r => Object.assign({}, r, { _claim: null }));
  S.selEdge = new Set(); S.selRealm = null; S.selRealmNation = null; S.draft = null;
  FACES = null; facesReady = false;
  renderSel(); draw(); scheduleSave();
  if (!hadRealms && window.Geom) computeFaces();
}
function undo(){ if(!hist.length){ log('撤销：无可撤销'); return; } fut.push(snapshot()); const s = hist.pop(); log('撤销 → 剩 ' + hist.length + ' 步'); applyState(s); }
function redo(){ if(!fut.length){ log('重做：无可重做'); return; } hist.push(snapshot()); const s = fut.pop(); log('重做 → 剩 ' + fut.length + ' 步'); applyState(s); }

/* ================= 日志 ================= */
const LOG = [];
function log(msg, data){
  const t = new Date().toTimeString().slice(0, 8);
  let line = '[' + t + '] ' + msg;
  if (data !== undefined){
    try{ line += ' ' + JSON.stringify(data, (k, v) => (typeof v === 'number' ? Math.round(v * 10) / 10 : v)); }
    catch(_){ line += ' ' + String(data); }
  }
  LOG.push(line);
  if (LOG.length > 500) LOG.shift();
  const box = $('logBox');
  if (box && box.style.display !== 'none') box.textContent = LOG.slice(-200).join('\n');
}
function dumpLog(){
  const head = [
    '# 国界编辑器日志 ' + new Date().toISOString(),
    '# 边界线 ' + edges.length + ' 条 · 认领 ' + claims.length + ' 条 · 面 ' + (FACES ? FACES.length : 'null'),
    ''
  ].join('\n');
  const blob = new Blob([head + LOG.join('\n')], {type: 'text/plain;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'border-editor-log-' + Date.now() + '.txt';
  a.click();
}

/* ================= 面（平面划分） ================= */
let FACES = null, selFace = null, FACES_WATER = null;
// 用 claims 的种子点找回面，重建 realms（渲染与面板沿用原来的代码）
function rebuildRealms(){
  if (!facesReady || !FACES) return;
  const byFace = new Map();          // 一个面只留一条，后写的覆盖前面的
  const byId = new Map(FACES.map(f => [f.id, f]));
  for (const c of claims){
    if (Array.isArray(c.ring) && c.ring.length >= 4) continue;   // 有几何的下面直接还原
    // 优先用认领时记下的面 id；面重算过（id 变了）再退回按种子点定位
    let f = c.face ? byId.get(c.face) : null;
    // 存的 id 必须真的包含这个种子点，否则说明编号过期，按种子点重定位并回写
    if (!f || !window.Geom.pointInRing(c.seed[0], c.seed[1], f.ring)){
      const bySeed = faceAt(c.seed[0], c.seed[1]);
      if (bySeed && bySeed !== f){
        log('认领重定位', { from: f ? f.id : null, to: bySeed.id, seed: c.seed });
        c.face = bySeed.id;
        f = bySeed;
      } else if (!f){
        f = bySeed;
      }
    }
    if (!f){ log('认领无法归位', { face: c.face || null, seed: c.seed }); continue; }
    // 两个认领落到同一个面（比如河被拿掉后左右两半合成一块）：保留信息多的那条
    const prev = byFace.get(f.id);
    const score = c2 => (c2.name ? 2 : 0) + (c2.terrain && c2.terrain !== 'plain' ? 1 : 0) + (c2.id ? 1 : 0);
    if (!prev || score(c) > score(prev.claim)){
      if (prev) log('认领合并', { face: f.id, 保留: c.id || '?', 丢弃: prev.claim.id || '?' });
      byFace.set(f.id, { ring: f.ring, area: f.area, holes: f.holes || [], seed: c.seed, claim: c });
    }
  }
  // 同一国家认领了"大面 + 里面那个洞"时，把洞填掉，否则会看成两块
  const claimedFaces = new Map();     // face.id -> nation
  for (const [fid, v] of byFace) claimedFaces.set(fid, v.claim.nation);
  for (const [fid, v] of byFace){
    if (!v.holes || !v.holes.length) continue;
    v.holes = v.holes.filter(h => {
      const hf = FACES.find(x => x.ring === h);
      if (!hf) return true;
      const hn = claimedFaces.get(hf.id);
      return !(hn && hn === v.claim.nation);      // 同国 → 洞填掉
    });
  }

  // 只靠平面划分给的洞不够：同一连通分量里的嵌套面不会被算成洞，
  // 两层半透明叠加就会更深。这里按几何再补一遍。
  {
    const list = [...byFace.values()];
    const allFaces = (FACES || []).filter(x => !x.outer);
    if (_holeCache.faces !== FACES){ _holeCache.faces = FACES; _holeCache.map = new Map(); }
    for (const a2 of list){
      // 每个面的洞只算一次，之后复用（bbox 预筛 + 缓存，避免 O(认领×面×顶点)）
      const ab = bboxOf(a2.ring);
      let extra = _holeCache.map.get(a2.ring);
      if (extra) { /* 命中缓存 */ }
      else {
        extra = [];
        for (const b2 of allFaces){
          if (b2.area >= a2.area) continue;
          if (b2.ring === a2.ring) continue;
          const bb = bboxOf(b2.ring);
          if (bboxOutside(bb, ab)) continue;
          if (window.Geom.pointInRing(b2.ring[0][0], b2.ring[0][1], a2.ring)) extra.push(b2.ring);
        }
        _holeCache.map.set(a2.ring, extra);
      }
      const sig = h => h.map(q => q[0].toFixed(1) + ',' + q[1].toFixed(1)).join(';');
      const seen = new Set();
      const uniq = [];
      for (const h of extra){
        const k = sig(h);
        if (seen.has(k)) continue;
        seen.add(k);
        uniq.push(h);
      }
      a2.holes = uniq;          // 直接覆盖：重复洞会让 evenodd 反转，把洞填实
    }
  }

  const out = [];
  for (const [fid, v] of byFace){
    // 编号/名称/配色跟随 claim 落盘；老数据没有就现编一个，保证不丢
    const cid = v.claim.id || ('p' + String(out.length + 1).padStart(4, '0'));
    const nm = nameFields(v.claim);
    out.push({ id: cid, name: nm.name, kind: nm.kind, note: v.claim.note || '',
               color: v.claim.color || parcelColor(cid),
               terrain: v.claim.terrain || 'plain',
               nation: v.claim.nation || '', faction: v.claim.faction || '',
               ring: v.ring, area: v.area, holes: v.holes, seed: v.seed, edges: [], _claim: v.claim });
  }
  // 有几何的 claim 直接还原，不再依赖"按面重算"——这样面怎么变都不会丢地块
  const hasGeom = c => Array.isArray(c.ring) && c.ring.length >= 4;
  for (const c of claims){
    if (!hasGeom(c)) continue;
    if (out.some(r => r.id === c.id)) continue;
    const cid = c.id || ('p' + String(out.length + 1).padStart(4, '0'));
    const nm2 = nameFields(c);
    out.push({ id: cid, name: nm2.name, kind: nm2.kind, note: c.note || '',
               color: c.color || parcelColor(cid), terrain: c.terrain || 'plain',
               nation: c.nation || '', faction: c.faction || '',
               ring: c.ring, holes: c.holes || [], area: c.area || polyArea(c.ring),
               seed: c.seed || null, edges: [], _claim: c });
  }
  realms = out;

  // 线一改，地块的染色区要跟着变：用地块种子在「只按边界线」与「水系全参与」两套面里
  // 各找一次，取面积最接近当前地块的那个；面积跳太多就不贴（防止并进一大块）
  const refit = refitParcels();
  if (refit) scheduleSave();

  // 一次性迁移：老存档只有种子点，没有几何。用旧规则（水系切面）还原出来之后，
  // 立刻把 ring/holes 写回存档，之后就不再依赖重算。
  if (S._migrateSlice !== undefined && realms.length){
    const want = S._migrateSlice;
    S._migrateSlice = undefined;
    scheduleSave();
    toast('已把 ' + realms.length + ' 个地块的几何写进存档');
    if (want !== S.sliceByWater){ S.sliceByWater = want; scheduleFaces(0); }
  }
}

let _faceTimer = null;
function faceSig(f){ return f.ring ? (f.ring.length + ':' + f.ring[0][0].toFixed(1) + ',' + f.ring[0][1].toFixed(1)) : ''; }
function refitParcels(){
  if (!window.Geom || !FACES) return 0;
  const findIn = (faces, x, y) => {
    if (!faces) return null;
    for (const f of faces){
      if (f.outer) continue;
      if (window.Geom.pointInRing(x, y, f.ring)) return f;
    }
    return null;
  };
  const used = new Set();
  let changed = 0;
  for (const r of realms){
    if (r.edges && r.edges.length) continue;          // 由线围出来的，走 syncRealmsForEdge
    if (!r.seed) continue;
    const cands = [findIn(FACES, r.seed[0], r.seed[1]), findIn(FACES_WATER, r.seed[0], r.seed[1])]
      .filter(Boolean);
    let best = null, bestScore = Infinity;
    for (const f of cands){
      const k = faceSig(f);
      if (used.has(k)) continue;
      const ratio = f.area / Math.max(1, r.area || 1);
      if (ratio < 0.5 || ratio > 1.8) continue;       // 面积跳太多：不是这块
      const score = Math.abs(Math.log(ratio));
      if (score < bestScore){ bestScore = score; best = f; }
    }
    if (!best) continue;
    used.add(faceSig(best));
    if (Math.abs((best.area || 0) - (r.area || 0)) > 1){
      r.ring = best.ring; r.holes = best.holes || []; r.area = best.area;
      r.seed = ringRep(r.ring);
      changed++;
    }
  }
  return changed;
}

function scheduleFaces(delay){
  clearTimeout(_faceTimer);
  _faceTimer = setTimeout(computeFaces, delay == null ? 140 : delay);
}
function computeFaces(){
  if (faceBusy) return;
  if (!window.Geom) return;              // 单测环境没有 geom.js
  faceBusy = true;
  toast('正在计算面…');
  setTimeout(() => {
    const t0 = Date.now();
    try{
      const water = [];
      for (const r of S.V.rivers){ const pts = []; for (let i=1;i<r.length;i+=2) pts.push([r[i], r[i+1]]); water.push(pts); }
      for (const c of S.V.coasts){ const pts = []; for (let i=0;i<c.pts.length;i+=2) pts.push([c.pts[i], c.pts[i+1]]); water.push(pts); }
      for (const l of S.V.lakes){ const pts = []; for (let i=0;i<l.pts.length;i+=2) pts.push([l.pts[i], l.pts[i+1]]); water.push(pts); }
      const res = window.Geom.build(
        edges.map(e => e.pts).concat(S.sliceByWater ? water : []), { minArea: 300 });
      FACES = res.faces.map((f, i) => ({ id: 'F' + (i + 1), ring: f.ring, area: f.area,
                                         outer: !!f.outer, holes: f.holes || [],
                                         center: window.Geom.representative(f) }));
      FACES.sort((a2, b2) => b2.area - a2.area);
      FACES.forEach((f, i) => f.id = 'F' + (i + 1));
      // 另一套"水系全参与"的面：只用来给已有地块重新贴合边界（地块当初就是这么切出来的）
      if (S.sliceByWater){
        FACES_WATER = FACES;
      }else{
        try{
          const rw = window.Geom.build(edges.map(e => e.pts).concat(water), { minArea: 300 });
          FACES_WATER = rw.faces.map(f => ({ ring: f.ring, area: f.area, outer: !!f.outer,
                                             holes: f.holes || [] }));
        }catch(_){ FACES_WATER = null; }
      }
      facesReady = true;
      rebuildRealms();
      const nInner = FACES.filter(f => !f.outer).length;
      log('算面', { 面: FACES.length, 内部: nInner, 认领: claims.length, 地块: realms.length,
                    边界: edges.length, 耗时: Date.now() - t0 });
      lastSave = '面 ' + FACES.length + ' / 认领 ' + claims.length + ' / 地块 ' + realms.length + ' (' + (Date.now()-t0) + 'ms)';
      toast('面：' + FACES.length + ' 个（' + (Date.now() - t0) + 'ms）');
      draw(); renderSel(); renderList();
    }catch(e){
      lastSave = '面失败：' + e.message;
      toast('面计算失败：' + e.message);
    }finally{
      faceBusy = false;
    }
  }, 30);
}

function faceAt(wx, wy){
  if (!FACES) return null;
  return window.Geom.locate(FACES, wx, wy);
}

/* ================= 国家管理 ================= */
function renderMgr(){
  const box = $('mgrNations');
  if (!nations.length){
    box.innerHTML = '<div class="hint">还没有国家，点下面新增。</div>';
    return;
  }
  box.innerHTML = '<div class="mhead"><span></span><span>国号</span><span>国家</span><span></span></div>' +
    nations.map(n =>
      '<div class="mrow" data-id="' + n.id + '">' +
        '<input type="color" value="' + n.color + '">' +
        '<input type="text" value="' + esc(n.name) + '" placeholder="齐">' +
        '<input type="text" value="' + esc(n.state || '') + '" placeholder="田氏齐国">' +
        '<span class="x" title="删除">✕</span>' +
      '</div>').join('');
  box.querySelectorAll('.mrow').forEach(row => {
    const n = nations.find(x => x.id === row.dataset.id);
    const [c, nm, st] = row.querySelectorAll('input');
    c.oninput = () => { n.color = c.value; draw(); scheduleSave(); };
    nm.oninput = () => { n.name = nm.value; scheduleSave(); if (S.selRealm) renderSel(); };
    st.oninput = () => { n.state = st.value; scheduleSave(); if (S.selRealm) renderSel(); };
    row.querySelector('.x').onclick = () => {
      if (!confirm('删除国家「' + (n.state || n.name) + '」？相关地块会变成未定。')) return;
      snap();
      nations = nations.filter(x => x !== n);
      for (const r of realms) if (r.nation === n.id) r.nation = '';
      renderMgr(); renderSel(); renderList(); draw(); scheduleSave();
    };
  });
}
$('bNations').onclick = () => { renderMgr(); $('mgr').classList.add('on'); };
$('bMgrClose').onclick = () => $('mgr').classList.remove('on');
$('mgr').onclick = e => { if (e.target.id === 'mgr') $('mgr').classList.remove('on'); };
$('bAddNation').onclick = () => {
  snap();
  nations.push({ id:'N' + Date.now().toString(36), name:'新国号', state:'新国家',
                 color: PALETTE[nations.length % PALETTE.length] });
  renderMgr(); scheduleSave();
};

/* ================= 杂项 ================= */
function toast(msg){ const t = $('toast'); t.textContent = msg; t.classList.add('on');
  clearTimeout(t._t); t._t = setTimeout(() => t.classList.remove('on'), 2200); }
function esc(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;'); }

// ---- 生成地块后的命名弹窗：城内城邑 n 选一 + "其他"自由输入 ----
function citiesInParcel(r){
  const out = [];
  if (typeof cities === 'undefined' || !cities) return out;
  for (const c of cities){
    if (!c || typeof c.x !== 'number') continue;
    if (inPatch(c.x, c.y, r)) out.push(c);
  }
  out.sort((a, b) => (b.pop || 0) - (a.pop || 0));
  return out;
}
function openNameDialog(r){
  const modal = $('nameModal'), list = $('nameList'), input = $('nameInput');
  const cs = citiesInParcel(r);
  $('nameMeta').textContent = '地块 ' + r.id + ' · ' + Math.round(r.area || 0).toLocaleString() + ' px²'
    + (cs.length ? (' · 城内 ' + cs.length + ' 座城邑') : ' · 这块地里没有城邑');
  list.innerHTML = '';
  input.value = r.name || '';
  if (!cs.length){
    list.innerHTML = '<div style="grid-column:1/-1;font-size:12px;color:#756450">没有可选的城邑，直接输入名字即可。</div>';
  }
  for (const c of cs){
    const b = document.createElement('button');
    b.textContent = c.name + (c.kind ? ' · ' + c.kind : '');
    b.title = (c.name || '') + '　人口 ' + (c.pop || 0) + ' 万';
    b.onclick = () => {
      input.value = c.name;
      list.querySelectorAll('button').forEach(x => x.classList.remove('on'));
      b.classList.add('on');
    };
    list.appendChild(b);
  }
  modal.classList.add('on');
  setTimeout(() => input.focus(), 30);

  const onKey = (e) => {
    if (e.key === 'Escape'){ e.stopPropagation(); e.preventDefault(); close(null); }
    else if (e.key === 'Enter'){ e.stopPropagation(); e.preventDefault(); close(input.value.trim() || null); }
  };
  function close(name){
    modal.classList.remove('on');
    document.removeEventListener('keydown', onKey, true);
    if (name){
      r.name = name;
      scheduleSave(); renderList(); renderSel(); toast('已命名：' + name);
    } else {
      renderList(); renderSel();
    }
  }
  document.addEventListener('keydown', onKey, true);
  $('nameOk').onclick = () => close(input.value.trim() || null);
  $('nameSkip').onclick = () => close(null);
}
function updateStatus(){
  $('sEdge').textContent = edges.length;
  $('sRealm').textContent = realms.length;
  $('sZoom').textContent = Math.round(S.scale*100) + '%' +
    (S.drawMs ? (' · ' + S.drawMs.toFixed(1) + 'ms') : '');
  $('sSave').textContent = lastSave ? ('已存盘 ' + lastSave) : '未存盘';
}

/* ================= 启动 ================= */
// 切工具：按钮点击与数字键 1..5 共用
function setMode(m){
  S.mode = m;
  if (m !== 'draw'){ S.draft = null; }
  if (m !== 'river'){ S.riverAnchor = null; S.riverHover = null; }
  document.querySelectorAll('#rail .mode').forEach(x => x.classList.toggle('on', x.dataset.m === m));
  cv.style.cursor = (m === 'draw' || m === 'parcel' || m === 'river') ? 'crosshair' : 'default';
  const bar = $('claimBar');
  if (bar) bar.style.display = 'none';
  if (m === 'parcel' && !FACES) computeFaces();
  draw();
}
document.querySelectorAll('#rail .mode').forEach(b => {
  b.onclick = () => setMode(b.dataset.m);
});
function fillClaimNation(){
  const sel = $('claimNation');
  if (!sel) return;                      // 填色工具已退役
  sel.innerHTML = '<option value="">— 选国家 —</option>' +
    nations.map(n => '<option value="' + n.id + '">' +
      esc(n.state ? (n.name + '·' + n.state) : n.name) + '</option>').join('');
}
$('bFit').onclick = fit;
$('bLayers').onclick = () => {
  const on = $('layers').classList.toggle('on');
  S.layersOpen = $('layers').classList.contains('on');
  savePrefs();
};
if ($('bMore')) $('bMore').onclick = () => $('more').classList.toggle('on');
$('bUndo').onclick = undo;
$('bRedo').onclick = redo;
if ($('bStrict')){
  $('bStrict').checked = !!S.strict;
  $('bStrict').onchange = () => {
    S.strict = $('bStrict').checked;
    savePrefs();
    toast('严格闭环：' + (S.strict ? '开（不用水系找路补全）' : '关（缺口感按水系自动补全）'));
  };
}
// 图层面板展开状态也记住
if (S.layersOpen) $('layers').classList.add('on');
$('bMore').onclick = () => $('more').classList.toggle('on');
$('bSave').onclick = pushSave;
$('bLog').onclick = () => {
  const b = $('logBox');
  const on = b.style.display === 'none';
  b.style.display = on ? 'block' : 'none';
  b.textContent = LOG.slice(-200).join('\n');
  if (on) toast('日志已打开；点「导出」可存成文件');
  else if (confirm('导出日志到文件？')) dumpLog();
};
$('bNuke').onclick = async () => {
  if (!confirm('清空全部边界线、地块与城邑归属？此操作会立刻存盘。')) return;
  snap();
  edges = [];
  claims = [];
  realms = [];
  FACES = null; facesReady = false;
  S.selEdge = new Set(); S.selRealm = null; S.selRealmNation = null; S.draft = null;
  for (const k in owner) delete owner[k];
  renderSel(); renderList(); draw();
  const ok = await pushSave();
  const ok2 = await saveOwnership();
  toast('已清空全部边界线与地块' + (ok === true && ok2 === true ? '' : '（写盘失败）'));
  computeFaces();
};
const LM = {lSea:'sea',lLake:'lake',lCoast:'coast',lRiver:'river',lMount:'mount',lSat:'sat',lRegion:'region',lEdge:'edge',lFill:'fill',lCity:'city',lName:'name',lFace:'face'};
for (const [id,key] of Object.entries(LM)){
  const el = $(id); if (!el) continue;
  el.checked = !!S.layers[key];
  el.onchange = () => {
    S.layers[key] = el.checked;
    bgKey = '';
    savePrefs();
    if (key === 'face' && el.checked && !FACES) computeFaces();
    draw();
  };
}

// 水系是否参与切面（默认关：河流只当屏障，不劈开地块）
if ($('lSliceWater')){
  $('lSliceWater').checked = !!S.sliceByWater;
  $('lSliceWater').onchange = () => {
    S.sliceByWater = $('lSliceWater').checked;
    savePrefs();
    toast('水系切面：' + (S.sliceByWater ? '开（河流会把面切开）' : '关（只按边界线切）'));
    scheduleFaces(0);
  };
}

// 图层透明度：aXxx 滑块 ↔ S.alpha[xxx]
const AMAP = {aSat:'sat',aSea:'sea',aLake:'lake',aCoast:'coast',aRiver:'river',aMount:'mount',aEdge:'edge',aFill:'fill',aCity:'city'};
for (const [id, key] of Object.entries(AMAP)){
  const el = $(id); if (!el) continue;
  const pct = $('p' + id.slice(1));
  const sync = () => {
    const v = Math.round((S.alpha[key] == null ? 1 : S.alpha[key]) * 100);
    el.value = v;
    if (pct) pct.textContent = v;
  };
  sync();
  el.oninput = () => {
    S.alpha[key] = (+el.value) / 100;
    if (pct) pct.textContent = el.value;
    bgKey = '';          // 背景层透明度变了，缓存要重画
    savePrefs();
    scheduleDraw();
  };
}
$('q').addEventListener('keydown', e => {
  if (e.key === 'Enter'){
    const q = e.target.value.trim(); if (!q) return;
    const c = cities.find(x => x.name === q) || cities.find(x => x.name.includes(q));
    if (!c){ toast('没找到「' + q + '」'); return; }
    center(c.x, c.y, Math.max(S.scale, 0.8));
  }
});
window.addEventListener('resize', resize);

window.__BORDER_EDITOR__ = {
  S, draw, fit, center, w2s, s2w, snapTarget, buildRealm, buildNet, pointInPoly, dijkstra, commitDraft,
  riverPts, hitRiverPoint, hitWaterPoint, featPts, featSlice, riverSlice, makeRiverEdge, makeWaterEdge,
  buildChainPts, waterJunction, vertexAnchor,
  doBuildRealm, applyRealm, dropRealm, commitLoop, ringsOverlap, insideDeep, insideRatio, hitRealm, syncRealmsForEdge, vertexAt, polyArea, isClosedRing, undo, redo,
  get edges(){ return edges; }, get realms(){ return realms; }, get owner(){ return owner; },
  get cities(){ return cities; }, get nations(){ return nations; },
  setVector(V){ S.V = V; bgKey = ''; _junctionCache.clear(); },
  setEdges(list){ edges = list; },
    repairEdgeIds, nextEdgeId, repairRealmIds, nextRealmId, resolveClash, inPatch, patchPath,
      createParcelFromFace, deleteSelection, setMode, parcelColor, pushSave, rebuildRealms,
  loadPrefs, savePrefs, setTerrain, terrainBase, TERRAIN_NAME,
  splitPlaceName, placeName, nameFields,
  computeFaces, faceAt, get FACES(){ return FACES; },
  snap,
};

(async function init(){
  resize(); fit();
  // 调试：?probe=x,y,zoom 直接把视图对到某点，方便无头截图取样
  try{
    const m = (location.search || '').match(/[?&]probe=([-\d.]+),([-\d.]+)(?:,([-\d.]+))?/);
    if (m){
      center(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3] || '1.2'));
      window.__probePoint = [parseFloat(m[1]), parseFloat(m[2])];
    }
  }catch(_){}
  try{
    const r = await fetch('/api/vector', {cache:'no-store'});
    if (r.ok){
      const V = await r.json();
      S.V = {sea:V.sea||[], rivers:V.rivers||[], lakes:V.lakes||[], coasts:V.coasts||[]};
      bgKey = ''; draw();
    }
  }catch(e){}
  try{
    const r = await fetch('/api/ownership/load', {cache:'no-store'});
    if (r.ok){ const o = await r.json(); if (o && o.owner){ owner = o.owner; draw(); } }
  }catch(e){}
  try{
    const r0 = await fetch('/api/nations/load', {cache:'no-store'});
    if (r0.ok){
      const n0 = await r0.json();
      if (n0 && Array.isArray(n0.nations) && n0.nations.length){
        for (const n of n0.nations){
          const cur = nations.find(x => x.id === n.id);
          if (cur){ cur.name = n.name || cur.name; cur.state = n.state || ''; cur.color = n.color || cur.color; }
          else nations.push({ id: n.id, name: n.name || n.id, state: n.state || '', color: n.color || '#7a6248' });
        }
      }
    }
  }catch(_){}
  try{
    const r = await fetch('/api/borders/load', {cache:'no-store'});
    if (r.ok){
      const b = await r.json();
      if (b && Array.isArray(b.edges)){
        edges = b.edges || [];
        if (Array.isArray(b.claims)) claims = b.claims.map(c => Object.assign({}, c));
        const nFix = repairEdgeIds();
        if (nFix) toast('修复了 ' + nFix + ' 处重复编号');
        if (!claims.length && Array.isArray(b.realms)){
          // v1 → v2：每个多边形取一个内部点当种子
          claims = b.realms.map(r => ({
            seed: ringRep(r.ring || []),
            nation: r.nation || '', faction: r.faction || '', note: r.note || ''
          })).filter(c => c.seed && c.seed.length === 2);
        }
        // 老存档只有种子点：先用旧规则（水系切面）还原一次，再把几何写进存档
        if (claims.length && claims.some(c => !(Array.isArray(c.ring) && c.ring.length >= 4))){
          S._migrateSlice = S.sliceByWater;
          S.sliceByWater = true;
        }
        realms = b.realms || [];
        const nR = repairRealmIds();
        if (nR) toast('修复了 ' + nR + ' 处重复地块编号');
        if (Array.isArray(b.nations) && b.nations.length) nations = b.nations;
        lastSave = '已从服务端恢复';
      }
    }
  }catch(e){}
  renderSel(); renderList(); draw();
  log('初始化', { 边界: edges.length, 认领: claims.length, 城邑: cities.length });
  computeFaces();          // 启动即算面，claims 才能落回地块
})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
