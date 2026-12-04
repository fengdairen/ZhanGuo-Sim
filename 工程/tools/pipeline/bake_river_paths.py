#!/usr/bin/env python3
"""从 water_id 的像素链抽出**有序折线**，平滑后交给 Godot 画成河流带子。

为什么不再用距离场画河：距离场只能表示"离骨架多远"，骨架本身是 1px 像素台阶，
台阶会原样变成河道折角 —— 放大看就是锯齿河。P 社的 rivers.bmp 同样是 1px 骨架，
但引擎是把 section 描成**带状网格**（并带源头收细）。这里做同一件事：
像素链 → 折线 → Chaikin 平滑 → JSON（画布坐标）。

输出  assets/map/river_paths.txt  {"paths":[{"id","name","width","pts":[[x,y]...],"taper":[...]}]}
      taper: 每点宽度系数 0..1；源头端点从 0 渐到 1，河口/汇流保持 1（不做圆头）

用法  & "<python>" 工程/tools/pipeline/bake_river_paths.py
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
WATER = ASSETS / "water_id_8192.png.bin"
META = REPO / "data/map/water/water_meta.csv"
OUT = ASSETS / "river_paths.txt"

RIVER_MAX = 182
LAKE_LO, LAKE_HI = 183, 213
COAST_LO, COAST_HI = 214, 216


def chaikin(pts: list[tuple[float, float]], rounds: int = 2) -> list[tuple[float, float]]:
    """Chaikin 细分：把折线切成平滑曲线，端点保持不动（源头/河口不能漂）。"""
    for _ in range(rounds):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            out.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
            out.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
        out.append(pts[-1])
        pts = out
    return pts


def rdp(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Douglas-Peucker：平滑后的曲线用更少的点表示（点仍然落在同一条平滑曲线上）。"""
    if len(pts) < 3:
        return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    norm = (dx * dx + dy * dy) ** 0.5
    best, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        if norm < 1e-9:
            d = ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5
        else:
            d = abs(dy * (x - x0) - dx * (y - y0)) / norm
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [pts[0], pts[-1]]
    left = rdp(pts[:idx + 1], eps)
    right = rdp(pts[idx:], eps)
    return left[:-1] + right


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(WATER), dtype=np.uint16)
    h, w = arr.shape
    canvas = (9101.0, 8509.0)
    try:
        m = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
        canvas = (float(m["canvas"][0]), float(m["canvas"][1]))
    except Exception:
        pass
    sx, sy = canvas[0] / w, canvas[1] / h
    texel = canvas[0] / w

    meta = {}
    with META.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("kind") == "river":
                meta[int(r["id"])] = r

    lake = (arr >= LAKE_LO) & (arr <= LAKE_HI)
    coast = (arr >= COAST_LO) & (arr <= COAST_HI)

    def water_near(y: int, x: int) -> bool:
        """8 邻域里有没有湖/海岸/别的河（判断这个端点是不是"河口/汇流"）。"""
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yy, xx = y + dy, x + dx
                if not (0 <= yy < h and 0 <= xx < w):
                    continue
                v = int(arr[yy, xx])
                if v and (v != cid and (LAKE_LO <= v <= COAST_HI or (1 <= v <= RIVER_MAX))):
                    return True
        return False

    paths = []
    n_src = n_mouth = 0
    for cid in range(1, RIVER_MAX + 1):
        mask = arr == cid
        if not mask.any():
            continue
        rows, cols = np.nonzero(mask)
        pts = set(zip(rows.tolist(), cols.tolist()))

        def nb(p):
            y, x = p
            return [q for q in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)) if q in pts]

        ends = [p for p in pts if len(nb(p)) <= 1]
        visited: set[tuple[int, int]] = set()
        chains: list[list[tuple[int, int]]] = []
        for s in (ends or [next(iter(pts))]):
            if s in visited:
                continue
            chain = [s]
            visited.add(s)
            cur = s
            while True:
                nxt = [q for q in nb(cur) if q not in visited]
                if not nxt:
                    break
                cur = nxt[0]
                chain.append(cur)
                visited.add(cur)
                for branch in nxt[1:]:
                    # 分叉：从分叉点另起一条链（保持"每个 section 都有起点"）
                    ends.append(branch)
            chains.append(chain)
        # 处理分叉产生的剩余像素（保证不丢）
        for p in sorted(pts - visited):
            chain = [p]
            visited.add(p)
            cur = p
            while True:
                nxt = [q for q in nb(cur) if q not in visited]
                if not nxt:
                    break
                cur = nxt[0]
                chain.append(cur)
                visited.add(cur)
            chains.append(chain)

        row = meta.get(cid, {})
        width = float(row.get("width") or 3.0)
        name = (row.get("name") or "").strip()
        taper_len = max(18, min(90, int(round(width * 5.5 / texel))))
        for chain in chains:
            if len(chain) < 2:
                continue
            # 端点判断：起点/终点靠不靠湖/海/别的河
            start_is_mouth = water_near(*chain[0])
            end_is_mouth = water_near(*chain[-1])
            if start_is_mouth and end_is_mouth:
                taper = [1.0] * len(chain)
                n_mouth += 2
            elif start_is_mouth or end_is_mouth:
                n_mouth += 1
                n_src += 1
                # 源头在另一端
                src_at_start = end_is_mouth
                taper = []
                for i in range(len(chain)):
                    d = i if src_at_start else len(chain) - 1 - i
                    taper.append(min(1.0, d / taper_len))
            else:
                # 两头都不靠水：两端都当源头收细
                n_src += 2
                taper = [min(1.0, min(i, len(chain) - 1 - i) / taper_len) for i in range(len(chain))]

            smooth = chaikin([(float(x), float(y)) for y, x in chain], rounds=2)
            smooth = rdp(smooth, eps=0.45)
            # Chaikin + RDP 后点数变了：按原链索引线性映射 taper
            n_orig, n_smooth = len(chain), len(smooth)
            tsp = [taper[min(n_orig - 1, int(round(k * (n_orig - 1) / max(n_smooth - 1, 1))))]
                   for k in range(n_smooth)]
            paths.append({
                "id": cid,
                "name": name,
                "width": round(width, 2),
                "pts": [[round(x * sx, 1), round(y * sy, 1)] for x, y in smooth],
                "taper": [round(t, 3) for t in tsp],
            })

    OUT.write_text(json.dumps({"canvas": list(canvas), "paths": paths},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    total_pts = sum(len(p["pts"]) for p in paths)
    print(f"river_paths: {len(paths)} 段 / {total_pts} 点 / 源头 {n_src} 河口·汇流 {n_mouth}")
    print(f"→ {OUT.name}  {OUT.stat().st_size/1048576:.2f} MB  {time.time()-t0:.1f}s")

    # ---- 河名锚点（原来在 bake_river_pixels.py 里，那个脚本已删）----
    lines = ["name,x,y,rank,water,len"]
    for cid, row in sorted(meta.items()):
        mask = arr == cid
        cnt = int(mask.sum())
        if cnt == 0 or not (row.get("name") or "").strip():
            continue
        ys, xs = np.nonzero(mask)
        cx, cy = (xs.min() + xs.max()) / 2.0, (ys.min() + ys.max()) / 2.0
        k = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
        lines.append(f"{row['name'].strip()},{xs[k]*sx:.1f},{ys[k]*sy:.1f},"
                     f"{row.get('rank') or 0},{row.get('water') or 0},{cnt}")
    (ASSETS / "river_labels.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"→ river_labels.txt  {len(lines)-1} 条河")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
