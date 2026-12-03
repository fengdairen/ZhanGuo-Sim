"""门禁 G1：国界折线 vs ID 图边缘（只读，不写产物；报告写到 03-门禁/reports/）。

原理：把 nation_borders.txt 按画布坐标栅格化回 ID 图分辨率，
      与 ID 图"相邻像素国号不同"的边缘掩膜对照：
        precision = 折线像素中落在边缘 1px 邻域内的比例  → 线有没有跑到荒郊
        recall    = 边缘像素中被折线 2px 邻域覆盖的比例  → 有没有漏线
跳线 → precision 崩；漏段 → recall 掉。

用法：
  & "<python>" v1122\\03-门禁\\audit_borders_vs_id.py
退出码：0 通过；2 不通过。
"""
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "src" / "ZhanGuo.Game" / "assets" / "map"
ID_PATH = MAP / "nation_id_8192.png.bin"
BORDERS = MAP / "nation_borders.txt"
REPORT = Path(__file__).resolve().parent / "reports"
PREC_MIN, REC_MIN = 0.97, 0.95

t0 = time.time()
out: list[str] = []


def log(s: str = "") -> None:
    out.append(s)


def dilate(m: np.ndarray, n: int = 1) -> np.ndarray:
    for _ in range(n):
        o = m.copy()
        o[1:, :] |= m[:-1, :]
        o[:-1, :] |= m[1:, :]
        o[:, 1:] |= m[:, :-1]
        o[:, :-1] |= m[:, 1:]
        o[1:, 1:] |= m[:-1, :-1]
        o[:-1, :-1] |= m[1:, 1:]
        o[1:, :-1] |= m[:-1, 1:]
        o[:-1, 1:] |= m[1:, :-1]
        m = o
    return m


img = Image.open(ID_PATH)
a = np.asarray(img)
H, W = a.shape[:2]
log(f"id map       : {W}x{H} unique={len(np.unique(a))}")
log(f"file         : {ID_PATH.relative_to(ROOT)}")

edge = (a != np.roll(a, 1, 0)) | (a != np.roll(a, 1, 1))
log(f"edge pixels  : {int(edge.sum())}")

data = json.loads(BORDERS.read_text(encoding="utf-8"))
cw, ch = data["canvas"]
sx, sy = W / cw, H / ch

mask = Image.new("L", (W, H), 0)
draw = ImageDraw.Draw(mask)
for line in data["lines"]:
    pts = [(x * sx, y * sy) for x, y in line["pts"]]
    if len(pts) > 1:
        draw.line(pts, fill=1, width=1)
poly = np.asarray(mask).astype(bool)
log(f"polyline px  : {int(poly.sum())}")

edge1 = dilate(edge, 1)
poly2 = dilate(poly, 2)
precision = float((poly & edge1).sum() / max(1, poly.sum()))
recall = float((edge & poly2).sum() / max(1, edge.sum()))
log(f"precision    : {precision * 100:.2f}%  (min {PREC_MIN*100:.0f}%)")
log(f"recall       : {recall * 100:.2f}%  (min {REC_MIN*100:.0f}%)")

# 逐线：只在包围盒里栅格化，避免 184 张全图
rows = []
for i, line in enumerate(data["lines"]):
    pts = [(x * sx, y * sy) for x, y in line["pts"]]
    if len(pts) < 2:
        continue
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1 = max(0, int(min(xs)) - 3), min(W, int(max(xs)) + 4)
    y0, y1 = max(0, int(min(ys)) - 3), min(H, int(max(ys)) + 4)
    if x1 <= x0 or y1 <= y0:
        continue
    crop = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(crop).line([(x - x0, y - y0) for x, y in pts], fill=1, width=1)
    pm = np.asarray(crop).astype(bool)
    em = edge1[y0:y1, x0:x1]
    total = int(pm.sum())
    if total == 0:
        continue
    bad = total - int((pm & em).sum())
    rows.append((bad / total, i, line.get("nat"), total, bad))
rows.sort(reverse=True)

log("")
log("worst lines (off-edge fraction):")
for frac, i, nat, total, bad in rows[:10]:
    log(f"  line#{i:<4} nat={str(nat):<10} off-edge={frac*100:5.1f}%  px={total:<6} bad={bad}")
over30 = sum(1 for r in rows if r[0] > 0.30)
log(f"lines off-edge >30%: {over30}/{len(rows)}")

ok = precision >= PREC_MIN and recall >= REC_MIN
log("")
log(f"RESULT: {'PASS' if ok else 'FAIL'}  ({time.time() - t0:.1f}s)")

REPORT.mkdir(parents=True, exist_ok=True)
(REPORT / "borders-audit.txt").write_text("\n".join(out) + "\n", encoding="utf-8")

# stdout 保持 ASCII：GBK 控制台会把中文打乱
for s in out:
    print(s.encode("ascii", "replace").decode("ascii"))

raise SystemExit(0 if ok else 2)
