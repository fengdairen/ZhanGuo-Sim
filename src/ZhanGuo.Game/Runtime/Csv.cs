using System.Text;

namespace ZhanGuo.Game.Runtime;

/// <summary>够用的 CSV 解析：支持引号、双引号转义、CRLF、UTF-8 BOM。数据表都是简单表。</summary>
public static class Csv
{
    public static List<string[]> Parse(string text)
    {
        var rows = new List<string[]>();
        var row = new List<string>();
        var cell = new StringBuilder();
        var quoted = false;

        for (var i = 0; i < text.Length; i++)
        {
            var c = text[i];
            if (quoted)
            {
                if (c == '"')
                {
                    if (i + 1 < text.Length && text[i + 1] == '"') { cell.Append('"'); i++; }
                    else quoted = false;
                }
                else cell.Append(c);
                continue;
            }

            switch (c)
            {
                case '"':
                    quoted = true;
                    break;
                case ',':
                    row.Add(cell.ToString());
                    cell.Clear();
                    break;
                case '\r':
                    break;
                case '\n':
                    row.Add(cell.ToString());
                    cell.Clear();
                    rows.Add(row.ToArray());
                    row.Clear();
                    break;
                default:
                    cell.Append(c);
                    break;
            }
        }

        if (cell.Length > 0 || row.Count > 0)
        {
            row.Add(cell.ToString());
            rows.Add(row.ToArray());
        }

        if (rows.Count > 0 && rows[0].Length > 0)
            rows[0][0] = rows[0][0].TrimStart('\uFEFF');
        rows.RemoveAll(r => r.Length == 1 && string.IsNullOrWhiteSpace(r[0]));
        return rows;
    }

    public static Dictionary<string, int> Header(string[] row)
    {
        var map = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        for (var i = 0; i < row.Length; i++) map[row[i].Trim()] = i;
        return map;
    }

    public static string Get(string[] row, Dictionary<string, int> header, string name)
        => header.TryGetValue(name, out var i) && i < row.Length ? row[i].Trim() : "";

    public static double Num(string[] row, Dictionary<string, int> header, string name, double fallback = 0)
        => double.TryParse(Get(row, header, name), System.Globalization.NumberStyles.Float,
            System.Globalization.CultureInfo.InvariantCulture, out var v) ? v : fallback;
}
