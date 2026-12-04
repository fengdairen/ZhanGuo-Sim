#!/usr/bin/env python3
"""把河流像素图和地块像素图叠起来，找"本该以河为界、却溢到河对岸"的地块碎条。

判据（逐像素，四邻）：
    1) 该像素属于地块 P，且是"细条"——四邻里同属 P 的 ≤2 个（1 px 宽的条）
    2) 它紧挨着河道像素（1 px 内）
    3) 顺着"从河到它"的方向再往外一格，是另一个地块 W（W≠P，且不是 0/湖）

满足三条的位置就是"河这边是 P 的细条，再往外才是 W"，即 P 溢到了河对岸。

只报告，不改数据。

输出
    dist/map-parcels/river_spill_report.txt
    docs/img/river-spill.png   红=溢出的细条像素
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
A = REPO / "工程/src/ZhanGuo.Map/assets/map"


def main() -> int:
    pa = np.asarray(Image.open(A / "parcel_id_8192.png.bin"))
    ids = pa[:, :, 0].astype(np.uint16) | (pa[:, :, 1].astype(np.uint16) << 8)
    water = np.asarray(Image.open(A / "water_id_8192.png.bin"))
    H, W = ids.shape
    river = (water >= 1) & (water <= 182)

    # 四邻居
    ups = np.zeros_like(ids); ups[1:] = ids[:-1]
    downs = np.zeros_like(ids); downs[:-1] = ids[1:]
    lefts = np.zeros_like(ids); lefts[:, 1:] = ids[:, :-1]
    rights = np.zeros_like(ids); rights[:, :-1] = ids[:, 1:]
    same4 = ((ups == ids) & (ids > 0)).astype(np.uint8) + ((downs == ids) & (ids > 0)) \
          + ((lefts == ids) & (ids > 0)) + ((rights == ids) & (ids > 0))

    thin = (ids > 0) & (same4 <= 2)

    # 河在四邻里？
    river_u = np.zeros_like(river); river_u[1:] = river[:-1]
    river_d = np.zeros_like(river); river_d[:-1] = river[1:]
    river_l = np.zeros_like(river); river_l[:, 1:] = river[:, :-1]
    river_r = np.zeros_like(river); river_r[:, :-1] = river[:, 1:]

    spill = np.zeros_like(river)
    target = np.zeros_like(ids)
    # 四个方向各查一遍：细条像素 p 的一侧是河，另一侧之外是 W
    for river_side, beyond, dx, dy in (
        (river_u, 2, 0, 1),     # 上方是河 → 往下两格是 W
        (river_d, -2, 0, -1),   # 下方是河 → 往上两格是 W
        (river_l, 2, 1, 0),
        (river_r, -2, -1, 0),
    ):
        cand = thin & river_side
        if not cand.any():
            continue
        # 用 shift 取"再往外一格"的地块号
        tgt = np.zeros_like(ids)
        if dy == 1:
            tgt[:-1] = ids[1:]
        elif dy == -1:
            tgt[1:] = ids[:-1]
        elif dx == 1:
            tgt[:, :-1] = ids[:, 1:]
        else:
            tgt[:, 1:] = ids[:, :-1]
        ok = cand & (tgt > 0) & (tgt != ids) & (tgt < 1500)
        target[ok] = tgt[ok]
        spill |= ok

    names = {}
    borders = json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))
    for c in borders.get("claims") or []:
        try:
            names[int(str(c.get("id", "")).lstrip("pP"))] = (c.get("name") or "") + (c.get("kind") or "")
        except ValueError:
            pass

    pid = ids[spill].astype(np.int64)
    tid = target[spill].astype(np.int64)
    per_parcel = Counter(pid.tolist())
    pairs = Counter(zip(pid.tolist(), tid.tolist()))

    lines = []
    lines.append("地块溢出河道（细条）自查")
    lines.append(f"河道像素 {int(river.sum())}，溢出细条像素 {int(spill.sum())}")
    lines.append(f"涉及地块 {len(per_parcel)} 个")
    lines.append("")
    lines.append("## 溢出最多的地块")
    for p, n in per_parcel.most_common(20):
        lines.append(f"  p{p:04d} {names.get(p,'(无名)'):10s} {n}")
    lines.append("")
    lines.append("## 最常见的溢出对（P 的细条压在 W 上）")
    for (p, t), n in pairs.most_common(20):
        lines.append(f"  p{p:04d} {names.get(p,''):8s} → p{t:04d} {names.get(t,''):8s}  {n} px")
    out = REPO / "dist/map-parcels/river_spill_report.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 叠加图：地块灰阶 + 河蓝 + 溢出红
    step = 4
    small = ids[::step, ::step]
    lum = (((small * 37) % 150) + 80).astype(np.uint8)
    rgb = np.dstack([lum, lum, lum])
    rgb[river[::step, ::step]] = [40, 80, 140]
    rgb[spill[::step, ::step]] = [230, 40, 40]
    img = REPO / "docs/img/river-spill.png"
    img.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(img)

    print(f"river {int(river.sum())}  spill {int(spill.sum())}  parcels {len(per_parcel)}")
    print(f"-> {out}")
    print(f"-> {img}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
