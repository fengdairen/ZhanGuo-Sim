using Godot;
using ZhanGuo.Game.Runtime;
using ZhanGuo.Game.UI;

namespace ZhanGuo.Game;

public partial class Main : Node
{
    public override void _Ready()
    {
        var args = OS.GetCmdlineUserArgs();
        if (Array.Exists(args, a => a == "--smoke"))
        {
            try
            {
                Smoke.Run(this);
            }
            catch (Exception ex)
            {
                GD.PrintErr("SMOKE_FAIL " + ex);
                GetTree().Quit(1);
            }
            return;
        }

        if (Array.Exists(args, a => a == "--shots"))
        {
            CaptureShots();
            return;
        }

        if (Array.Exists(args, a => a == "--shot"))
        {
            CaptureShot();
            return;
        }

        try
        {
            var data = GameData.Load();
            AddChild(new MainView(data));
        }
        catch (Exception ex)
        {
            GD.PrintErr("ZHANGUO_START_FAIL " + ex);
            AddChild(BuildErrorScreen(ex));
        }
    }

    private async void CaptureShots()
    {
        try
        {
            var data = GameData.Load();
            var view = new MainView(data);
            AddChild(view);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);

            for (var i = 0; i < 7; i++)
            {
                view.SelectTab(i);
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                await ToSignal(GetTree().CreateTimer(0.12), SceneTreeTimer.SignalName.Timeout);

                var image = GetViewport().GetTexture().GetImage();
                var err = image.SavePng($"user://shot-{i}.png");
                GD.Print($"SHOT {i} err={err}");
            }

            GetTree().Quit(0);
        }
        catch (Exception ex)
        {
            GD.PrintErr("SHOTS_FAIL " + ex);
            GetTree().Quit(1);
        }
    }

    private async void CaptureShot()
    {
        try
        {
            var data = GameData.Load();
            AddChild(new MainView(data));
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            await ToSignal(GetTree().CreateTimer(0.6), SceneTreeTimer.SignalName.Timeout);

            var image = GetViewport().GetTexture().GetImage();
            var err = image.SavePng("user://shot.png");
            GD.Print($"SHOT_SAVE err={err} path={ProjectSettings.GlobalizePath("user://shot.png")}");
            GetTree().Quit(err == Error.Ok ? 0 : 1);
        }
        catch (Exception ex)
        {
            GD.PrintErr("SHOT_FAIL " + ex);
            GetTree().Quit(1);
        }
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
        v.AddChild(Ui.Label("朝堂未能开启", 28, Palette.Bad));
        v.AddChild(Ui.Wrap("数据装载或界面构建失败。先跑 tools/pipeline/sync_game_data.py，再看日志。", 16, Palette.Muted));
        v.AddChild(Ui.Sep());
        v.AddChild(Ui.Wrap(ex.ToString(), 13, Palette.Ink));
        margin.AddChild(v);

        return root;
    }
}
