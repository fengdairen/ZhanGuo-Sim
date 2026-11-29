using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace ZhanGuo.Launcher;

/// <summary>
/// 工具台首页的"横版工序看板"：六格流水线，每格显示状态 + 一个按钮。
/// 这里只负责画和绑；真正跑脚本仍走 MainWindow.RunAsync（统一日志、统一禁用）。
/// </summary>
public sealed class PipelineBoard
{
    public sealed record BoardCard(
        int Num,
        string Title,
        TextBlock Meta,
        TextBlock Chip,
        Border Card,
        Button Button);

    private static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(0x2B, 0x21, 0x18));
    private static readonly Brush Muted = new SolidColorBrush(Color.FromRgb(0x75, 0x64, 0x50));
    private static readonly Brush Line = new SolidColorBrush(Color.FromRgb(0xCD, 0xBB, 0x9A));
    private static readonly Brush CardBg = new SolidColorBrush(Color.FromRgb(0xFB, 0xF6, 0xEA));
    private static readonly Brush Accent = new SolidColorBrush(Color.FromRgb(0x8B, 0x2E, 0x2E));
    private static readonly Brush OkBg = new SolidColorBrush(Color.FromRgb(0xE3, 0xEF, 0xDF));
    private static readonly Brush OkFg = new SolidColorBrush(Color.FromRgb(0x2F, 0x5A, 0x2A));
    private static readonly Brush StaleBg = new SolidColorBrush(Color.FromRgb(0xF8, 0xE2, 0xD2));
    private static readonly Brush StaleFg = new SolidColorBrush(Color.FromRgb(0x7A, 0x34, 0x18));
    private static readonly Brush IdleBg = new SolidColorBrush(Color.FromRgb(0xEE, 0xE6, 0xD2));
    private static readonly Brush IdleFg = new SolidColorBrush(Color.FromRgb(0x6B, 0x5B, 0x45));

    public readonly List<BoardCard> Cards = new();

    public void Build(StackPanel host, Action<string> onAction)
    {
        host.Children.Clear();
        Cards.Clear();
        Add(host, 1, "画地块", "border_editor", onAction);
        AddArrow(host);
        Add(host, 2, "分配归属", "parcel_owners", onAction);
        AddArrow(host);
        Add(host, 3, "烘焙地块号", "id", onAction);
        AddArrow(host);
        Add(host, 4, "距离场 / 拾取", "dist", onAction);
        AddArrow(host);
        Add(host, 5, "同步到运行时", "owners", onAction);
        AddArrow(host);
        Add(host, 6, "启动舆图", "run", onAction);
    }

    private void Add(StackPanel host, int num, string title, string key, Action<string> onAction)
    {
        var meta = new TextBlock
        {
            FontSize = 12,
            Foreground = Muted,
            TextWrapping = TextWrapping.Wrap,
            MinHeight = 34,
            Text = "—",
        };
        var chip = new TextBlock
        {
            FontSize = 11,
            Padding = new Thickness(7, 1, 7, 1),
            HorizontalAlignment = HorizontalAlignment.Left,
            Background = IdleBg,
            Foreground = IdleFg,
            Text = "",
            Visibility = Visibility.Collapsed,
        };

        var head = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 4) };
        head.Children.Add(new Border
        {
            Width = 20,
            Height = 20,
            CornerRadius = new CornerRadius(10),
            Background = Ink,
            Margin = new Thickness(0, 0, 7, 0),
            Child = new TextBlock
            {
                Text = num.ToString(),
                Foreground = CardBg,
                FontSize = 11,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
            },
        });
        head.Children.Add(new TextBlock { Text = title, FontSize = 14, FontWeight = FontWeights.SemiBold, Foreground = Ink });

        var button = new Button
        {
            Content = key switch
            {
                "border_editor" or "parcel_owners" => "打开",
                "run" => "构建 + 启动",
                _ => "运行",
            },
            HorizontalAlignment = HorizontalAlignment.Left,
            Padding = new Thickness(12, 4, 12, 4),
            Margin = new Thickness(0, 8, 0, 0),
            FontSize = 12,
            Background = key is "run" or "owners" ? Accent : new SolidColorBrush(Color.FromRgb(0xF5, 0xEC, 0xD7)),
            Foreground = key is "run" or "owners" ? Brushes.White : Ink,
            BorderBrush = key is "run" or "owners" ? Accent : Line,
        };
        button.Click += (_, _) => onAction(key);

        var stack = new StackPanel();
        stack.Children.Add(head);
        stack.Children.Add(meta);
        stack.Children.Add(chip);
        stack.Children.Add(button);

        var card = new Border
        {
            Width = 168,
            Background = CardBg,
            BorderBrush = Line,
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(10),
            Padding = new Thickness(12, 10, 12, 10),
            Child = stack,
        };
        host.Children.Add(card);
        Cards.Add(new BoardCard(num, title, meta, chip, card, button));
    }

    private static void AddArrow(StackPanel host) => host.Children.Add(new TextBlock
    {
        Text = "→",
        FontSize = 15,
        Foreground = new SolidColorBrush(Color.FromRgb(0xB0, 0x9A, 0x76)),
        VerticalAlignment = VerticalAlignment.Center,
        Margin = new Thickness(2, 0, 2, 0),
    });

    /// <summary>按最新状态刷新每格的说明与状态胶囊。</summary>
    public void Update(PipelineStatus st)
    {
        foreach (var card in Cards)
        {
            switch (card.Num)
            {
                case 1:
                    card.Meta.Text = $"{st.Claims} 块";
                    SetChip(card, "", "idle", false);
                    break;
                case 2:
                    card.Meta.Text = $"{st.Owned} / {st.Claims} 已归属";
                    SetChip(card, "", "idle", false);
                    break;
                case 3:
                    card.Meta.Text = st.Id.Exists ? $"产物 {st.Id.AtText}" : "还没烘过";
                    SetChip(card, st.Id.Chip, st.Id.Tone, true);
                    break;
                case 4:
                    card.Meta.Text = st.Dist.Exists ? $"产物 {st.Dist.AtText}" : "还没烘过";
                    SetChip(card, st.Dist.Chip, st.Dist.Tone, true);
                    break;
                case 5:
                    card.Meta.Text = st.Owners.Exists ? $"产物 {st.Owners.AtText}" : "还没同步过";
                    SetChip(card, st.Owners.Chip, st.Owners.Tone, true);
                    break;
                case 6:
                    card.Meta.Text = "启动台 → 构建 + 启动";
                    SetChip(card, "", "idle", false);
                    break;
            }
        }
    }

    private static void SetChip(BoardCard card, string text, string tone, bool show)
    {
        card.Chip.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        card.Chip.Text = text;
        (card.Chip.Background, card.Chip.Foreground) = tone switch
        {
            "ok" => (OkBg, OkFg),
            "stale" => (StaleBg, StaleFg),
            _ => (IdleBg, IdleFg),
        };
    }
}
