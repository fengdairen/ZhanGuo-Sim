#!/usr/bin/env python3
"""水体像素图校验（P 社 硬约束）。

判据（照 CK3 文档里"不渲染"的几种情况）：
    R1 每个像素 id 在 water_meta.csv 里都有定义，反之亦然
    R2 线要素（河/海岸）**1 像素宽**：不允许 2×2 全同 id 的实心块
    R3 **只许正交相邻**：只靠对角相连的像素数 = 0
    R4 线要素不能有孤立像素（没有任何 8 邻同 id）
    R5 正交邻居数 ≤3（分叉点 3，普通点 2）

全部按"整图位移比较"向量化，一次算完再按 id 汇总。

输出 dist/map-parcels/water_pixels_report.txt

用法
    & "<python>" tools/pipeline/check_water_pixels.py
"""

from __future__ import annotations

import csv
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT = REPO / "dist/map-parcels/water_pixels_report.txt"


def shift_cmp(a: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """返回"与 (dy,dx) 邻位同值且非 0"的布尔图（形状与 a 相同）。"""
    H, W = a.shape
    out = np.zeros((H, W), dtype=bool)
    ys = slice(max(0, dy), H + min(0, dy))
    xs = slice(max(0, dx), W + min(0, dx))
    ys2 = slice(max(0, -dy), H + min(0, -dy))
    xs2 = slice(max(0, -dx), W + min(0, -dx))
    out[ys, xs] = a[ys, xs] == a[ys2, xs2]
    out &= a > 0
    return out


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    H, W = arr.shape
    meta = list(csv.DictReader((DATA / "water/water_meta.csv").open(encoding="utf-8")))
    kind_of = {int(r["id"]): r["kind"] for r in meta}
    name_of = {int(r["id"]): r["name"] for r in meta}
    ids = np.unique(arr)
    ids = ids[ids > 0]
    missing_meta = [int(i) for i in ids if int(i) not in kind_of]
    unused_meta = [i for i in kind_of if i not in set(int(x) for x in ids)]

    n8 = np.zeros((H, W), dtype=np.uint8)
    n4 = np.zeros((H, W), dtype=np.uint8)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            m = shift_cmp(arr, dy, dx)
            n8 += m
            if abs(dy) + abs(dx) == 1:
                n4 += m
    print(f"neighbour pass {time.time()-t0:.1f}s")

    isolated = (arr > 0) & (n8 == 0)
    diag_only = (arr > 0) & (n8 > 0) & (n4 == 0)
    deg4 = (arr > 0) & (n4 >= 4)
    sq = (arr[:-1, :-1] == arr[1:, :-1]) & (arr[:-1, :-1] == arr[:-1, 1:]) & \
         (arr[:-1, :-1] == arr[1:, 1:]) & (arr[:-1, :-1] > 0)
    sr = np.zeros_like(arr, dtype=bool)
    sr[:-1, :-1] = sq

    stats = {}
    for fid in ids:
        fid = int(fid)
        m = arr == fid
        stats[fid] = {
            "px": int(m.sum()),
            "isolated": int((isolated & m).sum()),
            "diag_only": int((diag_only & m).sum()),
            "solid2x2": int((sr & m).sum()),
            "deg4plus": int((deg4 & m).sum()),
            "deg_max": int(n4[m].max()) if m.any() else 0,
        }

    per = {}
    for kind in ("river", "coast", "lake"):
        rows = [stats[i] for i, k in kind_of.items() if k == kind and i in stats]
        if not rows:
            continue
        per[kind] = {
            "features": len(rows),
            "px": sum(r["px"] for r in rows),
            "isolated": sum(r["isolated"] for r in rows),
            "diag_only": sum(r["diag_only"] for r in rows),
            "solid2x2": sum(r["solid2x2"] for r in rows),
            "deg4plus": sum(r["deg4plus"] for r in rows),
            "deg_max": max(r["deg_max"] for r in rows),
        }

    lines = ["# 水体像素图校验（P 社 约束）", "",
             f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"栅格: {W}x{H}  png {(ASSETS / 'water_id_8192.png.bin').stat().st_size/1e6:.2f} MB",
             "要素: " + ", ".join(f"{k} {v}" for k, v in Counter(kind_of.values()).items()),
             f"用到的 id {len(ids)} / meta {len(kind_of)}；缺 meta {len(missing_meta)}；meta 多余 {len(unused_meta)}",
             ""]
    ok = not missing_meta and not unused_meta
    for kind in ("river", "coast", "lake"):
        st = per.get(kind)
        if not st:
            continue
        lines.append(f"## {kind}（{st['features']} 个，{st['px']} px）")
        checks = [
            ("孤立像素（应 0）", st["isolated"], st["isolated"] == 0),
            ("只靠对角相连（应 0）", st["diag_only"], st["diag_only"] == 0),
        ]
        if kind != "lake":
            checks += [
                ("2×2 实心块（应 0，= 2px 宽）", st["solid2x2"], st["solid2x2"] == 0),
                ("正交邻居 ≥4 的像素（应 0）", st["deg4plus"], st["deg4plus"] == 0),
            ]
        for label, val, good in checks:
            lines.append(f"- {label}: **{val}** {'PASS' if good else 'FAIL'}")
            ok = ok and good
        if kind != "lake":
            lines.append(f"- 正交邻居最大度: {st['deg_max']}（分叉点应为 3）")
        lines.append("")

    worst = sorted(((v["solid2x2"], v["deg4plus"], k) for k, v in stats.items()
                    if kind_of.get(k) in ("river", "coast")), reverse=True)[:5]
    lines.append("## 最差的 5 个要素（2×2 块 / ≥4 度 / id）")
    for s2, d4, fid in worst:
        lines.append(f"- {fid} {name_of.get(fid,'')} ({kind_of.get(fid,'')}): 2x2={s2} deg4+={d4}")
    lines.append("")
    lines.append(f"总判定: {'PASS' if ok else 'FAIL'}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"report → {OUT}  {time.time()-t0:.1f}s")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
