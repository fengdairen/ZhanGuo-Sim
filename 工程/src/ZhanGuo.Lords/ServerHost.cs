using System.Diagnostics;
using System.IO;
using System.Net.Http;

namespace ZhanGuo.Lords;

/// <summary>本地数据服务（tools/pipeline/serve_data_workbench.py，8765）。没起就拉起来。</summary>
public static class ServerHost
{
    public const int Port = 8765;
    public static string BaseUrl => $"http://127.0.0.1:{Port}";

    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromMilliseconds(800) };

    public static bool Ping()
    {
        try
        {
            using var resp = Http.GetAsync($"{BaseUrl}/api/ping").GetAwaiter().GetResult();
            return resp.IsSuccessStatusCode;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>确保服务在跑，且跑的是当前这份脚本（改了服务代码会自动重启）。</summary>
    public static async Task<bool> EnsureAsync(Action<string> log)
    {
        var repo = Repo.Locate();
        var script = Path.Combine(repo, "工程/tools", "pipeline", "serve_data_workbench.py");
        if (!File.Exists(script))
        {
            log($"找不到 {script}");
            return false;
        }

        if (Ping())
        {
            var (current, pid) = Probe(script);
            if (current) return true;
            if (pid > 0)
            {
                // 服务是长驻进程：改了 serve_data_workbench.py 它不会自己换血，会把旧接口一直挂着
                log("数据服务的代码更新过，重启中…");
                try
                {
                    var p = Process.GetProcessById(pid);
                    p.Kill(entireProcessTree: true);
                    p.WaitForExit(4000);
                }
                catch { /* 已经退出/没权限就算了，下面照常启动 */ }
                for (var i = 0; i < 30 && Ping(); i++) await Task.Delay(150);
            }
            else
            {
                log("数据服务是老版本（不报 pid），重启编辑器后才会更新");
            }
        }

        return await StartAsync(repo, script, log);
    }

    /// <summary>在跑的服务是不是"当前这份脚本"起的；顺带拿到它的 pid。</summary>
    private static (bool current, int pid) Probe(string script)
    {
        try
        {
            using var resp = Http.GetAsync($"{BaseUrl}/api/ping").GetAwaiter().GetResult();
            if (!resp.IsSuccessStatusCode) return (false, 0);
            var st = resp.Content.ReadAsStringAsync().GetAwaiter().GetResult();
            using var doc = System.Text.Json.JsonDocument.Parse(st);
            var root = doc.RootElement;
            if (!root.TryGetProperty("pid", out var pidEl)) return (false, 0);   // 老版本服务
            var pid = pidEl.GetInt32();
            if (!root.TryGetProperty("mtime", out var mEl)) return (false, pid);
            var serverMtime = mEl.GetDouble();
            var fileMtime = new DateTimeOffset(File.GetLastWriteTimeUtc(script)).ToUnixTimeSeconds();
            return (Math.Abs(serverMtime - fileMtime) < 2, pid);
        }
        catch
        {
            return (false, 0);
        }
    }

    private static async Task<bool> StartAsync(string repo, string script, Action<string> log)
    {
        log("启动数据服务…");
        try
        {
            var psi = new ProcessStartInfo(Repo.Python(), $"\"{script}\"")
            {
                WorkingDirectory = repo,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
            };
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            log("启动失败：" + ex.Message);
            return false;
        }

        for (var i = 0; i < 40; i++)
        {
            await Task.Delay(150);
            if (Ping())
            {
                log("服务就绪");
                return true;
            }
        }
        log("服务没起来（看 .cache/data_server.log）");
        return false;
    }

    public static string Url(string path) => BaseUrl + path;

    /// <summary>跑一个烘焙脚本（dist / owners / id / border / graph），等它结束。</summary>
    public static async Task<bool> RunBakeAsync(string name, Action<string> log)
    {
        try
        {
            using var body = new StringContent(
                System.Text.Json.JsonSerializer.Serialize(new { name }),
                System.Text.Encoding.UTF8, "application/json");
            using var resp = await Http.SendAsync(new HttpRequestMessage(HttpMethod.Post, $"{BaseUrl}/api/bake/run")
            { Content = body });
            if (!resp.IsSuccessStatusCode)
            {
                log($"烘焙 {name} 启动失败：{(int)resp.StatusCode}");
                return false;
            }
            log($"烘焙 {name} 已开始…");
            for (var i = 0; i < 900; i++)
            {
                await Task.Delay(1000);
                var st = await Http.GetStringAsync($"{BaseUrl}/api/bake/run");
                using var doc = System.Text.Json.JsonDocument.Parse(st);
                var running = doc.RootElement.GetProperty("running").GetBoolean();
                if (running)
                {
                    if (i % 5 == 0) log($"烘焙 {name}… {i + 1}s");
                    continue;
                }
                var rc = doc.RootElement.TryGetProperty("rc", out var rcEl) && rcEl.ValueKind == System.Text.Json.JsonValueKind.Number
                    ? rcEl.GetInt32() : -1;
                log(rc == 0 ? $"烘焙 {name} 完成" : $"烘焙 {name} 失败（rc={rc}）");
                return rc == 0;
            }
            log($"烘焙 {name} 超时");
            return false;
        }
        catch (Exception ex)
        {
            log("烘焙出错：" + ex.Message);
            return false;
        }
    }
}
