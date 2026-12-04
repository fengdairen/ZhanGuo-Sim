#!/usr/bin/env python3
"""烘焙国名锚点（按像素）：同一国家的像素连通块算一片，每片一个锚点。

为什么不再用 claims 的环：
  - 地块的真身是 parcel_id_8192 的像素；新建地块（ring=[] 的像素桩）根本不在环里；
  - "两块共享 ≥2 个顶点"判邻，在 1px 锯齿边上会误判（斜着贴住可能只共享 1 个顶点）。

口径
    邻接 = 4 邻相接、地块号不同的一对；两侧同属一国 → 并查集合并成一片；
    面积 = 片内像素数（换算到 canvas 9101×8509 像素）；
    锚点 = **整片**的像素质心（国家中心；凹形或飞地落片外时，吸附到本片离质心最近的像素）。

产物：src/ZhanGuo.Map/assets/map/nation_parts.json
      {"parts":[{"nation":9,"name":"楚","x":…,"y":…,"area":…,"parcels":158}]}

用法
    & "<python>" 工程\\tools\\pipeline\\bake_nation_parts.py            # 烘焙
    & "<python>" 工程\\tools\\pipeline\\bake_nation_parts.py --dry-run   # 只报告，不写文件
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
A = REPO / "工程/src/ZhanGuo.Map/assets/map"
IDS = A / "parcel_id_8192.png.bin"
OWNERS = A / "parcel_owners.csv"
NATIONS = A / "nations.txt"
OUT = A / "nation_parts.json"
REPORT = REPO / "dist/map-parcels/nation_parts_report.txt"
BAK = REPO / "data/map/_editor/_backup"
N = 1531          # 地块号上限（1..1499 地块 + 1500..1530 湖）


def read_ids() -> np.ndarray:
    a = np.asarray(Image.open(IDS))
    if a.ndim == 3:
        return a[:, :, 0].astype(np.uint16) | (a[:, :, 1].astype(np.uint16) << 8)
    return a.astype(np.uint16)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    t0 = time.time()

    ids = read_ids()
    h, w = ids.shape
    meta = json.loads((A / "parcel_meta.txt").read_text(encoding="utf-8"))
    cw, ch = meta["canvas"]
    sx_scale, sy_scale = cw / w, ch / h

    own: dict[int, int] = {}
    with OWNERS.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            idx = int(r["nation_index"] or 0)
            if idx:
                own[int(r["parcel_id"])] = idx
    nat_name = {n["index"]: n["name"] for n in
                json.loads(NATIONS.read_text(encoding="utf-8"))["nations"]}
    print(f"ids {w}x{h}  有主地块 {len(own)}  {time.time()-t0:.1f}s")

    # ── 面积与像素质心（逐行 bincount，避免 62M×8B 的权重数组）──
    cnt = np.zeros(N, np.int64)
    sumx = np.zeros(N, np.float64)
    sumy = np.zeros(N, np.float64)
    xs = np.arange(w, dtype=np.float64)
    for y in range(h):
        row = ids[y]
        c = np.bincount(row, minlength=N)[:N]
        cnt += c
        sumx += np.bincount(row, weights=xs, minlength=N)[:N]
        sumy += y * c
    print(f"面积/质心 {time.time()-t0:.1f}s")

    # ── 4 邻相接的地块对：只留两侧同属一国的（其余对合并没有意义）──
    lut = np.zeros(N, np.int16)
    for pid, idx in own.items():
        if 0 < pid < N:
            lut[pid] = idx
    pairs: set[tuple[int, int]] = set()
    for a, b in ((ids[:, :-1], ids[:, 1:]), (ids[:-1, :], ids[1:, :])):
        m = (a != b) & (a > 0) & (a < 1500) & (b > 0) & (b < 1500)
        pa, pb = a[m], b[m]
        ka, kb = lut[pa], lut[pb]
        ok = (ka > 0) & (ka == kb)
        lo = np.minimum(pa[ok], pb[ok]).astype(np.int32)
        hi = np.maximum(pa[ok], pb[ok]).astype(np.int32)
        pairs.update(zip(lo.tolist(), hi.tolist()))
    print(f"同国相接的地块对 {len(pairs)}  {time.time()-t0:.1f}s")

    # ── 并查集分片 ──
    parent = {p: p for p in own}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a_, b_ in pairs:
        ra, rb = find(a_), find(b_)
        if ra != rb:
            parent[rb] = ra

    parts: dict[int, list[int]] = {}
    for p in own:
        parts.setdefault(find(p), []).append(p)
    print(f"分片 {len(parts)}  {time.time()-t0:.1f}s")

    # ── 每片：面积 = 像素数；锚点 = **整片**的像素质心（不是最大地块的）──
    out, small = [], 0
    for members in parts.values():
        nation = own[members[0]]
        area_px = sum(int(cnt[p]) for p in members)
        # 国名要落在国家中心：面积加权的像素质心，把整片的地都算进去
        tot = max(area_px, 1)
        cx = sum(float(sumx[p]) for p in members) / tot
        cy = sum(float(sumy[p]) for p in members) / tot
        # 凹形/飞地时质心可能落在片外（甚至别国地上）→ 吸附到本片离质心最近的像素
        ix, iy = int(round(cx)), int(round(cy))
        inside = (0 <= ix < w and 0 <= iy < h and own.get(int(ids[iy, ix])) == nation)
        if not inside:
            lut_p = np.zeros(N, dtype=bool)
            for p in members:
                lut_p[p] = True
            ys_, xs_ = np.nonzero(lut_p[ids])
            if len(xs_):
                k = int(np.argmin((xs_ - cx) ** 2 + (ys_ - cy) ** 2))
                cx, cy = float(xs_[k]), float(ys_[k])
        if area_px < 200:
            small += 1
        out.append({
            "nation": nation,
            "name": nat_name.get(nation, ""),
            "x": round(cx * sx_scale, 1),
            "y": round(cy * sy_scale, 1),
            "area": round(area_px * sx_scale * sy_scale, 1),
            "parcels": len(members),
            "_px": area_px,
        })
    out.sort(key=lambda d: (d["nation"], -d["area"]))

    # ── 跟旧文件对比 ──
    old = json.loads(OUT.read_text(encoding="utf-8")).get("parts") or [] if OUT.exists() else []
    old_by_nat = {p["nation"]: p for p in old}
    moved = []
    for p in out:
        o = old_by_nat.get(p["nation"])
        if o and o.get("parcels") == p["parcels"]:
            d = ((o["x"] - p["x"]) ** 2 + (o["y"] - p["y"]) ** 2) ** 0.5
            moved.append((p["name"], round(d, 1)))
    moved.sort(key=lambda t: -t[1])

    lines = [f"# 国名分片（按像素）  {len(out)} 片", "",
             f"旧（按 claims 的环）：{len(old)} 片", "",
             f"锚点位移（国名最大片、地块数相同才比）：{moved[:10]}", "",
             "| 国 | 片数 | 最大片面积(万 px) | 地块数 |", "|---|---|---|---|"]
    per_nat: dict[str, list] = {}
    for p in out:
        per_nat.setdefault(p["name"], []).append(p)
    for name, ps in sorted(per_nat.items(), key=lambda kv: -max(x["_px"] for x in kv[1])):
        lines.append(f"| {name} | {len(ps)} | {max(x['_px'] for x in ps)/1e4:.0f} | "
                     f"{sum(x['parcels'] for x in ps)} |")
    lines += ["", f"面积 <200 px 的碎片：{small}"]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"按像素 {len(out)} 片（旧 {len(old)} 片）；碎片 {small}；位移最大的：{moved[:5]}")
    print(f"报告 -> {REPORT.relative_to(REPO)}")

    if args.dry_run:
        print("（--dry-run，不写文件）")
        return 0

    for p in out:
        p.pop("_px")
    BAK.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        shutil.copy2(OUT, BAK / f"nation_parts-{time.strftime('%Y%m%d-%H%M%S')}.json")
    OUT.write_text(json.dumps({"parts": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已写 {OUT.relative_to(REPO)}  用时 {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
