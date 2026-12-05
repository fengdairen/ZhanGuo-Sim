#!/usr/bin/env python3
"""烘焙山地斜线（EU4 风格：粗线、大间隙）→ parcel_terrain_hatch_<w>.png.bin（R8 alpha）

只对 claim.terrain == "mountain" 的地块上斜线；湖里不上。
线宽与间隙都用**世界像素**定义，改缩放时观感一致：
    线宽 42 world px、间隙 84 world px（45° 斜线）。

分辨率默认 4096：斜线是 42 世界 px 的大图案，半分辨率看不出，显存省 3/4。
（shader 按 UV 采样，分辨率与地块号图无关；地块号本身仍是 8192。）

用法：
    & "<python>" tools/pipeline/bake_terrain_hatch.py
    & "<python>" tools/pipeline/bake_terrain_hatch.py --width 8192
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
PARCEL_NAMES = REPO / "data/map/parcel_names.csv"

DEFAULT_WIDTH = 4096
STRIPE_WORLD = 42.0   # 线宽（世界像素）——2026-12-05：14 → 42（×3）
GAP_WORLD = 84.0      # 周期（世界像素）——40 → 84：条宽 : 间隙 = 1 : 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH,
                    help="输出宽度（默认 4096；8192 是旧口径）")
    args = ap.parse_args()
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = args.width
    h = round(canvas[1] * w / canvas[0])
    scale = w / canvas[0]

    # 形状取自像素图（像素即真相）；地形等第取自 parcel_names.csv（矢量 claims 已删）。
    claims: list[dict] = []
    if PARCEL_NAMES.exists():
        import csv as _csv
        with PARCEL_NAMES.open(encoding="utf-8-sig", newline="") as fh:
            for r in _csv.DictReader(fh):
                if (r.get("terrain") or "") != "mountain":
                    continue
                try:
                    pid = int(r["parcel_id"])
                except (KeyError, ValueError):
                    continue
                claims.append({"id": f"p{pid:04d}"})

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
    (ASSETS / f"parcel_terrain_hatch_{w}.png.bin").write_bytes(raw)
    print(f"terrain_hatch_{w} png={len(raw)/1e6:.2f} MB  striped_px={int((out>0).sum())}  "
          f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
