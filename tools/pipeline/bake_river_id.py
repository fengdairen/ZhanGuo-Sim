#!/usr/bin/env python3
"""烘焙河流栅格（P 社 rivers.bmp 的等价物，但**不进**地块 ID 图）。

输入
    data/map/rivers/river_segments.json   182 段（水系的唯一真相，人工描迹）
    data/map/vector/rivers_w.json         每段的宽度（世界 px），与 segments 同序

输出（src/ZhanGuo.Map/assets/map/）
    river_id_8192.png.bin    R8  8192×7659，**1 texel 中心线**，0=无，1..182=段号+1
    river_mask_8192.png.bin  R8  同上尺寸，河道**带状**掩码（宽度按 rivers_w），255=河
    dist/map-parcels/river_preview.png   预览（河 + 地块线，浅底）

为什么是两张图、且都不进 parcel_id：
    * ID 图是"身份/归属"通道（p#### + 湖 1500 段），禁抗锯齿；河宽 2.4–10 px 进去
      会变成 2–9 texel 的阶梯面积，高倍下从矢量 ribbon 底下露毛边；
    * 但所有烘焙都在位图空间跑，河不进任何位图，下游就"看不见"它——所以给河
      一张**自己的**中心线图 + 一张带状掩码，只服务几何查询（跨河、断界、距离场）。

用法
    & "<python>" tools/pipeline/bake_river_id.py [--size 8192]
"""

from __future__ import annotations

import argparse
import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data/map"
ASSETS = REPO / "src/ZhanGuo.Map/assets/map"
OUT_VISUAL = REPO / "dist/map-parcels"

SEGMENTS = DATA / "rivers/river_segments.json"
WIDTHS = DATA / "vector/rivers_w.json"


def load_rivers():
    """→ [(index, id, name, water, [(x,y), ...], width_world)]，index 从 0 起。"""
    segs = json.loads(SEGMENTS.read_text(encoding="utf-8"))["segments"]
    widths = json.loads(WIDTHS.read_text(encoding="utf-8"))
    # 宽度表与 segments 同序，但用首点校验一次，避免哪天顺序变了还静默错位
    by_first: dict[tuple[int, int], float] = {}
    for arr in widths:
        if len(arr) < 3:
            continue
        by_first[(round(arr[1], 1), round(arr[2], 1))] = float(arr[0])
    out, missing = [], []
    for i, s in enumerate(segs):
        pts = [(float(x), float(y)) for x, y in s["pts"]]
        key = (round(pts[0][0], 1), round(pts[0][1], 1))
        w = by_first.get(key)
        if w is None:
            missing.append(s["id"])
            w = 2.4
        out.append((i, s["id"], s.get("name") or "", int(s.get("water") or 3), pts, w))
    if missing:
        print(f"[warn] {len(missing)} 段没在 rivers_w.json 里找到宽度，按 2.4 处理：{missing[:5]}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=8192)
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    W = args.size
    H = round(canvas[1] * W / canvas[0])
    scale = W / canvas[0]
    rivers = load_rivers()
    print(f"canvas {canvas}  raster {W}x{H}  rivers {len(rivers)}")

    # 1 texel 中心线
    id_img = Image.new("L", (W, H), 0)
    id_dr = ImageDraw.Draw(id_img)
    # 带状掩码
    mask_img = Image.new("L", (W, H), 0)
    mask_dr = ImageDraw.Draw(mask_img)

    center_px = 0
    ribbon_px = 0
    widths_world = []
    for i, sid, name, water, pts, w in rivers:
        seq = [(x * scale, y * scale) for x, y in pts]
        if len(seq) < 2:
            continue
        v = i + 1                       # 0 留给"无河"
        id_dr.line(seq, fill=v, width=1)
        rw = max(1, int(round(w * scale)))
        mask_dr.line(seq, fill=255, width=rw)
        center_px += len(seq)
        ribbon_px += len(seq) * rw
        widths_world.append(w)

    id_arr = np.asarray(id_img, dtype=np.uint8)
    mask_arr = np.asarray(mask_img, dtype=np.uint8)

    buf = io.BytesIO()
    id_img.save(buf, format="PNG", optimize=True)
    raw_id = buf.getvalue()
    (ASSETS / f"river_id_{W}.png.bin").write_bytes(raw_id)

    buf = io.BytesIO()
    mask_img.save(buf, format="PNG", optimize=True)
    raw_mask = buf.getvalue()
    (ASSETS / f"river_mask_{W}.png.bin").write_bytes(raw_mask)

    n_center = int((id_arr > 0).sum())
    n_ribbon = int((mask_arr > 0).sum())
    cover = 100.0 * n_ribbon / (W * H)
    print(f"river_id   {W}x{H} png={len(raw_id)/1e6:.2f} MB  texels={n_center} ({100*n_center/(W*H):.2f}%)")
    print(f"river_mask {W}x{H} png={len(raw_mask)/1e6:.2f} MB  texels={n_ribbon} ({cover:.2f}%)")
    print(f"width world px  min={min(widths_world):.1f} max={max(widths_world):.1f} "
          f"median={sorted(widths_world)[len(widths_world)//2]:.1f}")

    if not args.no_preview:
        OUT_VISUAL.mkdir(parents=True, exist_ok=True)
        pw = 2275
        ph = round(H * pw / W)
        ribbon = np.asarray(mask_img.resize((pw, ph), Image.BILINEAR), dtype=np.float32) / 255.0
        riv = np.asarray(id_img.resize((pw, ph), Image.NEAREST), dtype=np.float32)
        canvas_rgb = np.empty((ph, pw, 3), dtype=np.float32)
        canvas_rgb[:, :] = (0.93, 0.88, 0.78)                      # 纸色
        blue = np.stack([0.16 + 0.10 * (riv % 5) / 5.0,
                         0.42 + 0.08 * (riv % 3) / 3.0,
                         0.62 + 0.10 * (riv % 7) / 7.0], axis=-1)
        a = ribbon[:, :, None] * 0.92
        canvas_rgb = canvas_rgb * (1 - a) + blue * a
        Image.fromarray((np.clip(canvas_rgb, 0, 1) * 255).astype(np.uint8), "RGB").save(
            OUT_VISUAL / "river_preview.png")
        print(f"preview → {OUT_VISUAL / 'river_preview.png'}")

    print(f"done {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
