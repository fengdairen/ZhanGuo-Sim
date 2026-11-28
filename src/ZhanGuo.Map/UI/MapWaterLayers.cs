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

/// <summary>海面及描线只构建一次；缩放由描线材质折算屏幕线宽。</summary>
public partial class MapSeaLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom { get; private set; } = 1;

    private static readonly Color Sea = Color.FromHtml("#b8c6cc");
    private static readonly Color SeaEdge = Color.FromHtml("#8ca0aa");
    private readonly MapGeometryCache _geometry = new();
    private bool _built;

    public override void _Ready() => Build();

    public void SetZoom(float zoom)
    {
        Zoom = Mathf.Max(zoom, MapGeometryCache.MinimumZoom);
        _geometry.SetZoom(Zoom);
        Build();
    }

    private void Build()
    {
        if (_built || Data == null) return;
        foreach (var ring in Data.Sea)
        {
            if (ring.Length < 3) continue;
            _geometry.AddPolygon(this, ring, Sea);
            _geometry.AddStroke(this, ring, SeaEdge, 0, 1.2f, closed: true);
        }
        _built = true;
    }

    public override void _Notification(int what)
    {
        if (what == NotificationPredelete) _geometry.Dispose();
    }
}

/// <summary>地块界、湖泊、河流、海岸保持式网格；逐河描边→填色的顺序不变。
/// 缩放只更新共享材质，蝌蚪尾只在 w*z=2 的阈值处切换预建网格。</summary>
public partial class MapVectorLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom { get; private set; } = 1;
    public bool ShowBlocks;
    public bool ShowRivers = true;
    public bool ShowLakes = true;
    public bool ShowCoasts = true;

    private static readonly Color BlockColor = Color.FromHtml("#8a7a62");
    private static readonly Color LakeFill = Color.FromHtml("#8ec3d8");
    private static readonly Color LakeEdge = Color.FromHtml("#3e7ca6");
    private static readonly Color RiverFill = Color.FromHtml("#3e7ca6");
    private static readonly Color RiverCase = new(0.478f, 0.353f, 0.227f, 0.55f);  // rgba(122,90,58,.55)
    private static readonly Color CoastColor = Color.FromHtml("#40606f");
    private readonly MapGeometryCache _geometry = new();
    private readonly List<(float Width, Node2D Full, Node2D Tapered)> _tailLods = new();
    private Node2D _blocks = null!;
    private Node2D _lakes = null!;
    private Node2D _rivers = null!;
    private Node2D _coasts = null!;
    private bool _built;

    public override void _Ready() => Build();

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MapGeometryCache.MinimumZoom);
        var previous = Zoom;
        Zoom = zoom;
        _geometry.SetZoom(zoom);
        Build();
        if (previous == zoom) return;
        foreach (var lod in _tailLods)
        {
            var tapered = lod.Width * zoom >= 2.0f;
            if (tapered == (lod.Width * previous >= 2.0f)) continue;
            lod.Full.Visible = !tapered;
            lod.Tapered.Visible = tapered;
        }
    }

    /// <summary>国界插在河流之后、海岸之前：河道不再压掉国界线，
    /// 沿河国界会以"两岸各一条线、中间夹河道"的形式完整显示。</summary>
    public void AddBorderLayer(Node2D border)
    {
        Build();
        AddChild(border);
        border.ZIndex = 0;
        if (_rivers != null) MoveChild(border, _rivers.GetIndex() + 1);
    }

    public void RefreshVisibility()
    {
        Build();
        if (!_built) return;
        _blocks.Visible = ShowBlocks;
        _lakes.Visible = ShowLakes;
        _rivers.Visible = ShowRivers;
        _coasts.Visible = ShowCoasts;
    }

    private void Build()
    {
        if (_built || Data == null) return;
        _blocks = new Node2D { Name = "Blocks", Visible = ShowBlocks };
        _lakes = new Node2D { Name = "Lakes", Visible = ShowLakes };
        _rivers = new Node2D { Name = "Rivers", Visible = ShowRivers };
        _coasts = new Node2D { Name = "Coasts", Visible = ShowCoasts };
        AddChild(_blocks);
        AddChild(_lakes);
        AddChild(_rivers);
        AddChild(_coasts);

        foreach (var line in Data.BlockBorders)
            _geometry.AddStroke(_blocks, line.Points, new Color(BlockColor, 0.45f), 0, 0.9f);

        foreach (var lake in Data.Lakes)
        {
            _geometry.AddPolygon(_lakes, lake.Points, LakeFill);
            _geometry.AddStroke(_lakes, lake.Points, LakeEdge, 2.2f, 0.9f, closed: true);
        }

        foreach (var river in Data.Rivers)
        {
            var full = new Node2D();
            _rivers.AddChild(full);
            _geometry.AddStroke(full, river.Points, RiverCase, river.Width + 1.5f, 1.0f);
            _geometry.AddStroke(full, river.Points, RiverFill, river.Width, 0.8f);
            if (river.Tails == null) continue;

            var tapered = new Node2D();
            _rivers.AddChild(tapered);
            _geometry.AddStroke(tapered, river.BodyPoints, RiverCase, river.Width + 1.5f, 1.0f);
            foreach (var tail in river.Tails)
                _geometry.AddPolygon(tapered, tail.CaseRibbon, RiverCase);
            _geometry.AddStroke(tapered, river.BodyPoints, RiverFill, river.Width, 0.8f);
            foreach (var tail in river.Tails)
                _geometry.AddPolygon(tapered, tail.FillRibbon, RiverFill);

            var showTail = river.Width * Zoom >= 2.0f;
            full.Visible = !showTail;
            tapered.Visible = showTail;
            _tailLods.Add((river.Width, full, tapered));
        }

        foreach (var coast in Data.Coasts)
            _geometry.AddStroke(_coasts, coast.Points, CoastColor, 5.5f, 1.0f, coast.Closed);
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
