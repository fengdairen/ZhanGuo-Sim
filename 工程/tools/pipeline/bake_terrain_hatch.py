#!/usr/bin/env python3
"""烘焙山地斜线（EU4 风格：粗线、大间隙）→ parcel_terrain_hatch_8192.png.bin（R8 alpha）

只对 claim.terrain == "mountain" 的地块上斜线；湖里不上。
线宽与间隙都用**世界像素**定义，改缩放时观感一致：
    线宽 5 world px、间隙 16 world px（45° 斜线）。

用法：
    & "<python>" tools/pipeline/bake_terrain_hatch.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
BORDERS = REPO / "data/map/borders.json"

WIDTH = 8192          # 斜线不需要 16K
STRIPE_WORLD = 14.0   # 线宽（世界像素）——"粗"
GAP_WORLD = 40.0      # 周期（世界像素）——"大间隙"


def main() -> int:
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = WIDTH
    h = round(canvas[1] * w / canvas[0])
    scale = w / canvas[0]

    # 形状取自像素图（像素即真相）：ring 为空的"像素桩" claim 也能上斜线。
    # 老写法按 claim 的 ring 光栅化，新建地块（ring=[]）永远画不到。
    claims = [c for c in json.loads(BORDERS.read_text(encoding="utf-8"))["claims"]
              if (c.get("terrain") or "plain") == "mountain"]

    id_path = ASSETS / "parcel_id_8192.png.bin"
    arr = np.asarray(Image.open(id_path))
    ids = (arr.astype(np.uint16) if arr.ndim == 2
           else arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256))
    if ids.shape != (h, w):
        ids = np.asarray(Image.fromarray(ids).resize((w, h), Image.Resampling.NEAREST))
    lut = np.zeros(65536, dtype=bool)
    for c in claims:
        try:
            lut[int(str(c["id"]).lstrip("pP"))] = True
        except (ValueError, KeyError):
            continue
    area = lut[ids]                       # 湖(1500+)、海(0) 天然不在里面，不用再挖
    print(f"mask {w}x{h}  mountain parcels {len(claims)}（形状取自像素图）")

    yy, xx = np.mgrid[0:h, 0:w]
    period = GAP_WORLD * scale
    width = STRIPE_WORLD * scale
    diag = (xx + yy) % period
    stripe = diag < width

    out = np.zeros((h, w), dtype=np.uint8)
    out[area & stripe] = 255

    import io
    buf = io.BytesIO()
    Image.fromarray(out, "L").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / "parcel_terrain_hatch_8192.png.bin").write_bytes(raw)
    print(f"terrain_hatch png={len(raw)/1e6:.2f} MB  striped_px={int((out>0).sum())}  "
          f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
