#!/usr/bin/env python3
"""把地块地形统一到策划定的四类（山地/湖泊/湿地/居所），居所再分六类。

旧值 →  新值
    plain   → settlement + yicheng（一城广野）
    mountain→ mountain
    hill    → mountain
    forest  → wetland
    marsh   → wetland
    desert  → mountain
已经是新值的原样保留（settlement 子类缺省 yicheng）。

用法
    & "<python>" 工程\tools\pipeline\normalize_parcel_terrain.py           # 只报告
    & "<python>" 工程\tools\pipeline\normalize_parcel_terrain.py --apply   # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BORDERS = REPO / "data/map/borders.json"
BAK = REPO / "data/map/_editor/_backup"

MAP = {
    "plain": ("settlement", "yicheng"),
    "mountain": ("mountain", ""),
    "hill": ("mountain", ""),
    "forest": ("wetland", ""),
    "marsh": ("wetland", ""),
    "desert": ("mountain", ""),
}
KEEP = {"mountain", "lake", "wetland", "settlement"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    doc = json.loads(BORDERS.read_text(encoding="utf-8"))
    claims = doc.get("claims") or []
    before = Counter(c.get("terrain") or "(空)" for c in claims)
    changed = 0
    for c in claims:
        t = (c.get("terrain") or "").strip()
        if t in KEEP:
            if t == "settlement" and not c.get("settlement"):
                c["settlement"] = "yicheng"
                changed += 1
            continue
        nt, ns = MAP.get(t, ("settlement", "yicheng"))
        c["terrain"] = nt
        c["settlement"] = ns
        changed += 1
    after = Counter((c.get("terrain") or "(空)") for c in claims)
    settle = Counter((c.get("settlement") or "-") for c in claims if c.get("terrain") == "settlement")

    print("改前：", dict(before))
    print("改后：", dict(after))
    print("居所子类：", dict(settle))
    print(f"共改 {changed} 条")

    if args.apply and changed:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BORDERS, BAK / f"borders-{stamp}.json")
        BORDERS.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        print(f"已落盘，备份 {BAK / f'borders-{stamp}.json'}")
    elif changed:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
