#!/usr/bin/env python3
"""自查：地块是否"过河"（同一地块跨在河两岸）。

判据：某个河道像素（water 1–182）的左右邻是同一个地块号，或上下邻是同一个地块号
     → 这个位置有地块跨过了河。

只报告，不改数据。

输出
    控制台摘要
    dist/map-parcels/parcel_river_cross_report.txt
    docs/img/river-parcel-crossings.png（缩略图上标红）
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程/src/ZhanGuo.Map/assets/map"
OUT = REPO / "dist/map-parcels/parcel_river_cross_report.txt"
IMG = REPO / "docs/img/river-parcel-crossings.png"


def main() -> int:
    pa = np.asarray(Image.open(ASSETS / "parcel_id_8192.png.bin"))
    parcels = pa[:, :, 0].astype(np.uint16) | (pa[:, :, 1].astype(np.uint16) << 8)
    water = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"))
    H, W = parcels.shape

    river = (water >= 1) & (water <= 182)
    l = np.roll(parcels, 1, axis=1)
    r = np.roll(parcels, -1, axis=1)
    u = np.roll(parcels, 1, axis=0)
    d = np.roll(parcels, -1, axis=0)
    cross = river & (((l > 0) & (l == r)) | ((u > 0) & (u == d)))

    rid = water[cross].astype(np.int64)
    pid = parcels[cross].astype(np.int64)

    names = {}
    borders = json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))
    for c in borders.get("claims") or []:
        try:
            names[int(str(c.get("id", "")).lstrip("pP"))] = (c.get("name") or "") + (c.get("kind") or "")
        except ValueError:
            pass
    rnames = {}
    with (REPO / "data/map/water/water_meta.csv").open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            rnames[int(row["id"])] = row["name"]

    # 两种形态分开算：
    #   A 河在地块内部（两岸同一块，且附近没有别的块）—— 可能是"野地包住整条河"，未必是错
    #   B 边界在河两侧来回跳（两岸同一块，但 2 px 外有别的块）—— 这才是刺眼的"过河"
    p2l = np.roll(parcels, 2, axis=1)
    p2r = np.roll(parcels, -2, axis=1)
    p2u = np.roll(parcels, 2, axis=0)
    p2d = np.roll(parcels, -2, axis=0)
    horizontal = (l > 0) & (l == r)
    vertical = (u > 0) & (u == d)
    near_other = np.zeros_like(river)
    for arr in (p2l, p2r, p2u, p2d):
        near_other |= (arr > 0) & (arr != parcels)
    cross_h = river & horizontal
    cross_v = river & vertical
    jitter = cross & near_other
    inside_only = cross & ~near_other

    total_river = int(river.sum())
    total_cross = int(cross.sum())
    per_parcel = Counter(pid.tolist())
    per_river = Counter(rid.tolist())

    lines = []
    lines.append("地块过河自查")
    lines.append(f"河道像素 {total_river}，其中跨界点 {total_cross}（{total_cross/max(total_river,1)*100:.1f}%）")
    lines.append(f"涉及地块 {len(per_parcel)} 个，涉及河流 {len(per_river)} 条")
    lines.append("")
    lines.append(f"形态 A｜河在地块内部（两岸同一块、2px 内没有别的块）：{int(inside_only.sum())} px")
    lines.append(f"形态 B｜边界在河两侧来回跳（两岸同一块、2px 内有别的块）：{int(jitter.sum())} px")
    lines.append(f"（横向判定 {int(cross_h.sum())}，纵向判定 {int(cross_v.sum())}）")
    lines.append("")
    lines.append("## 过河最多的地块")
    for p, n in per_parcel.most_common(20):
        lines.append(f"  p{p:04d} {names.get(p,'(无名)'):10s} {n}")
    lines.append("")
    lines.append("## 被跨最多的河")
    for rr, n in per_river.most_common(20):
        lines.append(f"  {rr:3d} {rnames.get(rr,''):10s} {n}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 缩略图：地块灰度 + 跨河点标红
    step = 4
    small = parcels[::step, ::step].astype(np.uint16)
    lum = ((small * 37) % 160 + 70).astype(np.uint8)
    rgb = np.dstack([lum, lum, lum])
    cs = cross[::step, ::step]
    rgb[cs] = [220, 40, 40]
    IMG.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(IMG)

    print(f"river {total_river}  cross {total_cross} ({total_cross/max(total_river,1)*100:.1f}%)")
    print(f"parcels {len(per_parcel)}  rivers {len(per_river)}")
    print(f"-> {OUT}")
    print(f"-> {IMG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
