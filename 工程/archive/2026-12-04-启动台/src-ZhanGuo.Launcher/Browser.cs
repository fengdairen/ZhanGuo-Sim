using System.Diagnostics;
using System.IO;
using Microsoft.Win32;

namespace ZhanGuo.Launcher;

/// <summary>
/// 打开网页。本机实测的结论（2026-11-29）：
/// 1) http 关联指向 `E:\huohu\firefox.exe`（已不存在），ShellExecute 静默失败；
///    → 用 修复浏览器关联.cmd 把 ProgId 指回 Edge 之后，ShellExecute 最可靠（由 Explorer 拉起浏览器）。
/// 2) 从脚本里启动的 Edge **能取到 HTML 但渲染进程不工作**（JS 不执行、页面空白）；
/// 3) 所以默认不自己起浏览器：关联健康就走 ShellExecute，否则尝试交接给已运行的 Edge，最后靠剪贴板。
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

        // 低完整性进程（沙箱）交不出去，也不必尝试——Windows 直接拒绝。
        if (Integrity.IsRestricted)
        {
            log($"  当前进程完整性 {Integrity.Describe()}，无法把网址交给普通权限的浏览器");
            log("  从资源管理器双击「启动台.cmd」启动（那样是 Medium），或直接用剪贴板 Ctrl+V");
            return false;
        }

        // 顺序很重要：本机实测 ShellExecute 即使关联正确也会"返回成功但什么都不做"
        // （由本进程拉起 Edge 时，沙箱挡掉 Chromium 的命名管道/用户目录，进程直接退）。
        // 所以先尝试交接给**已经在运行**的浏览器，最后才 ShellExecute / 剪贴板。
        if (IsRunning("msedge"))
        {
            if (TryProtocol(EdgeProtocol + url, "已运行的 Edge", log)) return true;
            if (TryHandoffSpawn(EdgePath(), url, log)) return true;
            log("  Edge 在跑，但交接没成功；请 Ctrl+V 粘贴剪贴板里的网址");
            log("  （若 Edge 是「以管理员身份运行」的，普通进程无法把网址交给它：");
            log("    Edge 会提示“现有实例正在以提升的权限运行”，点“是”用普通权限重启即可）");
            return false;
        }
        if (IsRunning("chrome"))
        {
            if (TryProtocol(ChromeProtocol + url, "已运行的 Chrome", log)) return true;
            log("  Chrome 在跑，但交接没成功；请 Ctrl+V 粘贴剪贴板里的网址");
            return false;
        }

        // 没有运行中的浏览器：试着让系统拉一个（关联修好后可能行），失败就只能粘贴
        if (AssociationHealthy(out var detail) && TryShell(url, log)) return true;
        log($"  系统关联：{detail}；没有运行中的浏览器，也没有拉起来");
        log("  网址已复制到剪贴板：请先打开 Edge，再 Ctrl+V");
        return false;
    }

    private static string EdgePath() =>
        File.Exists(@"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
            ? @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
            : @"C:\Program Files\Microsoft\Edge\Application\msedge.exe";

    private static bool TryShell(string url, Action<string> log)
    {
        try
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            log("  已交给系统打开（由 Explorer 启动浏览器）");
            return true;
        }
        catch (Exception ex)
        {
            log($"  ShellExecute 失败：{ex.Message}");
            return false;
        }
    }

    /// <summary>看 http 的 UserChoice ProgId 最终解析到什么程序，且该程序是否存在。</summary>
    private static bool AssociationHealthy(out string detail)
    {
        detail = "";
        try
        {
            using var choice = Registry.CurrentUser.OpenSubKey(
                @"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice");
            var progId = choice?.GetValue("ProgId") as string;
            if (string.IsNullOrEmpty(progId))
            {
                detail = "没有 UserChoice";
                return false;
            }

            using var cmdKey = Registry.ClassesRoot.OpenSubKey(progId + @"\shell\open\command");
            var command = cmdKey?.GetValue(null) as string;
            if (string.IsNullOrEmpty(command))
            {
                detail = $"{progId} 没有 open command（Firefox 卸载后残留）";
                return false;
            }

            var exe = command.Trim();
            if (exe.StartsWith('"'))
            {
                var end = exe.IndexOf('"', 1);
                if (end > 1) exe = exe[1..end];
            }
            else
            {
                var sp = exe.IndexOf(' ');
                if (sp > 0) exe = exe[..sp];
            }

            detail = $"{progId} → {exe}";
            return File.Exists(exe);
        }
        catch (Exception ex)
        {
            detail = ex.Message;
            return false;
        }
    }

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
