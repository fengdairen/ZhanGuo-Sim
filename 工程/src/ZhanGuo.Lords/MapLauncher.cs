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

        var psi2 = new ProcessStartInfo(exe, $"--path \"{project}\"")
        {
            WorkingDirectory = repo,
            UseShellExecute = true,
        };
        Process.Start(psi2);
        log("舆图已启动");
    }
}
