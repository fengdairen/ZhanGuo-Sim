#!/usr/bin/env python3
"""河流总账：把当前所有问题一次性列全（不挤牙膏）。

读 data/map/water/river_paths.json + water_id_8192，输出：
    dist/map-parcels/river_audit.txt     人读的完整清单
    data/map/water/river_audit.json      机器读的结构化清单

清单分 5 段：
    A 断口（同一条河被抢像素切断）
    B 悬空端点（接不到任何水体，按距离排序，全部列）
    C 多段河（注明是"过湖"还是"断口"）
    D 孤立河（两端都不接任何东西）
    E 其他（无名、极短）

用法
    & "<python>" tools/pipeline/audit_rivers.py
"""

from __future__ import annotations

import csv
import json
import math
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT_TXT = REPO / "dist/map-parcels/river_audit.txt"
OUT_JSON = DATA / "water" / "river_audit.json"

LAKE_LO, LAKE_HI, COAST_LO, RIVER_MAX = 183, 213, 214, 182


def main() -> int:
    t0 = time.time()
    arr = np.asarray(Image.open(ASSETS / "water_id_8192.png.bin"), dtype=np.uint16)
    H, W = arr.shape
    inv = 9101.0 / W
    meta = {int(r["id"]): r for r in csv.DictReader((DATA / "water/water_meta.csv").open(encoding="utf-8"))}
    d = json.loads((DATA / "water/river_paths.json").read_text(encoding="utf-8"))

    def nearest(px, py, rid, r=14):
        best = (99.0, 0)
        for yy in range(max(0, py - r), min(H, py + r + 1)):
            for xx in range(max(0, px - r), min(W, px + r + 1)):
                v = int(arr[yy, xx])
                if v and v != rid:
                    dd = math.hypot(xx - px, yy - py)
                    if dd < best[0]:
                        best = (dd, v)
        return best

    gaps, dangling, multi, isolated, misc = [], [], [], [], []
    for r in d["rivers"]:
        rid, name = r["id"], r.get("name") or ""
        chains = r["chains"]
        if len(chains) > 1:
            kinds = sorted({e["kind"] for e in r["ends"]})
            multi.append({"id": rid, "name": name, "chains": len(chains),
                          "lens": [len(c) for c in chains],
                          "gaps": len(r.get("gaps") or []),
                          "cause": "断口" if r.get("gaps") else ("过湖" if "lake" in kinds else "其他")})
        for g in r.get("gaps") or []:
            gaps.append({"river": rid, "name": name, "x": g["a"][0], "y": g["a"][1],
                         "d": g["d_texel"], "via": g.get("via")})
        dang = []
        for e in r["ends"]:
            if e["kind"] != "none":
                continue
            px = int(round(e["xy"][0] / inv))
            py = int(round(e["xy"][1] / inv))
            dist, other = nearest(px, py, rid)
            dang.append({"x": e["xy"][0], "y": e["xy"][1], "d": round(dist, 1),
                         "near": int(other), "near_name": (meta.get(int(other)) or {}).get("name", "")})
        for e in sorted(dang, key=lambda t: t["d"]):
            dangling.append({"river": rid, "name": name, **e})
        # 两端都悬空 = 孤立
        if len(r["ends"]) == 2 and all(x["kind"] == "none" for x in r["ends"]):
            isolated.append({"id": rid, "name": name, "px": r["px"]})
        if not name:
            misc.append({"id": rid, "kind": "无名"})
        if r["px"] < 20:
            misc.append({"id": rid, "name": name, "kind": "过短", "px": r["px"]})

    # 剔除用户已"忽略"的（8 世界 px 内算同一处）
    wont = DATA / "water/water_wontfix.json"
    ign = []
    if wont.exists():
        try:
            ign = json.loads(wont.read_text(encoding="utf-8")).get("items") or []
        except Exception:
            ign = []

    def ignored(x, y):
        return any(abs(it.get("x", -1e9) - x) < 8 and abs(it.get("y", -1e9) - y) < 8 for it in ign)

    n_before = (len(gaps), len(dangling))
    gaps = [g for g in gaps if not ignored(g["x"], g["y"])]
    dangling = [x for x in dangling if not ignored(x["x"], x["y"])]
    gaps.sort(key=lambda g: (g["d"], g["river"]))
    # 断口被忽略掉的河，多段原因改标"已忽略"，别让总账自相矛盾
    for m in multi:
        m["gaps"] = sum(1 for g in gaps if g["river"] == m["id"])
        if m["gaps"] == 0 and m["cause"] == "断口":
            m["cause"] = "断口（已忽略）"
    multi.sort(key=lambda m: (-m["chains"], m["id"]))
    dangling.sort(key=lambda x: (x["d"], x["river"]))

    L = []
    p = L.append
    p("# 河流总账（一次性全列）")
    p(f"\n生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    p(f"河 {len(d['rivers'])} 条 · 段 {sum(len(r['chains']) for r in d['rivers'])} · "
      f"单段 {sum(1 for r in d['rivers'] if len(r['chains']) == 1)} · 多段 {len(multi)}")
    p(f"（已按 wontfix 忽略 {n_before[0]-len(gaps)} 个断口 / {n_before[1]-len(dangling)} 个悬空端点）")
    p(f"断口 {len(gaps)} · 悬空端点 {len(dangling)}（其中 ≤12 texel 的 "
      f"{sum(1 for x in dangling if x['d'] <= 12)} 个）· 孤立河 {len(isolated)}")

    p(f"\n## A 断口（{len(gaps)} 处，同一对断点只算一次）")
    if gaps:
        p("| 河 | 坐标 | 距离 | 隔着 |")
        p("|---|---|---:|---|")
        for g in gaps:
            p(f"| {g['name']} ({g['river']}) | ({g['x']:.0f}, {g['y']:.0f}) | {g['d']} | {g['via']} |")
    else:
        p("（无）")

    p(f"\n## B 悬空端点（{len(dangling)} 个，按离最近水体从近到远）")
    p("| 河 | 坐标 | 离最近水体 | 那是什么 |")
    p("|---|---|---:|---|")
    for x in dangling:
        near = f"{x['near_name'] or x['near']}" if x["near"] else "—"
        p(f"| {x['name']} ({x['river']}) | ({x['x']:.0f}, {x['y']:.0f}) | {x['d']} | {near} |")

    p(f"\n## C 多段河（{len(multi)} 条）")
    p("| 河 | 段数 | 缺口 | 原因 | 各段像素 |")
    p("|---|---:|---:|---|---|")
    for m in multi:
        p(f"| {m['name']} ({m['id']}) | {m['chains']} | {m['gaps']} | {m['cause']} | {m['lens'][:8]} |")

    p(f"\n## D 孤立河（两端都不接任何水体，{len(isolated)} 条）")
    if isolated:
        p("| 河 | 像素 |")
        p("|---|---:|")
        for i in isolated:
            p(f"| {i['name']} ({i['id']}) | {i['px']} |")
    else:
        p("（无）")

    p(f"\n## E 其他（{len(misc)} 条）")
    for m in misc:
        p(f"- {m['kind']}：{m.get('name') or ''} ({m['id']}){(' · ' + str(m['px']) + ' px') if 'px' in m else ''}")
    if not misc:
        p("（无）")

    OUT_TXT.parent.mkdir(parents=True, exist_ok=True)
    OUT_TXT.write_text("\n".join(L) + "\n", encoding="utf-8")
    OUT_JSON.write_text(json.dumps({"gaps": gaps, "dangling": dangling, "multi": multi,
                                    "isolated": isolated, "misc": misc},
                                   ensure_ascii=False), encoding="utf-8")
    print(f"gaps {len(gaps)}  dangling {len(dangling)}  multi {len(multi)}  isolated {len(isolated)}  misc {len(misc)}")
    print(f"→ {OUT_TXT}  {OUT_JSON}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
