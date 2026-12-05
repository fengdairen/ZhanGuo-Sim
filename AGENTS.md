# AGENTS.md — 工作区约定

本文件给任何接手本工作区的 AI 助手看。

## 第一件事

按顺序读 **`docs/00-项目总览.md`**，再看 **`docs/README.md`**。那一份包含：用户画像、项目目标、现状、目录、铁律。

不要跳过它直接动手。

## 项目一句话

《战国演义》——单机战国文字国策模拟。玩家写国策 → LLM 解析成结构化意图 → 确定性代码结算五层 → 奏报回玩家。

## 当前阶段（2026-12-05）

- **数值层**：`ZhanGuo.Core` 已脱离 Excel，纯公式；校验 284 项全过、0 偏差。
- **地图数据**：1040 城邑（30 都 / 61 城 / 949 邑）+ 54 部族，命名与人口齐全。
- **地块**：865 块 / 目标约 1000（上限），用诸侯编辑器的地块编辑器画。
- **水系**：182 河 / 31 湖 / 3 海岸，已像素化并定稿。
- **舆图**：Godot 4.7.2；填色、边界、河流、湖泊、海岸、海面**全部由像素派生**；**国 → 地方势力 → 地块**三级点选（右键/Esc 清空）；**530 MB 显存 / 170–240 fps**（2026-12-05 瘦身后），最大缩放 2.6×。
- **归属**：`parcel_owners.csv` 走地块（789/865 有主、29 国）；`ownership.csv`（按城）仍空。
- **回合结算（M1）**：未开始。

## 一棵树（2026-12-05 瘦身后）

```
/
├── 诸侯编辑器.cmd        ← 唯一入口：地块/河流/国家/归属/烘焙/舆图
├── 备份.xlsm             ← 数据模板（只读）
├── AGENTS.md / README.md / .gitignore
├── 策划文档/             ← 数据结构与系统规则（意图）
├── docs/                 ← 工程现状：00–06 + README 索引
├── data/                 ← 城邑/部族/人口/归属/经济/水体 LUT + parcel_names.csv
├── assets/               ← 只剩舆图美化纹理源（source/山地纹理.png）
├── dist/                 ← 网页：lords/（编辑器）、map-review/（河流编辑器、归属控制台）
└── 工程/
    ├── src/              Core（公式）/ Verify（校验）/ Lords（编辑器外壳）/ Map（Godot 舆图）
    ├── tools/            pipeline/（烘焙与编辑器服务）、build/（打包脚本）
    ├── Godot_v4.7.2-stable_mono_win64/
    ├── third_party/nuget/  WebView2 SDK（离线源）
    ├── .cache/ .nuget/   构建缓存与包缓存
    └── build/release/    打包产物（单文件 exe）
```

## 构建与运行

日常入口：双击 **`诸侯编辑器.cmd`**（WPF + 内嵌 WebView2，端口 8765 由它自己拉起）。

构建前必须重定向 .NET 的写目录（沙箱不允许写用户目录）：

```powershell
$env:DOTNET_CLI_HOME = "<repo>\工程\.cache\dotnet"
$env:NUGET_PACKAGES  = "<repo>\工程\.nuget\packages"
$env:DOTNET_CLI_UI_LANGUAGE = 'en'
```

```powershell
dotnet build 工程\src\ZhanGuo.Lords -c Debug
dotnet run  --project 工程\src\ZhanGuo.Verify -- <repo>     # 公式校验，exit 0 即通过
python 工程\tools\pipeline\export_state.py                  # xlsm → JSON

# 舆图（Godot 4.7.2 mono / .NET 10）
dotnet build 工程\src\ZhanGuo.Map -c Debug
工程\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64.exe --path 工程\src\ZhanGuo.Map
工程\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe --headless --path 工程\src\ZhanGuo.Map -- --map-smoke

# 打包单文件 exe（自带 .NET，目标机免安装）
powershell -NoProfile -ExecutionPolicy Bypass -File 工程\tools\build\export_map_exe.ps1
```

烘焙链见 `docs/02-像素与管线.md`；改哪一层该跑哪支脚本，那里写得很清楚。

## 环境备注（踩过的坑）

- Python 用 `load_workspace_dependencies` 返回的解释器路径（已装 Pillow/numpy/openpyxl/pandas）。**系统 `python` 不一定有 Pillow**。
- **PowerShell 控制台输出中文会乱码**（GBK/UTF-8 混淆）。对策：脚本把结果写成 UTF-8 文件，再用 `read` 工具读。
- `.xlsm` 用 `openpyxl.load_workbook(..., keep_vba=True)`；**不要改名成 .xlsx**。
- **启动 GUI 进程必须重定向 stdio**，否则子进程继承管道会让命令挂起：
  `Start-Process $exe -PassThru -RedirectStandardOutput out.txt -RedirectStandardError err.txt`
- **NuGet 在当前网络下不可达**。Godot 的 `Godot.NET.Sdk` 走本地源（`工程/src/ZhanGuo.Map/NuGet.config`）；
  自包含导出要的 3 个 runtime pack 在 `工程/.cache/nuget-local/`。
- `dotnet new` 会被沙箱拒绝（写 `.dotnet` 哨兵）；直接手写 `.csproj`。
- **Godot 在沙箱里跑要重定向 `APPDATA` 和 `LOCALAPPDATA`**，否则 `user://` 和 .NET 程序集解压都会失败。
- Godot 导出会**静默降级**：publish 失败只报 WARNING，仍产出没程序集的空壳 exe。打包脚本已自带产物大小 + 冒烟验收。

## 文档约定

结论必须带标记：`[已证实]` / `[推测]` / `[判读]` / `[待验证]`。

## 工程铁律

1. 模型不碰模拟器（经济/军事的数值只能由代码写）
2. M0–M2 不接 LLM
3. Excel 是编辑期工具，运行期用 JSON/SQLite
4. 结算是纯函数，可回放，无副作用
5. 变更单必须带 `assumptions` 与 `unparsed`

## 协作偏好

- 先调研、再分析、最后动手；不要跳过论证直接给方案。
- 要具体数字和证据链，不要空泛设计辞藻。
- 金额/规模类判断必须绑定投入规模。
- 用户是先秦史内行 + 游戏策划 + C# 开发者：可以直接谈架构与实现，不要科普常识，也不要编历史细节。
- 中文交流。

## 已被否决的方案（不要重提）

- 群服 / 多人在线（用户要单机）
- 让 LLM 直接写数值字段
- 用超长上下文维持记忆
- Excel 作为运行期状态
- 先做游戏再考虑工具化
- **任何矢量/多边形作为地图几何**（2026-12-04 全面退役，连源文件已删）
