"""门禁 G1b：国界跳线统计（只读）。

单段长度分布是"拼接把线拼飞"最直接的指纹：
跨图直线一定是离群的长段。判据：
  >100 px 的段占全长 ≤ 0.5%
  最长单段 ≤ 300 px
用法：
  & "<python>" v1122\\03-门禁\\audit_border_jumps.py
退出码：0 通过；2 不通过。
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "ZhanGuo.Game" / "assets" / "map" / "nation_borders.txt"
REPORT = Path(__file__).resolve().parent / "reports" / "border-jumps.txt"
MAX_LEN, MAX_RATIO = 300.0, 0.005

d = json.loads(SRC.read_text(encoding="utf-8"))
lines = d["lines"]

segs = []
per_line = []
for line in lines:
    pts = line["pts"]
    lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    segs += lens
    per_line.append(max(lens) if lens else 0.0)

total = sum(segs)
over100 = [x for x in segs if x > 100]
over200 = [x for x in segs if x > 200]
over500 = [x for x in segs if x > 500]
ratio = sum(over100) / total if total else 0.0
affected = sum(1 for m in per_line if m > 100)

out = [
    f"file         : {SRC.relative_to(ROOT)}",
    f"lines        : {len(lines)}",
    f"segments     : {len(segs)}",
    f"total length : {total:.0f} px",
    f">100px       : {len(over100)} segs, {sum(over100):.0f} px, {ratio * 100:.2f}% of length (max {MAX_RATIO*100:.1f}%)",
    f">200px       : {len(over200)} segs",
    f">500px       : {len(over500)} segs",
    f"longest seg  : {max(segs):.0f} px (max {MAX_LEN:.0f})",
    f"lines hit    : {affected}/{len(lines)}",
]
ok = ratio <= MAX_RATIO and max(segs) <= MAX_LEN
out.append("")
out.append(f"RESULT: {'PASS' if ok else 'FAIL'}")

REPORT.parent.mkdir(parents=True, exist_ok=True)
REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out))
raise SystemExit(0 if ok else 2)
