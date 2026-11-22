using System.Globalization;
using System.Text.Json;
using Godot;

namespace ZhanGuo.Game.Runtime;

public sealed class MapMeta
{
    public Vector2 Canvas;
    public Vector2I IdSize;
    public Vector2I HoverSize;
    public string GeneratedAt = "";
    public string SourceSha = "";
    public int Faces;
    public int Cities;
    public int NationalSegments;
    public int InternalSegments;
    public int NationalRuns;
    public Dictionary<string, int> NationIndex = new();
}

public sealed class NationStat
{
    public string Id = "";
    public string Name = "";
    public string State = "";
    public Color Color;
    public int Index;
    public int Faces;
    public double Area;
    public Rect2 Bounds;
    public int Cities;
    public int Du;
    public int Cheng;
    public int Yi;
}

public sealed class GeoLine
{
    public string Id = "";
    public Vector2[] Points = System.Array.Empty<Vector2>();

    /// <summary>边界两侧的国号（0 = 未建模地/海侧）；0 条目仅海岸与国界交界会出现。</summary>
    public int NatA;
    public int NatB;
}

public sealed class RiverGeo
{
    public float Width;
    public Vector2[] Points = System.Array.Empty<Vector2>();

    /// <summary>天然源头端（rivers_src.json）：0 无 / 1 首点 / 2 末点 / 3 两端。</summary>
    public int SourceEnd;

    /// <summary>常宽主体折线（源头端剪尾后的剩余部分）；无蝌蚪尾时等于 Points。</summary>
    public Vector2[] BodyPoints = System.Array.Empty<Vector2>();

    /// <summary>每个天然源头一条蝌蚪尾（渐细圆头）；null 表示本段无尾。</summary>
    public List<RiverTail>? Tails;
}

/// <summary>河流源头"蝌蚪尾"几何（加载时预计算，绘制每尾仅 2 次 DrawColoredPolygon）。</summary>
public sealed class RiverTail
{
    /// <summary>描边带多边形（含源头圆头帽），画 RiverCase 色。</summary>
    public Vector2[] CaseRibbon = System.Array.Empty<Vector2>();

    /// <summary>蓝主线带多边形（含源头圆头帽），画 RiverFill 色。</summary>
    public Vector2[] FillRibbon = System.Array.Empty<Vector2>();
}

public sealed class LakeGeo
{
    public string Id = "";
    public string Name = "";
    public Vector2 Center;
    public Vector2[] Points = System.Array.Empty<Vector2>();
}

public sealed class RiverLabel
{
    public string Name = "";
    public Vector2 Pos;
    public int Rank;
    public int Water;
    public float Len;
}

public sealed class TribeGeo
{
    public string Id = "";
    public string Name = "";
    public Vector2 Pos;
    public double Pop; // 万
}

public sealed class CoastGeo
{
    public string Id = "";
    public bool Closed;
    public Vector2[] Points = System.Array.Empty<Vector2>();
}

public sealed class CityGeo
{
    public string Id = "";
    public string Name = "";
    public string Kind = "";
    public Vector2 Pos;
    public double Pop; // 万
}

/// <summary>
/// 地图运行期数据：烘焙产物（ID 图/调色板/国界）+ 现有矢量水系 + 城邑。
/// 只读；所有写操作属于编辑期工具。
/// </summary>
public sealed class MapData
{
    public MapMeta Meta { get; }
    public Color[] Palette { get; }
    public List<NationStat> Nations { get; }
    public Dictionary<int, NationStat> ByIndex { get; }
    public List<GeoLine> NationBorders { get; }
    public List<GeoLine> BlockBorders { get; }

    /// <summary>势力轮廓（NatA/NatB 存势力号），用于选中势力时的虚线边框。</summary>
    public List<GeoLine> FactionBorders { get; }
    public List<Vector2[]> Sea { get; }
    public List<LakeGeo> Lakes { get; }
    public List<RiverGeo> Rivers { get; }
    public List<CoastGeo> Coasts { get; }
    public List<CityGeo> Cities { get; }
    public List<RiverLabel> RiverLabels { get; }
    public List<TribeGeo> Tribes { get; }

    /// <summary>势力名列表（下标 0 = 势力 1）。</summary>
    public List<string> Factions { get; } = new();

    /// <summary>1-based 面号 → 1-based 势力号（0 = 无势力）。</summary>
    public int[] FaceFaction { get; private set; } = System.Array.Empty<int>();

    private const int FaceMapSize = 4096;

    private MapData(MapMeta meta, Color[] palette, List<NationStat> nations,
        List<GeoLine> nationBorders, List<GeoLine> blockBorders, List<GeoLine> factionBorders,
        List<Vector2[]> sea,
        List<LakeGeo> lakes, List<RiverGeo> rivers, List<CoastGeo> coasts, List<CityGeo> cities,
        List<RiverLabel> riverLabels, List<TribeGeo> tribes,
        List<string> factions, int[] faceFaction)
    {
        Meta = meta;
        Palette = palette;
        Nations = nations;
        ByIndex = nations.ToDictionary(n => n.Index);
        NationBorders = nationBorders;
        BlockBorders = blockBorders;
        FactionBorders = factionBorders;
        Sea = sea;
        Lakes = lakes;
        Rivers = rivers;
        Coasts = coasts;
        Cities = cities;
        RiverLabels = riverLabels;
        Tribes = tribes;
        Factions.AddRange(factions);
        FaceFaction = faceFaction;
    }

    public static MapData Load()
    {
        var meta = ReadMeta();
        var palette = ReadPalette();
        var nations = ReadNations();
        var nationBorders = ReadLines("res://assets/map/nation_borders.txt");
        var blockBorders = ReadLines("res://assets/map/block_borders.txt");
        var factionBorders = File.Exists(ProjectSettings.GlobalizePath("res://assets/map/faction_borders.txt"))
            ? ReadLines("res://assets/map/faction_borders.txt")
            : new List<GeoLine>();
        var sea = ReadSea();
        var lakes = ReadLakes();
        var rivers = ReadRivers();
        var coasts = ReadCoasts();
        var cities = ReadCities();
        var riverLabels = ReadRiverLabels();
        var tribes = ReadTribes();
        var (factions, faceFaction) = ReadFaceFactions();

        GD.Print($"MAP_DATA canvas={meta.Canvas} faces={meta.Faces} borders={nationBorders.Count} "
                 + $"sea={sea.Count} lakes={lakes.Count} rivers={rivers.Count} coast={coasts.Count} cities={cities.Count} "
                 + $"riverLabels={riverLabels.Count} tribes={tribes.Count} factions={factions.Count}");
        return new MapData(meta, palette, nations, nationBorders, blockBorders, factionBorders, sea, lakes, rivers,
            coasts, cities, riverLabels, tribes, factions, faceFaction);
    }

    public Texture2D LoadIdTexture(int size)
    {
        var image = DecodePng($"res://assets/map/nation_id_{size}.png.bin");
        if (image.GetFormat() != Image.Format.R8)
        {
            image.Convert(Image.Format.R8);
        }
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    public Image LoadHoverImage(int size)
    {
        var image = DecodePng($"res://assets/map/nation_id_{size}.png.bin");
        if (image.GetFormat() != Image.Format.R8)
        {
            image.Convert(Image.Format.R8);
        }
        return image;
    }

    private static (List<string> Factions, int[] FaceFaction) ReadFaceFactions()
    {
        var factions = new List<string>();
        var faceFaction = System.Array.Empty<int>();
        var path = "res://assets/map/face_factions.txt";
        if (!Godot.FileAccess.FileExists(path)) return (factions, faceFaction);
        using var doc = JsonDocument.Parse(ReadText(path));
        var root = doc.RootElement;
        foreach (var e in root.GetProperty("factions").EnumerateArray())
            factions.Add(Str(e, "name"));
        if (root.TryGetProperty("faceFaction", out var arr))
        {
            var list = new int[arr.GetArrayLength()];
            var i = 0;
            foreach (var v in arr.EnumerateArray()) list[i++] = v.GetInt32();
            faceFaction = list;
        }
        return (factions, faceFaction);
    }

    /// <summary>面号 → 势力号（0 = 无势力）；越界返回 0。</summary>
    public int FactionOfFace(int faceId)
        => faceId >= 1 && faceId < FaceFaction.Length + 1 ? FaceFaction[faceId - 1] : 0;

    /// <summary>面号 RGB8 纹理（GPU，势力 tint 采样）。</summary>
    public Texture2D LoadFaceTexture()
    {
        var image = DecodePng($"res://assets/map/face_id_{FaceMapSize}.png.bin");
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>面号 CPU 图（悬停/点选取面号；RGB8）。</summary>
    public Image LoadFaceHoverImage()
    {
        return DecodePng($"res://assets/map/face_id_{FaceMapSize}.png.bin");
    }

    /// <summary>势力调色板 512×1（列 = 面号；RGB = tint 色，A = 势力号/255）。</summary>
    public Texture2D LoadFactionPaletteTexture()
    {
        var image = Image.CreateEmpty(512, 1, false, Image.Format.Rgba8);
        if (Godot.FileAccess.FileExists("res://assets/map/faction_palette.txt"))
        {
            using var doc = JsonDocument.Parse(ReadText("res://assets/map/faction_palette.txt"));
            var i = 0;
            foreach (var e in doc.RootElement.GetProperty("colors").EnumerateArray())
            {
                if (i >= 512) break;
                image.SetPixel(i, 0, ParseColor(e.GetString() ?? "#00000000"));
                i++;
            }
        }
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    public Texture2D LoadBorderShade()
    {
        var image = DecodePng("res://assets/map/border_shade_4096.png.bin");
        if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    public Texture2D? LoadMountains()
    {
        const string path = "res://assets/map/mount.webp.bin";
        if (!Godot.FileAccess.FileExists(path)) return null;
        var image = new Image();
        var err = image.LoadWebpFromBuffer(ReadBytes(path));
        if (err != Error.Ok)
        {
            GD.PushWarning($"山地纹理解码失败：{err}");
            return null;
        }
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    private static Image DecodePng(string path)
    {
        var image = new Image();
        var err = image.LoadPngFromBuffer(ReadBytes(path));
        if (err != Error.Ok)
            throw new InvalidDataException($"PNG 解码失败：{path}（{err}）");
        return image;
    }

    public Texture2D LoadPaletteTexture()
    {
        var image = Image.CreateEmpty(256, 1, false, Image.Format.Rgba8);
        for (var i = 0; i < 256; i++) image.SetPixel(i, 0, Palette[i]);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    private static MapMeta ReadMeta()
    {
        using var doc = JsonDocument.Parse(ReadText("res://assets/map/map_meta.txt"));
        var root = doc.RootElement;
        var meta = new MapMeta
        {
            Canvas = new Vector2((float)root.GetProperty("canvas")[0].GetDouble(),
                (float)root.GetProperty("canvas")[1].GetDouble()),
            IdSize = new Vector2I(root.GetProperty("id_size")[0].GetInt32(),
                root.GetProperty("id_size")[1].GetInt32()),
            HoverSize = new Vector2I(root.GetProperty("hover_size")[0].GetInt32(),
                root.GetProperty("hover_size")[1].GetInt32()),
            GeneratedAt = Str(root, "generatedAt"),
            SourceSha = Str(root, "sourceSha"),
            Faces = Int(root, "faces"),
            Cities = Int(root, "cities"),
            NationalSegments = Int(root, "nationalSegments"),
            InternalSegments = Int(root, "internalSegments"),
            NationalRuns = Int(root, "nationalRuns"),
        };
        foreach (var p in root.GetProperty("nation_index").EnumerateObject())
            meta.NationIndex[p.Name] = p.Value.GetInt32();
        return meta;
    }

    private static Color[] ReadPalette()
    {
        using var doc = JsonDocument.Parse(ReadText("res://assets/map/palette.txt"));
        var arr = doc.RootElement.GetProperty("colors");
        var colors = new Color[256];
        var i = 0;
        foreach (var e in arr.EnumerateArray())
        {
            if (i >= 256) break;
            colors[i++] = ParseColor(e.GetString() ?? "#00000000");
        }
        while (i < 256) colors[i++] = new Color(0, 0, 0, 0);
        return colors;
    }

    private static List<NationStat> ReadNations()
    {
        using var doc = JsonDocument.Parse(ReadText("res://assets/map/nation_stats.txt"));
        var list = new List<NationStat>();
        foreach (var e in doc.RootElement.GetProperty("nations").EnumerateArray())
        {
            list.Add(new NationStat
            {
                Id = Str(e, "id"),
                Name = Str(e, "name"),
                State = Str(e, "state"),
                Color = ParseColor(Str(e, "color")),
                Index = Int(e, "index"),
                Faces = Int(e, "faces"),
                Area = e.TryGetProperty("area", out var a) ? a.GetDouble() : 0,
                Bounds = ReadBounds(e),
                Cities = Int(e, "cities"),
                Du = Int(e, "du"),
                Cheng = Int(e, "cheng"),
                Yi = Int(e, "yi"),
            });
        }
        return list;
    }

    private static List<GeoLine> ReadLines(string path)
    {
        using var doc = JsonDocument.Parse(ReadText(path));
        var list = new List<GeoLine>();
        foreach (var e in doc.RootElement.GetProperty("lines").EnumerateArray())
        {
            var line = new GeoLine
            {
                Id = Str(e, "id"),
                Points = ReadPoints(e.GetProperty("pts")),
            };
            if (e.TryGetProperty("nat", out var nat) && nat.ValueKind == JsonValueKind.Array
                && nat.GetArrayLength() >= 2)
            {
                line.NatA = nat[0].GetInt32();
                line.NatB = nat[1].GetInt32();
            }
            else if (e.TryGetProperty("fac", out var fac) && fac.ValueKind == JsonValueKind.Array
                     && fac.GetArrayLength() >= 2)
            {
                // 势力轮廓复用同一结构：NatA/NatB 存势力号。
                line.NatA = fac[0].GetInt32();
                line.NatB = fac[1].GetInt32();
            }
            list.Add(line);
        }
        return list;
    }

    private static List<Vector2[]> ReadSea()
    {
        using var doc = JsonDocument.Parse(ReadText("res://data/map/vector/sea_from_coast.txt"));
        var list = new List<Vector2[]>();
        foreach (var ring in doc.RootElement.EnumerateArray())
        {
            var pts = ReadPoints(ring);
            if (pts.Length >= 3) list.Add(pts);
        }
        return list;
    }

    private static List<LakeGeo> ReadLakes()
    {
        using var doc = JsonDocument.Parse(ReadText("res://data/map/vector/lakes_drawn.txt"));
        var list = new List<LakeGeo>();
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            var pts = ReadFlatPairs(e.GetProperty("pts"));
            if (pts.Length >= 3)
            {
                list.Add(new LakeGeo
                {
                    Id = Str(e, "id"),
                    Name = Str(e, "name"),
                    Center = e.TryGetProperty("cx", out var cx) && e.TryGetProperty("cy", out var cy)
                        ? new Vector2((float)cx.GetDouble(), (float)cy.GetDouble())
                        : pts[0],
                    Points = pts,
                });
            }
        }
        return list;
    }

    private static List<RiverGeo> ReadRivers()
    {
        using var doc = JsonDocument.Parse(ReadText("res://data/map/vector/rivers_w.txt"));
        var list = new List<RiverGeo>();
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            if (e.ValueKind != JsonValueKind.Array || e.GetArrayLength() < 3) continue;
            var width = (float)e[0].GetDouble();
            var pts = ReadFlatPairs(e, 1);
            if (pts.Length >= 2) list.Add(new RiverGeo { Width = width, Points = pts });
        }

        // 源头标记（蝌蚪尾）：与 rivers_w.txt 平行的 int 数组；缺文件/长度不符时全部不剪尾
        try
        {
            using var sdoc = JsonDocument.Parse(ReadText("res://data/map/vector/rivers_src.txt"));
            var flags = new List<int>();
            foreach (var s in sdoc.RootElement.EnumerateArray())
                if (s.ValueKind == JsonValueKind.Number) flags.Add(s.GetInt32());
            for (var i = 0; i < list.Count && i < flags.Count; i++)
                list[i].SourceEnd = flags[i];
        }
        catch
        {
            // 旧快照没有 rivers_src.txt：跳过
        }

        BuildRiverTails(list);
        return list;
    }

    private static float PolyLength(Vector2[] pts)
    {
        float len = 0;
        for (var i = 1; i < pts.Length; i++) len += pts[i].DistanceTo(pts[i - 1]);
        return len;
    }

    private sealed class TailBuild
    {
        public RiverTail Tail = null!;
        public int SplitIdx;       // oriented 折线上跨过剪尾长度的段起点索引
        public Vector2 Junction;   // 剪尾结束点（恢复全宽处）
    }

    /// <summary>在 oriented 折线的首端构建蝌蚪尾（渐细圆头）；maxLen 限制尾长占比。失败返回 null。</summary>
    private static TailBuild? BuildTail(Vector2[] oriented, float w, float maxLen)
    {
        var cum = new float[oriented.Length];
        for (var i = 1; i < oriented.Length; i++)
            cum[i] = cum[i - 1] + oriented[i].DistanceTo(oriented[i - 1]);
        var tailLen = Mathf.Min(Mathf.Clamp(w * 5.5f, 26f, 90f), maxLen);
        if (tailLen < 6f || cum[^1] < 8f) return null;

        // 剪尾结束点：跨过 tailLen 的段内插值
        var k = 1;
        while (k < oriented.Length - 1 && cum[k] < tailLen) k++;
        var segLen = cum[k] - cum[k - 1];
        var f = segLen > 1e-6f ? Mathf.Clamp((tailLen - cum[k - 1]) / segLen, 0f, 1f) : 0f;
        var junction = oriented[k - 1].Lerp(oriented[k], f);

        // 源头→汇流点等弧长采样
        var n = Mathf.Clamp((int)(tailLen / 11f), 3, 8);
        var samples = new Vector2[n + 1];
        var si = 1;
        for (var i = 0; i <= n; i++)
        {
            var target = tailLen * i / n;
            while (si < oriented.Length - 1 && cum[si] < target) si++;
            var l0 = cum[si - 1];
            var l1 = cum[si];
            var t = l1 > l0 + 1e-6f ? Mathf.Clamp((target - l0) / (l1 - l0), 0f, 1f) : 0f;
            samples[i] = oriented[si - 1].Lerp(oriented[si], t);
        }
        samples[0] = oriented[0];
        samples[n] = junction;

        // 宽度剖面：源头端细圆头 → smoothstep 渐宽 → 汇流点全宽
        float wTip = Mathf.Max(1.0f, w * 0.4f);
        var fw = new float[n + 1];
        var cw = new float[n + 1];
        for (var i = 0; i <= n; i++)
        {
            var u = (float)i / n;
            var s = u * u * (3f - 2f * u);
            fw[i] = wTip + (w - wTip) * s;
            cw[i] = fw[i] + 1.5f;
        }

        var normals = new Vector2[n + 1];
        for (var i = 0; i <= n; i++)
        {
            var a = samples[Math.Max(i - 1, 0)];
            var b = samples[Math.Min(i + 1, n)];
            var dir = b - a;
            if (dir.LengthSquared() < 1e-9f) dir = samples[n] - samples[0];
            dir = dir.Normalized();
            normals[i] = new Vector2(-dir.Y, dir.X);
        }

        return new TailBuild
        {
            Tail = new RiverTail
            {
                CaseRibbon = BuildRibbon(samples, normals, cw),
                FillRibbon = BuildRibbon(samples, normals, fw),
            },
            SplitIdx = k,
            Junction = junction,
        };
    }

    /// <summary>沿采样线构建带源头圆头帽的变宽条带多边形（首尾闭合）。</summary>
    private static Vector2[] BuildRibbon(Vector2[] samples, Vector2[] normals, float[] widths)
    {
        var n = samples.Length - 1;
        var ribbon = new List<Vector2>((n + 1) * 2 + 7);
        var rc = widths[0] / 2f;
        var t0 = (samples[1] - samples[0]).Normalized();
        if (t0.LengthSquared() < 1e-9f) t0 = Vector2.Right;
        var back = -t0;
        for (var q = 0; q <= 6; q++)   // 圆头帽：半圆弧，左→后→右
        {
            var ang = Mathf.Pi * q / 6f;
            ribbon.Add(samples[0] + (normals[0] * Mathf.Cos(ang) + back * Mathf.Sin(ang)) * rc);
        }
        for (var i = 0; i <= n; i++) ribbon.Add(samples[i] - normals[i] * (widths[i] / 2f));
        for (var i = n; i >= 0; i--) ribbon.Add(samples[i] + normals[i] * (widths[i] / 2f));
        return ribbon.ToArray();
    }

    /// <summary>按 SourceEnd 给每段河构建蝌蚪尾几何（加载时一次）。</summary>
    private static void BuildRiverTails(List<RiverGeo> rivers)
    {
        foreach (var r in rivers)
        {
            r.BodyPoints = r.Points;
            var end = r.SourceEnd;
            if (end is not (1 or 2 or 3)) continue;
            var pts = r.Points;
            if (pts.Length < 2 || r.Width <= 0) { r.SourceEnd = 0; continue; }

            var maxTail = PolyLength(pts) * 0.55f;

            // 折线统一成"从源头出发"的方向
            Vector2[] oriented;
            if (end == 2 || end == 3)
            {
                oriented = new Vector2[pts.Length];
                for (var i = 0; i < pts.Length; i++) oriented[i] = pts[pts.Length - 1 - i];
            }
            else
            {
                oriented = pts;
            }

            var tb = BuildTail(oriented, r.Width, maxTail);
            if (tb == null || oriented.Length - tb.SplitIdx < 1) { r.SourceEnd = 0; continue; }

            var body = new Vector2[oriented.Length - tb.SplitIdx + 1];
            body[0] = tb.Junction;
            Array.Copy(oriented, tb.SplitIdx, body, 1, oriented.Length - tb.SplitIdx);
            if (body.Length < 2) { r.SourceEnd = 0; continue; }

            r.BodyPoints = body;
            r.Tails = new List<RiverTail> { tb.Tail };
        }
    }

    private static List<CoastGeo> ReadCoasts()
    {
        using var doc = JsonDocument.Parse(ReadText("res://data/map/vector/coast_drawn.txt"));
        var list = new List<CoastGeo>();
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            var pts = ReadFlatPairs(e.GetProperty("pts"));
            if (pts.Length >= 2)
            {
                list.Add(new CoastGeo
                {
                    Id = Str(e, "id"),
                    Closed = e.TryGetProperty("closed", out var c) && c.ValueKind == JsonValueKind.True,
                    Points = pts,
                });
            }
        }
        return list;
    }

    private static List<CityGeo> ReadCities()
    {
        var rows = Csv.Parse(ReadText("res://data/map/nodes.txt"));
        var list = new List<CityGeo>();
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            list.Add(new CityGeo
            {
                Id = Csv.Get(r, h, "id"),
                Name = Csv.Get(r, h, "name"),
                Kind = Csv.Get(r, h, "kind"),
                Pos = new Vector2((float)Csv.Num(r, h, "x"), (float)Csv.Num(r, h, "y")),
                Pop = Csv.Num(r, h, "pop"),
            });
        }
        return list;
    }

    private static List<RiverLabel> ReadRiverLabels()
    {
        using var doc = JsonDocument.Parse(ReadText("res://data/map/vector/river_labels.txt"));
        var list = new List<RiverLabel>();
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            list.Add(new RiverLabel
            {
                Name = Str(e, "name"),
                Pos = new Vector2((float)e.GetProperty("x").GetDouble(), (float)e.GetProperty("y").GetDouble()),
                Rank = Int(e, "rank"),
                Water = Int(e, "water"),
                Len = (float)(e.TryGetProperty("len", out var l) ? l.GetDouble() : 0),
            });
        }
        return list;
    }

    private static List<TribeGeo> ReadTribes()
    {
        var rows = Csv.Parse(ReadText("res://data/map/regions.txt"));
        var list = new List<TribeGeo>();
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            list.Add(new TribeGeo
            {
                Id = Csv.Get(r, h, "id"),
                Name = Csv.Get(r, h, "name"),
                Pos = new Vector2((float)Csv.Num(r, h, "x"), (float)Csv.Num(r, h, "y")),
                Pop = Csv.Num(r, h, "pop"),
            });
        }
        return list;
    }

    private static Vector2[] ReadPoints(JsonElement arr)
    {
        var pts = new Vector2[arr.GetArrayLength()];
        var i = 0;
        foreach (var p in arr.EnumerateArray())
        {
            pts[i++] = new Vector2((float)p[0].GetDouble(), (float)p[1].GetDouble());
        }
        return pts;
    }

    private static Vector2[] ReadFlatPairs(JsonElement arr, int start = 0)
    {
        var count = (arr.GetArrayLength() - start) / 2;
        if (count <= 0) return System.Array.Empty<Vector2>();
        var pts = new Vector2[count];
        for (var i = 0; i < count; i++)
        {
            pts[i] = new Vector2((float)arr[start + i * 2].GetDouble(),
                (float)arr[start + i * 2 + 1].GetDouble());
        }
        return pts;
    }

    private static Rect2 ReadBounds(JsonElement e)
    {
        if (!e.TryGetProperty("bbox", out var b) || b.GetArrayLength() < 4) return new Rect2();
        var x0 = (float)b[0].GetDouble();
        var y0 = (float)b[1].GetDouble();
        var x1 = (float)b[2].GetDouble();
        var y1 = (float)b[3].GetDouble();
        return new Rect2(x0, y0, Mathf.Max(0, x1 - x0), Mathf.Max(0, y1 - y0));
    }

    private static string ReadText(string path)
    {
        if (!Godot.FileAccess.FileExists(path))
            throw new FileNotFoundException($"缺少地图文件：{path}（先跑 tools/pipeline/bake_map.py）");
        return Godot.FileAccess.GetFileAsString(path);
    }

    private static byte[] ReadBytes(string path)
    {
        if (!Godot.FileAccess.FileExists(path))
            throw new FileNotFoundException($"缺少地图文件：{path}（先跑 tools/pipeline/bake_map.py）");
        return Godot.FileAccess.GetFileAsBytes(path);
    }

    private static string Str(JsonElement e, string name)
        => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";

    private static int Int(JsonElement e, string name)
        => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetInt32() : 0;

    private static Color ParseColor(string hex)
    {
        var s = (hex ?? "").Trim().TrimStart('#');
        if (s.Length < 6) return new Color(0.5f, 0.5f, 0.5f, 1);
        byte r = byte.Parse(s.Substring(0, 2), NumberStyles.HexNumber);
        byte g = byte.Parse(s.Substring(2, 2), NumberStyles.HexNumber);
        byte b = byte.Parse(s.Substring(4, 2), NumberStyles.HexNumber);
        byte a = s.Length >= 8 ? byte.Parse(s.Substring(6, 2), NumberStyles.HexNumber) : (byte)255;
        return new Color(r / 255f, g / 255f, b / 255f, a / 255f);
    }
}
