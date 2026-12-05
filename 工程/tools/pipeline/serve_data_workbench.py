# -*- coding: utf-8 -*-
"""河流描迹器的本地服务：打开网页 + 自动读写数据文件。

为什么需要它：
  浏览器里用 file:// 打开页面时，File System Access 的「绑定文件」句柄
  **不跨会话保留**，每次重启浏览器都要重新选一次文件。
  本地服务把读写放到进程侧，网页只发 HTTP 请求，从此不用再指定。

接口：
    POST /api/save   原子写入（写前留一份时间戳备份，保留最近 30 份）
  GET  /api/ping   探活
  其余路径         按 dist/ 提供静态文件

用法：
  python tools/serve_river_editor.py            # 起服务并打印地址
  python tools/serve_river_editor.py --open     # 起服务并自动打开浏览器
  python tools/serve_river_editor.py --port 8765
"""
import argparse
import json
import os
import subprocess
import shutil
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "dist"            # 服务整个 dist/，页面才能相对取到 ../map-review/ditu.png
ACCESS = ROOT / ".cache" / "data_server_access.log"
PARCEL_OWNERS = ROOT / "data" / "map" / "parcel_owners.csv"
# 地块名字/类别/地形：2026-12-05 起独立成表（以前寄生在矢量容器 borders.json 的 claims 里）
PARCEL_NAMES = ROOT / "data" / "map" / "parcel_names.csv"
PARCEL_NAMES_FIELDS = ["parcel_id", "name", "kind", "terrain", "settlement", "color", "note"]


def load_parcel_names() -> dict[int, dict]:
    """读 parcel_names.csv → {parcel_id: row}。"""
    out: dict[int, dict] = {}
    if not PARCEL_NAMES.exists():
        return out
    import csv as _csv
    with PARCEL_NAMES.open(encoding="utf-8-sig", newline="") as fh:
        for r in _csv.DictReader(fh):
            try:
                out[int(r["parcel_id"])] = r
            except (KeyError, ValueError):
                continue
    return out


def save_parcel_name(pid: int, **patch) -> None:
    """upsert 一行（带备份 + 原子写）。"""
    import csv as _csv
    rows = load_parcel_names()
    row = rows.get(pid) or {"parcel_id": str(pid), "name": "", "kind": "",
                            "terrain": "settlement", "settlement": "", "color": "", "note": ""}
    for k, v in patch.items():
        if k in PARCEL_NAMES_FIELDS:
            row[k] = "" if v is None else str(v)
    row["parcel_id"] = str(pid)
    rows[pid] = row
    bak = ROOT / "data/map/_backup_names"
    bak.mkdir(parents=True, exist_ok=True)
    if PARCEL_NAMES.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (bak / f"parcel_names-{stamp}.csv").write_bytes(PARCEL_NAMES.read_bytes())
    tmp = PARCEL_NAMES.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        wr = _csv.DictWriter(fh, fieldnames=PARCEL_NAMES_FIELDS)
        wr.writeheader()
        for k in sorted(rows):
            wr.writerow({f: rows[k].get(f, "") for f in PARCEL_NAMES_FIELDS})
    tmp.replace(PARCEL_NAMES)


def drop_parcel_rows(pid: int) -> dict:
    """地块被清空后，同步删掉它的名字行与归属行（各留时间戳备份）。

    不删会留下"幽灵行"：图里已经没有这块地，归属表却还记着它的国/势力。
    后果一：控制台把"已归属"数多算（2026-12-05 清掉过 25 条）。
    后果二：以后新建出同一个号，会静默继承旧名字和旧归属。
    湖泊（1500–1530）的名字在 water_meta.csv，不走这张表。
    """
    dropped = {"name": False, "owner": False}
    if pid >= 1500:
        return dropped
    import csv as _csv

    rows = load_parcel_names()
    if pid in rows:
        bak = ROOT / "data/map/_backup_names"
        bak.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (bak / f"parcel_names-{stamp}.csv").write_bytes(PARCEL_NAMES.read_bytes())
        rows.pop(pid)
        tmp = PARCEL_NAMES.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            wr = _csv.DictWriter(fh, fieldnames=PARCEL_NAMES_FIELDS)
            wr.writeheader()
            for k in sorted(rows):
                wr.writerow({f: rows[k].get(f, "") for f in PARCEL_NAMES_FIELDS})
        tmp.replace(PARCEL_NAMES)
        dropped["name"] = True

    if PARCEL_OWNERS.exists():
        text = PARCEL_OWNERS.read_text(encoding="utf-8-sig")
        # 这个文件的历史行尾是 <CR><CR><LF>（write_text 把 "\r\n" 又翻译了一次），
        # 所以用 splitlines 收掉所有换行变体，再统一写成 <CR><LF>。
        lines = [ln for ln in text.splitlines() if ln.strip()]
        head, body = (lines[0], lines[1:]) if lines else ("parcel_id,nation,faction", [])

        def _pid_of(line: str) -> int:
            # 表里的 key 是零填充的 p0001，必须按数字比，不能按字符串比
            try:
                return int(str(line.split(",", 1)[0]).strip().lstrip("pP"))
            except ValueError:
                return -1

        keep = [ln for ln in body if _pid_of(ln) != pid]
        if len(keep) != len(body):
            PARCEL_BACKUP.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            dst = PARCEL_BACKUP / f"parcel_owners-{stamp}.csv"
            if not dst.exists():
                dst.write_text(text, encoding="utf-8")
            atomic_write(PARCEL_OWNERS, "\r\n".join([head] + keep) + "\r\n")
            dropped["owner"] = True
    return dropped
PARCEL_BACKUP = ROOT / "data" / "map" / "_editor" / "_backup"
ASSETS_MAP = ROOT / "工程" / "src" / "ZhanGuo.Map" / "assets" / "map"
BORDERS_JSON = ROOT / "data" / "map" / "borders.json"
FACTIONS = ROOT / "data" / "map" / "factions.json"

# 服务是长驻进程：改了本脚本不会自动生效。把 pid 和脚本 mtime 报给客户端，
# 客户端发现 mtime 变了就把这个进程杀掉重起（否则会一直用旧代码）。
SERVER_PID = os.getpid()
SERVER_MTIME = Path(__file__).stat().st_mtime

# 流水线的四个步骤：脚本、产物、说明
PIPELINE = {
    "id": {
        "script": "tools/pipeline/bake_parcel_id.py",
        "args": [],
        "output": "parcel_id_8192.png.bin",
    },
    "dist": {
        "script": "tools/pipeline/bake_parcel_dist.py",
        "args": ["--no-preview"],
        "output": "parcel_dist_8192.png.bin",
    },
    "owners": {
        "script": "tools/pipeline/derive_parcel_owners.py",
        "args": [],
        "output": "parcel_owners.csv",
    },
    "terrain": {
        "script": "tools/pipeline/bake_terrain_hatch.py",
        "args": [],
        "output": "parcel_terrain_hatch_8192.png.bin",
    },
    "parts": {
        "script": "tools/pipeline/bake_nation_parts.py",
        "args": [],
        "output": "nation_parts.json",
    },
}

_pipeline_lock = threading.Lock()
_pipeline_state = {"running": "", "log": "", "at": ""}


def run_step(step: str) -> dict:
    """跑一个烘焙步骤；同一时刻只允许一个。"""
    if not _pipeline_lock.acquire(blocking=False):
        return {"ok": False, "error": "流水线正忙", "log": _pipeline_state["log"]}
    try:
        _pipeline_state.update(running=step, log="", at="")
        steps = ["id", "dist", "owners"] if step == "all" else [step]
        chunks = []
        for s in steps:
            item = PIPELINE.get(s)
            if not item:
                return {"ok": False, "error": f"未知步骤 {s}"}
            cmd = [sys.executable, str(ROOT / item["script"]), *item["args"]]
            t0 = time.time()
            p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=900)
            tail = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
            chunks.append(f"$ {item['script']} ({time.time()-t0:.1f}s, exit={p.returncode})\n{tail.strip()}")
            if p.returncode != 0:
                return {"ok": False, "error": f"{s} 失败", "log": "\n\n".join(chunks)}
        _pipeline_state.update(running="", log="\n\n".join(chunks), at=time.strftime("%H:%M:%S"))
        return {"ok": True, "log": _pipeline_state["log"], "at": _pipeline_state["at"]}
    except Exception as e:
        return {"ok": False, "error": str(e), "log": _pipeline_state["log"]}
    finally:
        _pipeline_state["running"] = ""
        _pipeline_lock.release()


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def pipeline_status() -> dict:
    """各步骤是否落后：比较源文件与产物的 mtime。"""
    borders = _mtime(PARCEL_NAMES)
    data_own = _mtime(PARCEL_OWNERS)
    src = _mtime(ASSETS_MAP / "parcel_source.txt")
    id_bin = _mtime(ASSETS_MAP / "parcel_id_8192.png.bin")
    dist_bin = _mtime(ASSETS_MAP / "parcel_dist_8192.png.bin")
    asset_own = _mtime(ASSETS_MAP / "parcel_owners.txt")
    claims = len(load_parcel_names())
    owned = 0
    try:
        import csv
        with PARCEL_OWNERS.open(encoding="utf-8-sig", newline="") as fh:
            owned = sum(1 for r in csv.DictReader(fh) if (r.get("nation") or "").strip())
    except Exception:
        pass
    return {
        "claims": claims,
        "owned": owned,
        "steps": {
            "id": {"stale": borders > id_bin + 1, "at": time.strftime("%m-%d %H:%M", time.localtime(id_bin)) if id_bin else ""},
            "dist": {"stale": id_bin > dist_bin + 1, "at": time.strftime("%m-%d %H:%M", time.localtime(dist_bin)) if dist_bin else ""},
            "owners": {"stale": data_own > asset_own + 1, "at": time.strftime("%m-%d %H:%M", time.localtime(asset_own)) if asset_own else ""},
        },
        "running": _pipeline_state["running"],
    }
VEC = ROOT / "data" / "map" / "vector"
CITY_STATE = ROOT / "data" / "map" / "_editor" / "city_state.json"
CITY_BACKUP = ROOT / "data" / "map" / "_editor" / "_backup"
BORDERS = ROOT / "data" / "map" / "borders.json"
WATER_ID = ROOT / "工程" / "src/ZhanGuo.Map/assets/map/water_id_8192.png.bin"
PARCEL_ID = ROOT / "工程" / "src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin"
PARCEL_BAK = ROOT / "data" / "map" / "_editor" / "_backup"
PARCEL_REBAKE = {"running": False, "started": 0.0, "rc": None, "log": ""}
BAKE_STATE = {"running": False, "started": 0.0, "rc": None, "log": "", "name": ""}
BAKE_SCRIPTS = {
    "dist": "bake_parcel_dist.py",
    "owners": "derive_parcel_owners.py",
    "linenetwork": "bake_line_network.py",
    "terrain": "bake_terrain_hatch.py",
    "surface": "bake_surface_class.py",
    "parts": "bake_nation_parts.py",
    "id": "bake_parcel_id.py",
    "lakepixels": "bake_lake_pixels.py",
    "riverpaths": "bake_river_paths.py",
    "waterpixels": "bake_water_pixels.py",
}
WATER_BAK = ROOT / "data" / "map" / "water" / "_backup"
WATER_BREAKS = ROOT / "data" / "map" / "water" / "water_breaks.json"
WATER_LOG = ROOT / "data" / "map" / "water" / "water_edits.jsonl"
WATER_PROGRESS = ROOT / "data" / "map" / "water" / "water_progress.json"
WATER_WONTFIX = ROOT / "data" / "map" / "water" / "water_wontfix.json"
NATIONS = ROOT / "data" / "map" / "nations.json"
BORDERS_BACKUP = ROOT / "data" / "map" / "_editor" / "_backup"
OWNERSHIP = ROOT / "data" / "map" / "ownership.csv"
BAKDIR = ROOT / "data" / "map" / "rivers" / "_backup"
KEEP = 30

_last_backup = [0.0]


def atomic_write(path: Path, text: str):
    # 按字节写：以前 write_text 会把调用方拼好的 "\r\n" 再翻译一次，
    # 写成 <CR><CR><LF>（parcel_owners.csv 就是这样被写成两倍行距的）。
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


PIPE = ROOT / "工程" / "tools" / "pipeline"

# 同一个地块图只允许一个写者在跑：Ctrl+S 和自动存可能撞在一起，
# 两个"整图读-改-写"交错就会写出半张图。
_parcel_lock = threading.Lock()


def save_parcel_pixels(edits: list) -> tuple[dict, int]:
    """把 [[x,y,id], …] 写进 parcel_id（原地覆盖 + 回读校验）。

    返回 (给客户端的 JSON, HTTP 状态码)。调用方负责 try/except。
    性能：整图 decode ~0.4 s、拼 u16 ~0.26 s、拆回两通道 ~0.29 s、PNG 编码 ~0.8 s。
    编码用默认压缩（去掉 optimize=True：它多花 1.4 s，只省 67 KB）。
    校验改成"回读整个文件、和刚写的字节逐字节比"，比原来"解码后抽查几个像素"
    更快也更严（整张图都验了）。
    """
    import io
    import numpy as np
    from PIL import Image

    with _parcel_lock:
        if not edits:
            return {"ok": True, "applied": 0}, 200
        with Image.open(PARCEL_ID) as img:
            arr = np.array(img)                       # (H, W, 2): L=低字节 A=高字节
        ids = arr[:, :, 0].astype(np.uint16) | (arr[:, :, 1].astype(np.uint16) << 8)
        h, w = ids.shape
        applied = 0
        for e in edits:
            try:
                x, y, vid = int(e[0]), int(e[1]), int(e[2])
            except Exception:
                continue
            if 0 <= x < w and 0 <= y < h and 0 <= vid < 4096:
                ids[y, x] = vid
                applied += 1
        if not applied:
            return {"ok": True, "applied": 0}, 200

        PARCEL_BAK.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
        (PARCEL_BAK / f"parcel_id-{stamp}.png.bin").write_bytes(PARCEL_ID.read_bytes())
        for p in sorted(PARCEL_BAK.glob("parcel_id-*.png.bin"))[:-30]:
            p.unlink(missing_ok=True)

        out = np.zeros((h, w, 2), dtype=np.uint8)
        out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
        out[:, :, 1] = (ids >> 8).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(out, "LA").save(buf, format="PNG")
        raw = buf.getvalue()

        mode = None
        try:
            with open(PARCEL_ID, "r+b") as fh:
                fh.seek(0); fh.write(raw); fh.truncate(); fh.flush(); os.fsync(fh.fileno())
            mode = "inplace"
        except OSError:
            tmp = PARCEL_ID.with_suffix(PARCEL_ID.suffix + ".tmp")
            tmp.write_bytes(raw)
            for _ in range(60):
                try:
                    os.replace(tmp, PARCEL_ID); mode = "replace"; break
                except OSError:
                    time.sleep(0.25)
            if mode is None:
                return {"error": "文件被占用", "retry": True}, 409

        if PARCEL_ID.read_bytes() != raw:
            return {"error": "落盘校验失败：文件内容与写入不一致", "retry": True}, 500
        return {"ok": True, "applied": applied, "mode": mode, "verified": True}, 200


class Server(ThreadingHTTPServer):
    # Windows 下 SO_REUSEADDR 会让第二个实例也能绑上同一端口（于是两个服务并存），
    # 关掉它，重复启动才能被检测到并提示「已在运行」。
    allow_reuse_address = False


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def log_message(self, fmt, *args):
        # 全部请求追加到 .cache/data_server_access.log（排查"浏览器到底有没有连上来"）
        line = "%s %s %s" % (time.strftime("%H:%M:%S"), self.address_string(), fmt % args)
        try:
            ACCESS.parent.mkdir(parents=True, exist_ok=True)
            with ACCESS.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass
        # 控制台只打写盘与错误，静态请求太吵
        if "/api/save" in (self.path or "") or str(args[1] if len(args) > 1 else "").startswith("4"):
            sys.stderr.write(line + "\n")

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/ping"):
            # pid + 脚本 mtime：客户端据此判断"在跑的是不是改代码之前起的老进程"
            return self._json({"ok": True, "pid": SERVER_PID, "mtime": SERVER_MTIME})
        if self.path.startswith("/api/version"):
            return self._json({"stamp": sources_stamp()})
        if self.path.startswith("/api/vector"):
            try:
                def load(name, default):
                    f = VEC / name
                    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default
                return self._json({
                    "sea": [([v for xy in poly for v in xy]
                             if poly and isinstance(poly[0], (list, tuple)) else poly)
                            for poly in load("sea_from_coast.json", [])],
                    "rivers": load("rivers_w.json", []),
                    "lakes": load("lakes_drawn.json", []),
                    "coasts": load("coast_drawn.json", []),
                })
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/ownership/load"):
            try:
                import csv, io
                if not OWNERSHIP.exists():
                    return self._json({"owner": {}})
                rows = list(csv.DictReader(OWNERSHIP.open(encoding="utf-8-sig")))
                own = {}
                for r in rows:
                    if r.get("owner"):
                        own[r["city_id"]] = {"n": r["owner"], "f": r.get("faction", "")}
                return self._json({"owner": own})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/nations/load"):
            try:
                if not NATIONS.exists():
                    return self._json({"version": 1, "nations": []})
                return self._json(json.loads(NATIONS.read_text(encoding="utf-8-sig")))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/factions/load"):
            try:
                if not FACTIONS.exists():
                    return self._json({"version": 1, "factions": []})
                doc = json.loads(FACTIONS.read_text(encoding="utf-8-sig"))
                import palette as _palette
                nations = json.loads((ROOT / "data/map/nations.json").read_text(encoding="utf-8-sig"))["nations"]
                ncolor = {n["id"]: n.get("color", "#888888") for n in nations}
                seen = {}
                for f in doc.get("factions", []):
                    nat = f.get("nation", "")
                    i = seen.get(nat, 0)
                    seen[nat] = i + 1
                    f["color"] = _palette.faction_color(ncolor.get(nat, "#888888"), i)
                return self._json(doc)
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/pipeline/status"):
            try:
                return self._json(pipeline_status())
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/owners/meta"):
            try:
                import numpy as np
                from PIL import Image
                cache = getattr(self.server, "_parcel_meta_cache", None)
                stamp = PARCEL_ID.stat().st_mtime if PARCEL_ID.exists() else 0
                if cache and cache.get("stamp") == stamp:
                    return self._json(cache["data"])
                if not PARCEL_ID.exists():
                    return self._json({"error": "parcel_id missing"}, 404)
                with Image.open(PARCEL_ID) as im:
                    arr = np.asarray(im)
                ids = arr[:, :, 0].astype(np.uint16) | (arr[:, :, 1].astype(np.uint16) << 8)
                uniq, counts = np.unique(ids, return_counts=True)
                info = {}
                for pid, r in load_parcel_names().items():
                    info[pid] = {"name": (r.get("name") or "") + (r.get("kind") or ""),
                                 "terrain": r.get("terrain") or "",
                                 "settlement": r.get("settlement") or ""}
                lakes = {}
                wm = ROOT / "data/map/water/water_meta.csv"
                if wm.exists():
                    import csv as _csv
                    with wm.open(encoding="utf-8") as fh:
                        for r in _csv.DictReader(fh):
                            if r.get("kind") == "lake":
                                lakes[1500 + int(r["id"]) - 183] = r.get("name") or ""
                sample = ids[::4, ::4]
                ys, xs = np.nonzero(sample)
                vals = sample[ys, xs].astype(np.int64)
                cnts = np.bincount(vals, minlength=4096)
                sx = np.bincount(vals, weights=(xs * 4).astype(np.float64), minlength=4096)
                sy = np.bincount(vals, weights=(ys * 4).astype(np.float64), minlength=4096)
                cxs = (sx / np.maximum(cnts, 1)).round().astype(int)
                cys = (sy / np.maximum(cnts, 1)).round().astype(int)

                parcels = []
                for pid, n in zip(uniq.tolist(), counts.tolist()):
                    if pid == 0:
                        continue
                    is_lake = pid >= 1500
                    meta = info.get(pid) or {}
                    parcels.append({
                        "id": int(pid),
                        "key": "p%04d" % pid,
                        "name": lakes.get(pid, "") if is_lake else meta.get("name", ""),
                        "terrain": "lake" if is_lake else meta.get("terrain", ""),
                        "settlement": "" if is_lake else meta.get("settlement", ""),
                        "px": int(n),
                        "cx": int(cxs[pid]) if pid < 4096 else 0,
                        "cy": int(cys[pid]) if pid < 4096 else 0,
                        "lake": is_lake,
                    })
                parcels.sort(key=lambda x: x["id"])
                data = {"parcels": parcels, "count": len(parcels),
                        "lake_count": sum(1 for x in parcels if x["lake"])}
                self.server._parcel_meta_cache = {"stamp": stamp, "data": data}
                return self._json(data)
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel_owners/load"):
            try:
                import csv
                own = {}
                if PARCEL_OWNERS.exists():
                    for r in csv.DictReader(PARCEL_OWNERS.open(encoding="utf-8-sig")):
                        pid = (r.get("parcel_id") or "").strip()
                        if pid and (r.get("nation") or "").strip():
                            own[pid] = {"n": r["nation"].strip(), "f": (r.get("faction") or "").strip()}
                return self._json({"owners": own,
                                   "file": str(PARCEL_OWNERS.relative_to(ROOT)),
                                   "rows": len(own)})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/borders/load"):
            try:
                if not BORDERS.exists():
                    return self._json({"version": 1, "edges": [], "realms": []})
                return self._json(json.loads(BORDERS.read_text(encoding="utf-8-sig")))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/raw"):
            try:
                import numpy as np
                from PIL import Image
                if not PARCEL_ID.exists():
                    return self._json({"error": "parcel_id 不存在"}, 404)
                with Image.open(PARCEL_ID) as src:
                    arr = np.array(src)                       # (H, W, 2): L=低字节 A=高字节
                ids = arr[:, :, 0].astype(np.uint16) | (arr[:, :, 1].astype(np.uint16) << 8)
                # uint16 在本机就是小端（Windows x64）；直接 tobytes 省掉一次 125 MB 的 astype 拷贝
                return self._raw(ids.tobytes(), "application/octet-stream",
                                 {"X-W": ids.shape[1], "X-H": ids.shape[0], "X-DTYPE": "u16le"})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/nation/list"):
            try:
                doc = json.loads(NATIONS.read_text(encoding="utf-8-sig"))
                fac = json.loads(FACTIONS.read_text(encoding="utf-8-sig")) if FACTIONS.exists() else {"factions": []}
                for n in doc.get("nations", []):
                    n.setdefault("tag", n.get("name", ""))
                    n.setdefault("subtag", n.get("state", ""))
                for f in fac.get("factions", []):
                    f.setdefault("ltag", f.get("name", ""))
                    f.setdefault("subltag", f.get("state", ""))
                    f.setdefault("lcolor", f.get("color", ""))
                return self._json({"nations": doc.get("nations", []), "factions": fac.get("factions", [])})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/bake/run"):
            try:
                import time as _t
                d = dict(BAKE_STATE)
                d["elapsed"] = round(_t.time() - d["started"], 1) if d["started"] else 0
                return self._json(d)
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/rebake"):
            try:
                import time as _t
                d = dict(PARCEL_REBAKE)
                d["elapsed"] = round(_t.time() - d["started"], 1) if d["started"] else 0
                return self._json(d)
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/meta"):
            try:
                out = {"canvas": [9101, 8509], "lakes": [1500, 1530], "parcels": []}
                for pid, r in sorted(load_parcel_names().items()):
                    out["parcels"].append({"id": pid, "key": f"p{pid:04d}",
                                           "name": r.get("name") or "",
                                           "kind": r.get("kind") or "",
                                           "terrain": r.get("terrain") or "settlement",
                                           "settlement": r.get("settlement") or ""})
                # 湖泊：地块号 1500+i ↔ water_meta 的 183+i
                wm = ROOT / "data/map/water/water_meta.csv"
                if wm.exists():
                    import csv as _csv
                    with wm.open(encoding="utf-8") as fh:
                        for r in _csv.DictReader(fh):
                            if r.get("kind") != "lake":
                                continue
                            try:
                                wid = int(r["id"])
                            except ValueError:
                                continue
                            out["parcels"].append({"id": 1500 + (wid - 183), "key": r.get("key", ""),
                                                   "name": r.get("name") or "", "kind": "",
                                                   "terrain": "lake", "settlement": "",
                                                   "lake_water_id": wid})
                return self._json(out)
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/raw"):
            try:
                from PIL import Image
                if not WATER_ID.exists():
                    return self._json({"error": "water_id 不存在，先跑 bake_water_id.py"}, 404)
                # 必须 with 关掉句柄：Windows 上它会把 water_id 锁住，保存时 os.replace 报 WinError 32
                with Image.open(WATER_ID) as src:
                    im = src.convert("L")
                    size = im.size
                    data = im.tobytes()
                return self._raw(data, "application/octet-stream",
                                 {"X-W": size[0], "X-H": size[1]})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/meta"):
            try:
                import csv as _csv
                rows = []
                p = ROOT / "data/map/water/water_meta.csv"
                if p.exists():
                    with p.open(encoding="utf-8") as fh:
                        rows = list(_csv.DictReader(fh))
                return self._json({"rows": rows})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/breaks"):
            try:
                if not WATER_BREAKS.exists():
                    return self._json({"breaks": [], "count": 0})
                return self._json(json.loads(WATER_BREAKS.read_text(encoding="utf-8")))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/wontfix"):
            try:
                if WATER_WONTFIX.exists():
                    return self._json(json.loads(WATER_WONTFIX.read_text(encoding="utf-8")))
                return self._json({"items": []})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/progress"):
            try:
                if WATER_PROGRESS.exists():
                    return self._json(json.loads(WATER_PROGRESS.read_text(encoding="utf-8")))
                return self._json({"done": [], "last": 0})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/log"):
            try:
                items = []
                if WATER_LOG.exists():
                    for ln in WATER_LOG.read_text(encoding="utf-8").splitlines()[-200:]:
                        try:
                            items.append(json.loads(ln))
                        except Exception:
                            pass
                return self._json({"items": items})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/map/load"):
            try:
                if not CITY_STATE.exists():
                    return self._json({"state": None})
                return self._json(json.loads(CITY_STATE.read_text(encoding="utf-8-sig")))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", "/index.html")
            self.end_headers()
            return
        # 目录访问补 index
        if self.path.endswith("/"):
            cand = WEB / self.path.lstrip("/") / "index.html"
            if cand.exists():
                self.path = self.path + "index.html"
        return super().do_GET()

    def _raw(self, body: bytes, ctype: str = "application/octet-stream", extra: dict | None = None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.startswith("/api/water/wontfix"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                items = data.get("items")
                if not isinstance(items, list):
                    return self._json({"error": "items 必须是数组"}, 400)
                WATER_WONTFIX.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(WATER_WONTFIX, json.dumps(
                    {"items": items, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, ensure_ascii=False))
                return self._json({"ok": True, "count": len(items)})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/progress"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                WATER_PROGRESS.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(WATER_PROGRESS, json.dumps(
                    {"done": data.get("done") or [], "last": int(data.get("last") or 0),
                     "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, ensure_ascii=False))
                return self._json({"ok": True, "done": len(data.get("done") or [])})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                edits = data.get("edits") or []
                if not isinstance(edits, list):
                    return self._json({"error": "edits 必须是数组"}, 400)
                payload, code = save_parcel_pixels(edits)
                return self._json(payload, code)
            except Exception as e:
                return self._json({"error": str(e), "retry": True}, 500)
        if self.path.startswith("/api/parcel/rebake"):
            try:
                if PARCEL_REBAKE["running"]:
                    return self._json({"ok": True, "running": True, "note": "已在跑"}, 202)
                import subprocess, sys
                PARCEL_REBAKE.update(running=True, started=time.time(), rc=None, log="")

                def _work():
                    script = ROOT / "工程" / "tools" / "pipeline" / "bake_parcel_dist.py"
                    try:
                        r = subprocess.run([sys.executable, str(script)], cwd=str(ROOT),
                                           capture_output=True, text=True, timeout=600)
                        PARCEL_REBAKE["rc"] = r.returncode
                        PARCEL_REBAKE["log"] = (r.stdout or "")[-4000:] + (r.stderr or "")[-1000:]
                    except Exception as e:
                        PARCEL_REBAKE["rc"] = -1
                        PARCEL_REBAKE["log"] = str(e)
                    finally:
                        PARCEL_REBAKE["running"] = False

                threading.Thread(target=_work, daemon=True).start()
                return self._json({"ok": True, "running": True})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/nation/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                nations = data.get("nations")
                if not isinstance(nations, list):
                    return self._json({"error": "nations 必须是数组"}, 400)
                for it in nations:
                    it["name"] = it.get("tag") or it.get("name", "")
                    it["state"] = it.get("subtag") or it.get("state", "")
                doc = {"version": 1, "nations": nations}
                PARCEL_BAK.mkdir(parents=True, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                if NATIONS.exists():
                    (PARCEL_BAK / f"nations-{stamp}.json").write_bytes(NATIONS.read_bytes())
                atomic_write(NATIONS, json.dumps(doc, ensure_ascii=False, indent=1))
                return self._json({"ok": True, "count": len(nations)})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/faction/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                factions = data.get("factions")
                if not isinstance(factions, list):
                    return self._json({"error": "factions 必须是数组"}, 400)
                for it in factions:
                    it["name"] = it.get("ltag") or it.get("name", "")
                    it["color"] = it.get("lcolor") or it.get("color", "#cccccc")
                doc = {"version": 1, "factions": factions}
                PARCEL_BAK.mkdir(parents=True, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                if FACTIONS.exists():
                    (PARCEL_BAK / f"factions-{stamp}.json").write_bytes(FACTIONS.read_bytes())
                atomic_write(FACTIONS, json.dumps(doc, ensure_ascii=False, indent=1))
                return self._json({"ok": True, "count": len(factions)})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/bake/run"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                name = (data.get("name") or "").strip()
                if name not in BAKE_SCRIPTS:
                    return self._json({"error": "未知的烘焙任务: " + name}, 400)
                if BAKE_STATE["running"]:
                    return self._json({"ok": True, "running": True, "note": "已有任务在跑"}, 202)
                import subprocess, sys
                BAKE_STATE.update(running=True, started=time.time(), rc=None, log="", name=name)

                def _work(script=BAKE_SCRIPTS[name], tag=name):
                    path = ROOT / "工程" / "tools" / "pipeline" / script
                    try:
                        r = subprocess.run([sys.executable, str(path)], cwd=str(ROOT),
                                           capture_output=True, text=True, timeout=1800)
                        BAKE_STATE["rc"] = r.returncode
                        BAKE_STATE["log"] = (r.stdout or "")[-4000:] + (r.stderr or "")[-1000:]
                    except Exception as e:
                        BAKE_STATE["rc"] = -1
                        BAKE_STATE["log"] = str(e)
                    finally:
                        BAKE_STATE["running"] = False

                threading.Thread(target=_work, daemon=True).start()
                return self._json({"ok": True, "running": True, "name": name})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/name"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                vid = int(data.get("id") or 0)
                name = (data.get("name") or "").strip()[:24]
                kind = (data.get("kind") or "").strip()[:2]
                terrain = (data.get("terrain") or "settlement").strip()[:16]
                settlement = (data.get("settlement") or "").strip()[:16]
                if vid <= 0:
                    return self._json({"error": "id 必须 > 0"}, 400)
                # 湖泊地块（1500–1530）名字存在 water_meta.csv 里
                if vid >= 1500:
                    import csv as _csv
                    wm = ROOT / "data/map/water/water_meta.csv"
                    if not wm.exists():
                        return self._json({"error": "water_meta.csv 不存在"}, 404)
                    wid = 183 + (vid - 1500)
                    with wm.open(encoding="utf-8", newline="") as fh:
                        rows = list(_csv.DictReader(fh))
                        fields = list(rows[0].keys()) if rows else []
                    hit = None
                    for r in rows:
                        if r.get("id") == str(wid):
                            r["name"] = name
                            hit = r
                            break
                    if hit is None:
                        return self._json({"error": f"没有湖 {wid}"}, 404)
                    PARCEL_BAK.mkdir(parents=True, exist_ok=True)
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    (PARCEL_BAK / f"water_meta-{stamp}.csv").write_bytes(wm.read_bytes())
                    with wm.open("w", encoding="utf-8", newline="") as fh:
                        wr = _csv.DictWriter(fh, fieldnames=fields)
                        wr.writeheader()
                        wr.writerows(rows)
                    return self._json({"ok": True, "id": vid, "name": name, "terrain": "lake",
                                       "settlement": "", "display": name})
                save_parcel_name(vid, name=name, kind=kind, terrain=terrain,
                                 settlement=settlement if terrain == "settlement" else "")
                return self._json({"ok": True, "id": vid, "name": name, "kind": kind,
                                   "terrain": terrain, "settlement": settlement,
                                   "display": name + kind})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel/clear_id"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                vid = int(data.get("id") or 0)
                if vid <= 0:
                    return self._json({"error": "id 必须 > 0"}, 400)
                import io
                import numpy as np
                from PIL import Image
                with _parcel_lock:
                    with Image.open(PARCEL_ID) as img:
                        arr = np.array(img)
                    ids = arr[:, :, 0].astype(np.uint16) | (arr[:, :, 1].astype(np.uint16) << 8)
                    hit = ids == vid
                    count = int(hit.sum())
                    drops = {"name": False, "owner": False}
                    if count:
                        ids[hit] = 0
                        PARCEL_BAK.mkdir(parents=True, exist_ok=True)
                        stamp = time.strftime("%Y%m%d-%H%M%S")
                        (PARCEL_BAK / f"parcel_id-{stamp}.png.bin").write_bytes(PARCEL_ID.read_bytes())
                        out = np.zeros(ids.shape + (2,), dtype=np.uint8)
                        out[:, :, 0] = (ids & 0xFF).astype(np.uint8)
                        out[:, :, 1] = (ids >> 8).astype(np.uint8)
                        buf = io.BytesIO()
                        Image.fromarray(out, "LA").save(buf, format="PNG")
                        with open(PARCEL_ID, "r+b") as fh:
                            fh.seek(0); fh.write(buf.getvalue()); fh.truncate()
                            fh.flush(); os.fsync(fh.fileno())
                # 地块没了，名字/归属行也删掉：否则以后同一个号被重用时
                # 会静默继承旧名字和旧归属，归属表里也会攒下幽灵行
                # （放在锁外：它只碰 csv，不碰像素图）
                if count:
                    drops = drop_parcel_rows(vid)
                return self._json({"ok": True, "cleared": count, "dropped": drops})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/water/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                edits = data.get("edits") or []
                if not isinstance(edits, list):
                    return self._json({"error": "edits 必须是数组"}, 400)
                import io
                from PIL import Image
                import numpy as np
                with Image.open(WATER_ID) as img:
                    arr = np.array(img, dtype=np.uint8)
                h, w = arr.shape
                applied, checked = 0, []
                for e in edits:
                    try:
                        x, y, vid = int(e[0]), int(e[1]), int(e[2])
                    except Exception:
                        continue
                    if 0 <= x < w and 0 <= y < h and 0 <= vid < 256:
                        arr[y, x] = vid
                        applied += 1
                        checked.append((x, y, vid))
                if not applied:
                    return self._json({"ok": True, "applied": 0, "mode": "noop"})

                WATER_BAK.mkdir(parents=True, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                (WATER_BAK / f"water_id-{stamp}.png.bin").write_bytes(WATER_ID.read_bytes())
                for p in sorted(WATER_BAK.glob("water_id-*.png.bin"))[:-30]:
                    p.unlink(missing_ok=True)

                buf = io.BytesIO()
                Image.fromarray(arr, "L").save(buf, format="PNG", optimize=True)
                raw = buf.getvalue()

                # ① 优先原地覆盖：不换 inode，避开"目标被别的进程开着"的 WinError 32
                mode = None
                try:
                    with open(WATER_ID, "r+b") as fh:
                        fh.seek(0)
                        fh.write(raw)
                        fh.truncate()
                        fh.flush()
                        os.fsync(fh.fileno())
                    mode = "inplace"
                except OSError:
                    # ② 退回到 tmp + rename，最多等 15 s（杀毒/预览可能短暂占用）
                    tmp = WATER_ID.with_suffix(WATER_ID.suffix + ".tmp")
                    tmp.write_bytes(raw)
                    for _ in range(60):
                        try:
                            os.replace(tmp, WATER_ID)
                            mode = "replace"
                            break
                        except OSError:
                            time.sleep(0.25)
                    if mode is None:
                        return self._json({"error": "文件被占用", "retry": True,
                                           "tmp": str(tmp.name), "applied": 0}, 409)

                # ③ 落盘后回读校验：只要有 1 个像素不对，就如实报错（不假装成功）
                with Image.open(WATER_ID) as img:
                    back = np.array(img, dtype=np.uint8)
                bad = [c for c in checked if int(back[c[1], c[0]]) != c[2]]
                if bad:
                    return self._json({"error": f"落盘校验失败：{len(bad)} 个像素不对", "retry": True,
                                       "sample": bad[:3]}, 500)

                log = data.get("log") or []
                if isinstance(log, list) and log:
                    WATER_LOG.parent.mkdir(parents=True, exist_ok=True)
                    with WATER_LOG.open("a", encoding="utf-8") as fh:
                        for it in log[-2000:]:
                            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
                return self._json({"ok": True, "applied": applied, "mode": mode, "verified": True,
                                   "logged": len(log) if isinstance(log, list) else 0})
            except Exception as e:
                return self._json({"error": str(e), "retry": True}, 500)
        if self.path.startswith("/api/water/wontfix"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                items = data.get("items")
                if not isinstance(items, list):
                    return self._json({"error": "items 必须是数组"}, 400)
                WATER_WONTFIX.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(WATER_WONTFIX, json.dumps(
                    {"items": items, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, ensure_ascii=False))
                return self._json({"ok": True, "count": len(items)})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/factions/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(data.get("factions"), list):
                    return self._json({"error": "factions 必须是数组"}, 400)
                FACTIONS.parent.mkdir(parents=True, exist_ok=True)
                FACTIONS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                return self._json({"ok": True, "count": len(data["factions"])})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/pipeline/run"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
                step = (data.get("step") or "").strip()
                if step not in (*PIPELINE.keys(), "all"):
                    return self._json({"error": f"未知步骤 {step}"}, 400)
                return self._json(run_step(step))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/parcel_owners/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                own = data.get("owners") or {}
                if not isinstance(own, dict):
                    return self._json({"error": "owners 必须是对象"}, 400)
                buf = ["parcel_id,nation,faction"]
                owned = 0
                for pid in sorted(own.keys()):
                    try:
                        if int(str(pid).lstrip("pP")) >= 1500:
                            continue   # 湖泊强制无归属
                    except ValueError:
                        continue
                    o = own.get(pid) or {}
                    nat = (o.get("n") or "").strip()
                    if not nat:
                        continue
                    buf.append("%s,%s,%s" % (pid, nat, (o.get("f") or "").strip()))
                    owned += 1
                PARCEL_BACKUP.mkdir(parents=True, exist_ok=True)
                if PARCEL_OWNERS.exists():
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    dst = PARCEL_BACKUP / f"parcel_owners-{stamp}.csv"
                    if not dst.exists():
                        dst.write_text(PARCEL_OWNERS.read_text(encoding="utf-8-sig"), encoding="utf-8")
                    olds = sorted(PARCEL_BACKUP.glob("parcel_owners-*.csv"))
                    for f in olds[:-30]:
                        f.unlink(missing_ok=True)
                atomic_write(PARCEL_OWNERS, "\r\n".join(buf) + "\r\n")
                # 自动"同步到运行时"：控制台写 data/，游戏读 assets/，中间差这一步
                def _auto_derive():
                    time.sleep(1.5)
                    run_step("owners")
                threading.Thread(target=_auto_derive, daemon=True).start()
                return self._json({"ok": True, "owned": owned,
                                   "at": time.strftime("%H:%M:%S"), "synced": True})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/ownership/save"):
            try:
                import csv
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                own = data.get("owner") or {}
                if not isinstance(own, dict):
                    return self._json({"error": "owner 必须是对象"}, 400)
                # 保留原有行顺序与 note，只改 owner/faction
                old = {}
                if OWNERSHIP.exists():
                    for r in csv.DictReader(OWNERSHIP.open(encoding="utf-8-sig")):
                        old[r["city_id"]] = r
                ids = list(old.keys()) or sorted(own.keys())
                for cid in own:
                    if cid not in old:
                        ids.append(cid)
                buf = ["city_id,owner,faction,note"]
                for cid in ids:
                    o = own.get(cid) or {}
                    note = (old.get(cid) or {}).get("note", "")
                    buf.append("%s,%s,%s,%s" % (cid, o.get("n", ""), o.get("f", ""), note))
                BORDERS.parent.mkdir(parents=True, exist_ok=True)
                CITY_BACKUP.mkdir(parents=True, exist_ok=True)
                if OWNERSHIP.exists():
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    dst = CITY_BACKUP / f"ownership-{stamp}.csv"
                    if not dst.exists():
                        dst.write_text(OWNERSHIP.read_text(encoding="utf-8-sig"), encoding="utf-8")
                    olds = sorted(CITY_BACKUP.glob("ownership-*.csv"))
                    for f in olds[:-30]:
                        f.unlink(missing_ok=True)
                atomic_write(OWNERSHIP, "\r\n".join(buf) + "\r\n")
                return self._json({"ok": True, "cities": len(ids),
                                   "owned": len([c for c in ids if (own.get(c) or {}).get("n")]),
                                   "at": time.strftime("%H:%M:%S")})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/nations/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(data.get("nations"), list):
                    return self._json({"error": "nations 必须是数组"}, 400)
                NATIONS.parent.mkdir(parents=True, exist_ok=True)
                NATIONS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                return self._json({"ok": True, "count": len(data["nations"])})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/borders/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(data.get("edges"), list):
                    return self._json({"error": "edges 必须是数组"}, 400)
                BORDERS.parent.mkdir(parents=True, exist_ok=True)
                BORDERS_BACKUP.mkdir(parents=True, exist_ok=True)
                if BORDERS.exists():
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    dst = BORDERS_BACKUP / f"borders-{stamp}.json"
                    if not dst.exists():
                        dst.write_text(BORDERS.read_text(encoding="utf-8"), encoding="utf-8")
                    olds = sorted(BORDERS_BACKUP.glob("borders-*.json"))
                    for f in olds[:-30]:
                        f.unlink(missing_ok=True)
                atomic_write(BORDERS, json.dumps(data, ensure_ascii=False, indent=1))
                return self._json({"ok": True, "edges": len(data["edges"]),
                                   "realms": len(data.get("realms") or []),
                                   "at": time.strftime("%H:%M:%S")})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path.startswith("/api/map/save"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(data.get("items"), list):
                    return self._json({"error": "items 必须是数组"}, 400)
                CITY_STATE.parent.mkdir(parents=True, exist_ok=True)
                CITY_BACKUP.mkdir(parents=True, exist_ok=True)
                if CITY_STATE.exists():
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    dst = CITY_BACKUP / f"city_state-{stamp}.json"
                    if not dst.exists():
                        dst.write_text(CITY_STATE.read_text(encoding="utf-8"), encoding="utf-8")
                    olds = sorted(CITY_BACKUP.glob("city_state-*.json"))
                    for f in olds[:-30]:
                        f.unlink(missing_ok=True)
                atomic_write(CITY_STATE, json.dumps(data, ensure_ascii=False, indent=1))
                return self._json({"ok": True, "items": len(data["items"]),
                                   "at": time.strftime("%H:%M:%S")})
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        return self._json({"error": "not found"}, 404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()

    WEB.mkdir(parents=True, exist_ok=True)
    url = f"http://127.0.0.1:{args.port}/"

    try:
        srv = Server(("127.0.0.1", args.port), Handler)
    except OSError as e:
        # 端口已被占用：多半是已经开着一个描迹器，直接把浏览器指过去就行
        if getattr(e, "errno", None) in (48, 98, 10048):
            print("端口 %d 已被占用，认为描迹器已在运行：%s" % (args.port, url))
            if args.open:
                webbrowser.open(url)
            return
        raise

    print("河流描迹器已启动：", url)
    print("关闭窗口即停止服务（或按 Ctrl+C）")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
