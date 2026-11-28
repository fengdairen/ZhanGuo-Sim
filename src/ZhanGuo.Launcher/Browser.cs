using System.Diagnostics;
using System.IO;

namespace ZhanGuo.Launcher;

/// <summary>
/// 打开网页。两个坑都要绕开：
/// 1) 本机 http 关联指向已不存在的 `E:\huohu\firefox.exe`，ShellExecute 会**静默失败**；
/// 2) 直接 `msedge.exe &lt;url&gt;` 在部分环境（沙箱 / 单实例交接）里会立刻退出、页面不加载。
/// 所以用 `--app=&lt;url&gt;` 开一个独立窗口：不依赖关联、不经过单实例交接，窗口标题会带 URL。
/// 默认 profile 起不来（沙箱里常见）时，退回工作区内的临时 profile。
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
        var list = new List<(string Exe, string Name)>();
        if (!string.IsNullOrWhiteSpace(forced) && File.Exists(forced))
            list.Add((forced, "ZHANGUO_BROWSER"));
        foreach (var exe in Candidates)
            if (File.Exists(exe) && list.All(x => !string.Equals(x.Exe, exe, StringComparison.OrdinalIgnoreCase)))
                list.Add((exe, Path.GetFileName(exe)));

        foreach (var (exe, name) in list)
        {
            // 1) 默认 profile 的 app 窗口
            if (TryApp(exe, url, null, log, name)) return true;
            // 2) 工作区里的临时 profile（默认 profile 被锁/无写权限时）
            var profile = Path.Combine(Repo.Locate(), ".cache", "browser-profile");
            try { Directory.CreateDirectory(profile); } catch { }
            if (TryApp(exe, url, profile, log, name + "（工作区 profile）")) return true;
        }

        // 3) 最后才退回系统关联（个别机器上是好的）
        try
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            log($"  用系统默认浏览器打开 {url}");
            return true;
        }
        catch (Exception ex)
        {
            log($"✗ 没打开浏览器：{ex.Message}");
            return false;
        }
    }

    private static bool TryApp(string exe, string url, string? profile, Action<string> log, string name)
    {
        var psi = new ProcessStartInfo
        {
            FileName = exe,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        if (profile != null) psi.ArgumentList.Add($"--user-data-dir={profile}");
        psi.ArgumentList.Add("--no-first-run");
        psi.ArgumentList.Add("--no-default-browser-check");
        psi.ArgumentList.Add($"--app={url}");

        try
        {
            var p = Process.Start(psi);
            if (p == null) return false;
            // 正常的话它会一直活着；1.5 s 内退出说明这条路走不通（profile 被锁等）
            if (p.WaitForExit(1500))
            {
                log($"  {name} --app 启动即退出（code={p.ExitCode}），换一种");
                return false;
            }
            log($"  用 {name} 打开 {url}");
            return true;
        }
        catch (Exception ex)
        {
            log($"  {name} 启动失败：{ex.Message}");
            return false;
        }
    }
}
