using Godot;

namespace ZhanGuo.Game.UI;

/// <summary>朝堂配色：纸、墨、朱砂、金。全部来自 CSS 色值，便于和舆图/文档统一。</summary>
public static class Palette
{
    public static readonly Color Bg = Color.FromHtml("#f2e7cb");
    public static readonly Color Paper = Color.FromHtml("#fbf6ea");
    public static readonly Color PaperAlt = Color.FromHtml("#f5ecd7");
    public static readonly Color Ink = Color.FromHtml("#2b2118");
    public static readonly Color Muted = Color.FromHtml("#756450");
    public static readonly Color Faint = Color.FromHtml("#a3947d");
    public static readonly Color Accent = Color.FromHtml("#8b2e2e");
    public static readonly Color AccentSoft = Color.FromHtml("#b45a4a");
    public static readonly Color Border = Color.FromHtml("#cdbb9a");
    public static readonly Color BorderStrong = Color.FromHtml("#b29a70");
    public static readonly Color Gold = Color.FromHtml("#9c7628");
    public static readonly Color Good = Color.FromHtml("#3f6b4a");
    public static readonly Color Bad = Color.FromHtml("#9b2c2c");
    public static readonly Color Selected = Color.FromHtml("#eadcbc");
}
