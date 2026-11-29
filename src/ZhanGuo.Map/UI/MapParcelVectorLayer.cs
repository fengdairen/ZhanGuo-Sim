using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 放大时的矢量地块边界：直接从 borders.json 的轮廓画折线，
/// 不经过 8192 位图，所以放到 2~6x 也不会露出 texel 阶梯（P 社那种观感）。
/// 只在 zoom 超过阈值时启用；远看仍用距离场 shader（细线 + 按国界分级）。
/// </summary>
public partial class MapParcelVectorLayer : Node2D
{
    private const float MinZoomToShow = 0.95f;

    public required MapData Data;
    public float Zoom = 1;

    private readonly List<(int Parcel, Vector2[] Ring, Rect2 Bounds)> _shapes = new();
    private bool _built;

    private static readonly Color Ink = new(0.16f, 0.12f, 0.08f);

    public void Build()
    {
        if (_built) return;
        _built = true;
        foreach (var p in Data.ParcelShapes)
        {
            if (p.Ring.Length < 3) continue;
            var b = Bounds(p.Ring);
            _shapes.Add((p.Id, p.Ring, b));
            foreach (var hole in p.Holes)
                _shapes.Add((p.Id, hole, Bounds(hole)));
        }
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
        if (!Visible || _shapes.Count == 0) return;

        // 视口（世界坐标），用来剔除看不见的地块
        var view = GetViewportRect().Size / Zoom;
        var inv = GetGlobalTransformWithCanvas().AffineInverse();
        var tl = inv * Vector2.Zero;
        var br = inv * (GetViewportRect().Size);
        var viewRect = new Rect2(tl, br - tl).Grow(8f / Mathf.Max(Zoom, 0.01f));

        // 线宽至少盖住一个位图 texel：填充边缘是 8192 位图，最多偏离真实边 1 texel，
        // 线太细会在两侧露出锯齿边。
        var width = Mathf.Max(2.2f / Mathf.Max(Zoom, 0.01f), 2.2f * Data.Meta.TexelWorld);
        foreach (var (_, ring, bounds) in _shapes)
        {
            if (!viewRect.Intersects(bounds)) continue;
            var closed = new Vector2[ring.Length + 1];
            Array.Copy(ring, closed, ring.Length);
            closed[^1] = ring[0];
            DrawPolyline(closed, Ink, width, true);
        }
        _ = view;
    }
}
