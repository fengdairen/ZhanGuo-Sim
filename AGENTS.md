# AGENTS.md — 工作区约定

本文件给任何接手本工作区的 AI 助手看。

## 第一件事

**按顺序读 `docs/00-项目总览.md`，再看 `docs/README.md` 索引。**
那一份包含：用户画像、项目目标、五层架构摘要、崇祯的结构与教训、现有资产、已拍板/未定事项、工程铁律、协作偏好。

不要跳过它直接动手。

## 项目一句话

《战国演义》——单机战国文字国策模拟。玩家写国策 → LLM 解析成结构化意图 → 确定性代码结算五层 → 奏报回玩家。

## 当前阶段

**M0 已完成**：`ZhanGuo.Core` 已能脱离 Excel 计算全部公式，校验器 284 项全通过、偏差 0。
**地图层数据已完成**：1040 城邑（30 都 / 61 城 / 949 邑）+ 54 部族，全部命名、人口已填；
**地图数据字段/join/坑见 `docs/2-数据/28-地图数据-给Agent的字段与取用.md`；`data/map/README.md` 是数据目录入口。**
但 `ownership.csv` 目前 1040 行 owner 全空，地图侧以 `faces.json` 的 289 个面/`borders.json` 的 claims 为准（见 `docs/3-工程/36-地图位图方案.md`）。
**Godot 舆图有两条线**：
- `src/ZhanGuo.Game`（旧）：折线国界方案，产物已被 `docs/3-工程/41` 判死，**冻结作同机 A/B 对照**，不要再往里加功能；
- `src/ZhanGuo.Map`（新，P 社方案）：地块号 RG8 位图 + `parcel_owners.csv` 归属表 + 距离场国界 shader。已用 **107 块**跑通烘焙→渲染：G1' IoU 1.0000、G2' 国界不落水 0.0000、G5 绝对值未达但 4/6 场景不劣于旧渲染器。见 `docs/3-工程/42-地块ID图与P社渲染器.md`。

**当前优先级是画地块（P0，约 2000 块）**；入口是 **诸侯编辑器 → 地块编辑器**（`dist/lords/parcel_editor.html`），
画完点「重烘距离场」（`bake_parcel_dist.py`，16.7 s）即可。**像素图是真相**：`parcel_id_8192` 由编辑器写，
`bake_parcel_id.py` 默认拒绝从 claims 重画（要重烘加 `--redraw`），边界在 shader 里由距离场+归属现算。
数据层国策/数值界面暂缓，M1（回合推进 + 事件日志 + 回放）顺延。

## 已知风险（动手前先看）

见 `docs/3-工程/32-风险与评审.md`：

1. **`data/events.jsonl` 从未生成**——变更单写入链路"测过但没用过"，M1 前必须真跑一次
2. **`ownership.csv` 与 `faces/claims` 两套归属尚未对齐**——1040 城无主，289 面有国；M1 按城算税基前必须解决
3. **文档的状态段最容易腐坏**——推进里程碑时务必回头改「当前状态」这类段落
4. **推送需要 `danger-full-access`**——沙箱禁止创建管道，`git push` 会报 `couldn't create signal pipe`

## 工作区结构

```
/
├── 诸侯编辑器.cmd                  新入口：像素图时代的工作台（地块编辑器；WPF + 内嵌 WebView2）
├── 启动台.cmd                      旧入口：构建并打开本地工具台（保留到诸侯编辑器补齐功能）
├── 备份.xlsm                       数据模板（只读参考，别改）
├── Godot_v4.7.2-stable_mono_win64/  Godot 4.7.2 .NET 版（181 MB，不进库）
├── assets/                         源图与 PSD（source/ 七张原图、ditu.psd，不进库）
├── data/                           state.json + map/（城邑/部族/人口/归属/经济 + rivers/ vector/）
├── archive/                        归档：矢量时代的编辑器与生成器（2026-12-03-矢量时代/）
├── dist/                           产物：index.html、lords/、map-review/、water-editor/
├── docs/                           00 入口 + 1-设计 … 6-推演记录（见 docs/README.md）
├── materials/                      用户提供的原始材料（推演风格 / 军事设计）
├── src/
│   ├── ZhanGuo.Core/               纯公式（无 UI 依赖）
│   ├── ZhanGuo.Workbench/          WPF 数据台（编辑期）
│   ├── ZhanGuo.Verify/             校验器
│   ├── ZhanGuo.Lords/             诸侯编辑器（WPF + WebView2；根目录 诸侯编辑器.cmd）
│   ├── ZhanGuo.Launcher/           本地工具台（旧入口；烘焙/门禁暂时还在里面）
│   ├── ZhanGuo.Game/               Godot 舆图·旧（折线国界，冻结对照）
│   └── ZhanGuo.Map/                Godot 舆图·新（P 社方案：地块号+归属表+距离场）
└── tools/
    ├── launcher/cmd-archive/        2026-11-29 归档的旧 .cmd（不再能直接跑）
    ├── pipeline/                   当前在用的脚本
    ├── smoke/                      冒烟测试
    └── legacy/                     历史脚本（不再维护）
```

**新增文件前先看 `docs/3-工程/33-目录结构.md`。**

## 构建与运行

日常入口：双击 **`诸侯编辑器.cmd`** 做地块编辑（WPF + 内嵌 WebView2）；烘焙/门禁暂时还在 **`启动台.cmd`**（`src\ZhanGuo.Launcher`，见 `docs/3-工程/43`）。
下面这些是它的等价手敲版，给脚本/自动化用。

构建前必须重定向 .NET 的写目录（沙箱不允许写用户目录）：

```powershell
$env:DOTNET_CLI_HOME = "<repo>\.cache\dotnet"
$env:NUGET_PACKAGES  = "<repo>\.nuget\packages"
$env:DOTNET_CLI_UI_LANGUAGE = 'en'   # 中文错误信息在 GBK 控制台下会乱码

dotnet build src\ZhanGuo.Workbench -c Release
dotnet run  --project src\ZhanGuo.Verify -- <repo>    # 公式校验，exit 0 即通过
python tools\pipeline\export_state.py                          # xlsm → JSON

# Godot 舆图·新（4.7.2 mono / .NET 10，P 社方案）
python tools\pipeline\bake_parcel_dist.py      # 距离场 + 拾取图 + G1' 门禁（16.7 s，默认不吃矢量）
python tools\pipeline\bake_parcel_id.py --redraw  # 只有在"要从矢量重烘 ID 图"时才跑（会覆盖编辑器的像素）
python tools\pipeline\derive_parcel_owners.py  # 临时归属（旧 289 面回填，P0 完成后废弃）
dotnet build src\ZhanGuo.Map -c Debug
.\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64.exe --path src\ZhanGuo.Map
.\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe --headless --path src\ZhanGuo.Map -- --map-smoke
.\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe --path src\ZhanGuo.Map -- --map-bench
.\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe --path src\ZhanGuo.Map -- --map-shot --center=6800,3700,1.0
# 门禁：& "<python>" v1122\03-门禁\audit_parcel_borders.py（G2'/G2c'）
```

## 环境备注（踩过的坑）

- Python 用 `load_workspace_dependencies` 返回的解释器路径，已装 openpyxl / pandas / Pillow / numpy。
  **系统 `python` 不一定有 Pillow**；跑 `bake_map.py` 用 `构建地图位图.cmd` 或上面的 bundled 路径。
- **PowerShell 控制台输出中文会乱码**（GBK/UTF-8 混淆）。
  对策：脚本把结果写成 UTF-8 文件，再用 `read` 工具读；不要靠 stdout 看中文。
- `.xlsm` 用 `openpyxl.load_workbook(..., keep_vba=True)` 读取；**不要改名成 .xlsx**。
- VBA 源码是压缩存储的，直接抽字符串只能看到片段；目前已知宏只有辅助按钮（算账 / + / -）。
- **启动 GUI 进程必须重定向 stdio**，否则子进程继承管道会让命令挂起：
  ```powershell
  Start-Process $exe -PassThru -RedirectStandardOutput out.txt -RedirectStandardError err.txt
  ```
- **NuGet 在当前网络下不可达**（SSL 认证失败）。Godot 的 `Godot.NET.Sdk` 走
  `GodotSharp/Tools/nupkgs` 本地源（`src/ZhanGuo.Game/NuGet.config`），所以 C# 工程能离线构建；
  WPF 发布仍只能框架依赖。
- `dotnet new` 会因为写 `.dotnet` 哨兵文件而被沙箱拒绝；直接手写 `.csproj` 更省事。
- **Godot 在沙箱里跑要重定向 `APPDATA`**，否则 `user://logs` 创建失败：
  ```powershell
  $env:APPDATA = "<repo>\.cache\appdata"
  ```

## 文档约定

结论必须带标记：

- `[已证实]` — 有官方技术文、补丁日志或玩家实测佐证
- `[推测]` — 由现象反推，逻辑自洽但无直接证据
- `[判读]` — 作者的分析意见
- `[待验证]` — 需要实测或用户确认

## 工程铁律

1. 模型不碰模拟器（经济/军事的数值只能由代码写）
2. M0–M2 不接 LLM
3. Excel 是编辑期工具，运行期用 JSON/SQLite
4. 结算是纯函数，可回放，无副作用
5. 变更单必须带 `assumptions` 与 `unparsed`

## 协作偏好

- 先调研、再分析、最后动手；不要跳过论证直接给方案。
- 要具体数字和证据链，不要空泛设计辞藻。
- 金额/规模类判断必须绑定投入规模（曾因"20 万很少"被纠正）。
- 用户是先秦史内行 + 游戏策划 + C# 开发者：可以直接谈架构与实现，不要科普常识，也不要编历史细节。
- 中文交流。

## 已被否决的方案（不要重提）

- 群服 / 多人在线（用户要单机）
- 让 LLM 直接写数值字段
- 用超长上下文维持记忆
- Excel 作为运行期状态
- 先做游戏再考虑工具化

理由见 `docs/4-决策/40-决策日志.md`。

