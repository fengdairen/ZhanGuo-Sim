using System;
using System.IO;
using System.Text.Json;

namespace ZhanGuo.Launcher;

/// <summary>一步的状态：有没有产物、是否落后于源、产物时间。</summary>
public sealed record StepState(bool Exists, bool Stale, DateTime At)
{
    public string Chip => !Exists ? "未做" : Stale ? "落后" : "最新";
    public string Tone => !Exists ? "idle" : Stale ? "stale" : "ok";
    public string AtText => Exists ? At.ToString("MM-dd HH:mm") : "";
}

/// <summary>
/// 本地直接读文件算工序状态（不依赖网页服务）：
/// 地块数、已归属数、ID 图/距离场/运行时归属是否落后于各自的源。
/// </summary>
public sealed class PipelineStatus
{
    public int Claims;
    public int Owned;
    public int OwnerRows;
    public StepState Id = new(false, false, default);
    public StepState Dist = new(false, false, default);
    public StepState Owners = new(false, false, default);

    public static PipelineStatus Load(string repo)
    {
        var st = new PipelineStatus();
        var borders = Path.Combine(repo, "data", "map", "borders.json");
        var dataOwners = Path.Combine(repo, "data", "map", "parcel_owners.csv");
        var assets = Path.Combine(repo, "工程/src", "ZhanGuo.Map", "assets", "map");

        try
        {
            if (File.Exists(borders))
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(borders));
                if (doc.RootElement.TryGetProperty("claims", out var claims))
                    st.Claims = claims.GetArrayLength();
            }
        }
        catch
        {
            // 文件正在被编辑器写时可能解析失败，保持上一轮的数字
        }

        try
        {
            if (File.Exists(dataOwners))
            {
                var lines = File.ReadAllLines(dataOwners);
                for (var i = 1; i < lines.Length; i++)
                {
                    var line = lines[i];
                    if (line.Length == 0) continue;
                    st.OwnerRows++;
                    var parts = line.Split(',');
                    if (parts.Length >= 2 && parts[1].Trim().Length > 0) st.Owned++;
                }
            }
        }
        catch
        {
        }

        var bordersAt = Mtime(borders);
        var dataAt = Mtime(dataOwners);
        var idAt = Mtime(Path.Combine(assets, "parcel_id_8192.png.bin"));
        var distAt = Mtime(Path.Combine(assets, "parcel_dist_8192.png.bin"));
        var assetAt = Mtime(Path.Combine(assets, "parcel_owners.csv"));

        st.Id = new StepState(idAt != default, bordersAt > idAt.AddSeconds(1), idAt);
        st.Dist = new StepState(distAt != default, idAt > distAt.AddSeconds(1), distAt);
        st.Owners = new StepState(assetAt != default, dataAt > assetAt.AddSeconds(1), assetAt);
        return st;
    }

    private static DateTime Mtime(string path)
    {
        try
        {
            return File.Exists(path) ? File.GetLastWriteTime(path) : default;
        }
        catch
        {
            return default;
        }
    }
}
