using Godot;
using ZhanGuo.Game.Runtime;

namespace ZhanGuo.Game.UI;

/// <summary>
/// 国界三角网格：屏幕恒定宽度、圆角连接、1 个 draw call，只在首次使用/选中变化时构建。
/// 每条折线按其国号对配色（墨混国色，对齐舆图.html 的 shade(color, 0.45)），
/// 选中国家时相关边界加粗加深。顶点色直接写入网格，仍是单网格单 draw call。
/// </summary>
public partial class MapBorderMesh : MeshInstance2D
{
    public List<GeoLine> Lines = new();
    public MapData Data = null!;
    public float ScreenWidth = 2.8f;
    public int HighlightNation = -1;

    /// <summary>墨色锚点：网页 shade() 混入的目标色 (58,40,28)。</summary>
    private static readonly Color Ink = new(58f / 255f, 40f / 255f, 28f / 255f);

    private const float MinimumZoom = 0.0001f;
    private const string BorderShader = """
        shader_type canvas_item;
        uniform float zoom = 1.0;

        void vertex() {
            VERTEX += UV * (1.0 / zoom - 1.0);
        }
        """;

    private static readonly StringName ZoomParameter = "zoom";
    private readonly ShaderMaterial _material = new() { Shader = new Shader { Code = BorderShader } };
    private float _zoom = 1;
    private bool _built;

    public MapBorderMesh()
    {
        Material = _material;
        using var image = Image.CreateEmpty(1, 1, false, Image.Format.Rgba8);
        image.SetPixel(0, 0, Colors.White);
        Texture = ImageTexture.CreateFromImage(image);
    }

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MinimumZoom);
        if (_zoom != zoom)
        {
            _zoom = zoom;
            _material.SetShaderParameter(ZoomParameter, _zoom);
        }
        if (!_built) Build();
    }

    public void SetHighlight(int nationIndex)
    {
        if (HighlightNation == nationIndex) return;
        HighlightNation = nationIndex;
        Build();
    }

    /// <summary>国界色：国色混墨。k=0.45 常态；选中相关边界 k=0.55 并加粗（对齐网页 9.2/6.0 px）。</summary>
    private static Color Shade(Color c, float k)
        => new(c.R * (1 - k) + Ink.R * k, c.G * (1 - k) + Ink.G * k, c.B * (1 - k) + Ink.B * k);

    private (Color Color, bool Highlight) LineStyle(GeoLine line)
    {
        // 两侧任一国被选中都必须加粗：只看单侧会让"韩楚边界"从楚国看时不加粗。
        var highlight = HighlightNation > 0
                        && (line.NatA == HighlightNation || line.NatB == HighlightNation);
        // 高亮时用观察方自己的国色，换到任何一侧看这条边界都是同一粗细同一颜色。
        var nation = highlight
            ? HighlightNation
            : line.NatA > 0 && line.NatB > 0 ? Mathf.Min(line.NatA, line.NatB)
            : Mathf.Max(line.NatA, line.NatB);
        var baseColor = nation >= 1 && nation < Data.Palette.Length && Data.Palette[nation].A > 0
            ? Data.Palette[nation]
            : Color.FromHtml("#3b2c1e");
        return (Shade(baseColor, highlight ? 0.55f : 0.45f), highlight);
    }

    private void Build()
    {
        using var st = new SurfaceTool();
        st.Begin(Mesh.PrimitiveType.Triangles);

        foreach (var line in Lines)
        {
            var pts = line.Points;
            if (pts.Length < 2) continue;
            var (color, highlight) = LineStyle(line);
            var half = (highlight ? ScreenWidth * 1.55f : ScreenWidth) * 0.5f;
            st.SetColor(color);
            for (var i = 0; i + 1 < pts.Length; i++)
                AddSegment(st, pts[i], pts[i + 1], half);
            for (var i = 0; i < pts.Length; i++)
            {
                var endpoint = i == 0 || i == pts.Length - 1;
                var turn = 0.0f;
                if (!endpoint)
                {
                    var a = (pts[i] - pts[i - 1]).Normalized();
                    var b = (pts[i + 1] - pts[i]).Normalized();
                    turn = Mathf.Acos(Mathf.Clamp(a.Dot(b), -1f, 1f));
                }
                if (endpoint || turn > 0.35f) AddDisc(st, pts[i], half);
            }
        }

        var mesh = st.Commit();
        // CPU 看不到 shader 位移，裁剪范围覆盖全图及最小缩放下的最大线宽。
        var mapBounds = new Aabb(Vector3.Zero, new Vector3(Data.Meta.Canvas.X, Data.Meta.Canvas.Y, 0));
        mesh.CustomAabb = mesh.GetAabb().Merge(mapBounds).Grow(ScreenWidth * 1.55f * 0.5f / MinimumZoom);
        var previousMesh = Mesh;
        Mesh = mesh;
        previousMesh?.Dispose();
        Modulate = Colors.White;
        _built = true;
    }

    private static void AddVertex(SurfaceTool st, Vector2 center, Vector2 offset)
    {
        // 保留 zoom=1 的真实几何包围盒，UV 另存屏幕偏移供 shader 缩放。
        st.SetUV(offset);
        st.AddVertex(new Vector3(center.X + offset.X, center.Y + offset.Y, 0));
    }

    private static void AddSegment(SurfaceTool st, Vector2 a, Vector2 b, float half)
    {
        var dx = b.X - a.X;
        var dy = b.Y - a.Y;
        var len = Mathf.Sqrt(dx * dx + dy * dy);
        if (len < 1e-5f) return;
        var offset = new Vector2(-dy / len * half, dx / len * half);
        AddVertex(st, a, -offset); AddVertex(st, b, -offset); AddVertex(st, b, offset);
        AddVertex(st, a, -offset); AddVertex(st, b, offset); AddVertex(st, a, offset);
    }

    private static void AddDisc(SurfaceTool st, Vector2 c, float r, int segments = 8)
    {
        for (var i = 0; i < segments; i++)
        {
            var a0 = Mathf.Tau * i / segments;
            var a1 = Mathf.Tau * (i + 1) / segments;
            var p0 = new Vector2(Mathf.Cos(a0) * r, Mathf.Sin(a0) * r);
            var p1 = new Vector2(Mathf.Cos(a1) * r, Mathf.Sin(a1) * r);
            AddVertex(st, c, Vector2.Zero); AddVertex(st, c, p0); AddVertex(st, c, p1);
        }
    }
}
