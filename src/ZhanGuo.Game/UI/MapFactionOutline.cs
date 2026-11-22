using Godot;
using ZhanGuo.Game.Runtime;

namespace ZhanGuo.Game.UI;

/// <summary>
/// 选中势力的虚线轮廓：轮廓来自烘焙时由面图提取的 faction_borders.txt，
/// 只在选中变化时重建一次；线宽由顶点着色器按缩放折算，缩放不重建。
/// 虚线按世界弧长切段，几何本身即虚线，不依赖屏幕空间花纹（避免转角处碎成点）。
/// </summary>
public partial class MapFactionOutline : MeshInstance2D
{
    public MapData Data = null!;

    /// <summary>屏幕恒定线宽（px）与虚线节奏（世界 px，随缩放一起放大）。</summary>
    public float ScreenWidth = 2.4f;
    private const float DashLen = 30f;
    private const float GapLen = 18f;
    private const float MinimumZoom = 0.0001f;

    private static readonly Color Ink = Color.FromHtml("#6f1c12");
    private static readonly StringName ZoomParameter = "zoom";

    private const string OutlineShader = """
        shader_type canvas_item;
        render_mode unshaded;
        uniform float zoom = 1.0;

        void vertex() {
            VERTEX += UV * (1.0 / zoom - 1.0);
        }
        """;

    private readonly ShaderMaterial _material = new() { Shader = new Shader { Code = OutlineShader } };
    private int _faction = -1;
    private float _zoom = 1;

    public MapFactionOutline()
    {
        Material = _material;
        Visible = false;
        using var image = Image.CreateEmpty(1, 1, false, Image.Format.Rgba8);
        image.SetPixel(0, 0, Colors.White);
        Texture = ImageTexture.CreateFromImage(image);
    }

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MinimumZoom);
        if (Mathf.IsEqualApprox(_zoom, zoom)) return;
        _zoom = zoom;
        _material.SetShaderParameter(ZoomParameter, _zoom);
    }

    /// <summary>0 = 取消选中。</summary>
    public void Select(int faction)
    {
        if (_faction == faction) return;
        _faction = faction;
        if (faction <= 0)
        {
            Visible = false;
            Mesh = null;
            return;
        }
        Build(faction);
        Visible = true;
    }

    private void Build(int faction)
    {
        using var st = new SurfaceTool();
        st.Begin(Mesh.PrimitiveType.Triangles);
        st.SetColor(Ink);

        var half = ScreenWidth * 0.5f;
        var period = DashLen + GapLen;
        foreach (var line in Data.FactionBorders)
        {
            if (line.NatA != faction && line.NatB != faction) continue;
            var pts = line.Points;
            if (pts.Length < 2) continue;

            var phase = 0f;
            for (var i = 0; i + 1 < pts.Length; i++)
            {
                var a = pts[i];
                var b = pts[i + 1];
                var delta = b - a;
                var len = delta.Length();
                if (len < 1e-4f) continue;
                var dir = delta / len;
                var normal = new Vector2(-dir.Y, dir.X) * half;

                var t = 0f;
                while (t < len - 1e-4f)
                {
                    var left = phase < DashLen ? DashLen - phase : period - phase;
                    var step = Mathf.Min(left, len - t);
                    if (phase < DashLen && step > 0.01f)
                    {
                        var p0 = a + dir * t;
                        var p1 = a + dir * (t + step);
                        AddQuad(st, p0, p1, normal);
                    }
                    t += step;
                    phase += step;
                    if (phase >= period) phase -= period;
                }
            }
        }

        var mesh = st.Commit();
        if (mesh == null || mesh.GetSurfaceCount() == 0)
        {
            Visible = false;
            Mesh = null;
            return;
        }
        // 着色器位移对 CPU 不可见：包围盒覆盖全图并按最小缩放扩张，避免被裁掉。
        var bounds = new Aabb(Vector3.Zero, new Vector3(Data.Meta.Canvas.X, Data.Meta.Canvas.Y, 0));
        mesh.CustomAabb = bounds.Grow(ScreenWidth / MinimumZoom);
        var previous = Mesh;
        Mesh = mesh;
        previous?.Dispose();
    }

    private static void AddVertex(SurfaceTool st, Vector2 center, Vector2 offset)
    {
        st.SetUV(offset);
        st.AddVertex(new Vector3(center.X + offset.X, center.Y + offset.Y, 0));
    }

    private static void AddQuad(SurfaceTool st, Vector2 a, Vector2 b, Vector2 normal)
    {
        AddVertex(st, a, -normal); AddVertex(st, b, -normal); AddVertex(st, b, normal);
        AddVertex(st, a, -normal); AddVertex(st, b, normal); AddVertex(st, a, normal);
    }
}
