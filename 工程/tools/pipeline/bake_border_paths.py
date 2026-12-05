#!/usr/bin/env python3
"""从地块像素图提取**国界折线**（渲染缓存，不改变像素真相）→ border_paths.json

为什么要有这一步：距离场等值线 = "到像素阶梯边的距离"，放大后必然沿台阶走；
河流早就是折线，所以光滑。国界同理：把像素边界提成折线、Chaikin 平滑，
再用 Line2D 画，放大到 2.6× 也不会看见像素台阶。

真相仍是 parcel_id_8192 + parcel_owners：这份 JSON 只是渲染缓存，随时可重生成。

做法
    1) parcel_id(8192) 最近邻降到 --width（默认 4096）
    2) owners 查表 → 国号图
    3) 每个国家一个二值掩码，取正交边界边集，按顶点走成环（含内环/湖）
    4) Chaikin 平滑 2 次 + Douglas-Peucker 简化
    5) 世界坐标 = texel * 9101/width

用法
    & "<python>" 工程/tools/pipeline/bake_border_paths.py
    & "<python>" 工程/tools/pipeline/bake_border_paths.py --width 8192
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
OWNERS = ASSETS / "parcel_owners.txt"
OUT = ASSETS / "border_paths.json"
CANVAS_W = 9101.0
CANVAS_H = 8509.0
DEFAULT_WIDTH = 4096


def load_ids() -> np.ndarray:
    arr = np.asarray(Image.open(ASSETS / "parcel_id_8192.png.bin"))
    if arr.ndim == 2:
        return arr.astype(np.uint16)
    return arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256)


def load_owners() -> np.ndarray:
    lut = np.zeros(65536, dtype=np.uint8)
    if not OWNERS.exists():
        return lut
    import csv
    with OWNERS.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                pid = int(r["parcel_id"])
                nat = int(r["nation_index"])
            except (KeyError, ValueError):
                continue
            lut[pid] = max(0, min(255, nat))
    return lut


def trace_rings(mask: np.ndarray) -> list[np.ndarray]:
    """二值掩码 → 正交边界环（顶点是格点，含内环）。"""
    h, w = mask.shape
    # 四邻不同即边界边：用布尔运算找出所有"内-外"相邻的格子边
    up = np.zeros_like(mask); up[1:] = mask[:-1]
    left = np.zeros_like(mask); left[:, 1:] = mask[:, :-1]
    down = np.zeros_like(mask); down[:-1] = mask[1:]
    right = np.zeros_like(mask); right[:, :-1] = mask[:, 1:]
    edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def add(a, b):
        edges.setdefault(a, []).append(b)
        edges.setdefault(b, []).append(a)

    ys, xs = np.nonzero(mask & ~up)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add((x, y), (x + 1, y))
    ys, xs = np.nonzero(mask & ~down)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add((x, y + 1), (x + 1, y + 1))
    ys, xs = np.nonzero(mask & ~left)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add((x, y), (x, y + 1))
    ys, xs = np.nonzero(mask & ~right)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add((x + 1, y), (x + 1, y + 1))

    rings: list[np.ndarray] = []
    while edges:
        start = next(iter(edges))
        ring = [start]
        prev = None
        cur = start
        while True:
            nbrs = edges.get(cur, [])
            if not nbrs:
                break
            nxt = None
            for cand in nbrs:
                if cand != prev:
                    nxt = cand
                    break
            if nxt is None:
                nxt = nbrs[0]
            # 划掉走过的一条
            try:
                edges[cur].remove(nxt)
                edges[nxt].remove(cur)
            except ValueError:
                pass
            if not edges[cur]:
                edges.pop(cur, None)
            if not edges.get(nxt):
                edges.pop(nxt, None)
            ring.append(nxt)
            prev, cur = cur, nxt
            if cur == start:
                break
        if len(ring) >= 5:
            rings.append(np.array(ring, dtype=np.float64))
    return rings


def chaikin(pts: np.ndarray, iters: int = 2) -> np.ndarray:
    closed = np.vstack([pts, pts[:1]])
    for _ in range(iters):
        a = closed[:-1]
        b = closed[1:]
        q = a * 0.75 + b * 0.25
        r = a * 0.25 + b * 0.75
        out = np.empty((len(a) * 2, 2), dtype=np.float64)
        out[0::2] = q
        out[1::2] = r
        closed = np.vstack([out, out[:1]])
    return closed[:-1]


def smooth(pts, win: int = 15, passes: int = 3) -> np.ndarray:
    """沿弧长的滑动平均：把 Chaikin 之后仍残留的 1-2 格小台阶低通掉。"""
    if len(pts) < win * 2:
        return pts
    k = np.ones(win) / win
    for _ in range(passes):
        pad = np.vstack([pts[-(win // 2):], pts, pts[:win // 2]])
        xs = np.convolve(pad[:, 0], k, mode='valid')
        ys = np.convolve(pad[:, 1], k, mode='valid')
        pts = np.column_stack([xs, ys])
    return pts


def simplify(pts: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker（闭合环：先按最远两点拆两段近似）。"""
    if len(pts) <= 4:
        return pts

    def dp(p: np.ndarray) -> list[int]:
        keep = [0, len(p) - 1]
        stack = [(0, len(p) - 1)]
        while stack:
            i, j = stack.pop()
            if j <= i + 1:
                continue
            a, b = p[i], p[j]
            ab = b - a
            n = np.hypot(*ab)
            if n < 1e-9:
                d = np.hypot(*(p[i + 1:j] - a).T)
            else:
                rel = p[i + 1:j] - a
                d = np.abs(ab[0] * rel[:, 1] - ab[1] * rel[:, 0]) / n
            if d.size == 0:
                continue
            k = int(np.argmax(d))
            if d[k] > tol:
                m = i + 1 + k
                keep.append(m)
                stack.append((i, m))
                stack.append((m, j))
        return sorted(set(keep))

    closed = np.vstack([pts, pts[:1]])
    keep = dp(closed)
    return closed[keep][:-1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    ap.add_argument("--tol", type=float, default=0.15, help="简化容差（世界 px）")
    args = ap.parse_args()
    t0 = time.time()

    ids = load_ids()
    lut = load_owners()
    nat_full = lut[ids]
    h, w = nat_full.shape
    ww = args.width
    hh = round(h * ww / w)
    nat = np.asarray(Image.fromarray(nat_full).resize((ww, hh), Image.Resampling.NEAREST))
    scale = CANVAS_W / ww
    print(f"nation map {ww}x{hh}  nations={len(np.unique(nat)) - 1}  {time.time()-t0:.1f}s")

    # 水体掩码（渲染层面）：国界不跟着海岸/湖岸/河走，那些有自己的层
    wet = np.zeros((hh, ww), dtype=bool)
    for name in ("sea_mask_4096.png.bin", "water_id_4096.png.bin"):
        q = ASSETS / name
        if not q.exists():
            continue
        a = np.asarray(Image.open(q))
        if a.shape != (hh, ww):
            a = np.asarray(Image.fromarray(a).resize((ww, hh), Image.Resampling.NEAREST))
        if name.startswith("sea"):
            wet |= a > 127
        else:
            wet |= a >= 1
    wet = wet | np.roll(wet, 1, 0) | np.roll(wet, -1, 0) | np.roll(wet, 1, 1) | np.roll(wet, -1, 1)

    out = {"canvas": [CANVAS_W, CANVAS_H], "width": ww, "nations": []}
    total_pts = 0
    for nid in [int(v) for v in np.unique(nat) if v > 0]:
        mask = nat == nid
        rings = trace_rings(mask)
        keep = []
        for r in rings:
            rw = r * scale
            sm = simplify(smooth(chaikin(rw, 2), 15, 3), args.tol)
            # 水体过滤：按格点采样 wet，连续的非水点成段
            cell = np.clip((sm / scale).astype(int), [0, 0], [ww - 1, hh - 1])
            nw = wet[cell[:, 1], cell[:, 0]]
            run = []
            for i in range(len(sm) + 1):
                if i < len(sm) and not nw[i]:
                    run.append(sm[i])
                else:
                    if len(run) >= 4:
                        keep.append(np.array(run).round(2).tolist())
                    run = []
            if run and len(run) >= 4:
                keep.append(np.array(run).round(2).tolist())
        if keep:
            out["nations"].append({"id": nid, "rings": keep})
            total_pts += sum(len(k) for k in keep)
        print(f"  nation {nid:3d}: rings={len(keep):3d} pts={sum(len(k) for k in keep):6d}")

    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {OUT.name}  {OUT.stat().st_size/1e6:.2f} MB  pts={total_pts}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
