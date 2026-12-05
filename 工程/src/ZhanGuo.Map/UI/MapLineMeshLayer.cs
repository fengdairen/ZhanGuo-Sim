using System;
using System.Collections.Generic;
using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 线网络渲染层（2026-12-05）。一条链铺一条三角带，**一次 draw**；宽度在 shader 里按屏幕像素扩，
/// 缩放只改 uniform、不重建网格。
///
/// 顶点约定：
///   VERTEX = 中心线上的点（世界坐标）
///   COLOR.rg = 该顶点的外法向（编码成 0..1；三角带两侧 ±法向，三叉点圆盘用径向）
///   （canvas_item 的顶点阶段没有 UV2，所以用顶点色带法向）
///   UV.x   = 0/0.5/1 —— 用来在片元里算"离边多少像素"，做 1 px 抗锯齿
/// 顶点着色器：VERTEX += UV2 * (width_px * 0.5 / zoom)
/// </summary>
public partial class MapLineMeshLayer : Node2D
{
    private const string LineShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform float width_px = 3.0;
        uniform float zoom = 1.0;
        uniform vec4 ink : source_color = vec4(0.20, 0.15, 0.10, 1.0);

        void vertex() {
            // COLOR.rg 是编码过的外法向（0..1）；屏幕 px → 世界 px 靠 zoom
            vec2 nrm = COLOR.rg * 2.0 - 1.0;
            VERTEX += nrm * (width_px * 0.5 / max(zoom, 0.02));
        }

        void fragment() {
            // UV.x: 0/1 = 两边外侧，0.5 = 中心线
            float side = UV.x * 2.0 - 1.0;
            float dpx = (1.0 - abs(side)) * width_px * 0.5;
            float a = clamp(dpx, 0.0, 1.0);
            COLOR = vec4(ink.rgb, ink.a * a);
        }
        """;

    private MeshInstance2D? _mesh;
    private ShaderMaterial? _mat;

    public float WidthPx { get; private set; } = 3f;
    public float Zoom { get; private set; } = 1f;

    /// <summary>只保留至少有两条本层链共用的三叉点（避免给邻层的交点补盘）。</summary>
    public static Vector2[] JunctionsFor(IReadOnlyList<Vector2[]> chains, Vector2[] all)
    {
        if (all.Length == 0) return all;
        var count = new Dictionary<long, int>();
        void Bump(Vector2 p)
        {
            var k = (long)Mathf.Round(p.X * 100f) * 100000L + (long)Mathf.Round(p.Y * 100f);
            count[k] = count.GetValueOrDefault(k) + 1;
        }
        foreach (var ch in chains)
        {
            if (ch.Length < 2) continue;
            Bump(ch[0]);
            Bump(ch[^1]);
        }
        var list = new List<Vector2>();
        foreach (var j in all)
        {
            var k = (long)Mathf.Round(j.X * 100f) * 100000L + (long)Mathf.Round(j.Y * 100f);
            if (count.GetValueOrDefault(k) >= 2) list.Add(j);
        }
        return list.ToArray();
    }

    public void Build(IReadOnlyList<Vector2[]> chains, IReadOnlyList<Vector2> junctions, Color ink, float widthPx)
    {
        var verts = new List<Vector3>();
        var uvs = new List<Vector2>();
        var cols = new List<Color>();
        var idx = new List<int>();

        foreach (var chain in chains)
        {
            var n = chain.Length;
            if (n < 2) continue;

            // 每个点的"斜接法向"：相邻两段法向相加
            var normals = new Vector2[n];
            for (var i = 0; i < n; i++)
            {
                Vector2 dPrev = i > 0 ? (chain[i] - chain[i - 1]).Normalized() : Vector2.Zero;
                Vector2 dNext = i < n - 1 ? (chain[i + 1] - chain[i]).Normalized() : Vector2.Zero;
                var dir = dPrev.LengthSquared() > 0 ? dPrev : dNext;
                if (dPrev.LengthSquared() > 0 && dNext.LengthSquared() > 0)
                    dir = (dPrev + dNext).Normalized();
                normals[i] = new Vector2(-dir.Y, dir.X);
            }

            var baseIdx = verts.Count;
            for (var i = 0; i < n - 1; i++)
            {
                var a = chain[i];
                var b = chain[i + 1];
                var na = normals[i];
                var nb = normals[i + 1];
                var v0 = baseIdx + (i * 4);
                verts.Add(new Vector3(a.X, a.Y, 0)); uvs.Add(new Vector2(1, 0)); cols.Add(Enc(na));
                verts.Add(new Vector3(a.X, a.Y, 0)); uvs.Add(new Vector2(0, 0)); cols.Add(Enc(-na));
                verts.Add(new Vector3(b.X, b.Y, 0)); uvs.Add(new Vector2(1, 0)); cols.Add(Enc(nb));
                verts.Add(new Vector3(b.X, b.Y, 0)); uvs.Add(new Vector2(0, 0)); cols.Add(Enc(-nb));
                idx.Add(v0); idx.Add(v0 + 1); idx.Add(v0 + 2);
                idx.Add(v0 + 1); idx.Add(v0 + 3); idx.Add(v0 + 2);
            }
        }

        // 三叉点补圆盘：所有顶点都在中心，UV2 是径向，扩宽后自然成一个圆
        const int Fan = 10;
        foreach (var j in junctions)
        {
            var c = verts.Count;
            verts.Add(new Vector3(j.X, j.Y, 0)); uvs.Add(new Vector2(0.5f, 0)); cols.Add(Enc(Vector2.Zero));
            for (var k = 0; k < Fan; k++)
            {
                var ang = Mathf.Tau * k / Fan;
                verts.Add(new Vector3(j.X, j.Y, 0));
                uvs.Add(new Vector2(0.5f, 0));
                cols.Add(Enc(new Vector2(Mathf.Cos(ang), Mathf.Sin(ang))));
            }
            for (var k = 0; k < Fan; k++)
            {
                idx.Add(c);
                idx.Add(c + 1 + k);
                idx.Add(c + 1 + (k + 1) % Fan);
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

        _mat = new ShaderMaterial { Shader = new Shader { Code = LineShader } };
        _mat.SetShaderParameter("ink", ink);
        WidthPx = widthPx;
        _mat.SetShaderParameter("width_px", widthPx);
        _mat.SetShaderParameter("zoom", Zoom);

        _mesh = new MeshInstance2D { Mesh = mesh, Material = _mat };
        AddChild(_mesh);
    }

    private static Color Enc(Vector2 n) => new(n.X * 0.5f + 0.5f, n.Y * 0.5f + 0.5f, 0f, 1f);

    public void SetStyle(float zoom, float widthPx, Color ink)
    {
        Zoom = Mathf.Max(zoom, 0.02f);
        WidthPx = widthPx;
        if (_mat == null) return;
        _mat.SetShaderParameter("zoom", Zoom);
        _mat.SetShaderParameter("width_px", WidthPx);
        _mat.SetShaderParameter("ink", ink);
    }
}
