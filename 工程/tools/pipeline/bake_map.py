#!/usr/bin/env python3
"""Bake the Godot map viewer assets from data/map/.

Outputs (src/ZhanGuo.Game/assets/map/):
  nation_id_8192.png.bin   R8 grayscale PNG bytes, 8192 x 7660
  nation_id_4096.png.bin   R8 grayscale PNG bytes, 4096 x 3830 (hover / low spec)
  palette.txt              256 x 1 RGBA palette (JSON)
  nation_borders.txt       national border polylines (JSON)
  block_borders.txt        all 272 hand-drawn edges, optional layer (JSON)
  nation_stats.txt         per-nation faces / area / city counts (JSON)
  map_meta.txt             canvas, sizes, nation index, source hash (JSON)

Design: the fill is an ID bitmap (one byte per pixel); colors live in the
palette. Borders are vector polylines, classified from the 272 edges by
sampling the nation ID on both sides. See docs/3-工程/36-地图位图方案.md.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "data" / "map"
DST = ROOT / "工程" / "src" / "ZhanGuo.Game" / "assets" / "map"
LOG = ROOT / "工程" / "tools" / "_map_bake.log"

CANVAS = (9101, 8509)
ID_SIZES = [(8192, 7660), (4096, 3830)]
FACE_SIZE = (4096, 3830)
BORDER_SHADE_SIZE = (4096, 3830)      # 4096 下 8 px 膨胀 ≈ 17.8 世界像素，对齐网页 9*dpr 屏幕像素量级
BORDER_SHADE_FADE_PX = 8


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scale_ring(ring, sx, sy):
    return [(round(p[0] * sx), round(p[1] * sy)) for p in ring]


def inside_face(face, x, y):
    """Even-odd point test with holes; sufficient for validation."""
    def inside_ring(ring):
        inside = False
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i]
            x2, y2 = ring[(i + 1) % n]
            if (y1 > y) != (y2 > y):
                xin = (x2 - x1) * (y - y1) / (y2 - y1) + x1
                if x < xin:
                    inside = not inside
        return inside

    if not inside_ring(face.get("ring", [])):
        return False
    for hole in face.get("holes", []):
        if inside_ring(hole):
            return False
    return True


def representative_point(face):
    ring = face.get("ring", [])
    if len(ring) < 3:
        return None
    # area-weighted centroid
    a = cx = cy = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        cross = x1 * y2 - x2 * y1
        a += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(a) > 1e-9:
        cx /= 3.0 * a
        cy /= 3.0 * a
        if inside_face(face, cx, cy):
            return (cx, cy)
    # fallback: edge midpoint, nudged toward the ring interior
    sign = 1.0 if a > 0 else -1.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 1e-9:
            continue
        nx, ny = -dy / ln * sign, dx / ln * sign
        for k in (3.0, 6.0, 12.0):
            tx, ty = mx + nx * k, my + ny * k
            if inside_face(face, tx, ty):
                return (tx, ty)
    return None


def rasterize(faces, nation_index, size):
    sw, sh = size
    sx, sy = sw / CANVAS[0], sh / CANVAS[1]
    img = Image.new("L", (sw, sh), 0)
    draw = ImageDraw.Draw(img)
    for face in sorted(faces, key=lambda f: f.get("area", 0), reverse=True):
        nid = nation_index.get(face.get("nation") or "", 0)
        ring = scale_ring(face.get("ring", []), sx, sy)
        if len(ring) >= 3:
            draw.polygon(ring, fill=nid)
        for hole in face.get("holes", []):
            hp = scale_ring(hole, sx, sy)
            if len(hp) >= 3:
                draw.polygon(hp, fill=0)
    return img


def rasterize_faces(faces, size):
    """RGB8 face-id raster (1..289): R = id & 255, G = id >> 8 (Godot has no R16).
    Long-range hit-test / exact block selection / faction tint lookup."""
    sw, sh = size
    sx, sy = sw / CANVAS[0], sh / CANVAS[1]
    img = Image.new("RGB", (sw, sh), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    face_no = {id(face): i for i, face in enumerate(faces, start=1)}
    for face in sorted(faces, key=lambda f: f.get("area", 0), reverse=True):
        fid = face_no[id(face)]
        fill = (fid & 255, fid >> 8, 0)
        ring = scale_ring(face.get("ring", []), sx, sy)
        if len(ring) >= 3:
            draw.polygon(ring, fill=fill)
        for hole in face.get("holes", []):
            hp = scale_ring(hole, sx, sy)
            if len(hp) >= 3:
                draw.polygon(hp, fill=(0, 0, 0))
    return img


def png_bytes(img: Image) -> bytes:
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def sample_nation(img, x, y):
    sw, sh = img.size
    px = min(sw - 1, max(0, int(round(x * sw / CANVAS[0]))))
    py = min(sh - 1, max(0, int(round(y * sh / CANVAS[1]))))
    return img.getpixel((px, py))


def sample_face_id(img, x, y):
    """RGB8 face raster -> face id (R = low byte, G = high byte)."""
    p = sample_nation(img, x, y)
    return (p[0] & 255) + (p[1] & 255) * 256


def faction_color(base_hex, name):
    """Port of 舆图.html factionColor: hue-shift the nation color by a name hash."""
    import colorsys
    base = (base_hex or "#7a6248").strip().lstrip("#")
    if len(base) == 8:
        base = base[:6]
    if len(base) != 6:
        base = "7a6248"
    r = int(base[0:2], 16) / 255
    g = int(base[2:4], 16) / 255
    b = int(base[4:6], 16) / 255
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    dh = ((h % 25) - 12) * 1.0                       # -12° ~ +12°
    mx, mn = max(r, g, b), min(r, g, b)
    ll = (mx + mn) / 2
    ss = 0.0
    hh = 0.0
    if mx != mn:
        d = mx - mn
        ss = d / (2 - mx - mn) if ll > 0.5 else d / (mx + mn)
        if mx == r:
            hh = (g - b) / d + (6 if g < b else 0)
        elif mx == g:
            hh = (b - r) / d + 2
        else:
            hh = (r - g) / d + 4
        hh *= 60
    hh = (hh + dh) % 360
    ss = min(1.0, ss * 1.15 + 0.06)
    ll = min(0.85, ll + 0.06)
    rr, gg, bb = colorsys.hls_to_rgb(hh / 360, ll, ss)
    to = lambda v: round(v * 255)
    return f"#{to(rr):02X}{to(gg):02X}{to(bb):02X}"

def _rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    den = dx * dx + dy * dy
    idx, dmax = -1, 0.0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        if den < 1e-12:
            d = math.hypot(p[0] - a[0], p[1] - a[1])
        else:
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / den))
            d = math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return _rdp(pts[:idx + 1], eps)[:-1] + _rdp(pts[idx:], eps)
    return [a, b]


def _chaikin(pts):
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(len(pts) - 1):
        p, q = pts[i], pts[i + 1]
        out.append((p[0] * 0.75 + q[0] * 0.25, p[1] * 0.75 + q[1] * 0.25))
        out.append((p[0] * 0.25 + q[0] * 0.75, p[1] * 0.25 + q[1] * 0.75))
    out.append(pts[-1])
    return out


def contour_national_borders(id_img, canvas=CANVAS, eps=1.0, pair_key="nat"):
    """Trace national borders directly from the R8 fill map.

    This is the only source that is guaranteed to match what the player sees:
    no face-ring flylines, no gaps where a river crosses, no missing frontier.
    Unit pixel edges are chained, RDP-simplified and Chaikin-smoothed.
    Each polyline keeps one nation pair (nat=[a,b], 0 = unmodeled/sea side) so
    the viewer can color borders per nation. Chains never merge across a pair
    change, so every polyline has exactly one pair.
    """
    arr = np.asarray(id_img)
    h = (arr[:, :-1] != arr[:, 1:]) & ((arr[:, :-1] > 0) | (arr[:, 1:] > 0))
    v = (arr[:-1, :] != arr[1:, :]) & ((arr[:-1, :] > 0) | (arr[1:, :] > 0))

    segs = []
    ys, xs = np.nonzero(h)
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(arr[y, x]), int(arr[y, x + 1])
        segs.append((2 * x + 1, 2 * y - 1, 2 * x + 1, 2 * y + 1, min(a, b), max(a, b)))
    ys, xs = np.nonzero(v)
    for y, x in zip(ys.tolist(), xs.tolist()):
        a, b = int(arr[y, x]), int(arr[y + 1, x])
        segs.append((2 * x - 1, 2 * y + 1, 2 * x + 1, 2 * y + 1, min(a, b), max(a, b)))

    adj = defaultdict(list)
    for i, (x0, y0, x1, y1, na, nb) in enumerate(segs):
        ka, kb = (x0, y0), (x1, y1)
        adj[ka].append((kb, i))
        adj[kb].append((ka, i))

    used = [False] * len(segs)
    raw = []
    for i, (x0, y0, x1, y1, na, nb) in enumerate(segs):
        if used[i]:
            continue
        used[i] = True
        pair = (na, nb)
        path = [(x0 / 2.0, y0 / 2.0), (x1 / 2.0, y1 / 2.0)]
        start, cur = (x0, y0), (x1, y1)
        while True:
            nxt = None
            for key, j in adj[cur]:
                if not used[j] and (segs[j][4], segs[j][5]) == pair:
                    nxt = (key, j)
                    break
            if nxt is None:
                break
            key, j = nxt
            used[j] = True
            path.append((key[0] / 2.0, key[1] / 2.0))
            cur = key
            if cur == start:
                break
        if len(path) >= 2:
            raw.append((pair, path))

    sx, sy = canvas[0] / arr.shape[1], canvas[1] / arr.shape[0]
    lines = []
    for (na, nb), pts in raw:
        simp = _chaikin(_rdp(pts, eps))
        lines.append({
            pair_key: [na, nb],
            "pts": [[round(x * sx, 2), round(y * sy, 2)] for x, y in simp],
        })
    return lines, len(segs)


def _polyline_len(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
               for i in range(len(pts) - 1))


def stitch_borders(lines, max_gap=20.0, min_len=8.0):
    """同国对的碎段在 max_gap 内首尾相接，再接不上的短段直接丢弃。

    栅格化的国界在河边、尖角处会断成一两像素的小段；这些段单独绘制就是散点。
    接续只在同一国对内部进行，三岔口不会被错误连起来。
    """
    groups = {}
    for line in lines:
        pair = tuple(line.get("nat") or (0, 0))
        pts = [list(p) for p in line.get("pts") or []]
        if len(pts) >= 2:
            groups.setdefault(pair, []).append(pts)

    out = []
    for pair, paths in groups.items():
        while len(paths) > 1:
            best = None
            for i in range(len(paths)):
                for j in range(i + 1, len(paths)):
                    for ei in (0, -1):
                        for ej in (0, -1):
                            d = math.dist(paths[i][ei], paths[j][ej])
                            if d <= max_gap and (best is None or d < best[0]):
                                best = (d, i, j, ei, ej)
            if best is None:
                break
            _, i, j, ei, ej = best
            a = paths[i] if ei == 0 else paths[i][::-1]
            b = paths[j] if ej == -1 else paths[j][::-1]
            merged = a + b
            for k in sorted((i, j), reverse=True):
                paths.pop(k)
            paths.append(merged)
        for pts in paths:
            if _polyline_len(pts) >= min_len:
                out.append({"nat": list(pair), "pts": pts})
    return out


def bake_border_shade(border_lines, size=BORDER_SHADE_SIZE, fade_px=BORDER_SHADE_FADE_PX):
    """R8 shade: 0 at national border, ramps to 255 inward over ~fade_px."""
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    sx, sy = size[0] / CANVAS[0], size[1] / CANVAS[1]
    for line in border_lines:
        pts = [(x * sx, y * sy) for x, y in line.get("pts", [])]
        if len(pts) >= 2:
            draw.line(pts, fill=255, width=2)
    border = np.asarray(mask) > 0

    shade = np.full(border.shape, 255, dtype=np.uint8)
    shade[border] = 0
    cur = Image.fromarray((border.astype(np.uint8) * 255))
    for i in range(1, fade_px + 1):
        nxt = cur.filter(ImageFilter.MaxFilter(3))
        new = (np.asarray(nxt) > 0) & (np.asarray(cur) == 0)
        shade[new] = int(255 * i / fade_px)
        cur = nxt
    return Image.fromarray(shade)


def prepare_mountains(src: Path, dst: Path) -> int:
    """Drop the low-alpha haze that covers the whole sheet as a rectangle."""
    im = Image.open(src).convert("RGBA")
    arr = np.asarray(im).copy()
    a = arr[:, :, 3].astype(np.int16)
    a[a < 56] = 0
    arr[:, :, 3] = np.clip(a, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr, "RGBA")
    import io
    buf = io.BytesIO()
    try:
        out.save(buf, format="WEBP", lossless=True, quality=90, method=4)
    except Exception:
        out.save(buf, format="PNG", optimize=False)
    dst.write_bytes(buf.getvalue())
    return dst.stat().st_size


def main() -> int:
    t0 = time.time()
    DST.mkdir(parents=True, exist_ok=True)

    faces = load_json(SRC / "faces.json")["faces"]
    nations = load_json(SRC / "nations.json")["nations"]
    borders = load_json(SRC / "borders.json")
    nodes_path = SRC / "nodes.csv"

    canvas = borders.get("canvas") or list(CANVAS)
    if tuple(canvas) != CANVAS:
        raise SystemExit(f"canvas mismatch: borders={canvas} expected={CANVAS}")

    nation_index = {}
    colors = ["#00000000"]
    for i, n in enumerate(nations, start=1):
        nid = n["id"]
        nation_index[nid] = i
        color = (n.get("color") or "#7a6248").strip()
        if not color.startswith("#"):
            color = "#" + color
        if len(color) == 7:
            color += "FF"
        colors.append(color.upper())
    if len(colors) > 256:
        raise SystemExit(f"too many nations for R8 palette: {len(colors)}")
    while len(colors) < 256:
        colors.append("#00000000")

    # ---- rasterize ----
    full = rasterize(faces, nation_index, ID_SIZES[0])
    images = {ID_SIZES[0]: full}
    for size in ID_SIZES[1:]:
        images[size] = full.resize(size, Image.Resampling.NEAREST)

    for size, img in images.items():
        out = DST / f"nation_id_{size[0]}.png.bin"
        out.write_bytes(png_bytes(img))
        print(f"wrote {out.name} {img.size[0]}x{img.size[1]} {out.stat().st_size} bytes")

    # RGB8 face id map: exact block selection / faction tint lookup (not loaded by the viewer by default).
    face_img = rasterize_faces(faces, FACE_SIZE)
    face_out = DST / f"face_id_{FACE_SIZE[0]}.png.bin"
    face_out.write_bytes(png_bytes(face_img))
    print(f"wrote {face_out.name} {face_img.size[0]}x{face_img.size[1]} {face_out.stat().st_size} bytes")

    # ---- faction palette (512x1 RGBA8, column = face id; A = faction idx) + face->faction map ----
    nation_hex = {n["id"]: (n.get("color") or "#7a6248").strip() for n in nations}
    factions = []
    faction_idx = {}
    face_faction = [0] * len(faces)                  # 1-based face -> 1-based faction idx (0 = none)
    pal = ["#00000000"] * 512
    for i, face in enumerate(faces, start=1):
        fac = (face.get("faction") or "").strip()
        if not fac:
            continue
        if fac not in faction_idx:
            faction_idx[fac] = len(factions) + 1
            factions.append({"name": fac, "n": 0})
        fi = faction_idx[fac]
        factions[fi - 1]["n"] += 1
        face_faction[i - 1] = fi
        rgb = faction_color(nation_hex.get(face.get("nation") or "", "#7a6248"), fac)
        pal[i] = rgb + f"{fi:02X}"
    (DST / "faction_palette.txt").write_text(
        json.dumps({"colors": pal}, ensure_ascii=False), encoding="utf-8")
    (DST / "face_factions.txt").write_text(
        json.dumps({"factions": factions, "faceFaction": face_faction, "faces": len(faces)},
                   ensure_ascii=False), encoding="utf-8")
    print(f"wrote faction_palette.txt factions={len(factions)} tinted={sum(1 for v in face_faction if v)}")

    # ---- 势力轮廓：给"选中势力画虚线边框"用，直接由面图提取，与填色完全一致 ----
    face_arr = np.asarray(face_img).astype(np.int32)
    fid_map = face_arr[:, :, 0] + face_arr[:, :, 1] * 256
    lut = np.zeros(512, dtype=np.uint8)
    for i, fi in enumerate(face_faction):
        lut[i + 1] = fi           # 面号 1..n -> 势力号，0 = 无势力
    fac_map = lut[np.clip(fid_map, 0, 511)]
    fac_lines, fac_segments = contour_national_borders(Image.fromarray(fac_map), pair_key="fac")
    (DST / "faction_borders.txt").write_text(
        json.dumps({"version": 1, "canvas": list(CANVAS), "lines": fac_lines},
                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote faction_borders.txt lines={len(fac_lines)} segments={fac_segments}")

    # ---- validation: representative points ----
    bad = []
    skipped = 0
    reps = []
    for face in faces:
        p = representative_point(face)
        reps.append(p)
        if p is None:
            skipped += 1
            continue
        nid = nation_index.get(face.get("nation") or "", 0)
        got = sample_nation(full, p[0], p[1])
        if got != nid:
            bad.append((face.get("nation"), nid, got, round(p[0], 1), round(p[1], 1)))

    face_bad = []
    for i, face in enumerate(faces, start=1):
        p = reps[i - 1]
        if p is None:
            continue
        got = sample_face_id(face_img, p[0], p[1])
        if got != i:
            face_bad.append((i, face.get("nation"), got, round(p[0], 1), round(p[1], 1)))

    # ---- validation: area per nation ----
    hist = full.histogram()
    px_area = (CANVAS[0] * CANVAS[1]) / (ID_SIZES[0][0] * ID_SIZES[0][1])
    face_area = Counter()
    face_count = Counter()
    for f in faces:
        nid = nation_index.get(f.get("nation") or "", 0)
        face_area[nid] += f.get("area", 0)
        face_count[nid] += 1
    max_rel = 0.0
    area_rows = []
    for i in range(1, len(colors)):
        raster_area = hist[i] * px_area
        expected = face_area.get(i, 0)
        rel = abs(raster_area - expected) / expected if expected else (0 if raster_area == 0 else 1)
        max_rel = max(max_rel, rel)
        area_rows.append((i, raster_area, expected, rel))

    # ---- borders: directly from the fill ID map ----
    national_lines, national_segments = contour_national_borders(full, CANVAS)
    # 栅格化会在河边/尖角留下 1px 碎段，直接画出来就是散落的黑点；
    # 先按国对把近邻端点接回一条线（跨过河面），再丢掉纯噪声短段。
    national_lines = stitch_borders(national_lines, max_gap=20.0, min_len=8.0)
    land_national = internal_segments = 0
    face_segments = river_segments = 0
    kept_face = kept_river = 0
    bridges = 0
    national_json = {
        "version": 1,
        "canvas": list(CANVAS),
        "lines": national_lines,
    }
    (DST / "nation_borders.txt").write_text(
        json.dumps(national_json, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    block_json = {
        "version": 1,
        "canvas": list(CANVAS),
        "lines": [{"id": e.get("id", ""), "pts": e.get("pts", [])} for e in borders.get("edges", [])],
    }
    (DST / "block_borders.txt").write_text(
        json.dumps(block_json, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    # Inner shade: 0 at national borders, 255 inward. Color-independent; the fill shader
    # multiplies the palette color by it, producing a dark->light band on both sides.
    shade_img = bake_border_shade(national_lines)
    shade_out = DST / f"border_shade_{BORDER_SHADE_SIZE[0]}.png.bin"
    shade_out.write_bytes(png_bytes(shade_img))
    print(f"wrote {shade_out.name} {shade_img.size[0]}x{shade_img.size[1]} {shade_out.stat().st_size} bytes")

    # Mountain texture: drop the low-alpha full-sheet haze, then copy raw bytes.
    mount_src = SRC / "vector" / "mount.webp"
    if mount_src.exists():
        size = prepare_mountains(mount_src, DST / "mount.webp.bin")
        print(f"wrote mount.webp.bin {size} bytes")

    # ---- cities per nation ----
    city_counts = Counter()
    kind_counts = {i: Counter() for i in range(1, len(colors))}
    city_total = 0
    with nodes_path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            city_total += 1
            try:
                x, y = float(row["x"]), float(row["y"])
            except (KeyError, ValueError):
                continue
            nid = sample_nation(full, x, y)
            city_counts[nid] += 1
            if 1 <= nid < len(colors):
                kind_counts[nid][row.get("kind", "")] += 1

    bounds = {i: [math.inf, math.inf, -math.inf, -math.inf] for i in range(1, len(colors))}
    for f in faces:
        nid = nation_index.get(f.get("nation") or "", 0)
        if nid <= 0:
            continue
        for p in f.get("ring", []):
            x, y = p[0], p[1]
            b = bounds[nid]
            if x < b[0]: b[0] = x
            if y < b[1]: b[1] = y
            if x > b[2]: b[2] = x
            if y > b[3]: b[3] = y

    stats = []
    for i, n in enumerate(nations, start=1):
        b = bounds[i]
        bbox = [round(b[0]), round(b[1]), round(b[2]), round(b[3])] if b[0] != math.inf else [0, 0, 0, 0]
        stats.append({
            "id": n["id"],
            "name": n.get("name") or n["id"],
            "state": n.get("state") or "",
            "color": colors[i],
            "index": i,
            "faces": face_count.get(i, 0),
            "area": round(face_area.get(i, 0)),
            "bbox": bbox,
            "cities": city_counts.get(i, 0),
            "du": kind_counts[i].get("都", 0),
            "cheng": kind_counts[i].get("城", 0),
            "yi": kind_counts[i].get("邑", 0),
        })
    stats.sort(key=lambda x: x["index"])
    (DST / "nation_stats.txt").write_text(
        json.dumps({"nations": stats}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    (DST / "palette.txt").write_text(
        json.dumps({"size": 256, "colors": colors}, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    source_sha = hashlib.sha256()
    for name in ("faces.json", "borders.json", "nations.json", "nodes.csv"):
        source_sha.update((SRC / name).read_bytes())
    meta = {
        "version": 1,
        "canvas": list(CANVAS),
        "id_size": list(ID_SIZES[0]),
        "hover_size": list(ID_SIZES[1]),
        "face_id_size": list(FACE_SIZE),
        "faceChecks": len(face_bad),
        "borderShadeSize": list(BORDER_SHADE_SIZE),
        "borderSource": "id_contour",
        "contourSegments": national_segments,
        "contourLines": len(national_lines),
        "palette_size": 256,
        "nation_index": nation_index,
        "generatedAt": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "sourceSha": source_sha.hexdigest()[:16],
        "faces": len(faces),
        "cities": city_total,
        "nationalSegments": national_segments,
        "internalSegments": internal_segments,
        "nationalRuns": len(national_lines),
    }
    (DST / "map_meta.txt").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    # ---- report ----
    elapsed = time.time() - t0
    lines = [
        "=== map bake report ===",
        f"generated: {meta['generatedAt']}",
        f"canvas: {CANVAS[0]}x{CANVAS[1]}",
        f"id: {ID_SIZES[0][0]}x{ID_SIZES[0][1]} / hover: {ID_SIZES[1][0]}x{ID_SIZES[1][1]}",
        f"faces: {len(faces)}  nations: {len(nations)}  cities: {city_total}",
        f"face representative check: bad={len(bad)} skipped={skipped}",
        f"face id check: bad={len(face_bad)}",
        f"area max relative error: {max_rel:.4%}",
        f"border source: id_contour  segments={national_segments}  lines={len(national_lines)}",
        f"elapsed: {elapsed:.1f}s",
        "",
        "per-nation area:",
    ]
    for i, raster_area, expected, rel in area_rows:
        lines.append(f"  {i:2d} raster={raster_area:12.0f} expected={expected:12.0f} rel={rel:.4%}")
    if bad:
        lines.append("")
        lines.append("bad representative points:")
        for row in bad[:20]:
            lines.append(f"  {row}")
    if face_bad:
        lines.append("")
        lines.append("bad face-id points:")
        for row in face_bad[:20]:
            lines.append(f"  {row}")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"bake ok: faces={len(faces)} bad={len(bad)} skipped={skipped} faceBad={len(face_bad)} "
          f"areaMaxRel={max_rel:.2%} contourSegments={national_segments} "
          f"contourLines={len(national_lines)} elapsed={elapsed:.1f}s")
    print(f"report: {LOG.relative_to(ROOT)}")
    return 0 if not bad and not face_bad and skipped == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
