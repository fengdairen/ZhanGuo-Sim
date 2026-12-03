#!/usr/bin/env python3
"""把串线自查里的"存疑断点"导出成编辑器可导航的清单。

输入  data/map/water/river_paths.json（trace_river_paths.py 产物）
输出  data/map/water/water_breaks.json

每条：{x, y, kind, river, name, d, via}
    kind = gap       同一条河被抢像素切断（两段端点 ≤9 texel）
    kind = dangling  悬空端点，离最近水体 ≤12 texel
按"gap 优先、越短越优先"排序——编辑器里按回车就是按这个顺序飞。

用法
    & "<python>" tools/pipeline/make_water_breaks.py
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "data/map/water/river_paths.json"
OUT = REPO / "data/map/water/water_breaks.json"


def main() -> int:
    t0 = time.time()
    d = json.loads(SRC.read_text(encoding="utf-8"))
    breaks = []
    for r in d["rivers"]:
        for g in r.get("gaps") or []:
            a, b = g["a"], g["b"]
            breaks.append({
                "x": round((a[0] + b[0]) / 2, 1),
                "y": round((a[1] + b[1]) / 2, 1),
                "kind": "gap",
                "river": r["id"],
                "name": r.get("name") or "",
                "d": g.get("d_texel"),
                "via": g.get("via") or "",
                "a": a, "b": b,
            })
        for e in r.get("ends") or []:
            if e.get("kind") != "none":
                continue
            near = e.get("near") or 99
            if near > 12:
                continue
            breaks.append({
                "x": e["xy"][0], "y": e["xy"][1],
                "kind": "dangling",
                "river": r["id"],
                "name": r.get("name") or "",
                "d": near,
                "via": "",
            })
    # 用户在编辑器里"忽略"过的（右键）不再出现；按 8 世界 px 邻近匹配
    wont = REPO / "data/map/water/water_wontfix.json"
    ign = []
    if wont.exists():
        try:
            ign = json.loads(wont.read_text(encoding="utf-8")).get("items") or []
        except Exception:
            ign = []

    def is_ignored(b):
        for it in ign:
            if abs(it.get("x", -1e9) - b["x"]) < 8 and abs(it.get("y", -1e9) - b["y"]) < 8:
                return True
        return False

    n0 = len(breaks)
    breaks = [b for b in breaks if not is_ignored(b)]
    breaks.sort(key=lambda b: (0 if b["kind"] == "gap" else 1, b["d"] or 99))
    print(f"忽略掉 {n0 - len(breaks)} 处（wontfix）")
    OUT.write_text(json.dumps({"version": 1, "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                               "count": len(breaks), "breaks": breaks},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gaps = sum(1 for b in breaks if b["kind"] == "gap")
    print(f"breaks {len(breaks)}（gap {gaps} / dangling {len(breaks)-gaps}）→ {OUT} {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
