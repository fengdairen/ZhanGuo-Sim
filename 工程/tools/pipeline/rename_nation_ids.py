#!/usr/bin/env python3
"""把国家/势力的 id 换成拼音（旧的自动 id 像 Nmwggx82f、f001hq7 没法读）。

重名处理：魏 = wei、卫 = wey；两个「巴」按别称：北巴 = beiba、南巴 = nanba。

同时改写 `parcel_owners.csv` 里的 nation / faction 两列，保持引用一致。
所有改动先备份到 `data/map/_editor/_backup/`。

用法
    & "<python>" 工程\\tools\\pipeline\\rename_nation_ids.py           # 只报告
    & "<python>" 工程\\tools\\pipeline\\rename_nation_ids.py --apply   # 落盘
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MAP = REPO / "data/map"
BAK = MAP / "_editor/_backup"

NATION_RENAME = {
    "Nmwggx82f": "ni", "Nmwgh2pyv": "zou", "Nmwghcjnd": "cao", "Nmwghnazm": "xiao",
    "Nmwgittbm": "chen", "Nmwgivw3v": "cai", "Nmwhhspsh": "wey", "Nmwhy671k": "sui",
    "Nmwhyj00u": "zheng", "Nmwhykavk": "jin", "Nmwhykdzo": "zhou", "Nmwhz55s1": "zhongshan",
    "Nmwhzf95r": "yan", "Nmwhzm9ir": "beiba", "Nmwhzme9f": "nanba", "Nmwhzml1j": "shu",
    "Nmwhznkpx": "ju", "Nmwhzyvh2": "yiqu", "Nmwhzz0ca": "wushi", "Nmwi007ow": "dali",
}

FACTION_RENAME = {
    "f001hq7": "tian", "f00249r": "judu", "f003kj1": "bao", "f0041e2": "gaotang",
    "f005sc1": "shanfu", "f006lbs": "pinglu", "f007aqv": "shusun", "f008g7e": "ayi",
    "f009kly": "hejian", "f010jes": "huang", "f011t16": "yueshi", "f012szt": "ling",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    nations = json.loads((MAP / "nations.json").read_text(encoding="utf-8-sig"))
    factions = json.loads((MAP / "factions.json").read_text(encoding="utf-8-sig"))
    owners_path = MAP / "parcel_owners.csv"
    with owners_path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    changed_n = changed_f = changed_o = 0
    for n in nations["nations"]:
        if n["id"] in NATION_RENAME:
            n["id"] = NATION_RENAME[n["id"]]
            changed_n += 1
    for x in factions["factions"]:
        if x["id"] in FACTION_RENAME:
            x["id"] = FACTION_RENAME[x["id"]]
            changed_f += 1
        if x.get("nation") in NATION_RENAME:
            x["nation"] = NATION_RENAME[x["nation"]]

    for r in rows:
        if r.get("nation") in NATION_RENAME:
            r["nation"] = NATION_RENAME[r["nation"]]
            changed_o += 1
        if r.get("faction") in FACTION_RENAME:
            r["faction"] = FACTION_RENAME[r["faction"]]
            changed_o += 1

    ids = [n["id"] for n in nations["nations"]]
    dup = {i for i in ids if ids.count(i) > 1}
    print(f"国家改 {changed_n} 条（共 {len(ids)}），重复 id：{sorted(dup) or '无'}")
    print(f"势力改 {changed_f} 条（共 {len(factions['factions'])}）")
    print(f"归属表改 {changed_o} 格（共 {len(rows)} 行）")

    if args.apply:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for name in ("nations.json", "factions.json", "parcel_owners.csv"):
            shutil.copy2(MAP / name, BAK / f"{name.replace('.', '-')}-{stamp}.bak")
        (MAP / "nations.json").write_text(
            json.dumps(nations, ensure_ascii=False, indent=1), encoding="utf-8")
        (MAP / "factions.json").write_text(
            json.dumps(factions, ensure_ascii=False, indent=1), encoding="utf-8")
        with owners_path.open("w", encoding="utf-8", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=["parcel_id", "nation", "faction"])
            wr.writeheader()
            wr.writerows(rows)
        print(f"已落盘，备份在 {BAK}")
    elif changed_n or changed_f or changed_o:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
