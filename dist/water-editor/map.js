/* 水量调节器的嵌入式舆图：权威描迹数据直接画，不依赖 15MB 底图。 */
(function (root) {
  'use strict';
  var WL = root.WaterLogic || {};
  var CW = 9101, CH = 8509, TAU = Math.PI * 2;
  var WIDTH = WL.WATER_WIDTH || { 1: 2.4, 2: 3.6, 3: 5.2, 4: 7.4, 5: 10.0 };
  var COLOR = { 1: '#c6dce9', 2: '#9cc4dd', 3: '#6ba5ca', 4: '#3d7eae', 5: '#1b5e8c' };

  function flat(pts) {
    if (!pts || !pts.length) return [];
    if (!Array.isArray(pts[0])) return pts;
    var out = [];
    for (var i = 0; i < pts.length; i++) out.push(pts[i][0], pts[i][1]);
    return out;
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function distToSegment(px, py, ax, ay, bx, by) {
    var dx = bx - ax, dy = by - ay;
    var len2 = dx * dx + dy * dy;
    var t = len2 ? ((px - ax) * dx + (py - ay) * dy) / len2 : 0;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
  }

  function create(canvas, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var view = opts.initialView ? {
      scale: opts.initialView.scale, tx: opts.initialView.tx, ty: opts.initialView.ty
    } : null;
    var dpr = 1, cw = 0, ch = 0;
    var data = null, model = null;
    var layers = { sea: [], lakes: [], coasts: [], nodes: [] };
    var focus = { river: null, parent: null, seg: null };
    var down = null, dragged = false;

    function point(e) {
      var r = canvas.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    }
    function toWorld(px, py) {
      return [(px - view.tx) / view.scale, (py - view.ty) / view.scale];
    }
    function strokePts(pts) {
      if (!pts || pts.length < 2) return;
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.stroke();
    }
    function strokeFlat(pts) {
      if (!pts || pts.length < 4) return;
      ctx.beginPath();
      ctx.moveTo(pts[0], pts[1]);
      for (var i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
      ctx.stroke();
    }
    function fillFlat(pts) {
      if (!pts || pts.length < 4) return;
      ctx.beginPath();
      ctx.moveTo(pts[0], pts[1]);
      for (var i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
    function strokeGroup(gid, color, extra, dash) {
      if (!gid || !model) return;
      var g = model.groups.get(gid);
      if (!g) return;
      ctx.strokeStyle = color;
      ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      ctx.setLineDash(dash ? [7 / view.scale, 6 / view.scale] : []);
      g.segments.forEach(function (s) {
        ctx.lineWidth = Math.max((dash ? 2.2 : 3.4) / view.scale, (WIDTH[s.water] || 5.2) + extra);
        strokePts(s.pts);
      });
      ctx.setLineDash([]);
    }

    function draw() {
      if (!view) view = { scale: 0.04, tx: 0, ty: 0 };
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cw, ch);
      ctx.fillStyle = '#faf3e2'; ctx.fillRect(0, 0, cw, ch);
      if (!data) return;

      ctx.save();
      ctx.setTransform(dpr * view.scale, 0, 0, dpr * view.scale, dpr * view.tx, dpr * view.ty);
      ctx.lineWidth = 1 / view.scale;

      ctx.fillStyle = '#e3eef3'; ctx.strokeStyle = '#a9c0cd';
      (layers.sea || []).forEach(function (poly) { fillFlat(flat(poly)); });

      ctx.fillStyle = '#d1e4f2'; ctx.strokeStyle = '#86aac4';
      (layers.lakes || []).forEach(function (l) { fillFlat(flat(l.pts || l)); });

      ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      (data.segments || []).forEach(function (s) {
        var pts = s.pts || [];
        if (pts.length < 2) return;
        var w = Number(s.water) || 3;
        ctx.strokeStyle = COLOR[w] || COLOR[3];
        ctx.lineWidth = Math.max(1.1 / view.scale, WIDTH[w] || 5.2);
        strokePts(pts);
      });

      ctx.strokeStyle = '#6b5a43';
      (layers.coasts || []).forEach(function (c) {
        ctx.lineWidth = Math.max(0.9 / view.scale, 2.2);
        strokeFlat(flat(c.pts || c));
      });

      if (layers.nodes && layers.nodes.length) {
        ctx.fillStyle = 'rgba(90,76,55,.55)';
        layers.nodes.forEach(function (n) {
          var r = Math.max(0.85 / view.scale, n[2] === '都' ? 12 : (n[2] === '城' ? 8 : 5));
          ctx.beginPath(); ctx.arc(n[3], n[4], r, 0, TAU); ctx.fill();
        });
      }

      strokeGroup(focus.parent, '#3f8f6a', 3, true);
      strokeGroup(focus.river, '#c4452f', 5, false);
      if (focus.seg) {
        var sg = model.bySeg.get(focus.seg);
        if (sg) {
          ctx.strokeStyle = '#7a1f16';
          ctx.lineWidth = Math.max(4 / view.scale, (WIDTH[sg.water] || 5.2) + 8);
          strokePts(sg.pts);
        }
      }
      ctx.restore();

      if (focus.river && model && model.groups.has(focus.river)) drawLabel();
    }

    function drawLabel() {
      var g = model.groups.get(focus.river);
      var best = null, bestLen = -1;
      g.segments.forEach(function (s) {
        var len = 0, p = s.pts || [];
        for (var i = 1; i < p.length; i++) len += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
        if (len > bestLen && p.length) { bestLen = len; best = p[Math.floor(p.length / 2)]; }
      });
      if (!best) return;
      var sx = best[0] * view.scale + view.tx, sy = best[1] * view.scale + view.ty;
      var text = (g.name || g.id) + ' · ' + (g.segments[0].water || 3);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.font = '500 13px "Songti SC","SimSun",serif';
      var tw = ctx.measureText(text).width;
      var bx = Math.max(4, Math.min(cw - tw - 18, sx - tw / 2 - 9));
      var by = Math.max(4, Math.min(ch - 30, sy - 34));
      ctx.fillStyle = 'rgba(250,243,226,.95)';
      ctx.strokeStyle = 'rgba(120,90,56,.5)'; ctx.lineWidth = 1;
      roundRect(ctx, bx, by, tw + 18, 24, 4); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#8a2f22';
      ctx.fillText(text, bx + 9, by + 16);
    }

    function hit(px, py) {
      if (!data || !view) return null;
      var p = toWorld(px, py), tol = 10 / view.scale;
      var best = null, bd = Infinity;
      (data.segments || []).forEach(function (s) {
        var pts = s.pts || [];
        for (var i = 1; i < pts.length; i++) {
          var d = distToSegment(p[0], p[1], pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
          if (d < bd) { bd = d; best = s; }
        }
      });
      return best && bd <= tol ? { segId: best.id, riverId: best.river || best.id } : null;
    }

    canvas.addEventListener('wheel', function (e) {
      e.preventDefault();
      var p = point(e), before = toWorld(p[0], p[1]);
      var ns = Math.max(0.008, Math.min(30, view.scale * Math.exp(-e.deltaY * 0.0015)));
      view.scale = ns;
      view.tx = p[0] - before[0] * ns;
      view.ty = p[1] - before[1] * ns;
      draw();
    }, { passive: false });
    canvas.addEventListener('pointerdown', function (e) {
      down = point(e); dragged = false;
      try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
    });
    canvas.addEventListener('pointermove', function (e) {
      if (!down) return;
      var p = point(e), dx = p[0] - down[0], dy = p[1] - down[1];
      if (Math.abs(dx) + Math.abs(dy) > 3) dragged = true;
      view.tx += dx; view.ty += dy; down = p; draw();
    });
    canvas.addEventListener('pointerup', function (e) {
      if (!down) return;
      var wasDrag = dragged; down = null; dragged = false;
      try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}
      if (wasDrag) return;
      var p = point(e), h = hit(p[0], p[1]);
      if (h && opts.onPick) opts.onPick(h);
    });

    function resize() {
      var r = canvas.getBoundingClientRect();
      cw = r.width || canvas.clientWidth || 480;
      ch = r.height || canvas.clientHeight || 360;
      dpr = root.devicePixelRatio || 1;
      var pw = Math.max(1, Math.round(cw * dpr)), ph = Math.max(1, Math.round(ch * dpr));
      if (canvas.width !== pw || canvas.height !== ph) { canvas.width = pw; canvas.height = ph; }
      if (!view) {
        var s = Math.min((cw - 24) / CW, (ch - 24) / CH);
        view = { scale: s, tx: (cw - CW * s) / 2, ty: (ch - CH * s) / 2 };
      }
      draw();
    }

    return {
      canvas: canvas,
      resize: resize,
      fit: function () {
        var s = Math.min((cw - 24) / CW, (ch - 24) / CH);
        view = { scale: s, tx: (cw - CW * s) / 2, ty: (ch - CH * s) / 2 };
        draw();
      },
      locate: function () {
        var ids = [focus.river, focus.parent].filter(Boolean), pts = [];
        ids.forEach(function (id) {
          var g = model && model.groups.get(id);
          if (g) g.segments.forEach(function (s) { pts = pts.concat(s.pts || []); });
        });
        if (!pts.length) return;
        var xs = pts.map(function (p) { return p[0]; }), ys = pts.map(function (p) { return p[1]; });
        var minx = Math.min.apply(null, xs), maxx = Math.max.apply(null, xs);
        var miny = Math.min.apply(null, ys), maxy = Math.max.apply(null, ys);
        // 让目标河占画面约一半，留下周边水系做方位参照；极短河段也不放到满屏。
        var s = Math.min((cw * 0.5) / Math.max(1, maxx - minx), (ch * 0.5) / Math.max(1, maxy - miny));
        s = Math.max(0.02, Math.min(1.0, s));
        view = { scale: s, tx: cw / 2 - (minx + maxx) / 2 * s, ty: ch / 2 - (miny + maxy) / 2 * s };
        draw();
      },
      getView: function () { return view ? { scale: view.scale, tx: view.tx, ty: view.ty } : null; },
      setData: function (d, m) { data = d; model = m; resize(); draw(); },
      setLayers: function (l) { layers = l || layers; draw(); },
      setFocus: function (f) { focus = f || {}; draw(); }
    };
  }

  root.WaterMap = { create: create };
})(typeof window !== 'undefined' ? window : globalThis);
