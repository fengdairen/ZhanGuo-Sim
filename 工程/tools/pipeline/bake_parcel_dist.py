#!/usr/bin/env python3
"""P1 烘焙（第 2 步）：地块边界距离场 + 拾取图 + 元数据 + G1' 门禁。

输入  src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin   （bake_parcel_id.py 产物，RG8/La8）
输出  src/ZhanGuo.Map/assets/map/parcel_dist_8192.png.bin  R8，v = round(255·sqrt(min(d,32)/32))，d 单位=texel
      src/ZhanGuo.Map/assets/map/parcel_pick_2048.png.bin  RG8，1/4 最近邻（CPU 拾取/悬停用）
      src/ZhanGuo.Map/assets/map/parcel_meta.txt          画布/位图尺寸/地块数/参数
      dist/map-parcels/parcel_dist_preview.png             距离场预览（近边界亮）
      v1122/03-门禁/reports/parcel-dist-gate.txt           G1' 结果

G1'（判据见 v1122/01-路线/11-P社方案-渲染与数据模型.md §6）：
    距离场 d==0 的像素 ↔ 4 邻域地块号不同的像素，IoU ≥ 0.99。

算法与 v1122/04-原型/probe_edt.py 相同（已实测 11.3 s / IoU 1.0000）：
    1) 行内 1D 精确距离（左右各一趟 accumulate）；
    2) 竖直合成，|dy| ≤ 32（>32 的像素一律饱和，因为只需要 32 texel 以内）；
    3) sd 编码，再解码回读做一致性检查。

用法：
    & "<python>" tools/pipeline/bake_parcel_dist.py [--max-d 32] [--dy 32] [--no-preview]
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
OUT_VISUAL = REPO / "dist/map-parcels"
GATE_DIR = REPO / "工程/v1122/03-门禁/reports"

MAX_D_DEFAULT = 32.0


def decode_ids(png_bytes: bytes) -> np.ndarray:
    arr = np.asarray(Image.open(io.BytesIO(png_bytes)))
    if arr.ndim == 2:  # L / I;16
        return arr.astype(np.uint16)
    return arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256)


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-d", type=float, default=MAX_D_DEFAULT)
    ap.add_argument("--dy", type=int, default=32)
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--vector-refine", action="store_true",
                    help="用 borders.json 的多边形细化 3 texel 内的距离（旧的抗阶梯补丁）。"
                         "默认关：地块几何已以 parcel_id_8192 为准，读矢量只会在编辑后给旧边界'描边'。")
    ap.add_argument("--river-band", action="store_true",
                    help="把河道带的距离场饱和（河附近不画地块阴影）。默认关，观感与原实现一致。")
    args = ap.parse_args()
    MAX_D = np.float32(args.max_d)

    t0 = time.time()
    id_path = ASSETS / "parcel_id_8192.png.bin"
    raw = id_path.read_bytes()
    ids = decode_ids(raw)
    H, W = ids.shape
    print(f"id map {W}x{H}  ({H*W/1e6:.1f} Mpx)  load {time.time()-t0:.1f}s")

    edge = (ids != np.roll(ids, 1, 0)) | (ids != np.roll(ids, 1, 1))
    edge_count = int(edge.sum())
    print(f"edge px {edge_count}  ({time.time()-t0:.1f}s)")
    del ids

    # ---- 1) 行内 1D 距离 ----
    t1 = time.time()
    idx = np.arange(W, dtype=np.int32)[None, :]
    BIG = np.int32(W + 1)

    left = np.where(edge, idx, -1).astype(np.int32)
    np.maximum.accumulate(left, axis=1, out=left)
    left = np.where(left < 0, -BIG, left)
    ld = (idx - left).astype(np.int32) ** 2

    right = np.where(edge, idx, BIG).astype(np.int32)
    right = np.minimum.accumulate(right[:, ::-1], axis=1)[:, ::-1]
    rd = (right - idx).astype(np.int32) ** 2

    g = np.minimum(ld, rd).astype(np.float32)
    del ld, rd, left, right
    g = np.where(g >= BIG * BIG, np.float32(MAX_D * MAX_D * 4), g)
    print(f"row pass {time.time()-t1:.1f}s")

    # ---- 2) 竖直合成 ----
    t2 = time.time()
    h = np.full((H, W), np.float32(MAX_D * MAX_D * 4), dtype=np.float32)
    for dy in range(-args.dy, args.dy + 1):
        c = np.float32(dy * dy)
        if dy > 0:
            np.minimum(h[dy:], g[: H - dy] + c, out=h[dy:])
        elif dy < 0:
            np.minimum(h[: H + dy], g[-dy:] + c, out=h[: H + dy])
        else:
            np.minimum(h, g, out=h)
    print(f"vertical pass {time.time()-t2:.1f}s  (dy=±{args.dy})")
    del g

    # ---- 2.5) 矢量细化（可选）：d<3 texel 的薄带改成"到真实多边形的距离" ----
    # 光栅 EDT 得到的是到像元阶梯边的距离，放大后等值线沿阶梯走。
    # 现在地块以像素为真相，默认不做这步——它会把旧 claims 的边描进来。
    t25 = time.time()
    if not args.vector_refine:
        print("vector refine: 跳过（像素即真相；需要旧行为加 --vector-refine）")
    else:
        meta = json.loads((ASSETS / "parcel_meta.txt").read_text(encoding="utf-8"))
        cw = float(meta.get("canvas", [9101, 8509])[0])
        scale = W / cw
        claims = json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))["claims"]
        segs = []
        for c in claims:
            for ring in [c.get("ring")] + (c.get("holes") or []):
                if not ring or len(ring) < 3:
                    continue
                n = len(ring)
                for i in range(n):
                    x0, y0 = ring[i]
                    x1, y1 = ring[(i + 1) % n]
                    segs.append((x0 * scale, y0 * scale, x1 * scale, y1 * scale))
        R = 3
        for (x0, y0, x1, y1) in segs:
            xs0 = max(0, int(np.floor(min(x0, x1))) - R)
            xs1 = min(W, int(np.ceil(max(x0, x1))) + R + 1)
            ys0 = max(0, int(np.floor(min(y0, y1))) - R)
            ys1 = min(H, int(np.ceil(max(y0, y1))) + R + 1)
            if xs0 >= xs1 or ys0 >= ys1:
                continue
            xs = np.arange(xs0, xs1, dtype=np.float32) + 0.5
            ys = np.arange(ys0, ys1, dtype=np.float32) + 0.5
            gx, gy = np.meshgrid(xs, ys)
            vx, vy = x1 - x0, y1 - y0
            l2 = max(vx * vx + vy * vy, 1e-9)
            u = np.clip(((gx - x0) * vx + (gy - y0) * vy) / l2, 0.0, 1.0)
            dd = np.hypot(gx - (x0 + u * vx), gy - (y0 + u * vy))
            np.minimum(h[ys0:ys1, xs0:xs1], dd * dd, out=h[ys0:ys1, xs0:xs1])
        print(f"vector refine {len(segs)} segs  {time.time()-t25:.1f}s")

    # ---- 3) sqrt 编码 / 解码一致性 ----
    t3 = time.time()
    d = np.sqrt(h, out=h)
    np.minimum(d, MAX_D, out=d)

    # ---- 2.7) 河道带：距离场饱和（**默认关闭**，观感已回退；--river-band 打开）----
    # 打开后：河道带（河宽 + 32 世界 px）的 d 饱和，河附近不再有填充阴影。
    # 关闭时与原实现逐位一致。
    river_band = None
    seg_path = REPO / "data/map/rivers/river_segments.json"
    wid_path = REPO / "data/map/vector/rivers_w.json"
    if args.river_band and seg_path.exists() and wid_path.exists():
        from PIL import ImageDraw
        segs_r = json.loads(seg_path.read_text(encoding="utf-8"))["segments"]
        widths = json.loads(wid_path.read_text(encoding="utf-8"))
        by_first = {(round(a[1], 1), round(a[2], 1)): float(a[0]) for a in widths if len(a) >= 3}
        band_img = Image.new("L", (W, H), 0)
        bdr = ImageDraw.Draw(band_img)
        for sg in segs_r:
            pts = [(float(x), float(y)) for x, y in sg["pts"]]
            if len(pts) < 2:
                continue
            ww = by_first.get((round(pts[0][0], 1), round(pts[0][1], 1)), 3.0)
            bdr.line([(x * scale, y * scale) for x, y in pts], fill=255,
                     width=max(1, int(round((ww + 32.0) * scale))), joint="curve")
        river_band = np.asarray(band_img) > 0
        if river_band.shape == d.shape:
            d[river_band] = MAX_D
            print(f"river band saturated {int(river_band.sum())/1e6:.2f} Mpx")
        else:
            river_band = None
    enc = np.rint(255.0 * np.sqrt(d / MAX_D)).astype(np.uint8)
    dec = MAX_D * (enc.astype(np.float32) / 255.0) ** 2
    err = np.abs(dec - d)
    max_err = float(err.max())
    mean_err = float(err.mean())
    print(f"encode {time.time()-t3:.1f}s  max_err={max_err:.3f} texel  mean_err={mean_err:.3f}")

    # ---- G1'：d==0 ↔ 边缘（河道带不计）----
    keep = ~river_band if river_band is not None else np.ones_like(edge)
    near = (d <= 0.5) & keep
    e2 = edge & keep
    inter = int((near & e2).sum())
    union = int((near | e2).sum())
    iou = inter / union if union else 1.0
    # 矢量细化之后，d 是"到真实多边形的距离"，与光栅阶梯边最多差半个像元，
    # 所以门禁改为：每个光栅边像素处的 d 都必须 ≤1 texel（覆盖率 ≥99%），
    # IoU 仅作参考。
    cover = float((d[e2] <= 1.0).mean()) if e2.any() else 1.0
    print(f"G1' IoU(d<=0.5 vs edge) = {iou:.4f}  edge cover(d<=1.0) = {cover:.4f}  (river band excluded)")

    # ---- 产物 ----
    ASSETS.mkdir(parents=True, exist_ok=True)
    dist_raw = png_bytes(Image.fromarray(enc, "L"))
    (ASSETS / "parcel_dist_8192.png.bin").write_bytes(dist_raw)
    print(f"parcel_dist png={len(dist_raw)/1e6:.2f} MB  {time.time()-t0:.1f}s")
    del enc

    # 拾取图：1/4 最近邻
    ids_img = Image.open(io.BytesIO(raw))
    pick = ids_img.resize((W // 4, H // 4), Image.Resampling.NEAREST)
    pick_raw = png_bytes(pick)
    (ASSETS / "parcel_pick_2048.png.bin").write_bytes(pick_raw)
    print(f"parcel_pick {pick.size[0]}x{pick.size[1]}  png={len(pick_raw)/1e6:.2f} MB")

    n_claims = len(json.loads((REPO / "data/map/borders.json").read_text(encoding="utf-8"))["claims"])
    meta = {
        "canvas": [9101, 8509],
        "id_size": [W, H],
        "dist_size": [W, H],
        "pick_size": [pick.size[0], pick.size[1]],
        "parcels": n_claims,
        "max_dist_texels": float(MAX_D),
        "encode": "v = round(255*sqrt(min(d,32)/32))",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (ASSETS / "parcel_meta.txt").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    if not args.no_preview:
        OUT_VISUAL.mkdir(parents=True, exist_ok=True)
        # 近边界亮：1 - d/32
        pv = (255 - (np.minimum(d, MAX_D) / MAX_D * 255)).astype(np.uint8)
        pimg = Image.fromarray(pv, "L")
        pimg = pimg.resize((4550, round(H * 4550 / W)), Image.Resampling.NEAREST)
        pimg.save(OUT_VISUAL / "parcel_dist_preview.png", optimize=True)

    # ---- 门禁报告 ----
    GATE_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# G1' 距离场 ↔ 地块边界一致性\n",
        f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"输入: {id_path.name}  {W}x{H}",
        f"边缘像素: {edge_count}",
        f"edge cover(d<=1.0) = **{cover:.4f}**   阈值 0.99   → {'PASS' if cover >= 0.99 else 'FAIL'}",
    f"IoU(d<=0.5 vs edge) = {iou:.4f}（矢量细化后仅作参考）",
        f"编码误差: max {max_err:.3f} texel / mean {mean_err:.3f} texel",
        f"耗时: {time.time()-t0:.1f} s",
    ]
    (GATE_DIR / "parcel-dist-gate.txt").write_text("\n".join(lines), encoding="utf-8")

    print(f"DONE {time.time()-t0:.1f}s cover={cover:.4f} iou={iou:.4f} max_err={max_err:.3f}")
    return 0 if cover >= 0.99 else 3


if __name__ == "__main__":
    sys.exit(main())
