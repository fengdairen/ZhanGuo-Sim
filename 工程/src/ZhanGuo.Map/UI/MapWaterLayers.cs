using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

public partial class MapFlashLayer : Node2D
{
    public float Zoom = 1;
    private Vector2? _point;
    private ulong _t0;

    public void Fire(Vector2 world)
    {
        _point = world;
        _t0 = Time.GetTicksMsec();
        SetProcess(true);
        QueueRedraw();
    }

    public override void _Process(double delta)
    {
        if (_point == null)
        {
            SetProcess(false);
            return;
        }
        if (Time.GetTicksMsec() - _t0 > 1000) _point = null;
        QueueRedraw();
    }

    public override void _Draw()
    {
        if (_point == null) return;
        var t = (Time.GetTicksMsec() - _t0) / 1000f;
        if (t >= 1f) return;
        var z = Mathf.Max(Zoom, 0.0001f);
        DrawArc(_point.Value, (10f + 30f * t) / z, 0, Mathf.Tau, 48,
            new Color(0.545f, 0.18f, 0.12f, 0.8f * (1f - t)), 2f / z, true);
    }
}

/// <summary>部族点：屏幕恒定半径的半透明圆点，名字在标签层。</summary>
public partial class MapTribeLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom = 1;

    private static readonly Color TribeDot = new(0.47f, 0.26f, 0.17f, 0.75f);  // #a2543a 调暗

    public MapTribeLayer(MapData data) => Data = data;

    public override void _Draw()
    {
        var z = Mathf.Max(Zoom, 0.0001f);
        foreach (var tribe in Data.Tribes)
            DrawCircle(tribe.Pos, 3.0f / z, TribeDot);
    }
}

/// <summary>海面：由 sea_mask_8192（像素掩码）填色，岸线用 coast_dist_8192 描一道细边。
/// 2026-12-04 起不再使用矢量 sea_from_coast。</summary>
public partial class MapSeaLayer : Node2D
{
    public MapData Data = null!;
    private Sprite2D? _sprite;
    private ShaderMaterial? _mat;

    private static readonly Color Sea = Color.FromHtml("#b8c6cc");
    private static readonly Color SeaEdge = Color.FromHtml("#8ca0aa");

    private const string Shader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D sea_mask : filter_linear, repeat_disable;
        uniform sampler2D coast_dist : filter_linear, repeat_disable;
        uniform float texel_world = 1.111;    // 地块号 texel（用于 AA 宽度）
        uniform float dist_texel = 1.111;     // coast_dist 的 texel（4096 图就是 2.22）
        uniform float zoom = 1.0;
        uniform vec3 sea_color = vec3(0.722, 0.776, 0.800);   // #b8c6cc
        uniform vec3 edge_color = vec3(0.549, 0.627, 0.667);  // #8ca0aa

        void fragment() {
            float m = texture(sea_mask, UV).r;
            if (m < 0.02) discard;
            float e = texture(coast_dist, UV).r;
            float d = e * e * 16.0 * dist_texel;              // 世界 px，到海岸线
            float aa = max(0.65 / zoom, texel_world * 0.7);
            // 用距离场定海陆边：比 "掩码 smoothstep" 更直，4096 的岸也不会抖
            float sd = (m > 0.5) ? d : -d;                     // 正 = 海
            float body = smoothstep(-aa, aa, sd);
            // 近岸浅水带（P 社那种由浅到深）；0.1× 只有 1 px，推近才看得出来
            float shallow = 1.0 - smoothstep(0.0, 18.0, d);
            vec3 col = mix(sea_color, edge_color, shallow * 0.45);
            COLOR = vec4(col, body);
        }
        """;

    public override void _Ready()
    {
        var (mask, dist) = Data.LoadSeaTextures();
        if (mask == null || dist == null)
        {
            GD.PushWarning("缺 sea_mask_8192 / coast_dist_8192：先跑 tools/pipeline/bake_water_pixels.py");
            return;
        }
        _mat = new ShaderMaterial { Shader = new Shader { Code = Shader } };
        _mat.SetShaderParameter("sea_mask", mask);
        _mat.SetShaderParameter("coast_dist", dist);
        _mat.SetShaderParameter("texel_world", Data.Meta.TexelWorld);
        _mat.SetShaderParameter("dist_texel", Data.Meta.Canvas.X / dist.GetWidth());
        _mat.SetShaderParameter("zoom", 1.0f);
        _sprite = new Sprite2D
        {
            Texture = WhitePixel(),
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Linear,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _mat,
            Scale = Data.Meta.Canvas,
        };
        AddChild(_sprite);
    }

    public void SetZoom(float z) => _mat?.SetShaderParameter("zoom", Mathf.Max(z, 0.05f));

    internal static Texture2D WhitePixel()
    {
        var img = Image.CreateEmpty(1, 1, false, Image.Format.Rgba8);
        img.SetPixel(0, 0, new Color(1, 1, 1, 1));
        return ImageTexture.CreateFromImage(img);
    }
}

/// <summary>海岸线：只从 coast_dist_8192 描一条屏幕恒定宽度的线（取代矢量 coast_drawn）。</summary>
public partial class MapCoastLayer : Node2D
{
    public MapData Data = null!;
    private ShaderMaterial? _mat;

    private static readonly Color CoastColor = Color.FromHtml("#40606f");

    private const string Shader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D coast_dist : filter_linear, repeat_disable;
        uniform float texel_world = 1.111;
        uniform float dist_texel = 1.111;
        uniform float zoom = 1.0;
        uniform vec3 color = vec3(0.251, 0.376, 0.435);   // #40606f
        uniform float width_px = 5.5;

        void fragment() {
            float e = texture(coast_dist, UV).r;
            float d = e * e * 16.0 * dist_texel;
            float halfw = max(width_px * 0.5, 0.55 / zoom);
            float aa = max(0.7 / zoom, texel_world * 0.7);
            float a = 1.0 - smoothstep(halfw - aa, halfw + aa, d);
            if (a <= 0.004) discard;
            COLOR = vec4(color, a * 0.92);
        }
        """;

    public override void _Ready()
    {
        var (_, dist) = Data.LoadSeaTextures();
        if (dist == null) return;
        _mat = new ShaderMaterial { Shader = new Shader { Code = Shader } };
        _mat.SetShaderParameter("coast_dist", dist);
        _mat.SetShaderParameter("texel_world", Data.Meta.TexelWorld);
        _mat.SetShaderParameter("dist_texel", Data.Meta.Canvas.X / dist.GetWidth());
        _mat.SetShaderParameter("zoom", 1.0f);
        AddChild(new Sprite2D
        {
            Texture = MapSeaLayer.WhitePixel(),
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Linear,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _mat,
            Scale = Data.Meta.Canvas,
        });
    }

    public void SetZoom(float z) => _mat?.SetShaderParameter("zoom", Mathf.Max(z, 0.05f));
}

/// <summary>地块界、湖泊、河流、海岸保持式网格；逐河描边→填色的顺序不变。
/// 缩放只更新共享材质，蝌蚪尾只在 w*z=2 的阈值处切换预建网格。</summary>
/// <summary>河流：把像素链抽出来的平滑折线画成带状网格（P 社做法：1px 骨架 → 带状 section）。
/// 顶点沿法向偏移，色带宽度逐点可变（源头收细），fwidth 做屏幕空间抗锯齿，端点天然是平头。</summary>
public partial class MapRiverLayer : Node2D
{
    public MapData Data = null!;

    private static readonly Color RiverColor = Color.FromHtml("#3e7ca6");
    private static readonly Color RiverRim = Color.FromHtml("#2a5573");   // 河沿：主体色的 ~70%
    private const float Fringe = 2.0f;          // 世界 px，留给抗锯齿的余量

    private const string Shader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform vec4 river_color : source_color;
        uniform vec4 rim_color : source_color;   // 河沿：比主体深一点
        uniform float rim_strength = 0.8;

        varying vec2 band;   // x = 离中线的世界距离, y = 该点的半宽（世界 px）

        void vertex() { band = UV; }

        void fragment() {
            float off = abs(band.x);
            float halfw = band.y;
            float px_world = max(fwidth(band.x), 0.0008);      // 1 屏幕像素 = 多少世界 px
            float a = clamp((halfw - off) / px_world + 0.5, 0.0, 1.0);
            if (a <= 0.004) discard;

            // 河沿：在**同一个片元**里从主体色渐变到深色，所以永远不会和色带脱节。
            // 宽度 = 1 屏幕像素，且不超过半宽的 50%（细河不至于整条变深）。
            float halfw_px = max(halfw / px_world, 0.5);
            float rim_px = min(1.0, halfw_px * 0.5);
            float rim_t = clamp(rim_px / halfw_px, 0.0, 0.9);
            float t = off / max(halfw, 1e-4);                   // 0 = 中线, 1 = 外沿
            float rim = smoothstep(1.0 - rim_t, 1.0, t) * rim_strength;

            vec3 col = mix(river_color.rgb, rim_color.rgb, rim);
            COLOR = vec4(col, river_color.a * a);
        }
        """;

    public override void _Ready() => Build();

    private void Build()
    {
        if (Data == null) return;
        var mesh = new ArrayMesh();
        var verts = new List<Vector3>();
        var uvs = new List<Vector2>();
        var idx = new List<int>();

        void EmitStrip(RiverPath path, int from, int to)
        {
            var pts = path.Points;
            if (to - from < 1) return;
            var baseIdx = verts.Count;
            for (var i = from; i <= to; i++)
            {
                var dirPrev = i > from
                    ? (pts[i] - pts[i - 1]).Normalized()
                    : (pts[i + 1] - pts[i]).Normalized();
                var dirNext = i < to
                    ? (pts[i + 1] - pts[i]).Normalized()
                    : dirPrev;
                var nPrev = new Vector2(-dirPrev.Y, dirPrev.X);
                var nNext = new Vector2(-dirNext.Y, dirNext.X);
                var miter = nPrev + nNext;
                var len = miter.Length();
                if (len < 1e-4f) miter = nPrev;
                else miter /= len;
                // 斜接：法向取相邻两段平均，长度 1/cos(θ/2)，限制在 3 倍以内避免尖角爆开
                var scale = Mathf.Min(3.0f, 1f / Mathf.Max(0.34f, miter.Dot(nPrev)));
                var taper = i < path.Taper.Length ? path.Taper[i] : 1f;
                var halfw = path.Width * 0.5f * Mathf.Max(taper, 0f);
                var ext = halfw + Fringe;
                // 位置按斜接放大（scale），但 UV 里存**真实法向距离** ext：
                // 存放大后的值会让 shader 在拐角把带子裁出缺口（外沿一圈小毛刺）。
                var off = ext * scale;
                var p = pts[i];
                verts.Add(new Vector3(p.X + miter.X * off, p.Y + miter.Y * off, 0));
                uvs.Add(new Vector2(ext, halfw));
                verts.Add(new Vector3(p.X - miter.X * off, p.Y - miter.Y * off, 0));
                uvs.Add(new Vector2(-ext, halfw));
            }
            for (var k = baseIdx; k < verts.Count - 2; k += 2)
            {
                idx.Add(k); idx.Add(k + 2); idx.Add(k + 1);
                idx.Add(k + 1); idx.Add(k + 2); idx.Add(k + 3);
            }
        }

        foreach (var path in Data.RiverPaths)
        {
            var pts = path.Points;
            if (pts.Length < 2) continue;
            // 只在极尖的拐角（>135°）把折线切开：切得越碎，重叠的条带越多，
            // 河沿就会在接缝处冒出小米粒。
            var start = 0;
            var cosLimit = Mathf.Cos(Mathf.DegToRad(135));
            for (var i = 1; i < pts.Length - 1; i++)
            {
                var d0 = (pts[i] - pts[i - 1]).Normalized();
                var d1 = (pts[i + 1] - pts[i]).Normalized();
                if (d0.Dot(d1) >= cosLimit) continue;
                EmitStrip(path, start, i);
                start = i;
            }
            EmitStrip(path, start, pts.Length - 1);
        }
        if (verts.Count == 0) return;

        using var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = verts.ToArray();
        arrays[(int)Mesh.ArrayType.TexUV] = uvs.ToArray();
        arrays[(int)Mesh.ArrayType.Index] = idx.ToArray();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);

        var mat = new ShaderMaterial { Shader = new Shader { Code = Shader } };
        mat.SetShaderParameter("river_color", RiverColor);
        mat.SetShaderParameter("rim_color", RiverRim);
        AddChild(new MeshInstance2D { Mesh = mesh, Material = mat });
    }
}

/// <summary>只剩"地块界"与国界精灵的宿主。河/湖/海岸/海洋全部改由像素 shader 画
/// （2026-12-04 去矢量：rivers_w / coast_drawn / lakes_drawn / sea_from_coast 停用）。</summary>
public partial class MapVectorLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom { get; private set; } = 1;
    public bool ShowBlocks;

    private static readonly Color BlockColor = Color.FromHtml("#8a7a62");
    private readonly MapGeometryCache _geometry = new();
    private Node2D _blocks = null!;
    private bool _built;

    public override void _Ready() => Build();

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MapGeometryCache.MinimumZoom);
        Zoom = zoom;
        _geometry.SetZoom(zoom);
        Build();
    }

    public void AddBorderLayer(Node2D border)
    {
        Build();
        AddChild(border);
        border.ZIndex = 0;
    }

    public void RefreshVisibility()
    {
        Build();
        if (!_built) return;
        _blocks.Visible = ShowBlocks;
    }

    private void Build()
    {
        if (_built || Data == null) return;
        _blocks = new Node2D { Name = "Blocks", Visible = ShowBlocks };
        AddChild(_blocks);

        foreach (var line in Data.BlockBorders)
            _geometry.AddStroke(_blocks, line.Points, new Color(BlockColor, 0.45f), 0, 0.9f);
        _built = true;
    }

    public override void _Notification(int what)
    {
        if (what == NotificationPredelete) _geometry.Dispose();
    }
}

/// <summary>只在建图时三角化；描线中心线和限长接头静态驻留，线宽与抗锯齿由 GPU 计算。</summary>
internal sealed class MapGeometryCache : IDisposable
{
    public const float MinimumZoom = 0.0001f;
    private const float MiterLimit = 4.0f;
    private const float Fringe = 1.0f;
    private const string StrokeShader = """
        shader_type canvas_item;
        render_mode unshaded;
        uniform float zoom = 1.0;
        uniform float world_width = 1.0;
        uniform float min_screen = 1.0;
        uniform vec4 stroke_color : source_color;
        varying float stroke_side;

        void vertex() {
            float half_world = 0.5 * max(world_width, min_screen / zoom);
            VERTEX += UV * (half_world + 1.0 / zoom - 1.0);
            stroke_side = COLOR.r * 2.0 - 1.0;
        }

        void fragment() {
            float half_screen = 0.5 * max(world_width * zoom, min_screen);
            float distance_to_center = abs(stroke_side) * (half_screen + 1.0);
            float aa = max(fwidth(stroke_side) * (half_screen + 1.0), 0.0001);
            float coverage = clamp((half_screen - distance_to_center) / aa + 0.5, 0.0, 1.0);
            COLOR = vec4(stroke_color.rgb, stroke_color.a * coverage);
        }
        """;

    private static readonly StringName ZoomParameter = "zoom";
    private readonly Dictionary<Vector2[], ArrayMesh?> _polygons = new();
    private readonly Dictionary<(Vector2[] Points, bool Closed), ArrayMesh?> _strokes = new();
    private readonly Dictionary<(float Width, float MinimumScreen, Color Color), ShaderMaterial> _materials = new();
    private Shader? _strokeShader;
    private float _zoom = 1;

    public void SetZoom(float zoom)
    {
        if (_zoom == zoom) return;
        _zoom = zoom;
        foreach (var material in _materials.Values)
            material.SetShaderParameter(ZoomParameter, zoom);
    }

    public void AddPolygon(Node2D parent, Vector2[] points, Color color)
    {
        if (points.Length < 3) return;
        if (!_polygons.TryGetValue(points, out var mesh))
        {
            var indices = Geometry2D.TriangulatePolygon(points);
            if (indices.Length > 0)
            {
                var vertices = new Vector3[points.Length];
                for (var i = 0; i < points.Length; i++)
                    vertices[i] = new Vector3(points[i].X, points[i].Y, 0);
                using var arrays = new Godot.Collections.Array();
                arrays.Resize((int)Mesh.ArrayType.Max);
                arrays[(int)Mesh.ArrayType.Vertex] = vertices;
                arrays[(int)Mesh.ArrayType.Index] = indices;
                mesh = new ArrayMesh();
                mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
            }
            else
            {
                GD.PushWarning($"水系多边形三角化失败：{points.Length} 个顶点。");
            }
            _polygons.Add(points, mesh);
        }
        if (mesh != null)
            parent.AddChild(new MeshInstance2D { Mesh = mesh, Modulate = color });
    }

    public void AddStroke(Node2D parent, Vector2[] points, Color color, float worldWidth,
        float minimumScreen, bool closed = false)
    {
        if (points.Length < 2) return;
        var key = (points, closed);
        if (!_strokes.TryGetValue(key, out var mesh))
        {
            mesh = BuildStroke(points, closed);
            _strokes.Add(key, mesh);
        }
        if (mesh == null) return;

        var style = (worldWidth, minimumScreen, color);
        if (!_materials.TryGetValue(style, out var material))
        {
            _strokeShader ??= new Shader { Code = StrokeShader };
            material = new ShaderMaterial { Shader = _strokeShader };
            material.SetShaderParameter(ZoomParameter, _zoom);
            material.SetShaderParameter("world_width", worldWidth);
            material.SetShaderParameter("min_screen", minimumScreen);
            material.SetShaderParameter("stroke_color", color);
            _materials.Add(style, material);
        }
        // CPU 不知道着色器位移；包围盒覆盖最小合法缩放，case/fill 共用网格时取并集。
        var padding = MiterLimit * (0.5f * Mathf.Max(worldWidth, minimumScreen / MinimumZoom)
                                    + Fringe / MinimumZoom);
        mesh.CustomAabb = mesh.CustomAabb.Merge(mesh.GetAabb().Grow(padding));
        parent.AddChild(new MeshInstance2D { Mesh = mesh, Material = material });
    }

    private static ArrayMesh? BuildStroke(Vector2[] points, bool closed)
    {
        // 仅去掉零长度边；所有有效采样点原样保留，不简化长河。
        var path = new List<Vector2>(points.Length);
        foreach (var point in points)
            if (path.Count == 0 || path[^1] != point) path.Add(point);
        if (closed && path.Count > 1 && path[0] == path[^1]) path.RemoveAt(path.Count - 1);
        if (path.Count < 2) return null;

        var vertices = new List<Vector3>(path.Count * 2);
        var offsets = new List<Vector2>(path.Count * 2);
        var sides = new List<Color>(path.Count * 2);
        var indices = new List<int>(path.Count * 6);
        var incoming = new (int Left, int Right)[path.Count];
        var outgoing = new (int Left, int Right)[path.Count];

        int AddVertex(Vector2 center, Vector2 offset, bool left)
        {
            var index = vertices.Count;
            vertices.Add(new Vector3(center.X + offset.X, center.Y + offset.Y, 0));
            offsets.Add(offset);
            // 网格顶点色可能按 UNORM 打包，不能直接存 -1；shader 将 0/1 还原为 ±1。
            sides.Add(new Color(left ? 1 : 0, 0, 0, 1));
            return index;
        }

        void AddTriangle(int a, int b, int c)
        {
            indices.Add(a);
            indices.Add(b);
            indices.Add(c);
        }

        for (var i = 0; i < path.Count; i++)
        {
            var point = path[i];
            var before = i > 0 ? point - path[i - 1]
                : closed ? point - path[^1] : path[1] - point;
            var after = i + 1 < path.Count ? path[i + 1] - point
                : closed ? path[0] - point : point - path[i - 1];
            before = before.Normalized();
            after = after.Normalized();
            var n0 = new Vector2(-before.Y, before.X);
            var n1 = new Vector2(-after.Y, after.X);
            var denominator = 1.0f + n0.Dot(n1);
            if (denominator <= 0.000001f)
            {
                // 原路折返：两段各自平头结束，不能归一化零向量或生成无限尖刺。
                incoming[i] = (AddVertex(point, n0, true), AddVertex(point, -n0, false));
                outgoing[i] = (AddVertex(point, n1, true), AddVertex(point, -n1, false));
                continue;
            }

            var miter = (n0 + n1) / denominator;
            var length = miter.Length();
            if (length <= MiterLimit)
            {
                var pair = (AddVertex(point, miter, true), AddVertex(point, -miter, false));
                incoming[i] = outgoing[i] = pair;
                continue;
            }

            // 尖角外侧改斜接，内侧限长；相邻段与补角共享顶点，半透明描边不会叠缝。
            miter *= MiterLimit / length;
            if (before.Cross(after) > 0)
            {
                var inner = AddVertex(point, miter, true);
                var outerBefore = AddVertex(point, -n0, false);
                var outerAfter = AddVertex(point, -n1, false);
                incoming[i] = (inner, outerBefore);
                outgoing[i] = (inner, outerAfter);
                AddTriangle(inner, outerBefore, outerAfter);
            }
            else
            {
                var inner = AddVertex(point, -miter, false);
                var outerBefore = AddVertex(point, n0, true);
                var outerAfter = AddVertex(point, n1, true);
                incoming[i] = (outerBefore, inner);
                outgoing[i] = (outerAfter, inner);
                AddTriangle(outerBefore, inner, outerAfter);
            }
        }

        var segmentCount = closed ? path.Count : path.Count - 1;
        for (var i = 0; i < segmentCount; i++)
        {
            var a = outgoing[i];
            var b = incoming[(i + 1) % path.Count];
            AddTriangle(a.Left, a.Right, b.Right);
            AddTriangle(a.Left, b.Right, b.Left);
        }

        using var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = vertices.ToArray();
        arrays[(int)Mesh.ArrayType.TexUV] = offsets.ToArray();
        arrays[(int)Mesh.ArrayType.Color] = sides.ToArray();
        arrays[(int)Mesh.ArrayType.Index] = indices.ToArray();
        var mesh = new ArrayMesh();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
        mesh.CustomAabb = mesh.GetAabb();
        return mesh;
    }

    public void Dispose()
    {
        foreach (var mesh in _polygons.Values) mesh?.Dispose();
        foreach (var mesh in _strokes.Values) mesh?.Dispose();
        foreach (var material in _materials.Values) material.Dispose();
        _polygons.Clear();
        _strokes.Clear();
        _materials.Clear();
        _strokeShader?.Dispose();
        _strokeShader = null;
    }
}
