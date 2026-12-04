#!/usr/bin/env python3
"""给地块图去"毛边"：只删"四邻都不全是自己"的 1 px 细像素（河附近），用周围多数号填回。

和之前的"沿河削一层"不同：这里不按河的方向剥，只看一个像素**有没有完整四邻支撑**。
四邻里只要缺一个同号，它就是 1 px 宽的毛边；整块地不会被削（内部像素四邻齐全）。

范围限制在河道 3 px 内，避免动到别的边界。

用法
    & "<python>" 工程\\tools\\pipeline\\despeckle_parcel.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\despeckle_parcel.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import shutil
import time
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


def dilate(mask, r):
    out = mask.copy()
    for _ in range(r):
        nxt = out.copy()
        nxt[1:] |= out[:-1]; nxt[:-1] |= out[1:]
        nxt[:, 1:] |= out[:, :-1]; nxt[:, :-1] |= out[:, 1:]
        out = nxt
    return out


def same4_count(ids):
    up = np.zeros_like(ids); up[1:] = ids[:-1]
    dn = np.zeros_like(ids); dn[:-1] = ids[1:]
    lf = np.zeros_like(ids); lf[:, 1:] = ids[:, :-1]
    rt = np.zeros_like(ids); rt[:, :-1] = ids[:, 1:]
    return (((up == ids) & (ids > 0)).astype(np.uint8)
            + ((dn == ids) & (ids > 0)).astype(np.uint8)
            + ((lf == ids) & (ids > 0)).astype(np.uint8)
            + ((rt == ids) & (ids > 0)).astype(np.uint8))


def majority_fill(ids, mask):
    """用 5x5 窗口里出现最多的号填 mask 里的像素（不含自己）。"""
    H, W = ids.shape
    acc = {}
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            if dx == 0 and dy == 0:
                continue
            sh = np.zeros_like(ids)
            ys = slice(max(0, dy), H - max(0, -dy))
            xs = slice(max(0, dx), W - max(0, -dx))
            ys2 = slice(max(0, -dy), H - max(0, dy))
            xs2 = slice(max(0, -dx), W - max(0, dx))
            sh[ys, xs] = ids[ys2, xs2]
            acc[(dy, dx)] = sh
    ys, xs = np.nonzero(mask)
    out = ids.copy()
    for y, x in zip(ys, xs):
        cnt = {}
        for (dy, dx), sh in acc.items():
            v = int(sh[y, x])
            if v and v != int(ids[y, x]):
                cnt[v] = cnt.get(v, 0) + 1
        if cnt:
            out[y, x] = max(cnt.items(), key=lambda kv: kv[1])[0]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--band", type=int, default=3)
    args = ap.parse_args()

    ids, water = load()
    river = (water >= 1) & (water <= 182)
    near = dilate(river, args.band)
    total = 0
    for rnd in range(args.rounds):
        s4 = same4_count(ids)
        mask = (ids > 0) & (s4 < 4) & near
        n = int(mask.sum())
        print(f"第 {rnd+1} 轮：毛边像素 {n}")
        if n == 0:
            break
        ids = majority_fill(ids, mask)
        total += n
    print(f"共处理 {total} 像素")

    if args.apply and total:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        save(ids)
        print(f"已落盘，备份 parcel_id-{stamp}.png.bin")
    elif total:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
