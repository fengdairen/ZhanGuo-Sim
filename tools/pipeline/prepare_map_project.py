#!/usr/bin/env python3
"""把新工程 src/ZhanGuo.Map 里"不进库"的资产备齐（干净 clone 后跑一次即可）。

- 数据快照：data/ → src/ZhanGuo.Map/data/（.txt），复用 sync_game_data.py --dest
- 字体与山地：与旧工程共用同一份 24 MB 字体 / 2.6 MB 山地，不重复入库

用法：
    & "<python>" tools/pipeline/prepare_map_project.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GAME = ROOT / "src/ZhanGuo.Game"
MAP = ROOT / "src/ZhanGuo.Map"

SHARED = [
    "assets/fonts/NotoSerifSC-VF.ttf",
    "assets/fonts/OFL.txt",
    "assets/map/mount.webp.bin",
]


def main() -> int:
    MAP.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, str(ROOT / "tools/pipeline/sync_game_data.py"), "--dest", str(MAP / "data")],
        check=True,
    )

    copied = 0
    for rel in SHARED:
        src = GAME / rel
        dst = MAP / rel
        if not src.exists():
            print(f"MISSING {rel}（旧工程也没有，需手动放置）")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
            copied += 1

    # 烘焙产物必须已存在，否则运行期会在 MapData.Load 里报缺文件
    need = ["parcel_id_8192.png.bin", "parcel_dist_8192.png.bin", "parcel_owners.csv", "nations.txt"]
    missing = [n for n in need if not (MAP / "assets/map" / n).exists()]

    print(f"prepare_map_project: assets copied={copied} data_synced=True baked_missing={missing}")
    if missing:
        print("  先跑 bake_parcel_id.py / bake_parcel_dist.py / derive_parcel_owners.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
