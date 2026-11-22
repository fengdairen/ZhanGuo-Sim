using Godot;

namespace ZhanGuo.Game.UI;

/// <summary>控件工厂与排版小工具，保证各页视觉一致。</summary>
public static class Ui
{
    public static Label Label(string text, int size = 16, Color? color = null)
    {
        var l = new Label { Text = text, VerticalAlignment = VerticalAlignment.Center };
        l.AddThemeFontSizeOverride("font_size", size);
        if (color.HasValue) l.AddThemeColorOverride("font_color", color.Value);
        return l;
    }

    public static Label Wrap(string text, int size = 15, Color? color = null)
    {
        var l = Label(text, size, color);
        l.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        l.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        return l;
    }

    public static Label H1(string text) => Label(text, 27, Palette.Ink);
    public static Label H2(string text) => Label(text, 20, Palette.Accent);
    public static Label Muted(string text, int size = 13) => Label(text, size, Palette.Muted);

    public static Label Num(string text, int size = 20, Color? color = null)
    {
        var l = Label(text, size, color ?? Palette.Ink);
        l.HorizontalAlignment = HorizontalAlignment.Right;
        return l;
    }

    public static VBoxContainer VBox(int separation = 8)
    {
        var v = new VBoxContainer();
        v.AddThemeConstantOverride("separation", separation);
        return v;
    }

    public static HBoxContainer HBox(int separation = 8)
    {
        var h = new HBoxContainer();
        h.AddThemeConstantOverride("separation", separation);
        return h;
    }

    public static GridContainer Grid(int columns, int hsep = 14, int vsep = 7)
    {
        var g = new GridContainer { Columns = columns };
        g.AddThemeConstantOverride("h_separation", hsep);
        g.AddThemeConstantOverride("v_separation", vsep);
        g.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        return g;
    }

    public static MarginContainer Margin(Control child, int left = 0, int top = 0, int right = 0, int bottom = 0)
    {
        var m = new MarginContainer();
        m.AddThemeConstantOverride("margin_left", left);
        m.AddThemeConstantOverride("margin_top", top);
        m.AddThemeConstantOverride("margin_right", right);
        m.AddThemeConstantOverride("margin_bottom", bottom);
        m.AddChild(child);
        return m;
    }

    public static PanelContainer Panel(Control child, bool card = false)
    {
        var p = new PanelContainer();
        if (card) p.AddThemeStyleboxOverride("panel", GameTheme.PanelStyle(Palette.Paper, Palette.Border, 1, 4, 14));
        p.AddChild(child);
        return p;
    }

    public static ScrollContainer Scroll(Control child)
    {
        var s = new ScrollContainer
        {
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            VerticalScrollMode = ScrollContainer.ScrollMode.Auto,
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
        };
        child.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        s.AddChild(child);
        return s;
    }

    public static Control Spacer(int height = 0, bool expandX = false, bool expandY = false)
    {
        var c = new Control { CustomMinimumSize = new Vector2(0, height) };
        if (expandX) c.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        if (expandY) c.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        return c;
    }

    public static HSeparator Sep() => new();

    public static Button Button(string text, Action onPressed)
    {
        var b = new Button { Text = text };
        b.Pressed += onPressed;
        return b;
    }

    public static Button AccentButton(string text, Action onPressed)
    {
        var b = Button(text, onPressed);
        b.AddThemeColorOverride("font_color", Colors.White);
        b.AddThemeColorOverride("font_hover_color", Colors.White);
        b.AddThemeColorOverride("font_pressed_color", Colors.White);
        b.AddThemeStyleboxOverride("normal", GameTheme.PanelStyle(Palette.Accent, Palette.Accent, 0, 3, 9));
        b.AddThemeStyleboxOverride("hover", GameTheme.PanelStyle(Palette.AccentSoft, Palette.AccentSoft, 0, 3, 9));
        b.AddThemeStyleboxOverride("pressed", GameTheme.PanelStyle(Palette.Ink, Palette.Ink, 0, 3, 9));
        b.AddThemeStyleboxOverride("focus", GameTheme.PanelStyle(new Color(0, 0, 0, 0), Palette.Accent, 1, 3, 9));
        return b;
    }

    public static VBoxContainer KeyValue(string key, string value, int valueSize = 18, Color? valueColor = null)
    {
        var v = VBox(1);
        v.AddChild(Muted(key, 12));
        v.AddChild(Label(value, valueSize, valueColor ?? Palette.Ink));
        return v;
    }

    public static PanelContainer StatCard(string key, string value, string? sub = null, Color? valueColor = null)
    {
        var v = VBox(2);
        v.AddChild(Muted(key, 13));
        v.AddChild(Label(value, 26, valueColor ?? Palette.Ink));
        if (!string.IsNullOrEmpty(sub)) v.AddChild(Muted(sub, 12));
        var p = Panel(v, card: true);
        p.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        return p;
    }

    public static void TableHeader(GridContainer grid, params string[] cells)
    {
        foreach (var c in cells)
        {
            var l = Label(c, 13, Palette.Muted);
            l.HorizontalAlignment = HorizontalAlignment.Left;
            grid.AddChild(l);
        }
    }

    public static void TableRow(GridContainer grid, bool[] rightAlign, params string[] cells)
    {
        for (var i = 0; i < cells.Length; i++)
        {
            var l = Label(cells[i], 15);
            if (i < rightAlign.Length && rightAlign[i]) l.HorizontalAlignment = HorizontalAlignment.Right;
            grid.AddChild(l);
        }
    }

    public static void Clear(Node parent)
    {
        foreach (var child in parent.GetChildren())
        {
            parent.RemoveChild(child);
            child.QueueFree();
        }
    }
}
