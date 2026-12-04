#!/usr/bin/env python3
"""叠上水体后，把被河/湖切出去的 <100px 地块碎块并给"同岸"的地块。

为什么会有：地块是从旧矢量环烘到 8192 的，河是后来才成为权威层。河道像素上
仍有 85.9% 挂着地块号，渲染时水体盖在地块之上，于是"地块边界沿河"的老地方就被
切成一条条 1px 毛边，散落在河对岸。

判据（把水体当屏障，重新算地块连通块）
    1. 屏障 = 河(1-182) + 湖(183-213)。海岸(214+)是岸线本身，不算屏障——
       否则沿海岸会凭空多出约 2100 块 1px 假碎块（实测 5223 → 3131）。
    2. 每个地块最大的一块 = 主体；其余 ≤ --auto-max（默认 100）px 的 = 毛边。
    3. 毛边按**连通簇**整体判定（不是逐块）：一簇毛边（不管原来属于哪个地块）
       统一并给"与这一簇接触最多"的地块主体。这样相邻毛边不会你并给我、
       我并给你——2026-12-04 clean_fringe.py 就死在等量互换上（110k→143k，已回滚）。
    4. 与任何地块主体都不接触的簇（泡在水里）不动，只列清单。

不自动处理：>100px 的跨水块只报告（"地块本身跨河"要动形状，不该由脚本猜）。

用法
    & "<python>" 工程\\tools\\pipeline\\merge_river_fringe.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\merge_river_fringe.py --apply    # 落盘（先备份 + 回读校验）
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
WATER = A / "water_id_8192.png.bin"
BAK = REPO / "data/map/_editor/_backup"
REVIEW = REPO / "data/map/parcel_fringe_review.json"
REPORT = REPO / "dist/map-parcels/fringe_river_report.txt"

NB4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def read_d16(path: Path) -> np.ndarray:
    a = np.asarray(Image.open(path))
    if a.ndim == 3:
        return a[:, :, 0].astype(np.uint16) | (a[:, :, 1].astype(np.uint16) << 8)
    return a.astype(np.uint16)


def write_d16(path: Path, ids: np.ndarray) -> None:
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(path, "r+b") as fh:          # 原地覆盖，不换文件
        fh.seek(0)
        fh.write(buf.getvalue())
        fh.truncate()
        fh.flush()


def components(a: np.ndarray):
    """RLE + 并查集：同值 4 连通块。返回 [{id,size,seed}]（跳过 0）。"""
    H, W = a.shape

    class DSU:
        def __init__(self, n):
            self.p = list(range(n))

        def find(self, x):
            while self.p[x] != x:
                self.p[x] = self.p[self.p[x]]
                x = self.p[x]
            return x

        def union(self, x, y):
            rx, ry = self.find(x), self.find(y)
            if rx != ry:
                self.p[ry] = rx

    runs, row_runs = [], []
    for y in range(H):
        row = a[y]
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


def collect(a: np.ndarray, pid: int, seed) -> list[tuple[int, int]]:
    """从 seed 出发收集同值 4 连通像素。"""
    H, W = a.shape
    sx, sy = seed
    seen = {(sx, sy)}
    q = deque([(sx, sy)])
    px = []
    while q:
        x, y = q.popleft()
        px.append((x, y))
        for dx, dy in NB4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and a[ny, nx] == pid:
                seen.add((nx, ny))
                q.append((nx, ny))
    return px


def water_kind(w: int) -> str:
    if 1 <= w <= 182:
        return "河"
    if 183 <= w <= 213:
        return "湖"
    if w >= 214:
        return "海岸"
    return ""


def barrier_mask(water: np.ndarray, coast: bool) -> np.ndarray:
    if coast:
        return water > 0
    return (water >= 1) & (water <= 213)


def scan(ids, water, auto_max, coast):
    """屏障化后重算连通块；返回 (eff, blocked, 毛边块, 跨水大块)。"""
    blocked = barrier_mask(water, coast)
    eff = np.where(blocked, 0, ids).astype(np.uint16)
    by = defaultdict(list)
    for c in components(eff):
        if 1 <= c["id"] < 1500:
            by[int(c["id"])].append(c)

    fringe, big = [], []
    for pid, items in by.items():
        items.sort(key=lambda c: -c["size"])
        for c in items[1:]:
            (fringe if c["size"] <= auto_max else big).append(
                {"parcel": pid, "size": c["size"], "seed": c["seed"]})
    return eff, blocked, fringe, big


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--auto-max", type=int, default=100)
    ap.add_argument("--min-share", type=float, default=0.5)
    ap.add_argument("--max-move", type=int, default=50000)
    ap.add_argument("--coast-barrier", action="store_true",
                    help="把海岸线也当屏障（会凭空多出约 2100 块 1px 假碎块）")
    args = ap.parse_args()

    t0 = time.time()
    ids = read_d16(BIN)
    water = read_d16(WATER)
    eff, blocked, fringe, big = scan(ids, water, args.auto_max, args.coast_barrier)
    n_px = sum(f["size"] for f in fringe)
    print(f"叠水体后：毛边(≤{args.auto_max}px) {len(fringe)} 块 / {n_px} 像素；"
          f"跨水大块 {len(big)} 块 / {sum(b['size'] for b in big)} 像素")

    # 1) 毛边像素 → 连通簇（不分原地块）
    fringe_mask = np.zeros(ids.shape, bool)
    for f in fringe:
        for x, y in collect(eff, f["parcel"], f["seed"]):
            fringe_mask[y, x] = True
    ys, xs = np.nonzero(fringe_mask)
    print(f"毛边像素 {int(fringe_mask.sum())}；聚簇中…")

    seen = np.zeros(ids.shape, bool)
    clusters = []
    for x0, y0 in zip(xs.tolist(), ys.tolist()):
        if seen[y0, x0]:
            continue
        q = deque([(x0, y0)])
        seen[y0, x0] = True
        px = []
        while q:
            x, y = q.popleft()
            px.append((x, y))
            for dx, dy in NB4:
                nx, ny = x + dx, y + dy
                if 0 <= nx < ids.shape[1] and 0 <= ny < ids.shape[0] \
                        and fringe_mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((nx, ny))
        clusters.append(px)
    print(f"毛边簇 {len(clusters)} 个（簇内不再分原地块，整簇同一去向）")

    names = {}
    borders = json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))
    for c in borders.get("claims") or []:
        names[int(str(c.get("id", "")).lstrip("pP"))] = (c.get("name") or "") + (c.get("kind") or "")

    land_ok = ~fringe_mask & (ids > 0) & ~blocked
    plan, review = [], []
    for px in clusters:
        land = Counter()
        wk = Counter()
        src = Counter(int(ids[y, x]) for x, y in px)
        for x, y in px:
            for dx, dy in NB4:
                nx, ny = x + dx, y + dy
                if not (0 <= nx < ids.shape[1] and 0 <= ny < ids.shape[0]):
                    continue
                if blocked[ny, nx]:
                    wk[water_kind(int(water[ny, nx]))] += 1
                elif land_ok[ny, nx]:
                    land[int(ids[ny, nx])] += 1
        total = sum(land.values())
        item = {"px": px, "size": len(px), "src": src, "water": wk, "land": land}
        if not total:
            item["why"] = "四周全是水，没有陆地邻居"
            review.append(item)
            continue
        best, n = land.most_common(1)[0]
        item["suggest"], item["share"] = best, round(n / total, 3)
        if best >= 1500 or best in src and len(src) == 1 and src[best] == len(px):
            item["why"] = "目标是湖/自己"
            review.append(item)
        elif item["share"] < args.min_share:
            item["why"] = f"占比 {item['share']:.2f} < {args.min_share}"
            review.append(item)
        else:
            plan.append(item)

    moved = sum(m["size"] for m in plan)
    wk_all = Counter()
    for m in plan:
        for k, v in m["water"].items():
            wk_all[k] += v
    print(f"可并 {len(plan)} 簇 / {moved} 像素；留下 {len(review)} 簇 / "
          f"{sum(m['size'] for m in review)} 像素")
    print("可并簇邻水构成：", dict(wk_all))

    loss = Counter()
    gain = Counter()
    for m in plan:
        for k, v in m["src"].items():
            loss[k] += v
        gain[m["suggest"]] += m["size"]

    lines = [
        "# 沿河毛边清单（屏障 = 河 + 湖；海岸不算）",
        "",
        f"生成 {time.strftime('%Y-%m-%d %H:%M:%S')}　毛边 {len(fringe)} 块 / {n_px} px，"
        f"聚成 {len(clusters)} 簇；跨水大块 {len(big)} 块 / {sum(b['size'] for b in big)} px",
        "",
        f"## 自动并入 {len(plan)} 簇 / {moved} px",
        "",
        "| 原地块(像素数) | → | 目标 | 名字 | 占比 | 邻水 | 簇大小 |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in sorted(plan, key=lambda z: -z["size"])[:40]:
        srcs = "、".join(f"{k}({v})" for k, v in m["src"].most_common(4))
        if len(m["src"]) > 4:
            srcs += "…"
        lines.append(f"| {srcs} | → | {m['suggest']} | {names.get(m['suggest'],'')} | "
                     f"{m['share']} | {'/'.join(m['water'])} | {m['size']} |")
    if len(plan) > 40:
        lines.append(f"| … | | 其余 {len(plan)-40} 簇见末尾 JSON | | | | |")
    lines += ["", f"## 留下人工 {len(review)} 簇 / {sum(m['size'] for m in review)} px", "",
              "| 簇大小 | 原地块 | 原因 | 邻水 |", "|---|---|---|---|"]
    for m in sorted(review, key=lambda z: -z["size"])[:30]:
        srcs = "、".join(f"{k}({v})" for k, v in m["src"].most_common(3))
        lines.append(f"| {m['size']} | {srcs} | {m['why']} | {'/'.join(m['water'])} |")
    lines += ["", "## 被拿走最多的地块（并出）", "", "| 地块 | 名字 | 像素 |", "|---|---|---|"]
    for k, v in loss.most_common(15):
        lines.append(f"| {k} | {names.get(k,'')} | {v} |")
    lines += ["", "## 接收最多的地块（并入）", "", "| 地块 | 名字 | 像素 |", "|---|---|---|"]
    for k, v in gain.most_common(15):
        lines.append(f"| {k} | {names.get(k,'')} | {v} |")
    lines += ["", "## 跨水大块（>%d px，不自动改）" % args.auto_max, "",
              "| 地块 | 名字 | 尺寸 |", "|---|---|---|"]
    for b in sorted(big, key=lambda z: -z["size"])[:25]:
        lines.append(f"| {b['parcel']} | {names.get(b['parcel'],'')} | {b['size']} |")
    if len(big) > 25:
        lines.append(f"| … | 其余 {len(big)-25} 块 | |")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"报告 -> {REPORT.relative_to(REPO)}")

    plan_json = [{"size": m["size"], "src": dict(m["src"]), "suggest": m["suggest"],
                  "share": m["share"], "water": dict(m["water"]),
                  "seed": list(min(m["px"]))} for m in plan]
    (REPO / "dist/map-parcels/fringe_river_plan.json").write_text(
        json.dumps(plan_json, ensure_ascii=False), encoding="utf-8")

    if not args.apply or not plan:
        if plan:
            print("（只报告；加 --apply 落盘）")
        return 0
    if moved > args.max_move:
        print(f"✗ 要改 {moved} px > --max-move {args.max_move}，中止")
        return 1

    BAK.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")

    before = ids.copy()
    changed = 0
    for m in plan:
        tgt = np.uint16(m["suggest"])
        for x, y in m["px"]:
            if ids[y, x] != 0 and ids[y, x] < 1500:
                ids[y, x] = tgt
                changed += 1
    write_d16(BIN, ids)

    back = read_d16(BIN)                       # 回读校验
    if not np.array_equal(back, ids):
        print("✗ 回读校验失败")
        return 1
    print(f"已并 {len(plan)} 簇 / {changed} px；备份 parcel_id-{stamp}.png.bin；回读校验 OK")

    eff2, _, fringe2, _ = scan(ids, water, args.auto_max, args.coast_barrier)
    print(f"复扫：毛边 {len(fringe2)} 块 / {sum(f['size'] for f in fringe2)} px"
          f"（应等于留下的 {len(review)} 簇 / {sum(m['size'] for m in review)} px）")

    lost = int(((before > 0) & (ids == 0)).sum())
    print(f"自检：地块像素变 0 的 {lost} 个；用时 {time.time()-t0:.1f}s")

    if review:
        REVIEW.write_text(json.dumps(
            [{"size": m["size"], "src": dict(m["src"]), "why": m["why"],
              "water": dict(m["water"]),
              "land": {str(k): v for k, v in m["land"].most_common(5)},
              "seed": list(min(m["px"]))} for m in review],
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"人工清单 -> {REVIEW.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
