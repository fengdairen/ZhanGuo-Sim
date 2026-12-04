#!/usr/bin/env python3
"""给地方势力重新分配 lcolor，保证和宗主国国色岔得开、彼此也岔得开。

做法：在 56 个矿物色里挑——先挑离国色最远的，再依次挑离"国色 + 已选"都最远的。
距离用 CIE76（Lab），比 RGB 距离更接近人眼。

只改 factions.json 的 lcolor / color，不动归属表。

用法
    & "<python>" 工程\\tools\\pipeline\\recolor_factions.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\recolor_factions.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MAP = REPO / "data/map"
BAK = MAP / "_editor/_backup"

MINERALS = [
    ("朱砂", "#e12c2c"), ("朱膘", "#f26b38"), ("土红", "#b33a2b"), ("赭石", "#a0522d"),
    ("铁棕", "#6e4a2e"), ("栗色", "#6b3f2a"), ("檀色", "#b98a5e"), ("砖红", "#b04a3a"),
    ("铁锈", "#8c4a2f"), ("胭脂", "#a0294a"), ("洋红", "#c2185b"), ("曙红", "#e64a6b"),
    ("紫铆", "#6b2e5f"), ("紫草", "#7b3f6b"), ("藕荷", "#b79ac0"), ("雪青", "#c8b6d9"),
    ("青金石", "#2b3a8f"), ("群青", "#3b4fa0"), ("钴蓝", "#0047ab"), ("普鲁士蓝", "#003153"),
    ("石青", "#3a6ea5"), ("空青", "#4e8fa8"), ("花青", "#2e5c8a"), ("靛蓝", "#26456e"),
    ("湖蓝", "#2b7a9b"), ("天青", "#7fb2c4"), ("蟹壳青", "#3c4b52"), ("黛", "#3f4a5a"),
    ("墨", "#231f20"), ("焦墨", "#171513"), ("淡墨", "#6e6a67"), ("月白", "#dde7ec"),
    ("石绿", "#4f8a5b"), ("铜绿", "#4e9e7e"), ("孔雀石", "#2e8b57"), ("松绿", "#2f5d50"),
    ("汁绿", "#7fa86a"), ("橄榄绿", "#6b7a3a"), ("苔绿", "#5d6b3a"), ("灰绿", "#8a9a82"),
    ("雌黄", "#e8c547"), ("石黄", "#d9a441"), ("土黄", "#c79a4b"), ("赭黄", "#b07a3f"),
    ("杏黄", "#e8a33d"), ("姜黄", "#d9a43b"), ("秋香", "#c7b37a"), ("檀香", "#b98a4a"),
    ("蛤白", "#f2e8d5"), ("蛤粉", "#f3e9d2"), ("铅白", "#efefe6"), ("锌白", "#fafaf7"),
    ("蛋壳", "#f0e6d2"), ("米色", "#e6d5b8"), ("苍青", "#55707a"), ("青灰", "#6f7f83"),
]


def srgb_to_lab(hex_color: str):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = lin(r), lin(g), lin(b)
    x = r * 0.4124 + g * 0.3576 + b * 0.1805
    y = r * 0.2126 + g * 0.7152 + b * 0.0722
    z = r * 0.0193 + g * 0.1192 + b * 0.9505
    x, y, z = x / 0.95047, y / 1.0, z / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def dist(a: str, b: str) -> float:
    A, B = srgb_to_lab(a), srgb_to_lab(b)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(A, B)))


def pick(nation: str, count: int) -> list[tuple[str, str]]:
    chosen: list[tuple[str, str]] = []
    used: set[str] = set()
    for _ in range(count):
        best = None
        for name, hexv in MINERALS:
            if hexv in used:
                continue
            d = min([dist(hexv, nation)] + [dist(hexv, c[1]) for c in chosen])
            if best is None or d > best[0]:
                best = (d, name, hexv)
        if not best:
            break
        used.add(best[2])
        chosen.append((best[1], best[2]))
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    nations = {n["id"]: n for n in json.loads((MAP / "nations.json").read_text(encoding="utf-8"))["nations"]}
    doc = json.loads((MAP / "factions.json").read_text(encoding="utf-8"))
    factions = doc.get("factions") or []

    by_nation: dict[str, list[dict]] = {}
    for f in factions:
        by_nation.setdefault(f.get("nation", ""), []).append(f)

    plan = []
    for nat, items in by_nation.items():
        ncolor = (nations.get(nat) or {}).get("color", "#888888")
        picked = pick(ncolor, len(items))
        for f, (cname, chex) in zip(items, picked):
            plan.append((nat, f.get("id"), f.get("ltag") or f.get("name"), ncolor, f.get("lcolor"), chex, cname))

    print(f"{'国':6} {'势力':14} {'国色':9} {'旧 lcolor':10} {'新 lcolor':10} 色名")
    for nat, fid, ltag, ncolor, old, new, cname in plan:
        print(f"{nat:6} {str(ltag)[:12]:14} {ncolor:9} {str(old):10} {new:10} {cname}")

    if args.apply:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(MAP / "factions.json", BAK / f"factions-{stamp}.json")
        for nat, fid, ltag, ncolor, old, new, cname in plan:
            for f in factions:
                if f.get("id") == fid:
                    f["lcolor"] = new
                    f["color"] = new
        (MAP / "factions.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n已写入 {len(plan)} 条，备份 factions-{stamp}.json")
    else:
        print("\n（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
