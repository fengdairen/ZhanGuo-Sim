# 42 · 地块 ID 图与 P 社渲染器（新工程 `src/ZhanGuo.Map`）

> 状态：**P1 烘焙 + P2 渲染跑通**（2026-11-29，用编辑器里已画的地块验证；写文档时 107 块，随后长到 108 块）。
> 方案依据 [../../v1122/01-路线/11-P社方案-渲染与数据模型.md](../../v1122/01-路线/11-P社方案-渲染与数据模型.md)，路线 [10](../../v1122/01-路线/10-生产路线v2.md)。
> 旧渲染器 `src/ZhanGuo.Game` **冻结不删**，只作同机 A/B 与旧截图基线；折线国界链路（`MapBorderMesh` / `nation_borders.txt`）在新工程里**不存在**。

---

## 0. 一句话

**位图只记"第几号地块"（8192 RG8），归属是一张 4096×1 的表，国界由 shader 用距离场现场算**——打下一块地只改表里一个字节，不重烘地图。

## 1. 三层职责（互不重叠）

| 层 | 内容 | 何时变 | 存在哪 |
|---|---|---|---|
| 几何（编辑期） | 地块边界多边形/洞 | 人改地图时 | `data/map/borders.json` 的 `claims`（编辑器产出） |
| 身份（烘焙，静态） | 地块号位图 + 地块边界距离场 + 拾取图 | 同上 | `src/ZhanGuo.Map/assets/map/parcel_*.bin` |
| 归属（运行期） | 地块 → 国号 | 每回合 | `parcel_owners.csv` → 运行时 4096×1 R8 纹理（4 KB） |

三条铁律：位图里不出现国号；归属变化不触发烘焙；地块号只增不减、永不复用（当前 p0001–p0118，退役 11 个）。

## 2. 烘焙产物（`src/ZhanGuo.Map/assets/map/`）

| 文件 | 规格 | 大小 | 作用 |
|---|---|---|---|
| `parcel_id_8192.png.bin` | RG8 8192×7659（PNG La8：L=id低字节、A=高字节） | 165 KB | 唯一身份来源 |
| `parcel_dist_8192.png.bin` | R8，`v=round(255·sqrt(min(d,32)/32))`，d 单位 texel | 595 KB | 国界线宽/AA + 内侧渐变 |
| `parcel_pick_2048.png.bin` | RG8 2048×1914（1/4 最近邻） | 18 KB | CPU 拾取/悬停 |
| `parcel_owners.csv` | `parcel_id,nation_index,nation_id,...,share` | 4 KB | 归属表（**当前是旧 289 面临时回填**） |
| `nations.txt` | 29 国 index/id/name/state/color | 3 KB | 调色板与面板 |
| `parcel_palette_2048.txt` | 2048×1 RGBA8 | 1 KB | 「一地一色」调试 |
| `parcel_meta.txt` | canvas/id_size/pick_size/parcels | <1 KB | 元数据 |

烘焙命令（约 **37 s** 全量；只画完新地块时只需前两条）：

```powershell
$py = "C:\Users\23198\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
& $py tools\pipeline\prepare_map_project.py    # 数据快照 + 字体/山地（干净 clone 后跑一次）
& $py tools\pipeline\bake_parcel_id.py         # 8 s：ID 图 + 一地一色核对图 + 体检报告
& $py tools\pipeline\bake_parcel_dist.py       # 28 s：距离场 + 拾取图 + G1' 门禁
& $py tools\pipeline\derive_parcel_owners.py   # 1 s：临时归属（旧 289 面按像素多数回填）
```

> 耗时拆解：EDT 竖直合成 19 s、PNG 编码 3 s；ID 图烘焙 8 s（含 9101×8509 一地一色图）。
> 预算 25 s 指的是"派生"这一段，目前 28 s **略超**，下一步是 dy 窗口收到 ±20 或改行块并行。

## 3. 渲染：两个全屏 pass + 现有水系

```
MapView
├─ 纸面/装裱/陆地底（MapFrameLayer，四角角度已归一到 [0,Tau)，修 41 §2.4）
├─ 海面 + 地块界/湖/河（MapGeometryCache，保持式静态网格，片元算线宽/AA）
├─ 填色 quad（1×1 白纹理 + shader：parcel→owners→palette，4 子采样/1x 时切单点）
├─ 国界 pass（1×1 白纹理 + shader：距离场 → 两侧地块 → 两侧归属）
├─ 海岸线（压在国界之上，入海口不被国界切）
├─ 城邑 MultiMesh（1040 个点，1 draw call）+ 屏幕空间地名
└─ UI（CanvasLayer 10）
```

关键实现（每条都踩过）：

1. **跨边界取对面地块要"两侧都采、步长 ≥2.5 texel"**。只沿距离场梯度采一侧，在 1.5x 下会因 nearest 采样落回原 texel，国界碎成深浅交替的虚线；
2. `d` 从距离场解出后**在世界 px 空间**比线宽：`halfw=(2.8/2)/zoom`，屏幕宽度恒定；AA 取 `max(0.75/zoom, 1.2·texel)`；
3. 国界 pass 里 `n0==0 || n1==0` 直接不画——沿岸国界交给海岸线（G2' 断言）；
4. 填色在 `zoom≥0.6` 切单点采样（`fast_fill`），阶梯由 2.8 px 国界盖住；
5. 调试：「一地一色」开关（右侧面板/按 `P`）直接用 `parcel_palette` 上色，α 0.55，用来肉眼核对 ID 图。

## 4. 门禁结果

| 门禁 | 判据 | 结果 |
|---|---|---|
| **G1'** 距离场 ↔ 地块边界 | IoU ≥ 0.99 | **IoU = 1.0000**，编码误差 max 0.123 texel（[报告](../../v1122/03-门禁/reports/parcel-dist-gate.txt)） |
| **G2'** 国界不落水 | 任一侧为 0 的比例 = 0 | **0.0000**；45375 个相邻对里国界 5921、内部线 23784、沿岸/未归属丢弃 15670（34.5%）（[报告](../../v1122/03-门禁/reports/parcel-borders-gate.txt)） |
| **G2c'** 归属覆盖 | 有位图的地块 100% 在表里 | PASS，107/107 |
| **G4** 视觉基线 | 4 固定视口截图 | fit / 1x / 1.5x 鲁齐界 / 选中鲁 / 一地一色，五张在 `.cache/appdata/.../map_shot_g4-*.png` |
| **G5** 性能 | 6 场景 p95 ≤ 8.5 ms、>16.67 ms ≤1% | **未达绝对阈值**，见下表 |

### 截图（1600×900 视口，2026-11-29）

| 视口 | 图 |
|---|---|
| 全图 fit（107 块只占 3.14%，其余是陆地底色） | ![fit](img/parcel-map-fit.png) |
| 1x 齐地（同国内部地块细线） | ![1x](img/parcel-map-1x.png) |
| 1.5x 鲁/齐国界 | ![border](img/parcel-map-border.png) |
| 选中鲁（国界按观察方国色加粗） | ![select](img/parcel-map-select.png) |
| 一地一色调试（按地块号取色） | ![parcels](img/parcel-map-idcolors.png) |

### G5 实测（1600×900，RTX 4060 Laptop，关 VSync，Debug 程序集，600 帧/场景）| 场景 | 新工程 p95 | 旧工程同机 p95 | over60（新） |
|---|---:|---:|---:|
| fit | 9.04 | 8.40 | 6/600 |
| 1x | 8.85 | 10.16 | 0/600 |
| 1.5x | 8.56 | 8.23 | 0/600 |
| 1.5x 平移 | 8.95 | 10.93 | 1/600 |
| 连续缩放 | 11.02 | 14.84 | 12/600 |
| 滚轮缩放 | 10.07 | 11.16 | 4/600 |

- **结论要连着说**：新渲染器在 **4/6 场景不劣于旧渲染器**（平移/连续缩放明显更好），但 **8.5 ms 的绝对阈值在这台机器今天跑不到**——旧渲染器同样跑不到（8.23–14.84）。
  归档里"p95 ≤ 8.5"是 11-22 那晚的机器状态，今天同机复测旧工程就已经超标。`[已证实：本机]`
- VRAM **358–360 MB**（地块 125 + 距离场 63 + 山地 77 + 字体/图集）；draw 518–850。
- 连续缩放 12/600 帧超 16.67 ms（2%），是本轮唯一"结构性"未达标项，下一步优先查：缩放时每帧全量重排地名（labels≈0.67 ms CPU）+ 两遍全屏采样。

> G3'（线宽缩放无关）**没测成**：用截图阈值法量线宽，1x 中位 1 px、1.5x 中位 2 px、p90 都是 4 px，被地名/河流像素污染，不可信。
> 代码上它是构造性保证（`halfw/zoom`），但要拿数据说话还得做"同一段边界、无地名、垂直扫描"的专项测量，**本轮不宣称 PASS**。

## 5. 已知问题 / 未做

1. **只有 107 块**（P0 还在画），整幅图 3.14% 有地块；剩余区域是陆地底色，不是缺陷；
2. `parcel_owners.csv` 是**临时数据**：旧 289 面按像素多数回填（齐 58 / 越 20 / 鲁 18 / 楚 6 / 宋 2 / 邹 2 / 倪 1）。真实认领要在编辑器里做（按城/刷子/分组），届时整表重写；
3. **G5 绝对值未达标**，见上；时间盒到期应冻结观感、转入 M1；
4. 右上角海面仍未建模（`sea_from_coast` 只有 1 环，覆盖 18% 画布），全图右上仍是土黄；属数据决策（[10 §7](../../v1122/01-路线/10-生产路线v2.md)）；
5. 内部地块线 α 0.22 是这轮临时定的观感值，等高倍截图/你过目后再定；
6. 距离场烘焙 28 s 略超 25 s 预算；`parcel_dist` 用 `filter_linear`，理论上 1.5x 边缘有 <1 texel 软化。

## 5.5 归属维护（2026-11-29 新增）

**地块归属控制台**：`dist/map-review/parcel_owners.html`（生成器 `tools/pipeline/make_parcel_owners_editor.py`）

| 操作 | 行为 |
|---|---|
| 左侧选国家 | 之后左键分配都用它；（无主/橡皮）表示清空 |
| 左键单击 / 按住滑动 | 把地块分配给所选国家（刷子） |
| 右键单击（不拖动） | 取消该地块的分配 |
| 右键 / 中键拖动 | 平移镜头 |
| 滚轮 | 以光标为中心缩放 |
| 「显示地块名」勾选 | 在地块中心画名字（太小/出屏的地块自动跳过）；状态记在本机 localStorage |
| `Ctrl+S` / 自动 1.2 s | 写 `data/map/parcel_owners.csv`（服务端保留 30 份备份） |

流程：控制台改归属 → 启动台「同步归属到运行时（控制台 → 游戏）」= `derive_parcel_owners.py`
→ 重启 Godot。**不需要重烘 ID 图/距离场**（地块几何没变，这正是 P 社方案的意义）。

**画完新地块后怎么走（2026-11-29 补）**：

| 步 | 在哪 | 说明 |
|---|---|---|
| 1 | 边界编辑器 | 画完自动保存（状态栏出现"已保存 hh:mm:ss"）。没保存的新地块，下游看不到 |
| 2 | 归属控制台 | **切回窗口会自动同步地块**（`focus`/`visibilitychange` → 重读 `borders.json`，保留已分配）；也可点「重新载入」 |
| 3 | 归属控制台 | 给新地块分配国家 → 保存（或 Ctrl+S） |
| 4 | 启动台 → 烘焙与门禁 | 点 **「一键重建（ID→距离场→归属）」**：几何变了必须走这条；它会顺带写 `nations.txt`/`nation_centroids.csv` |
| 5 | 重启 Godot | 看新地块 |

> 只改归属、不改几何：跳过第 4 步，只点「同步归属到运行时」即可。

### 地方势力（第二层归属，2026-11-29）

势力 = **没有独立外交、有独立税收、上缴贡赋的半独立政权**（如齐国境内的田氏）。

| 环节 | 做法 |
|---|---|
| 数据 | `data/map/factions.json`（id/name/nation/tribute）；`parcel_owners.csv` 的 `faction` 列存势力 id |
| 归属器 | 左侧先选国；下方出现该国的势力列表（`（直辖）` + 各家族 + `＋ 新增势力`，`✎` 改名）。选势力后左键刷、右键清除 |
| 烘焙 | `derive_parcel_owners.py` 写 `faction_owners.csv` / `factions.txt` / `faction_centroids.csv`；势力色 = 国色同色系调深浅 |
| 渲染 | 右侧图层开「势力模式」：有势力的地块按势力色，没有的回落到国色；地名换成势力名（隶书，按面积定字号） |
| 命令 | `--faction` 可直接以势力模式截图 |

权威顺序：`data/map/parcel_owners.csv` 存在就以它为准；不存在才退回"旧 289 面按像素多数回填"。

**地块命名弹窗**（边界编辑器）：生成地块后自动弹出，列出"城邑在该地块内"的名字（按人口降序）
n 选一，外加一个"其他"输入框；`Enter` 确认、`Esc` 跳过。名字写回 `borders.json.claims[].name`。

## 6. 命令

```powershell
$env:DOTNET_CLI_HOME = "$PWD\.cache\dotnet"; $env:NUGET_PACKAGES = "$PWD\.nuget\packages"
$env:DOTNET_CLI_UI_LANGUAGE='en'
dotnet build src\ZhanGuo.Map -c Debug          # 引擎只加载 Debug 程序集

$env:APPDATA = "$PWD\.cache\appdata"           # 沙箱里 user:// 写不进去
Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64.exe --path src\ZhanGuo.Map

# 冒烟 / 截图 / 基准 / 门禁
..._console.exe --headless --path src\ZhanGuo.Map -- --map-smoke
..._console.exe --path src\ZhanGuo.Map -- --map-shot --center=6800,3700,1.0 --shot-name=x
..._console.exe --path src\ZhanGuo.Map -- --map-bench --bench-frames=600
..._console.exe --path src\ZhanGuo.Map -- --map-shot --select=lu --locate
..._console.exe --path src\ZhanGuo.Map -- --map-shot --parcels --center=6800,3700,1.0   # 一地一色
```

冒烟输出（2026-11-29 00:38，地块长到 108 块后）：`MAP_SMOKE_OK parcels=108 owned=108 nations_used=7 id=8192x7659 texel=1.1110 sea=1 lakes=31 rivers=182 coast=3 cities=1040 nations=29`

## 7. 代码/脚本位置

| 文件 | 作用 |
|---|---|
| [tools/pipeline/bake_parcel_id.py](../../tools/pipeline/bake_parcel_id.py) | claims → RG8 ID 图、一地一色图、调色板、体检报告 |
| [tools/pipeline/bake_parcel_dist.py](../../tools/pipeline/bake_parcel_dist.py) | 精确 EDT（8SSEDT 行+竖合成）→ 距离场、拾取图、G1' 门禁 |
| [tools/pipeline/derive_parcel_owners.py](../../tools/pipeline/derive_parcel_owners.py) | 临时归属回填（旧 289 面，P0 完成即废弃） |
| [v1122/03-门禁/audit_parcel_borders.py](../../v1122/03-门禁/audit_parcel_borders.py) | G2'/G2c' 离线断言 |
| [src/ZhanGuo.Map/Runtime/MapData.cs](../../src/ZhanGuo.Map/Runtime/MapData.cs) | 资产解码（RG8→Rg8）、归属表、水系/城邑装载 |
| [src/ZhanGuo.Map/UI/MapView.cs](../../src/ZhanGuo.Map/UI/MapView.cs) | 两个 pass 的 shader、相机、地名、拾取、基准 |
| [src/ZhanGuo.Map/UI/MapWaterLayers.cs](../../src/ZhanGuo.Map/UI/MapWaterLayers.cs) | 海/湖/河/海岸静态网格 + 描线材质（旧工程已验证） |
| [src/ZhanGuo.Map/UI/MapFrameLayer.cs](../../src/ZhanGuo.Map/UI/MapFrameLayer.cs) | 装裱/做旧（含四角角度修复） |
| [src/ZhanGuo.Map/MapViewerRoot.cs](../../src/ZhanGuo.Map/MapViewerRoot.cs) | `--map-smoke/--map-shot/--map-bench/--center/--select/--locate/--parcels` |


## 附：边界改为运行时计算（2026-12-03）

按 P 社 的做法，边界不再读烘出来的 `parcel_border_mask` / `border_color`，而是在边界 shader 里现算：

- 距离：`parcel_dist`（到最近地块边界的距离，世界 px）；
- 归谁：`parcel_map` 取两侧地块号 → `owners` 取国家 → `palette` 取国色；
- 线宽按屏幕像素（`width_px / zoom`），国界带一圈只在拉远时出现的淡晕；
- 国界颜色 = 两侧国色各半再压暗（不再有 `border_color_tex`）。

实测（1.00x，同一视角）：

| 版本 | FPS | 帧 | VRAM | Draw |
|---|---:|---:|---:|---:|
| 烘好的掩码 | 187 | 10.80 ms | 1198 MB | 597 |
| 运行时计算 | 178 | 5.43 ms | **600 MB** | 597 |

显存少一半，是因为 12288 宽的掩码与颜色图不再加载。`--mask-borders` 可退回旧路径做对照。

对比图：`img/border-dist-default.png`（左旧右新）。
