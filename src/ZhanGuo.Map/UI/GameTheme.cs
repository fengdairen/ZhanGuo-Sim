using Godot;

namespace ZhanGuo.Map.UI;

/// <summary>纸墨朱砂主题。所有控件共用一套 Theme，避免每个界面各调一遍。</summary>
public static class GameTheme
{
    public static FontFile LoadSerif()
    {
        var font = GD.Load<FontFile>("res://assets/fonts/NotoSerifSC-VF.ttf");
        if (font != null) return font;

        // 资源尚未导入时（headless 首次运行）直接走动态加载。
        var dynamicFont = new FontFile();
        var err = dynamicFont.LoadDynamicFont("res://assets/fonts/NotoSerifSC-VF.ttf");
        if (err != Error.Ok) GD.PushWarning($"NotoSerifSC 加载失败：{err}");
        return dynamicFont;
    }

    /// <summary>国名用的隶书（LiSu）。系统字体，随工程拷了一份；失败就退回衬线。</summary>
    public static FontFile LoadLishu()
    {
        var font = new FontFile();
        var err = font.LoadDynamicFont("res://assets/fonts/SimLi.ttf");
        if (err == Error.Ok) return font;
        GD.PushWarning($"SimLi 加载失败：{err}，国名退回宋体");
        return LoadSerif();
    }

    public static Theme Build(Font font)
    {
        var t = new Theme
        {
            DefaultFont = font,
            DefaultFontSize = 16,
        };

        // ---------- 文本 ----------
        t.SetFont("font", "Label", font);
        t.SetFontSize("font_size", "Label", 16);
        t.SetColor("font_color", "Label", Palette.Ink);

        t.SetFont("normal_font", "RichTextLabel", font);
        t.SetFontSize("normal_font_size", "RichTextLabel", 16);
        t.SetFont("bold_font", "RichTextLabel", font);
        t.SetFontSize("bold_font_size", "RichTextLabel", 16);
        t.SetFont("italics_font", "RichTextLabel", font);
        t.SetFontSize("italics_font_size", "RichTextLabel", 16);
        t.SetFont("mono_font", "RichTextLabel", font);
        t.SetFontSize("mono_font_size", "RichTextLabel", 15);
        t.SetColor("default_color", "RichTextLabel", Palette.Ink);

        // ---------- 面板 ----------
        t.SetStylebox("panel", "PanelContainer", PanelStyle(Palette.Paper, Palette.Border, 1, 4, 12));

        // ---------- 按钮 ----------
        t.SetFont("font", "Button", font);
        t.SetFontSize("font_size", "Button", 15);
        t.SetColor("font_color", "Button", Palette.Ink);
        t.SetColor("font_hover_color", "Button", Palette.Accent);
        t.SetColor("font_pressed_color", "Button", Palette.Accent);
        t.SetColor("font_disabled_color", "Button", Palette.Faint);
        t.SetStylebox("normal", "Button", PanelStyle(Palette.PaperAlt, Palette.Border, 1, 3, 8));
        t.SetStylebox("hover", "Button", PanelStyle(Palette.Selected, Palette.BorderStrong, 1, 3, 8));
        t.SetStylebox("pressed", "Button", PanelStyle(Palette.Selected, Palette.Accent, 1, 3, 8));
        t.SetStylebox("disabled", "Button", PanelStyle(Palette.PaperAlt, Palette.Border, 1, 3, 8));
        t.SetStylebox("focus", "Button", PanelStyle(new Color(0, 0, 0, 0), Palette.Accent, 1, 3, 8));

        // ---------- 下拉 ----------
        t.SetFont("font", "OptionButton", font);
        t.SetFontSize("font_size", "OptionButton", 16);
        t.SetColor("font_color", "OptionButton", Palette.Ink);
        t.SetColor("font_hover_color", "OptionButton", Palette.Accent);
        t.SetStylebox("normal", "OptionButton", PanelStyle(Palette.PaperAlt, Palette.Border, 1, 3, 8));
        t.SetStylebox("hover", "OptionButton", PanelStyle(Palette.Selected, Palette.BorderStrong, 1, 3, 8));
        t.SetStylebox("pressed", "OptionButton", PanelStyle(Palette.Selected, Palette.Accent, 1, 3, 8));
        t.SetStylebox("focus", "OptionButton", PanelStyle(new Color(0, 0, 0, 0), Palette.Accent, 1, 3, 8));

        // ---------- 输入 ----------
        t.SetFont("font", "TextEdit", font);
        t.SetFontSize("font_size", "TextEdit", 17);
        t.SetColor("font_color", "TextEdit", Palette.Ink);
        t.SetColor("font_placeholder_color", "TextEdit", Palette.Faint);
        t.SetColor("caret_color", "TextEdit", Palette.Accent);
        t.SetColor("selection_color", "TextEdit", new Color(Palette.Accent, 0.22f));
        t.SetStylebox("normal", "TextEdit", PanelStyle(Palette.Paper, Palette.Border, 1, 3, 10));
        t.SetStylebox("focus", "TextEdit", PanelStyle(Palette.Paper, Palette.Accent, 2, 3, 10));
        t.SetStylebox("read_only", "TextEdit", PanelStyle(Palette.PaperAlt, Palette.Border, 1, 3, 10));

        // ---------- 页签 ----------
        t.SetFont("font", "TabContainer", font);
        t.SetFontSize("font_size", "TabContainer", 16);
        t.SetColor("font_selected_color", "TabContainer", Palette.Accent);
        t.SetColor("font_unselected_color", "TabContainer", Palette.Muted);
        t.SetColor("font_disabled_color", "TabContainer", Palette.Faint);
        t.SetStylebox("panel", "TabContainer", PanelStyle(Palette.Paper, Palette.Border, 1, 4, 12));
        t.SetStylebox("tab_selected", "TabContainer", TabStyle(Palette.Paper, Palette.Accent, 2));
        t.SetStylebox("tab_unselected", "TabContainer", TabStyle(Palette.PaperAlt, Palette.Border, 1));
        t.SetStylebox("tab_hovered", "TabContainer", TabStyle(Palette.Selected, Palette.BorderStrong, 1));
        t.SetStylebox("tab_disabled", "TabContainer", TabStyle(Palette.PaperAlt, Palette.Border, 1));
        t.SetConstant("tab_separation", "TabContainer", 2);
        t.SetConstant("side_margin", "TabContainer", 0);

        // ---------- 分隔线 / 容器间距 ----------
        var line = new StyleBoxLine { Color = Palette.Border, Thickness = 1 };
        t.SetStylebox("separator", "HSeparator", line);
        t.SetConstant("separation", "VBoxContainer", 8);
        t.SetConstant("separation", "HBoxContainer", 8);
        t.SetConstant("h_separation", "GridContainer", 14);
        t.SetConstant("v_separation", "GridContainer", 7);

        return t;
    }

    public static StyleBoxFlat PanelStyle(Color bg, Color border, int borderWidth, int radius, int pad)
    {
        var s = new StyleBoxFlat
        {
            BgColor = bg,
            BorderColor = border,
            BorderWidthLeft = borderWidth,
            BorderWidthTop = borderWidth,
            BorderWidthRight = borderWidth,
            BorderWidthBottom = borderWidth,
        };
        s.SetCornerRadiusAll(radius);
        s.SetContentMarginAll(pad);
        return s;
    }

    private static StyleBoxFlat TabStyle(Color bg, Color border, int topWidth)
    {
        var s = new StyleBoxFlat
        {
            BgColor = bg,
            BorderColor = border,
            BorderWidthLeft = 0,
            BorderWidthTop = topWidth,
            BorderWidthRight = 0,
            BorderWidthBottom = 0,
        };
        s.SetCornerRadiusAll(3);
        s.ContentMarginLeft = 14;
        s.ContentMarginRight = 14;
        s.ContentMarginTop = 7;
        s.ContentMarginBottom = 7;
        return s;
    }
}
