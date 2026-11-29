using System;
using System.Collections.Generic;
using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 放大时的矢量地块边界（z ≥ 0.95 才显示）。
///
/// 为什么还要矢量：位图距离场的等值线是"到阶梯边的距离"，放大到 2x 会沿台阶走；
/// 直接用 borders.json 的轮廓画线则天然平滑。代价是它不知道"湖盖住地块"这件事，
/// 所以 Build 时先用湖泊多边形把线**剪断**——湖里不画线，和 ID 图的湖地块保持一致。
/// </summary>
public partial class MapParcelVectorLayer : Node2D
{
    private const float MinZoomToShow = 0.95f;

    public required MapData Data;
    public float Zoom = 1;

    private readonly List<(Vector2[] Line, Rect2 Bounds)> _thin = new();
    private readonly List<(Vector2[] Line, Rect2 Bounds)> _thick = new();
    private Image? _national;
    private bool _built;

    private static readonly Color Ink = new(0.22f, 0.17f, 0.12f, 0.92f);

    public void Build()
    {
        if (_built) return;
        _built = true;

        // 国界/地块线分级：拿烘焙好的国界掩码当"分类器"（1 texel 精度足够）
        _national = new Image();
        if (_national.Load("res://assets/map/parcel_national_8192.png.bin") != Error.Ok) _national = null;

        var lakes = new List<Vector2[]>();
        foreach (var l in Data.Lakes)
            if (l.Points.Length >= 3) lakes.Add(l.Points);

        foreach (var p in Data.ParcelShapes)
        {
            if (p.Ring.Length < 3) continue;
            AddClipped(p.Ring, lakes);
            foreach (var hole in p.Holes)
                if (hole.Length >= 3) AddClipped(hole, lakes);
        }
    }

    /// <summary>按"湖内剪断 + 国界/地块线分类"把一圈点切成若干段。</summary>
    private void AddClipped(Vector2[] ring, List<Vector2[]> lakes)
    {
        var run = new List<Vector2>();
        var runNational = false;
        void Flush()
        {
            if (run.Count >= 2)
            {
                var arr = run.ToArray();
                (runNational ? _thick : _thin).Add((arr, Bounds(arr)));
            }
            run.Clear();
        }
        for (var i = 0; i < ring.Length; i++)
        {
            var pt = ring[i];
            if (InsideAnyLake(pt, lakes))
            {
                Flush();
                continue;
            }
            var nxt = ring[(i + 1) % ring.Length];
            var mid = (pt + nxt) * 0.5f;
            var isNat = NearNational(mid);
            if (run.Count > 0 && isNat != runNational) Flush();
            runNational = isNat;
            if (run.Count == 0) run.Add(pt);
            run.Add(nxt);
        }
        Flush();
    }

    /// <summary>中点附近 5×5 texel 内有没有"国界"标记。</summary>
    private bool NearNational(Vector2 world)
    {
        if (_national == null) return false;
        var s = _national.GetWidth() / Data.Meta.Canvas.X;
        var cx = (int)(world.X * s);
        var cy = (int)(world.Y * s);
        for (var dy = -2; dy <= 2; dy++)
        for (var dx = -2; dx <= 2; dx++)
        {
            var x = cx + dx;
            var y = cy + dy;
            if (x < 0 || y < 0 || x >= _national.GetWidth() || y >= _national.GetHeight()) continue;
            if (_national.GetPixel(x, y).R > 0.5f) return true;
        }
        return false;
    }

    private static bool InsideAnyLake(Vector2 p, List<Vector2[]> lakes)
    {
        foreach (var ring in lakes)
            if (Inside(p, ring)) return true;
        return false;
    }

    private static bool Inside(Vector2 p, Vector2[] ring)
    {
        var inside = false;
        for (int i = 0, j = ring.Length - 1; i < ring.Length; j = i++)
        {
            var a = ring[i];
            var b = ring[j];
            if ((a.Y > p.Y) != (b.Y > p.Y) &&
                p.X < (b.X - a.X) * (p.Y - a.Y) / (b.Y - a.Y) + a.X)
                inside = !inside;
        }
        return inside;
    }

    private static Rect2 Bounds(Vector2[] pts)
    {
        var x0 = float.MaxValue; var y0 = float.MaxValue;
        var x1 = float.MinValue; var y1 = float.MinValue;
        foreach (var p in pts)
        {
            x0 = Mathf.Min(x0, p.X); y0 = Mathf.Min(y0, p.Y);
            x1 = Mathf.Max(x1, p.X); y1 = Mathf.Max(y1, p.Y);
        }
        return new Rect2(x0, y0, x1 - x0, y1 - y0);
    }

    public void SetZoom(float z)
    {
        if (Mathf.IsEqualApprox(z, Zoom)) return;
        Zoom = z;
        Visible = z >= MinZoomToShow;
        QueueRedraw();
    }

    public override void _Draw()
    {
        if (!Visible || (_thin.Count == 0 && _thick.Count == 0)) return;

        var inv = GetGlobalTransformWithCanvas().AffineInverse();
        var tl = inv * Vector2.Zero;
        var br = inv * GetViewportRect().Size;
        var view = new Rect2(tl, br - tl).Grow(12f / Mathf.Max(Zoom, 0.01f));

        var z = Mathf.Max(Zoom, 0.01f);
        var wThin = Mathf.Max(1.2f / z, 1.0f * Data.Meta.TexelWorld);
        var wThick = Mathf.Max(2.2f / z, 1.7f * Data.Meta.TexelWorld);
        foreach (var (line, bounds) in _thin)
        {
            if (!view.Intersects(bounds)) continue;
            DrawPolyline(line, Ink, wThin, true);
        }
        foreach (var (line, bounds) in _thick)
        {
            if (!view.Intersects(bounds)) continue;
            DrawPolyline(line, Ink, wThick, true);
        }
    }
}
