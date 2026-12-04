#!/usr/bin/env python3
"""P1 烘焙（第 3 步）：临时归属表 —— 用旧 289 面的国号按"像素多数"回填到地块。

⚠️ 这是 P0 认领完成前的**临时数据**，只为让 P2 渲染有国色可看/可验；
   真实的 `parcel_owners.csv` 应由地块认领（按城/刷子/分组）产生，届时整表重写。

输入  data/map/borders.json                        claims（id/ring/holes）
      src/ZhanGuo.Game/assets/map/nation_id_4096.png.bin  旧 289 面烘出的国号 R8
      src/ZhanGuo.Game/assets/map/map_meta.txt             nation_index（国 id → 国号）
      data/map/nations.json                                id/name/state/color
输出  src/ZhanGuo.Map/assets/map/parcel_owners.csv   parcel_id,nation_index,nation_id,faction,since,source,share
      src/ZhanGuo.Map/assets/map/nations.txt          { nations: [{index,id,name,state,color}] }
      dist/map-parcels/parcel_owners_report.txt       归属分布 / 无主地块

用法：
    & "<python>" tools/pipeline/derive_parcel_owners.py
"""

from __future__ import annotations

import io
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from palette import faction_color  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "工程" / "src/ZhanGuo.Map/assets/map"
BORDERS = REPO / "data/map/borders.json"
LEGACY_ID = REPO / "工程" / "src/ZhanGuo.Game/assets/map/nation_id_4096.png.bin"
LEGACY_META = REPO / "工程" / "src/ZhanGuo.Game/assets/map/map_meta.txt"
NATIONS = REPO / "data/map/nations.json"
OUT_REPORT = REPO / "dist/map-parcels/parcel_owners_report.txt"

RES = 4096  # 归属回填用 4096 分辨率（旧国号图就是这个尺寸）

# 权威归属表（地块归属控制台写入 data/map/parcel_owners.csv；存在就以它为准）
AUTHORITATIVE = REPO / "data" / "map" / "parcel_owners.csv"


def _ring_centroid(ring):
    """多边形质心 + 面积（shoelace）；退化时回退外接框中心。"""
    a = 0.0
    cx = 0.0
    cy = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a *= 0.5
    if abs(a) < 1e-6:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return 0.0, (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return abs(a), cx / (6 * a), cy / (6 * a)


def _shade(hex_color: str, k: float) -> str:
    h = (hex_color or "#888888").lstrip("#")
    if len(h) != 6:
        return "#888888"
    c = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    c = [max(0, min(255, round(v + (255 - v) * k if k >= 0 else v * (1 + k)))) for v in c]
    return "#" + "".join(f"{v:02x}" for v in c)


def write_factions(claims, table, nations, index_of) -> None:
    """势力（家族/封君）：本质是半独立国家，有独立税收、上缴贡赋，无独立外交。

    产物：
      assets/map/faction_owners.csv   地块 → 势力 index
      assets/map/factions.txt         势力表（index/id/name/nation/color/tribute）
      assets/map/faction_centroids.csv 势力标注位置（面积加权质心）
    """
    import csv as _csv

    fac_path = REPO / "data/map/factions.json"
    raw = []
    if fac_path.exists():
        raw = json.loads(fac_path.read_text(encoding="utf-8")).get("factions") or []
    by_id = {f.get("id"): f for f in raw if f.get("id")}

    used = sorted({f for _, f in table.values() if f})
    nat_of = {f["id"]: f.get("nation", "") for f in raw if f.get("id")}
    for fid in used:
        if fid not in nat_of:
            nat_of[fid] = table and next((n for n, f in table.values() if f == fid), "")

    # 颜色：同国同色系，按该国势力顺序调深浅
    per_nation_seen: dict[str, int] = {}
    index_of_fac: dict[str, int] = {}
    doc = []
    for fid in sorted(used):
        nat = nat_of.get(fid, "")
        k = per_nation_seen.get(nat, 0)
        per_nation_seen[nat] = k + 1
        ncolor = next((n.get("color", "#888888") for n in nations if n["id"] == nat), "#888888")
        info = by_id.get(fid, {})
        idx = len(doc) + 1
        index_of_fac[fid] = idx
        doc.append({
            "index": idx,
            "id": fid,
            "name": info.get("name") or fid,
            "nation": nat,
            "nation_index": index_of.get(nat, 0),
            "tribute": info.get("tribute", 0.3),
            "color": faction_color(ncolor, k),
        })

    ASSETS.mkdir(parents=True, exist_ok=True)
    with (ASSETS / "faction_owners.csv").open("w", encoding="utf-8", newline="") as f:
        f.write("parcel_id,faction_index,faction_id,nation_index\n")
        for c in claims:
            cid = str(c["id"])
            nat, fac = table.get(cid, ("", ""))
            idx = index_of_fac.get(fac, 0)
            f.write(f"{int(cid.lstrip('pP'))},{idx},{fac},{index_of.get(nat, 0)}\n")

    (ASSETS / "factions.txt").write_text(
        json.dumps({"factions": doc}, ensure_ascii=False, indent=1), encoding="utf-8")

    # 质心
    acc: dict[str, list[float]] = {}
    for c in claims:
        cid = str(c["id"])
        fac = table.get(cid, ("", ""))[1]
        if not fac or not c.get("ring"):
            continue
        area, cx, cy = _ring_centroid(c["ring"])
        if area <= 0:
            continue
        e = acc.setdefault(fac, [0.0, 0.0, 0.0])
        e[0] += area; e[1] += cx * area; e[2] += cy * area
    with (ASSETS / "faction_centroids.csv").open("w", encoding="utf-8", newline="") as f:
        f.write("faction_index,faction_id,name,nation,area,cx,cy\n")
        for fid, (area, sx, sy) in sorted(acc.items(), key=lambda kv: -kv[1][0]):
            idx = index_of_fac.get(fid, 0)
            if not idx:
                continue
            name = next((d["name"] for d in doc if d["id"] == fid), fid)
            f.write(f"{idx},{fid},{name},{nat_of.get(fid,'')},{area:.1f},{sx/area:.2f},{sy/area:.2f}\n")
    print(f"factions {len(doc)} used={len(used)} centroids={len(acc)}")


def write_national_mask() -> None:
    """烘焙"国界掩码"：相邻 texel 归属不同（且都不是无主/海）的边上标 255。

    放大后 shader 只需查这张表来决定"这是国界还是地块线"，
    不再靠跨边采样猜邻国（窄地块、尖角处会跳过头，导致国界线不生成）。
    """
    id_path = ASSETS / "parcel_id_8192.png.bin"
    own_path = ASSETS / "parcel_owners.csv"
    if not id_path.exists() or not own_path.exists():
        print("national_mask skipped（缺 id 图或归属表）")
        return

    arr = np.asarray(Image.open(io.BytesIO(id_path.read_bytes())))
    ids = (arr.astype(np.uint16) if arr.ndim == 2
           else arr[:, :, 0].astype(np.uint16) + arr[:, :, 1].astype(np.uint16) * np.uint16(256))
    h, w = ids.shape

    lut = np.zeros(256, dtype=np.uint8)
    with own_path.open(encoding="utf-8-sig", newline="") as fh:
        import csv as _csv
        for r in _csv.DictReader(fh):
            pid = int(str(r["parcel_id"]).lstrip("pP"))
            idx = int(r["nation_index"])
            if 0 <= idx < 256:
                lut[pid & 0xFF] = np.uint8(idx) if pid < 256 else lut[pid & 0xFF]

    # 只支持 0..255 的索引表（P 社方案本来就是 8 位国号）
    owner = lut[np.clip(ids, 0, 255)]
    o = owner.astype(np.int16)
    mask = np.zeros((h, w), dtype=bool)

    a = o[:, :-1]
    b = o[:, 1:]
    d = (a > 0) & (b > 0) & (a != b)
    mask[:, :-1] |= d
    mask[:, 1:] |= d

    a2 = o[:-1, :]
    b2 = o[1:, :]
    d2 = (a2 > 0) & (b2 > 0) & (a2 != b2)
    mask[:-1, :] |= d2
    mask[1:, :] |= d2

    out = (mask * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out, "L").save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    (ASSETS / "parcel_national_8192.png.bin").write_bytes(raw)
    print(f"national_mask {w}x{h} png={len(raw)/1e6:.2f} MB edge={int(mask.sum())}")


def write_nation_centroids(claims, table, nations, index_of) -> None:
    """按地块面积加权算各国质心，写 assets/map/nation_centroids.csv（国名标注用）。

    归属一改这里就跟着更新——国名要落在该国领土的重心上，不能写死。
    """
    acc: dict[str, list[float]] = {}
    for c in claims:
        cid = str(c["id"])
        nat = table.get(cid, ("", ""))[0]
        if not nat or not c.get("ring"):
            continue
        area, cx, cy = _ring_centroid(c["ring"])
        if area <= 0:
            continue
        e = acc.setdefault(nat, [0.0, 0.0, 0.0])
        e[0] += area
        e[1] += cx * area
        e[2] += cy * area

    by_id = {n["id"]: n for n in nations}
    ASSETS.mkdir(parents=True, exist_ok=True)
    with (ASSETS / "nation_centroids.csv").open("w", encoding="utf-8", newline="") as f:
        f.write("nation_index,nation_id,name,area,cx,cy\n")
        for nat, (area, sx, sy) in sorted(acc.items(), key=lambda kv: -kv[1][0]):
            idx = index_of.get(nat, 0)
            if not idx:
                continue
            name = (by_id.get(nat) or {}).get("name") or nat
            f.write(f"{idx},{nat},{name},{area:.1f},{sx/area:.2f},{sy/area:.2f}\n")
    print(f"centroids {len(acc)} nations → assets/map/nation_centroids.csv")


def from_authoritative(claims, index_of, nations) -> int:
    """读 data/map/parcel_owners.csv（parcel_id,nation,faction）→ 写运行时表。"""
    import csv

    by_id = {n["id"]: n for n in nations}
    table = {}
    with AUTHORITATIVE.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            pid = (r.get("parcel_id") or "").strip()
            nat = (r.get("nation") or "").strip()
            if pid and nat:
                table[pid] = (nat, (r.get("faction") or "").strip())

    rows = []
    counts: Counter[int] = Counter()
    missing = 0
    for c in claims:
        cid = str(c["id"])
        pid = int(cid.lstrip("pP"))
        nat, fac = table.get(cid, ("", ""))
        idx = index_of.get(nat, 0)
        if nat and idx == 0:
            missing += 1
        rows.append((pid, idx, nat or "无主", fac, "BC390", "console", 1.0 if nat else 0.0))
        if idx:
            counts[idx] += 1

    ASSETS.mkdir(parents=True, exist_ok=True)
    with (ASSETS / "parcel_owners.csv").open("w", encoding="utf-8", newline="") as f:
        f.write("parcel_id,nation_index,nation_id,faction,since,source,share\n")
        for r in sorted(rows):
            f.write(",".join(str(v) for v in r) + "\n")

    write_nation_centroids(claims, table, nations, index_of)
    write_national_mask()
    write_factions(claims, table, nations, index_of)

    # nations.txt 也要跟着写：颜色/名字改了而这里不写，游戏里就还是旧色
    nat_doc = {"nations": [
        {"index": index_of[n["id"]], "id": n["id"], "name": n["name"],
         "state": n.get("state", ""), "color": n.get("color", "#808080")}
        for n in sorted(nations, key=lambda n: index_of.get(n["id"], 999))
        if n["id"] in index_of
    ]}
    (ASSETS / "nations.txt").write_text(json.dumps(nat_doc, ensure_ascii=False, indent=1), encoding="utf-8")


    OUT_REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 地块归属（来源：data/map/parcel_owners.csv，地块归属控制台）\n",
        f"地块数: {len(claims)}  表里: {len(table)}  有主: {sum(1 for r in rows if r[1])}  "
        f"无主: {sum(1 for r in rows if not r[1])}",
        "",
        "| 国号 | 国 | 地块数 |",
        "|---:|---|---:|",
    ]
    for k, cnt in counts.most_common():
        n = by_id.get(next((i for i, v in index_of.items() if v == k), ""), None)
        lines.append(f"| {k} | {n['name'] if n else '?'} | {cnt} |")
    if missing:
        lines += ["", f"⚠ {missing} 个地块的 nation 在 nations.json 里找不到"]
    OUT_REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"owners(authoritative) {len(rows)} owned={sum(1 for r in rows if r[1])} "
          f"table={len(table)} report={OUT_REPORT}")
    return 0


def main() -> int:
    d = json.loads(BORDERS.read_text(encoding="utf-8"))
    all_claims = d.get("claims") or []
    # 只有旧的 289 面回填需要几何；权威表那条路只认 pixels + 归属表。
    # 注意别把 ring=[] 的「像素桩」滤掉——画新地块时新建的 claim 就是这种，
    # 滤掉的话它的归属/势力永远写不进运行时表（p0924 就是这么"烘焙不上"的）。
    claims = [c for c in all_claims if c.get("ring")]
    canvas = tuple(d.get("canvas") or (9101, 8509))
    w, h = RES, round(canvas[1] * RES / canvas[0])
    s = RES / canvas[0]

    legacy = np.asarray(Image.open(io.BytesIO(LEGACY_ID.read_bytes())))
    if legacy.shape != (h, w):
        legacy = np.asarray(Image.fromarray(legacy).resize((w, h), Image.Resampling.NEAREST))
    meta = json.loads(LEGACY_META.read_text(encoding="utf-8"))
    meta_index = dict(meta["nation_index"])      # 旧 289 面的编号；其中 20 个是旧编辑器的自动 id，已失效
    nations = json.loads(NATIONS.read_text(encoding="utf-8"))["nations"]
    # 现行国号 → 索引：按 nations.json 的顺序 1..N。前 9 个（鲁齐鲁魏韩赵秦越楚）
    # 与旧编号一致，其余接在后面，所以老存档的颜色不会跳。
    index_of = {n["id"]: i + 1 for i, n in enumerate(nations)}

    # 有权威表就以它为准（控制台写的就是它）；否则退回旧 289 面回填
    if AUTHORITATIVE.exists():
        return from_authoritative(all_claims, index_of, nations)

    by_index = {meta_index[n["id"]]: n for n in nations if n["id"] in meta_index}
    if len(by_index) != len(nations):
        missing = [n["id"] for n in nations if n["id"] not in meta_index]
        print("WARN nations missing from legacy index:", missing)

    rows = []
    counts: Counter[int] = Counter()
    unowned = []
    for c in claims:
        pid = int(str(c["id"]).lstrip("pP"))
        m = Image.new("1", (w, h), 0)
        dr = ImageDraw.Draw(m)
        dr.polygon([(round(x * s), round(y * s)) for x, y in c["ring"]], fill=1)
        for hole in c.get("holes") or []:
            if len(hole) >= 3:
                dr.polygon([(round(x * s), round(y * s)) for x, y in hole], fill=0)
        mask = np.asarray(m, dtype=bool)
        vals = legacy[mask]
        if vals.size == 0:
            unowned.append((pid, c.get("name", ""), 0.0))
            rows.append((pid, 0, "无主", "", "BC390", "legacy-faces", 0.0))
            continue
        nz = vals[vals > 0]
        if nz.size == 0:
            unowned.append((pid, c.get("name", ""), 0.0))
            rows.append((pid, 0, "无主", "", "BC390", "legacy-faces", 0.0))
            continue
        uniq, cnt = np.unique(nz, return_counts=True)
        k = int(uniq[int(np.argmax(cnt))])
        share = float(cnt.max()) / float(vals.size)
        n = by_index.get(k)
        nation_id = n["id"] if n else ""
        rows.append((pid, k, nation_id, "", "BC390", "legacy-faces", round(share, 4)))
        counts[k] += 1
        if share < 0.5:
            unowned.append((pid, c.get("name", ""), share))

    ASSETS.mkdir(parents=True, exist_ok=True)
    with (ASSETS / "parcel_owners.csv").open("w", encoding="utf-8", newline="") as f:
        f.write("parcel_id,nation_index,nation_id,faction,since,source,share\n")
        for r in sorted(rows):
            f.write(",".join(str(v) for v in r) + "\n")

    nat_doc = {"nations": [
        {"index": index_of[n["id"]], "id": n["id"], "name": n["name"],
         "state": n.get("state", ""), "color": n.get("color", "#808080")}
        for n in sorted(nations, key=lambda n: index_of.get(n["id"], 999))
    ]}
    (ASSETS / "nations.txt").write_text(json.dumps(nat_doc, ensure_ascii=False, indent=1), encoding="utf-8")

    OUT_REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 地块归属（临时：旧 289 面按像素多数回填）\n",
        f"地块数: {len(claims)}  有主: {sum(1 for r in rows if r[1] > 0)}  "
        f"无主: {sum(1 for r in rows if r[1] == 0)}",
        "",
        "| 国号 | 国 | 地块数 |",
        "|---:|---|---:|",
    ]
    for k, cnt in counts.most_common():
        n = by_index.get(k)
        lines.append(f"| {k} | {n['name'] if n else '?'} | {cnt} |")
    if unowned:
        lines += ["", "## 无主 / 多数不过半的地块", "| 地块 | 名称 | 多数占比 |", "|---|---|---:|"]
        for pid, name, share in unowned:
            lines.append(f"| p{pid:04d} | {name or '-'} | {share:.2f} |")
    OUT_REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"owners {len(rows)}  owned={sum(1 for r in rows if r[1] > 0)}  report={OUT_REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
