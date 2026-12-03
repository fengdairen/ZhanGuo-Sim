#!/usr/bin/env python3
"""水体像素化（一次性导入）：把现有矢量河/湖/海岸烘成**一张权威索引图**。

这是"矢量编辑器完成使命"的那一刀：烘完之后，所有管线只读像素，不读矢量。

产物
    src/ZhanGuo.Map/assets/map/water_id_8192.png.bin   R8，8192×7659
        0        无
        1..182   河中心线（1 texel 宽，**只允许正交相邻**）
        183..213 湖面（区域，31 个）
        214..216 海岸线（3 条，1 texel）
    data/map/water/water_meta.csv                     id → kind/name/width/rank/water

关键：P 社 的河是"1 像素宽 + 只能正交串起来"的（CK3 明文：2 px 宽或只用对角相连的河
**不渲染**）。PIL 画的线在 45° 会产生**对角相接**，必须补桥像素，否则以后没法从像素串线。

性能：逐条在**包围盒**里画/修复，不要动整张 62 Mpx 的布尔图。

用法
    & "<python>" tools/pipeline/bake_water_id.py [--size 8192]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data/map"
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"

RIVER_BASE = 1
LAKE_BASE = 183
COAST_BASE = 214


def load_rivers():
    segs = json.loads((DATA / "rivers/river_segments.json").read_text(encoding="utf-8"))["segments"]
    widths = json.loads((DATA / "vector/rivers_w.json").read_text(encoding="utf-8"))
    by_first = {(round(a[1], 1), round(a[2], 1)): float(a[0]) for a in widths if len(a) >= 3}
    out = []
    for s in segs:
        pts = [(float(x), float(y)) for x, y in s["pts"]]
        if len(pts) < 2:
            continue
        out.append({
            "id": s["id"], "name": s.get("name") or "", "water": int(s.get("water") or 3),
            "rank": int(s.get("rank") or 0), "pts": pts,
            "width": by_first.get((round(pts[0][0], 1), round(pts[0][1], 1)), 3.0),
        })
    return out


def count_diag_only(mask: np.ndarray) -> int:
    """只靠对角相连的像素数（P 社 不允许）。"""
    n = 0
    for dx in (1, -1):
        a = mask[:-1, :-1] if dx == 1 else mask[:-1, 1:]
        b = mask[1:, 1:] if dx == 1 else mask[1:, :-1]
        h = mask[:-1, 1:] if dx == 1 else mask[:-1, :-1]
        v = mask[1:, :-1] if dx == 1 else mask[1:, 1:]
        n += int((a & b & ~h & ~v).sum())
    return n


def repair_orthogonal(mask: np.ndarray, limit: int = 8) -> int:
    """把"只有对角相连"的像素补成正交连通（P 社 硬约束）。返回补的像素数。"""
    added = 0
    for _ in range(limit):
        d1 = mask[:-1, :-1] & mask[1:, 1:] & ~mask[:-1, 1:] & ~mask[1:, :-1]
        d2 = mask[:-1, 1:] & mask[1:, :-1] & ~mask[:-1, :-1] & ~mask[1:, 1:]
        n1, n2 = int(d1.sum()), int(d2.sum())
        if n1 == 0 and n2 == 0:
            break
        ys, xs = np.nonzero(d1)
        mask[ys, xs + 1] = True                # 右下：补水平桥
        ys, xs = np.nonzero(d2)
        mask[ys, xs] = True                    # 左下：补左下角
        added += n1 + n2
    return added


def _zhang_suen(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen 细化：把线压到 1 px 宽（8 连通）。面要素不做。"""
    img = mask.astype(np.uint8)
    H, W = img.shape
    if H < 3 or W < 3:
        return mask

    def neigh(im):
        p = np.zeros((8, H, W), dtype=np.uint8)
        p[0, 1:, :] = im[:-1, :]          # P2 N
        p[1, 1:, :-1] = im[:-1, 1:]       # P3 NE
        p[2, :, :-1] = im[:, 1:]          # P4 E
        p[3, :-1, :-1] = im[1:, 1:]       # P5 SE
        p[4, :-1, :] = im[1:, :]          # P6 S
        p[5, :-1, 1:] = im[1:, :-1]       # P7 SW
        p[6, :, 1:] = im[:, :-1]          # P8 W
        p[7, 1:, 1:] = im[:-1, :-1]       # P9 NW
        return p

    for _ in range(64):
        changed = False
        for step in (0, 1):
            p = neigh(img)
            B = p.sum(axis=0)
            seq = np.concatenate([p, p[:1]], axis=0)
            A = ((seq[:-1] == 0) & (seq[1:] == 1)).sum(axis=0)
            if step == 0:
                c1 = (p[0] & p[2] & p[4]) == 0
                c2 = (p[2] & p[4] & p[6]) == 0
            else:
                c1 = (p[0] & p[2] & p[6]) == 0
                c2 = (p[0] & p[4] & p[6]) == 0
            kill = (img == 1) & (B >= 2) & (B <= 6) & (A == 1) & c1 & c2
            if kill.any():
                img[kill] = 0
                changed = True
        if not changed:
            break
    return img.astype(bool)


def clean_line(mask: np.ndarray) -> np.ndarray:
    """P 社 约束清洗：细化到 1 px → 去孤立点 → 补对角桥，循环到稳定。"""
    m = _zhang_suen(mask)
    for _ in range(6):
        # 去孤立像素
        n8 = np.zeros(m.shape, dtype=np.uint8)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                ys = slice(max(0, dy), m.shape[0] + min(0, dy))
                xs = slice(max(0, dx), m.shape[1] + min(0, dx))
                ys2 = slice(max(0, -dy), m.shape[0] + min(0, -dy))
                xs2 = slice(max(0, -dx), m.shape[1] + min(0, -dx))
                n8[ys, xs] += m[ys2, xs2]
        iso = m & (n8 == 0)
        if iso.any():
            m[iso] = False
        before = count_diag_only(m)
        repair_orthogonal(m, limit=4)
        # 补桥可能造出 2×2，再细化一次
        m = _zhang_suen(m)
        if count_diag_only(m) == 0 and before == 0:
            break
    return m



def stroke_1px(size, pts, pad=4):
    """在包围盒里画 1 px 线，返回 (crop_box, mask, diag_before, diag_after)。"""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0 = max(0, int(min(xs)) - pad)
    y0 = max(0, int(min(ys)) - pad)
    x1 = min(size[0], int(max(xs)) + pad + 1)
    y1 = min(size[1], int(max(ys)) + pad + 1)
    if x1 <= x0 or y1 <= y0:
        return None, None, 0, 0
    layer = Image.new("1", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(layer).line([(x - x0, y - y0) for x, y in pts], fill=1, width=1)
    m = np.array(layer, dtype=bool)
    before = count_diag_only(m)
    m = clean_line(m)
    after = count_diag_only(m)
    return (x0, y0, x1, y1), m, before, after


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=8192)
    args = ap.parse_args()

    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    cw, ch = meta["canvas"]
    W = args.size
    H = round(ch * W / cw)
    scale = W / cw

    img = np.zeros((H, W), dtype=np.uint8)
    rows = []

    # ---------- 河 ----------
    rivers = load_rivers()
    diag_before = diag_after = 0
    for i, r in enumerate(rivers):
        vid = RIVER_BASE + i
        pts = [(x * scale, y * scale) for x, y in r["pts"]]
        box, m, b, a = stroke_1px((W, H), pts)
        if box is None:
            continue
        diag_before += b
        diag_after += a
        x0, y0, x1, y1 = box
        img[y0:y1, x0:x1][m] = vid
        rows.append({"id": vid, "kind": "river", "key": r["id"], "name": r["name"],
                     "width": round(r["width"], 2), "water": r["water"], "rank": r["rank"]})

    # ---------- 湖：面（覆盖河） ----------
    lakes = json.loads((DATA / "vector/lakes_drawn.json").read_text(encoding="utf-8"))
    for i, lk in enumerate(lakes):
        vid = LAKE_BASE + i
        pts = lk["pts"]
        ring = [(pts[k] * scale, pts[k + 1] * scale) for k in range(0, len(pts) - 1, 2)]
        if len(ring) >= 3:
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            x0 = max(0, int(min(xs)) - 2)
            y0 = max(0, int(min(ys)) - 2)
            x1 = min(W, int(max(xs)) + 3)
            y1 = min(H, int(max(ys)) + 3)
            layer = Image.new("1", (x1 - x0, y1 - y0), 0)
            ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in ring], fill=1)
            sub = img[y0:y1, x0:x1]
            sub[np.array(layer, dtype=bool)] = vid
        rows.append({"id": vid, "kind": "lake", "key": lk["id"], "name": lk.get("name") or "",
                     "width": 0, "water": 0, "rank": 0})

    # ---------- 海岸：1 texel 线 ----------
    coasts = json.loads((DATA / "vector/coast_drawn.json").read_text(encoding="utf-8"))
    for i, c in enumerate(coasts):
        vid = COAST_BASE + i
        pts = c["pts"]
        ring = [(pts[k] * scale, pts[k + 1] * scale) for k in range(0, len(pts) - 1, 2)]
        if len(ring) >= 2:
            box, m, b, a = stroke_1px((W, H), ring)
            if box is not None:
                diag_before += b
                diag_after += a
                x0, y0, x1, y1 = box
                img[y0:y1, x0:x1][m] = vid
        rows.append({"id": vid, "kind": "coast", "key": c["id"], "name": "海岸",
                     "width": 0, "water": 0, "rank": 0})

    # ---------- 湖岸：贴着湖的河像素并进湖 ----------
    # 规则（用户 2026-12-01 拍板）：**湖岸的河就变成湖**。
    # 不这么做的话，作者拿湖岸当河界的那一段会被湖"半吃"，留下一串锯齿虚线。
    # 做法：反复把"与湖 4-邻接的河像素"改成相邻湖的 id，直到没有为止。
    lake_lo, lake_hi = LAKE_BASE, LAKE_BASE + len(lakes) - 1
    absorbed = 0
    for _ in range(6):
        lake = (img >= lake_lo) & (img <= lake_hi)
        if not lake.any():
            break
        riv = (img >= RIVER_BASE) & (img <= RIVER_BASE + len(rivers) - 1)
        touch = np.zeros_like(riv)
        touch[:, :-1] |= lake[:, 1:]
        touch[:, 1:] |= lake[:, :-1]
        touch[:-1, :] |= lake[1:, :]
        touch[1:, :] |= lake[:-1, :]
        touch &= riv
        if not touch.any():
            break
        ys, xs = np.nonzero(touch)
        for y, x in zip(ys, xs):
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < H and 0 <= xx < W and lake_lo <= img[yy, xx] <= lake_hi:
                    img[y, x] = img[yy, xx]
                    absorbed += 1
                    break
    print(f"lake-shore river pixels absorbed into lake: {absorbed}")


    # 逐要素清洗完之后，后画的要素会盖掉先画的像素（河交汇、河穿湖），
    # 于是又出现"孤立 1 px"和"同号只靠对角相连"。这一步按**最终栅格**再修一遍。
    iso_fixed = bridge_fixed = tip_removed = 0
    for _ in range(4):
        n8 = np.zeros((H, W), dtype=np.uint8)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                ys = slice(max(0, dy), H + min(0, dy))
                xs = slice(max(0, dx), W + min(0, dx))
                ys2 = slice(max(0, -dy), H + min(0, -dy))
                xs2 = slice(max(0, -dx), W + min(0, -dx))
                n8[ys, xs] += (img[ys, xs] == img[ys2, xs2]) & (img[ys, xs] > 0)
        iso = (img > 0) & (n8 == 0)
        ys, xs = np.nonzero(iso)
        for y, x in zip(ys, xs):
            pick = 0
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < H and 0 <= xx < W and img[yy, xx] > 0:
                    pick = img[yy, xx]
                    break
            img[y, x] = pick
            iso_fixed += 1
        # 同号对角桥：桥格空着就补；两个桥格里有一个被别的号占了，就换另一格；
        # 两格都被占（河汊正好接在干流上）就把这个对角"尖"去掉，只留正交连接。
        d1 = (img[:-1, :-1] == img[1:, 1:]) & (img[:-1, :-1] > 0) & \
             (img[:-1, 1:] != img[:-1, :-1]) & (img[1:, :-1] != img[:-1, :-1])
        d2 = (img[:-1, 1:] == img[1:, :-1]) & (img[:-1, 1:] > 0) & \
             (img[:-1, :-1] != img[:-1, 1:]) & (img[1:, 1:] != img[:-1, 1:])
        ys, xs = np.nonzero(d1)
        for y, x in zip(ys, xs):
            if img[y, x + 1] == 0:
                img[y, x + 1] = img[y, x]
                bridge_fixed += 1
            elif img[y + 1, x] == 0:
                img[y + 1, x] = img[y, x]
                bridge_fixed += 1
            elif img[y, x + 1] != img[y, x] and img[y + 1, x] != img[y, x]:
                img[y, x] = 0
                tip_removed += 1
        ys, xs = np.nonzero(d2)
        for y, x in zip(ys, xs):
            if img[y, x] == 0:
                img[y, x] = img[y, x + 1]
                bridge_fixed += 1
            elif img[y + 1, x + 1] == 0:
                img[y + 1, x + 1] = img[y, x + 1]
                bridge_fixed += 1
            elif img[y, x] != img[y, x + 1] and img[y + 1, x + 1] != img[y, x + 1]:
                img[y, x + 1] = 0
                tip_removed += 1
        if not iso.any() and not d1.any() and not d2.any():
            break

    buf = io.BytesIO()
    Image.fromarray(img, "L").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / "water_id_8192.png.bin").write_bytes(raw)

    out_csv = DATA / "water" / "water_meta.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "kind", "key", "name", "width", "water", "rank"])
        w.writeheader()
        w.writerows(rows)

    per_kind = {}
    for r in rows:
        per_kind[r["kind"]] = per_kind.get(r["kind"], 0) + 1
    print(f"water id {W}x{H}  png={len(raw)/1e6:.2f} MB  features={per_kind}")
    print(f"diag-only pixels: before={diag_before} after={diag_after}  iso_fixed={iso_fixed} bridge_fixed={bridge_fixed} tips={tip_removed}")
    print(f"meta → {out_csv}  {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
