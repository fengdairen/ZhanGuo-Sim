using System.Globalization;
using System.Text.Json;
using Godot;

namespace ZhanGuo.Map.Runtime;

public sealed class ParcelMeta
{
    public Vector2 Canvas = new(9101, 8509);
    public Vector2I IdSize = new(8192, 7659);
    public Vector2I PickSize = new(2048, 1914);
    public float TexelWorld = 9101f / 8192f;
    public int Parcels;
    public string GeneratedAt = "";
}

public sealed class NationInfo
{
    public int Index;          // 1..255，0 = 无主
    public string Id = "";
    public string Name = "";
    public string State = "";
    public Color Color;
}

/// <summary>地方势力（半独立政权：独立税收、上缴贡赋、无独立外交）。</summary>
public sealed class FactionInfo
{
    public int Index;
    public string Id = "";
    public string Name = "";
    public string Nation = "";
    public int NationIndex;
    public Color Color;
    public Vector2 Center;
    public float Area;
}

/// <summary>国名标注：国家领土的重心 + 面积（面积用来定字号）。</summary>
/// <summary>地块轮廓（放大时画矢量边界）。</summary>
public sealed class ParcelShape
{
    public int Id;
    public Vector2[] Ring = System.Array.Empty<Vector2>();
    public List<Vector2[]> Holes = new();
}

/// <summary>国名分片：同国连通的一块领土（飞地各自成片）。</summary>
public sealed class NationPart
{
    public int Nation;
    public string Name = "";
    public Vector2 Center;
    public float Area;
    public int Parcels;
}

public sealed class NationSpot
{
    public int Index;
    public string Id = "";
    public string Name = "";
    public Vector2 Center;
    public float Area;
}

public sealed class GeoLine
{
    public string Id = "";
    public Vector2[] Points = System.Array.Empty<Vector2>();
}

public sealed class RiverGeo
{
    public float Width;
    public Vector2[] Points = System.Array.Empty<Vector2>();
    public int SourceEnd;
    public Vector2[] BodyPoints = System.Array.Empty<Vector2>();
    public List<RiverTail>? Tails;
}

public sealed class RiverTail
{
    public Vector2[] CaseRibbon = System.Array.Empty<Vector2>();
    public Vector2[] FillRibbon = System.Array.Empty<Vector2>();
}

public sealed class RiverPath
{
    public int Id;
    public string Name = "";
    public float Width;
    public Vector2[] Points = System.Array.Empty<Vector2>();
    /// <summary>每点的宽度系数：源头 0 → 满宽 1，河口/汇流恒为 1。</summary>
    public float[] Taper = System.Array.Empty<float>();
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
    public double Pop;
}

public sealed class TribeGeo
{
    public string Id = "";
    public string Name = "";
    public Vector2 Pos;
    public double Pop;
}

/// <summary>
/// P 社方案运行期数据：地块号位图是唯一真相，归属是一张表。
/// 国界不存几何——由 shader 用「距离场 + 相邻地块归属不同」现场算。
/// </summary>
public sealed class MapData
{
    public ParcelMeta Meta { get; }
    public List<NationInfo> Nations { get; } = new();
    public Dictionary<int, NationInfo> ByIndex { get; } = new();

    /// <summary>地块号 → 国号（0 = 无主）；长度 OwnershipSize。</summary>
    public byte[] Owners { get; }

    /// <summary>地块几何（只用于信息展示与校验，渲染不读它）。</summary>
    public Dictionary<int, string> ParcelNames { get; } = new();

    /// <summary>国名标注点位（按地块面积加权的质心，derive_parcel_owners.py 写）。</summary>
    public List<NationSpot> NationSpots { get; } = new();

    public List<NationPart> NationParts { get; } = new();

    /// <summary>读 nation_parts.json（按连通分片算的国名锚点）；文件缺失时为空。</summary>
    private static List<NationPart> ReadNationParts()
    {
        var list = new List<NationPart>();
        var path = "res://assets/map/nation_parts.json";
        if (!Godot.FileAccess.FileExists(path)) return list;
        using var f = Godot.FileAccess.Open(path, Godot.FileAccess.ModeFlags.Read);
        if (f == null) return list;
        var json = Godot.Json.ParseString(f.GetAsText());
        if (json.VariantType != Godot.Variant.Type.Dictionary) return list;
        var dict = json.AsGodotDictionary();
        if (!dict.ContainsKey("parts")) return list;
        foreach (var item in dict["parts"].AsGodotArray())
        {
            if (item.VariantType != Godot.Variant.Type.Dictionary) continue;
            var d = item.AsGodotDictionary();
            list.Add(new NationPart
            {
                Nation = (int)d.GetValueOrDefault("nation", 0),
                Name = d.GetValueOrDefault("name", "").AsString(),
                Center = new Vector2((float)d.GetValueOrDefault("x", 0.0), (float)d.GetValueOrDefault("y", 0.0)),
                Area = (float)d.GetValueOrDefault("area", 0.0),
                Parcels = (int)d.GetValueOrDefault("parcels", 0),
            });
        }
        return list;
    }

    /// <summary>势力表（factions.txt）+ 标注位置。</summary>
    public List<FactionInfo> Factions { get; } = new();

    /// <summary>地块轮廓（parcel_rings.json）。</summary>
    public List<ParcelShape> ParcelShapes { get; } = new();

    /// <summary>线网络（bake_line_network.py）：chains 端点钉在三叉点上，junctions 用来补圆盘。</summary>
    public sealed record LineSet(Vector2[][] Chains, Vector2[] Junctions);
    public Dictionary<string, LineSet> LineSets { get; } = new();

    /// <summary>带两侧归属的地块边界链：给选中色带用（也是国界/地块线的共同几何）。</summary>
    public sealed record LandChain(Vector2[] Points, int PidA, int NatA, int FacA, int PidB, int NatB, int FacB);
    public List<LandChain> LandChains { get; } = new();
    /// <summary>选中色带用：陆界 + 海岸 + 湖岸（都带两侧 tag）。</summary>
    public List<LandChain> BandChains { get; } = new();
    public Vector2[] LandJunctions { get; private set; } = System.Array.Empty<Vector2>();

    /// <summary>河流：从 water_id 的像素链抽出的平滑折线（bake_river_paths.py）。
    /// 画成带状网格，不再走距离场 —— 距离场只能表达"离骨架多远"，骨架的像素台阶会变成折角。</summary>
    public List<RiverPath> RiverPaths { get; } = new();

    /// <summary>湖（只用于湖名：锚点由 bake_lake_pixels.py 按像素质心写 lake_centroids.txt）。</summary>
    public List<LakeGeo> Lakes { get; }
    public List<CityGeo> Cities { get; }
    public List<RiverLabel> RiverLabels { get; }
    public List<TribeGeo> Tribes { get; }
    public List<GeoLine> BlockBorders { get; } = new();

    public const int OwnershipSize = 4096;

    private MapData(ParcelMeta meta, List<NationInfo> nations, byte[] owners,
        List<LakeGeo> lakes,
        List<CityGeo> cities, List<RiverLabel> riverLabels, List<TribeGeo> tribes,
        Dictionary<int, string> parcelNames, List<NationSpot> nationSpots, List<ParcelShape> parcelShapes)
    {
        Meta = meta;
        Owners = owners;
        Nations = nations;
        foreach (var n in nations) ByIndex[n.Index] = n;
        Lakes = lakes;
        Cities = cities;
        RiverLabels = riverLabels;
        Tribes = tribes;
        ParcelNames = parcelNames;
        NationSpots.AddRange(nationSpots);
        Factions.AddRange(FactionList);
        ParcelShapes.AddRange(parcelShapes);
        Meta.TexelWorld = meta.Canvas.X / meta.IdSize.X;
        LoadLineSets();
    }

    private void LoadLineSets()
    {
        const string path = "res://assets/map/line_network.json";
        if (!Godot.FileAccess.FileExists(path)) return;
        try
        {
            using var doc = JsonDocument.Parse(ReadText(path));
            if (!doc.RootElement.TryGetProperty("sets", out var sets)) return;
            foreach (var prop in sets.EnumerateObject())
            {
                var chains = new List<Vector2[]>();
                var junctions = new List<Vector2>();
                if (prop.Value.TryGetProperty("chains", out var ch))
                {
                    foreach (var chain in ch.EnumerateArray())
                    {
                        var pts = new List<Vector2>();
                        foreach (var p in chain.GetProperty("p").EnumerateArray())
                            pts.Add(new Vector2(p[0].GetSingle(), p[1].GetSingle()));
                        if (pts.Count < 2) continue;
                        var a = chain.GetProperty("a");
                        var b = chain.GetProperty("b");
                        var lc = new LandChain(pts.ToArray(),
                            a[0].GetInt32(), a[1].GetInt32(), a[2].GetInt32(),
                            b[0].GetInt32(), b[1].GetInt32(), b[2].GetInt32());
                        chains.Add(lc.Points);
                        if (prop.Name == "land") LandChains.Add(lc);
                        else BandChains.Add(lc);
                    }
                }
                if (prop.Value.TryGetProperty("junctions", out var jn))
                {
                    foreach (var p in jn.EnumerateArray())
                        junctions.Add(new Vector2(p[0].GetSingle(), p[1].GetSingle()));
                }
                LineSets[prop.Name] = new LineSet(chains.ToArray(), junctions.ToArray());
            }
            BandChains.AddRange(LandChains);
        }
        catch (Exception ex)
        {
            GD.PushWarning($"line_network.json 读取失败：{ex.Message}");
        }
    }

    public static MapData Load()
    {
        var meta = ReadMeta();
        var nations = ReadNations();
        var owners = ReadOwners();
        var parcelNames = ReadParcelNames();
        var nationSpots = ReadNationSpots();
        var nationParts = ReadNationParts();
        var parcelShapes = ReadParcelShapes();
        parcelShapes = parcelShapes;
        var lakes = ReadLakes();
        var cities = ReadCities();
        var riverLabels = ReadRiverLabels();
        var tribes = ReadTribes();
        GD.Print($"MAP_DATA canvas={meta.Canvas} id={meta.IdSize} parcels={meta.Parcels} "
                 + $"nations={nations.Count} owned={CountOwned(owners)} lakes={lakes.Count} "
                 + $"cities={cities.Count} riverLabels={riverLabels.Count} "
                 + $"tribes={tribes.Count}");
        var data = new MapData(meta, nations, owners, lakes, cities, riverLabels, tribes, parcelNames, nationSpots, parcelShapes);
        data.NationParts.AddRange(nationParts);
        data.RiverPaths.AddRange(ReadRiverPaths());
        return data;
    }

    private static int CountOwned(byte[] owners)
    {
        var n = 0;
        foreach (var b in owners) if (b != 0) n++;
        return n;
    }

    // ---------- 纹理 ----------

    /// <summary>地块号 RG8（8192×7659）。PNG 是 La8：L=低字节、A=高字节，字节序与 Rg8 相同。</summary>
    public Texture2D LoadParcelTexture()
    {
        var image = DecodePng("res://assets/map/parcel_id_8192.png.bin");
        image = ToRg8(image);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    public Texture2D LoadDistTexture()
    {
        // 优先 4096（显存 1/4），没有再退回 8192；shader 按 dist_texel 解码，两种都能用。
        Image? image = null;
        foreach (var rel in new[] { "parcel_dist_4096.png.bin", "parcel_dist_8192.png.bin" })
        {
            var path = "res://assets/map/" + rel;
            if (!Godot.FileAccess.FileExists(path)) continue;
            image = DecodePng(path);
            if (image != null) break;
        }
        if (image == null) throw new System.IO.FileNotFoundException("缺 parcel_dist_4096/8192.png.bin");
        if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>河流像素渲染用：水图 id / 距离场 / 最近河号 / 宽度 LUT（后三张由 bake_river_pixels.py 烘）。</summary>
    public (Texture2D? Id, Texture2D? Dist, Texture2D? Nearest, Texture2D? Width,
            Texture2D? Taper, Texture2D? Cap) LoadRiverPixelTextures()
    {
        Texture2D? Load(string rel)
        {
            var path = "res://assets/map/" + rel;
            if (!Godot.FileAccess.FileExists(path)) return null;
            var image = DecodePng(path);
            if (image == null) return null;
            if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
            var tex = ImageTexture.CreateFromImage(image);
            image.Dispose();
            return tex;
        }
        return (Load("water_id_8192.png.bin"),
                Load("river_dist_8192.png.bin"),
                Load("river_nearest_8192.png.bin"),
                Load("river_width_256.png.bin"),
                Load("river_taper_8192.png.bin"),
                Load("river_cap_8192.png.bin"));
    }

    /// <summary>湖泊像素渲染要的两张图：水图（183–213 判湖）+ 湖岸距离场（抗锯齿与描边）。</summary>
    public (Texture2D? WaterId, Texture2D? LakeDist) LoadLakePixelTextures()
    {
        Texture2D? Load(string rel)
        {
            var path = "res://assets/map/" + rel;
            if (!Godot.FileAccess.FileExists(path)) return null;
            var image = DecodePng(path);
            if (image == null) return null;
            if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
            var tex = ImageTexture.CreateFromImage(image);
            image.Dispose();
            return tex;
        }
        var lakeDist = Load("lake_dist_4096.png.bin") ?? Load("lake_dist_8192.png.bin");
        // 水号图优先 4096（只用于判"湖/水"，河号不读；2×2 取最大，湖岸最多胀 1 texel）
        var waterId = Load("water_id_4096.png.bin") ?? Load("water_id_8192.png.bin");
        return (waterId, lakeDist);
    }

    /// <summary>地表类别图（R8：0 平原 / 1 山地 / 2 湖 / 3 海），给纸面颗粒选强度。
    /// 优先 4096，再退 2048（默认 2048）。</summary>
    public Texture2D? LoadSurfaceTexture()    {
        foreach (var rel in new[] { "parcel_surface_4096.png.bin", "parcel_surface_2048.png.bin" })
        {
            var path = "res://assets/map/" + rel;
            if (!Godot.FileAccess.FileExists(path)) continue;
            var image = DecodePng(path);
            if (image == null) continue;
            if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
            var texture = ImageTexture.CreateFromImage(image);
            image.Dispose();
            return texture;
        }
        return null;
    }

    /// <summary>山地掩码（R8，255=山地）。斜线由 HatchShader 按屏幕尺度现算，这张只存"哪些像素是山地"。
    /// 优先 4096，再退 2048。</summary>
    public Texture2D? LoadTerrainMaskTexture()    {
        foreach (var rel in new[] { "parcel_terrain_mask_4096.png.bin", "parcel_terrain_mask_2048.png.bin" })
        {
            var path = "res://assets/map/" + rel;
            if (!Godot.FileAccess.FileExists(path)) continue;
            var image = DecodePng(path);
            if (image == null) continue;
            if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
            var texture = ImageTexture.CreateFromImage(image);
            image.Dispose();
            return texture;
        }
        return null;
    }

    /// <summary>国界颜色（RGB）：两侧国色各半再压暗，4096 宽。</summary>
    public Texture2D? LoadBorderColorTexture()
    {
        var path = "res://assets/map/parcel_border_color_4096.png.bin";
        if (!Godot.FileAccess.FileExists(path)) return null;
        var image = DecodePng(path);
        if (image == null) return null;
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>边界掩码（R8）：烘焙期画好的地块线/国界线，带抗锯齿；湖内已剪断。</summary>
    public Texture2D? LoadBorderMaskTexture()
    {
        // 优先用 16384 的（2x 下每 texel ≈1.1 屏幕像素）；没有就退回 8192
        var path = "res://assets/map/parcel_border_mask_12288.png.bin";
        if (!Godot.FileAccess.FileExists(path))
            path = "res://assets/map/parcel_border_mask_16384.png.bin";
        if (!Godot.FileAccess.FileExists(path))
            path = "res://assets/map/parcel_border_mask_8192.png.bin";
        if (!Godot.FileAccess.FileExists(path)) return null;
        var image = DecodePng(path);
        if (image == null) return null;
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>CPU 拾取图（2048 宽 RG8），点击/悬停用。</summary>
    public Image LoadPickImage() => ToRg8(DecodePng("res://assets/map/parcel_pick_2048.png.bin"));

    public Texture2D LoadOwnersTexture()
    {
        var image = Image.CreateFromData(OwnershipSize, 1, false, Image.Format.R8, Owners);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    public Texture2D LoadPaletteTexture()
    {
        var image = Image.CreateEmpty(256, 1, false, Image.Format.Rgba8);
        for (var i = 0; i < 256; i++)
        {
            var c = ByIndex.TryGetValue(i, out var n) ? n.Color : new Color(0, 0, 0, 0);
            image.SetPixel(i, 0, c);
        }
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
        // 4550×4254 RGBA 在 GPU 上是 77 MB，而它只是一层 0.26 透明度的软水彩。
        // 收到 3072 宽（≈35 MB）；再小在 1.3× 会明显发糊。
        // 注意不能用 Image.Compress：那东西只在编辑器构建可用，导出后会 Unavailable。
        const int MaxW = 3072;
        if (image.GetWidth() > MaxW)
        {
            var h = Mathf.RoundToInt(image.GetHeight() * (float)MaxW / image.GetWidth());
            image.Resize(MaxW, h, Image.Interpolation.Bilinear);
        }
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>任意 2 通道 PNG（La8/Rg8/L8）→ Rg8。</summary>
    private static Image ToRg8(Image image)
    {
        if (image.GetFormat() == Image.Format.Rg8) return image;
        if (image.GetFormat() == Image.Format.La8)
        {
            var data = image.GetData();
            var rg = Image.CreateFromData(image.GetWidth(), image.GetHeight(), false, Image.Format.Rg8, data);
            image.Dispose();
            return rg;
        }
        GD.PushWarning($"地块位图格式异常：{image.GetFormat()}");
        image.Convert(Image.Format.Rg8);
        return image;
    }

    // ---------- 文本/表格 ----------

    private static ParcelMeta ReadMeta()
    {
        using var doc = JsonDocument.Parse(ReadText("res://assets/map/parcel_meta.txt"));
        var root = doc.RootElement;
        return new ParcelMeta
        {
            Canvas = new Vector2((float)root.GetProperty("canvas")[0].GetDouble(),
                (float)root.GetProperty("canvas")[1].GetDouble()),
            IdSize = new Vector2I(root.GetProperty("id_size")[0].GetInt32(),
                root.GetProperty("id_size")[1].GetInt32()),
            PickSize = new Vector2I(root.GetProperty("pick_size")[0].GetInt32(),
                root.GetProperty("pick_size")[1].GetInt32()),
            Parcels = root.TryGetProperty("parcels", out var p) ? p.GetInt32() : 0,
            GeneratedAt = root.TryGetProperty("generatedAt", out var g) ? g.GetString() ?? "" : "",
        };
    }

    private static List<NationInfo> ReadNations()
    {
        using var doc = JsonDocument.Parse(ReadText("res://assets/map/nations.txt"));
        var list = new List<NationInfo>();
        foreach (var e in doc.RootElement.GetProperty("nations").EnumerateArray())
        {
            list.Add(new NationInfo
            {
                Index = e.GetProperty("index").GetInt32(),
                Id = Str(e, "id"),
                Name = Str(e, "name"),
                State = Str(e, "state"),
                Color = ParseColor(Str(e, "color")),
            });
        }
        return list;
    }

    private static byte[] ReadOwners()
    {
        var owners = new byte[OwnershipSize];
        var rows = Csv.Parse(ReadText("res://assets/map/parcel_owners.txt"));
        if (rows.Count == 0) return owners;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            var pid = (int)Csv.Num(r, h, "parcel_id");
            if (pid <= 0 || pid >= OwnershipSize) continue;
            var nation = (int)Csv.Num(r, h, "nation_index");
            owners[pid] = (byte)Math.Clamp(nation, 0, 255);
        }
        return owners;
    }

    private static Dictionary<int, string> ReadParcelNames()
    {
        var map = new Dictionary<int, string>();
        var rows = Csv.Parse(ReadText("res://assets/map/parcel_colors.txt"));
        if (rows.Count == 0) return map;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            var id = Csv.Get(r, h, "parcel_id").TrimStart('p', 'P');
            if (int.TryParse(id, out var pid)) map[pid] = Csv.Get(r, h, "name");
        }
        return map;
    }

    private static readonly byte[] FactionOwners = ReadFactionOwners();
    private static readonly List<FactionInfo> FactionList = ReadFactions();

    private static byte[] ReadFactionOwners()
    {
        var arr = new byte[OwnershipSize];
        var path = "res://assets/map/faction_owners.txt";
        if (!Godot.FileAccess.FileExists(path)) return arr;
        var rows = Csv.Parse(Godot.FileAccess.GetFileAsString(path));
        if (rows.Count == 0) return arr;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            if (!int.TryParse(Csv.Get(r, h, "parcel_id"), out var pid)) continue;
            if (!int.TryParse(Csv.Get(r, h, "faction_index"), out var fi)) continue;
            if (pid > 0 && pid < OwnershipSize) arr[pid] = (byte)fi;
        }
        return arr;
    }

    private static List<FactionInfo> ReadFactions()
    {
        var list = new List<FactionInfo>();
        var path = "res://assets/map/factions.txt";
        if (!Godot.FileAccess.FileExists(path)) return list;
        var spots = new Dictionary<int, (Vector2 Center, float Area)>();
        var cpath = "res://assets/map/faction_centroids.txt";
        if (Godot.FileAccess.FileExists(cpath))
        {
            var rows = Csv.Parse(Godot.FileAccess.GetFileAsString(cpath));
            if (rows.Count > 1)
            {
                var h = Csv.Header(rows[0]);
                foreach (var r in rows.Skip(1))
                {
                    if (!int.TryParse(Csv.Get(r, h, "faction_index"), out var i)) continue;
                    if (!float.TryParse(Csv.Get(r, h, "cx"), out var cx)) continue;
                    if (!float.TryParse(Csv.Get(r, h, "cy"), out var cy)) continue;
                    float.TryParse(Csv.Get(r, h, "area"), out var area);
                    spots[i] = (new Vector2(cx, cy), area);
                }
            }
        }
        using var doc = JsonDocument.Parse(Godot.FileAccess.GetFileAsString(path));
        if (!doc.RootElement.TryGetProperty("factions", out var arr)) return list;
        foreach (var e in arr.EnumerateArray())
        {
            var f = new FactionInfo
            {
                Index = e.GetProperty("index").GetInt32(),
                Id = e.TryGetProperty("id", out var id) ? id.GetString() ?? "" : "",
                Name = e.TryGetProperty("name", out var nm) ? nm.GetString() ?? "" : "",
                Nation = e.TryGetProperty("nation", out var na) ? na.GetString() ?? "" : "",
                Color = Color.FromHtml(e.TryGetProperty("color", out var co) ? co.GetString() ?? "#888888" : "#888888"),
            };
            if (e.TryGetProperty("nation_index", out var ni)) f.NationIndex = ni.GetInt32();
            if (spots.TryGetValue(f.Index, out var sp)) { f.Center = sp.Center; f.Area = sp.Area; }
            list.Add(f);
        }
        return list;
    }

    /// <summary>势力归属纹理（4096×1 R8）。</summary>
    /// <summary>地块 → 地方势力 index（0 = 直属国家）。</summary>
    public byte FactionOfParcel(int pid) =>
        pid > 0 && pid < FactionOwners.Length ? FactionOwners[pid] : (byte)0;

    public Texture2D LoadFactionOwnersTexture()
    {
        var image = Image.CreateFromData(OwnershipSize, 1, false, Image.Format.R8, FactionOwners);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    /// <summary>势力调色板（256×1 RGBA8，索引 = 势力号）。</summary>
    public Texture2D LoadFactionPaletteTexture()
    {
        var image = Image.CreateEmpty(256, 1, false, Image.Format.Rgba8);
        for (var i = 0; i < 256; i++)
        {
            var f = FactionList.FirstOrDefault(x => x.Index == i);
            image.SetPixel(i, 0, f == null ? new Color(0, 0, 0, 0) : f.Color);
        }
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    private static List<ParcelShape> ReadParcelShapes()
    {
        var list = new List<ParcelShape>();
        var path = "res://src/ZhanGuo.Map/assets/map/parcel_rings.json";
        string text;
        try { text = Godot.FileAccess.GetFileAsString("res://assets/map/parcel_rings.json"); }
        catch { return list; }
        if (string.IsNullOrEmpty(text)) return list;
        using var doc = JsonDocument.Parse(text);
        if (!doc.RootElement.TryGetProperty("parcels", out var arr)) return list;
        foreach (var e in arr.EnumerateArray())
        {
            var shape = new ParcelShape { Id = e.GetProperty("id").GetInt32() };
            shape.Ring = ReadRing(e.GetProperty("ring"));
            if (e.TryGetProperty("holes", out var holes))
                foreach (var h in holes.EnumerateArray())
                    shape.Holes.Add(ReadRing(h));
            if (shape.Ring.Length >= 3) list.Add(shape);
        }
        return list;
    }

    private static Vector2[] ReadRing(JsonElement arr)
    {
        var pts = new Vector2[arr.GetArrayLength()];
        var i = 0;
        foreach (var p in arr.EnumerateArray())
            pts[i++] = new Vector2(p[0].GetSingle(), p[1].GetSingle());
        return pts;
    }

    private static List<NationSpot> ReadNationSpots()
    {
        var list = new List<NationSpot>();
        var rows = Csv.Parse(ReadText("res://assets/map/nation_centroids.txt"));
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            if (!int.TryParse(Csv.Get(r, h, "nation_index"), out var idx) || idx <= 0) continue;
            if (!float.TryParse(Csv.Get(r, h, "area"), out var area)) continue;
            if (!float.TryParse(Csv.Get(r, h, "cx"), out var cx)) continue;
            if (!float.TryParse(Csv.Get(r, h, "cy"), out var cy)) continue;
            list.Add(new NationSpot
            {
                Index = idx,
                Id = Csv.Get(r, h, "nation_id"),
                Name = Csv.Get(r, h, "name"),
                Center = new Vector2(cx, cy),
                Area = area,
            });
        }
        return list;
    }

    private (Texture2D? SeaMask, Texture2D? CoastDist)? _seaTexCache;

    /// <summary>海面与海岸线的像素纹理（bake_water_pixels.py）：sea_mask 填色、coast_dist 描边。
    /// 优先读 4096（各 ~16 MB），没有就退回 8192（各 ~63 MB）。
    /// 距离场按"16 texel 封顶"的平方根编码，分辨率变了要按 texel 尺寸解码（见 dist_texel）。</summary>
    public (Texture2D? SeaMask, Texture2D? CoastDist) LoadSeaTextures()
    {
        if (_seaTexCache is { } cached) return cached;
        Texture2D? Load(string stem)
        {
            foreach (var rel in new[] { $"{stem}_4096.png.bin", $"{stem}_8192.png.bin" })
            {
                var path = "res://assets/map/" + rel;
                if (!Godot.FileAccess.FileExists(path)) continue;
                var image = DecodePng(path);
                if (image == null) continue;
                if (image.GetFormat() != Image.Format.R8) image.Convert(Image.Format.R8);
                var tex = ImageTexture.CreateFromImage(image);
                image.Dispose();
                return tex;
            }
            return null;
        }
        var result = (Load("sea_mask"), Load("coast_dist"));
        _seaTexCache = result;
        return result;
    }

    /// <summary>湖名锚点：由 bake_lake_pixels.py 按像素质心算出（矢量环已废弃，不再作真相）。</summary>
    private static List<LakeGeo> ReadLakes()
    {
        var list = new List<LakeGeo>();
        var rows = Csv.Parse(ReadText("res://assets/map/lake_centroids.txt"));
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            var name = Csv.Get(r, h, "name");
            if (string.IsNullOrWhiteSpace(name)) continue;
            list.Add(new LakeGeo
            {
                Id = Csv.Get(r, h, "id"),
                Name = name,
                Center = new Vector2((float)Csv.Num(r, h, "x"), (float)Csv.Num(r, h, "y")),
                Points = System.Array.Empty<Vector2>(),
            });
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
            if (string.IsNullOrWhiteSpace(Csv.Get(r, h, "id"))) continue;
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

    /// <summary>河流折线（bake_river_paths.py）：像素链 → Chaikin 平滑 → RDP 抽稀，画布坐标。</summary>
    private static List<RiverPath> ReadRiverPaths()
    {
        var list = new List<RiverPath>();
        var path = "res://assets/map/river_paths.txt";
        if (!Godot.FileAccess.FileExists(path)) return list;
        using var doc = JsonDocument.Parse(Godot.FileAccess.GetFileAsString(path));
        if (!doc.RootElement.TryGetProperty("paths", out var paths)) return list;
        foreach (var e in paths.EnumerateArray())
        {
            var pts = ReadPoints(e.GetProperty("pts"));
            if (pts.Length < 2) continue;
            var taper = new float[pts.Length];
            var t = e.GetProperty("taper");
            for (var i = 0; i < taper.Length && i < t.GetArrayLength(); i++)
                taper[i] = (float)t[i].GetDouble();
            list.Add(new RiverPath
            {
                Id = Int(e, "id"),
                Name = Str(e, "name"),
                Width = (float)e.GetProperty("width").GetDouble(),
                Points = pts,
                Taper = taper,
            });
        }
        return list;
    }

    /// <summary>河名锚点：由 bake_river_pixels.py 按像素算（贴着河道像素，坐标已换成画布系）。</summary>
    private static List<RiverLabel> ReadRiverLabels()
    {
        var list = new List<RiverLabel>();
        var rows = Csv.Parse(ReadText("res://assets/map/river_labels.txt"));
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            var name = Csv.Get(r, h, "name");
            if (string.IsNullOrWhiteSpace(name)) continue;
            list.Add(new RiverLabel
            {
                Name = name,
                Pos = new Vector2((float)Csv.Num(r, h, "x"), (float)Csv.Num(r, h, "y")),
                Rank = (int)Csv.Num(r, h, "rank"),
                Water = (int)Csv.Num(r, h, "water"),
                Len = (float)Csv.Num(r, h, "len"),
            });
        }
        return list;
    }

    // ---------- 河流蝌蚪尾（沿用旧工程已验证的预计算） ----------

    private static float PolyLength(Vector2[] pts)
    {
        float len = 0;
        for (var i = 1; i < pts.Length; i++) len += pts[i].DistanceTo(pts[i - 1]);
        return len;
    }

    private sealed class TailBuild
    {
        public RiverTail Tail = null!;
        public int SplitIdx;
        public Vector2 Junction;
    }

    private static TailBuild? BuildTail(Vector2[] oriented, float w, float maxLen)
    {
        var cum = new float[oriented.Length];
        for (var i = 1; i < oriented.Length; i++)
            cum[i] = cum[i - 1] + oriented[i].DistanceTo(oriented[i - 1]);
        var tailLen = Mathf.Min(Mathf.Clamp(w * 5.5f, 26f, 90f), maxLen);
        if (tailLen < 6f || cum[^1] < 8f) return null;

        var k = 1;
        while (k < oriented.Length - 1 && cum[k] < tailLen) k++;
        var segLen = cum[k] - cum[k - 1];
        var f = segLen > 1e-6f ? Mathf.Clamp((tailLen - cum[k - 1]) / segLen, 0f, 1f) : 0f;
        var junction = oriented[k - 1].Lerp(oriented[k], f);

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

    private static Vector2[] BuildRibbon(Vector2[] samples, Vector2[] normals, float[] widths)
    {
        var n = samples.Length - 1;
        var ribbon = new List<Vector2>((n + 1) * 2 + 7);
        var rc = widths[0] / 2f;
        var t0 = (samples[1] - samples[0]).Normalized();
        if (t0.LengthSquared() < 1e-9f) t0 = Vector2.Right;
        var back = -t0;
        for (var q = 0; q <= 6; q++)
        {
            var ang = Mathf.Pi * q / 6f;
            ribbon.Add(samples[0] + (normals[0] * Mathf.Cos(ang) + back * Mathf.Sin(ang)) * rc);
        }
        for (var i = 0; i <= n; i++) ribbon.Add(samples[i] - normals[i] * (widths[i] / 2f));
        for (var i = n; i >= 0; i--) ribbon.Add(samples[i] + normals[i] * (widths[i] / 2f));
        return ribbon.ToArray();
    }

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

    private static List<TribeGeo> ReadTribes()
    {
        var rows = Csv.Parse(ReadText("res://data/map/regions.txt"));
        var list = new List<TribeGeo>();
        if (rows.Count == 0) return list;
        var h = Csv.Header(rows[0]);
        foreach (var r in rows.Skip(1))
        {
            if (string.IsNullOrWhiteSpace(Csv.Get(r, h, "id"))) continue;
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

    // ---------- 解析小工具 ----------

    private static Vector2[] ReadPoints(JsonElement arr)
    {
        var pts = new Vector2[arr.GetArrayLength()];
        var i = 0;
        foreach (var p in arr.EnumerateArray())
            pts[i++] = new Vector2((float)p[0].GetDouble(), (float)p[1].GetDouble());
        return pts;
    }

    private static Vector2[] ReadFlatPairs(JsonElement arr, int start = 0)
    {
        var count = (arr.GetArrayLength() - start) / 2;
        if (count <= 0) return System.Array.Empty<Vector2>();
        var pts = new Vector2[count];
        for (var i = 0; i < count; i++)
            pts[i] = new Vector2((float)arr[start + i * 2].GetDouble(),
                (float)arr[start + i * 2 + 1].GetDouble());
        return pts;
    }

    private static string ReadText(string path)
    {
        if (!Godot.FileAccess.FileExists(path))
            throw new FileNotFoundException($"缺少地图文件：{path}（先跑 tools/pipeline/bake_parcel_id.py 与 bake_parcel_dist.py）");
        return Godot.FileAccess.GetFileAsString(path);
    }

    private static byte[] ReadBytes(string path)
    {
        if (!Godot.FileAccess.FileExists(path))
            throw new FileNotFoundException($"缺少地图文件：{path}");
        return Godot.FileAccess.GetFileAsBytes(path);
    }

    private static Image DecodePng(string path)
    {
        var image = new Image();
        var err = image.LoadPngFromBuffer(ReadBytes(path));
        if (err != Error.Ok)
            throw new InvalidDataException($"PNG 解码失败：{path}（{err}）");
        return image;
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
