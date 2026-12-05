#!/usr/bin/env python3
"""烘焙"从像素画湖"要的距离场（不改水图本身）。

输入
    src/ZhanGuo.Map/assets/map/water_id_8192.png.bin   183..213 = 湖（填满的湖面像素）
输出（同目录）
    lake_dist_8192.png.bin   R8  到"湖岸"的距离（平方根编码，与 parcel_dist 同式）
                                湖内为正、湖外为负，由 shader 用 water_id 判正负

为什么要距离场：湖面是从 water_id 的像素来的（像素是数据库），
但直接按 1 px 画边缘在高倍下是锯齿。用距离场在 shader 里做半像素抗锯齿 +
固定屏幕宽度的描边，就能既"忠于像素"又不难看。

用法
    & "<python>" 工程/tools/pipeline/bake_lake_pixels.py [--max-d 32]
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"

LAKE_LO, LAKE_HI = 183, 213
SQRT2 = 1.41421356


def shift(a: np.ndarray, dy: int, dx: int, fill: float) -> np.ndarray:
    """把 a 平移 (dy,dx)，空出来的边填 fill。"""
    out = np.full_like(a, fill)
    h, w = a.shape
    ys0, ys1 = max(dy, 0), min(h + dy, h)
    xs0, xs1 = max(dx, 0), min(w + dx, w)
    ys0s, ys1s = max(-dy, 0), min(h - dy, h)
    xs0s, xs1s = max(-dx, 0), min(w - dx, w)
    out[ys0:ys1, xs0:xs1] = a[ys0s:ys1s, xs0s:xs1s]
    return out


def chamfer(seed: np.ndarray, steps: int, max_d_clip: float = 34.0) -> np.ndarray:
    """到最近 seed=True 像素的距离（3-4 邻域倒角近似，够用且不依赖 scipy）。"""
    inf = np.float32(1e6)
    d = np.where(seed, np.float32(0), inf).astype(np.float32)
    for _ in range(steps):
        prev = d
        d = np.minimum(d, np.minimum(
            np.minimum(shift(d, 1, 0, inf), shift(d, -1, 0, inf)),
            np.minimum(shift(d, 0, 1, inf), shift(d, 0, -1, inf))) + np.float32(1.0))
        d = np.minimum(d, np.minimum(
            np.minimum(shift(d, 1, 1, inf), shift(d, 1, -1, inf)),
            np.minimum(shift(d, -1, 1, inf), shift(d, -1, -1, inf))) + np.float32(SQRT2))
        d = np.minimum(d, np.float32(max_d_clip))
        if np.array_equal(d, prev):
            break
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-d", type=float, default=32.0)
    ap.add_argument("--width", type=int, default=4096,
                    help="输出宽度（默认 4096；距离按该宽度的 texel 重新编码。8192 是旧口径）")
    args = ap.parse_args()
    t0 = time.time()

    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    h, w = arr.shape
    lake = (arr >= LAKE_LO) & (arr <= LAKE_HI)
    n_px = int(lake.sum())
    ids = sorted(set(np.unique(arr[lake]).tolist()))
    print(f"water {w}x{h}  湖像素 {n_px:,}  号 {len(ids)} 个 ({ids[0]}..{ids[-1]})" if ids else "没找到湖")
    if not n_px:
        return 1

    # 只在湖的包围盒里算，四周留出 max-d 的余量
    ys, xs = np.nonzero(lake)
    pad = int(args.max_d) + 2
    y0, y1 = max(ys.min() - pad, 0), min(ys.max() + pad + 1, h)
    x0, x1 = max(xs.min() - pad, 0), min(xs.max() + pad + 1, w)
    crop = lake[y0:y1, x0:x1]
    print(f"计算区 {x1-x0}x{y1-y0}（全图 {w}x{h} 的 {100*(x1-x0)*(y1-y0)/(w*h):.1f}%）")

    steps = int(args.max_d) + 2
    to_land = chamfer(~crop, steps)           # 湖内：到最近的岸（岸 = 非湖像素）
    to_lake = chamfer(crop, steps)            # 湖外：到最近的湖
    signed = np.where(crop, to_land, -to_lake).astype(np.float32)

    mag = np.minimum(np.abs(signed), np.float32(args.max_d))
    enc = np.rint(255.0 * np.sqrt(mag / np.float32(args.max_d))).astype(np.uint8)

    # 框外必须填"很远"（编码 255），不能留 0 —— 0 在 shader 里就是"贴着湖岸"，
    # 整张图会被判成湖面（2026-12-04 踩过：fit 视图整块变蓝）。
    full = np.full((h, w), 255, dtype=np.uint8)
    full[y0:y1, x0:x1] = enc

    # 2026-12-05：默认输出 4096（显存 1/4）。先解成世界 px，再按新 texel 重编码。
    canvas_w = 9101.0
    ow = args.width
    oh = round(h * ow / w)
    if (ow, oh) != (w, h):
        d_world = (args.max_d * (canvas_w / w)) * (full.astype(np.float32) / 255.0) ** 2
        d_world = np.asarray(Image.fromarray(d_world, mode="F").resize((ow, oh), Image.BILINEAR))
        max_dst = args.max_d * (canvas_w / ow)
        full_out = np.rint(255.0 * np.sqrt(np.minimum(d_world, max_dst) / max_dst)).astype(np.uint8)
        print(f"lake_dist 降采样 {w}x{h} → {ow}x{oh}（世界 px 重编码）")
        w, h, full = ow, oh, full_out
    Image.fromarray(full, mode="L").save(ASSETS / f"lake_dist_{w}.png.bin", format="PNG", optimize=True)

    inside = np.abs(signed[crop])
    print(f"编码: v = round(255*sqrt(min(d,{args.max_d:g})/{args.max_d:g}))  "
          f"湖内 d 中位 {np.median(inside):.1f} / 最大 {inside.max():.1f} texel")

    # 湖名锚点：按像素算质心（矢量 anchors 是 11-29 的，早于像素改动，且已不再作为真相）
    # 画布坐标 = texel * canvas/id_size，与 vector 老数据同一坐标系
    meta = (ASSETS / "../../data/map/parcel_meta.txt")
    canvas = (9101.0, 8509.0)
    try:
        import json
        m = json.loads(Path(meta).read_text(encoding="utf-8"))
        canvas = (float(m["canvas"][0]), float(m["canvas"][1]))
    except Exception:
        pass
    sx, sy = canvas[0] / w, canvas[1] / h

    water_meta = REPO / "data/map/water/water_meta.csv"
    names = {}
    if water_meta.exists():
        import csv
        with water_meta.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    names[int(row["id"])] = (row.get("key") or "", (row.get("name") or "").strip())
                except (KeyError, ValueError):
                    pass

    lines = ["id,name,x,y,area"]
    for lid in ids:
        m = arr == lid
        n = int(m.sum())
        ys2, xs2 = np.nonzero(m)
        key, nm = names.get(int(lid), (f"l{int(lid) - LAKE_LO + 1:03d}", ""))
        if not nm:
            continue
        lines.append(f"{key},{nm},{xs2.mean() * sx:.1f},{ys2.mean() * sy:.1f},{n}")
    (ASSETS / "lake_centroids.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"→ assets/map/lake_centroids.txt  {len(lines) - 1} 个湖（锚点按像素质心）")
    print(f"→ assets/map/lake_dist_8192.png.bin  {(ASSETS / 'lake_dist_8192.png.bin').stat().st_size/1048576:.2f} MB  "
          f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
