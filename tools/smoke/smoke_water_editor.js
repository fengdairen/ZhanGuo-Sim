// tools/smoke/smoke_water_editor.js — 水量调节核心规则的 Node 冒烟测试
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const L = require('../../dist/water-editor/water_logic.js');

const file = path.join(__dirname, '..', '..', 'data', 'map', 'rivers', 'river_segments.json');
const data = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const shapeBefore = data.segments.map(s => [s.id, JSON.stringify(s.pts), JSON.stringify(s.parent)]);

const model = L.buildModel(data);
assert.strictEqual(model.riverCount, 179, '河数');
assert.strictEqual(model.segmentCount, 182, '河段数');
assert.strictEqual(model.roots.length, 41, '无父河数量');
assert.strictEqual(model.roots.filter(g => g.artificial).length, 7, '运河根数量');
assert.strictEqual(model.maxLevel, 3, '最大支流层级');
assert.ok(model.list.every(g => g.level !== null), '所有河都要能到达根节点');

const canal = model.groups.get('R019');
assert.ok(canal && canal.artificial && canal.level === 0, '运河不进支流树');
const before = L.snapshotWater(data);

model.roots.forEach(g => L.setGroupWater(g, 5));
const r1 = L.propagate(model, { step: 1 });
assert.strictEqual(r1.changedSegments > 0, true, '传播应产生改动');
model.list.forEach(g => {
  const expected = g.level === 0 ? 5 : Math.max(1, 5 - g.level);
  g.segments.forEach(s => assert.strictEqual(s.water, expected, g.name + ' 层级水量'));
});

model.roots.forEach(g => L.setGroupWater(g, 2));
L.propagate(model, { step: 1 });
model.list.forEach(g => {
  const expected = g.level === 0 ? 2 : Math.max(1, 2 - g.level);
  g.segments.forEach(s => assert.strictEqual(s.water, expected, '低水量下限 ' + g.name));
});

const after = L.snapshotWater(data);
const diff = L.diffWater(before, after);
assert.ok(diff.length > 0, '差异统计');
const shapeAfter = data.segments.map(s => [s.id, JSON.stringify(s.pts), JSON.stringify(s.parent)]);
assert.deepStrictEqual(shapeAfter, shapeBefore, '只改水量，不碰几何与 parent');
assert.strictEqual(Object.values(L.distribution(model)).reduce((a, b) => a + b, 0), 182);

console.log('水量调节冒烟通过');
console.log('  河 %d / 段 %d / 无父河 %d（运河 %d）/ 最深 %d 级',
  model.riverCount, model.segmentCount, model.roots.length,
  model.roots.filter(g => g.artificial).length, model.maxLevel);
console.log('  传播结果：根 5 → 级 4/3/2；根 2 → 级 1/1/1；差异 %d 段', diff.length);

// ---- 页面脚本冒烟：用最小 DOM 桩跑两轮交互 ----
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'dist', 'water-editor', 'index.html'), 'utf8');
const scripts = [...html.matchAll(/<script(?![^>]*src)[^>]*>([\s\S]*?)<\/script>/g)];
const listeners = {};
const els = {};
function mkEl(id) {
  return {
    id: id || '', dataset: {}, value: '', style: {}, files: [], hidden: false,
    innerHTML: '', textContent: '', disabled: false,
    classList: { toggle(){}, add(){}, remove(){}, contains(){ return false; } },
    addEventListener(ev, fn){ (listeners[id || '__el'] = listeners[id || '__el'] || {})[ev] = fn; },
    focus(){}, setSelectionRange(){}, click(){}, remove(){}, appendChild(){},
    querySelector(){ return null; }
  };
}
const doc = {
  getElementById(id){ return els[id] || (els[id] = mkEl(id)); },
  querySelector(sel){ return els[sel] || (els[sel] = mkEl(sel)); },
  querySelectorAll(sel){
    if(sel !== '.tab') return [];
    return ['root', 'review', 'save'].map(function(x){ const e = mkEl('tab-' + x); e.dataset.arg = x; return e; });
  },
  addEventListener(ev, fn){ (listeners.__doc = listeners.__doc || {})[ev] = fn; },
  createElement(){ return mkEl(''); },
  body: mkEl('body'), activeElement: null
};
function fakeFetch(url){
  if(url === '/api/ping') return Promise.resolve({ ok:true, json:() => Promise.resolve({ ok:true }) });
  if(url === '/api/load') return Promise.resolve({ ok:true, json:() => Promise.resolve(JSON.parse(JSON.stringify(data))) });
  if(url === '/api/vector') return Promise.resolve({ ok:true, json:() => Promise.resolve({ sea:[], lakes:[], coasts:[] }) });
  if(url === '/api/save') return Promise.resolve({ ok:true, json:() => Promise.resolve({ ok:true, segments:181, rivers:179, at:'00:00:00' }) });
  return Promise.resolve({ ok:false, json:() => Promise.resolve({}) });
}
const noopMap = {
  setData(){}, setLayers(){}, setFocus(){}, fit(){}, locate(){},
  resize(){}, getView(){ return null; }
};
const sandbox = {
  window: {
    WaterLogic:L, RIVER_NODES:[],
    WaterMap: { create(){ return Object.assign({}, noopMap); } },
    addEventListener(){}
  },
  document:doc, fetch:fakeFetch, console,
  Set, Map, JSON, Date, Math, Number, String, Object, Array, Boolean, Error, Promise,
  Blob: class {}, URL: { createObjectURL:() => 'blob:x', revokeObjectURL(){} },
  FileReader: class {}, confirm:() => true, prompt:() => 3, alert(){}, setTimeout, clearTimeout
};
vm.runInNewContext(scripts[scripts.length - 1][1], sandbox);
function click(dataset){
  const target = { closest(){ return { dataset:dataset, disabled:false }; } };
  const fns = listeners.__doc && listeners.__doc.click ? [].concat(listeners.__doc.click) : [];
  fns.forEach(fn => fn({ target:target, preventDefault(){} }));
}
(async function(){
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  assert.ok(els.pane.innerHTML.includes('第一轮'), '首屏应渲染第一轮');
  click({ act:'root-water', arg:'R_r001', w:'5' });
  click({ act:'root-auto' });
  assert.ok(els.pane.innerHTML.includes('第二轮'), '生成后应进入第二轮');
  click({ act:'review-next' });
  click({ act:'tab', arg:'save' });
  assert.ok(els.pane.innerHTML.includes('写回'), '第三步应渲染写回面板');
  click({ act:'save' });
  await new Promise(r => setImmediate(r));
  assert.ok(els.pane.innerHTML.includes('已写回'), '写回应显示结果');
  console.log('  页面脚本冒烟通过（第一轮 → 传播 → 第二轮 → 写回）');
})().catch(function(e){ console.error(e); process.exitCode = 1; });
