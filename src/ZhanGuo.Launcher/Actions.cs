using System.IO;

namespace ZhanGuo.Launcher;

public enum StepMode
{
    /// <summary>跑命令并把 stdout/stderr 收进日志。</summary>
    Capture,
    /// <summary>另起窗口（Godot / 本地服务），输出不进本窗口。</summary>
    Detach,
    OpenUrl,
    OpenFile,
    OpenFolder,
    /// <summary>若 127.0.0.1:8765 没起就拉起数据台，然后打开 Target 里的 URL。</summary>
    EnsureServer,
    /// <summary>停掉监听 8765 的进程（数据台跑旧版本/卡住时用）。</summary>
    StopServer,
    /// <summary>以管理员运行一个 .cmd（会弹 UAC）。只给"修系统关联"这种一次性动作用。</summary>
    RunElevated,
}

public sealed record Step(StepMode Mode, string Target, string[]? Args = null);

public sealed record LauncherAction(string Group, string Name, string Desc, Step[] Steps)
{
    public string PrimaryLabel =>
        Steps.Length > 0 && Steps[0].Mode is StepMode.OpenFile or StepMode.OpenFolder or StepMode.OpenUrl or StepMode.EnsureServer
            ? "打开"
            : "运行";

    public string CommandPreview => string.Join("  &&  ", Steps.Select(Preview));

    private static string Preview(Step s)
    {
        var target = Path.GetFileName(s.Target);
        if (target.Equals("python.exe", StringComparison.OrdinalIgnoreCase)) target = "python";
        if (s.Mode is StepMode.OpenUrl or StepMode.EnsureServer) return s.Target;
        if (s.Mode is StepMode.OpenFile or StepMode.OpenFolder) return $"explorer {s.Target}";
        if (s.Mode == StepMode.StopServer) return "netstat :8765 → taskkill";
        if (s.Mode == StepMode.RunElevated) return $"runas {Path.GetFileName(s.Target)}";
        var args = string.Join(" ", s.Args ?? Array.Empty<string>());
        return $"{target} {args}".Trim();
    }
}

public static class Actions
{
    public const string GroupMap = "舆图 · 新";
    public const string GroupBake = "烘焙与门禁";
    public const string GroupEditors = "编辑器（网页）";
    public const string GroupLegacy = "归档 · 旧工具";
    public const string GroupDocs = "文档与维护";

    public static readonly IReadOnlyList<string> Groups = new[]
    {
        GroupMap, GroupBake, GroupEditors, GroupDocs, GroupLegacy,
    };

    private const string ServerUrl = "http://127.0.0.1:8765";

    public static IReadOnlyList<LauncherAction> All { get; } = Build();

    private static List<LauncherAction> Build()
    {
        var repo = Repo.Locate();
        var py = Repo.Python();
        var godot = Repo.GodotConsole(repo);
        var map = Path.Combine(repo, "src/ZhanGuo.Map");
        var game = Path.Combine(repo, "src/ZhanGuo.Game");
        var shots = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "Godot/app_userdata/战国演义 · 舆图");

        var list = new List<LauncherAction>
        {
            // ---------------- 舆图 · 新 ----------------
            new(GroupMap, "构建 + 启动（Debug）", "先 dotnet build Debug，再开 Godot；引擎只加载 Debug 程序集。",
                new Step[]
                {
                    new(StepMode.Capture, "dotnet", new[] { "build", map, "-c", "Debug", "--nologo", "-v", "q" }),
                    new(StepMode.Detach, godot, new[] { "--path", map, "--", "--center=6800,3700,1.0" }),
                }),
            new(GroupMap, "仅启动（不构建）", "代码没改时用；改动过就点上面那个。",
                new[] { new Step(StepMode.Detach, godot, new[] { "--path", map, "--", "--center=6800,3700,1.0" }) }),
            new(GroupMap, "冒烟（无头）", "校验资产/水系/城邑装载，应打印 MAP_SMOKE_OK parcels=107。",
                new[] { new Step(StepMode.Capture, godot, new[] { "--headless", "--path", map, "--", "--map-smoke" }) }),
            new(GroupMap, "性能基准（6 场景，600 帧）", "约 40 s；结果打印在本窗口，同时写 user://map_bench_parcel.txt。",
                new[] { new Step(StepMode.Capture, godot, new[] { "--path", map, "--", "--map-bench", "--bench-frames=600" }) }),
            new(GroupMap, "截图 · 地块区 1x", "固定视口截图，写到 user:// 下（见日志路径）。",
                new[] { new Step(StepMode.Capture, godot, new[] { "--path", map, "--", "--map-shot", "--center=6800,3700,1.0", "--shot-name=launcher-1x" }) }),
            new(GroupMap, "截图 · 一地一色", "按地块号上色的调试图，用来核对 ID 图。",
                new[] { new Step(StepMode.Capture, godot, new[] { "--path", map, "--", "--map-shot", "--parcels", "--center=6800,3700,1.0", "--shot-name=launcher-parcels" }) }),
            new(GroupMap, "打开工程目录", "src/ZhanGuo.Map", new[] { new Step(StepMode.OpenFolder, map) }),
            new(GroupMap, "打开截图目录", "user:// 的物理位置（Godot app_userdata）。", new[] { new Step(StepMode.OpenFolder, shots) }),

            // ---------------- 烘焙与门禁 ----------------
            new(GroupBake, "一键重建（ID → 距离场 → 跨河 → 归属）", "约 60 s：bake_parcel_id + dist + river_id + river_graph + derive_owners。",
                new Step[]
                {
                    new(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_parcel_id.py") }),
                    new(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_parcel_dist.py") }),
                    new(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_river_id.py") }),
                    new(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_river_graph.py") }),
                    new(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/derive_parcel_owners.py") }),
                }),
            new(GroupBake, "只重建 ID 图 + 一地一色", "画完地块先跑这个（8 s），能立刻看一地一色图。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_parcel_id.py") }) }),
            new(GroupBake, "打开一地一色图（带地名）", "dist/map-parcels/parcel_id_visual_extent.png",
                new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "dist/map-parcels/parcel_id_visual_extent.png")) }),
            new(GroupBake, "打开一地一色图（1:1 画布）", "9101×8509，可与原图逐像素叠",
                new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "dist/map-parcels/parcel_id_visual_1x.png")) }),
            new(GroupBake, "打开一地一色目录", "全部核对图 + 体检报告都在这里",
                new[] { new Step(StepMode.OpenFolder, Path.Combine(repo, "dist/map-parcels")) }),
            new(GroupBake, "打开烘焙产物目录", "游戏实际读的 ID 图/距离场/归属表",
                new[] { new Step(StepMode.OpenFolder, Path.Combine(repo, "src/ZhanGuo.Map/assets/map")) }),
            new(GroupBake, "只重建距离场（含 G1'）", "28 s；G1' IoU 应 = 1.0000。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_parcel_dist.py") }) }),
            new(GroupBake, "重建国名锚点", "按归属把国土分片、每片算一个国名锚点（飞地各自成片）。新增国家后必跑。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_nation_parts.py") }) }),
            new(GroupBake, "重建山地斜线", "只对 terrain=mountain 的地块烘 45° 粗斜线（EU4 风格），3 s。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_terrain_hatch.py") }) }),
            new(GroupBake, "重建边界掩码", "由 borders.json + 归属画抗锯齿边界（湖内剪断、沿河不画线、国界改画河岸）。改几何或归属后都要跑。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_parcel_border.py") }) }),
            new(GroupBake, "水体像素化（矢量 → 像素，一次性）", "60 s：河/湖/海岸 → water_id_8192（权威）+ water_meta.csv。含 1px 细化与正交补桥。只在导入旧矢量时跑。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_water_id.py") }) }),
            new(GroupBake, "水体像素校验（P 社 约束）", "70 s：1px 宽 / 只正交相连 / 无孤立点 / 正交邻居 ≤3。报告 dist/map-parcels/water_pixels_report.txt。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/check_water_pixels.py") }) }),
            new(GroupBake, "生成跨河表（邻接 + G7）", "4 s：地块邻接对 + 哪对之间隔着哪条河（读 water_id_8192）；报告在 dist/map-parcels/river_graph_report.txt。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_river_graph.py") }) }),
            new(GroupBake, "同步归属到运行时（控制台 → 游戏）", "读 data/map/parcel_owners.csv，写 assets 下的运行时表；改完归属重跑一次再重启 Godot。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/derive_parcel_owners.py") }) }),
            new(GroupBake, "G2' 国界门禁", "国界不落水 / 归属覆盖，离线断言，约 4 s。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "v1122/03-门禁/audit_parcel_borders.py") }) }),
            new(GroupBake, "地图数据体检", "audit_map_data.py：节点/人口/经济/归属的完整性。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/audit_map_data.py") }) }),
            new(GroupBake, "文档链接检查", "check_docs.py：相对链接必须能点开。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/check_docs.py") }) }),
            new(GroupBake, "公式校验（ZhanGuo.Verify）", "M0 的 284 项公式回归，exit 0 即通过。",
                new[] { new Step(StepMode.Capture, "dotnet", new[] { "run", "--project", Path.Combine(repo, "src/ZhanGuo.Verify"), "--", repo }) }),
            new(GroupBake, "打开门禁报告目录", "v1122/03-门禁/reports", new[] { new Step(StepMode.OpenFolder, Path.Combine(repo, "v1122/03-门禁/reports")) }),

            // ---------------- 编辑器（网页，保留） ----------------
            new(GroupEditors, "地图工序看板", "横着的一条流水线：画地块 → 分配 → 烘焙 → 距离场 → 同步 → 启动，哪格落后点哪格。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/pipeline.html") }),
            new(GroupEditors, "水体像素编辑器", "河/湖/海岸的像素画布：画笔/橡皮/吸管/正交连线；Enter 飞下一处存疑断点，Ctrl+S 存盘。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/water_editor.html") }),
            new(GroupEditors, "边界 / 地块编辑器", "画地块的地方（当前主战场）；生成地块后会弹窗用城内城邑命名。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/border_editor.html") }),
            new(GroupEditors, "地块归属控制台", "选国家 → 左键单击/滑动分配，右键单击取消，右键/中键拖动平移。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/parcel_owners.html") }),
            new(GroupEditors, "河流描迹器", "river-editor：河网/湖泽/海岸描迹。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/river-editor/river_editor.html") }),
            new(GroupEditors, "水文 / 湖泊编辑器", "water-editor。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/water-editor/index.html") }),
            new(GroupEditors, "停止数据台（8765）", "服务卡住、或它是在旧目录里起的（页面 404）时用。",
                new[] { new Step(StepMode.StopServer, "8765") }),
            new(GroupEditors, "打开数据台日志", "服务端的 stdout/stderr，起不来时先看这个。",
                new[] { new Step(StepMode.OpenFile, Path.Combine(repo, ".cache/data_server.log")) }),

            // ---------------- 归档（旧工具，不再维护） ----------------
            new(GroupLegacy, "数据台首页（旧）", "dist/index.html：旧入口页，现在只作对照。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/") }),
            new(GroupLegacy, "城邑编辑器（弃用）", "city_editor：按城维护的旧归属思路；现在按地块归属。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/city_editor.html") }),
            new(GroupLegacy, "地名表（旧）", "names.html。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/names.html") }),
            new(GroupLegacy, "人口表（旧）", "pop_table.html。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-review/pop_table.html") }),
            new(GroupLegacy, "矢量地图（旧）", "map-vector/map.html（河流/海岸/湖的矢量预览）。",
                new[] { new Step(StepMode.EnsureServer, ServerUrl + "/map-vector/map.html") }),

            // ---------------- 旧工程 ----------------
            new(GroupLegacy, "启动旧舆图（对照）", "src/ZhanGuo.Game，折线国界版；只用于同机 A/B，别再加功能。",
                new Step[]
                {
                    new(StepMode.Capture, "dotnet", new[] { "build", game, "-c", "Debug", "--nologo", "-v", "q" }),
                    new(StepMode.Detach, godot, new[] { "--path", game }),
                }),
            new(GroupLegacy, "重建旧位图（bake_map）", "旧链路产物（国界折线 25% 跳线，已判死）；只在做对照时跑。",
                new[] { new Step(StepMode.Capture, py, new[] { Path.Combine(repo, "tools/pipeline/bake_map.py") }) }),

            // ---------------- 文档与维护 ----------------
            new(GroupDocs, "打开 docs/README", "文档索引。", new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "docs/README.md")) }),
            new(GroupDocs, "项目总览 00", "5 分钟接手。", new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "docs/00-项目总览.md")) }),
            new(GroupDocs, "42 号 · 地块 ID 与 P 社渲染器", "新工程的方案、门禁与实测。",
                new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "docs/3-工程/42-地块ID图与P社渲染器.md")) }),
            new(GroupDocs, "AGENTS.md", "工作区约定。", new[] { new Step(StepMode.OpenFile, Path.Combine(repo, "AGENTS.md")) }),
            new(GroupDocs, "打开仓库根目录", repo, new[] { new Step(StepMode.OpenFolder, repo) }),
            new(GroupDocs, "git 状态", "改动/未跟踪文件。", new[] { new Step(StepMode.Capture, "git", new[] { "status", "--short" }) }),
            new(GroupDocs, "修复浏览器关联（UAC）", "本机 http 关联指向已删除的 Firefox；这个脚本把 ProgId 指回 Edge。可还原。",
                new[] { new Step(StepMode.RunElevated, Path.Combine(repo, "修复浏览器关联.cmd")) }),
            new(GroupDocs, "还原浏览器关联（UAC）", "删除上一步创建的 per-user ProgId。",
                new[] { new Step(StepMode.RunElevated, Path.Combine(repo, "修正浏览器关联-还原.cmd")) }),
        };
        return list;
    }
}
