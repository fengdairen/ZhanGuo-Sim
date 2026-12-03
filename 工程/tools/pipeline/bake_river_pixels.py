#!/usr/bin/env python3
"""烘焙"从像素画河"需要的三张辅助图（不改水图本身）。

输入
    src/ZhanGuo.Map/assets/map/water_id_8192.png.bin     1..182 = 河中心线（1 px）
    data/map/water/water_meta.csv                         河号 → 宽度

输出（同目录）
    river_dist_8192.png.bin    R8  到最近河道像素的距离（sqrt 编码，与 parcel_dist 同式）
    river_nearest_8192.png.bin R8  最近的那条河号（0 = 32 texel 内没有河）
    river_width_256.png.bin    R8  256×1 宽度 LUT：值 = round(width_world * 16)

为什么需要"最近河号"：距离场只告诉你"离河多远"，不知道"是哪条河的边"。
渲染时要按各自河宽画带子（2.4–10 世界 px），所以必须把最近河号一起烘出来。

用法
    & "<python>" tools/pipeline/bake_river_pixels.py [--max-d 32]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"

W = 8192
RIVER_MAX = 182


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-d", type=float, default=32.0)
    args = ap.parse_args()
    MAX_D = np.float32(args.max_d)
    t0 = time.time()

    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    H, Wd = arr.shape
    print(f"water {Wd}x{H}")
    river = (arr >= 1) & (arr <= RIVER_MAX)
    ids = np.where(river, arr, 0).astype(np.uint8)
    print(f"river px {int(river.sum())}")

    # ---- 行内：左右各扫一遍，记录 (dx², 源像素 id) ----
    t1 = time.time()
    BIG = np.int32(Wd + 1)
    col = np.arange(Wd, dtype=np.int32)[None, :]

    leftd = np.full((H, Wd), BIG, dtype=np.int32)
    lefti = np.zeros((H, Wd), dtype=np.uint8)
    cur_d = np.full(H, BIG, dtype=np.int32)
    cur_i = np.zeros(H, dtype=np.uint8)
    for x in range(Wd):
        c = ids[:, x]
        hit = c > 0
        cur_d[hit] = 0
        cur_i[hit] = c[hit]
        leftd[:, x] = cur_d * cur_d
        lefti[:, x] = cur_i
        cur_d[~hit] += 1                     # 只对没命中的累加
        cur_d = np.minimum(cur_d, BIG)
    rightd = np.full((H, Wd), BIG, dtype=np.int32)
    righti = np.zeros((H, Wd), dtype=np.uint8)
    cur_d = np.full(H, BIG, dtype=np.int32)
    cur_i = np.zeros(H, dtype=np.uint8)
    for x in range(Wd - 1, -1, -1):
        c = ids[:, x]
        hit = c > 0
        cur_d[hit] = 0
        cur_i[hit] = c[hit]
        rightd[:, x] = cur_d * cur_d
        righti[:, x] = cur_i
        cur_d[~hit] += 1
        cur_d = np.minimum(cur_d, BIG)

    use_left = leftd <= rightd
    rowd = np.where(use_left, leftd, rightd)
    rowi = np.where(use_left, lefti, righti)
    del leftd, rightd, lefti, righti
    print(f"row pass {time.time()-t1:.1f}s")

    # ---- 竖直合成：dy 窗口内取最小，同时带出最近河号 ----
    t2 = time.time()
    h = np.full((H, Wd), np.float32(MAX_D * MAX_D * 4), dtype=np.float32)
    best_i = np.zeros((H, Wd), dtype=np.uint8)
    for dy in range(-32, 33):
        c = np.float32(dy * dy)
        if dy > 0:
            cand = rowd[: H - dy] + c
            sl = h[dy:]
            mom = cand < sl
            sl[mom] = cand[mom]
            best_i[dy:][mom] = rowi[: H - dy][mom]
        elif dy < 0:
            cand = rowd[-dy:] + c
            sl = h[: H + dy]
            mom = cand < sl
            sl[mom] = cand[mom]
            best_i[: H + dy][mom] = rowi[-dy:][mom]
        else:
            cand = rowd.astype(np.float32)
            mom = cand < h
            h[mom] = cand[mom]
            best_i[mom] = rowi[mom]
    print(f"vertical pass {time.time()-t2:.1f}s")

    d = np.sqrt(h, out=h)
    np.minimum(d, MAX_D, out=d)
    enc = np.rint(255.0 * np.sqrt(d / MAX_D)).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(enc, "L").save(buf, format="PNG", optimize=True)
    (ASSETS / "river_dist_8192.png.bin").write_bytes(buf.getvalue())
    print(f"river_dist png={len(buf.getvalue())/1e6:.2f} MB")

    # 只保留 32 texel 内的最近河号
    best_i = np.where(d <= MAX_D, best_i, 0).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(best_i, "L").save(buf, format="PNG", optimize=True)
    (ASSETS / "river_nearest_8192.png.bin").write_bytes(buf.getvalue())
    print(f"river_nearest png={len(buf.getvalue())/1e6:.2f} MB")

    # 宽度 LUT（256×1）
    meta = list(csv.DictReader((DATA / "water/water_meta.csv").open(encoding="utf-8")))
    lut = np.zeros(256, dtype=np.uint8)
    for r in meta:
        if r["kind"] != "river":
            continue
        i = int(r["id"])
        w = float(r["width"] or 0)
        lut[i] = int(max(0, min(255, round(w * 16))))
    buf = io.BytesIO()
    Image.fromarray(lut.reshape(1, 256), "L").save(buf, format="PNG", optimize=True)
    (ASSETS / "river_width_256.png.bin").write_bytes(buf.getvalue())
    (ASSETS / "river_pixels_meta.txt").write_text(json.dumps({
        "canvas": [9101, 8509], "size": [Wd, H],
        "texel_world": round(9101.0 / Wd, 6),
        "max_d_texel": float(MAX_D), "encode": "v = round(255*sqrt(min(d,32)/32))",
        "width_lut": "value = round(width_world * 16)",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"width lut ok  max={int(lut.max())}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
