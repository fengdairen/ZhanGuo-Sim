#!/usr/bin/env python3
"""把地块名按「双名法」拆回 专名 + 类别。

背景：早年边界编辑器的双名法把名字存成 `name`（专名）+ `kind`（类别：都/邑/地/城/山/部/关/津），
后来某一轮导出把整名写回了 `name`、把 `kind` 清空，双名法就丢了。这个脚本按词尾拆回去：

    剧邑 → name=剧, kind=邑
    临淄都 → name=临淄, kind=都
    平阳 → name=平阳, kind=''（平阳是专名，不是「平+阳」）

只动 `borders.json` 的 claims，不碰像素图。

用法
    & "<python>" 工程\tools\pipeline\split_parcel_names.py           # 只报告
    & "<python>" 工程\tools\pipeline\split_parcel_names.py --apply   # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BORDERS = REPO / "data/map/borders.json"
BAK = REPO / "data/map/_editor/_backup"
KINDS = "都邑地城山部关津"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    doc = json.loads(BORDERS.read_text(encoding="utf-8"))
    claims = doc.get("claims") or []
    changed = []
    for c in claims:
        name = (c.get("name") or "").strip()
        kind = (c.get("kind") or "").strip()
        if kind or len(name) < 2 or name[-1] not in KINDS:
            continue
        changed.append((c.get("id"), name, kind, name[:-1], name[-1]))
        if args.apply:
            c["name"] = name[:-1]
            c["kind"] = name[-1]

    print(f"地块 {len(claims)}，需要拆分 {len(changed)} 条")
    for cid, full, old_kind, stem, k in changed[:20]:
        print(f"  {cid} {full} → {stem} + {k}")
    if len(changed) > 20:
        print(f"  … 其余 {len(changed)-20} 条略")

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
