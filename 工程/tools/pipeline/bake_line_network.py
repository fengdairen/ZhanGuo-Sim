#!/usr/bin/env python3
"""线网络：从像素提"国界 / 地块细线 / 海岸 / 湖岸"折线，三叉点当端点固定 → line_network.json

为什么重做（2026-12-05 下午）：
- 每条国界环各自平滑，三叉点处三条弧各自往里缩，中间会留一个小三角洞；
- 现在改成**全局边网络**：把所有边界边按顶点连成链，遇到度 != 2 的顶点（三叉点）就断开，
  链的两端固定在三叉点上。这样同一个三叉点被所有相邻链共用，不会裂开。

分类（同一遍扫描，边只算一次）：
    海 ↔ 陆      → coast
    湖 ↔ 陆      → lake
    陆 ↔ 陆，国不同 → national
    陆 ↔ 陆，国同、地块不同 → internal

平滑：Chaikin 2 次（开链，端点固定）→ 沿弧长滑动平均（端点固定）→ 简化。
渲染：C# 端把每条链铺成三角带，shader 按屏幕 px 沿法向扩宽；三叉点再补一个小圆盘。

用法
    & "<python>" 工程/tools/pipeline/bake_line_network.py
    & "<python>" 工程/tools/pipeline/bake_line_network.py --width 8192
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
OUT = ASSETS / "line_network.json"
CANVAS_W, CANVAS_H = 9101.0, 8509.0
LAKE_LO, LAKE_HI = 183, 213
DEFAULT_WIDTH = 4096


def load_u16(name: str) -> np.ndarray:
    arr = np.asarray(Image.open(ASSETS / name))
    if arr.ndim == 2:
        return arr.astype(np.uint16)
    return arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256)


def load_owners() -> np.ndarray:
    lut = np.zeros(65536, dtype=np.uint8)
    path = ASSETS / "parcel_owners.txt"
    if not path.exists():
        return lut
    import csv
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                lut[int(r["parcel_id"])] = max(0, min(255, int(r["nation_index"])))
            except (KeyError, ValueError):
                continue
    return lut


def smooth_open(pts: np.ndarray, chaikin_iters: int = 2, win: int = 15, passes: int = 3) -> np.ndarray:
    """开链平滑：端点固定（三叉点必须钉死）。"""
    p = pts.astype(np.float64)
    for _ in range(chaikin_iters):
        if len(p) < 3:
            return p
        a, b = p[:-1], p[1:]
        q = np.empty((len(a) * 2, 2))
        q[0::2] = a * 0.75 + b * 0.25
        q[1::2] = a * 0.25 + b * 0.75
        p = np.vstack([p[:1], q, p[-1:]])

    if len(p) < win + 2:
        return p
    k = np.ones(win) / win
    head, tail = p[0].copy(), p[-1].copy()
    for _ in range(passes):
        pad = np.vstack([np.repeat(p[:1], win // 2, axis=0), p, np.repeat(p[-1:], win // 2, axis=0)])
        xs = np.convolve(pad[:, 0], k, mode="valid")
        ys = np.convolve(pad[:, 1], k, mode="valid")
        p = np.column_stack([xs, ys])
        p[0], p[-1] = head, tail
    return p


def simplify(pts: np.ndarray, tol: float) -> np.ndarray:
    if len(pts) <= 3:
        return pts

    def dp(p, i, j):
        pts_out = [i]
        stack = [(i, j)]
        while stack:
            a, b = stack.pop()
            if b <= a + 1:
                continue
            seg = p[a + 1:b] - p[a]
            ab = p[b] - p[a]
            n = np.hypot(ab[0], ab[1])
            if n < 1e-9:
                d = np.hypot(seg[:, 0], seg[:, 1])
            else:
                d = np.abs(ab[0] * seg[:, 1] - ab[1] * seg[:, 0]) / n
            if d.size == 0:
                continue
            k = int(np.argmax(d))
            if d[k] > tol:
                m = a + 1 + k
                pts_out.append(m)
                stack.append((a, m))
                stack.append((m, b))
        pts_out.append(j)
        return sorted(set(pts_out))

    idx = dp(pts, 0, len(pts) - 1)
    return pts[idx]


def build_graph(edges: list[tuple[tuple[int, int], tuple[int, int]]]) -> dict:
    g: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for a, b in edges:
        g.setdefault(a, []).append(b)
        g.setdefault(b, []).append(a)
    return g


def trace_chains(g: dict) -> list[np.ndarray]:
    """按顶点走链：从三叉点出发，走到下一个三叉点；剩下的闭合成环。"""
    deg = {v: len(n) for v, n in g.items()}
    used: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    def key(a, b):
        return (a, b) if a <= b else (b, a)

    chains: list[list[tuple[int, int]]] = []
    starts = [v for v, d in deg.items() if d != 2]
    for s in starts:
        for first in list(g[s]):
            if key(s, first) in used:
                continue
            chain = [s, first]
            used.add(key(s, first))
            prev, cur = s, first
            while deg.get(cur, 0) == 2 and cur != s:
                nxt = None
                for cand in g[cur]:
                    if cand != prev and key(cur, cand) not in used:
                        nxt = cand
                        break
                if nxt is None:
                    break
                used.add(key(cur, nxt))
                chain.append(nxt)
                prev, cur = cur, nxt
                if cur == s:
                    break
            chains.append(chain)
    # 剩余的环（没有三叉点的闭合边界）
    for s, nbrs in g.items():
        for first in nbrs:
            if key(s, first) in used:
                continue
            chain = [s, first]
            used.add(key(s, first))
            prev, cur = s, first
            while True:
                nxt = None
                for cand in g[cur]:
                    if cand != prev and key(cur, cand) not in used:
                        nxt = cand
                        break
                if nxt is None:
                    break
                used.add(key(cur, nxt))
                chain.append(nxt)
                prev, cur = cur, nxt
                if cur == s:
                    break
            chains.append(chain)
    return [np.array(c, dtype=np.float64) for c in chains]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    ap.add_argument("--tol", type=float, default=0.12)
    args = ap.parse_args()
    t0 = time.time()

    ids = load_u16("parcel_id_8192.png.bin")
    lut = load_owners()
    nat_full = lut[ids]
    wid = load_u16("water_id_8192.png.bin")
    sea = np.asarray(Image.open(ASSETS / "sea_mask_8192.png.bin")) > 127

    w = args.width
    h = round(ids.shape[0] * w / ids.shape[1])
    def rs(a, mode=Image.Resampling.NEAREST):
        return np.asarray(Image.fromarray(a).resize((w, h), mode))

    ids = rs(ids)
    nat = rs(nat_full)
    wid = rs(wid)
    sea = rs(sea.astype(np.uint8)).astype(bool) > 0

    # 地块图里的湖号 1500..1530 和 water_id 的湖是两套形状，两边都要算湖
    is_lake = ((wid >= LAKE_LO) & (wid <= LAKE_HI)) | ((ids >= 1500) & (ids <= 1530))
    is_water = (wid >= 1) & ~sea
    land = ~sea & ~is_water

    # 每种边界一套边集
    sets: dict[str, list[tuple[tuple[int, int], tuple[int, int]]]] = {
        "national": [], "internal": [], "coast": [], "lake": [],
    }

    # 直接向量化：先给每格一个"类"，再比较
    klass = np.where(sea, -1, np.where(is_lake, -2, np.where(is_water, -3, ids.astype(np.int32))))
    nat_i = nat.astype(np.int32)

    # 竖直边：左右两格
    l, r = klass[:, :-1], klass[:, 1:]
    diff = l != r
    land_l, land_r = l >= 0, r >= 0
    ys, xs = np.nonzero(diff & ~(land_l & land_r))
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(l[y, x]), int(r[y, x])
        if a >= 0 and b == -1 or b >= 0 and a == -1:
            sets["coast"].append(((x + 1, y), (x + 1, y + 1)))
        elif a >= 0 and b == -2 or b >= 0 and a == -2:
            sets["lake"].append(((x + 1, y), (x + 1, y + 1)))
    ys, xs = np.nonzero(diff & land_l & land_r)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if nat_i[y, x] != nat_i[y, x + 1]:
            sets["national"].append(((x + 1, y), (x + 1, y + 1)))
        else:
            sets["internal"].append(((x + 1, y), (x + 1, y + 1)))

    # 水平边：上下两格
    l, r = klass[:-1, :], klass[1:, :]
    diff = l != r
    land_l, land_r = l >= 0, r >= 0
    ys, xs = np.nonzero(diff & ~(land_l & land_r))
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(l[y, x]), int(r[y, x])
        if a >= 0 and b == -1 or b >= 0 and a == -1:
            sets["coast"].append(((x, y + 1), (x + 1, y + 1)))
        elif a >= 0 and b == -2 or b >= 0 and a == -2:
            sets["lake"].append(((x, y + 1), (x + 1, y + 1)))
    ys, xs = np.nonzero(diff & land_l & land_r)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if nat_i[y, x] != nat_i[y + 1, x]:
            sets["national"].append(((x, y + 1), (x + 1, y + 1)))
        else:
            sets["internal"].append(((x, y + 1), (x + 1, y + 1)))

    print(f"edges: " + "  ".join(f"{k}={len(v)}" for k, v in sets.items()) + f"  {time.time()-t0:.1f}s")

    scale = CANVAS_W / w
    out: dict = {"canvas": [CANVAS_W, CANVAS_H], "width": w, "sets": {}}
    for name, edges in sets.items():
        if not edges:
            continue
        g = build_graph(edges)
        chains = trace_chains(g)
        pts_total = 0
        rings = []
        for c in chains:
            if len(c) < 2:
                continue
            world = c * scale
            sm = simplify(smooth_open(world, 2, 15, 3), args.tol)
            if len(sm) < 2:
                continue
            rings.append(sm.round(2).tolist())
            pts_total += len(sm)
        junctions = sorted({tuple(p) for p, nbrs in g.items() if len(nbrs) >= 3})
        jp = [[round(x * scale, 2), round(y * scale, 2)] for x, y in junctions]
        out["sets"][name] = {"chains": rings, "junctions": jp}
        print(f"  {name:9s} chains={len(rings):5d} pts={pts_total:7d} junctions={len(jp):5d}")

    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {OUT.name}  {OUT.stat().st_size/1e6:.2f} MB  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
