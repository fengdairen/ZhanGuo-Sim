using System.Diagnostics;
using System.IO;

namespace ZhanGuo.Lords;

/// <summary>构建并启动 Godot 舆图（工程/Godot_*/Godot_*.exe --path 工程/src/ZhanGuo.Map）。</summary>
public static class MapLauncher
{
    public static void Launch(Action<string> log)
    {
        var repo = Repo.Locate();
        var code = Path.Combine(repo, "工程");
        var project = Path.Combine(code, "src", "ZhanGuo.Map");
        if (!Directory.Exists(project))
        {
            log("找不到 工程/src/ZhanGuo.Map");
            return;
        }

        // 先构建（失败也照样尝试启动，Godot 自己会报错）
        try
        {
            var psi = new ProcessStartInfo("dotnet", $"build \"{project}\" -c Debug --nologo -v q")
            {
                WorkingDirectory = repo,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            using var proc = Process.Start(psi);
            proc?.WaitForExit(120_000);
        }
        catch (Exception ex)
        {
            log("构建失败：" + ex.Message);
        }

        var godotDirs = Directory.GetDirectories(code, "Godot_v*");
        if (godotDirs.Length == 0)
        {
            log("找不到 Godot 目录（工程/Godot_v*）");
            return;
        }
        var dir = godotDirs[0];
        var exe = Directory.GetFiles(dir, "Godot_v*_console.exe").FirstOrDefault()
                  ?? Directory.GetFiles(dir, "Godot_v*.exe").FirstOrDefault();
        if (exe == null)
        {
            log("找不到 Godot 可执行文件");
            return;
        }

        // Godot 的 user:// = %APPDATA%\Godot\app_userdata\<工程名>。在沙箱/受限环境里
        // %APPDATA% 不可写 → "Could not create directory: user://logs"，日志和 shader 缓存都落不了盘
        // （每次启动重编 shader，首屏变慢）。固定指到工程缓存：可写、可查，清了 .cache 即重置。
        var userData = Path.Combine(code, ".cache", "godot-user");
        string inner;
        try
        {
            Directory.CreateDirectory(userData);
            inner = $"set \"APPDATA={userData}\" && \"{exe}\" --path \"{project}\"";
        }
        catch
        {
            inner = $"\"{exe}\" --path \"{project}\"";   // 建不出来就退回默认位置
        }

        // 经 cmd 起，控制台窗口照旧（UseShellExecute=true 才有窗口）
        var psi2 = new ProcessStartInfo("cmd.exe", $"/c {inner}")
        {
            WorkingDirectory = repo,
            UseShellExecute = true,
        };
        Process.Start(psi2);
        log("舆图已启动（日志 user:// → 工程/.cache/godot-user）");
    }
}
