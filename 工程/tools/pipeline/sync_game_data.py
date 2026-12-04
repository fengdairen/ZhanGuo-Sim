#!/usr/bin/env python3
"""Copy runtime data from data/ into the Godot project's res://data/.

The Godot client never reads the editing-time files directly: it consumes a
snapshot under src/ZhanGuo.Game/data/. This keeps res:// self-contained for
export while data/ stays the single source of truth.

Every snapshot file gets a .txt extension, because Godot's import pipeline
treats .csv as translations and .json as JSON resources. The game reads these
files as plain text and parses them itself, so the extension is irrelevant.

Usage:
  python tools/pipeline/sync_game_data.py           # copy + write MANIFEST.txt
  python tools/pipeline/sync_game_data.py --check   # fail if snapshot is stale
  python tools/pipeline/sync_game_data.py --dest src/ZhanGuo.Map/data   # 新工程也用同一份快照
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import shutil
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "data"
DST = ROOT / "工程" / "src" / "ZhanGuo.Game" / "data"
LOG = ROOT / "工程" / "tools" / "_game_sync.log"

FILES = [
    "state.json",
    "excel_reference.json",
    "map/nodes.csv",
    "map/regions.csv",
    "map/groups.csv",
    "map/populations.csv",
    "map/ownership.csv",
    "map/economy.csv",
    "map/nations.json",
    "map/parcel_names.csv",
    # 2026-12-04 去矢量：rivers_w / rivers_src / river_labels / lakes_drawn / coast_drawn /
    # sea_from_coast 全部退役。河湖海岸与海面都由 water_id + 烘焙出的像素纹理驱动。
    # 2026-12-05：地块名字/类别/地形独立成表 parcel_names.csv；borders.json / faces.json
    # （矢量环）已删除，不再同步。
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dest_rel(rel: str) -> str:
    return str(PurePosixPath(rel).with_suffix(".txt"))


def main() -> int:
    args = sys.argv[1:]
    check = "--check" in args
    dst_root = DST
    for i, a in enumerate(args):
        if a.startswith("--dest="):
            dst_root = (ROOT / a.split("=", 1)[1]).resolve()
        elif a == "--dest" and i + 1 < len(args):
            dst_root = (ROOT / args[i + 1]).resolve()
    dst_root.mkdir(parents=True, exist_ok=True)

    expected: set[str] = {dest_rel(rel) for rel in FILES} | {"MANIFEST.txt"}
    records: list[dict] = []
    missing: list[str] = []
    stale: list[str] = []

    for rel in FILES:
        src = SRC / rel
        if not src.exists():
            missing.append(rel)
            continue
        out_rel = dest_rel(rel)
        dst = dst_root / out_rel
        digest = sha256(src)
        records.append(
            {
                "path": out_rel,
                "source": rel.replace("\\", "/"),
                "bytes": src.stat().st_size,
                "sha256": digest,
            }
        )
        if check:
            if not dst.exists() or sha256(dst) != digest:
                stale.append(out_rel)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    if not check:
        # Drop files from older snapshots (including Godot .import sidecars).
        for path in sorted(dst_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(dst_root).as_posix()
            if rel not in expected:
                path.unlink()
        for path in sorted(dst_root.rglob("*.import")):
            path.unlink()

        manifest = {
            "generatedAt": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "sourceRoot": "data/",
            "files": records,
        }
        (dst_root / "MANIFEST.txt").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    lines = [
        "=== Godot data sync ===",
        f"mode: {'check' if check else 'copy'}",
        f"source: {SRC}",
        f"dest:   {dst_root}",
        f"files:  {len(records)}",
        f"missing: {len(missing)}",
        f"stale:   {len(stale)}",
    ]
    if missing:
        lines += ["", "missing:"] + [f"  {x}" for x in missing]
    if stale:
        lines += ["", "stale:"] + [f"  {x}" for x in stale]
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"game data {'check' if check else 'sync'}: files={len(records)} "
          f"missing={len(missing)} stale={len(stale)} log={LOG.relative_to(ROOT)}")
    return 1 if (missing or stale) else 0


if __name__ == "__main__":
    raise SystemExit(main())
