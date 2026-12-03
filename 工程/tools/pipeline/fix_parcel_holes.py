#!/usr/bin/env python3
"""补地块图里的"微洞"。

背景：`parcel_id_8192` 早期是从矢量环光栅化来的，相邻地块的环各取各的整，8192 网格上
偶尔会漏掉 1 个像素，形成一个被同一地块四面围住的 0。放大看就是一个小白点。

判据（只补完全被包住的，绝不碰水岸/边界）：
    零像素的 8 邻域全是非零，且它所在的零连通块大小 ≤ --max-size。

补法：取周围出现最多的地块号。

用法
    & "<python>" 工程\tools\pipeline\fix_parcel_holes.py            # 只报告
    & "<python>" 工程\tools\pipeline\fix_parcel_holes.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import shutil
import time
from collections import Counter, deque
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
BIN = ASSETS / "parcel_id_8192.png.bin"
WATER = ASSETS / "water_id_8192.png.bin"
BAK = REPO / "data/map/_editor/_backup"

NB8 = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]


def load() -> np.ndarray:
    a = np.asarray(Image.open(BIN))
    return (a[:, :, 0].astype(np.uint16) | (a[:, :, 1].astype(np.uint16) << 8))


def save(ids: np.ndarray) -> None:
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(BIN, "r+b") as fh:
        fh.seek(0)
        fh.write(buf.getvalue())
        fh.truncate()
        fh.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--max-size", type=int, default=8,
                    help="只补不超过这么多像素的小坑（默认 8）")
    ap.add_argument("--any-neighbours", action="store_true",
                    help="周围可以是多个地块；默认要求周围全是一个号（真正被包住）")
    args = ap.parse_args()

    t0 = time.time()
    ids = load()
    H, W = ids.shape
    water = np.asarray(Image.open(WATER)) if WATER.exists() else None
    if water is not None and water.shape != ids.shape:
        water = None
    zero = ids == 0
    print(f"图 {W}x{H}，零像素 {int(zero.sum())}")

    # 零连通块（8 邻接），只收小的
    seen = np.zeros_like(zero, dtype=bool)
    holes: list[list[tuple[int, int]]] = []
    ys, xs = np.nonzero(zero)
    for i in range(len(xs)):
        x0, y0 = int(xs[i]), int(ys[i])
        if seen[y0, x0]:
            continue
        q = deque([(x0, y0)])
        seen[y0, x0] = True
        comp = []
        big = False
        while q:
            cx, cy = q.popleft()
            comp.append((cx, cy))
            if len(comp) > args.max_size:
                big = True
                break
            for dx, dy in NB8:
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < W and 0 <= ny < H and zero[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((nx, ny))
        if not big:
            holes.append(comp)

    print(f"候选微洞 {len(holes)} 块，共 {sum(len(h) for h in holes)} 像素")

    filled = 0
    for comp in holes:
        cnt = Counter()
        for cx, cy in comp:
            for dx, dy in NB8:
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < W and 0 <= ny < H and ids[ny, nx]:
                    cnt[int(ids[ny, nx])] += 1
        if not cnt:
            continue
        if not args.any_neighbours and len(cnt) != 1:
            continue
        # 压在河/湖上的零像素是水系占位，不是洞
        if water is not None and any(int(water[cy, cx]) > 0 for cx, cy in comp):
            continue
        pid = cnt.most_common(1)[0][0]
        for cx, cy in comp:
            ids[cy, cx] = pid
            filled += 1
    print(f"补 {filled} 像素")

    if args.apply and filled:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        save(ids)
        print(f"已落盘，备份 {BAK / f'parcel_id-{stamp}.png.bin'}")
    elif filled:
        print("（只报告；加 --apply 落盘）")

    print(f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
