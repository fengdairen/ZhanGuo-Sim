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
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import shutil
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data"
DST = ROOT / "src" / "ZhanGuo.Game" / "data"
LOG = ROOT / "tools" / "_game_sync.log"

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
    "map/faces.json",
    "map/borders.json",
    "map/vector/rivers_w.json",
    "map/vector/rivers_src.json",
    "map/vector/river_labels.json",
    "map/vector/lakes_drawn.json",
    "map/vector/coast_drawn.json",
    "map/vector/sea_from_coast.json",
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
    check = "--check" in sys.argv[1:]
    DST.mkdir(parents=True, exist_ok=True)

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
        dst = DST / out_rel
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
        for path in sorted(DST.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(DST).as_posix()
            if rel not in expected:
                path.unlink()
        for path in sorted(DST.rglob("*.import")):
            path.unlink()

        manifest = {
            "generatedAt": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "sourceRoot": "data/",
            "files": records,
        }
        (DST / "MANIFEST.txt").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    lines = [
        "=== Godot data sync ===",
        f"mode: {'check' if check else 'copy'}",
        f"source: {SRC}",
        f"dest:   {DST}",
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
