# data/map 数据入口（给 Agent）

> 这是 `data/map/` 的快速入口，不是数据本体。完整字段、关系、坑和查询配方见
> [`docs/2-数据/28-地图数据-给Agent的字段与取用.md`](../../docs/2-数据/28-地图数据-给Agent的字段与取用.md)。

## 先读这五条

1. 坐标是 **9101 × 8509 画布像素**，左上角原点，x 右、y 下；不是经纬度。
2. 城邑/部族/人口的量是 **万**；`economy.csv` 产值用 **千人**，`pop × 10`。
3. 城名**不唯一**（1040 城只有 936 个名字）；join 一律用 `id`。
4. `ownership.csv` 当前 **1040 行全空**；`faces.json.nation` 是**地块归属**，不是城邑归属。
5. `faces.json` **没有持久 id**；需要面时用 `borders.json.claims.seed` + 点在多边形内。

## 权威文件

| 文件 | 内容 |
|---|---|
| `nodes.csv` | 1040 城邑：`id,name,kind,x,y,pop,source` |
| `regions.csv` | 54 部族中心点：`id,name,x,y,pop,source,note` |
| `populations.csv` | 1094 条人口：`id,city_id,group,amount,note` |
| `ownership.csv` | 城邑归属：`city_id,owner,faction,note`（当前全空） |
| `economy.csv` | 城邑经济：`city_id,development,base,household,note` |
| `groups.csv` | 人群库：`name,note`（当前 1 条） |
| `group_anchor.csv` | 人群→城锚点（待填，当前 anchor 全空） |
| `nations.json` | 29 国：`id,name,state,color` |
| `borders.json` | 272 条边 + 289 个 claim；地块几何/归属的唯一来源 |
| `rivers/river_segments.json` | 182 河段 + 31 湖 + 3 海岸；河网/湖泽/海岸的唯一来源 |

## 派生文件（可重建，不要当原始记录）

`faces.json`（289 面，派生快照）、`vector/rivers_w.json`（182 条带宽度）、`vector/rivers.json`、`vector/rivers_meta.json`（179 河/182 段）、`vector/river_labels.json`（179）、`vector/lakes_drawn.json`（31）、`vector/coast_drawn.json`（3）、`vector/sea_from_coast.json`（1 个面）、`vector/mount.webp`（美术）。

## 不要当权威读

`map_edited.csv`、`names_all_done.csv`、`names_all_v2.csv`、`review*.csv`、`clusters.csv`、`regions_candidates.csv`、`regions_filled.csv`，以及 `_editor/`、`_backup/`、`_archive/`。

## 常用命令

```powershell
python tools\pipeline\audit_map_data.py
python tools\pipeline\bake_map.py
python tools\pipeline\check_docs.py
```
