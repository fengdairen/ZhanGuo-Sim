using System.Globalization;

namespace ZhanGuo.Game.Runtime;

public static class Fmt
{
    private static readonly string[] Seasons = { "春", "夏", "秋", "冬" };

    /// <summary>state.json 的人口单位是千人；界面显示万人。</summary>
    public static string Pop(double thousands) => (thousands / 10.0).ToString("N1", CultureInfo.InvariantCulture) + " 万";

    public static string Num(double v) => v.ToString("N0", CultureInfo.InvariantCulture);
    public static string Dec(double v) => v.ToString("N1", CultureInfo.InvariantCulture);
    public static string Dec2(double v) => v.ToString("N2", CultureInfo.InvariantCulture);

    public static string Level(int level) => level switch
    {
        1 => "Ⅰ", 2 => "Ⅱ", 3 => "Ⅲ", 4 => "Ⅳ", _ => level.ToString(CultureInfo.InvariantCulture),
    };

    public static string Season(int season) => season is >= 0 and < 4 ? Seasons[season] : "?";

    public static string Year(int year) => year == -1 ? "纪年待接" : year < 0 ? $"BC{-year}" : $"AD{year}";

    public static string Pct(double v) => v.ToString("P0", CultureInfo.InvariantCulture);
}
