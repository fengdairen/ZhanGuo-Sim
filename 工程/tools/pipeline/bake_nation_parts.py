#!/usr/bin/env python3
"""烘焙国名锚点：按"同一国家的连通地块"分片，每片一个锚点。

为什么要分片：一个国家可能有飞地（图上断开），整体质心会落到国土外面；
分片后每片各自算锚点，锚点取该片最大地块的质心（必在片内），
于是国名永远落在自己的领土里，飞地也能各写一次国名。

判定连通：两块地共享 ≥2 个顶点即视为相邻（顶点量化到 0.1 世界像素）。

产物：src/ZhanGuo.Map/assets/map/nation_parts.json
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
RINGS = ASSETS / "parcel_rings.json"
OWNERS = ASSETS / "parcel_owners.csv"
NATIONS = ASSETS / "nations.txt"

Q = 10.0  # 顶点量化：0.1 世界像素


def area_of(ring) -> float:
    s = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def centroid(ring):
    a = 0.0
    cx = cy = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        cr = x1 * y2 - x2 * y1
        a += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    if abs(a) < 1e-9:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    a *= 0.5
    return cx / (6 * a), cy / (6 * a)


def inside(x, y, ring) -> bool:
    res = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            res = not res
        j = i
    return res


def main() -> int:
    rings = json.loads(RINGS.read_text(encoding="utf-8"))
    if isinstance(rings, dict):
        rings = rings.get("parcels") or rings.get("items") or []
    by_parcel = {}
    for item in rings:
        pid = int(str(item.get("id") or item.get("parcel_id")).lstrip("pP"))
        ring = item.get("ring") or item.get("pts")
        if not ring:
            continue
        if isinstance(ring[0], (int, float)):
            ring = list(zip(ring[0::2], ring[1::2]))
        by_parcel[pid] = [(float(p[0]), float(p[1])) for p in ring]

    owner = {}
    with OWNERS.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            pid = int(str(r["parcel_id"]).lstrip("pP"))
            n = int(r.get("nation_index") or 0)
            if n > 0:
                owner[pid] = n

    names = {}
    if NATIONS.exists():
        for n in json.loads(NATIONS.read_text(encoding="utf-8")).get("nations", []):
            names[int(n.get("index") or 0)] = n.get("name") or ""

    # 顶点 → 地块集合
    vert = {}
    for pid, ring in by_parcel.items():
        for (x, y) in ring:
            key = (round(x * Q), round(y * Q))
            vert.setdefault(key, []).append(pid)

    parent = {p: p for p in by_parcel}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for pids in vert.values():
        if len(pids) < 2:
            continue
        # 只合并同国、且共享 ≥2 个顶点的地块
        counts = {}
        for p in pids:
            n = owner.get(p, 0)
            if n <= 0:
                continue
            counts.setdefault(n, []).append(p)
        for n, group in counts.items():
            group.sort()
            for i in range(1, len(group)):
                union(group[0], group[i])

    parts = {}
    for pid in by_parcel:
        n = owner.get(pid, 0)
        if n <= 0:
            continue
        root = find(pid)
        parts.setdefault((n, root), []).append(pid)

    out = []
    for (n, _), pids in parts.items():
        rings = [by_parcel[p] for p in pids if p in by_parcel]
        if not rings:
            continue
        areas = [area_of(r) for r in rings]
        total = sum(areas)
        # 整片按面积加权质心：多块拼成的大国才"正"
        cx = sum(a * centroid(r)[0] for a, r in zip(areas, rings)) / max(total, 1e-9)
        cy = sum(a * centroid(r)[1] for a, r in zip(areas, rings)) / max(total, 1e-9)
        if any(inside(cx, cy, r) for r in rings):
            ax, ay = cx, cy
        else:
            # 质心落在凹处/片外：退到该片最大地块的质心，再退到顶点平均
            big = max(range(len(rings)), key=lambda i: areas[i])
            ax, ay = centroid(rings[big])
            if not inside(ax, ay, rings[big]):
                ax = sum(p[0] for p in rings[big]) / len(rings[big])
                ay = sum(p[1] for p in rings[big]) / len(rings[big])
        out.append({
            "nation": n,
            "name": names.get(n, ""),
            "x": round(ax, 1),
            "y": round(ay, 1),
            "area": round(total, 1),
            "parcels": len(pids),
        })

    out.sort(key=lambda d: -d["area"])
    (ASSETS / "nation_parts.json").write_text(
        json.dumps({"parts": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"parts={len(out)} nations={len({d['nation'] for d in out})}")
    for d in out[:6]:
        print(f"  {d['name']} area={d['area']:.0f} parcels={d['parcels']} at {d['x']},{d['y']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
