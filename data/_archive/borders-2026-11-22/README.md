# BC390 国界存档（2026-11-22，重画地块前）

> 这是**清空边界之前**的完整快照，用于回退、比对、以及给新地块自动带出初始归属。
> 原始文件已从 `data/map/` 清空（`edges: []`、`claims: []`、`faces: []`），本目录是唯一副本。

---

## 1. 里有什么

| 文件 | 内容 | 用途 |
|---|---|---|
| `borders.json` | 272 条边界线 + 289 个认领点（`version:2`、`canvas:[9101,8509]`） | **回退**：拷回 `data/map/borders.json` 即恢复全部边界 |
| `faces.json` | 289 个面（带 `nation`/`faction`/`ring`/`holes`/`area`） | 回退；也是**旧国属**的权威来源 |
| `ownership.csv` | 1040 行城邑归属（当前 owner 列全空） | 回退 |
| `city_state.json` | 城池编辑器的状态：1095 个城邑 + `owner` 表（49 个城邑已归属） | 回退；城池属性的唯一快照 |
| `nation_id_4096.png.bin` | **旧国属栅格**（4096×3830 R8，值=国号，0=水/未建模） | **给新地块自动带初始归属**（见 §3） |
| `nation_id_8192.png.bin` | 同上的 8192 版 | 精度更高，采样用 |
| `palette.txt` | 256×1 国色调色板 | 解码用 |
| `map_meta.txt` | 烘焙元数据（尺寸、国号索引表、生成时间） | 解码用 |

sha256 前 16 位（校验用）：

```
borders.json            58fac6b24f3f33fb    214594 B
faces.json              b72eebb5786d94ab    370060 B
ownership.csv           be2ea3f77d33b4b2     11469 B
city_state.json         55150bd476533e82    317453 B
nation_id_4096.png.bin  29547c7b2ea35caa     68154 B
nation_id_8192.png.bin  bb2fae681ed37237    173639 B
palette.txt             741415ef07ab7095      3355 B
map_meta.txt            836fd3f194b0b0c8      1081 B
```

## 2. 为什么保留旧国界

旧边界是**按"势力强弱的投影"画的**，不适合当地块边界（地块界要贴地理：河、山脊、海岸）。
但它的**归属信息**（哪片地归哪国）仍然是 BC390 开局史实，值得留一份栅格：
新地块画好之后，按地块质心采样这张图，就能一次性给 1000 多块地带上初始国属，再手工修正。

## 3. 给新地块自动带初始归属（草稿）

```python
# 读旧国属栅格，按新地块质心取国号
from PIL import Image
import json
img = Image.open('data/_archive/borders-2026-11-22/nation_id_8192.png.bin')
pal = json.load(open('data/_archive/borders-2026-11-22/map_meta.txt', encoding='utf-8'))['nation_index']
inv = {v: k for k, v in pal.items()}          # 国号 → 国家 id
W, H = img.size
for parcel in parcels:                          # 新地块：{"id":..,"cx":..,"cy":..}
    px = int(parcel['cx'] / 9101 * W); py = int(parcel['cy'] / 8509 * H)
    nid = img.getpixel((px, py))
    parcel['nation_guess'] = inv.get(nid, '')   # 0/未知 → 无主
```

注意：质心落在河/湖/未建模地时会取到 0，这类地块留空让人工分配；也可以改成"采样面内 N 个点取众数"。

## 4. 回退步骤

```powershell
Copy-Item data\_archive\borders-2026-11-22\borders.json data\map\borders.json -Force
Copy-Item data\_archive\borders-2026-11-22\faces.json   data\map\faces.json   -Force
python tools\pipeline\make_border_editor.py     # 重新生成编辑器（会把边界嵌进页面）
node tools\pipeline\faces.js                    # 可选：从 borders 重建 faces
```

`nation_id_*.png.bin` 只用于参考，回退地图不需要它们。
