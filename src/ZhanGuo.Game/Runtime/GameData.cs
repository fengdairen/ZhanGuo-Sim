using System.Text.Json;
using ZhanGuo.Core.Model;
using ZhanGuo.Core.Serialization;

namespace ZhanGuo.Game.Runtime;

public sealed class CityRow
{
    public string Id = "";
    public string Name = "";
    public string Kind = "";
    public double X;
    public double Y;
    public double Pop; // 万
}

public sealed class RegionRow
{
    public string Id = "";
    public string Name = "";
    public double X;
    public double Y;
    public double Pop; // 万
}

public sealed class PopulationRow
{
    public string Id = "";
    public string CityId = "";
    public string Group = "";
    public double Amount; // 万
}

public sealed class EconomyRow
{
    public string CityId = "";
    public double Development;
    public double Base;
    public double Household;
}

public sealed class MapSummary
{
    public int Faces;
    public int Edges;
    public int Claims;
    public int Rivers;
    public int Lakes;
}

/// <summary>
/// 运行期数据快照。只从 res://data/ 读；data/ 的编辑期文件由
/// tools/pipeline/sync_game_data.py 同步进来。
/// </summary>
public sealed class GameData
{
    public GameState State { get; }
    public List<CityRow> Cities { get; }
    public List<RegionRow> Regions { get; }
    public List<PopulationRow> Populations { get; }
    public Dictionary<string, EconomyRow> Economy { get; }
    public Dictionary<string, string> Ownership { get; }
    public MapSummary Map { get; }
    public string GeneratedAt { get; }
    public int FileCount { get; }

    private GameData(GameState state, List<CityRow> cities, List<RegionRow> regions,
        List<PopulationRow> populations, Dictionary<string, EconomyRow> economy,
        Dictionary<string, string> ownership, MapSummary map, string generatedAt, int fileCount)
    {
        State = state;
        Cities = cities;
        Regions = regions;
        Populations = populations;
        Economy = economy;
        Ownership = ownership;
        Map = map;
        GeneratedAt = generatedAt;
        FileCount = fileCount;
    }

    public static GameData Load()
    {
        var state = JsonSerializer.Deserialize<GameState>(ReadText("res://data/state.txt"), StateLoader.Options)
                    ?? throw new InvalidDataException("state.json 解析失败");

        var cities = new List<CityRow>();
        var rows = Csv.Parse(ReadText("res://data/map/nodes.txt"));
        if (rows.Count > 1)
        {
            var h = Csv.Header(rows[0]);
            foreach (var r in rows.Skip(1))
            {
                cities.Add(new CityRow
                {
                    Id = Csv.Get(r, h, "id"),
                    Name = Csv.Get(r, h, "name"),
                    Kind = Csv.Get(r, h, "kind"),
                    X = Csv.Num(r, h, "x"),
                    Y = Csv.Num(r, h, "y"),
                    Pop = Csv.Num(r, h, "pop"),
                });
            }
        }

        var regions = new List<RegionRow>();
        rows = Csv.Parse(ReadText("res://data/map/regions.txt"));
        if (rows.Count > 1)
        {
            var h = Csv.Header(rows[0]);
            foreach (var r in rows.Skip(1))
            {
                regions.Add(new RegionRow
                {
                    Id = Csv.Get(r, h, "id"),
                    Name = Csv.Get(r, h, "name"),
                    X = Csv.Num(r, h, "x"),
                    Y = Csv.Num(r, h, "y"),
                    Pop = Csv.Num(r, h, "pop"),
                });
            }
        }

        var populations = new List<PopulationRow>();
        rows = Csv.Parse(ReadText("res://data/map/populations.txt"));
        if (rows.Count > 1)
        {
            var h = Csv.Header(rows[0]);
            foreach (var r in rows.Skip(1))
            {
                populations.Add(new PopulationRow
                {
                    Id = Csv.Get(r, h, "id"),
                    CityId = Csv.Get(r, h, "city_id"),
                    Group = Csv.Get(r, h, "group"),
                    Amount = Csv.Num(r, h, "amount"),
                });
            }
        }

        var economy = new Dictionary<string, EconomyRow>();
        rows = Csv.Parse(ReadText("res://data/map/economy.txt"));
        if (rows.Count > 1)
        {
            var h = Csv.Header(rows[0]);
            foreach (var r in rows.Skip(1))
            {
                var id = Csv.Get(r, h, "city_id");
                if (id.Length == 0) continue;
                economy[id] = new EconomyRow
                {
                    CityId = id,
                    Development = Csv.Num(r, h, "development"),
                    Base = Csv.Num(r, h, "base"),
                    Household = Csv.Num(r, h, "household"),
                };
            }
        }

        var ownership = new Dictionary<string, string>();
        rows = Csv.Parse(ReadText("res://data/map/ownership.txt"));
        if (rows.Count > 1)
        {
            var h = Csv.Header(rows[0]);
            foreach (var r in rows.Skip(1))
            {
                var id = Csv.Get(r, h, "city_id");
                var owner = Csv.Get(r, h, "owner");
                if (id.Length > 0 && owner.Length > 0) ownership[id] = owner;
            }
        }

        var map = new MapSummary
        {
            Faces = CountArray("res://data/map/faces.txt", "faces"),
            Edges = CountArray("res://data/map/borders.txt", "edges"),
            Claims = CountArray("res://data/map/borders.txt", "claims"),
            Rivers = CountTopArray("res://data/map/vector/rivers_w.txt"),
            Lakes = CountTopArray("res://data/map/vector/lakes_drawn.txt"),
        };

        var generatedAt = "-";
        var fileCount = 0;
        try
        {
            using var manifest = JsonDocument.Parse(ReadText("res://data/MANIFEST.txt"));
            if (manifest.RootElement.TryGetProperty("generatedAt", out var g)) generatedAt = g.GetString() ?? "-";
            if (manifest.RootElement.TryGetProperty("files", out var files)) fileCount = files.GetArrayLength();
        }
        catch
        {
            // 快照清单缺失不阻断运行；状态栏会显示 "-"。
        }

        return new GameData(state, cities, regions, populations, economy, ownership, map, generatedAt, fileCount);
    }

    private static string ReadText(string path)
    {
        if (!Godot.FileAccess.FileExists(path))
            throw new FileNotFoundException($"缺少数据文件：{path}（先跑 tools/pipeline/sync_game_data.py）");
        return Godot.FileAccess.GetFileAsString(path);
    }

    private static int CountArray(string path, string property)
    {
        using var doc = JsonDocument.Parse(ReadText(path));
        return doc.RootElement.TryGetProperty(property, out var arr) ? arr.GetArrayLength() : 0;
    }

    private static int CountTopArray(string path)
    {
        using var doc = JsonDocument.Parse(ReadText(path));
        return doc.RootElement.ValueKind == JsonValueKind.Array ? doc.RootElement.GetArrayLength() : 0;
    }
}
