#!/usr/bin/env python3
"""清理地块的"碎块"：同一地块被河/他块切出去的小连通块，并进它接触最多的邻居。

为什么会有：地块是从旧矢量环烘到 8192 的，河是后来才成为权威层；切开之后，
原来的整体就被切剩几个像素，渲染时看着像"破碎的迷你像素块"。

处理规则
    小于 --auto-max 像素（默认 100）的碎块 → 直接并入接触边界最多的邻居；
    更大的碎块 → 不自动改，写进 data/map/parcel_fragment_review.json 备查；
    要批量并，可用 apply_fragment_review.py。
    湖泊（1500+）和 0（海/无主）不参与。

用法
    & "<python>" 工程\\tools\\pipeline\\fix_parcel_fragments.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\fix_parcel_fragments.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
A = REPO / "工程/src/ZhanGuo.Map/assets/map"
BIN = A / "parcel_id_8192.png.bin"
BAK = REPO / "data/map/_editor/_backup"
REVIEW = REPO / "data/map/parcel_fragment_review.json"

NB4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def load_ids() -> np.ndarray:
    a = np.asarray(Image.open(BIN))
    return (a[:, :, 0].astype(np.uint16) | (a[:, :, 1].astype(np.uint16) << 8))


def save_ids(ids: np.ndarray) -> None:
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(BIN, "r+b") as fh:
        fh.seek(0)
        fh.write(buf.getvalue())
        fh.truncate()
        fh.flush()


def components(ids: np.ndarray):
    """RLE + 并查集：返回 (id, size, seed) 列表。"""
    H, W = ids.shape

    class DSU:
        def __init__(self, n):
            self.p = list(range(n))

        def find(self, x):
            while self.p[x] != x:
                self.p[x] = self.p[self.p[x]]
                x = self.p[x]
            return x

        def union(self, a, b):
            ra, rb = self.find(a), self.find(b)
            if ra != rb:
                self.p[rb] = ra

    runs = []
    row_runs = []
    for y in range(H):
        row = ids[y]
        change = np.flatnonzero(np.diff(row)) + 1
        starts = np.concatenate(([0], change))
        ends = np.concatenate((change, [W]))
        idxs = []
        for s, e in zip(starts, ends):
            v = int(row[s])
            if v == 0:
                continue
            idxs.append(len(runs))
            runs.append((y, int(s), int(e), v))
        row_runs.append(idxs)

    dsu = DSU(len(runs))
    for y in range(1, H):
        prev, cur = row_runs[y - 1], row_runs[y]
        i = j = 0
        while i < len(prev) and j < len(cur):
            py, ps, pe, pv = runs[prev[i]]
            cy, cs, ce, cv = runs[cur[j]]
            if pv == cv and ps < ce and cs < pe:
                dsu.union(prev[i], cur[j])
            if pe <= ce:
                i += 1
            else:
                j += 1

    comp = defaultdict(lambda: {"size": 0, "id": 0, "seed": None})
    for k, (y, s, e, v) in enumerate(runs):
        c = comp[dsu.find(k)]
        c["id"] = v
        c["size"] += e - s
        if c["seed"] is None:
            c["seed"] = (s, y)
    return list(comp.values())


def collect(ids: np.ndarray, pid: int, seed, bbox_pad: int = 2):
    """从 seed 出发，收集同一 pid 的连通块像素（4 连通）。"""
    H, W = ids.shape
    sx, sy = seed
    seen = {(sx, sy)}
    q = deque([(sx, sy)])
    px = []
    while q:
        x, y = q.popleft()
        px.append((x, y))
        for dx, dy in NB4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and ids[ny, nx] == pid:
                seen.add((nx, ny))
                q.append((nx, ny))
    return px


def neighbours(ids: np.ndarray, px):
    H, W = ids.shape
    cnt = Counter()
    for x, y in px:
        for dx, dy in NB4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H:
                v = int(ids[ny, nx])
                if v != 0:
                    cnt[v] += 1
    return cnt


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--auto-max", type=int, default=100)
    args = ap.parse_args()

    ids = load_ids()
    comps = components(ids)
    by_parcel = defaultdict(list)
    for c in comps:
        if c["id"] >= 1500:
            continue
        by_parcel[int(c["id"])].append(c)

    names = {}
    borders = json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))
    for c in borders.get("claims") or []:
        try:
            names[int(str(c.get("id", "")).lstrip("pP"))] = (c.get("name") or "") + (c.get("kind") or "")
        except ValueError:
            pass

    auto, review = [], []
    for pid, items in by_parcel.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda c: -c["size"])
        for c in items[1:]:
            px = collect(ids, pid, c["seed"])
            nb = neighbours(ids, px)
            nb.pop(pid, None)
            # 湖泊（1500+）不能当地块吸收目标
            for lake in [k for k in nb if k >= 1500]:
                nb.pop(lake, None)
            if not nb:
                continue
            total = sum(nb.values())
            best, best_n = nb.most_common(1)[0]
            share = best_n / total
            item = {
                "parcel": pid,
                "name": names.get(pid, ""),
                "size": len(px),
                "seed": list(c["seed"]),
                "neighbours": [{"id": k, "name": names.get(k, ""), "share": round(v / total, 3)}
                               for k, v in nb.most_common(6)],
                "suggest": best,
                "suggest_name": names.get(best, ""),
                "share": round(share, 3),
            }
            if len(px) <= args.auto_max and share >= 0.5:
                auto.append(item)
            else:
                review.append(item)

    print(f"碎块：自动可并 {len(auto)}，待人工 {len(review)}，合计 {len(auto)+len(review)}")
    print("自动里最小的 10 个：", [(a['parcel'], a['size'], a['suggest']) for a in sorted(auto, key=lambda x: x['size'])[:10]])
    if review:
        print("待人工最大的 5 个：", [(r['parcel'], r['size'], r['share']) for r in sorted(review, key=lambda x: -x['size'])[:5]])

    REVIEW.parent.mkdir(parents=True, exist_ok=True)
    REVIEW.write_text(json.dumps({"review": review, "auto_count": len(auto)}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"待人工清单 -> {REVIEW}")

    if args.apply and auto:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        changed = 0
        for it in auto:
            pid = it["parcel"]
            px = collect(ids, pid, tuple(it["seed"]))
            if len(px) != it["size"]:
                continue          # 组件已经变了，别冒险并
            for x, y in px:
                ids[y, x] = it["suggest"]
                changed += 1
        save_ids(ids)
        print(f"已并入 {len(auto)} 块 / {changed} 像素，备份 parcel_id-{stamp}.png.bin")
    elif auto:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
