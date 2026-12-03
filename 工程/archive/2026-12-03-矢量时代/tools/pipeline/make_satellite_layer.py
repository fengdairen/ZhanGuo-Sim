"""把 assets/source/卫星.png 压成边界编辑器可用的底图层。

源图 9101×8509 RGBA PNG（142 MB），浏览器直接解码太重；
这里降到一半宽度（4550×4254）、RGB、JPEG，作为 dist/map-review/satellite.jpg 供
border_editor.html 的「卫星底图」图层使用。坐标系统与画布一致（0,0)-(9101,8509)。

用法：& "<python>" tools\\pipeline\\make_satellite_layer.py [--width 4550] [--quality 80]
"""
import argparse
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assets" / "source" / "卫星.png"
DST = ROOT / "dist" / "map-review" / "satellite.jpg"

ap = argparse.ArgumentParser()
ap.add_argument("--width", type=int, default=4550)
ap.add_argument("--quality", type=int, default=80)
args = ap.parse_args()

im = Image.open(SRC)
w, h = im.size
tw = args.width
th = round(h * tw / w)
out = im.convert("RGB").resize((tw, th), Image.LANCZOS)
DST.parent.mkdir(parents=True, exist_ok=True)
out.save(DST, quality=args.quality, optimize=True, progressive=True)
print(f"{SRC.name} {w}x{h} -> {DST.relative_to(ROOT)} {tw}x{th}  {DST.stat().st_size/1024/1024:.1f} MB")
