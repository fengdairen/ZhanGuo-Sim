"""P1 前置探针：在 8192 位图上量距离场（EDT）的耗时与内存（只读，不写产物）。

做法（无 scipy）：
  1) 逐行 1D 精确距离：行内最近的边缘像素，左右各 accumulate 一趟；
  2) 2D 精确 EDT = min_k ( (y-k)^2 + g[k][x] )，k 限定 ±32 行（我们只需要 32 世界 px 以内）；
  3) 编码成 R8：v = round(255 * sqrt(min(d,32)/32))，并用解码回读做一致性检查。

用法：& "<python>" v1122\\04-原型\\probe_edt.py [--dy 32]
"""
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
ID_PATH = ROOT / "src" / "ZhanGuo.Game" / "assets" / "map" / "nation_id_8192.png.bin"
MAX_D = 32.0
dy_max = 32
if "--dy" in sys.argv:
    dy_max = int(sys.argv[sys.argv.index("--dy") + 1])

t0 = time.time()
a = np.asarray(Image.open(ID_PATH))
H, W = a.shape
print(f"id map {W}x{H}  ({H*W/1e6:.1f} Mpx)  load {time.time()-t0:.1f}s")

edge = (a != np.roll(a, 1, 0)) | (a != np.roll(a, 1, 1))
print(f"edge px {int(edge.sum())}  ({time.time()-t0:.1f}s)")
del a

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
# 整行没有边缘：先给饱和值，等竖直合成用邻行补
g = np.where(g >= BIG * BIG, np.float32(MAX_D * MAX_D * 4), g)
print(f"row pass {time.time()-t1:.1f}s")

# ---- 2) 竖直合成 ----
t2 = time.time()
h = np.full((H, W), np.float32(MAX_D * MAX_D * 4), dtype=np.float32)
for dy in range(-dy_max, dy_max + 1):
    c = np.float32(dy * dy)
    if dy > 0:
        np.minimum(h[dy:], g[: H - dy] + c, out=h[dy:])
    elif dy < 0:
        np.minimum(h[: H + dy], g[-dy:] + c, out=h[: H + dy])
    else:
        np.minimum(h, g, out=h)
print(f"vertical pass {time.time()-t2:.1f}s  (dy=±{dy_max})")
del g

# ---- 3) 编码/解码一致性 ----
t3 = time.time()
d = np.sqrt(h, out=h)  # in-place sqrt
np.minimum(d, np.float32(MAX_D), out=d)
enc = np.rint(255.0 * np.sqrt(d / np.float32(MAX_D))).astype(np.uint8)
dec = np.float32(MAX_D) * (enc.astype(np.float32) / 255.0) ** 2
err = np.abs(dec - d)
print(f"encode {time.time()-t3:.1f}s  max_err={float(err.max()):.3f} world px  "
      f"mean_err={float(err.mean()):.3f}")

# 门禁 G1'：d<=0.5 的像素 vs 边缘像素
near = (d <= 0.5)
inter = int((near & edge).sum())
union = int((near | edge).sum())
print(f"G1' IoU(d<=0.5 vs edge) = {inter/union:.4f}")

print(f"TOTAL {time.time()-t0:.1f}s   "
      f"peak-ish arrays: g/h 2×{H*W*4/1e6:.0f} MB float32")
