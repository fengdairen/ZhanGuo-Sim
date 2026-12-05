#!/usr/bin/env python3
"""线网络：从像素提"陆界 / 海岸 / 湖岸"折线 + 两侧归属标签 → line_network.json

为什么这么做（2026-12-05）：
- 线上的台阶：线取的是距离场等值线，放大后必然沿像素阶梯走；改成折线 + 平滑。
- 三叉点裂口：每条环各自平滑、在三叉点各自内缩，会留小三角洞；改成全局边网络，
  在度 >= 3 的顶点断开、链端钉死。
- 选中色带：色带也要贴着同一条折线画；每段边带上两侧的 (pid, nat, fac)，
  C# 端按"哪一侧是当前实体"决定带子往哪边铺。

分类（一遍扫描）：
    陆 ↔ 陆            → land（国界 / 地块细线都从这套里按 tag 筛）
    陆 ↔ 海            → coast
    陆 ↔ 湖（water_id 183..213 或 parcel 湖号 1500..1530） → lake

用法
    & "<python>" 工程/tools/pipeline/bake_line_network.py
    & "<python>" 工程/tools/pipeline/bake_line_network.py --width 8192
"""

from __future__ import annotations

import argparse
import csv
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


def load_lut(name: str, col: str) -> np.ndarray:
    lut = np.zeros(65536, dtype=np.uint8)
    path = ASSETS / name
    if not path.exists():
        return lut
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                lut[int(r["parcel_id"])] = max(0, min(255, int(r[col])))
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
        out = [i]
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
                out.append(m)
                stack.append((a, m))
                stack.append((m, b))
        out.append(j)
        return sorted(set(out))

    return pts[dp(pts, 0, len(pts) - 1)]


def build_graph(edges):
    g = {}
    for a, b in edges:
        g.setdefault(a, []).append(b)
        g.setdefault(b, []).append(a)
    return g


def trace_chains(g):
    deg = {v: len(n) for v, n in g.items()}
    used = set()

    def key(a, b):
        return (a, b) if a <= b else (b, a)

    chains = []
    for s in [v for v, d in deg.items() if d != 2]:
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


def side_classes(p0, p1, ids, nat, fac, w, h):
    """链的第一段两侧的 (pid, nat, fac)。

    用**几何法向**定左右，和着色器里的 
 = (-dy, dx) 同一套约定：
    取线段中点、沿法向各偏半格落到哪两格。
    2026-12-05 踩过：老版本按"北/南"硬编码，水平边和着色器法向反的，
    色带就铺到对面去了（河两侧来回跳）。
    """
    x0, y0 = float(p0[0]), float(p0[1])
    x1, y1 = float(p1[0]), float(p1[1])
    dx, dy = x1 - x0, y1 - y0
    L = (dx * dx + dy * dy) ** 0.5 or 1.0
    nx, ny = -dy / L, dx / L
    mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5

    def cls(cx, cy):
        if cx < 0 or cy < 0 or cx >= w or cy >= h:
            return [0, 0, 0]
        return [int(ids[cy, cx]), int(nat[cy, cx]), int(fac[cy, cx])]

    import math
    left = cls(int(math.floor(mx + nx * 0.5)), int(math.floor(my + ny * 0.5)))
    right = cls(int(math.floor(mx - nx * 0.5)), int(math.floor(my - ny * 0.5)))
    return left, right


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    ap.add_argument("--tol", type=float, default=0.12)
    args = ap.parse_args()
    t0 = time.time()

    ids = load_u16("parcel_id_8192.png.bin")
    nat_full = load_lut("parcel_owners.txt", "nation_index")[ids]
    fac_full = load_lut("faction_owners.txt", "faction_index")[ids]
    wid = load_u16("water_id_8192.png.bin")
    sea = np.asarray(Image.open(ASSETS / "sea_mask_8192.png.bin")) > 127

    w = args.width
    h = round(ids.shape[0] * w / ids.shape[1])

    def rs(a):
        return np.asarray(Image.fromarray(a).resize((w, h), Image.Resampling.NEAREST))

    ids, nat, fac, wid = rs(ids), rs(nat_full), rs(fac_full), rs(wid)
    sea = rs(sea.astype(np.uint8)).astype(bool) > 0
    nat_i, fac_i = nat.astype(np.int32), fac.astype(np.int32)

    is_lake = ((wid >= LAKE_LO) & (wid <= LAKE_HI)) | ((ids >= 1500) & (ids <= 1530))
    is_water = (wid >= 1) & ~sea
    klass = np.where(sea, -1, np.where(is_lake, -2, np.where(is_water, -3, ids.astype(np.int32))))

    edges = {"land": [], "coast": [], "lake": [], "river": []}

    def add(kind, v0, v1):
        edges[kind].append((v0, v1))

    # 竖直边
    l, r = klass[:, :-1], klass[:, 1:]
    land_l, land_r = l >= 0, r >= 0
    diff = l != r
    ys, xs = np.nonzero(diff & land_l & land_r)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add("land", (x + 1, y), (x + 1, y + 1))
    ys, xs = np.nonzero(diff & (land_l ^ land_r))
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(l[y, x]), int(r[y, x])
        if a == -1 or b == -1:
            add("coast", (x + 1, y), (x + 1, y + 1))
        elif a == -2 or b == -2:
            add("lake", (x + 1, y), (x + 1, y + 1))
        else:
            # 河道像素本身带地块号（36/42 这种）；两侧地块号不同才是以河为界
            pa, pb = int(ids[y, x]), int(ids[y, x + 1])
            if pa > 0 and pb > 0 and pa != pb:
                add("river", (x + 1, y), (x + 1, y + 1))
    # 水平边
    l, r = klass[:-1, :], klass[1:, :]
    land_l, land_r = l >= 0, r >= 0
    diff = l != r
    ys, xs = np.nonzero(diff & land_l & land_r)
    for y, x in zip(ys.tolist(), xs.tolist()):
        add("land", (x, y + 1), (x + 1, y + 1))
    ys, xs = np.nonzero(diff & (land_l ^ land_r))
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(l[y, x]), int(r[y, x])
        if a == -1 or b == -1:
            add("coast", (x, y + 1), (x + 1, y + 1))
        elif a == -2 or b == -2:
            add("lake", (x, y + 1), (x + 1, y + 1))
        else:
            pa, pb = int(ids[y, x]), int(ids[y + 1, x])
            if pa > 0 and pb > 0 and pa != pb:
                add("river", (x, y + 1), (x + 1, y + 1))

    # 校验：两侧地块号都 > 0 且不同的相邻边，必须全部落进某一类；
    # 落不进 = 色带/线会在那一侧断掉（2026-12-05 以河为界那次就是这样）。
    added = set()
    for k in ("land", "coast", "lake", "river"):
        for a, b in edges[k]:
            added.add((a, b) if a <= b else (b, a))
    touch = (klass >= 0)
    pv = (ids[:, :-1] > 0) & (ids[:, 1:] > 0) & (ids[:, :-1] != ids[:, 1:]) & (touch[:, :-1] | touch[:, 1:])
    ph = (ids[:-1, :] > 0) & (ids[1:, :] > 0) & (ids[:-1, :] != ids[1:, :]) & (touch[:-1, :] | touch[1:, :])
    uncovered = 0
    ys, xs = np.nonzero(pv)
    for y, x in zip(ys.tolist(), xs.tolist()):
        e = ((x + 1, y), (x + 1, y + 1))
        if (e if e[0] <= e[1] else (e[1], e[0])) not in added:
            uncovered += 1
    ys, xs = np.nonzero(ph)
    for y, x in zip(ys.tolist(), xs.tolist()):
        e = ((x, y + 1), (x + 1, y + 1))
        if (e if e[0] <= e[1] else (e[1], e[0])) not in added:
            uncovered += 1
    print("edges: " + "  ".join(f"{k}={len(v)}" for k, v in edges.items()))
    print(f"boundary gate: uncovered={uncovered}  {time.time()-t0:.1f}s")
    if uncovered > 0:
        print("!! 有边界边没归进任何一类，色带/线会在那里断掉")

    scale = CANVAS_W / w
    out = {"canvas": [CANVAS_W, CANVAS_H], "width": w, "sets": {}}
    for name, es in edges.items():
        if not es:
            continue
        g = build_graph(es)
        chains = trace_chains(g)
        items = []
        pts_total = 0
        for c in chains:
            if len(c) < 2:
                continue
            la, lb = side_classes(c[0], c[1], ids, nat_i, fac_i, w, h)
            sm = simplify(smooth_open(c * scale, 2, 15, 3), args.tol)
            if len(sm) < 2:
                continue
            items.append({"p": sm.round(2).tolist(), "a": la, "b": lb})
            pts_total += len(sm)
        junctions = sorted({tuple(p) for p, nbrs in g.items() if len(nbrs) >= 3})
        out["sets"][name] = {
            "chains": items,
            "junctions": [[round(x * scale, 2), round(y * scale, 2)] for x, y in junctions],
        }
        print(f"  {name:6s} chains={len(items):5d} pts={pts_total:7d} junctions={len(junctions):5d}")

    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {OUT.name}  {OUT.stat().st_size/1e6:.2f} MB  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
