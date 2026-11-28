using Godot;

namespace ZhanGuo.Map.UI;

/// <summary>
/// 装裱层：外投影 + 绫边 + 双线框 + 纸面 + 径向做旧。对齐 dist/舆图.html drawCore 的装裱段。
/// 全部世界坐标绘制，线宽除以 zoom 保持屏幕恒定；画在 ZIndex -10（所有地图内容之下）。
/// 径向做旧用扇形三角网：中心亮、纸边暗，扇形半径精确投影到纸边，不需要裁剪。
/// </summary>
public partial class MapFrameLayer : Node2D
{
    public Vector2 Canvas = new(1, 1);
    public float Zoom = 1;

    private const float Mat = 220f;                                 // 绫边宽（世界像素，同网页 MAT）
    private static readonly Color ShadowInk = new(0.07f, 0.04f, 0.016f);
    private static readonly Color Silk = Color.FromHtml("#c9b389");
    private static readonly Color SilkEdge = Color.FromHtml("#7a5c3a");
    private static readonly Color SilkInner = new(0.886f, 0.827f, 0.678f, 0.9f);   // #e2d3ad
    private static readonly Color PaperBase = Color.FromHtml("#f3e8cf");
    // 陆地底色：无主之地（未画面/图幅边缘）也要有土色，不能露出原纸；
    // 海面由 MapSeaLayer 在其上覆盖，河流湖泊也随之覆盖。
    private static readonly Color LandBase = Color.FromHtml("#e6d8b6");
    private static readonly Color PaperInner = new(1.0f, 0.980f, 0.922f, 0.55f);   // rgba(255,250,235,.55)
    private static readonly Color PaperOuter = new(0.745f, 0.647f, 0.470f, 0.35f); // rgba(190,165,120,.35)
    private static readonly Color PaperEdge = new(0.470f, 0.353f, 0.220f, 0.45f);  // rgba(120,90,56,.45)

    public override void _Draw()
    {
        var z = Mathf.Max(Zoom, 0.0001f);
        var matRect = new Rect2(new Vector2(-Mat, -Mat), Canvas + new Vector2(Mat * 2, Mat * 2));

        // 外投影：多圈递减 alpha 的矩形近似 blur（网页 shadowBlur 34px + offsetY 10px）
        var blur = 34f / z;
        const int rings = 7;
        for (var i = 1; i <= rings; i++)
        {
            var t = (float)i / rings;
            var r = matRect.Grow(blur * t);
            r.Position += new Vector2(0, 10f / z * t);
            DrawRect(r, new Color(ShadowInk, 0.16f * Mathf.Pow(1f - t, 1.5f)));
        }

        // 绫边 + 双框
        DrawRect(matRect, Silk);
        DrawRect(matRect, SilkEdge, false, Mathf.Max(2f, 8f / z));
        DrawRect(matRect.Grow(-10f / z), SilkInner, false, Mathf.Max(1f, 2.5f / z));

        // 纸面 + 陆地底色 + 径向做旧 + 纸边（做旧要盖在陆地底色上，边缘才有陈纸感）
        DrawRect(new Rect2(Vector2.Zero, Canvas), PaperBase);
        DrawRect(new Rect2(Vector2.Zero, Canvas), LandBase);
        DrawVignette();
        DrawRect(new Rect2(Vector2.Zero, Canvas), PaperEdge, false, Mathf.Max(1f, 2f / z));
    }

    /// <summary>扇形做旧：外圈点精确落在纸边，并把矩形四角作为顶点加入，
    /// 否则 32 边形内切会在四角留下没做过旧处理的亮三角。</summary>
    private void DrawVignette()
    {
        var center = new Vector2(Canvas.X * 0.5f, Canvas.Y * 0.5f);
        const int segments = 32;
        var entries = new List<(float Angle, Vector2 Point)>(segments + 4);
        for (var i = 0; i < segments; i++)
        {
            var a = Mathf.Tau * i / segments;
            var d = new Vector2(Mathf.Cos(a), Mathf.Sin(a));
            var tx = Mathf.Abs(d.X) < 1e-6f ? float.MaxValue : ((d.X > 0 ? Canvas.X : 0) - center.X) / d.X;
            var ty = Mathf.Abs(d.Y) < 1e-6f ? float.MaxValue : ((d.Y > 0 ? Canvas.Y : 0) - center.Y) / d.Y;
            var t = Mathf.Min(Mathf.Min(tx, ty), float.MaxValue - 1);
            entries.Add((a, center + d * Mathf.Max(t, 1f)));
        }
        // 四个角必须显式给：内切多边形会把角切掉。
        // 角度必须归一到 [0, Tau)：扇形点落在 [0,2π)，Atan2 落在 (-π,π]，
        // 直接排序会把左上/右上两个负角排到环首，多边形自交（41 号 §2.4 的坑）。
        foreach (var corner in new[]
                 {
                     Vector2.Zero, new Vector2(Canvas.X, 0),
                     new Vector2(Canvas.X, Canvas.Y), new Vector2(0, Canvas.Y),
                 })
        {
            var ang = Mathf.Atan2(corner.Y - center.Y, corner.X - center.X);
            if (ang < 0) ang += Mathf.Tau;
            entries.Add((ang, corner));
        }
        entries.Sort((p, q) => p.Angle.CompareTo(q.Angle));

        var pts = new Vector2[entries.Count + 1];
        var cols = new Color[entries.Count + 1];
        pts[0] = center;
        cols[0] = PaperInner;
        for (var i = 0; i < entries.Count; i++)
        {
            pts[i + 1] = entries[i].Point;
            cols[i + 1] = PaperOuter;
        }
        DrawPolygon(pts, cols);
    }
}
