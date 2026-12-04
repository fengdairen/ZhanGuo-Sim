#!/usr/bin/env python3
"""按复核清单的建议，把碎块/溢出细条一次性并入目标地块。

读 `data/map/parcel_fragment_review.json` 的 review 列表：
    有 pixels 的用它；没有的（孤块）从 seed 出发按同号连通块收集。
每条都并给它的 suggest。

用法
    & "<python>" 工程\\tools\\pipeline\\apply_fragment_review.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\apply_fragment_review.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
A = REPO / "工程/src/ZhanGuo.Map/assets/map"
BIN = A / "parcel_id_8192.png.bin"
BAK = REPO / "data/map/_editor/_backup"
REVIEW = REPO / "data/map/parcel_fragment_review.json"


def load():
    pa = np.asarray(Image.open(BIN))
    return (pa[:, :, 0].astype(np.uint16) | (pa[:, :, 1].astype(np.uint16) << 8))


def save(ids):
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(BIN, "r+b") as fh:
        fh.seek(0); fh.write(buf.getvalue()); fh.truncate(); fh.flush()


def collect(ids, pid, seed):
    H, W = ids.shape
    q = deque([(seed[0], seed[1])])
    seen = {(seed[0], seed[1])}
    out = []
    while q:
        x, y = q.popleft()
        out.append((x, y))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and ids[ny, nx] == pid:
                seen.add((nx, ny)); q.append((nx, ny))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    doc = json.loads(REVIEW.read_text(encoding="utf-8"))
    items = doc.get("review") or []
    ids = load()
    changed = 0
    applied = 0
    skipped = 0
    sizes = []
    for it in items:
        pid = int(it["parcel"])
        tgt = int(it["suggest"])
        if it.get("pixels"):
            px = [tuple(p) for p in it["pixels"]]
        else:
            px = collect(ids, pid, it["seed"])
            if len(px) != it["size"]:
                skipped += 1
                continue      # 组件已经变了，跳过
        px = [(x, y) for x, y in px if int(ids[y, x]) == pid]
        if not px:
            skipped += 1
            continue
        for x, y in px:
            ids[y, x] = tgt
        changed += len(px)
        applied += 1
        sizes.append(len(px))

    sizes.sort(reverse=True)
    print(f"清单 {len(items)} 条：并 {applied} 条 / {changed} 像素，跳过 {skipped} 条（已被处理过）")
    print(f"单条最大 {sizes[0] if sizes else 0} px；前 10 大 {sizes[:10]}")

    if args.apply and changed:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        save(ids)
        print(f"已落盘，备份 parcel_id-{stamp}.png.bin")
    elif changed:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
