#!/usr/bin/env python3
"""把「山」从类别挪回专名：kind == "山" 的地块 → name += "山"，kind = ""。

为什么：显示名 = 专名 + 类别（双名法）。山名的「山」本来就是名字的一部分，
挂在类别上会变成「豫西群山山」「太行山」这种重复；山也不该占一个类别位。

规则：名字已经以「山」结尾的（豫西群山）不再补，只清类别。

用法
    & "<python>" 工程\\tools\\pipeline\\fold_shan_kind.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\fold_shan_kind.py --apply    # 落盘（先备份 borders.json）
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--kind", default="山", help="要折回专名的类别（默认「山」）")
    args = ap.parse_args()

    doc = json.loads(BORDERS.read_text(encoding="utf-8"))
    claims = doc.get("claims") or []
    kinds_before = Counter((c.get("kind") or "") for c in claims)

    changes = []
    for c in claims:
        if (c.get("kind") or "") != args.kind:
            continue
        old = c.get("name") or ""
        new = old if old.endswith(args.kind) else old + args.kind
        changes.append((c.get("id"), old, new))
        c["name"] = new
        c["kind"] = ""

    print(f"claims {len(claims)}；kind='{args.kind}' 的 {len(changes)} 条")
    for cid, old, new in changes:
        flag = "" if new != old + args.kind else ""
        print(f"  {cid:<6} {old!r} → {new!r}{'  （本来就以山结尾，只清类别）' if new == old else ''}")

    kinds_after = Counter((c.get("kind") or "") for c in claims)
    print(f"kind 分布：{dict(kinds_before)} → {dict(kinds_after)}")

    if not args.apply:
        print("（只报告；加 --apply 落盘）")
        return 0
    if not changes:
        print("没有要改的")
        return 0

    BAK.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(BORDERS, BAK / f"borders-{stamp}.json")
    BORDERS.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    back = json.loads(BORDERS.read_text(encoding="utf-8"))
    left = sum(1 for c in back.get("claims") or [] if (c.get("kind") or "") == args.kind)
    print(f"已写入 {len(changes)} 条；备份 borders-{stamp}.json；复读 kind='{args.kind}' 剩 {left} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
