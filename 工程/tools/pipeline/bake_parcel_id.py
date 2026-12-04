#!/usr/bin/env python3
"""P1 烘焙（第 1 步）：地块 ID 图 —— 位图只记“第几号地块”，不记归属。

输入  data/map/parcel_names.csv（编辑器写的 id/名字/类别/地形）与 parcel_id_8192 像素图
输出  src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin   RG8，PNG La8 编码（L = id & 0xFF, A = id >> 8）
      src/ZhanGuo.Map/assets/map/parcel_palette_2048.txt 2048×1 RGBA8，索引 = 地块号（调试/一览用）
      src/ZhanGuo.Map/assets/map/parcel_colors.csv       id,name,hex 清单
      dist/map-parcels/parcel_id_visual.png              全画布一地一色（4550 宽，总览）
      dist/map-parcels/parcel_id_visual_extent.png       已画范围内 1:1 一地一色 + 地名（核对用）
      dist/map-parcels/parcel_bake_report.txt            体检报告

约定（见 v1122/01-路线/11-P社方案-渲染与数据模型.md）：
  - 0 = 无主水 / 未建模地，禁止给地块分配 0；
  - 不抗锯齿、不超采样 —— ID 图抗锯齿 = 地块号插值出不存在的块；
  - 大块先画、小块后画；洞擦成 0，稍后画的小块正好填回洞里。

用法：
    & "<python>" tools/pipeline/bake_parcel_id.py [--id-width 8192] [--no-labels] [--no-visual]
"""

from __future__ import annotations

import argparse
import colorsys
import csv
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[3]
PARCEL_NAMES = REPO / "data/map/parcel_names.csv"
OUT_ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT_VISUAL = REPO / "dist/map-parcels"
FONT = REPO / "工程" / "src/ZhanGuo.Game/assets/fonts/NotoSerifSC-VF.ttf"

GOLDEN = 0.6180339887498949
PAPER = (243, 232, 207)   # #f3e8cf，与旧舆图纸色一致
HOLED = (250, 246, 236)   # 洞/未建模：略亮于纸色，便于看出“块里被挖了”
VIS_W = 4550
EXTENT_MAX = 4096


LAKE_ID_BASE = 1500          # 湖泊占用 1500 起的号段（<2048，调色板能容纳）
LAKE_LO, LAKE_HI = 183, 213  # water_id 里湖的号段（像素真相）


def load_lake_masks(id_size, canvas):
    """湖面像素（water_id 183..213）→ 地块号 1500+i。

    地块图里的湖号只用于**点击拾取**（点湖能拿到这个湖的身份），画湖由 water_id 负责；
    形状直接照抄像素，保证点得到的地方就是看到的湖面。
    """
    path = OUT_ASSETS / "water_id_8192.png.bin"
    if not path.exists():
        print("  （没有 water_id_8192，跳过湖地块）")
        return []
    water = np.asarray(Image.open(path), dtype=np.uint16)
    out = []
    for i in range(LAKE_HI - LAKE_LO + 1):
        m = water == (LAKE_LO + i)
        if not m.any():
            continue
        im = Image.fromarray((m * 255).astype(np.uint8), "L").resize(id_size, Image.BILINEAR)
        out.append((LAKE_ID_BASE + i, np.asarray(im) > 110))
    return out


def load_claims(require_ring: bool = False) -> tuple[list[dict], tuple[int, int]]:
    """地块清单：读 parcel_names.csv（id/名字/类别/地形）。

    矢量环已在 2026-12-05 删除，ID 图只能由诸侯编辑器的地块编辑器写，
    所以 require_ring=True 现在直接报错，不再有"从矢量重画"这条路。
    """
    if require_ring:
        raise SystemExit("矢量地块环已删除：ID 图只能由诸侯编辑器的地块编辑器写。")
    import csv
    out: list[dict] = []
    if PARCEL_NAMES.exists():
        with PARCEL_NAMES.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    pid = int(r["parcel_id"])
                except (KeyError, ValueError):
                    continue
                out.append({
                    "id": f"p{pid:04d}",
                    "name": r.get("name") or "",
                    "kind": r.get("kind") or "",
                    "terrain": r.get("terrain") or "settlement",
                    "settlement": r.get("settlement") or "",
                    "color": r.get("color") or "#cccccc",
                    "ring": [], "holes": [], "area": 0,
                })
    return out, (9101, 8509)


def pid_of(c: dict) -> int:
    return int(str(c["id"]).lstrip("pP"))


def ring_area(ring: list[list[float]]) -> float:
    a = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        a += x1 * y2 - x2 * y1
    return abs(a) * 0.5


def ring_perimeter(ring: list[list[float]]) -> float:
    p = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        p += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return p


def parcel_color(pid: int) -> tuple[int, int, int]:
    """与 visualize_face_id.py 同一套黄金角配色：相邻编号（≈绘制顺序≈相邻地块）色相至少差 1/φ 圈。"""
    h = (pid * GOLDEN) % 1.0
    s = 0.55 + 0.20 * ((pid * 0.38196601125010515) % 1.0)
    v = 0.78 + 0.17 * ((pid * 0.75487766624669276) % 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (round(r * 255), round(g * 255), round(b * 255))


def draw_parcels(claims, size, canvas, colorize: bool, view=None):
    """view=(x0, y0, scale)：画布坐标 → 像素 (x-x0)*scale。默认整幅画布。"""
    w, h = size
    x0, y0, s = view if view else (0.0, 0.0, w / canvas[0])
    img = Image.new("RGB" if colorize else "LA", (w, h), PAPER if colorize else (0, 0))
    dr = ImageDraw.Draw(img)
    for c in sorted(claims, key=lambda x: x.get("area") or ring_area(x["ring"]), reverse=True):
        pid = pid_of(c)
        if not (1 <= pid <= 65535):
            raise SystemExit(f"bad parcel id {c['id']!r} (must be p0001..p65535)")
        fill = parcel_color(pid) if colorize else (pid & 0xFF, pid >> 8)
        dr.polygon([(round((x - x0) * s), round((y - y0) * s)) for x, y in c["ring"]], fill=fill)
        for hole in c.get("holes") or []:
            if len(hole) >= 3:
                dr.polygon([(round((x - x0) * s), round((y - y0) * s)) for x, y in hole],
                           fill=HOLED if colorize else (0, 0))
    return img


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def nearest_own_pixel(ids: np.ndarray, pid: int, x: float, y: float, max_r: int = 768):
    """种子点可能落在别的地块里（容器块被细分后只剩外壳），挪到最近的自己像素上。"""
    h, w = ids.shape
    ix, iy = int(x), int(y)
    if 0 <= ix < w and 0 <= iy < h and int(ids[iy, ix]) == pid:
        return x, y
    for r in (48, 96, 192, 384, max_r):
        x0, x1 = max(0, ix - r), min(w, ix + r)
        y0, y1 = max(0, iy - r), min(h, iy + r)
        ys, xs = np.nonzero(ids[y0:y1, x0:x1] == pid)
        if ys.size:
            d = (xs + x0 - x) ** 2 + (ys + y0 - y) ** 2
            k = int(np.argmin(d))
            return float(xs[k] + x0), float(ys[k] + y0)
    return x, y


def mask_of(c: dict, size, canvas) -> np.ndarray:
    w, h = size
    s = w / canvas[0]
    m = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(m)
    d.polygon([(round(x * s), round(y * s)) for x, y in c["ring"]], fill=1)
    for hole in c.get("holes") or []:
        if len(hole) >= 3:
            d.polygon([(round(x * s), round(y * s)) for x, y in hole], fill=0)
    return np.asarray(m, dtype=bool)


NAME_KINDS = "都邑地城山部关津"


def disp_name(c: dict) -> str:
    """双名法：专名 + 类别（剧 + 邑 = 剧邑）。老数据没有 kind 时拆一次。"""
    name = (c.get("name") or "").strip()
    kind = (c.get("kind") or "").strip()
    if not kind and len(name) > 1 and name[-1] in NAME_KINDS:
        return name
    return name + kind


def write_palette(claims: list[dict], max_id: int = 2048) -> None:
    pal = Image.new("RGBA", (max_id, 1), (0, 0, 0, 0))
    dr = ImageDraw.Draw(pal)
    for c in claims:
        pid = pid_of(c)
        if 1 <= pid < max_id:
            dr.point((pid, 0), fill=parcel_color(pid) + (255,))
    pal.save(OUT_ASSETS / "parcel_palette_2048.txt", format="PNG")

    with (OUT_ASSETS / "parcel_colors.txt").open("w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["parcel_id", "name", "hex"])
        for c in sorted(claims, key=pid_of):
            r, g, b = parcel_color(pid_of(c))
            wr.writerow([c["id"], disp_name(c), f"#{r:02x}{g:02x}{b:02x}"])


def audit(claims, raw_png: bytes, size, canvas) -> dict:
    arr = np.asarray(Image.open(io.BytesIO(raw_png)))  # LA，只解一次
    ids = arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * 256
    del arr
    uniq, counts = np.unique(ids, return_counts=True)
    count_of = {int(u): int(n) for u, n in zip(uniq, counts)}
    del uniq, counts

    w, h = size
    s = w / canvas[0]
    total_px = w * h
    rep: dict = {
        "id_size": (w, h),
        "canvas": canvas,
        "scale": s,
        "parcels": len(claims),
        "ids_min": min(pid_of(c) for c in claims),
        "ids_max": max(pid_of(c) for c in claims),
        "covered_px": total_px - count_of.get(0, 0),
        "total_px": total_px,
        "rows": [],
        "holes": [],
        "holes_unfilled": [],
        "seed_check": [],
    }
    rep["coverage_pct"] = 100.0 * rep["covered_px"] / total_px
    rep["ids_present"] = len([k for k in count_of if k > 0])
    rep["ids_missing"] = sorted(set(range(1, rep["ids_max"] + 1)) - {k for k in count_of if k > 0})

    for c in claims:
        pid = pid_of(c)
        vec = (c.get("area") or ring_area(c["ring"])) * s * s
        got = count_of.get(pid, 0)
        ratio = got / vec if vec else 0.0
        # 1 px 边缘膨胀的预期量：周长（像素）≈ 多填的像素数的一半量级，用周长/面积做阈值
        edge = (ring_perimeter(c["ring"]) * s) / vec if vec else 0.0
        rep["rows"].append({
            "pid": pid, "name": c.get("name", ""), "ratio": ratio,
            "vec_px": vec, "got_px": got, "edge_share": edge,
        })

        seed = c.get("seed")
        if seed:
            px = min(w - 1, max(0, int(seed[0] * s)))
            py = min(h - 1, max(0, int(seed[1] * s)))
            rep["seed_check"].append((pid, int(ids[py, px]), c.get("name", "")))

        for hi, hole in enumerate(c.get("holes") or []):
            if len(hole) < 3:
                continue
            hx = min(w - 1, max(0, int(sum(p[0] for p in hole) / len(hole) * s)))
            hy = min(h - 1, max(0, int(sum(p[1] for p in hole) / len(hole) * s)))
            val = int(ids[hy, hx])
            rep["holes"].append((pid, hi, val))
            if val == 0:
                rep["holes_unfilled"].append((pid, hi, c.get("name", "")))
    del ids

    # 被压掉的块：谁盖的
    shrunk = [r["pid"] for r in rep["rows"] if r["ratio"] < 0.8]
    rep["shrunk"] = shrunk
    rep["covered_by"] = {}
    if shrunk:
        probe = (1024, round(canvas[1] * 1024 / canvas[0]))
        masks = {pid_of(c): mask_of(c, probe, canvas) for c in claims}
        for tid in shrunk:
            base = masks[tid]
            hits = []
            for pid, m in masks.items():
                if pid == tid:
                    continue
                n = int(np.count_nonzero(base & m))
                if n:
                    hits.append((n, pid, next(c.get("name", "") for c in claims if pid_of(c) == pid)))
            hits.sort(reverse=True)
            rep["covered_by"][tid] = hits[:8]
        del masks

    rep["overlap"] = overlap_audit(claims, canvas)
    return rep


def overlap_audit(claims, canvas, long_side: int = 1024) -> dict:
    """低分辨率逐块累加，抓“两块地画重了”。"""
    w = long_side
    h = round(canvas[1] * w / canvas[0])
    s = w / canvas[0]
    acc = np.zeros((h, w), dtype=np.uint16)
    for c in claims:
        m = Image.new("1", (w, h), 0)
        d = ImageDraw.Draw(m)
        d.polygon([(round(x * s), round(y * s)) for x, y in c["ring"]], fill=1)
        for hole in c.get("holes") or []:
            if len(hole) >= 3:
                d.polygon([(round(x * s), round(y * s)) for x, y in hole], fill=0)
        acc += np.asarray(m, dtype=np.uint16)
    over = acc > 1
    return {
        "probe_size": (w, h),
        "overlap_px": int(over.sum()),
        "overlap_pct": 100.0 * float(over.sum()) / float(over.size),
        "max_stack": int(acc.max()),
    }


def extent_view(claims, canvas) -> tuple[tuple[float, float, float], tuple[int, int]]:
    xs = [p[0] for c in claims for p in c["ring"]]
    ys = [p[1] for c in claims for p in c["ring"]]
    pad = 0.02 * max(max(xs) - min(xs), max(ys) - min(ys))
    x0, y0 = max(0.0, min(xs) - pad), max(0.0, min(ys) - pad)
    x1, y1 = min(canvas[0], max(xs) + pad), min(canvas[1], max(ys) + pad)
    s = min(1.0, EXTENT_MAX / max(x1 - x0, y1 - y0))
    return (x0, y0, s), (round((x1 - x0) * s), round((y1 - y0) * s))


def draw_labels(img: Image.Image, claims, view, canvas) -> None:
    x0, y0, s = view
    w, h = img.size
    ids_img = np.asarray(draw_parcels(claims, (w, h), canvas, colorize=False, view=view))
    vis_ids = ids_img[:, :, 0].astype(np.uint16) + ids_img[:, :, 1].astype(np.uint16) * 256
    del ids_img
    font = ImageFont.truetype(str(FONT), max(11, round(h / 85)))
    dr = ImageDraw.Draw(img)
    for c in sorted(claims, key=lambda x: (x.get("area") or 0), reverse=True):
        seed = c.get("seed")
        if not seed:
            continue
        x, y = (seed[0] - x0) * s, (seed[1] - y0) * s
        x, y = nearest_own_pixel(vis_ids, pid_of(c), x, y)
        try:
            dr.text((x, y), disp_name(c) or c["id"], font=font, anchor="mm",
                    fill=(30, 24, 18), stroke_width=2, stroke_fill=(250, 246, 236))
        except Exception:
            pass


def bake_coverage(claims, size, canvas, ss: int = 4) -> np.ndarray:
    """每 texel 落在本块内的比例（0..255）：4x 超采样 + 盒式降采样，边界与矢量多边形对齐。"""
    w, h = size
    scale = w / canvas[0]
    cov = np.zeros((h, w), dtype=np.uint8)
    for c in claims:
        ring = c.get("ring") or []
        if len(ring) < 3:
            continue
        xs = [p[0] * scale for p in ring]
        ys = [p[1] * scale for p in ring]
        x0 = max(0, int(np.floor(min(xs))) - 1)
        x1 = min(w, int(np.ceil(max(xs))) + 2)
        y0 = max(0, int(np.floor(min(ys))) - 1)
        y1 = min(h, int(np.ceil(max(ys))) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        bw, bh = (x1 - x0) * ss, (y1 - y0) * ss
        mask = Image.new("L", (bw, bh), 0)
        dr = ImageDraw.Draw(mask)
        dr.polygon([((x - x0) * ss, (y - y0) * ss) for x, y in zip(xs, ys)], fill=255)
        for hole in c.get("holes") or []:
            if len(hole) < 3:
                continue
            dr.polygon([(((p[0] * scale) - x0) * ss, ((p[1] * scale) - y0) * ss) for p in hole], fill=0)
        a = (np.asarray(mask) > 0).astype(np.int32).reshape(bh // ss, ss, bw // ss, ss)
        sub = (a.sum(axis=(1, 3)) * 255 // (ss * ss)).astype(np.uint8)
        np.maximum(cov[y0:y1, x0:x1], sub[: y1 - y0, : x1 - x0], out=cov[y0:y1, x0:x1])
    return cov


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id-width", type=int, default=8192)
    ap.add_argument("--visual-width", type=int, default=VIS_W)
    ap.add_argument("--no-labels", action="store_true")
    ap.add_argument("--no-visual", action="store_true")
    ap.add_argument("--no-canvas-1x", action="store_true",
                    help="不输出 9101×8509 的一地一色图（默认输出，可与画布像素 1:1 叠图核对）")
    ap.add_argument("--redraw", action="store_true",
                    help="从 borders.json 的 claims 重画 ID 图。**默认不重画**——"
                         "地块像素图已是真相（诸侯编辑器在地块编辑器里画），"
                         "跑这个脚本会把你画的像素覆盖回去。")
    args = ap.parse_args()

    # 像素即真相：ID 图已存在时，默认拒绝从矢量环重画
    existing = OUT_ASSETS / f"parcel_id_{args.id_width}.png.bin"
    if existing.exists() and not args.redraw:
        print("[guard] parcel_id 已存在，按“像素即真相”跳过重画。")
        print("        只刷新名字/调色板（parcel_colors.txt）。")
        _claims, _canvas = load_claims(require_ring=False)
        if _claims:
            write_palette(_claims)
            print(f"        已刷新 parcel_colors.txt（{len(_claims)} 条，名字按双名法合成）")
        return 0

    if args.redraw:
        raise SystemExit("--redraw 已废弃：矢量地块环已删除，ID 图只能由诸侯编辑器写。")

    # 走到这里说明 ID 图不存在 —— 没有矢量来源，只能让编辑器先画出来
    raise SystemExit("parcel_id 不存在：先在诸侯编辑器里画地块（像素即真相），本脚本只刷新名字/调色板。")

    t0 = time.time()
    claims, canvas = load_claims()
    id_size = (args.id_width, round(canvas[1] * args.id_width / canvas[0]))

    OUT_ASSETS.mkdir(parents=True, exist_ok=True)
    OUT_VISUAL.mkdir(parents=True, exist_ok=True)

    # 1) ID 图（RG8）——先地块，再把湖泊盖上去
    img = draw_parcels(claims, id_size, canvas, colorize=False)
    lakes = load_lake_masks(id_size, canvas)
    if lakes:
        arr = np.asarray(img).copy()
        for lid, mask in lakes:
            arr[mask, 0] = lid & 0xFF
            arr[mask, 1] = lid >> 8
        img = Image.fromarray(arr, "LA")
        print(f"lakes baked {len(lakes)} (id {LAKE_ID_BASE}.., 形状来自 water_id)")
    raw = _png_bytes(img)
    (OUT_ASSETS / "parcel_id_8192.png.bin").write_bytes(raw)
    print(f"parcel_id {id_size[0]}x{id_size[1]}  png={len(raw)/1e6:.2f} MB  {time.time()-t0:.1f}s")

    # 1-a) 轮廓（放大时画矢量边界，避免位图阶梯）
    rings = []
    for c in claims:
        r = c.get("ring") or []
        if len(r) < 3:
            continue
        rings.append({
            "id": pid_of(c),
            "ring": [[round(x, 1), round(y, 1)] for x, y in r],
            "holes": [[[round(x, 1), round(y, 1)] for x, y in h] for h in (c.get("holes") or []) if len(h) >= 3],
        })
    ring_path = OUT_ASSETS / "parcel_rings.json"
    ring_path.write_text(json.dumps({"canvas": list(canvas), "parcels": rings},
                                    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"parcel_rings {len(rings)}  {ring_path.stat().st_size/1e6:.2f} MB")

    # 1-a2) 覆盖率（填充边缘与矢量边界对齐）
    cov = bake_coverage(claims, id_size, canvas)
    cov_raw = _png_bytes(Image.fromarray(cov, "L"))
    (OUT_ASSETS / "parcel_cov_8192.png.bin").write_bytes(cov_raw)
    print(f"parcel_cov {id_size[0]}x{id_size[1]}  png={len(cov_raw)/1e6:.2f} MB")

    # 1b) 记下源文件哈希：启动台靠它判断"地块改过、图没重烘"（mtime 会被无关操作碰到）
    (OUT_ASSETS / "parcel_source.txt").write_text(
        json.dumps({"source": "data/map/parcel_names.csv",
                    "sha256": hashlib.sha256(PARCEL_NAMES.read_bytes()).hexdigest(),
                    "parcels": len(claims),
                    "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S")},
                   ensure_ascii=False, indent=1),
        encoding="utf-8")

    # 2) 调色板 + 清单
    write_palette(claims)

    # 3) 体检
    rep = audit(claims, raw, id_size, canvas)

    # 4) 一地一色
    if not args.no_visual:
        vw = args.visual_width
        vh = round(canvas[1] * vw / canvas[0])
        vis = draw_parcels(claims, (vw, vh), canvas, colorize=True)
        vis.save(OUT_VISUAL / "parcel_id_visual.png", optimize=True)
        print(f"visual {vw}x{vh}  {(OUT_VISUAL / 'parcel_id_visual.png').stat().st_size/1e6:.2f} MB")

        view, esize = extent_view(claims, canvas)
        ext = draw_parcels(claims, esize, canvas, colorize=True, view=view)
        ext.save(OUT_VISUAL / "parcel_id_visual_extent_plain.png", optimize=True)
        if not args.no_labels:
            draw_labels(ext, claims, view, canvas)
        ext.save(OUT_VISUAL / "parcel_id_visual_extent.png", optimize=True)
        print(f"extent {esize[0]}x{esize[1]}  "
              f"{(OUT_VISUAL / 'parcel_id_visual_extent.png').stat().st_size/1e6:.2f} MB")

        if not args.no_canvas_1x:
            c1 = draw_parcels(claims, canvas, canvas, colorize=True)
            c1.save(OUT_VISUAL / "parcel_id_visual_1x.png", optimize=True)
            print(f"canvas1x {canvas[0]}x{canvas[1]}  "
                  f"{(OUT_VISUAL / 'parcel_id_visual_1x.png').stat().st_size/1e6:.2f} MB")

    # 5) 报告
    add = []
    add.append("# 地块 ID 图烘焙体检\n")
    add.append(f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    add.append(f"源: data/map/borders.json  canvas={canvas[0]}x{canvas[1]}  id={id_size[0]}x{id_size[1]}"
               f"  缩放={rep['scale']:.6f}")
    add.append(f"地块数: {rep['parcels']}   id: p{rep['ids_min']:04d}..p{rep['ids_max']:04d}  "
               f"有位图的 id: {rep['ids_present']}")
    add.append(f"编号空洞(退役): {', '.join('p%04d' % i for i in rep['ids_missing']) or '无'}")
    add.append(f"栅格覆盖: {rep['covered_px']} px = {rep['coverage_pct']:.2f}% of id map")
    add.append("")
    add.append("## 1. 面积比（栅格像素 / 矢量面积×缩放²）")
    add.append("小块 +1 px 边缘膨胀会让比值偏大几个百分点，属正常；偏差 >10% 或 <0.8 才是问题。")
    add.append("| 地块 | 名称 | 面积比 | 矢量 px² | 栅格 px | 边缘效应 |")
    add.append("|---|---|---:|---:|---:|---:|")
    for r in sorted(rep["rows"], key=lambda r: -abs(r["ratio"] - 1))[:12]:
        add.append(f"| p{r['pid']:04d} | {r['name'] or '-'} | {r['ratio']:.3f} | {r['vec_px']:.0f} | "
                   f"{r['got_px']} | {r['edge_share']*100:.1f}% |")
    add.append("")
    if rep["shrunk"]:
        add.append("### 被别的块压掉的（面积比 <0.8）")
        for tid in rep["shrunk"]:
            name = next(c.get("name", "") for c in claims if pid_of(c) == tid)
            add.append(f"- p{tid:04d} {name}: 只剩 {next(r['ratio'] for r in rep['rows'] if r['pid']==tid):.3f}")
            for n, pid, nm in rep["covered_by"].get(tid, []):
                add.append(f"    - 被 p{pid:04d} {nm} 压 {n} px（1024 探针）")
        add.append("")
    add.append("## 2. 种子点归属（应等于自己的 id）")
    bad_seed = [s for s in rep["seed_check"] if s[0] != s[1]]
    add.append(f"检查 {len(rep['seed_check'])} 块，异常 {len(bad_seed)} 块")
    for pid, at, name in bad_seed:
        add.append(f"- p{pid:04d} {name}: 种子点落在 {at}（0 或别的地块）")
    add.append("")
    add.append("## 3. 洞")
    bad_hole = [x for x in rep["holes"] if x[2] == x[0]]
    add.append(f"洞 {len(rep['holes'])} 个；洞心仍是自己的 {len(bad_hole)} 个；"
               f"洞里是空的 {len(rep['holes_unfilled'])} 个（显示为纸色）")
    for pid, hi, name in rep["holes_unfilled"]:
        add.append(f"- p{pid:04d} {name or '-'} 第 {hi} 个洞：空（未建模 / 可能漏画）")
    for pid, hi, val in bad_hole:
        add.append(f"- p{pid:04d} 第 {hi} 个洞心仍是自己")
    add.append("")
    add.append("## 4. 重叠（1024 宽低分辨率逐块累加，>1 即有画重）")
    ov = rep["overlap"]
    add.append(f"重叠像素 {ov['overlap_px']} / {ov['probe_size'][0]*ov['probe_size'][1]} = "
               f"{ov['overlap_pct']:.3f}%  最大叠层 {ov['max_stack']}")
    add.append("")
    add.append(f"总耗时 {time.time()-t0:.1f}s")
    rep_path = OUT_VISUAL / "parcel_bake_report.txt"
    rep_path.write_text("\n".join(add), encoding="utf-8")
    print(f"report {rep_path}")
    print(f"DONE {time.time()-t0:.1f}s parcels={rep['parcels']} coverage={rep['coverage_pct']:.2f}% "
          f"overlap={ov['overlap_pct']:.3f}% bad_seed={len(bad_seed)} bad_hole={len(bad_hole)} "
          f"shrunk={len(rep['shrunk'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
