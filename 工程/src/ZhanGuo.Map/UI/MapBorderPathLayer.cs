using System;
using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 国界折线层（2026-12-05）。像素仍是唯一真相：这里画的是 `<c>border_paths.json`——
/// 从 parcel_id + parcel_owners 提出来、Chaikin 平滑过的折线缓存，随时可重烘。
///
/// 为什么不继续用距离场等值线：等值线 = "到像素阶梯边的距离"，放大后必然沿台阶走；
/// 折线画出来则是连续的，和河流同一套观感（河流早就这么画了）。
/// 只在 zoom &gt; 0.9 显示，拉远仍用 shader 的国界（那圈淡晕更适合小比例尺）。
/// </summary>
public partial class MapBorderPathLayer : Node2D
{
    public required MapData Data;

    /// <summary>屏幕像素线宽（和 BorderShader 的 width_px 同一个口径）。</summary>
    public float WidthPx = 3f;

    private float _zoom = 1f;
    private float _lastLocalWidth = -1f;

    private static readonly Color Ink = new(0.20f, 0.15f, 0.10f, 1f);

    public void SetZoom(float zoom, float widthPx)
    {
        _zoom = Mathf.Max(zoom, 0.02f);
        WidthPx = widthPx;
        var local = WidthPx / _zoom;
        if (Mathf.Abs(local - _lastLocalWidth) > 0.0015f)
        {
            _lastLocalWidth = local;
            QueueRedraw();
        }
    }

    public override void _Draw()
    {
        if (Data.BorderRings.Count == 0) return;
        var w = WidthPx / _zoom;
        foreach (var r in Data.BorderRings)
        {
            if (r.Points.Length >= 2) DrawPolyline(r.Points, Ink, w, true);
        }
    }
}
