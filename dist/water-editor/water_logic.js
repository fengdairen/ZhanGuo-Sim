/* 水量调节的纯逻辑：父河推导、分级传播、差异统计。
   浏览器与 Node 冒烟测试共用同一份，避免两边规则漂移。 */
(function (root) {
  'use strict';

  var CN = ['零', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
  var WATER_LABEL = { 1: '极少', 2: '少', 3: '中', 4: '多', 5: '丰' };
  var WATER_WIDTH = { 1: 2.4, 2: 3.6, 3: 5.2, 4: 7.4, 5: 10.0 };

  function clampWater(v) {
    var n = Number(v);
    if (!Number.isFinite(n)) return 3;
    return Math.max(1, Math.min(5, Math.round(n)));
  }

  function mouthIndex(seg) {
    var pts = seg.pts || [];
    return seg.flow === -1 ? 0 : Math.max(0, pts.length - 1);
  }

  function sourceIndex(seg) {
    var pts = seg.pts || [];
    return seg.flow === -1 ? Math.max(0, pts.length - 1) : 0;
  }

  function linkAt(seg, at) {
    var links = seg.links || [];
    for (var i = 0; i < links.length; i++) {
      if (links[i] && links[i].at === at) return links[i];
    }
    return null;
  }

  // 父河以 links 为准；parent 字段只作兜底（历史数据里它可能被写坏）。
  function parentRefOf(seg) {
    var L = linkAt(seg, mouthIndex(seg));
    if (L && L.kind === 'mouth' && (L.river || L.seg)) {
      return { river: L.river || null, seg: L.seg || null, idx: L.idx, source: 'link' };
    }
    var p = seg.parent;
    if (p && (p.river || p.seg)) {
      return { river: p.river || null, seg: p.seg || null, idx: p.idx, source: 'parent' };
    }
    return null;
  }

  function isArtificial(seg) {
    return !!seg && seg.nature === 'artificial';
  }

  function sourceLake(seg) {
    var L = linkAt(seg, sourceIndex(seg));
    return L && L.lake ? L.lake : null;
  }

  function nameOf(g) {
    return g.name || g.id;
  }

  function levelLabel(g) {
    if (g.artificial) return '运河';
    if (g.level === 0) return g.lakeSource ? '天然水道' : '干流';
    return (CN[g.level] || g.level) + '级支流';
  }

  function buildModel(data) {
    var segs = (data && data.segments) || [];
    var groups = new Map();
    var bySeg = new Map();
    var segToRiver = new Map();

    segs.forEach(function (s) {
      var rid = s.river || s.id;
      if (!groups.has(rid)) {
        groups.set(rid, {
          id: rid, name: '', segments: [], children: [],
          parentRef: null, parentRiver: null,
          artificial: false, lakeSource: false,
          level: null, label: '', cycle: false
        });
      }
      var g = groups.get(rid);
      g.segments.push(s);
      if (!g.name && s.name) g.name = s.name;
      bySeg.set(s.id, s);
      segToRiver.set(s.id, rid);
    });

    var malformedParent = segs.filter(function (s) {
      return s.parent && !(s.parent.river || s.parent.seg);
    }).map(function (s) { return s.id; });

    function resolveRiver(ref) {
      if (!ref) return null;
      return ref.river || segToRiver.get(ref.seg) || null;
    }

    groups.forEach(function (g) {
      g.artificial = g.segments.some(isArtificial);
      g.lakeSource = g.segments.some(sourceLake);
      // 运河是连接件，不进支流树；即便端口接了河也没有父级。
      if (g.artificial) return;
      for (var i = 0; i < g.segments.length; i++) {
        var ref = parentRefOf(g.segments[i]);
        if (ref) {
          g.parentRef = ref;
          g.parentRiver = resolveRiver(ref);
          break;
        }
      }
      if (g.parentRiver && !groups.has(g.parentRiver)) {
        g.brokenParent = true;
        g.parentRiver = null;
      }
    });

    groups.forEach(function (g) {
      if (g.parentRiver && groups.get(g.parentRiver)) {
        groups.get(g.parentRiver).children.push(g.id);
      }
    });

    var list = Array.from(groups.values());
    var roots = list.filter(function (g) { return !g.parentRiver; });
    roots.sort(function (a, b) {
      if (a.artificial !== b.artificial) return a.artificial ? 1 : -1;
      return nameOf(a).localeCompare(nameOf(b), 'zh') || a.id.localeCompare(b.id);
    });

    var queue = [];
    function assign(g, level) {
      if (g.level !== null) return;
      g.level = level;
      queue.push(g);
    }
    function drain() {
      while (queue.length) {
        var g = queue.shift();
        g.children.forEach(function (cid) {
          var c = groups.get(cid);
          if (c) assign(c, g.level + 1);
        });
      }
    }
    roots.forEach(function (g) { assign(g, 0); });
    drain();
    // 数据若有环，不能让这些河永远没有水量：按额外根节点处理并标记。
    list.forEach(function (g) {
      if (g.level === null) {
        g.cycle = true;
        roots.push(g);
        assign(g, 0);
        drain();
      }
    });
    list.forEach(function (g) { g.label = levelLabel(g); });

    var maxLevel = list.reduce(function (m, g) { return Math.max(m, g.level); }, 0);
    return {
      data: data, groups: groups, list: list, roots: roots,
      bySeg: bySeg, byRiver: groups,
      malformedParent: malformedParent, maxLevel: maxLevel,
      riverCount: groups.size, segmentCount: segs.length
    };
  }

  function groupWater(g) {
    var vals = g.segments.map(function (s) { return clampWater(s.water); });
    return {
      min: Math.min.apply(null, vals),
      max: Math.max.apply(null, vals),
      uniform: vals.every(function (v) { return v === vals[0]; }),
      value: vals[0]
    };
  }

  function setGroupWater(g, water) {
    var w = clampWater(water);
    g.segments.forEach(function (s) { s.water = w; });
    return w;
  }

  function setSegmentWater(model, segId, water) {
    var s = model.bySeg.get(segId);
    if (!s) return false;
    s.water = clampWater(water);
    return true;
  }

  function snapshotWater(data) {
    var out = {};
    ((data && data.segments) || []).forEach(function (s) {
      out[s.id] = { water: clampWater(s.water), name: s.name || '', section: s.section || '', river: s.river || '' };
    });
    return out;
  }

  function diffWater(before, after) {
    var out = [];
    Object.keys(after).forEach(function (id) {
      var a = before[id], b = after[id];
      if (!a) {
        out.push({ id: id, river: b.river, name: b.name, section: b.section, old: null, now: b.water });
      } else if (a.water !== b.water) {
        out.push({ id: id, river: b.river, name: b.name, section: b.section, old: a.water, now: b.water });
      }
    });
    return out;
  }

  // 从每一条无父河出发，按层级逐级递减；运河自身由人工给值，不接收传播。
  function propagate(model, options) {
    var opts = options || {};
    var step = Math.max(1, Math.min(4, Number(opts.step) || 1));
    var floor = Math.max(1, Math.min(5, Number(opts.floor) || 1));
    var plan = [];
    var changed = 0;

    function walk(g, water) {
      var w = clampWater(water);
      g.segments.forEach(function (s) {
        if (clampWater(s.water) !== w) changed++;
        s.water = w;
      });
      var parentWater = g.parentRiver && model.groups.get(g.parentRiver)
        ? clampWater(model.groups.get(g.parentRiver).segments[0].water) : null;
      plan.push({
        river: g.id, name: g.name, level: g.level, label: g.label,
        water: w, parentWater: parentWater,
        expected: parentWater === null ? w : Math.max(floor, parentWater - step)
      });
      g.children.forEach(function (cid) {
        var child = model.groups.get(cid);
        if (child) walk(child, Math.max(floor, w - step));
      });
    }

    model.roots.forEach(function (r) { walk(r, r.segments[0].water); });
    return { step: step, floor: floor, plan: plan, changedSegments: changed };
  }

  function distribution(model) {
    var out = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    model.list.forEach(function (g) {
      g.segments.forEach(function (s) { out[clampWater(s.water)]++; });
    });
    return out;
  }

  var api = {
    WATER_LABEL: WATER_LABEL,
    WATER_WIDTH: WATER_WIDTH,
    clampWater: clampWater,
    buildModel: buildModel,
    groupWater: groupWater,
    setGroupWater: setGroupWater,
    setSegmentWater: setSegmentWater,
    snapshotWater: snapshotWater,
    diffWater: diffWater,
    propagate: propagate,
    distribution: distribution,
    nameOf: nameOf
  };

  root.WaterLogic = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
