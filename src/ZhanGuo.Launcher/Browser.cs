using System.Diagnostics;
using System.IO;

namespace ZhanGuo.Launcher;

/// <summary>
/// 打开网页。本机实测的结论（2026-11-29）：
/// 1) http 关联指向 `E:\huohu\firefox.exe`（已不存在），ShellExecute 静默失败；
/// 2) 从脚本里启动的 Edge **能取到 HTML 但渲染进程不工作**（JS 不执行、页面空白），
///    用户自己打开的 Edge 却正常；
/// 3) `--app=` 能开窗口，但同样是空白，属于"开了更糟"。
/// 所以默认不自己起浏览器：只做两件事——交给已在运行的 Edge（协议交接）+ 复制网址。
/// 设 ZHANGUO_SPAWN_BROWSER=1 才恢复"自己起一个窗口"的旧行为。
/// </summary>
public static class Browser
{
    private const string EdgeProtocol = "microsoft-edge:";
    private const string ChromeProtocol = "google-chrome:";

    /// <summary>把网址交给已在运行的浏览器；没有运行中的浏览器时只复制网址并说明。</summary>
    public static bool Open(string url, Action<string> log)
    {
        if (Environment.GetEnvironmentVariable("ZHANGUO_SPAWN_BROWSER") == "1")
            return SpawnAppWindow(url, log);

        if (IsRunning("msedge"))
        {
            if (TryProtocol(EdgeProtocol + url, "已运行的 Edge", log)) return true;
            if (TryHandoffSpawn(EdgePath(), url, log)) return true;
            log("  Edge 在跑，但交接没成功；请 Ctrl+V 粘贴剪贴板里的网址");
            return false;
        }
        else if (IsRunning("chrome"))
        {
            if (TryProtocol(ChromeProtocol + url, "已运行的 Chrome", log)) return true;
            log("  Chrome 在跑，但交接没成功；请 Ctrl+V 粘贴剪贴板里的网址");
            return false;
        }

        log("  没有运行中的浏览器：网址已复制到剪贴板，请打开 Edge 后 Ctrl+V");
        return false;
    }

    private static string EdgePath() =>
        File.Exists(@"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
            ? @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
            : @"C:\Program Files\Microsoft\Edge\Application\msedge.exe";

    /// <summary>直接起 msedge.exe &lt;url&gt;：已运行实例会接管并退出（exit 0）。</summary>
    private static bool TryHandoffSpawn(string exe, string url, Action<string> log)
    {
        if (!File.Exists(exe)) return false;
        try
        {
            var psi = new ProcessStartInfo { FileName = exe, UseShellExecute = false, CreateNoWindow = true };
            psi.ArgumentList.Add(url);
            var p = Process.Start(psi);
            if (p == null) return false;
            if (p.WaitForExit(1500))
            {
                if (p.ExitCode == 0)
                {
                    log("  已交给已运行的 Edge（进程正常退出，标签页应由主实例打开）");
                    return true;
                }
                log($"  Edge 交接退出码 {p.ExitCode}");
                return false;
            }
            log("  Edge 进程仍在运行（可能是新实例）");
            return true;
        }
        catch (Exception ex)
        {
            log($"  Edge 交接失败：{ex.Message}");
            return false;
        }
    }

    /// <summary>工具台里那个"交给已运行的 Edge"按钮也走这里。</summary>
    public static bool Handoff(string url, Action<string> log) => Open(url, log);

    private static bool TryProtocol(string target, string name, Action<string> log)
    {
        try
        {
            Process.Start(new ProcessStartInfo { FileName = target, UseShellExecute = true });
            log($"  已交给{name}打开（协议 {target[..Math.Min(14, target.Length)]}…）");
            return true;
        }
        catch (Exception ex)
        {
            log($"  协议交接失败：{ex.Message}");
            return false;
        }
    }

    private static bool IsRunning(string name)
    {
        try
        {
            return Process.GetProcessesByName(name).Length > 0;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>旧行为：自己起一个 Edge/Chrome app 窗口。本机渲染不出来，默认不用。</summary>
    private static bool SpawnAppWindow(string url, Action<string> log)
    {
        string[] candidates =
        {
            @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            @"C:\Program Files\Google\Chrome\Application\chrome.exe",
            @"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        };

        foreach (var exe in candidates)
        {
            if (!File.Exists(exe)) continue;
            foreach (var profile in new[] { (string?)null, Path.Combine(Repo.Locate(), ".cache", "browser-profile") })
            {
                var psi = new ProcessStartInfo { FileName = exe, UseShellExecute = false, CreateNoWindow = true };
                if (profile != null)
                {
                    try { Directory.CreateDirectory(profile); } catch { }
                    psi.ArgumentList.Add($"--user-data-dir={profile}");
                }
                psi.ArgumentList.Add("--no-first-run");
                psi.ArgumentList.Add("--no-default-browser-check");
                psi.ArgumentList.Add($"--app={url}");
                try
                {
                    var p = Process.Start(psi);
                    if (p == null) continue;
                    if (p.WaitForExit(1500)) continue;
                    log($"  用 {Path.GetFileName(exe)} 打开了独立窗口（可能是空白页）");
                    return true;
                }
                catch
                {
                    // 换下一种
                }
            }
        }
        return false;
    }
}
