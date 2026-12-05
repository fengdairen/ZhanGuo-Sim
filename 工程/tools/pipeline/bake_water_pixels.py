#!/usr/bin/env python3
"""从像素烘出海面 + 海岸线，取代 sea_from_coast / coast_drawn 两份矢量。

输入
    src/ZhanGuo.Map/assets/map/water_id_8192.png.bin
        214..216 = 海岸（海陆分界线，像素真相）
    data/map/vector/sea_from_coast.json —— **只在缺 sea_mask 时用一次**；文件删了就走
        "沿用上一次烘好的 sea_mask" 这条退路
输出（同目录，默认 4096）
    sea_mask_<w>.png.bin   R8  255 = 海面，0 = 陆地（4096 时是 0..255 的软边）
    coast_dist_<w>.png.bin R8  到海岸线的距离（平方根编码，封顶 16 texel），海陆两侧都有

为什么默认 4096：两张图在 GPU 上各占 63 MB（8192）／16 MB（4096）。
海岸线宽度是 5.5 世界 px，距离场半分辨率看不出；海面是纯色填，更看不出。
距离场解码要用 dist_texel（= canvas_w / 图宽），shader 里已经按纹理宽度算了。

用法
    & "<python>" 工程/tools/pipeline/bake_water_pixels.py
    & "<python>" 工程/tools/pipeline/bake_water_pixels.py --width 8192
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
COAST_LO, COAST_HI = 214, 216
MAX_D = 16.0
SQRT2 = 1.41421356
DEFAULT_WIDTH = 4096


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
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH,
                    help="输出宽度（默认 4096；8192 是旧口径）")
    args = ap.parse_args()
    t0 = time.time()
    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    h, w = arr.shape
    coast = (arr >= COAST_LO) & (arr <= COAST_HI)
    print(f"water {w}x{h}  海岸像素 {int(coast.sum())}")

    meta_path = ASSETS / "parcel_meta.txt"
    canvas = (9101.0, 8509.0)
    if meta_path.exists():
        import json
        try:
            m = json.loads(meta_path.read_text(encoding="utf-8"))
            canvas = (float(m["canvas"][0]), float(m["canvas"][1]))
        except Exception:
            pass

    # ---- 海面：把 sea_from_coast 的多边形一次性栅格化成像素掩码（转换而非依赖） ----
    sea_src = REPO / "data/map/vector/sea_from_coast.json"
    if sea_src.exists():
        import json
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

    # ---- 海岸距离场：只在海岸包围盒里算（8192 口径）----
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

    out_w = args.width
    out_h = round(h * out_w / w)
    if (out_w, out_h) != (w, h):
        # 先解成世界像素，再按目标尺寸重采样，最后用新 texel 尺寸重新编码。
        # 直接缩编码值会把"16 texel 封顶"的尺度弄错（距离会翻倍）。
        texel_src = canvas[0] / w
        d_world = (MAX_D * texel_src) * (full.astype(np.float32) / 255.0) ** 2
        d_world = np.asarray(Image.fromarray(d_world, mode="F").resize((out_w, out_h), Image.BILINEAR))
        texel_dst = canvas[0] / out_w
        max_dst = MAX_D * texel_dst
        enc_dst = np.rint(255.0 * np.sqrt(np.minimum(d_world, max_dst) / max_dst)).astype(np.uint8)

        mask_src = np.where(sea, np.uint8(255), np.uint8(0))
        mask_dst = np.asarray(Image.fromarray(mask_src, mode="L").resize((out_w, out_h), Image.BILINEAR))
        print(f"降采样 {w}x{h} → {out_w}x{out_h}（距离场按世界像素重编码）")
        w, h, full, mask = out_w, out_h, enc_dst, mask_dst
    else:
        mask = np.where(sea, np.uint8(255), np.uint8(0))

    Image.fromarray(mask, mode="L").save(ASSETS / f"sea_mask_{w}.png.bin", format="PNG", optimize=True)
    Image.fromarray(full, mode="L").save(ASSETS / f"coast_dist_{w}.png.bin", format="PNG", optimize=True)

    # 水号图也出一张低分辨率的：shader 只用它判"是不是湖/水"，不读河号。
    # 用 2×2 取最大（湖/海岸优先级高于河号，且不会把 1 px 的河抹掉）。
    wid = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint8)
    hh, ww = wid.shape
    if (out_w, out_h) != (ww, hh):
        ph, pw = hh % 2, ww % 2
        if ph or pw:
            wid = np.pad(wid, ((0, ph), (0, pw)), mode="edge")
        wid4 = wid.reshape(wid.shape[0] // 2, 2, wid.shape[1] // 2, 2).max(axis=(1, 3))
        Image.fromarray(wid4, mode="L").save(ASSETS / f"water_id_{out_w}.png.bin", format="PNG", optimize=True)
        print(f"→ assets/map/water_id_{out_w}.png.bin  {wid4.shape[1]}x{wid4.shape[0]}")
    for n in (f"sea_mask_{w}.png.bin", f"coast_dist_{w}.png.bin"):
        print(f"→ assets/map/{n}  {(ASSETS / n).stat().st_size/1048576:.2f} MB")
    print(f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
