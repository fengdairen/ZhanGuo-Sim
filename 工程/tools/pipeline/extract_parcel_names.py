#!/usr/bin/env python3
"""把地块名字/类别/地形从矢量容器 data/map/borders.json 里拆出来，落成独立表。

背景：地块编辑器写的名字一直存在 borders.json 的 claims[].name / kind / terrain /
settlement 里 —— 而 borders.json 是矢量时代的几何文件。名字不是几何，不该寄生在那里。
本脚本一次性抽出 data/map/parcel_names.csv，之后：
  - 运行期（Godot）读 parcel_names.csv
  - 编辑器（serve_data_workbench.py）读写的也是它
  - borders.json / faces.json / parcel_adjacency / parcel_crossings / river_segments 全删

用法
    & "<python>" 工程/tools/pipeline/extract_parcel_names.py [--check]
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MAP = REPO / "data/map"
BORDERS = MAP / "borders.json"
OUT = MAP / "parcel_names.csv"
FIELDS = ["parcel_id", "name", "kind", "terrain", "settlement", "color", "note"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只对比，不写盘")
    args = ap.parse_args()

    doc = json.loads(BORDERS.read_text(encoding="utf-8"))
    claims = doc.get("claims") or []
    rows = []
    for c in claims:
        pid = str(c.get("id") or "").lstrip("pP")
        if not pid.isdigit():
            continue
        rows.append({
            "parcel_id": int(pid),
            "name": c.get("name") or "",
            "kind": c.get("kind") or "",
            "terrain": c.get("terrain") or "settlement",
            "settlement": c.get("settlement") or "",
            "color": c.get("color") or "",
            "note": c.get("note") or "",
        })
    rows.sort(key=lambda r: r["parcel_id"])
    print(f"claims {len(claims)} → parcel_names {len(rows)} 行，其中有名字 {sum(1 for r in rows if r['name'])}")

    if args.check:
        if not OUT.exists():
            print("parcel_names.csv 还不存在")
            return 0
        old = {int(r["parcel_id"]): r for r in csv.DictReader(OUT.open(encoding="utf-8-sig"))}
        new = {r["parcel_id"]: r for r in rows}
        diff = [k for k in new if k not in old or
                any((old[k].get(f) or "") != (new[k].get(f) or "") for f in FIELDS if f != "parcel_id")]
        gone = [k for k in old if k not in new]
        print(f"与现有 CSV 不同: {len(diff)} 行；CSV 多出: {len(gone)} 行")
        for k in diff[:8]:
            print("  ", k, {f: (old.get(k, {}).get(f), new[k].get(f)) for f in ("name", "kind", "terrain")})
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = REPO / "data/map/_backup_names"
    bak.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        (bak / f"parcel_names-{stamp}.csv").write_bytes(OUT.read_bytes())
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=FIELDS)
        wr.writeheader()
        wr.writerows(rows)
    print(f"→ {OUT.relative_to(REPO)}  {OUT.stat().st_size} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
