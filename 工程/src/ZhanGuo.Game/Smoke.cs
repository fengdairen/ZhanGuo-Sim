using Godot;
using ZhanGuo.Core.Rules;
using ZhanGuo.Game.Runtime;
using ZhanGuo.Game.UI;

namespace ZhanGuo.Game;

/// <summary>无头冒烟：数据装载 + 经济公式 + 界面构建。退出码 0 = 全过。</summary>
public static class Smoke
{
    private static int _fail;

    public static void Run(Node host)
    {
        _fail = 0;
        var data = GameData.Load();

        Check(data.State.Nations.Count == 9, "nations=9", data.State.Nations.Count.ToString());
        Check(data.State.Turn == 0, "turn=0", data.State.Turn.ToString());
        Check(data.State.Year == -1, "year=-1 placeholder", data.State.Year.ToString());
        Check(data.Cities.Count == 1040, "cities=1040", data.Cities.Count.ToString());
        Check(data.Regions.Count == 54, "regions=54", data.Regions.Count.ToString());
        Check(data.Populations.Count == 1094, "populations=1094", data.Populations.Count.ToString());
        Check(data.Economy.Count == 1040, "economy=1040", data.Economy.Count.ToString());
        Check(data.Map.Faces == 289, "faces=289", data.Map.Faces.ToString());
        Check(data.Map.Edges == 272, "edges=272", data.Map.Edges.ToString());
        Check(data.Map.Claims == 289, "claims=289", data.Map.Claims.ToString());
        Check(data.Map.Rivers == 181, "rivers=181", data.Map.Rivers.ToString());
        Check(data.Map.Lakes == 31, "lakes=31", data.Map.Lakes.ToString());

        var totalPop = data.State.Nations.Sum(n => Economy.Totals(n).Population);
        Check(Math.Abs(totalPop - 23096) < 1.0, "population=23096", totalPop.ToString("N0"));

        foreach (var n in data.State.Nations)
        {
            Check(n.Institutions.Count == 17, $"{n.Id}.institutions=17", n.Institutions.Count.ToString());
            Check(n.Armies.Count == 6, $"{n.Id}.armies=6", n.Armies.Count.ToString());
            Check(n.Taxes.Count > 0, $"{n.Id}.taxes>0", n.Taxes.Count.ToString());
            Check(n.PopulationGroups.Count > 0, $"{n.Id}.groups>0", n.PopulationGroups.Count.ToString());
        }

        GD.Print($"SMOKE ownership={data.Ownership.Count} generatedAt={data.GeneratedAt} files={data.FileCount}");

        var view = new MainView(data);
        host.AddChild(view);
        Check(view.GetChildCount() > 0, "ui.built", view.GetChildCount().ToString());
        GD.Print("SMOKE_UI_OK");

        if (_fail > 0)
        {
            GD.Print($"SMOKE_FAIL checks={_fail}");
            host.GetTree().Quit(1);
            return;
        }

        GD.Print("SMOKE_OK");
        host.GetTree().Quit(0);
    }

    private static void Check(bool ok, string name, string detail)
    {
        if (ok)
        {
            GD.Print($"SMOKE_CHECK ok   {name} ({detail})");
            return;
        }
        _fail++;
        GD.PrintErr($"SMOKE_CHECK FAIL {name} ({detail})");
    }
}
