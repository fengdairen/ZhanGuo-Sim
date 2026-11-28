using System.Diagnostics;
using System.IO;

namespace ZhanGuo.Launcher;

/// <summary>
/// 打开网页。不能只靠 ShellExecute：本机 http 关联指向 `E:\huohu\firefox.exe`（已不存在），
/// Shell 会**静默失败**（不报错也不开窗）。所以优先直接拉起已知的 Edge/Chrome。
/// 可用 ZHANGUO_BROWSER 指定浏览器 exe 覆盖。
/// </summary>
public static class Browser
{
    private static readonly string[] Candidates =
    {
        @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        @"C:\Program Files\Google\Chrome\Application\chrome.exe",
        @"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        Environment.ExpandEnvironmentVariables(@"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        Environment.ExpandEnvironmentVariables(@"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    };

    public static bool Open(string url, Action<string> log)
    {
        var forced = Environment.GetEnvironmentVariable("ZHANGUO_BROWSER");
        if (!string.IsNullOrWhiteSpace(forced) && File.Exists(forced))
            return Launch(forced, url, log, "ZHANGUO_BROWSER");

        foreach (var exe in Candidates)
        {
            if (File.Exists(exe)) return Launch(exe, url, log, Path.GetFileName(exe));
        }

        // 最后才退回系统关联（可能在个别机器上是好的）
        try
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            log($"  用系统默认浏览器打开 {url}");
            return true;
        }
        catch (Exception ex)
        {
            log($"✗ 没有可用的浏览器：{ex.Message}");
            log($"  手动打开：{url}");
            return false;
        }
    }

    private static bool Launch(string exe, string url, Action<string> log, string name)
    {
        try
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = exe,
                UseShellExecute = false,
                CreateNoWindow = true,
                ArgumentList = { url },
            });
            log($"  用 {name} 打开 {url}");
            return true;
        }
        catch (Exception ex)
        {
            log($"✗ {name} 启动失败：{ex.Message}");
            return false;
        }
    }
}
