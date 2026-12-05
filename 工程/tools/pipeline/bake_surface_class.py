#!/usr/bin/env python3
"""烘焙地表类别图（R8）→ parcel_surface_<w>.png.bin

0 = 平原 / 1 = 山地 / 2 = 湖 / 3 = 海

给 FillShader 的"纸面细节"用：近看时纸不是纯色，山地/平原各自有一层细微的颗粒，
湖海不叠（水面有自己的层）。2048 够用——它只是给颗粒选强度的分类，不是形状。

来源（全是像素真相）：parcel_id_8192 + parcel_names.csv 的 terrain + water_id_8192 + sea_mask_8192

用法：
    & "<python>" 工程/tools/pipeline/bake_surface_class.py
    & "<python>" 工程/tools/pipeline/bake_surface_class.py --width 4096
"""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
NAMES = REPO / "data/map/parcel_names.csv"
DEFAULT_WIDTH = 2048


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    args = ap.parse_args()
    t0 = time.time()
    w = args.width

    arr = np.asarray(Image.open(ASSETS / "parcel_id_8192.png.bin"))
    ids = (arr.astype(np.uint16) if arr.ndim == 2
           else arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256))
    h, w0 = ids.shape
    H = round(h * w / w0)

    mountain = set()
    if NAMES.exists():
        with NAMES.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if (r.get("terrain") or "") == "mountain":
                    try:
                        mountain.add(int(r["parcel_id"]))
                    except (KeyError, ValueError):
                        pass

    cls = np.zeros((h, w0), dtype=np.uint8)
    if mountain:
        lut = np.zeros(65536, dtype=bool)
        for pid in mountain:
            lut[pid] = True
        cls[lut[ids]] = 1

    wid = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint8)
    cls[(wid >= 183) & (wid <= 213)] = 2

    sea_path = ASSETS / "sea_mask_8192.png.bin"
    if sea_path.exists():
        sea = np.asarray(Image.open(sea_path), dtype=np.uint8) > 127
        cls[sea] = 3

    if (H, w) != (h, w0):
        cls = np.asarray(Image.fromarray(cls, mode="L").resize((w, H), Image.Resampling.NEAREST))

    counts = {int(k): int(v) for k, v in zip(*np.unique(cls, return_counts=True))}
    Image.fromarray(cls, mode="L").save(ASSETS / f"parcel_surface_{w}.png.bin", format="PNG", optimize=True)
    print(f"surface_{w} {w}x{H}  classes={counts}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
