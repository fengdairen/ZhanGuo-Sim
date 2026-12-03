#!/usr/bin/env python3
"""Visualize the R16 face-id map as a provinces.bmp-style unique-color bitmap.

Reads  src/ZhanGuo.Game/assets/map/face_id_4096.png.bin  (R16, values = face no. 1..289, 0 = none)
Writes dist/map-review/face_id_visual.png          (full-res 4096x3830 RGBA8)
       dist/map-review/face_id_visual_preview.png  (1600-wide preview)

Colors: golden-angle hue + per-face varied saturation/value, deterministic.
Face 0 (unmodeled / hole) -> paper white.

Usage:
    python tools/pipeline/visualize_face_id.py [--src PATH] [--out-dir PATH]
"""

import argparse
import colorsys
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DEFAULT_SRC = REPO / "工程" / "src/ZhanGuo.Game/assets/map/face_id_4096.png.bin"
DEFAULT_OUT = REPO / "dist/map-review"

GOLDEN = 0.6180339887498949
PAPER = (245, 241, 232)  # #f5f1e8


def face_color(fid: int) -> tuple[int, int, int]:
    """Deterministic distinct color for face id 1..N."""
    h = (fid * GOLDEN) % 1.0
    s = 0.55 + 0.20 * ((fid * 0.38196601125010515) % 1.0)
    v = 0.82 + 0.13 * ((fid * 0.75487766624669276) % 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (round(r * 255), round(g * 255), round(b * 255))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    raw = args.src.read_bytes()
    img = Image.open(io.BytesIO(raw))
    arr = np.asarray(img)
    if arr.ndim == 3:  # RGB8: R = id & 255, G = id >> 8
        ids_img = arr[:, :, 0].astype(np.uint32) + arr[:, :, 1].astype(np.uint32) * 256
        uniq = np.unique(ids_img)
        ids = uniq
        out_arr = ids_img
    else:              # legacy I;16
        out_arr = np.asarray(img, dtype=np.uint32)
        ids = np.unique(out_arr)
    print(f"src={args.src.name} size={img.size[0]}x{img.size[1]} mode={img.mode}")
    print(f"unique ids: {ids.size} (min={ids.min()} max={ids.max()})")

    lut = np.zeros((int(ids.max()) + 1, 3), dtype=np.uint8)
    lut[0] = PAPER
    for fid in range(1, int(ids.max()) + 1):
        lut[fid] = face_color(fid)

    rgb = lut[out_arr]  # (h, w, 3)
    out = Image.fromarray(rgb, "RGB").convert("RGB")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    full = args.out_dir / "face_id_visual.png"
    out.save(full, optimize=True)
    print(f"wrote {full} {out.size[0]}x{out.size[1]} {full.stat().st_size} bytes")

    pw = 1600
    ph = round(out.size[1] * pw / out.size[0])
    prev = out.resize((pw, ph), Image.Resampling.LANCZOS)
    prev_path = args.out_dir / "face_id_visual_preview.png"
    prev.save(prev_path, optimize=True)
    print(f"wrote {prev_path} {pw}x{ph} {prev_path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
