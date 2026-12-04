#!/usr/bin/env python3
"""清理地块毛边：把"只有 1 px 厚、紧贴河道"的地块像素并给背后的邻居。

判据（逐像素）：
    p 属于地块 P 且 P>0、P<1500；
    p 的某一个四邻是河道像素 r；
    从 p 往"远离 r"的方向再走 1 格是 X，X != P（说明 P 在这里只有 1 px 厚）。
    此时把 p 并给 X（X 必须是地块；X 为 0 时改取 p 周围出现最多的地块）。

只跑单轮、每条细条 ≤ --auto-max 像素；不迭代剥离（迭代会啃地块）。

用法
    & "<python>" 工程\\tools\\pipeline\\clean_fringe.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\clean_fringe.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import shutil
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
A = REPO / "工程/src/ZhanGuo.Map/assets/map"
BIN = A / "parcel_id_8192.png.bin"
BAK = REPO / "data/map/_editor/_backup"


def load():
    pa = np.asarray(Image.open(BIN))
    ids = pa[:, :, 0].astype(np.uint16) | (pa[:, :, 1].astype(np.uint16) << 8)
    water = np.asarray(Image.open(A / "water_id_8192.png.bin"))
    return ids, water


def save(ids):
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(BIN, "r+b") as fh:
        fh.seek(0); fh.write(buf.getvalue()); fh.truncate(); fh.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--auto-max", type=int, default=500)
    args = ap.parse_args()

    ids, water = load()
    H, W = ids.shape
    river = (water >= 1) & (water <= 182)

    # 每个方向：p 的某侧是河，p 背后一格是谁
    cand = np.zeros((H, W), bool)
    tgt = np.zeros((H, W), np.uint16)
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        rsl = np.zeros((H, W), bool)
        if dy == 1:
            rsl[:-1] = river[1:]
        elif dy == -1:
            rsl[1:] = river[:-1]
        elif dx == 1:
            rsl[:, :-1] = river[:, 1:]
        else:
            rsl[:, 1:] = river[:, :-1]
        back = np.zeros((H, W), np.uint16)
        if dy == 1:
            back[:-1] = ids[1:]
        elif dy == -1:
            back[1:] = ids[:-1]
        elif dx == 1:
            back[:, :-1] = ids[:, 1:]
        else:
            back[:, 1:] = ids[:, :-1]
        m = rsl & (ids > 0) & (ids < 1500) & (back != ids) & (back < 1500)
        cand |= m
        tgt = np.where(m & (tgt == 0) & (back > 0), back, tgt)

    ys, xs = np.nonzero(cand)
    pts = list(zip(xs.tolist(), ys.tolist()))
    print(f"毛边像素 {len(pts)}")

    # 连通分组（同一地块、8 连通），逐条决定目标
    idx = {p: i for i, p in enumerate(pts)}
    parent = list(range(len(pts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, (x, y) in enumerate(pts):
        pid = ids[y, x]
        for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
            j = idx.get((x+dx, y+dy))
            if j is not None and ids[y+dy, x+dx] == pid:
                union(i, j)

    groups = defaultdict(list)
    for i, p in enumerate(pts):
        groups[find(i)].append(p)

    plan = []
    skipped = 0
    for comp in groups.values():
        if len(comp) > args.auto_max:
            skipped += 1
            continue
        votes = Counter()
        for x, y in comp:
            t = int(tgt[y, x])
            if t:
                votes[t] += 1
        if not votes:
            skipped += 1
            continue
        best, n = votes.most_common(1)[0]
        if n / sum(votes.values()) < 0.6:
            skipped += 1
            continue
        plan.append((comp, best))

    move = sum(len(c) for c, _ in plan)
    print(f"可并 {len(plan)} 条 / {move} 像素；跳过 {skipped} 条")
    if plan:
        sizes = sorted((len(c) for c, _ in plan), reverse=True)[:8]
        print("最大几条：", sizes)

    if args.apply and plan:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        changed = 0
        for comp, best in plan:
            for x, y in comp:
                ids[y, x] = best
                changed += 1
        save(ids)
        print(f"已并 {changed} 像素，备份 parcel_id-{stamp}.png.bin")
    elif plan:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
