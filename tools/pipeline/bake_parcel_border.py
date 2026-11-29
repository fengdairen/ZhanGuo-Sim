#!/usr/bin/env python3
"""烘焙边界掩码：parcel_border_mask_8192.png.bin（R8，alpha）

按 P 社那条链路（Imperator: Rome 的官方文章）：
  边界不是在运行时"找像素边"，而是**烘焙期**把几何画成掩码纹理，
  运行时 shader 只采样一张图，颜色/宽度都由这张图决定。

这里的具体做法：
  * 形状来自 borders.json 的矢量环（天然平滑，不跟位图阶梯）；
  * 每条线段中点两侧各采样一次 ID/归属，判断是"国界"还是"地块线"（烘焙期分类，运行时零判断）；
  * 线段中点落在湖/海里就跳过 —— 湖压地块的接缝处不画线；
  * 用 3x 超采样的 tile 画线再降采样，得到抗锯齿的线（不是 1px 硬线）。

用法：
    & "<python>" tools/pipeline/bake_parcel_border.py
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "src/ZhanGuo.Map/assets/map"
BORDERS = REPO / "data/map/borders.json"
OWNERS = REPO / "src/ZhanGuo.Map/assets/map/parcel_owners.csv"  # 含 nation_index
LAKES = REPO / "data/map/vector/lakes_drawn.json"

SS = 3                 # 每边超采样倍数
WIDTH = 16384          # 掩码宽度（ID 图 8192，这里翻倍）
W_INTERNAL_WORLD = 1.2     # 世界像素（地块线）
W_NATIONAL_WORLD = 2.4     # 世界像素（国界）
A_INTERNAL = 150       # 0..255
A_NATIONAL = 240


def decode_ids(raw: bytes) -> np.ndarray:
    arr = np.asarray(Image.open(io.BytesIO(raw)))
    if arr.ndim == 2:
        return arr.astype(np.uint16)
    return arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * 256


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
            out.append(np.asarray(pts, dtype=np.float64))
    return out


def in_poly(x: float, y: float, ring: np.ndarray) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def main() -> int:
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = WIDTH
    h = round(canvas[1] * w / canvas[0])
    scale = w / canvas[0]

    ids = decode_ids((ASSETS / "parcel_id_8192.png.bin").read_bytes())
    id_h, id_w = ids.shape
    id_scale = id_w / canvas[0]
    print(f"mask {w}x{h}  id {id_w}x{id_h}  load {time.time()-t0:.1f}s")

    own = {}
    with OWNERS.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            pid = int(str(r["parcel_id"]).lstrip("pP"))
            own[pid] = int(r.get("nation_index") or 0)
    lut = np.zeros(65536, dtype=np.uint8)
    for pid, n in own.items():
        lut[pid] = n

    lakes = load_lakes()
    claims = [c for c in json.loads(BORDERS.read_text(encoding="utf-8"))["claims"] if c.get("ring")]
    print(f"claims {len(claims)} lakes {len(lakes)}")

    mask_in = np.zeros((h, w), dtype=np.uint8)
    mask_nat = np.zeros((h, w), dtype=np.uint8)
    mask_nat_wide = np.zeros((h, w), dtype=np.uint8)
    px = WIDTH / canvas[0]        # 1 世界像素 = 多少掩码 texel
    w_int = W_INTERNAL_WORLD * px
    w_nat = W_NATIONAL_WORLD * px
    step = scale          # 世界像素 → 掩码 texel

    def owner_at(wx: float, wy: float) -> int:
        tx = int(round(wx * id_scale))
        ty = int(round(wy * id_scale))
        if tx < 0 or ty < 0 or tx >= id_w or ty >= id_h:
            return -1
        pid = int(ids[ty, tx])
        if pid <= 0 or pid >= 1500:      # 0=海，1500+ = 湖
            return 0
        return int(lut[pid])

    def draw_seg(x0, y0, x1, y1, width, alpha, national, wide=False):
        pad = width + 2
        bx0 = max(0, int(min(x0, x1) - pad)); bx1 = min(w, int(max(x0, x1) + pad) + 2)
        by0 = max(0, int(min(y0, y1) - pad)); by1 = min(h, int(max(y0, y1) + pad) + 2)
        if bx0 >= bx1 or by0 >= by1:
            return
        tw, th = (bx1 - bx0) * SS, (by1 - by0) * SS
        tile = Image.new("L", (tw, th), 0)
        dr = ImageDraw.Draw(tile)
        dr.line([((x0 - bx0) * SS, (y0 - by0) * SS), ((x1 - bx0) * SS, (y1 - by0) * SS)],
                fill=alpha, width=max(1, int(round(width * SS))))
        small = np.asarray(tile, dtype=np.uint16).reshape(by1 - by0, SS, bx1 - bx0, SS)
        small = (small.sum(axis=(1, 3)) // (SS * SS)).astype(np.uint8)
        target = mask_nat_wide if wide else (mask_nat if national else mask_in)
        sub = target[by0:by1, bx0:bx1]
        np.maximum(sub, small, out=sub)

    segs = 0
    for c in claims:
        rings = [c.get("ring")] + list(c.get("holes") or [])
        for ring in rings:
            if not ring or len(ring) < 3:
                continue
            n = len(ring)
            for i in range(n):
                ax, ay = ring[i]
                bx, by = ring[(i + 1) % n]
                mx, my = (ax + bx) * 0.5, (ay + by) * 0.5
                # 落在湖里：跳过（湖压地块，接缝不画线）
                if any(in_poly(mx, my, lk) for lk in lakes):
                    continue
                dx, dy = bx - ax, by - ay
                L = (dx * dx + dy * dy) ** 0.5 or 1.0
                nx, ny = -dy / L, dx / L
                probe = 4.0              # 世界像素偏移（两侧各 4px）
                nL = owner_at(mx + nx * probe, my + ny * probe)
                nR = owner_at(mx - nx * probe, my - ny * probe)
                if nL <= 0 or nR <= 0:
                    continue             # 水/海岸/无主：不画
                if nL == nR:
                    draw_seg(ax * scale, ay * scale, bx * scale, by * scale, w_int, A_INTERNAL, False)
                else:
                    draw_seg(ax * scale, ay * scale, bx * scale, by * scale, w_nat, A_NATIONAL, True)
                    # 晕边：比核心宽 3 倍、alpha 低，做出"粗线 + 外晕"的国界观感
                    draw_seg(ax * scale, ay * scale, bx * scale, by * scale, 7.0 * px, 120, True, wide=True)
                segs += 1

    print(f"segments drawn {segs}  {time.time()-t0:.1f}s")
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, 0] = mask_in
    rgba[:, :, 1] = mask_nat
    rgba[:, :, 2] = mask_nat_wide
    rgba[:, :, 3] = 255
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / f"parcel_border_mask_{WIDTH}.png.bin").write_bytes(raw)
    print(f"parcel_border_mask png={len(raw)/1e6:.2f} MB  in={int((mask_in>0).sum())} nat={int((mask_nat>0).sum())}  "
          f"{time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
