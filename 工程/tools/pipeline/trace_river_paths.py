#!/usr/bin/env python3
"""从水体像素图串出河的折线（派生视图），并自查断点。

像素是权威；这份折线是**派生**：只给"沿水系取段"、长度、命名、对拍用，永远不手改。

产物
    data/map/water/river_paths.json     每条河 → 若干条有序折线（世界坐标）+ 两端归类
    dist/map-parcels/river_paths_report.txt   自查报告（断成几截、断在哪、端点接什么）
    dist/map-parcels/river_paths_diag.png     诊断图：绿=单段，橙/红=断成多段，红点=近距断口

用法
    & "<python>" tools/pipeline/trace_river_paths.py
"""

from __future__ import annotations

import csv
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT_JSON = DATA / "water" / "river_paths.json"
OUT_TXT = REPO / "dist/map-parcels/river_paths_report.txt"
OUT_PNG = REPO / "dist/map-parcels/river_paths_diag.png"

W = 8192
RIVER_MAX = 182
LAKE_LO, LAKE_HI = 183, 213
COAST_LO = 214
CANVAS_W = 9101.0
GAP_PX = 9           # 同一条河两截端点相距 ≤9 texel 记为"近距断口"
SPECK_PX = 6         # 比这还短的段记为碎屑


def neighbors(p, s):
    x, y = p
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        q = (x + dx, y + dy)
        if q in s:
            yield q


def extract_chains(pts: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """把像素集合拆成有序折线（节点 = 度≠2 的像素；剩下的环单独成段）。"""
    deg = {p: sum(1 for _ in neighbors(p, pts)) for p in pts}
    nodes = {p for p, d in deg.items() if d != 2}
    used: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    def edge(a, b):
        return (a, b) if a < b else (b, a)

    chains: list[list[tuple[int, int]]] = []
    for n in nodes:
        for q in neighbors(n, pts):
            e = edge(n, q)
            if e in used:
                continue
            used.add(e)
            chain = [n, q]
            prev, cur = n, q
            while cur not in nodes:
                nxt = None
                for t in neighbors(cur, pts):
                    if t == prev:
                        continue
                    e2 = edge(cur, t)
                    if e2 in used:
                        continue
                    nxt = t
                    used.add(e2)
                    break
                if nxt is None:
                    break
                prev, cur = cur, nxt
                chain.append(cur)
            chains.append(chain)
    # 纯环
    seen = {p for c in chains for p in c}
    for p in pts:
        if p in seen:
            continue
        chain = [p]
        prev, cur = None, p
        while True:
            nxt = None
            for t in neighbors(cur, pts):
                if t != prev and t not in seen:
                    nxt = t
                    break
            if nxt is None:
                break
            chain.append(nxt)
            seen.add(nxt)
            prev, cur = cur, nxt
        seen.add(p)
        chains.append(chain)
    return chains


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    H, Wd = arr.shape
    meta = {int(r["id"]): r for r in csv.DictReader((DATA / "water/water_meta.csv").open(encoding="utf-8"))}
    scale = CANVAS_W / Wd
    inv = scale          # 像素 → 世界（CANVAS_W/Wd）

    lake = (arr >= LAKE_LO) & (arr <= LAKE_HI)
    coast = arr >= COAST_LO
    river_any = (arr > 0) & (arr <= RIVER_MAX)

    def near_kind(x, y, rid):
        """端点周围 3×3 里有什么：lake / coast / river / none。"""
        kinds = set()
        for yy in range(max(0, y - 1), min(H, y + 2)):
            for xx in range(max(0, x - 1), min(Wd, x + 2)):
                v = int(arr[yy, xx])
                if v == 0:
                    continue
                if LAKE_LO <= v <= LAKE_HI:
                    kinds.add("lake")
                elif v >= COAST_LO:
                    kinds.add("coast")
                elif v != rid:
                    kinds.add("river")
        return kinds

    def classify_gap(a, b, rid):
        """两个断点之间隔着什么：湖 / 别的河 / 海岸 / 啥也没有。"""
        pa, pb = a["px"], b["px"]
        n = int(max(abs(pb[0] - pa[0]), abs(pb[1] - pa[1]))) + 1
        kinds = set()
        for k in range(n + 1):
            t = k / n
            x = int(round(pa[0] + (pb[0] - pa[0]) * t))
            y = int(round(pa[1] + (pb[1] - pa[1]) * t))
            if not (0 <= x < Wd and 0 <= y < H):
                continue
            v = int(arr[y, x])
            if LAKE_LO <= v <= LAKE_HI:
                kinds.add("lake")
            elif v >= COAST_LO:
                kinds.add("coast")
            elif 0 < v <= RIVER_MAX and v != rid:
                kinds.add("river")
        for k in ("lake", "river", "coast"):
            if k in kinds:
                return k
        return "open"

    def nearest_water(px, py, rid, r=12):
        best = 99.0
        for yy in range(max(0, py - r), min(H, py + r + 1)):
            for xx in range(max(0, px - r), min(Wd, px + r + 1)):
                v = int(arr[yy, xx])
                if v and v != rid:
                    d = math.hypot(xx - px, yy - py)
                    if d < best:
                        best = d
        return best

    rivers = []
    stats = {"single": 0, "multi": 0, "specks": 0, "chains": 0, "gaps": 0}
    end_kind = Counter()
    issues = []
    diag_chains: list[tuple[str, list[list[tuple[int, int]]]]] = []

    for rid in range(1, RIVER_MAX + 1):
        m = arr == rid
        if not m.any():
            continue
        ys, xs = np.nonzero(m)
        s = set(zip(xs.tolist(), ys.tolist()))
        chains = extract_chains(s)
        chains.sort(key=len, reverse=True)
        stats["chains"] += len(chains)
        if len(chains) == 1:
            stats["single"] += 1
        else:
            stats["multi"] += 1
        specks = [c for c in chains if len(c) < SPECK_PX]
        stats["specks"] += len(specks)

        ends = []
        for ci, c in enumerate(chains):
            for pos, p in ((0, c[0]), (1, c[-1])):
                k = near_kind(p[0], p[1], rid)
                tag = "lake" if "lake" in k else ("coast" if "coast" in k else ("river" if "river" in k else "none"))
                end_kind[tag] += 1
                ends.append({"chain": ci, "pos": pos, "xy": [round(p[0] * inv, 1), round(p[1] * inv, 1)],
                             "kind": tag, "px": [p[0], p[1]],
                             "near": (round(nearest_water(p[0], p[1], rid), 1) if tag == "none" else 0)})
        # 近距断口：不同段、不同端点、距离 ≤GAP_PX
        gaps = []
        for i in range(len(ends)):
            for j in range(i + 1, len(ends)):
                a, b = ends[i], ends[j]
                if a["chain"] == b["chain"]:
                    continue
                d = math.dist(a["px"], b["px"])
                if d <= GAP_PX:
                    gaps.append({"a": a["xy"], "b": b["xy"], "d_texel": round(d, 1),
                                 "via": classify_gap(a, b, rid)})
        stats["gaps"] += len(gaps)

        name = meta.get(rid, {}).get("name", "")
        rivers.append({
            "id": int(rid), "key": meta.get(rid, {}).get("key", ""), "name": name,
            "water": int(meta.get(rid, {}).get("water") or 3),
            "width": float(meta.get(rid, {}).get("width") or 0),
            "px": int(m.sum()),
            "chains": [[[round(x * inv, 1), round(y * inv, 1)] for x, y in c] for c in chains],
            "ends": [{k: v for k, v in e.items() if k != "px"} for e in ends],
            "gaps": gaps,
        })
        if len(chains) > 1 or specks or gaps:
            issues.append((rid, name, len(chains), [len(c) for c in chains][:6], len(gaps),
                           [e["kind"] for e in ends][:8]))
        diag_chains.append((name, chains))

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"version": 1, "canvas": [9101, 8509],
                                    "note": "派生自 water_id_8192，不手改；每次烘完重建",
                                    "rivers": rivers}, ensure_ascii=False, separators=(",", ":")),
                        encoding="utf-8")

    # ---- 诊断图 ----
    P = 2275
    Q = round(H * P / Wd)
    base = np.asarray(Image.fromarray((river_any * 255).astype(np.uint8)).resize((P, Q), Image.BOX)) > 0
    img = np.tile(np.array([242, 234, 214], dtype=np.uint8), (Q, P, 1))
    img[base] = [190, 205, 215]
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    sc = P / Wd
    palette = [(60, 140, 80), (220, 140, 40), (200, 60, 60), (150, 60, 170), (40, 120, 200)]
    for idx, (name, chains) in enumerate(diag_chains):
        for ci, c in enumerate(chains):
            col = palette[0] if len(chains) == 1 else palette[1 + ci % 4]
            dr.line([(x * sc, y * sc) for x, y in c], fill=col, width=1)
    # 近距断口：红点
    for r in rivers:
        for g in r["gaps"]:
            for xy in (g["a"], g["b"]):
                cx = xy[0] * P / CANVAS_W
                cy = xy[1] * Q / 8509.0
                dr.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], outline=(220, 30, 30))
    im.save(OUT_PNG)

    # ---- 报告 ----
    lines = ["# 河流串线自查（从 water_id_8192 派生）", "",
             f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"河 {len(rivers)} 条，总段数 {stats['chains']}；单段 {stats['single']} 条，"
             f"断成多段 {stats['multi']} 条；碎屑（<{SPECK_PX}px）{stats['specks']} 段；"
             f"近距断口（≤{GAP_PX} texel）{stats['gaps']} 处", "",
             "## 端点接什么（每个端点归类）", ""]
    for k, v in end_kind.most_common():
        lines.append(f"- {k}: {v}")
    via = Counter(g["via"] for r in rivers for g in r["gaps"])
    near = Counter()
    for r in rivers:
        for e in r["ends"]:
            if e["kind"] == "none":
                d = e.get("near") or 99
                near["≤2 texel" if d <= 2 else "3–5" if d <= 5 else "6–12" if d <= 12 else ">12（真源头/真断头）"] += 1
    lines += ["", "## 断口之间隔着什么（近距断口 %d 处）" % sum(via.values()), ""]
    for k, v in via.most_common():
        lines.append(f"- {k}: {v}")
    lines += ["", "## 悬空端点（接不到任何水）离最近的水体多远", ""]
    for k, v in near.most_common():
        lines.append(f"- {k}: {v}")
    lines += ["", "## 断得最多的 30 条", "",
              "| 河 | 名字 | 段数 | 各段像素（前6） | 近距断口 | 端点类型 |",
              "|---|---|---:|---|---:|---|"]
    for rid, name, nch, lens, ngap, kinds in sorted(issues, key=lambda t: -t[2])[:30]:
        lines.append(f"| {rid} | {name} | {nch} | {lens} | {ngap} | {kinds} |")
    OUT_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"rivers {len(rivers)}  chains {stats['chains']}  single {stats['single']}  multi {stats['multi']}  "
          f"specks {stats['specks']}  gaps {stats['gaps']}")
    print(f"ends {dict(end_kind)}")
    print(f"→ {OUT_JSON.name} {OUT_JSON.stat().st_size/1e6:.2f} MB, {OUT_TXT.name}, {OUT_PNG.name}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
