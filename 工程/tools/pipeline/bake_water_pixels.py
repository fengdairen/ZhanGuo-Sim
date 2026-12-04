#!/usr/bin/env python3
"""从像素烘出"海面 + 海岸线"，取代 sea_from_coast / coast_drawn 两份矢量。

输入
    src/ZhanGuo.Map/assets/map/water_id_8192.png.bin
        214..216 = 海岸（海陆分界线，像素真相）
    data/map/vector/sea_from_coast.json —— **只在这一步用一次**，把海面形状栅格化成像素掩码
        （海岸像素不是闭合堤坝，洪水填充会漏成 100%，所以用矢量面一次性转换；
         转换完这个文件就删掉，之后运行期只读 sea_mask_8192）

输出（同目录）
    sea_mask_8192.png.bin   R8  255 = 海面，0 = 陆地
    coast_dist_8192.png.bin R8  到海岸线的距离（平方根编码，夹到 16 texel），海陆两侧都有

用法
    & "<python>" 工程/tools/pipeline/bake_water_pixels.py
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
COAST_LO, COAST_HI = 214, 216
MAX_D = 16.0
SQRT2 = 1.41421356


def shift(a, dy, dx, fill):
    out = np.full_like(a, fill)
    h, w = a.shape
    out[max(dy, 0):min(h + dy, h), max(dx, 0):min(w + dx, w)] = \
        a[max(-dy, 0):min(h - dy, h), max(-dx, 0):min(w - dx, w)]
    return out


def chamfer(seed, steps, clip):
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
        d = np.minimum(d, np.float32(clip))
        if np.array_equal(d, prev):
            break
    return d


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    h, w = arr.shape
    coast = (arr >= COAST_LO) & (arr <= COAST_HI)
    print(f"water {w}x{h}  海岸像素 {int(coast.sum())}")

    # ---- 海面：把 sea_from_coast 的多边形一次性栅格化成像素掩码（转换而非依赖） ----
    sea_src = REPO / "data/map/vector/sea_from_coast.json"
    if sea_src.exists():
        import json
        canvas = (9101.0, 8509.0)
        meta_path = ASSETS / "parcel_meta.txt"
        if meta_path.exists():
            try:
                m = json.loads(meta_path.read_text(encoding="utf-8"))
                canvas = (float(m["canvas"][0]), float(m["canvas"][1]))
            except Exception:
                pass
        sx, sy = w / canvas[0], h / canvas[1]
        rings = json.loads(sea_src.read_text(encoding="utf-8"))
        if isinstance(rings, dict):
            rings = rings.get("rings") or rings.get("pts") or []
        im = Image.new("1", (w, h), 0)
        dr = ImageDraw.Draw(im)
        painted = 0
        for ring in rings:
            pts = ring.get("pts") if isinstance(ring, dict) else ring
            if not isinstance(pts, list) or len(pts) < 3:
                continue
            if isinstance(pts[0], (list, tuple)):          # [[x,y], ...]
                xy = [(float(p[0]) * sx, float(p[1]) * sy) for p in pts]
            else:                                          # [x,y,x,y,...]
                xy = [(pts[i] * sx, pts[i + 1] * sy) for i in range(0, len(pts) - 1, 2)]
            if len(xy) >= 3:
                dr.polygon(xy, fill=1)
                painted += 1
        sea = np.asarray(im, dtype=bool)
        print(f"海面（{painted} 个环，由 sea_from_coast 一次性栅格化）{int(sea.sum()):,} px"
              f"（{100*sea.mean():.1f}% 画布）")
    else:
        print("sea_from_coast.json 已不存在：沿用上一次烘好的 sea_mask_8192.png.bin")
        sea = np.asarray(Image.open(ASSETS / "sea_mask_8192.png.bin")) > 127
        print(f"海面（沿用旧掩码）{int(sea.sum()):,} px")

    # ---- 海岸距离场：只在海岸包围盒里算 ----
    ys, xs = np.nonzero(coast)
    pad = int(MAX_D) + 2
    y0, y1 = max(ys.min() - pad, 0), min(ys.max() + pad + 1, h)
    x0, x1 = max(xs.min() - pad, 0), min(xs.max() + pad + 1, w)
    print(f"距离场计算区 {x1-x0}x{y1-y0}")
    d = chamfer(coast[y0:y1, x0:x1], int(MAX_D) + 2, MAX_D + 2.0)
    mag = np.minimum(d, np.float32(MAX_D))
    enc = np.rint(255.0 * np.sqrt(mag / np.float32(MAX_D))).astype(np.uint8)
    # 框外填 255（"很远"）。填 0 会被 shader 当成贴着海岸，整张图描上海岸线。
    full = np.full((h, w), 255, dtype=np.uint8)
    full[y0:y1, x0:x1] = enc

    mask = np.where(sea, np.uint8(255), np.uint8(0))
    Image.fromarray(mask, mode="L").save(ASSETS / "sea_mask_8192.png.bin", format="PNG", optimize=True)
    Image.fromarray(full, mode="L").save(ASSETS / "coast_dist_8192.png.bin", format="PNG", optimize=True)
    for n in ("sea_mask_8192.png.bin", "coast_dist_8192.png.bin"):
        print(f"→ assets/map/{n}  {(ASSETS / n).stat().st_size/1048576:.2f} MB")
    print(f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
