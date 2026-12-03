#!/usr/bin/env python3
"""地块邻接表 + 跨河表（P 社"河不是省、跨河是邻接属性"的落地）。

输入
    parcel_id_8192.png.bin    地块号（p#### + 湖 1500 段）
    river_id_8192.png.bin     1 texel 河中心线（bake_river_id.py 产物）
    data/map/borders.json     用来做 G7a 一致性核对（沿水系边的引用）

输出
    data/map/parcel_adjacency.csv   a,b,border_px,has_river,max_water
    data/map/parcel_crossings.csv   a,b,river_id,water,name,x,y,votes
    dist/map-parcels/river_graph_report.txt   G7 结果

判定（与 HOI4 同源）：河中心线只要**贴到**一对地块的公共边界（8 邻域内出现边界 texel），
这对地块就算跨河；河心离边界超过 1 texel 的河段不计（那说明河在块内部，不是边界）。
"""

from __future__ import annotations

import csv
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT_VISUAL = REPO / "dist/map-parcels"
BORDERS = DATA / "borders.json"
SEGMENTS = DATA / "rivers/river_segments.json"
REPORT = OUT_VISUAL / "river_graph_report.txt"

W = 8192
PAIR_BAND = 1500          # 小于此值才算地块（1500+ 是湖）
CANVAS_W, CANVAS_H = 9101.0, 8509.0


def load_ids() -> np.ndarray:
    arr = np.asarray(Image.open(ASSETS / f"parcel_id_{W}.png.bin"))
    if arr.ndim == 3:
        arr = arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * 256
    return arr.astype(np.uint16)


def load_lake_mask() -> np.ndarray:
    arr = np.asarray(Image.open(ASSETS / f"water_id_{W}.png.bin"), dtype=np.uint16)
    return (arr >= 183) & (arr <= 213)


def load_river() -> np.ndarray:
    """读水体像素图，只留河（1..182）；湖/海岸在这里当"非河"。"""
    arr = np.asarray(Image.open(ASSETS / f"water_id_{W}.png.bin"), dtype=np.uint16)
    arr[arr >= 183] = 0
    return arr


def main() -> int:
    t0 = time.time()
    ids = load_ids()
    riv = load_river()
    H, Wd = ids.shape
    print(f"id {Wd}x{H}  river texels {int((riv>0).sum())}")

    # ---------- 1. 邻接（4 邻域）----------
    counts: dict[int, int] = defaultdict(int)
    pair_maps = []
    for axis in (1, 0):
        a = ids[:, :-1] if axis == 1 else ids[:-1, :]
        b = ids[:, 1:] if axis == 1 else ids[1:, :]
        ok = (a != b) & (a > 0) & (a < PAIR_BAND) & (b > 0) & (b < PAIR_BAND)
        lo = np.minimum(a, b)[ok].astype(np.int64)
        hi = np.maximum(a, b)[ok].astype(np.int64)
        key = lo * 65536 + hi
        uniq, cnt = np.unique(key, return_counts=True)
        for k, c in zip(uniq.tolist(), cnt.tolist()):
            counts[k] += c
        kmap = np.zeros(ids.shape, dtype=np.int64)      # 图上"这条边属于哪一对"
        if axis == 1:
            kmap[:, :-1][ok] = key
        else:
            kmap[:-1, :][ok] = key
        pair_maps.append(kmap)
    print(f"adjacency {len(counts)} pairs  border texels {sum(counts.values())}")

    # ---------- 2. 跨河：河 texel 的 8 邻域命中的边界对 ----------
    kh, kv = pair_maps
    ys, xs = np.nonzero(riv > 0)
    rids = riv[ys, xs]
    combos, xall, yall = [], [], []
    for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)):
        yy, xx = ys + dy, xs + dx
        inb = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < Wd)
        for kmap in (kh, kv):
            k = np.zeros(ys.shape, dtype=np.int64)
            k[inb] = kmap[yy[inb], xx[inb]]
            sel = k > 0
            if not sel.any():
                continue
            combos.append(k[sel] * 256 + rids[sel].astype(np.int64))
            xall.append(xs[sel])
            yall.append(ys[sel])
    combo = np.concatenate(combos)
    X = np.concatenate(xall).astype(np.float64)
    Y = np.concatenate(yall).astype(np.float64)
    uniq, inv, cnt = np.unique(combo, return_inverse=True, return_counts=True)
    sx = np.bincount(inv, weights=X, minlength=len(uniq))
    sy = np.bincount(inv, weights=Y, minlength=len(uniq))
    keys = uniq // 256
    rids_u = uniq % 256

    # 一对地块只留票数最多的一条河
    order = np.lexsort((-cnt, keys))                 # 按 key 分组，组内票数降序
    first = np.ones(len(order), dtype=bool)
    first[1:] = keys[order][1:] != keys[order][:-1]
    best_rows = order[first]
    print(f"crossing votes {len(uniq)}  pairs with river {len(best_rows)}  {time.time()-t0:.1f}s")

    segs = json.loads(SEGMENTS.read_text(encoding="utf-8"))["segments"]
    scale_back = CANVAS_W / Wd

    # ---------- 3. 写两张表 ----------
    adj_rows = []
    best: dict[int, int] = {}
    for i in best_rows:
        best[int(keys[i])] = int(i)
    for key, px in sorted(counts.items()):
        a, b = key // 65536, key % 65536
        i = best.get(key)
        water = int(segs[rids_u[i] - 1].get("water") or 0) if i is not None else 0
        adj_rows.append((a, b, px, 1 if i is not None else 0, water))
    with (DATA / "parcel_adjacency.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["a", "b", "border_px", "has_river", "max_water"])
        w.writerows(adj_rows)

    cross_rows = []
    for key, i in sorted(best.items()):
        a, b = key // 65536, key % 65536
        r = int(rids_u[i])
        s = segs[r - 1]
        n = int(cnt[i])
        cross_rows.append((a, b, s["id"], int(s.get("water") or 0), s.get("name") or "",
                           round(sx[i] / n * scale_back, 1), round(sy[i] / n * scale_back, 1), n))
    with (DATA / "parcel_crossings.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["a", "b", "river_id", "water", "name", "x", "y", "votes"])
        w.writerows(cross_rows)

    n_with = len(best)
    print(f"adjacency {len(adj_rows)}  with_river {n_with} "
          f"({100*n_with/max(1,len(adj_rows)):.1f}%)  crossings {len(cross_rows)}")

    # ---------- 4. G7 ----------
    borders = json.loads(BORDERS.read_text(encoding="utf-8"))
    ok_n = miss_n = wrong_n = absorbed_n = 0
    lake_mask = load_lake_mask()

    def lake_near(x, y):
        return bool(lake_mask[max(0, y - 2):y + 3, max(0, x - 2):x + 3].any())
    bad = []
    for e in borders["edges"]:
        src = e.get("src") or {}
        typ = src.get("type") or ""
        if "water" not in typ and typ != "river":
            continue
        want = set()
        if typ in ("water", "river"):
            if src.get("kind") == "river":
                want.add(int(src.get("fi", src.get("ri", -1))) + 1)
        else:
            for f in src.get("features") or []:
                if f.get("kind") == "river":
                    want.add(int(f.get("fi", -1)) + 1)
        pts = e.get("pts") or []
        if not want or len(pts) < 2:
            continue
        mid = pts[len(pts) // 2]
        mx, my = int(mid[0] * Wd / CANVAS_W), int(mid[1] * Wd / CANVAS_W)
        window = riv[max(0, my - 2):my + 3, max(0, mx - 2):mx + 3]
        got = {int(v) for v in np.unique(window) if v > 0}
        if got & want:
            ok_n += 1
        elif lake_near(mx, my):
            # 河道在湖岸段已被并进湖（规则：湖岸的河就变成湖），算通过但要单独记账
            absorbed_n += 1
        elif not got:
            miss_n += 1
            bad.append((e.get("id"), sorted(want), "2 texel 内无河"))
        else:
            wrong_n += 1
            bad.append((e.get("id"), sorted(want), sorted(got)))

    tot = ok_n + absorbed_n + miss_n + wrong_n
    bywater = defaultdict(int)
    for r in cross_rows:
        bywater[r[3]] += 1
    lines = []
    p = lines.append
    p("# 河流栅格 / 跨河表 体检（G7）")
    p(f"\n生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    p(f"栅格: water_id_{W}（只取 1..182 = 河）；中心线 texel {int((riv>0).sum())} "
      f"({100*(riv>0).sum()/(Wd*H):.2f}% 画布)")
    p(f"邻接: {len(adj_rows)} 对（边界 texel {sum(counts.values())}）；跨河 {n_with} 对 "
      f"= {100*n_with/max(1,len(adj_rows)):.1f}%")
    p(f"跨河表: {len(cross_rows)} 行（每对只记票数最多的一条河）")
    p("\n## 跨河分布（按水量）")
    for wnum in sorted(bywater):
        p(f"- water {wnum}: {bywater[wnum]} 对")
    p("\n## G7a 沿水系边 ↔ 河栅格（判据：边中点 2 texel 内有同号河；细化为 1px 骨架后会偏 ≤1.5 texel）")
    p(f"- 通过 {ok_n + absorbed_n} / {tot}" + (f" = {100*(ok_n+absorbed_n)/tot:.2f}%" if tot else "") + f"（其中 {absorbed_n} 条落在湖岸：河道已按规则并进湖）")
    if bad:
        p(f"- 异常 {len(bad)} 条（前 10）：" + "; ".join(str(b) for b in bad[:10]))
    p("\n## G7b 数量护栏")
    p(f"- 跨河对 {n_with}，期望 1300–1800（首测 1650，区间是冒烟护栏不是设计目标）：{'PASS' if 1300 <= n_with <= 1800 else 'FAIL'}")
    p("\n## 口径")
    p("- 河心贴边（8 邻域内有地块边界）即算跨河；河在块内部不计。")
    p("- 一对地块只记一条河（票数最多）；河名/水量来自 river_segments.json。")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report → {REPORT}")
    print(f"G7a {ok_n + absorbed_n}/{tot} (lake-absorbed {absorbed_n})  crossings {n_with}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
