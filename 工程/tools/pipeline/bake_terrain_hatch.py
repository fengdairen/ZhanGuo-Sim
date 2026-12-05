#!/usr/bin/env python3
"""烘焙山地**掩码**（R8，255=山地）→ parcel_terrain_mask_<w>.png.bin

2026-12-05 起斜线不再烘进贴图：这里只输出"哪些像素是山地"，斜线由 HatchShader
按屏幕尺度现算——放大到 2.6× 时条纹不会跟着变成 109 px 的大色带。

只认 parcel_names.csv 里 terrain == "mountain" 的地块；湖/海天然不在里面。
分辨率默认 4096（shader 按 UV 采样，与地块号图无关；地块号本身仍是 8192）。

用法：
    & "<python>" tools/pipeline/bake_terrain_hatch.py
    & "<python>" tools/pipeline/bake_terrain_hatch.py --width 2048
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH,
                    help="输出宽度（默认 4096；2048 更省，但山地/平原交界会糊 1 个 texel）")
    args = ap.parse_args()
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = args.width
    h = round(canvas[1] * w / canvas[0])

    mountain: list[int] = []
    if PARCEL_NAMES.exists():
        import csv as _csv
        with PARCEL_NAMES.open(encoding="utf-8-sig", newline="") as fh:
            for r in _csv.DictReader(fh):
                if (r.get("terrain") or "") != "mountain":
                    continue
                try:
                    mountain.append(int(r["parcel_id"]))
                except (KeyError, ValueError):
                    continue

    arr = np.asarray(Image.open(ASSETS / "parcel_id_8192.png.bin"))
    ids = (arr.astype(np.uint16) if arr.ndim == 2
           else arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256))
    if ids.shape != (h, w):
        ids = np.asarray(Image.fromarray(ids).resize((w, h), Image.Resampling.NEAREST))

    out = np.zeros((h, w), dtype=np.uint8)
    for pid in mountain:
        out[ids == pid] = 255

    import io
    buf = io.BytesIO()
    Image.fromarray(out, "L").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / f"parcel_terrain_mask_{w}.png.bin").write_bytes(raw)
    print(f"terrain_mask_{w} {w}x{h}  mountain parcels {len(mountain)}  "
          f"png={len(raw)/1e6:.3f} MB  px={int((out>0).sum()):,}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
