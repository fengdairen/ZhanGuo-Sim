#!/usr/bin/env python3
"""清掉"溢到河对岸"的地块细条。

和 fix_parcel_fragments.py 不是一回事：
    那个处理"同一地块被切断、留下孤岛"；
    这个处理"地块该以河为界，却有一条 1–2 px 的细条伸到河对岸"。

判据同 audit_river_spill.py：细条（四邻同块 ≤2）+ 紧挨河道 + 再往外是另一个地块 W。

自动规则：细条连通块 ≤ --auto-max 像素，且 W 占绝对多数（≥60%），且原地块还有别的像素
        （不会把整块地并没）→ 并给 W。
其余写进 data/map/parcel_fragment_review.json 备查（要批量并可用 apply_fragment_review.py）。

用法
    & "<python>" 工程\\tools\\pipeline\\fix_river_spills.py            # 只报告
    & "<python>" 工程\\tools\\pipeline\\fix_river_spills.py --apply    # 落盘（先备份）
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import time
from collections import Counter, defaultdict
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
    ids = pa[:, :, 0].astype(np.uint16) | (pa[:, :, 1].astype(np.uint16) << 8)
    water = np.asarray(Image.open(A / "water_id_8192.png.bin"))
    return ids, water


def save(ids):
    out = np.zeros(ids.shape + (2,), dtype=np.uint8)
    out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
    out[:, :, 1] = (ids >> 8).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "LA").save(buf, format="PNG", optimize=True)
    with open(BIN, "r+b") as fh:
        fh.seek(0); fh.write(buf.getvalue()); fh.truncate(); fh.flush()


def spill_mask(ids, water):
    H, W = ids.shape
    river = (water >= 1) & (water <= 182)
    up, dn = np.zeros_like(ids), np.zeros_like(ids)
    up[1:] = ids[:-1]; dn[:-1] = ids[1:]
    lf, rt = np.zeros_like(ids), np.zeros_like(ids)
    lf[:, 1:] = ids[:, :-1]; rt[:, :-1] = ids[:, 1:]
    same4 = ((up == ids) & (ids > 0)).astype(np.uint8) + ((dn == ids) & (ids > 0)) \
          + ((lf == ids) & (ids > 0)) + ((rt == ids) & (ids > 0))
    thin = (ids > 0) & (same4 <= 2)

    ru, rd = np.zeros_like(river), np.zeros_like(river)
    ru[1:] = river[:-1]; rd[:-1] = river[1:]
    rl, rr = np.zeros_like(river), np.zeros_like(river)
    rl[:, 1:] = river[:, :-1]; rr[:, :-1] = river[:, 1:]

    spill = np.zeros_like(river)
    target = np.zeros_like(ids)
    for side, dy, dx in ((ru, 1, 0), (rd, -1, 0), (rl, 0, 1), (rr, 0, -1)):
        cand = thin & side
        if not cand.any():
            continue
        tgt = np.zeros_like(ids)
        if dy == 1:
            tgt[:-1] = ids[1:]
        elif dy == -1:
            tgt[1:] = ids[:-1]
        elif dx == 1:
            tgt[:, :-1] = ids[:, 1:]
        else:
            tgt[:, 1:] = ids[:, :-1]
        ok = cand & (tgt > 0) & (tgt != ids) & (tgt < 1500)
        target[ok] = tgt[ok]
        spill |= ok
    return spill, target


def components_of(spill, ids):
    """spill 像素按（同一地块 + 4 连通）分组。"""
    ys, xs = np.nonzero(spill)
    pts = list(zip(xs.tolist(), ys.tolist()))
    lookup = {}
    for i, (x, y) in enumerate(pts):
        lookup[(x, y)] = i
    parent = list(range(len(pts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, (x, y) in enumerate(pts):
        pid = ids[y, x]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                       (1, 1), (1, -1), (-1, 1), (-1, -1)):
            j = lookup.get((x + dx, y + dy))
            if j is not None and ids[y + dy, x + dx] == pid:
                union(i, j)

    groups = defaultdict(list)
    for i, p in enumerate(pts):
        groups[find(i)].append(p)
    return list(groups.values())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--auto-max", type=int, default=200)
    ap.add_argument("--rounds", type=int, default=1,
                    help="最多跑几轮（默认 1 轮；多轮会一层层剥，容易啃地块）")
    ap.add_argument("--min-size", type=int, default=3,
                    help="导出复核时只收不少于这么多像素的细条（默认 3）")
    ap.add_argument("--export-review", action="store_true",
                    help="把所有候选（含能自动处理的）都写进复核清单，不由脚本改像素")
    args = ap.parse_args()

    ids, water = load()
    spill, target = spill_mask(ids, water)
    comps = components_of(spill, ids)
    print(f"溢出像素 {int(spill.sum())}，连成 {len(comps)} 条")

    names = {}
    for c in json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8")).get("claims") or []:
        try:
            names[int(str(c.get("id", "")).lstrip("pP"))] = (c.get("name") or "") + (c.get("kind") or "")
        except ValueError:
            pass

    per_parcel = Counter(int(ids[y, x]) for x, y in zip(*np.nonzero(spill)[::-1]))
    auto, review = [], []
    H, W = ids.shape
    river = (water >= 1) & (water <= 182)
    up = np.zeros_like(ids); up[1:] = ids[:-1]
    dn = np.zeros_like(ids); dn[:-1] = ids[1:]
    lf = np.zeros_like(ids); lf[:, 1:] = ids[:, :-1]
    rt = np.zeros_like(ids); rt[:, :-1] = ids[:, 1:]
    same4 = ((up == ids) & (ids > 0)).astype(np.uint8) + ((dn == ids) & (ids > 0)) \
          + ((lf == ids) & (ids > 0)) + ((rt == ids) & (ids > 0))
    ru = np.zeros_like(river); ru[1:] = river[:-1]
    rd = np.zeros_like(river); rd[:-1] = river[1:]
    rl = np.zeros_like(river); rl[:, 1:] = river[:, :-1]
    rr = np.zeros_like(river); rr[:, :-1] = river[:, 1:]
    near_river = ru | rd | rl | rr

    for comp in comps:
        if len(comp) < 1:
            continue
        pid = int(ids[comp[0][1], comp[0][0]])
        cnt = Counter(int(target[y, x]) for x, y in comp)
        total = sum(cnt.values())
        best, bestn = cnt.most_common(1)[0]
        share = bestn / total
        item = {
            "type": "spill",
            "parcel": pid,
            "name": names.get(pid, ""),
            "size": len(comp),
            "seed": list(comp[0]),
            "pixels": [list(p) for p in comp[:2000]],
            "neighbours": [{"id": k, "name": names.get(k, ""), "share": round(v / total, 3)}
                           for k, v in cnt.most_common(6)],
            "suggest": best,
            "suggest_name": names.get(best, ""),
            "share": round(share, 3),
        }
        thin_ratio = sum(1 for x, y in comp if same4[y, x] <= 2) / len(comp)
        river_ratio = sum(1 for x, y in comp if near_river[y, x]) / len(comp)
        item["thin_ratio"] = round(thin_ratio, 2)
        item["river_ratio"] = round(river_ratio, 2)
        if len(comp) <= args.auto_max and share >= 0.6 and thin_ratio >= 0.7 and river_ratio >= 0.5:
            auto.append(item)
        else:
            review.append(item)

    if args.export_review:
        review = [it for it in (auto + review) if it["size"] >= args.min_size]
        auto = []
    print(f"自动可并 {len(auto)} 条 / {sum(a['size'] for a in auto)} 像素；待人工 {len(review)} 条")
    big = sorted(comps, key=len, reverse=True)[:5]
    print("最长的 5 条溢出带：", [len(c) for c in big])
    print("自动里最大的 5 条：", [(a['parcel'], a['size']) for a in sorted(auto, key=lambda x: -x['size'])[:5]])
    if review:
        print("待人工最大的 5 条：", [(r['parcel'], r['size'], r['share']) for r in sorted(review, key=lambda x: -x['size'])[:5]])

    old = {"review": [], "auto_count": 0}
    if REVIEW.exists():
        try:
            old = json.loads(REVIEW.read_text(encoding="utf-8"))
        except Exception:
            pass
    merged = [it for it in old.get("review", []) if it.get("type") != "spill"] + review
    REVIEW.write_text(json.dumps({"review": merged, "auto_count": old.get("auto_count", 0)},
                                 ensure_ascii=False, indent=1), encoding="utf-8")

    if args.apply and auto:
        BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(BIN, BAK / f"parcel_id-{stamp}.png.bin")
        total = 0
        # 细条往往 2–3 px 厚：剥一层，再算一次，直到不再减少（最多 8 轮）
        for rnd in range(max(1, args.rounds)):
            if not auto:
                break
            for it in auto:
                for x, y in it["pixels"]:
                    ids[y, x] = it["suggest"]
                    total += len(it["pixels"]) if False else 0
            total += sum(a["size"] for a in auto)
            save(ids)
            spill, target = spill_mask(ids, water)
            comps = components_of(spill, ids)
            auto, review = [], []
            for comp in comps:
                if len(comp) < 1:
                    continue
                pid = int(ids[comp[0][1], comp[0][0]])
                cnt = Counter(int(target[y, x]) for x, y in comp)
                tot = sum(cnt.values())
                best, bestn = cnt.most_common(1)[0]
                share = bestn / tot
                item = {"parcel": pid, "size": len(comp), "seed": list(comp[0]),
                        "pixels": [list(q) for q in comp[:2000]],
                        "neighbours": [{"id": k, "name": names.get(k, ""), "share": round(v / tot, 3)}
                                       for k, v in cnt.most_common(6)],
                        "suggest": best, "suggest_name": names.get(best, ""), "share": round(share, 3)}
                thin_ratio = sum(1 for x, y in comp if same4[y, x] <= 2) / len(comp)
                river_ratio = sum(1 for x, y in comp if near_river[y, x]) / len(comp)
                if len(comp) <= args.auto_max and share >= 0.6 and thin_ratio >= 0.7 and river_ratio >= 0.5:
                    auto.append(item)
                else:
                    review.append(item)
            print(f"  第 {rnd+1} 轮：还可并 {len(auto)} 条 / {sum(a['size'] for a in auto)} px，待人工 {len(review)} 条")
        REVIEW.write_text(json.dumps({"review": review, "auto_count": len(auto)}, ensure_ascii=False, indent=1),
                          encoding="utf-8")
        print(f"累计清 {total} 像素，备份 parcel_id-{stamp}.png.bin，余 {len(review)} 条待人工")
    elif auto:
        print("（只报告；加 --apply 落盘）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
