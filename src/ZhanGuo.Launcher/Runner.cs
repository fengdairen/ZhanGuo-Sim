using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Text;

namespace ZhanGuo.Launcher;

public static class Runner
{
    private static Process? _current;

    public static void Cancel()
    {
        try
        {
            if (_current is { HasExited: false })
            {
                _current.Kill(entireProcessTree: true);
                _current = null;
            }
        }
        catch
        {
            // 进程已经自己退出
        }
    }

    public sealed record StepResult(int Code, string? Attention = null);

    public static async Task<int> RunAsync(IReadOnlyList<Step> steps, Action<string> log)
    {
        foreach (var step in steps)
        {
            log($"▶ {step.Mode} {Short(step.Target)} {string.Join(" ", step.Args ?? Array.Empty<string>())}".Trim());
            var code = step.Mode switch
            {
                StepMode.Capture => await CaptureAsync(step, log).ConfigureAwait(false),
                StepMode.Detach => Detach(step, log),
                StepMode.OpenUrl => OpenUrl(step.Target, log),
                StepMode.OpenFile => OpenPath(step.Target, log),
                StepMode.OpenFolder => OpenFolder(step.Target, log),
                StepMode.EnsureServer => await EnsureServerAsync(step.Target, log).ConfigureAwait(false),
                _ => 0,
            };
            if (code != 0)
            {
                log($"✗ 退出码 {code}，后续步骤中止");
                return code;
            }
        }
        log("✓ 完成");
        return 0;
    }

    private static string Short(string path) => Path.GetFileName(path) is { Length: > 0 } n ? n : path;

    private static ProcessStartInfo BaseInfo(string target, IEnumerable<string>? args, bool capture)
    {
        var psi = new ProcessStartInfo
        {
            FileName = target,
            UseShellExecute = !capture,
            CreateNoWindow = capture,
            WorkingDirectory = Repo.Locate(),
            RedirectStandardOutput = capture,
            RedirectStandardError = capture,
        };
        if (capture)
        {
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            psi.Environment["PYTHONIOENCODING"] = "utf-8";
            psi.Environment["DOTNET_CLI_UI_LANGUAGE"] = "en";
        }
        foreach (var a in args ?? Array.Empty<string>()) psi.ArgumentList.Add(a);
        return psi;
    }

    private static async Task<int> CaptureAsync(Step step, Action<string> log)
    {
        using var p = new Process { StartInfo = BaseInfo(step.Target, step.Args, capture: true) };
        p.OutputDataReceived += (_, e) => { if (e.Data != null) log(e.Data); };
        p.ErrorDataReceived += (_, e) => { if (e.Data != null) log(e.Data); };
        if (!p.Start())
        {
            log($"✗ 无法启动：{step.Target}");
            return -1;
        }
        _current = p;
        p.BeginOutputReadLine();
        p.BeginErrorReadLine();
        await p.WaitForExitAsync().ConfigureAwait(false);
        _current = null;
        return p.ExitCode;
    }

    private static int Detach(Step step, Action<string> log)
    {
        var psi = BaseInfo(step.Target, step.Args, capture: false);
        try
        {
            Process.Start(psi);
            log($"  已另起窗口：{Path.GetFileName(step.Target)}");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ {ex.Message}");
            return -1;
        }
    }

    private static int OpenUrl(string url, Action<string> log)
    {
        try
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            log($"  打开 {url}");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ {ex.Message}");
            return -1;
        }
    }

    private static int OpenPath(string path, Action<string> log)
    {
        if (!File.Exists(path))
        {
            log($"✗ 文件不存在：{path}");
            return -1;
        }
        try
        {
            Process.Start(new ProcessStartInfo { FileName = path, UseShellExecute = true });
            log($"  打开 {path}");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ {ex.Message}");
            return -1;
        }
    }

    private static int OpenFolder(string path, Action<string> log)
    {
        if (!Directory.Exists(path))
        {
            log($"✗ 目录不存在：{path}");
            return -1;
        }
        try
        {
            Process.Start(new ProcessStartInfo { FileName = "explorer.exe", ArgumentList = { path }, UseShellExecute = true });
            log($"  打开 {path}");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ {ex.Message}");
            return -1;
        }
    }

    private static bool PortOpen(int port)
    {
        try
        {
            using var c = new TcpClient();
            var task = c.ConnectAsync("127.0.0.1", port);
            return task.Wait(300) && c.Connected;
        }
        catch
        {
            return false;
        }
    }

    private static async Task<int> EnsureServerAsync(string url, Action<string> log)
    {
        if (!PortOpen(8765))
        {
            var script = Path.Combine(Repo.Locate(), "tools/pipeline/serve_data_workbench.py");
            if (!File.Exists(script))
            {
                log($"✗ 缺少 {script}");
                return -1;
            }
            Detach(new Step(StepMode.Detach, Repo.Python(), new[] { script, "--port", "8765" }), log);
            for (var i = 0; i < 30 && !PortOpen(8765); i++) await Task.Delay(200).ConfigureAwait(false);
            if (!PortOpen(8765))
            {
                log("✗ 数据台 3 s 内没起来，看它的控制台窗口");
                return -1;
            }
            log("  数据台已启动：127.0.0.1:8765");
        }
        return OpenUrl(url, log);
    }
}

public sealed record Status(string Git, string Build, string Bake, string Python)
{
    public string Dump() => $"git={Git}\nbuild={Build}\nbake={Bake}\npython={Python}";
}

public static class StatusProbe
{
    public static Status Run(string repo)
    {
        return new Status(GitStatus(repo), BuildStatus(repo), BakeStatus(repo), PythonStatus());
    }

    private static string GitStatus(string repo)
    {
        try
        {
            var outp = Capture(repo, "git", new[] { "status", "--porcelain" }, 3000);
            if (outp == null) return "无法读取";
            var n = outp.Split('\n', StringSplitOptions.RemoveEmptyEntries).Length;
            return n == 0 ? "干净" : $"{n} 项改动";
        }
        catch
        {
            return "未知";
        }
    }

    private static string BuildStatus(string repo)
    {
        var dll = Path.Combine(repo, "src/ZhanGuo.Map/.godot/mono/temp/bin/Debug/ZhanGuo.Map.dll");
        if (!File.Exists(dll)) return "未构建";
        var dllTime = File.GetLastWriteTime(dll);
        var newest = NewestSource(repo, Path.Combine(repo, "src/ZhanGuo.Map"));
        if (newest == null) return "最新";
        return newest.Value > dllTime.AddSeconds(1)
            ? $"需重建（源码 {newest:MM-dd HH:mm} > dll {dllTime:MM-dd HH:mm}）"
            : "最新";
    }

    private static DateTime? NewestSource(string repo, string dir)
    {
        try
        {
            var times = Directory.EnumerateFiles(dir, "*.*", SearchOption.AllDirectories)
                .Where(f => (f.EndsWith(".cs") || f.EndsWith(".csproj"))
                            && !f.Contains(@".godot\") && !f.Contains(@"\obj\") && !f.Contains(@"\bin\"))
                .Select(File.GetLastWriteTime)
                .ToList();
            return times.Count == 0 ? null : times.Max();
        }
        catch
        {
            return null;
        }
    }

    private static string BakeStatus(string repo)
    {
        var borders = Path.Combine(repo, "data/map/borders.json");
        var id = Path.Combine(repo, "src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin");
        if (!File.Exists(borders)) return "缺 borders.json";
        if (!File.Exists(id)) return "未烘焙";
        var b = File.GetLastWriteTime(borders);
        var i = File.GetLastWriteTime(id);
        return b > i.AddSeconds(1) ? $"需重烘（borders {b:MM-dd HH:mm} > ID {i:MM-dd HH:mm}）" : "最新";
    }

    private static string PythonStatus()
    {
        var py = Repo.Python();
        return Path.IsPathRooted(py) ? "工作区自带" : "PATH 上的 python（无 Pillow 会挂）";
    }

    private static string? Capture(string workDir, string exe, string[] args, int timeoutMs)
    {
        var psi = new ProcessStartInfo
        {
            FileName = exe,
            WorkingDirectory = workDir,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi);
        if (p == null) return null;
        var text = p.StandardOutput.ReadToEnd();
        if (!p.WaitForExit(timeoutMs))
        {
            try { p.Kill(); } catch { }
        }
        return text;
    }
}
