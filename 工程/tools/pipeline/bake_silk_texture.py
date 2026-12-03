#!/usr/bin/env python3
"""生成绢纹贴图 assets/map/silk_512.png（可平铺，CanvasItem 乘法混合用）。

近看要让地块色"透到绢本上"，靠两层：
1) 纸底本身有绢纹（本文件生成的纹理，乘法混合，只压暗几个百分点）；
2) 地块填充半透明，露出纸底。
纹理必须可平铺：所有分量都用整数频率正弦叠加，512 边界自然衔接。

用法：
    & "<python>" tools/pipeline/bake_silk_texture.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "工程" / "src" / "ZhanGuo.Map" / "assets" / "map" / "silk_512.png"
SIZE = 512


def main() -> int:
    rng = np.random.default_rng(20261129)
    y, x = np.mgrid[0:SIZE, 0:SIZE].astype(np.float64)

    # 经线/纬线：8 texel 一个周期，互相垂直，相位略错开
    warp = np.sin(2 * np.pi * (x / 8.0))
    weft = np.sin(2 * np.pi * (y / 8.0) + 0.9)
    weave = 0.55 * warp + 0.45 * weft

    # 纤维：低频、各向异性（沿经线方向拉长），频率取整数保证平铺
    fiber = np.zeros_like(weave)
    for k, (fx, fy) in enumerate([(3, 61), (7, 97), (13, 151), (2, 233), (29, 41)]):
        phase = rng.uniform(0, 2 * np.pi)
        fiber += np.sin(2 * np.pi * (fx * x + fy * y) / SIZE + phase) / (k + 1.6)

    # 细颗粒（用整数频率的伪随机正弦叠加，仍可平铺）
    grain = np.zeros_like(weave)
    for k in range(8, 24):
        fx, fy = int(rng.integers(1, 6)), int(rng.integers(1, 6))
        grain += np.sin(2 * np.pi * (k * x + (k + 3) * y) / SIZE + rng.uniform(0, 6.28))
    grain /= 16.0

    value = 246.0 + weave * 2.2 + fiber * 1.8 + grain * 2.0
    value = np.clip(value, 232, 255)

    rgb = np.stack([value, value * 0.995, value * 0.985], axis=-1).round().astype(np.uint8)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, "RGB").save(OUT, optimize=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB, {SIZE}x{SIZE}) "
          f"range={value.min():.0f}-{value.max():.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
