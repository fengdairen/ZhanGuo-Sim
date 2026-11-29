"""势力配色：同国同色系，但必须一眼能和国家色区分。

规则（服务端与烘焙共用，保证控制台和游戏里颜色一致）：
  以色相为基础，按势力序号转 25°（0.07 圈）；
  偶数号提亮 +0.20、奇数号压暗 -0.18；
  饱和度略提，避免灰扑扑。
"""

from __future__ import annotations

import colorsys


def _hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = (h or "#888888").lstrip("#")
    if len(h) != 6:
        h = "888888"
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    c = [max(0, min(255, round(v * 255))) for v in (r, g, b)]
    return "#" + "".join(f"{v:02x}" for v in c)


def faction_color(nation_hex: str, i: int) -> str:
    """该国第 i 个势力（0 起）的颜色。"""
    r, g, b = _hex_to_rgb(nation_hex)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    h = (h + 0.07 * i) % 1.0
    l = max(0.16, min(0.86, l + (0.20 if i % 2 == 0 else -0.18)))
    s = max(0.05, min(0.85, s * 1.1 + 0.05))
    return _rgb_to_hex(*colorsys.hls_to_rgb(h, l, s))
