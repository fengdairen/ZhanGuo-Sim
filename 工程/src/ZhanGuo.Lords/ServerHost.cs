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

    /// <summary>确保服务在跑；返回是否可用。</summary>
    public static async Task<bool> EnsureAsync(Action<string> log)
    {
        if (Ping()) return true;

        var repo = Repo.Locate();
        var script = Path.Combine(repo, "工程/tools", "pipeline", "serve_data_workbench.py");
        if (!File.Exists(script))
        {
            log($"找不到 {script}");
            return false;
        }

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
}
