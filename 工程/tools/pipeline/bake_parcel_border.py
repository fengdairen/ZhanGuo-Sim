#!/usr/bin/env python3
"""烘焙边界：掩码（三通道）+ 国界颜色（两国国色混合压暗）

设计参考：
  * P 社 Imperator: Rome 的官方文章——边界是"烘焙期画好的掩码"，运行时只采样；
  * 我国地图国界符号——国界 = 粗实线 + 晕边，省界 = 细线。

产物：
  parcel_border_mask_16384.png.bin   RGBA：R 地块线 / G 国界核心 / B 国界晕边
  parcel_border_color_4096.png.bin   RGB：国界颜色 = 两侧国色各半再压暗

折点处理：连续同类段合成一条折线，用 PIL 的 joint="curve" 一次性画（圆角接头），
不再逐段拼接，所以拐角平滑、晕边连续。

用法：
    & "<python>" tools/pipeline/bake_parcel_border.py
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
BORDERS = REPO / "data/map/borders.json"
OWNERS = REPO / "工程" / "src/ZhanGuo.Map/assets/map/parcel_owners.csv"  # 含 nation_index
NATIONS = REPO / "data/map/nations.json"
LAKES = REPO / "data/map/vector/lakes_drawn.json"
SEA = REPO / "data/map/vector/sea_from_coast.json"
RIVERS = REPO / "data/map/rivers/river_segments.json"
RIVER_W = REPO / "data/map/vector/rivers_w.json"

WIDTH = 12288          # 1.3x 上限下每 texel ≈0.9 世界像素，够用且省显存
SS = 3
RIVER_TOL = 9.0        # 世界 px：环的"沿河"判定半径——要盖住 15 px 晕边与面环偏移
RIVER_PARALLEL = 0.77  # sin(50°)：边界方向与河方向夹角小于 50° 才算"沿河"（面环 RDP 后会更歪）
RIVER_MODE = 'none'    # 观感已回退：默认不处理（国界照旧画在地块环上）。
                       # center=河带抹掉+国界从河心线画 / internal=只压同国线 / all=国界也不画
BANK_OFFSET = 1.6      # 世界 px：从河缘再外推多少（要大于河带描边 0.75，否则压在河上）
BANK_WIDTH = 2.6       # 世界 px：河岸国界线宽

W_INTERNAL_WORLD = 1.2
W_NATIONAL_WORLD = 6.0      # ×2.5
W_HALO_WORLD = 15.0         # ×2.5
A_INTERNAL = 170
A_NATIONAL = 255
A_HALO = 95
COLOR_WIDTH = 4096
DARKEN = 0.58


def decode_ids(raw: bytes) -> np.ndarray:
    arr = np.asarray(Image.open(io.BytesIO(raw)))
    if arr.ndim == 2:
        return arr.astype(np.uint16)
    return arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * 256


def load_lakes():
    if not LAKES.exists():
        return []
    out = []
    for item in json.loads(LAKES.read_text(encoding="utf-8")):
        pts = item.get("ring") or item.get("pts") if isinstance(item, dict) else item
        if not pts:
            continue
        if isinstance(pts[0], (int, float)):
            pts = list(zip(pts[0::2], pts[1::2]))
        if len(pts) >= 3:
            out.append(np.asarray(pts, dtype=np.float64))
    return out


def in_poly(x: float, y: float, ring: np.ndarray) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def build_water_grid(canvas, size=1024):
    """海面多边形栅格化成 1024 宽的布尔网格：用来区分"海"和"未划分地块的陆地"。"""
    import numpy as np
    from PIL import Image, ImageDraw
    grid = np.zeros((size, round(canvas[1] * size / canvas[0])), dtype=bool)
    if not SEA.exists():
        return grid
    ring = json.loads(SEA.read_text(encoding="utf-8"))
    if isinstance(ring, dict):
        ring = ring.get("ring") or ring.get("pts") or []
    if not ring:
        return grid
    if isinstance(ring[0], (int, float)):
        ring = list(zip(ring[0::2], ring[1::2]))       # 扁平 [x,y,x,y,...]
    elif isinstance(ring[0][0], (list, tuple)):
        ring = max(ring, key=len)                       # [[[x,y],...]] 取最大多边形
    sc = size / canvas[0]
    img = Image.new("1", (size, grid.shape[0]), 0)
    ImageDraw.Draw(img).polygon([(p[0] * sc, p[1] * sc) for p in ring], fill=1)
    return np.asarray(img, dtype=bool)


def dilate(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def load_rivers():
    """→ [{pts, width, water}]，宽度按首点从 rivers_w.json 对齐（两表同序，但校验一次）。"""
    segs = json.loads(RIVERS.read_text(encoding="utf-8"))["segments"]
    widths = json.loads(RIVER_W.read_text(encoding="utf-8"))
    by_first = {}
    for arr in widths:
        if len(arr) >= 3:
            by_first[(round(arr[1], 1), round(arr[2], 1))] = float(arr[0])
    out = []
    for s in segs:
        pts = [(float(x), float(y)) for x, y in s["pts"]]
        if len(pts) < 2:
            continue
        w = by_first.get((round(pts[0][0], 1), round(pts[0][1], 1)), 3.0)
        out.append({"pts": pts, "width": w, "water": int(s.get("water") or 3)})
    return out


class RiverIndex:
    """按 160 世界 px 的格子索引河段，回答"这条边界段是不是沿着河"。"""

    CELL = 160

    def __init__(self, rivers):
        self.segs = []                      # (x0,y0,x1,y1,width)
        self.grid = {}
        for r in rivers:
            w = r["width"]
            pad = w * 0.5 + RIVER_TOL + 2
            for k in range(len(r["pts"]) - 1):
                x0, y0 = r["pts"][k]
                x1, y1 = r["pts"][k + 1]
                idx = len(self.segs)
                self.segs.append((x0, y0, x1, y1, w))
                for cx in range(int((min(x0, x1) - pad) // self.CELL),
                                int((max(x0, x1) + pad) // self.CELL) + 1):
                    for cy in range(int((min(y0, y1) - pad) // self.CELL),
                                    int((max(y0, y1) + pad) // self.CELL) + 1):
                        self.grid.setdefault((cx, cy), []).append(idx)

    def match(self, mx, my, dx, dy):
        """命中返回该处河宽（世界 px），否则 None。"""
        L = (dx * dx + dy * dy) ** 0.5 or 1.0
        ux, uy = dx / L, dy / L
        best = None
        seen = set()
        for idx in self.grid.get((int(mx // self.CELL), int(my // self.CELL)), ()):
            if idx in seen:
                continue
            seen.add(idx)
            x0, y0, x1, y1, w = self.segs[idx]
            ex, ey = x1 - x0, y1 - y0
            eL = (ex * ex + ey * ey) ** 0.5 or 1.0
            cross = abs(ux * ey / eL - uy * ex / eL)     # 方向夹角的正弦
            if cross > RIVER_PARALLEL:
                continue                                  # 横穿：不是"沿河"
            t = ((mx - x0) * ex + (my - y0) * ey) / (eL * eL)
            t = max(0.0, min(1.0, t))
            px, py = x0 + ex * t, y0 + ey * t
            d = ((mx - px) ** 2 + (my - py) ** 2) ** 0.5
            if d > w * 0.5 + RIVER_TOL:
                continue
            if best is None or d < best[0]:
                best = (d, w)
        return best[1] if best else None


def offset_polyline(pts, side, dist):
    """沿法线偏移（side=+1 指向 (-dy,dx) 一侧）。用于把国界挪到河岸。"""
    n = len(pts)
    out = []
    for k in range(n):
        x, y = pts[k]
        if k == 0:
            dx, dy = pts[1][0] - x, pts[1][1] - y
        elif k == n - 1:
            dx, dy = x - pts[k - 1][0], y - pts[k - 1][1]
        else:
            dx, dy = pts[k + 1][0] - pts[k - 1][0], pts[k + 1][1] - pts[k - 1][1]
        L = (dx * dx + dy * dy) ** 0.5 or 1.0
        out.append((x - dy / L * side * dist, y + dx / L * side * dist))
    return out



def main() -> int:
    global RIVER_TOL, RIVER_MODE
    ap = argparse.ArgumentParser()
    ap.add_argument('--river-mode', choices=['center', 'internal', 'all', 'none'], default=RIVER_MODE)
    ap.add_argument('--no-river', action='store_true')
    args = ap.parse_args()
    RIVER_MODE = 'none' if args.no_river else args.river_mode
    if RIVER_MODE == 'none':
        RIVER_TOL = -1e9
    t0 = time.time()
    meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
    canvas = meta["canvas"]
    w = WIDTH
    h = round(canvas[1] * w / canvas[0])
    scale = w / canvas[0]

    ids = decode_ids((ASSETS / "parcel_id_8192.png.bin").read_bytes())
    id_h, id_w = ids.shape
    id_scale = id_w / canvas[0]
    print(f"mask {w}x{h}  id {id_w}x{id_h}  load {time.time()-t0:.1f}s")

    own = {}
    with OWNERS.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            own[int(str(r["parcel_id"]).lstrip("pP"))] = int(r.get("nation_index") or 0)
    lut = np.zeros(65536, dtype=np.uint8)
    for pid, n in own.items():
        lut[pid] = n

    nations = json.loads(NATIONS.read_text(encoding="utf-8"))["nations"]
    by_id = {n.get("id"): n for n in nations}
    palette = np.zeros((256, 3), dtype=np.float32)
    # nations.json 里没有 index 字段时，用 assets/map/nations.txt 的索引
    txt = ASSETS / "nations.txt"
    if txt.exists():
        for n in json.loads(txt.read_text(encoding="utf-8")).get("nations", []):
            idx = int(n.get("index") or 0)
            if idx <= 0:
                continue
            hx = (n.get("color") or "#888888").lstrip("#")
            if len(hx) == 6:
                palette[idx] = [int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    else:
        for i, n in enumerate(nations[:255], start=1):
            hx = (n.get("color") or "#888888").lstrip("#")
            if len(hx) == 6:
                palette[i] = [int(hx[j:j + 2], 16) / 255.0 for j in (0, 2, 4)]

    water = build_water_grid(canvas)
    wh, ww = water.shape

    lakes = load_lakes()
    lake_bbox = [(float(lk[:, 0].min()), float(lk[:, 1].min()),
                  float(lk[:, 0].max()), float(lk[:, 1].max())) for lk in lakes]

    def in_lake(x: float, y: float) -> bool:
        for lk, (x0, y0, x1, y1) in zip(lakes, lake_bbox):
            if x < x0 or x > x1 or y < y0 or y > y1:
                continue
            if in_poly(x, y, lk):
                return True
        return False

    claims = [c for c in json.loads(BORDERS.read_text(encoding="utf-8"))["claims"] if c.get("ring")]
    print(f"claims {len(claims)} lakes {len(lakes)}")

    px = w / canvas[0]
    w_int = W_INTERNAL_WORLD * px
    w_nat = W_NATIONAL_WORLD * px
    w_halo = W_HALO_WORLD * px

    mask_in = np.zeros((h, w), dtype=np.uint8)
    mask_nat = np.zeros((h, w), dtype=np.uint8)
    mask_halo = np.zeros((h, w), dtype=np.uint8)
    cs = COLOR_WIDTH
    ch = round(canvas[1] * cs / canvas[0])
    color_img = Image.new("RGB", (cs, ch), (0, 0, 0))
    color_dr = ImageDraw.Draw(color_img)
    cscale = cs / canvas[0]
    px_c = cs / canvas[0]

    def owner_at(wx: float, wy: float) -> int:
        tx = int(round(wx * id_scale))
        ty = int(round(wy * id_scale))
        if tx < 0 or ty < 0 or tx >= id_w or ty >= id_h:
            return -1
        pid = int(ids[ty, tx])
        if pid >= 1500:
            return -2          # 湖
        if pid <= 0:
            # ID=0 既可能是海，也可能是"还没画地块的陆地"：查水陆网格
            gx = min(ww - 1, max(0, int(wx / canvas[0] * ww)))
            gy = min(wh - 1, max(0, int(wy / canvas[1] * wh)))
            return -2 if water[gy, gx] else 0
        return int(lut[pid])   # 0 = 陆地无主（野地）

    def stamp(target: np.ndarray, pts: list[tuple[float, float]], width: float, alpha: int):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        pad = width + 3
        bx0 = max(0, int(min(xs) - pad)); bx1 = min(w, int(max(xs) + pad) + 2)
        by0 = max(0, int(min(ys) - pad)); by1 = min(h, int(max(ys) + pad) + 2)
        if bx0 >= bx1 or by0 >= by1:
            return
        tw, th = (bx1 - bx0) * SS, (by1 - by0) * SS
        tile = Image.new("L", (tw, th), 0)
        dr = ImageDraw.Draw(tile)
        seq = [((x - bx0) * SS, (y - by0) * SS) for x, y in pts]
        dr.line(seq, fill=alpha, width=max(1, int(round(width * SS))), joint="curve")
        arr = np.asarray(tile, dtype=np.uint16).reshape(by1 - by0, SS, bx1 - bx0, SS)
        small = (arr.sum(axis=(1, 3)) // (SS * SS)).astype(np.uint8)
        sub = target[by0:by1, bx0:bx1]
        np.maximum(sub, small, out=sub)

    riv_idx = RiverIndex(load_rivers())

    def classify_river(r):
        """沿河逐点判定两岸归属：nat=国界，in=同国，None=海/湖/野地。"""
        pts = r["pts"]
        ww_r = r["width"]
        n = len(pts)
        cls, own_pairs = [], []
        for i in range(n):
            x, y = pts[i]
            if i == 0:
                dx, dy = pts[1][0] - x, pts[1][1] - y
            elif i == n - 1:
                dx, dy = x - pts[-2][0], y - pts[-2][1]
            else:
                dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
            L = (dx * dx + dy * dy) ** 0.5 or 1.0
            nx, ny = -dy / L, dx / L
            d = ww_r * 0.5 + 1.5
            nL = owner_at(x + nx * d, y + ny * d)
            nR = owner_at(x - nx * d, y - ny * d)
            own_pairs.append((nL, nR))
            if nL == -2 or nR == -2 or (nL <= 0 and nR <= 0):
                cls.append(None)
            elif nL == nR:
                cls.append("in")
            else:
                cls.append("nat")
        return cls, own_pairs, pts, ww_r

    def build_band():
        """河谷带（河道 + 2 世界 px）：把 ring 画进河里的线全部抹掉。

        为什么必须按"带"抹而不是按 ring 线段判：同一个河界，两侧的 ring 不是同一条线
        ——一侧是河心线，另一侧是面重算后 RDP 简化过的环（最多偏 2.5 px）。
        逐环判"是否沿河"必然一边中一边不中，就是"一岸有描边一岸没有"的根因。
        """
        img = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(img)
        cimg = Image.new("L", (cs, ch), 0)
        cdr = ImageDraw.Draw(cimg)
        for r in load_rivers():
            pts = r["pts"]
            if len(pts) < 2:
                continue
            pad = r["width"] + 4.0
            dr.line([(x * scale, y * scale) for x, y in pts], fill=255,
                    width=max(1, int(round(pad * scale))), joint="curve")
            cdr.line([(x * cscale, y * cscale) for x, y in pts], fill=255,
                     width=max(1, int(round(pad * cscale))), joint="curve")
        return np.asarray(img) > 0, np.asarray(cimg) > 0

    def build_halo_band():
        """晕边专用带：15 px 晕边 + 面环最大偏移 2.5 px，比河道带宽得多。

        ring 画的国界晕边会从河道带（河宽+4）外面漏出来，一侧一道 5 px 灰带——
        就是"一岸有一岸无"。晕边单独用更宽的带擦掉，再由 paint_river_borders 从
        河心线重画。
        """
        img = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(img)
        for r in load_rivers():
            pts = r["pts"]
            if len(pts) < 2:
                continue
            dr.line([(x * scale, y * scale) for x, y in pts], fill=255,
                    width=max(1, int(round((r["width"] + 18.0) * scale))), joint="curve")
        return np.asarray(img) > 0

    def paint_river_borders():
        """沿河国界：**从河心线**画核心+晕边（偏移 0），两岸天然对称。"""
        n_runs = n_drawn = 0
        for r in load_rivers():
            cls, own_pairs, pts, ww_r = classify_river(r)
            n = len(pts)
            i = 0
            while i < n:
                if cls[i] != "nat":
                    i += 1
                    continue
                j = i
                while j + 1 < n and cls[j + 1] == "nat":
                    j += 1
                seg = pts[i:j + 1]
                length = sum(((seg[k + 1][0] - seg[k][0]) ** 2 +
                              (seg[k + 1][1] - seg[k][1]) ** 2) ** 0.5 for k in range(len(seg) - 1))
                if len(seg) >= 2 and length >= 8.0:
                    n_runs += 1
                    line = [(x * scale, y * scale) for x, y in seg]
                    stamp(mask_nat, line, w_nat, A_NATIONAL)
                    stamp(mask_halo, line, w_halo, A_HALO)
                    n_drawn += 1
                    nL, nR = own_pairs[(i + j) // 2]
                    a_ok = 0 < nL < 256
                    b_ok = 0 < nR < 256
                    if a_ok or b_ok:
                        col = (palette[nL if a_ok else nR] +
                               palette[nR if b_ok else nL]) * 0.5 * DARKEN
                        rgb = tuple(int(max(0, min(1, v)) * 255) for v in col)
                        color_dr.line([(x * cscale, y * cscale) for x, y in seg],
                                      fill=rgb, width=max(1, int(round(15.0 * px_c))),
                                      joint="curve")
                i = j + 1
        return n_runs, n_drawn

    drawn = 0
    suppressed = 0
    banks = 0
    for c in claims:
        for ring in [c.get("ring")] + list(c.get("holes") or []):
            if not ring or len(ring) < 3:
                continue
            n = len(ring)
            cls: list[str | None] = []
            near: list[tuple[int, int]] = []
            riv: list[float | None] = []
            rside: list[int] = []
            for i in range(n):
                ax, ay = ring[i]
                bx, by = ring[(i + 1) % n]
                mx, my = (ax + bx) * 0.5, (ay + by) * 0.5
                dx, dy = bx - ax, by - ay
                L = (dx * dx + dy * dy) ** 0.5 or 1.0
                nx, ny = -dy / L, dx / L
                if in_lake(mx, my):
                    cls.append(None)
                    near.append((-1, -1))
                    riv.append(None)
                    rside.append(1)
                    continue
                nL = owner_at(mx + nx * 4.0, my + ny * 4.0)
                nR = owner_at(mx - nx * 4.0, my - ny * 4.0)
                near.append((nL, nR))
                rm = riv_idx.match(mx, my, dx, dy)
                riv.append(rm)
                # 环的内侧在哪边：两侧各外推 4px，取落在环内的那一侧（逐步判定，
                # 不用整环统一方向——环的绕向并不统一）
                side = 1
                if rm is not None:
                    left_in = in_poly(mx + nx * 4.0, my + ny * 4.0, ring)
                    right_in = in_poly(mx - nx * 4.0, my - ny * 4.0, ring)
                    side = 1 if left_in else (-1 if right_in else 1)
                rside.append(side)
                if nL == -2 or nR == -2:
                    cls.append(None)                 # 任一侧是海/湖：交给海岸线与水系
                elif nL <= 0 and nR <= 0:
                    cls.append(None)                 # 两侧都无主：野地之间不该有国界
                elif nL == nR:
                    cls.append("in")                 # 同国：地块线
                else:
                    cls.append("nat")                # 异国，或"有主 ↔ 无主野地"：国界
            i = 0
            while i < n:
                if cls[i] is None:
                    i += 1
                    continue
                on_river = riv[i] is not None
                j = i
                while (j + 1 < n and cls[j + 1] == cls[i]
                       and (riv[j + 1] is not None) == on_river):
                    j += 1
                seg = [(ring[k][0], ring[k][1]) for k in range(i, min(j + 2, n))]
                pts = [(x * scale, y * scale) for x, y in seg]
                if len(pts) >= 2:
                    if on_river and not (RIVER_MODE == 'internal' and cls[i] == 'nat'):
                        # 河心不画线（国界是否也压掉由 RIVER_MODE 决定）
                        suppressed += 1
                    elif cls[i] == "nat":
                        stamp(mask_nat, pts, w_nat, A_NATIONAL)
                        stamp(mask_halo, pts, w_halo, A_HALO)
                        nL, nR = near[i]
                        a_ok = 0 < nL < 256
                        b_ok = 0 < nR < 256
                        if a_ok or b_ok:
                            c = (palette[nL if a_ok else nR] +
                                 palette[nR if b_ok else nL]) * 0.5 * DARKEN
                            rgb = tuple(int(max(0, min(1, v)) * 255) for v in c)
                            seq = [(x * cscale, y * cscale) for x, y in seg]
                            color_dr.line(seq, fill=rgb,
                                          width=max(1, int(round(15.0 * px_c))), joint="curve")
                    else:
                        stamp(mask_in, pts, w_int, A_INTERNAL)
                    drawn += 1
                i = j + 1

    if RIVER_MODE == "center":
        band, cband = build_band()
        mask_in[band] = 0
        mask_nat[band] = 0
        mask_halo[band] = 0
        carr = np.asarray(color_img).copy()
        carr[cband] = 0
        color_img = Image.fromarray(carr, "RGB")
        color_dr = ImageDraw.Draw(color_img)
        n_runs, n_lines = paint_river_borders()
        print(f"river band cleared  river-border runs {n_runs}")
    print(f"polylines drawn {drawn}  river-suppressed {suppressed}  {time.time()-t0:.1f}s")


    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[:, :, 0] = mask_in
    rgb[:, :, 1] = mask_nat
    rgb[:, :, 2] = mask_halo
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / f"parcel_border_mask_{WIDTH}.png.bin").write_bytes(raw)
    print(f"border_mask png={len(raw)/1e6:.2f} MB  in={int((mask_in>0).sum())} "
          f"nat={int((mask_nat>0).sum())} halo={int((mask_halo>0).sum())}")

    # ---- 国界颜色（已在上面的折线循环里画好）----
    buf2 = io.BytesIO()
    color_img.save(buf2, format="PNG", optimize=True)
    raw2 = buf2.getvalue()
    (ASSETS / f"parcel_border_color_{cs}.png.bin").write_bytes(raw2)
    print(f"border_color {cs}x{ch}  png={len(raw2)/1e6:.2f} MB  {time.time()-t0:.1f}s")
    return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
