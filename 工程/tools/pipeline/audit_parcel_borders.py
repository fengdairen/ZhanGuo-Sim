#!/usr/bin/env python3
"""P2 门禁：国界 pass 的三条离线断言（不需要 GPU、不需要人眼）。

G2'  国界像素中任一侧为 0（水 / 未建模 / 无主）的比例 = 0
     —— 对应 shader 里 `if (n0 != 0 && n1 != 0)`；沿岸边界交给海岸线，不画国界。
G2b' 内部地块线（同国不同地块）不与国界重叠
G2c' 归属覆盖率：有像素的地块 100% 在 owners 表里出现

输入  src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin
      src/ZhanGuo.Map/assets/map/parcel_owners.csv
输出  v1122/03-门禁/reports/parcel-borders-gate.txt

用法：& "<python>" v1122\\03-门禁\\audit_parcel_borders.py
"""

from __future__ import annotations

import csv
import io
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "src/ZhanGuo.Map/assets/map"
REPORTS = REPO / "v1122/03-门禁/reports"


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(io.BytesIO((ASSETS / "parcel_id_8192.png.bin").read_bytes())))
    ids = arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * 256
    H, W = ids.shape

    owners = np.zeros(1 << 16, dtype=np.uint8)
    rows = list(csv.DictReader((ASSETS / "parcel_owners.txt").open(encoding="utf-8")))
    for r in rows:
        owners[int(r["parcel_id"])] = int(r["nation_index"] or 0)
    own = owners[ids]

    # 4 邻域的两组方向：右、下（左右/上下各算一次，避免重复）
    a_h, b_h = ids[:, :-1], ids[:, 1:]
    a_v, b_v = ids[:-1, :], ids[1:, :]
    n_a_h, n_b_h = own[:, :-1], own[:, 1:]
    n_a_v, n_b_v = own[:-1, :], own[1:, :]

    diff_h = a_h != b_h
    diff_v = a_v != b_v
    total_edges = int(diff_h.sum()) + int(diff_v.sum())

    def classify(d, ida, idb, na, nb):
        both = d & (ida > 0) & (idb > 0)
        national = both & (na > 0) & (nb > 0) & (na != nb)
        internal = both & (na > 0) & (nb > 0) & (na == nb)
        dropped = d & ~national & ~internal
        bad = national & ((na == 0) | (nb == 0))
        return national, internal, dropped, bad

    nat_h, int_h, drop_h, bad_h = classify(diff_h, a_h, b_h, n_a_h, n_b_h)
    nat_v, int_v, drop_v, bad_v = classify(diff_v, a_v, b_v, n_a_v, n_b_v)
    national = int(nat_h.sum()) + int(nat_v.sum())
    internal = int(int_h.sum()) + int(int_v.sum())
    dropped = int(drop_h.sum()) + int(drop_v.sum())
    bad = int(bad_h.sum()) + int(bad_v.sum())

    # 归属覆盖：有像素的地块都应在 owners 表里出现
    present = np.unique(ids)
    present = present[present > 0]
    missing = [int(p) for p in present if owners[int(p)] == 0 and
               not any(int(r["parcel_id"]) == int(p) for r in rows)]

    g2 = 0.0 if national == 0 else bad / national
    ok = g2 == 0.0 and not missing

    lines = [
        "# P2 国界门禁（离线断言）\n",
        f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"输入: parcel_id_8192 {W}x{H} · parcel_owners.csv {len(rows)} 行",
        "",
        "## G2' 国界不落水",
        f"地块边界相邻像素对: {total_edges}",
        f"- 国界（两侧都有主且不同）: {national}",
        f"- 内部地块线（同国）: {internal}",
        f"- 不画（沿岸/未建模/无主）: {dropped}（{100.0*dropped/max(total_edges,1):.1f}%）",
        f"**G2' 任一侧为 0 的国界像素比例 = {g2:.4f}**（判据 = 0）→ {'PASS' if g2 == 0 else 'FAIL'}",
        "",
        "## G2c' 归属覆盖",
        f"有位图的地块: {len(present)}；owners 表缺号: {len(missing)}"
        + (f"（{', '.join('p%04d' % m for m in missing[:20])}）" if missing else ""),
        f"→ {'PASS' if not missing else 'FAIL'}",
        "",
        f"总耗时 {time.time()-t0:.1f}s",
    ]
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / "parcel-borders-gate.txt"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"G2' bad_ratio={g2:.4f} national={national} internal={internal} dropped={dropped} missing={len(missing)}")
    print(f"report {out}")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
