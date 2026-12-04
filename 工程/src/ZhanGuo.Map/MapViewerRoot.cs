using Godot;
using ZhanGuo.Map.Runtime;
using ZhanGuo.Map.UI;

namespace ZhanGuo.Map;

public partial class MapViewerRoot : Control
{
    public override void _Ready()
    {
        SetAnchorsPreset(Control.LayoutPreset.FullRect);
        var args = OS.GetCmdlineUserArgs();

        try
        {
            var data = MapData.Load();

            if (Array.Exists(args, a => a == "--map-smoke"))
            {
                var owned = 0;
                for (var i = 1; i < data.Owners.Length; i++) if (data.Owners[i] != 0) owned++;
                var nationsUsed = data.Owners.Where(o => o != 0).Distinct().Count();
                GD.Print($"MAP_SMOKE_OK parcels={data.Meta.Parcels} owned={owned} nations_used={nationsUsed} "
                         + $"id={data.Meta.IdSize.X}x{data.Meta.IdSize.Y} texel={data.Meta.TexelWorld:0.0000} "
                         + $"lakes={data.Lakes.Count} riverLabels={data.RiverLabels.Count} "
                         + $"cities={data.Cities.Count} nations={data.Nations.Count}");
                GetTree().Quit(0);
                return;
            }

            // 开关必须在构造 MapView 之前设：它们决定导入期加载哪些纹理
            if (Array.Exists(args, a => a == "--mask-borders")) UI.MapView.UseDistBorders = false;
            if (Array.Exists(args, a => a == "--no-rivers")) UI.MapView.ShowRiversOnStart = false;

            var view = new MapView(data);

            // 2× 超采样：SubViewport 用 2 倍像素尺寸 + 画布变换 ×2，
            // 界面布局仍是原生尺寸（字号不变），渲染时整体放大 2 倍，最后缩小显示 → 全画面抗锯齿。
            if (!Array.Exists(args, a => a == "--ssaa"))
            {
                AddChild(view);
            }
            else
            {
                var native = GetViewportRect().Size;
                var sub = new SubViewport
                {
                    Size = new Vector2I((int)native.X * 2, (int)native.Y * 2),
                    RenderTargetUpdateMode = SubViewport.UpdateMode.Always,
                    TransparentBg = false,
                };
                view.Size = native;
                view.SetAnchorsPreset(Control.LayoutPreset.TopLeft);
                sub.AddChild(view);
                AddChild(sub);
                // 必须等 SubViewport 进树之后才能设画布变换（否则 canvas_map 里还没有它）
                sub.SetDeferred(SubViewport.PropertyName.CanvasTransform, new Transform2D(2f, 0f, 0f, 2f, 0f, 0f));

                var tex = new TextureRect
                {
                    Texture = sub.GetTexture(),
                    ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                    StretchMode = TextureRect.StretchModeEnum.Scale,
                    MouseFilter = Control.MouseFilterEnum.Stop,
                };
                tex.SetAnchorsPreset(Control.LayoutPreset.FullRect);
                tex.GuiInput += ev =>
                {
                    if (ev is not InputEventMouse m) return;
                    var copy = (InputEventMouse)m.Duplicate();
                    copy.Position *= 2f;
                    copy.GlobalPosition *= 2f;
                    sub.PushInput(copy, true);
                };
                AddChild(tex);
            }

            if (Array.Exists(args, a => a == "--no-fill")) view.DebugHideFill();
        if (Array.Exists(args, a => a == "--no-silk")) view.DebugHideSilk();
        if (Array.Exists(args, a => a == "--faction")) view.SetFactionMode(true);
        if (Array.Exists(args, a => a == "--parcels"))
                view.SetDebugParcels(true);

            var bw = ParseFloat(args, "--border-width=", 0);
            if (bw > 0) view.SetBorderWidth(bw);
            var ia = ParseFloat(args, "--internal=", -1);
            if (ia >= 0) view.SetInternalAlpha(ia);

            var select = ParseString(args, "--select=");
            if (!string.IsNullOrEmpty(select))
            {
                view.CallDeferred("SelectNationById", select);
                if (Array.Exists(args, a => a == "--locate"))
                    view.CallDeferred("ZoomToSelected");
            }

            // --pick=x,y 可以给多次：按顺序模拟连续点击（验证"国→势力→地块"层级用）
            // 必须排在 --center 之后：CallDeferred 按顺序执行，先移动镜头再点，坐标才对。
            var pickArgs = new List<Vector2>();
            foreach (var a in args)
            {
                if (!a.StartsWith("--pick=")) continue;
                var pair = ParsePair(new[] { a }, "--pick=");
                if (pair is { } pp) pickArgs.Add(pp);
            }

            var hover = ParsePair(args, "--hover=");
            if (hover is { } h) view.CallDeferred("HoverAtScreen", h.X, h.Y);

            Vector2? centerWorld = null;
            float centerZoom = 0;
            foreach (var a in args)
            {
                if (!a.StartsWith("--center=")) continue;
                var parts = a["--center=".Length..].Split(',');
                if (parts.Length >= 2
                    && float.TryParse(parts[0], System.Globalization.CultureInfo.InvariantCulture, out var cx)
                    && float.TryParse(parts[1], System.Globalization.CultureInfo.InvariantCulture, out var cy))
                {
                    centerWorld = new Vector2(cx, cy);
                    if (parts.Length >= 3
                        && float.TryParse(parts[2], System.Globalization.CultureInfo.InvariantCulture, out var cz))
                        centerZoom = cz;
                }
            }
            if (centerWorld is { } cw) view.CallDeferred("CenterOn", cw, centerZoom);

            // 顺序：镜头 → 初始选择（地块/势力）→ 连续点击 → 清空
            var parcelArg = ParseString(args, "--parcel=");
            if (parcelArg != null && int.TryParse(parcelArg, out var pidSel))
                view.CallDeferred("SetSelectedParcel", pidSel);

            var factionArg = ParseString(args, "--faction=");
            if (factionArg != null && int.TryParse(factionArg, out var facSel))
                view.CallDeferred("SelectFaction", facSel);

            foreach (var pp in pickArgs) view.CallDeferred("PickAtScreen", pp.X, pp.Y);
            if (Array.Exists(args, a => a == "--no-frontier")) view.CallDeferred("SetFrontierBorders", false);
            if (Array.Exists(args, a => a == "--clear")) view.CallDeferred("ClearSelection");

            if (Array.Exists(args, a => a == "--map-shot"))
                CaptureShot(view, ParseFloat(args, "--zoom=", 0), centerWorld, centerZoom,
                    ParseString(args, "--shot-name="));
            else if (Array.Exists(args, a => a == "--map-bench"))
                view.CallDeferred("StartBench");
        }
        catch (Exception ex)
        {
            GD.PrintErr("MAP_START_FAIL " + ex);
            AddChild(BuildErrorScreen(ex));
        }
    }

    private async void CaptureShot(MapView view, float zoom, Vector2? centerWorld = null, float centerZoom = 0,
        string? shotName = null)
    {
        try
        {
            await ToSignal(GetTree().CreateTimer(0.9), SceneTreeTimer.SignalName.Timeout);
            // FitToScreen（OnResized）晚于 _Ready 的 CenterOn，会把视口重置回 fit；
            // 截图前必须再落一次定位，否则 --center/--zoom 全部失效。
            if (centerWorld is { } cw)
            {
                view.CallDeferred("CenterOn", cw, centerZoom);
                await ToSignal(GetTree().CreateTimer(0.45), SceneTreeTimer.SignalName.Timeout);
            }
            else if (zoom > 0)
            {
                view.CallDeferred("SetZoomForShot", zoom);
                await ToSignal(GetTree().CreateTimer(0.55), SceneTreeTimer.SignalName.Timeout);
            }

            var image = GetViewport().GetTexture().GetImage();
            var name = !string.IsNullOrEmpty(shotName) ? $"map_shot_{shotName}.png"
                : zoom > 0 ? $"map_shot_{zoom:0.##}x.png" : "map_shot_fit.png";
            var err = image.SavePng("user://" + name);
            GD.Print($"MAP_SHOT err={err} path={ProjectSettings.GlobalizePath("user://" + name)}");
            GetTree().Quit(err == Error.Ok ? 0 : 1);
        }
        catch (Exception ex)
        {
            GD.PrintErr("MAP_SHOT_FAIL " + ex);
            GetTree().Quit(1);
        }
    }

    private static float ParseFloat(string[] args, string prefix, float fallback)
    {
        foreach (var a in args)
            if (a.StartsWith(prefix)
                && float.TryParse(a[prefix.Length..], System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out var v)) return v;
        return fallback;
    }

    private static Vector2? ParsePair(string[] args, string prefix)
    {
        foreach (var a in args)
        {
            if (!a.StartsWith(prefix)) continue;
            var parts = a[prefix.Length..].Split(',');
            if (parts.Length != 2) continue;
            if (float.TryParse(parts[0], System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out var x)
                && float.TryParse(parts[1], System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out var y))
                return new Vector2(x, y);
        }
        return null;
    }

    private static string? ParseString(string[] args, string prefix)
    {
        foreach (var a in args)
            if (a.StartsWith(prefix)) return a[prefix.Length..];
        return null;
    }

    private static Control BuildErrorScreen(Exception ex)
    {
        var root = new Control();
        root.SetAnchorsPreset(Control.LayoutPreset.FullRect);

        var bg = new ColorRect { Color = Palette.Bg };
        bg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        root.AddChild(bg);

        var margin = new MarginContainer();
        margin.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        margin.AddThemeConstantOverride("margin_left", 48);
        margin.AddThemeConstantOverride("margin_top", 48);
        margin.AddThemeConstantOverride("margin_right", 48);
        margin.AddThemeConstantOverride("margin_bottom", 48);
        root.AddChild(margin);

        var v = Ui.VBox(12);
        v.AddChild(Ui.Label("舆图未能开启", 28, Palette.Bad));
        v.AddChild(Ui.Wrap(
            "先跑 tools/pipeline/bake_parcel_id.py、bake_parcel_dist.py、derive_parcel_owners.py 生成 assets/map 下的产物。",
            16, Palette.Muted));
        v.AddChild(Ui.Sep());
        v.AddChild(Ui.Wrap(ex.ToString(), 13, Palette.Ink));
        margin.AddChild(v);
        return root;
    }
}
