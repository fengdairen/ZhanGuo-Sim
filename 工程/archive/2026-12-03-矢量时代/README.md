# 归档：矢量时代（2026-12-03）

这些是**矢量多边形/折线**那一代的编辑器与生成器。地块和河流改以**像素图（ID 图）为真相**之后，
它们已完成使命：能读、能查、能跑（多数依赖已一起归档），但**不再参与任何管线**。

## 为什么归档

- 地块几何的真相：`src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin`（RG8 地块号）
- 河流/湖泊/海岸的真相：`src/ZhanGuo.Map/assets/map/water_id_8192.png.bin`（R8 编号）
- 编辑入口：**诸侯编辑器**（`诸侯编辑器.cmd`）→ 地块编辑器

矢量环（`data/map/borders.json` 的 claims）目前仍是烘焙的输入（**缓存**，不是真相），
等边界/距离场改成从像素派生之后，它也会退成导出物。

## 内容

| 归档文件 | 原来是什么 |
|---|---|
| `dist/map-review/border_editor.html` | 矢量地块编辑器（画 ring、自动闭合，~500 KB 内嵌数据） |
| `tools/pipeline/make_border_editor.py` | 它的生成器 |
| `dist/map-review/city_editor.html` + `make_city_editor.py` | 按城维护归属的旧编辑器（已改为按地块） |
| `dist/map-review/names.html`、`pop_table.html` + `make_pop_table_editor.py` | 地名表 / 人口表编辑页 |
| `dist/map-review/arrangement.js`、`face_worker.js` | 边界编辑器的几何/面计算依赖 |
| `tools/pipeline/{geom,arrangement,face_worker,faces}.js` | 上面这些依赖的源文件 |
| `tools/pipeline/make_satellite_layer.py` | 给边界编辑器做卫星底图 |
| `tools/pipeline/fix_missed_snaps.py`、`realm_probe.py`、`probe_faces.js` | 边界编辑器的诊断小工具 |
| `tools/pipeline/merge_editor_export.py` | 合并编辑器导出的 claims |

## 如果要复活

1. 把文件移回原位（`git mv` 反向）；
2. 恢复 `dist/map-review/` 下的 `arrangement.js` / `face_worker.js`；
3. 启动台的「边界 / 地块编辑器」入口已在 `src/ZhanGuo.Launcher/Actions.cs` 里移除，需要时再加回来。

**不要**在它们之上继续加功能——地块编辑统一走诸侯编辑器。
