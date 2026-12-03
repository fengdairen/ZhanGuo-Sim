using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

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
                StepMode.StopServer => StopServer(log),
                StepMode.RunElevated => RunElevated(step.Target, log),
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

    private static bool IsGodot(string exe) =>
        Path.GetFileName(exe).StartsWith("Godot", StringComparison.OrdinalIgnoreCase);

    /// <summary>Godot 的 user:// 落在 %APPDATA%；沙箱里那个目录不可写，会刷一串
    /// "Could not create directory: user://logs / shader cache" 错误。统一重定向到工作区。</summary>
    private static string GodotAppData()
    {
        var dir = Path.Combine(Repo.Locate(), ".cache", "appdata");
        try { Directory.CreateDirectory(dir); } catch { }
        return dir;
    }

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
            // MSBuild 默认在 %LOCALAPPDATA%\Temp 建临时目录；受限环境下会被拒绝
            // （MSB1025 / UnauthorizedAccessException）。统一挪进工作区。
            var cache = Path.Combine(Repo.Locate(), ".cache");
            var temp = Path.Combine(cache, "temp");
            try { Directory.CreateDirectory(temp); } catch { }
            psi.Environment["TEMP"] = temp;
            psi.Environment["TMP"] = temp;
            if (Path.GetFileName(target).StartsWith("dotnet", StringComparison.OrdinalIgnoreCase))
            {
                psi.Environment["DOTNET_CLI_HOME"] = Path.Combine(cache, "dotnet");
                psi.Environment["NUGET_PACKAGES"] = Path.Combine(Repo.Locate(), ".nuget", "packages");
            }
            if (IsGodot(target)) psi.Environment["APPDATA"] = GodotAppData();
        }
        foreach (var a in args ?? Array.Empty<string>()) psi.ArgumentList.Add(a);
        return psi;
    }

    /// <summary>Godot 走独立控制台时没法直接设环境变量（UseShellExecute=true 会忽略 Environment），
    /// 所以生成一个 ASCII 的 .cmd 代理：先设 APPDATA 再启动，窗口里仍看得到引擎输出。</summary>
    private static int LaunchGodotWithAppData(Step step, Action<string> log)
    {
        var repo = Repo.Locate();
        // 不要写临时 .cmd：批处理只认 OEM 代码页，中文路径会被写坏成 ???
        // （上一版就是这么把 Godot 启动搞崩的）。改成 unicode 参数交给 cmd /c start，
        // APPDATA 通过 ProcessStartInfo.Environment 传给 cmd，再由 start 继承。
        var args = string.Join(" ", (step.Args ?? Array.Empty<string>()).Select(a => $"\"{a}\""));
        try
        {
            var psi = new ProcessStartInfo
            {
                FileName = "cmd.exe",
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = repo,
                Arguments = $"/c start \"Godot\" /D \"{repo}\" \"{step.Target}\" {args}",
            };
            psi.Environment["APPDATA"] = GodotAppData();
            Process.Start(psi);
            log("  已另起窗口（APPDATA → .cache\\appdata）");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ {ex.Message}");
            return -1;
        }
    }

    /// <summary>以管理员身份运行一个 .cmd：UAC 会弹一次，用户点"是"。</summary>
    private static int RunElevated(string path, Action<string> log)
    {
        if (!File.Exists(path))
        {
            log($"✗ 文件不存在：{path}");
            return -1;
        }
        try
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = path,
                UseShellExecute = true,
                Verb = "runas",
                WorkingDirectory = Repo.Locate(),
            });
            log("  已请求管理员权限：请在 UAC 窗口点“是”，脚本会在新窗口里跑完并 pause");
            return 0;
        }
        catch (Exception ex)
        {
            log($"✗ 提权被取消或失败：{ex.Message}");
            return -1;
        }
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
        if (IsGodot(step.Target)) return LaunchGodotWithAppData(step, log);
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
        // 打不开浏览器不算"任务失败"：网址已经复制到剪贴板，后续步骤也没有依赖。
        Browser.Open(url, log);
        return 0;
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

    private static bool PortOpen(int port, int timeoutMs = 1200)
    {
        try
        {
            using var c = new TcpClient();
            var task = c.ConnectAsync("127.0.0.1", port);
            return task.Wait(timeoutMs) && c.Connected;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>数据台的 stdout/stderr 落到这里，起不来时看它。</summary>
    public static string ServerLogPath => Path.Combine(Repo.Locate(), ".cache", "data_server.log");

    private static async Task<int> EnsureServerAsync(string url, Action<string> log)
    {
        if (!PortOpen(8765))
        {
            var repo = Repo.Locate();
            var script = Path.Combine(repo, "工程/tools/pipeline/serve_data_workbench.py");
            if (!File.Exists(script))
            {
                log($"✗ 缺少 {script}");
                return -1;
            }
            Directory.CreateDirectory(Path.Combine(repo, ".cache"));
            // 用 `start /min` 把服务扔进独立的最小化控制台：退出启动台后它仍在；
            // 关掉那个最小化窗口（或在工具台点「停止数据台」）才停。
            var psi = new ProcessStartInfo
            {
                FileName = "cmd.exe",
                UseShellExecute = true,
                WindowStyle = ProcessWindowStyle.Minimized,
                WorkingDirectory = repo,
                Arguments = $"/c start \"ZhanGuo 数据台\" /min cmd /c \"\"{Repo.Python()}\" -u \"{script}\" "
                            + $"--port 8765 >> \"{ServerLogPath}\" 2>&1\"",
            };
            try
            {
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                log($"✗ 数据台启动失败：{ex.Message}");
                return -1;
            }

            for (var i = 0; i < 40 && !PortOpen(8765); i++) await Task.Delay(200).ConfigureAwait(false);
            if (!PortOpen(8765))
            {
                log($"✗ 数据台 8 s 内没起来，看日志：{ServerLogPath}");
                return -1;
            }
            log($"  数据台已启动：127.0.0.1:8765（日志 {ServerLogPath}）");
        }
        return OpenUrl(url, log);
    }

    /// <summary>同步跑一个短命令并取 stdout（状态探测/停服务用）。</summary>
    private static string? Capture(string workDir, string exe, string[] args, int timeoutMs)
    {
        try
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
        catch
        {
            return null;
        }
    }

    /// <summary>停掉监听 8765 的进程（netstat 找 PID → taskkill）。</summary>
    private static int StopServer(Action<string> log)
    {
        var outp = Capture(Repo.Locate(), "netstat", new[] { "-ano", "-p", "tcp" }, 5000) ?? "";
        var pids = new HashSet<int>();
        foreach (var line in outp.Split('\n'))
        {
            if (!line.Contains(":8765", StringComparison.Ordinal)) continue;
            if (!line.Contains("LISTENING", StringComparison.OrdinalIgnoreCase)) continue;
            var parts = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 4 && int.TryParse(parts[^1], out var pid) && pid > 0) pids.Add(pid);
        }
        if (pids.Count == 0)
        {
            log("  8765 上没有监听进程");
            return 0;
        }
        foreach (var pid in pids)
        {
            var r = Capture(Repo.Locate(), "taskkill", new[] { "/F", "/PID", pid.ToString() }, 5000) ?? "";
            log($"  taskkill {pid}: {r.Trim()}");
        }
        log($"  已停止 PID {string.Join(",", pids)}");
        return 0;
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
        var dll = Path.Combine(repo, "工程/src/ZhanGuo.Map/.godot/mono/temp/bin/Debug/ZhanGuo.Map.dll");
        if (!File.Exists(dll)) return "未构建";
        var dllTime = File.GetLastWriteTime(dll);
        var newest = NewestSource(repo, Path.Combine(repo, "工程/src/ZhanGuo.Map"));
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
        var id = Path.Combine(repo, "工程/src/ZhanGuo.Map/assets/map/parcel_id_8192.png.bin");
        var src = Path.Combine(repo, "工程/src/ZhanGuo.Map/assets/map/parcel_source.txt");
        if (!File.Exists(borders)) return "缺 borders.json";
        if (!File.Exists(id)) return "未烘焙";

        // 优先比内容哈希：mtime 会被 git/存档之类的无关操作碰到，不能当真
        if (File.Exists(src))
        {
            try
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(src));
                var recorded = doc.RootElement.GetProperty("sha256").GetString();
                var actual = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(borders))).ToLowerInvariant();
                return string.Equals(recorded, actual, StringComparison.OrdinalIgnoreCase)
                    ? "最新"
                    : "需重烘（borders.json 已改）";
            }
            catch
            {
                // 记录文件坏了就退回 mtime 判断
            }
        }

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
