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
LAKES = REPO / "data/map/vector/lakes_drawn.json"

WIDTH = 8192          # 斜线不需要 16K
STRIPE_WORLD = 14.0   # 线宽（世界像素）——"粗"
GAP_WORLD = 40.0      # 周期（世界像素）——"大间隙"


def load_lakes():
    if not LAKES.exists():
        return []
    out = []
    for item in json.loads(LAKES.read_text(encoding="utf-8")):
        pts = item.get("ring") or item.get("pts") if isinstance(item, dict) else item
        if not pts:
            continue
        if isinstance(pts[0], (int, float)):
            pts = list(zip(pts[0::2], pts[1::2]))
        if len(pts) >= 3:
            out.append(pts)
    return out


def main() -> int:
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = WIDTH
    h = round(canvas[1] * w / canvas[0])
    scale = w / canvas[0]

    claims = [c for c in json.loads(BORDERS.read_text(encoding="utf-8"))["claims"]
              if c.get("ring") and (c.get("terrain") or "plain") == "mountain"]
    print(f"mask {w}x{h}  mountain parcels {len(claims)}")

    area = np.zeros((h, w), dtype=bool)
    for c in claims:
        ring = c["ring"]
        xs = [p[0] * scale for p in ring]
        ys = [p[1] * scale for p in ring]
        x0 = max(0, int(min(xs)) - 1); x1 = min(w, int(max(xs)) + 2)
        y0 = max(0, int(min(ys)) - 1); y1 = min(h, int(max(ys)) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        tile = Image.new("1", (x1 - x0, y1 - y0), 0)
        dr = ImageDraw.Draw(tile)
        dr.polygon([((x - x0), (y - y0)) for x, y in zip(xs, ys)], fill=1)
        for hole in c.get("holes") or []:
            if len(hole) < 3:
                continue
            dr.polygon([(((p[0] * scale) - x0), ((p[1] * scale) - y0)) for p in hole], fill=0)
        area[y0:y1, x0:x1] |= np.asarray(tile, dtype=bool)

    # 湖里不做斜线
    for ring in load_lakes():
        xs = [p[0] * scale for p in ring]
        ys = [p[1] * scale for p in ring]
        x0 = max(0, int(min(xs)) - 1); x1 = min(w, int(max(xs)) + 2)
        y0 = max(0, int(min(ys)) - 1); y1 = min(h, int(max(ys)) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        tile = Image.new("1", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(tile).polygon([((x - x0), (y - y0)) for x, y in zip(xs, ys)], fill=1)
        area[y0:y1, x0:x1] &= ~np.asarray(tile, dtype=bool)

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
