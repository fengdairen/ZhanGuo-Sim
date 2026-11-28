using System.IO;
using System.Linq;
using System.Text;
using System.Windows;

namespace ZhanGuo.Launcher;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        var repo = Repo.Locate();

        if (e.Args.Contains("--smoke-ui"))
        {
            // 只构造窗口（解析 XAML + 建 Tab + 读状态），不显示：验证 UI 代码路径不炸。
            try
            {
                Directory.CreateDirectory(Path.Combine(repo, ".cache"));
                var w = new MainWindow();
                File.WriteAllText(Path.Combine(repo, ".cache", "launcher_ui_smoke.txt"),
                    $"ui_ok tabs={w.Tabs.Items.Count} buttons={w.ButtonCount} log_len={w.LogBox.Text.Length}\n"
                    + $"status={w.StatusText.Text}\n", new UTF8Encoding(false));
                Shutdown(0);
            }
            catch (Exception ex)
            {
                Directory.CreateDirectory(Path.Combine(repo, ".cache"));
                File.WriteAllText(Path.Combine(repo, ".cache", "launcher_ui_smoke.txt"),
                    "ui_fail " + ex + "\n", new UTF8Encoding(false));
                Shutdown(3);
            }
            return;
        }

        if (e.Args.Contains("--selftest"))
        {
            // 无头自检：仓库定位 + 状态探测 + 动作表，不弹窗。
            Directory.CreateDirectory(Path.Combine(repo, ".cache"));
            var status = StatusProbe.Run(repo);
            File.WriteAllText(Path.Combine(repo, ".cache", "launcher_selftest.txt"),
                $"repo={repo}\nactions={Actions.All.Count}\ngroups={Actions.Groups.Count}\n"
                + string.Join("\n", Actions.Groups.Select(g => $"  {g}: {Actions.All.Count(a => a.Group == g)}"))
                + "\n" + status.Dump() + "\n",
                new UTF8Encoding(false));
            Shutdown(0);
            return;
        }

        var runArg = e.Args.FirstOrDefault(a => a.StartsWith("--run-action="));
        if (runArg != null)
        {
            // 无头跑一个动作（按名字子串匹配）：验证 Runner 的 Capture 链路，不弹窗。
            var key = runArg["--run-action=".Length..];
            var action = Actions.All.FirstOrDefault(a => a.Name.Contains(key, StringComparison.OrdinalIgnoreCase));
            Directory.CreateDirectory(Path.Combine(repo, ".cache"));
            if (action == null)
            {
                File.WriteAllText(Path.Combine(repo, ".cache", "launcher_run.txt"), $"no action matching {key}\n",
                    new UTF8Encoding(false));
                Shutdown(2);
                return;
            }
            var lines = new List<string>();
            var code = Task.Run(() => Runner.RunAsync(action.Steps, s => { lock (lines) lines.Add(s); }))
                .GetAwaiter().GetResult();
            File.WriteAllText(Path.Combine(repo, ".cache", "launcher_run.txt"),
                $"action={action.Name}\ncode={code}\n" + string.Join("\n", lines) + "\n",
                new UTF8Encoding(false));
            Shutdown(code == 0 ? 0 : 3);
            return;
        }

        new MainWindow().Show();
    }
}
