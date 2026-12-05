using System.Collections.Generic;
using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 选中色带层（2026-12-05）。和线网络共用同一批折线：色带从边界线往**实体一侧**铺一条带子，
/// 宽度按屏幕 px、alpha 由外向内淡出——不再用距离场等值线，所以放大没有像素台阶。
///
/// 顶点约定与 <see cref="MapLineMeshLayer"/> 相同：COLOR.rg = 外法向（0..1 编码），
/// UV.y = 0（贴线）/ 1（带子外沿）。
/// </summary>
public partial class MapHighlightLayer : Node2D
{
    private const string BandShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform float band_px = 10.0;
        uniform float zoom = 1.0;
        uniform float strength = 0.92;
        uniform vec4 ink : source_color = vec4(0.8, 0.3, 0.2, 1.0);

        void vertex() {
            vec2 nrm = COLOR.rg * 2.0 - 1.0;
            VERTEX += nrm * (COLOR.b * band_px / max(zoom, 0.02));
        }

        void fragment() {
            float t = COLOR.b;
            float a = strength * pow(1.0 - t, 1.5);
            a *= smoothstep(0.0, 1.2, t * band_px);   // 贴线一侧淡入，别把墨线盖住
            a *= clamp((1.0 - t) * band_px, 0.0, 1.0); // 外沿 1 px AA
            COLOR = vec4(ink.rgb, ink.a * a);
        }
        """;

    private MeshInstance2D? _mesh;
    private ShaderMaterial? _mat;

    public void Build(MapData data, int mode, int id, Color color, float bandPx, float zoom)
    {
        if (_mesh != null)
        {
            _mesh.QueueFree();
            _mesh = null;
        }
        if (mode <= 0 || id <= 0) return;

        var verts = new List<Vector3>();
        var uvs = new List<Vector2>();
        var cols = new List<Color>();
        var idx = new List<int>();

        foreach (var c in data.BandChains)
        {
            // 这条链的两侧是不是横跨了当前实体
            var aMatch = mode switch { 1 => c.NatA == id, 2 => c.FacA == id, _ => c.PidA == id };
            var bMatch = mode switch { 1 => c.NatB == id, 2 => c.FacB == id, _ => c.PidB == id };
            if (aMatch == bMatch) continue;   // 同侧同实体（链在实体内部）或都不匹配

            var side = aMatch ? 1f : -1f;      // A 在左侧（+法向），B 在右侧
            var pts = c.Points;
            var n = pts.Length;
            if (n < 2) continue;

            var normals = new Vector2[n];
            for (var i = 0; i < n; i++)
            {
                Vector2 dPrev = i > 0 ? (pts[i] - pts[i - 1]).Normalized() : Vector2.Zero;
                Vector2 dNext = i < n - 1 ? (pts[i + 1] - pts[i]).Normalized() : Vector2.Zero;
                var dir = dPrev.LengthSquared() > 0 ? dPrev : dNext;
                if (dPrev.LengthSquared() > 0 && dNext.LengthSquared() > 0)
                    dir = (dPrev + dNext).Normalized();
                var nrm = new Vector2(-dir.Y, dir.X) * side;
                normals[i] = nrm;
            }

            var baseIdx = verts.Count;
            for (var i = 0; i < n; i++)
            {
                var p = pts[i];
                var col = Enc(normals[i]);
                verts.Add(new Vector3(p.X, p.Y, 0)); uvs.Add(new Vector2(0, 0)); cols.Add(col);
                verts.Add(new Vector3(p.X, p.Y, 0)); uvs.Add(new Vector2(0, 0)); cols.Add(new Color(col.R, col.G, 1f, 1f));
            }
            for (var i = 0; i < n - 1; i++)
            {
                var v = baseIdx + i * 2;
                idx.Add(v); idx.Add(v + 1); idx.Add(v + 2);
                idx.Add(v + 1); idx.Add(v + 3); idx.Add(v + 2);
            }
        }

        if (verts.Count == 0) return;
        var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = verts.ToArray();
        arrays[(int)Mesh.ArrayType.TexUV] = uvs.ToArray();
        arrays[(int)Mesh.ArrayType.Color] = cols.ToArray();
        arrays[(int)Mesh.ArrayType.Index] = idx.ToArray();

        var mesh = new ArrayMesh();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);

        _mat = new ShaderMaterial { Shader = new Shader { Code = BandShader } };
        _mat.SetShaderParameter("ink", color);
        _mat.SetShaderParameter("band_px", bandPx);
        _mat.SetShaderParameter("zoom", zoom);
        _mesh = new MeshInstance2D { Mesh = mesh, Material = _mat };
        AddChild(_mesh);
    }

    public void SetStyle(float zoom, Color color, float bandPx)
    {
        if (_mat == null) return;
        _mat.SetShaderParameter("zoom", zoom);
        _mat.SetShaderParameter("ink", color);
        _mat.SetShaderParameter("band_px", bandPx);
    }

    private static Color Enc(Vector2 n) => new(n.X * 0.5f + 0.5f, n.Y * 0.5f + 0.5f, 0f, 1f);
}
