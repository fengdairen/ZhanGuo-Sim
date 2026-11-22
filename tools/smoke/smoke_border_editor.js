// tools/smoke/smoke_border_editor.js — 国界绘制器冒烟测试
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const htmlPath = path.join(__dirname, '..', '..', 'dist', 'map-review', 'border_editor.html');
const html = fs.readFileSync(htmlPath, 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];

const els = {}, listeners = {};
function classList(){
  const s = new Set();
  return { add:c=>s.add(c), remove:c=>s.delete(c), contains:c=>s.has(c),
    toggle:(c,on)=>{ if (on===undefined) s.has(c)?s.delete(c):s.add(c); else if(on) s.add(c); else s.delete(c); } };
}
function ctx2d(){
  const t = { canvas:{width:1200,height:800}, setTransform(){}, save(){}, restore(){},
    beginPath(){}, closePath(){}, moveTo(){}, lineTo(){}, arc(){}, rect(){}, fill(){}, stroke(){},
    fillRect(){}, clearRect(){}, strokeRect(){}, fillText(){}, strokeText(){}, setLineDash(){},
    drawImage(){}, measureText:()=>({width:10}), createLinearGradient:()=>({addColorStop(){}}) };
  return new Proxy(t, { get:(o,k)=> (k in o ? o[k] : ()=>{}), set:(o,k,v)=>{o[k]=v;return true;} });
}
function mkEl(tag, id){
  return {
    tagName:(tag||'div').toUpperCase(), id:id||'', style:{}, dataset:{}, className:'',
    innerHTML:'', textContent:'', value:'', checked:false, disabled:false, children:[],
    classList:classList(), clientWidth:1200, clientHeight:800,
    appendChild(c){ this.children.push(c); return c; },
    addEventListener(ev,fn){ (this._ev=this._ev||{})[ev]=fn; if (this.id==='cv'){ (listeners.cv=listeners.cv||{})[ev]=fn; } },
    removeEventListener(){}, setPointerCapture(){},
    getBoundingClientRect(){ return {left:0,top:0,right:1200,bottom:800,width:1200,height:800}; },
    getContext(){ return this._ctx || (this._ctx = ctx2d()); },
    querySelectorAll(){ return []; }, querySelector(){ return null; }, focus(){}, closest(){ return null; }
  };
}
const doc = {
  getElementById(id){ return els[id] || (els[id] = mkEl(id==='cv'?'canvas':'div', id)); },
  createElement(t){ return mkEl(t); },
  querySelectorAll(sel){
    if (sel.indexOf('#rail .mode') >= 0){
      return ['sel','draw'].map(k => {
        const e = els['m_'+k] || (els['m_'+k] = mkEl('button','m_'+k)); e.dataset.m = k; return e;
      });
    }
    return [];
  },
  querySelector(){ return null; }, addEventListener(){}, activeElement:null
};
const sandbox = {
  console, document: doc,
  window:{ devicePixelRatio:1, innerWidth:1200, innerHeight:800,
    addEventListener(ev,fn){ (listeners.win=listeners.win||{})[ev]=fn; }, removeEventListener(){} },
  localStorage:{ getItem:()=>null, setItem(){}, removeItem(){} },
  performance:{ now:()=>Date.now() }, setTimeout, clearTimeout, setInterval, clearInterval,
  requestAnimationFrame:fn=>setTimeout(()=>fn(0),0),
  fetch:()=>Promise.reject(new Error('no server')),
  Path2D: class { moveTo(){} lineTo(){} closePath(){} arc(){} addPath(){} },
  Blob: class {}, URL:{createObjectURL:()=>'blob:', revokeObjectURL(){}},
  alert:()=>{}, confirm:()=>true,
  Math, JSON, Date, Map, Set, Array, Object, String, Number, Boolean, Error, Promise, Float64Array, Int32Array, Uint8Array
};
sandbox.globalThis = sandbox;
sandbox.window.document = doc;
vm.createContext(sandbox);
vm.runInContext(script, sandbox, { filename: htmlPath });

const api = sandbox.window.__BORDER_EDITOR__;
function check(c, m){ if (!c){ console.error('FAIL: ' + m); process.exit(1); } }

check(!!api, '没有暴露 __BORDER_EDITOR__');
check(api.cities.length === 1040, '城邑数不对：' + api.cities.length);
check(api.nations.length === 9, '国家数不对：' + api.nations.length);

// ---- 造一个方形"水系"：100..900 的四条边 ----
const sq = [[100,100],[900,100],[900,900],[100,900],[100,100]];
const rivers = [];
for (let i=0;i<4;i++){
  const a = sq[i], b = sq[i+1];
  rivers.push([3.0, a[0], a[1], b[0], b[1]]);   // [宽度, x1,y1, x2,y2]
}
api.setVector({ sea:[], rivers, lakes:[], coasts:[] });

// ---- 1) 一条线横穿：应补成上半（面积 800*300） ----
api.setEdges([{ id:'b001', pts:[[100,400],[900,400]],
  ends:[{kind:'river',id:'r0',idx:0,x:100,y:400,ok:true},{kind:'river',id:'r2',idx:0,x:900,y:400,ok:true}] }]);
let r = api.buildRealm(['b001']);
check(!r.error, '单线闭环失败：' + r.error);
const expect1 = 800*300;
check(Math.abs(r.area - expect1)/expect1 < 0.02,
      '单线面积不对：' + Math.round(r.area) + ' vs ' + expect1);

// ---- 2) 两条线 + 两侧水系补全：应成 800×200 的带 ----
api.setEdges([
  { id:'b001', pts:[[100,300],[900,300]], ends:[] },
  { id:'b002', pts:[[100,500],[900,500]], ends:[] }
]);
r = api.buildRealm(['b001','b002']);
check(!r.error, '两线闭环失败：' + r.error);
const expect2 = 800*200;
check(Math.abs(r.area - expect2)/expect2 < 0.05,
      '两线面积不对：' + Math.round(r.area) + ' vs ' + expect2);

// ---- 3) 点在多边形内 ----
check(api.pointInPoly([500,400], r.ring) === true, '带内点应判为内部');
check(api.pointInPoly([500,100], r.ring) === false, '带外点应判为外部');

// ---- 4) 端点离网络太远 → 明确报错而不是生成鬼东西 ----
api.setEdges([{ id:'b009', pts:[[2000,2000],[2500,2500]], ends:[] }]);
const bad = api.buildRealm(['b009']);
check(!!bad.error, '悬空边界线应当报错');

// ---- 5) 应用归属：带内的城邑应改成该国家 ----
api.setEdges([
  { id:'b001', pts:[[100,300],[900,300]], ends:[] },
  { id:'b002', pts:[[100,500],[900,500]], ends:[] }
]);
r = api.buildRealm(['b001','b002']);
check(!r.error, '重建失败：' + r.error);
const nat = api.nations[0];
// 用一个真实的城邑造一个 100x100 的方框
const c0 = api.cities[10];
const box = [[c0.x-50,c0.y-50],[c0.x+50,c0.y-50],[c0.x+50,c0.y+50],[c0.x-50,c0.y+50],[c0.x-50,c0.y-50]];
const R1 = { id:'q1', name:'测试', nation:nat.id, edges:['b001','b002'], ring:box, area:10000 };
api.realms.push(R1);

// 归属是异步写盘的，放进 async 块
(async () => {
  const before = Object.keys(api.owner).length;
  await api.applyRealm(R1);
  check((api.owner[c0.id]||{}).n === nat.id, '疆域内城邑没有改归属：' + JSON.stringify(api.owner[c0.id]));
  const inside = api.cities.filter(c => api.pointInPoly([c.x,c.y], box));
  check(inside.every(c => (api.owner[c.id]||{}).n === nat.id), '方框内还有城邑没改归属');
  console.log('  方框内城邑', inside.length, '个 →', nat.name, '（原有归属', before, '个）');
})();

// ---- 6) 画线是"一次次点"，不是跟着鼠标记点 ----
api.setVector({ sea:[], rivers, lakes:[], coasts:[] });
api.setEdges([]);
api.S.mode = 'draw';
const ev = (x,y) => ({ button:0, clientX:x, clientY:y, preventDefault(){}, code:'', key:'' });
const pd = listeners.cv.pointerdown, pm = listeners.cv.pointermove;
api.center(500, 500, 1);
const sp = (wx,wy) => api.w2s(wx,wy);
let p1 = sp(100, 400); pd(ev(p1[0], p1[1]));
check(api.S.draft && api.S.draft.pts.length === 1, '第一次点击应建立草稿起点');
for (let i=1;i<6;i++){ const q2 = sp(100 + i*40, 400); pm(ev(q2[0], q2[1])); }
check(api.S.draft.pts.length === 1, '鼠标移动不应增加顶点（实际 ' + api.S.draft.pts.length + '）');
const p2 = sp(900, 400); pd(ev(p2[0], p2[1]));
check(api.S.draft.pts.length === 2, '第二次点击才加顶点（实际 ' + api.S.draft.pts.length + '）');
check(!!api.S.draft.end, '终点应吸附到河上');

// 7) 拖顶点 → 疆域重算 → 归属跟随
(async () => {
  // 围绕一个真实城邑造水系方框，保证带子里有城
  const c0 = api.cities[200];
  const cx = c0.x, cy = c0.y;
  const q = [[cx-300,cy-300],[cx+300,cy-300],[cx+300,cy+300],[cx-300,cy+300],[cx-300,cy-300]];
  const rs = [];
  for (let i=0;i<4;i++) rs.push([3.0, q[i][0], q[i][1], q[i+1][0], q[i+1][1]]);
  api.setVector({ sea:[], rivers:rs, lakes:[], coasts:[] });

  const E1 = { id:'b001', pts:[[cx-300, cy-100],[cx+300, cy-100]], ends:[] };
  const E2 = { id:'b002', pts:[[cx-300, cy+100],[cx+300, cy+100]], ends:[] };
  api.setEdges([E1, E2]);
  const rr = api.buildRealm(['b001','b002']);
  check(!rr.error, '重建失败：' + rr.error);

  const nat2 = api.nations[1];
  api.realms.length = 0;
  api.realms.push({ id:'q1', name:'拖动测试', nation:nat2.id, edges:['b001','b002'],
                    ring:rr.ring, area:rr.area });
  await api.applyRealm(api.realms[0]);
  const a0 = api.realms[0].area;
  const inside0 = api.cities.filter(c => api.pointInPoly([c.x,c.y], api.realms[0].ring));
  check(inside0.length > 0, '拖动前带内没有城邑，无法验证');
  check(inside0.every(c => (api.owner[c.id]||{}).n === nat2.id), '拖动前归属未写入');

  // 把上边那条线往下拖到 cy+40：带子从 200 高收窄到 60
  api.setEdges([{ id:'b001', pts:[[cx-300, cy+40],[cx+300, cy+40]], ends:[] }, E2]);
  await api.syncRealmsForEdge('b001');
  const a1 = api.realms[0].area;
  check(a1 < a0, '疆域没有跟随顶点变化：' + Math.round(a0) + ' → ' + Math.round(a1));
  const expect = 600*60;
  check(Math.abs(a1 - expect)/expect < 0.06, '新面积不对：' + Math.round(a1) + ' 期望 ' + expect);

  const outside = inside0.filter(c => !api.pointInPoly([c.x,c.y], api.realms[0].ring));
  check(outside.length > 0, '没有城邑离开疆域，无法验证清理逻辑');
  check(outside.every(c => !api.owner[c.id] || !api.owner[c.id].n),
        '离开疆域的城邑仍保留归属');

// 8) 闭环工具
{
  api.S.mode = 'loop';
  api.S.draft = null;
  api.setEdges([]);
  api.center(2200, 2200, 1);
  const at = (wx,wy) => { const s2 = api.w2s(wx,wy); pd(ev(s2[0], s2[1])); };
  at(2000,2000); at(2400,2000); at(2400,2400);
  check(api.S.draft.pts.length === 3, '闭环应记录 3 个顶点');
  at(2001,2001);                       // 点回起点附近 → 收环
  check(api.edges.length === 1, '闭环没有生成（' + api.edges.length + '）');
  check(api.edges[0].closed === true, '闭环标记丢了');
  const ring = api.edges[0].pts;
  check(Math.hypot(ring[0][0]-ring[ring.length-1][0], ring[0][1]-ring[ring.length-1][1]) < 0.01,
        '闭环首尾没接上');
  check(Math.abs(api.polyArea(ring) - 80000) < 500, '闭环面积不对：' + Math.round(api.polyArea(ring)));

  // 起点落在已知点上 → 拒绝生成
  const before = api.edges.length;
  api.S.draft = { pts:[[2100,2100],[2300,2100],[2300,2300]], loop:true,
                  startSnap:{kind:'river', id:'x', x:2100, y:2100} };
  api.commitLoop();
  check(api.edges.length === before, '起点在已知点上时不应生成闭环');

  // 闭环直接转疆域
  api.S.draft = null;
  api.S.selEdge = new Set([api.edges[0].id]);
  api.doBuildRealm();
  check(api.realms.length >= 1, '闭环没能直接转成疆域');
  api.S.mode = 'sel';
}

// 9) 端点拖动受约束：附近没有任何水系时，端点不能停在空白处
{
  api.setVector({ sea:[], rivers:[], lakes:[], coasts:[] });   // 清空水系
  api.S.mode = 'sel';
  api.setEdges([{ id:'b001', closed:false,
    pts:[[2000,2000],[2200,2000],[2400,2000],[2600,2000]], ends:[] }]);
  api.S.selEdge = new Set(['b001']);
  api.center(2300, 2000, 1);

  const s2 = (x,y) => api.w2s(x,y);
  const evv = (x,y) => ({ button:0, clientX:x, clientY:y, pointerId:1, preventDefault(){}, code:'', key:'' });
  const pd = listeners.cv.pointerdown, pm = listeners.cv.pointermove, pu = listeners.cv.pointerup;

  // 只挪 10px：以前会"吸到自己身上"从而自由移动
  let p0 = s2(2000, 2000);
  pd(evv(p0[0], p0[1]));
  pm(evv(p0[0]+10, p0[1]+6));
  pu(evv(p0[0]+10, p0[1]+6));
  check(Math.abs(api.edges[0].pts[0][0] - 2000) < 0.5 && Math.abs(api.edges[0].pts[0][1] - 2000) < 0.5,
        '端点挪 10px 没还原（被自己吸住）：' + JSON.stringify(api.edges[0].pts[0]));

  // 挪很远也一样要还原
  p0 = s2(2000, 2000);
  pd(evv(p0[0], p0[1]));
  pm(evv(p0[0]+200, p0[1]+160));
  pu(evv(p0[0]+200, p0[1]+160));
  check(Math.abs(api.edges[0].pts[0][0] - 2000) < 0.5,
        '端点拖到空白处没还原：' + JSON.stringify(api.edges[0].pts[0]));

  // 内部顶点自由
  const p1 = s2(2200, 2000);
  pd(evv(p1[0], p1[1]));
  pm(evv(p1[0], p1[1]+50));
  pu(evv(p1[0], p1[1]+50));
  check(Math.abs(api.edges[0].pts[1][1] - 2000) > 10, '内部顶点没有跟随拖动');
}

// 10) 框选：shift 追加，普通替换
{
  api.setVector({ sea:[], rivers:[], lakes:[], coasts:[] });
  api.S.mode = 'sel';
  api.setEdges([
    { id:'b001', pts:[[100,100],[300,100]], ends:[] },
    { id:'b002', pts:[[100,200],[300,200]], ends:[] },
    { id:'b003', pts:[[100,300],[300,300]], ends:[] }
  ]);
  api.S.selEdge = new Set();
  api.center(200, 200, 1);
  const evv = (x,y,shift) => ({ button:0, clientX:x, clientY:y, shiftKey:!!shift, pointerId:1, preventDefault(){}, code:'', key:'' });
  const pd = listeners.cv.pointerdown, pm = listeners.cv.pointermove, pu = listeners.cv.pointerup;
  const box = (x1,y1,x2,y2,shift) => {
    const a1 = api.w2s(x1,y1), b1 = api.w2s(x2,y2);
    pd(evv(a1[0], a1[1], shift)); pm(evv(b1[0], b1[1], shift)); pu(evv(b1[0], b1[1], shift));
  };

  box(50, 50, 350, 150, false);
  check(api.S.selEdge.size === 1 && api.S.selEdge.has('b001'),
        '普通框选应只选 b001，实际 ' + [...api.S.selEdge]);

  box(50, 150, 350, 250, true);
  check(api.S.selEdge.size === 2 && api.S.selEdge.has('b001') && api.S.selEdge.has('b002'),
        'shift 框选应追加 b002，实际 ' + [...api.S.selEdge]);

  box(50, 250, 350, 350, true);
  check(api.S.selEdge.size === 3, '再追加一块，实际 ' + [...api.S.selEdge]);

  box(50, 50, 350, 150, false);
  check(api.S.selEdge.size === 1, '普通框选应重置为 1，实际 ' + [...api.S.selEdge]);
}

// 11) 编号唯一：撞号会被修复，新编号取最大值+1
{
  api.setEdges([
    { id:'b001', pts:[[0,0],[10,0]], ends:[] },
    { id:'b001', pts:[[0,10],[10,10]], ends:[] },
    { id:'b007', pts:[[0,20],[10,20]], ends:[] }
  ]);
  const fixed = api.repairEdgeIds();
  check(fixed === 1, '应修复 1 处重复，实际 ' + fixed);
  const ids = api.edges.map(e => e.id);
  check(new Set(ids).size === ids.length, '仍有重复：' + ids.join(','));
  check(api.nextEdgeId() === 'b009', '修复后重新编号占掉 b008，下一个应为 b009，实际 ' + api.nextEdgeId());
}

// 12) 地块重叠检测：相交拒绝，贴边允许
{
  const A = [[0,0],[100,0],[100,100],[0,100],[0,0]];
  const B = [[50,50],[150,50],[150,150],[50,150],[50,50]];
  const C = [[100,0],[200,0],[200,100],[100,100],[100,0]];
  const D = [[10,10],[30,10],[30,30],[10,30],[10,10]];   // 完全包含
  check(api.ringsOverlap(A, B) === true, '相交的两块应判定重叠');
  check(api.ringsOverlap(A, D) === true, '包含关系的两块应判定重叠');
  check(api.ringsOverlap(A, C) === false, '仅贴边的两块不应判定重叠');
}

// 13) 重叠地块被吸收：生成新地块后旧地块消失，数量不增
{
  const A = [[0,0],[100,0],[100,100],[0,100],[0,0]];
  const B = [[20,20],[80,20],[80,80],[20,80],[20,20]];   // B 含于 A
  api.realms.length = 0;
  api.realms.push({ id:'q1', nation:'', ring:A, area:10000, edges:[] });
  const clash = api.realms.filter(x => api.ringsOverlap(B, x.ring));
  check(clash.length === 1, 'B 应判定与 q1 重叠');
}

// 14) 端点落在另一条"被选中"的线中间，也要能连上
{
  const cx = api.cities[300].x, cy = api.cities[300].y;
  const sq = [[cx-300,cy-300],[cx+300,cy-300],[cx+300,cy+300],[cx-300,cy+300],[cx-300,cy-300]];
  const rs = []; for (let i=0;i<4;i++) rs.push([3.0, sq[i][0], sq[i][1], sq[i+1][0], sq[i+1][1]]);
  api.setVector({ sea:[], rivers:rs, lakes:[], coasts:[] });
  api.realms.length = 0;
  api.setEdges([
    { id:'b001', pts:[[cx-300,cy-100],[cx+300,cy-100]], ends:[] },   // 横线，两端在河上
    { id:'b002', pts:[[cx,cy-100],[cx,cy+150]], ends:[] },           // 起点落在 b001 中间
    { id:'b003', pts:[[cx,cy+150],[cx+300,cy+150]], ends:[] }
  ]);
  const rr2 = api.buildRealm(['b001','b002','b003']);
  check(!rr2.error, '端点落在另一条选中线中间时应能成环：' + rr2.error);
}

// 15) 内部邻居挖洞，不是吸收
{
  const big = [[0,0],[1000,0],[1000,1000],[0,1000],[0,0]];
  const small = [[300,300],[400,300],[400,400],[300,400],[300,300]];
  api.realms.length = 0;
  api.realms.push({ id:'q20', nation:'han', ring:small, area:10000, edges:[] });
  const res = api.resolveClash(big);
  check(res.holes.length === 1, '内部邻居应挖洞，实际 holes=' + res.holes.length);
  check(res.absorbed.length === 0, '内部邻居不应被吸收，实际 ' + res.absorbed);
  // 洞内的点不算属于地块
  const fake = { ring:big, holes:res.holes };
  check(api.inPatch(350, 350, fake) === false, '洞内点不应算在这个地块里');
  check(api.inPatch(100, 100, fake) === true, '洞外点应算在这个地块里');
  // 洞外的邻居才吸收
  const side = [[900,900],[1200,900],[1200,1200],[900,1200],[900,900]];
  api.realms.push({ id:'q21', nation:'chu', ring:side, area:0, edges:[] });
  const res2 = api.resolveClash(big);
  check(res2.absorbed.indexOf('q21') >= 0, '部分相交的邻居应被吸收');
}

// ---- 16) 沿河取段：点河上两点，直接得到这段河道（不经过寻路） ----
{
  api.setVector({ sea:[], lakes:[], coasts:[], rivers:[[4.0, 100,600, 300,600, 500,650, 700,650, 900,700]] });
  api.setEdges([]);
  const a = api.hitRiverPoint(500, 650, 6);      // 落在一个顶点上
  const b = api.hitRiverPoint(900, 700, 6);      // 落在末顶点上
  check(!!a && !!b, '沿河取段：没命中河道');
  const e = api.makeRiverEdge(a, b);
  check(!!e, '沿河取段：没生成边');
  check(e.pts.length === 3, '河段点数不对：' + e.pts.length);
  check(e.pts[0][0] === 500 && e.pts[0][1] === 650, '河段起点不对：' + JSON.stringify(e.pts[0]));
  check(e.pts[2][0] === 900 && e.pts[2][1] === 700, '河段终点不对：' + JSON.stringify(e.pts[2]));
  check(e.src && e.src.ri === 0, '没有记录取自哪条河');
  check(e.ends.length === 2 && e.ends[0].kind === 'river', '端点没有标成河');
  const rev = api.makeRiverEdge(b, a);
  check(rev.pts[0][0] === 900 && rev.pts[2][0] === 500, '反向取段没有反转');
  // 编号按"现有最大号 + 1"，所以要先入列表再取下一段
  api.setEdges([e]);
  const e2 = api.makeRiverEdge(a, b);
  check(e.id !== e2.id, '两次取段应拿到不同编号');
  api.setEdges([]);
}

// ---- 18) 跨河取段：两条河在汇流点相接，一次点击跨过去 ----
{
  api.setVector({ sea:[], lakes:[], coasts:[], rivers:[
    [3, 100,600, 300,600, 500,600],      // A：水平，末端 (500,600)
    [3, 500,600, 500,700, 500,800],      // B：竖直，起点 (500,600) 与 A 相接
    [3, 800,600, 800,700]                // C：离群，与谁都不接
  ] });
  api.setEdges([]);
  const a = api.hitRiverPoint(300, 600, 6);      // A 上
  const b = api.hitRiverPoint(500, 750, 6);      // B 上
  check(a && b && a.ri === 0 && b.ri === 1, '跨河：两次点击没落在不同河上');
  const chain = api.buildChainPts(a, b);
  check(!!chain && chain.legs === 2, '跨河：没有拼成两条腿');
  check(chain.pts.length === 4, '跨河点数不对：' + chain.pts.length);   // 300,600 → 500,600 → 500,700 → 500,750
  check(Math.abs(chain.pts[1][0] - 500) < 0.01, '跨河：接缝没落在汇流点');
  const e = api.makeRiverEdge(a, b);
  check(!!e && e.src.type === 'river-chain', '跨河：src 没标成 river-chain');
  check(e.src.rivers[0] === 0 && e.src.rivers[1] === 1, '跨河：src 河号不对');
  check(e.ends[0].id === 'r0' && e.ends[1].id === 'r1', '跨河：端点河号不对');

  // 离群的第三条河：应当失败而不是硬连一条直线
  const c = api.hitRiverPoint(800, 650, 6);
  const bad = api.makeRiverEdge(a, c);
  check(bad === null, '不相接的两条河不应生成边（实际 ' + (bad && bad.pts.length) + ' 点）');
}

// ---- 17) 严格闭环：四条沿河边首尾相接，不用水系找路也能成环 ----
{
  api.setVector({ sea:[], lakes:[], coasts:[], rivers:[
    [3, 100,100, 900,100],
    [3, 900,100, 900,900],
    [3, 900,900, 100,900],
    [3, 100,900, 100,100]
  ] });
  const whole = ri => {
    const pts = api.riverPts(ri);
    return api.makeRiverEdge(
      { ri, seg:0, t:0, pt:pts[0] },
      { ri, seg:pts.length-2, t:1, pt:pts[pts.length-1] });
  };
  const E = [whole(0), whole(1), whole(2), whole(3)];
  // makeRiverEdge 的编号是"现有最大号 + 1"，连续造四条会重号；测试里手动区分
  E.forEach((x, i) => { x.id = 'b' + (i + 1); });
  api.setEdges(E);
  api.S.strict = true;
  const rr = api.buildRealm(E.map(x => x.id));
  check(!rr.error, '严格闭环应当成功：' + rr.error);
  check(Math.abs(rr.area - 800*800) / (800*800) < 0.01, '严格闭环面积不对：' + Math.round(rr.area));

  // 拉开 60px（超过 24px 容差），严格模式应当直接报缺口，而不是悄悄找路补上
  E[1].pts = E[1].pts.map((p, i) => i === 0 ? [p[0] + 60, p[1]] : p);
  api.setEdges(E);
  const bad2 = api.buildRealm(E.map(x => x.id));
  check(!!bad2.error, '严格模式下有缺口必须报错');
  api.S.strict = false;
}

// ---- 19) 海岸线取段 + 河海跨接：河口处一次取段 ----
{
  api.setVector({ sea:[], lakes:[],
    rivers:[[3, 100,600, 300,600, 500,600]],
    coasts:[{ pts:[500,600, 500,700, 500,800], closed:false }] });
  api.setEdges([]);
  const a = api.hitWaterPoint(400, 600, 6);
  const c1 = api.hitWaterPoint(500, 650, 6);
  check(a && a.kind === 'river', '河海：第一次没有命中河');
  check(c1 && c1.kind === 'coast', '河海：第二次没有命中海岸线（实际 ' + (c1 && c1.kind) + '）');
  const e = api.makeWaterEdge(a, c1);
  check(!!e, '河海：河口处没有生成边');
  check(e.pts.length === 3, '河海：点数不对 ' + e.pts.length);
  check(e.ends[0].kind === 'river' && e.ends[1].kind === 'coast', '河海：端点类型不对');
  check(e.src.type === 'water-chain', '河海：src 类型不对 ' + e.src.type);

  // 纯海岸线取段
  const c2 = api.hitWaterPoint(500, 750, 6);
  const c3 = api.hitWaterPoint(500, 790, 6);
  const e2 = api.makeWaterEdge(c2, c3);
  check(!!e2 && e2.pts.length === 2, '海岸线内部取段失败');
  check(e2.ends[0].id.indexOf('c') === 0, '海岸线端点 id 不对：' + e2.ends[0].id);
}

// ---- 20) 快捷键与生成地块：1..5 切工具、Delete 删选中、点面生成唯一编号地块 ----
{
  const key = (k, extra) => listeners.win.keydown(Object.assign({
    key:k, ctrlKey:false, metaKey:false, altKey:false,
    target:{ tagName:'DIV' }, preventDefault(){}
  }, extra || {}));

  key('5'); check(api.S.mode === 'parcel', '数字键 5 没切到「生成地块」');
  key('1'); check(api.S.mode === 'sel', '数字键 1 没切回选择');
  key('2'); check(api.S.mode === 'draw', '数字键 2 没切到画边界');
  key('3'); check(api.S.mode === 'river', '数字键 3 没切到沿水系');
  key('4'); check(api.S.mode === 'loop', '数字键 4 没切到闭环');

  // Delete 删除选中的边界线
  api.setEdges([
    { id:'x1', pts:[[0,0],[10,0]], ends:[] },
    { id:'x2', pts:[[0,10],[10,10]], ends:[] }
  ]);
  api.S.selEdge = new Set(['x1']);
  key('Delete');
  check(api.edges.length === 1 && api.edges[0].id === 'x2', 'Delete 没删掉选中的边界线（剩 ' + api.edges.length + '）');

  // 点面生成地块：唯一编号 + 上色 + 重复不新增
  api.realms.length = 0;
  const box = [[0,0],[100,0],[100,100],[0,100],[0,0]];
  api.createParcelFromFace({ ring: box, holes: [] });
  check(api.realms.length === 1, '生成地块失败');
  const p1 = api.realms[0];
  check(/^p\d{4}$/.test(p1.id), '地块编号格式不对：' + p1.id);
  check(!!p1.color && p1.color[0] === '#', '地块没有配色');
  api.createParcelFromFace({ ring: box, holes: [] });
  check(api.realms.length === 1, '同一块地不应重复生成');

  // 再画一块，编号要递增且不重
  api.createParcelFromFace({ ring: [[200,200],[300,200],[300,300],[200,300],[200,200]], holes: [] });
  check(api.realms.length === 2, '第二块没生成');
  check(api.realms[0].id !== api.realms[1].id, '两块地编号重复');
}

// ---- 21) Enter 取消选择；图层透明度滑块 ----
{
  const key2 = k => listeners.win.keydown({
    key:k, ctrlKey:false, metaKey:false, altKey:false,
    target:{ tagName:'DIV' }, preventDefault(){}
  });
  api.setEdges([{ id:'y1', pts:[[0,0],[10,0]], ends:[] }]);
  api.S.selEdge = new Set(['y1']);
  api.S.selRealm = 'p0001';
  key2('Enter');
  check(api.S.selEdge.size === 0 && api.S.selRealm === null, 'Enter 没有取消选择');

  check(api.S.alpha && typeof api.S.alpha.sat === 'number', 'S.alpha 没有初始化');
  const slider = els['aRiver'];
  check(!!slider && typeof slider.oninput === 'function', '河网透明度滑块没有接线');
  slider.value = '40';
  slider.oninput();
  check(Math.abs(api.S.alpha.river - 0.4) < 1e-6, '滑块没有改到 S.alpha：' + api.S.alpha.river);
  check(String(els['pRiver'].textContent) === '40', '百分比读数没更新：' + els['pRiver'].textContent);
  api.S.alpha.river = 1;
}

// ---- 22) 地块命名 + 点选地块 ----
{
  api.setEdges([]);
  api.realms.length = 0;
  api.S.selRealm = null;
  api.createParcelFromFace({ ring: [[0,0],[100,0],[100,100],[0,100],[0,0]], holes: [] });
  const r = api.realms[0];
  check(!!els['rName'] && typeof els['rName'].oninput === 'function', '名称输入框没有接线');
  els['rName'].oninput({ target: { value: '临淄郡' } });
  check(r.name === '临淄郡', '名称没有写进地块：' + r.name);

  // 点地块内部应当选中它（以前这里会顺手触发一次面的重算，看着像没反应）
  api.S.mode = 'sel';
  api.S.selRealm = null;
  api.center(50, 50, 1);
  const [sx, sy] = api.w2s(50, 50);
  listeners.cv.pointerdown({ button:0, pointerId:1, shiftKey:false, code:'', key:'',
                             clientX:sx, clientY:sy, preventDefault(){} });
  check(api.S.selRealm === r.id, '点地块没有选中：' + api.S.selRealm);
}

// ---- 23) 命名/编号要落盘（刷新不丢） ----
{
  let captured = null;
  const origFetch = sandbox.fetch;
  sandbox.fetch = (url, opt) => {
    if (String(url).includes('/api/borders/save')) captured = JSON.parse(opt.body);
    return Promise.reject(new Error('no server'));
  };
  await api.pushSave();
  if (!captured) await api.pushSave();
  sandbox.fetch = origFetch;
  const c = captured && captured.claims && captured.claims.find(x => x.name === '临淄郡');
  check(!!c, '保存时没有带上地块名称');
  check(/^p\d{4}$/.test(c.id || ''), '保存时没有带上地块编号：' + (c && c.id));
}

// ---- 24) 图层习惯记在本机（reload 后还在） ----
{
  const store = {};
  sandbox.localStorage.getItem = k => (k in store ? store[k] : null);
  sandbox.localStorage.setItem = (k, v) => { store[k] = String(v); };
  api.S.alpha.sea = 0.3;
  api.S.layers.city = 0;
  api.S.strict = true;
  api.savePrefs();
  check(!!store['bordereditor.prefs.v1'], '偏好没有写进 localStorage');
  api.S.alpha.sea = 1; api.S.layers.city = 1; api.S.strict = false;
  api.loadPrefs();
  check(Math.abs(api.S.alpha.sea - 0.3) < 1e-6, '透明度没有被恢复：' + api.S.alpha.sea);
  check(api.S.layers.city === 0, '图层开关没有被恢复：' + api.S.layers.city);
  check(api.S.strict === true, '严格闭环没有被恢复');
  api.S.alpha.sea = 1; api.S.layers.city = 1; api.S.strict = false;
}

// ---- 25) 地形：普通 / 山地 / 湖泊，写进地块并落盘 ----
{
  api.realms.length = 0;
  api.createParcelFromFace({ ring: [[0,0],[100,0],[100,100],[0,100],[0,0]], holes: [] });
  const r = api.realms[0];
  check((r.terrain || 'plain') === 'plain', '默认地形应当是普通');
  api.setTerrain(r, 'mountain');
  check(r.terrain === 'mountain', '地形没有写进地块');
  check(api.terrainBase('#ffffff', 'mountain') !== '#ffffff', '山地填色没有变化');
  check(api.terrainBase('#ff0000', 'lake') === '#8ec3d8', '湖泊填色应当是水色');

  let cap = null;
  const of = sandbox.fetch;
  sandbox.fetch = (u, o) => {
    if (String(u).includes('/api/borders/save')) cap = JSON.parse(o.body);
    return Promise.reject(new Error('no server'));
  };
  await api.pushSave();
  if (!cap) await api.pushSave();
  sandbox.fetch = of;
  check(cap && cap.claims.some(c => c.terrain === 'mountain'), '地形没有进 claims');

  // 地形快捷键 W
  listeners.win.keydown({ key:'w', ctrlKey:false, metaKey:false, altKey:false,
                          target:{ tagName:'DIV' }, preventDefault(){} });
  check(r.terrain === 'mountain', 'W 快捷键没有生效');
  listeners.win.keydown({ key:'e', ctrlKey:false, metaKey:false, altKey:false,
                          target:{ tagName:'DIV' }, preventDefault(){} });
  check(r.terrain === 'river', 'E 快捷键没有切成河道');
  listeners.win.keydown({ key:'r', ctrlKey:false, metaKey:false, altKey:false,
                          target:{ tagName:'DIV' }, preventDefault(){} });
  check(r.terrain === 'lake', 'R 快捷键没有切成湖泊');
}

// ---- 26) 撤销/重做不能丢地块（曾经把画好的面全抹掉） ----
{
  api.setEdges([]);
  api.realms.length = 0;
  api.S.selRealm = null;
  api.snap();                                  // 记下"还没有地块"的状态
  api.createParcelFromFace({ ring: [[0,0],[100,0],[100,100],[0,100],[0,0]], holes: [] });
  api.realms[0].name = '测试块';
  api.S.terrain = null;
  api.setTerrain(api.realms[0], 'mountain');
  const n0 = api.realms.length;
  check(n0 === 1, '测试前应当有 1 个地块');
  api.undo();
  check(api.realms.length === 0, '撤销后应当回到没有地块：' + api.realms.length);
  api.redo();
  check(api.realms.length === n0, '重做没有把地块找回来：' + api.realms.length);
  check(api.realms[0].name === '测试块', '重做后名称丢了：' + api.realms[0].name);
  check(api.realms[0].terrain === 'mountain', '重做后地形丢了：' + api.realms[0].terrain);
}

// ---- 27) 双名法：专名 + 类别（临淄·都 / 夜·邑 / 淮北·地） ----
{
  check(api.splitPlaceName('夜邑').name === '夜' && api.splitPlaceName('夜邑').kind === '邑', '「夜邑」拆分不对');
  check(api.splitPlaceName('临淄都').name === '临淄', '「临淄都」专名不对');
  check(api.splitPlaceName('淮北地').kind === '地', '「淮北地」类别不对');
  check(api.splitPlaceName('高密').kind === '', '「高密」不该被拆');
  check(api.placeName({ name:'临淄', kind:'都' }) === '临淄都', 'placeName 拼接不对');

  api.realms.length = 0;
  api.createParcelFromFace({ ring: [[0,0],[100,0],[100,100],[0,100],[0,0]], holes: [] });
  const r = api.realms[0];
  els['rName'].oninput({ target: { value: '夜' } });
  els['rKind'].oninput({ target: { value: '邑' } });
  check(api.placeName(r) === '夜邑', '两栏命名没生效：' + api.placeName(r));

  let cap = null;
  const of = sandbox.fetch;
  sandbox.fetch = (u, o) => {
    if (String(u).includes('/api/borders/save')) cap = JSON.parse(o.body);
    return Promise.reject(new Error('no server'));
  };
  await api.pushSave();
  if (!cap) await api.pushSave();
  sandbox.fetch = of;
  const c = cap && cap.claims.find(x => x.id === r.id);
  check(c && c.name === '夜' && c.kind === '邑', '存盘没带专名/类别：' + JSON.stringify(c));
}

console.log('PASS  国界绘制器：补全/闭环/内外判定/悬空报错/归属应用/拖点重算/沿河取段');
  process.exit(0);
})().catch(e => { console.error('FAIL: ' + e.message); process.exit(1); });
