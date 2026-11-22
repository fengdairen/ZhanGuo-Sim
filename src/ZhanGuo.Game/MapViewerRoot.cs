using Godot;
using ZhanGuo.Game.Runtime;
using ZhanGuo.Game.UI;

namespace ZhanGuo.Game;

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
                GD.Print($"MAP_SMOKE_OK faces={data.Meta.Faces} borders={data.NationBorders.Count} "
                         + $"sea={data.Sea.Count} lakes={data.Lakes.Count} rivers={data.Rivers.Count} "
                         + $"coast={data.Coasts.Count} cities={data.Cities.Count} nations={data.Nations.Count}");
                GetTree().Quit(0);
                return;
            }

            var idSize = ParseInt(args, "--id=", 8192);
            var view = new MapView(data, idSize);
            AddChild(view);

            var select = ParseString(args, "--select=");
            if (!string.IsNullOrEmpty(select))
            {
                var faction = ParseInt(args, "--faction=", 0);
                if (faction > 0)
                    view.CallDeferred("SelectNationFaction", select, faction);
                else
                    view.CallDeferred("SelectNationById", select);
                if (Array.Exists(args, a => a == "--locate"))
                    view.CallDeferred("ZoomToSelected");
            }

            var pick = ParsePair(args, "--pick=");
            if (pick is { } p)
            {
                view.CallDeferred("PickAtScreen", p.X, p.Y);
            }
            var probe = ParseString(args, "--probe=");
            if (!string.IsNullOrEmpty(probe))
            {
                view.CallDeferred("ProbeCity", probe);
            }
            var hover = ParsePair(args, "--hover=");
            if (hover is { } h)
            {
                view.CallDeferred("HoverAtScreen", h.X, h.Y);
            }

            // --center=x,y[,zoom]：把该世界坐标放到视野中心（截图/调试复现视口用）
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
            if (centerWorld is { } cw)
            {
                view.CallDeferred("CenterOn", cw, centerZoom);
            }

            if (Array.Exists(args, a => a == "--map-shot"))
            {
                CaptureShot(view, ParseFloat(args, "--zoom=", 0), centerWorld, centerZoom);
            }
            else if (Array.Exists(args, a => a == "--map-bench"))
            {
                view.CallDeferred("StartBench");
            }
        }
        catch (Exception ex)
        {
            GD.PrintErr("MAP_START_FAIL " + ex);
            AddChild(BuildErrorScreen(ex));
        }
    }

    private async void CaptureShot(MapView view, float zoom, Vector2? centerWorld = null, float centerZoom = 0)
    {
        try
        {
            await ToSignal(GetTree().CreateTimer(0.8), SceneTreeTimer.SignalName.Timeout);
            // FitToScreen（OnResized）晚于 _Ready 的 CenterOn，会把视口重置回 fit；
            // 截图前必须再落一次定位，否则 --center/--zoom 全部失效。
            if (centerWorld is { } cw)
            {
                view.CallDeferred("CenterOn", cw, centerZoom);
                await ToSignal(GetTree().CreateTimer(0.4), SceneTreeTimer.SignalName.Timeout);
            }
            else if (zoom > 0)
            {
                view.CallDeferred("SetZoomForShot", zoom);
                await ToSignal(GetTree().CreateTimer(0.5), SceneTreeTimer.SignalName.Timeout);
            }
            var image = GetViewport().GetTexture().GetImage();
            var name = zoom > 0 ? $"map_shot_{zoom:0.##}x.png" : "map_shot_fit.png";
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

    private static int ParseInt(string[] args, string prefix, int fallback)
    {
        foreach (var a in args)
            if (a.StartsWith(prefix) && int.TryParse(a[prefix.Length..], out var v)) return v;
        return fallback;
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
        v.AddChild(Ui.Wrap("先跑 tools/pipeline/bake_map.py 生成 assets/map 下的烘焙产物，再看日志。", 16, Palette.Muted));
        v.AddChild(Ui.Sep());
        v.AddChild(Ui.Wrap(ex.ToString(), 13, Palette.Ink));
        margin.AddChild(v);
        return root;
    }
}
