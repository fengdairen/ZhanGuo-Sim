using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace ZhanGuo.Lords;

public partial class MainWindow : Window
{
    private readonly string _repo = Repo.Locate();
    private readonly Dictionary<string, EditorWindow> _editors = new();

    public MainWindow()
    {
        InitializeComponent();
        RepoPath.Text = _repo;
        BuildCards();
        Loaded += async (_, _) =>
        {
            ServerState.Text = "数据服务：检查中…";
            var ok = ServerHost.Ping();
            if (!ok) ok = await ServerHost.EnsureAsync(SetStatus);
            ServerState.Text = ok ? "数据服务：已就绪（8765）" : "数据服务：未启动";
            ServerState.Foreground = ok ? Brushes.LightGreen : Brushes.OrangeRed;
        };
    }

    private void SetStatus(string s) => Status.Text = s;

    private void BuildCards()
    {
        Cards.Children.Add(Card(
            "地块编辑器",
            "像素图：画笔/橡皮/取色、新建与删除地块、撤销、自动存盘。地块几何从今天起以 ID 图为准。",
            "可用", true,
            async () =>
            {
                var ok = await ServerHost.EnsureAsync(SetStatus);
                if (!ok) return;
                OpenEditor("/lords/parcel_editor.html");
            }));

        Cards.Children.Add(Card(
            "河流编辑器",
            "独立的水体画布：河/湖/海岸的像素编辑。地块编辑器里只作为只读图层叠加对位。",
            "可用", true,
            async () =>
            {
                var ok = await ServerHost.EnsureAsync(SetStatus);
                if (!ok) return;
                OpenEditor("/map-review/water_editor.html");
            }));
        Cards.Children.Add(Card(
            "国家编辑器",
            "国家与地方势力：改 tag/subtag/国色、新增国家；势力颜色会与宗主国国色中和。",
            "可用", true,
            async () =>
            {
                var ok = await ServerHost.EnsureAsync(SetStatus);
                if (!ok) return;
                OpenEditor("/lords/nation_editor.html");
            }));

        Cards.Children.Add(Card(
            "地块归属",
            "按地块刷国家与势力：选国 → 左键刷、右键擦。归属表是渲染与税基的来源。",
            "可用", true,
            async () =>
            {
                var ok = await ServerHost.EnsureAsync(SetStatus);
                if (!ok) return;
                OpenEditor("/map-review/parcel_owners.html");
            }));

        Cards.Children.Add(Card(
            "烘焙",
            "距离场（画完必跑，约 28 s，出 4096）+ 归属表重建 + 山地掩码 + 地表类别 + 国名分片。跑完重开舆图即可看到。",
            "可用", true,
            async () =>
            {
                var ok = await ServerHost.EnsureAsync(SetStatus);
                if (!ok) return;
                await RunAllBakes(SetStatus);
            }));

        Cards.Children.Add(Card(
            "舆图",
            "启动 Godot 阅览器（会自动先构建）。看地块、边界、河流的实际渲染。",
            "可用", true,
            async () =>
            {
                await Task.Run(() => MapLauncher.Launch(SetStatus));
                SetStatus("已请求启动舆图（首次构建约 10 s）");
            }));
    }

    private static async Task RunAllBakes(Action<string> log)
    {
        await ServerHost.RunBakeAsync("dist", log);
        await ServerHost.RunBakeAsync("owners", log);
        await ServerHost.RunBakeAsync("linenetwork", log);   // 线网络（国界/地块细线/海岸/湖岸，归属变了要重提）
        await ServerHost.RunBakeAsync("terrain", log);   // 改了地形（山地斜线）就得重烘这张贴图
        await ServerHost.RunBakeAsync("surface", log);   // 地表类别图（纸面颗粒按它选强度）
        await ServerHost.RunBakeAsync("parts", log);     // 国名分片：按像素连通块重算锚点
    }

    private Border Card(string title, string desc, string badge, bool enabled, Func<Task>? onClick)
    {
        var panel = new StackPanel();
        var head = new DockPanel();
        var t = new TextBlock { Text = title };
        t.SetResourceReference(StyleProperty, "CardTitle");
        var b = new Border { Background = (Brush)new BrushConverter().ConvertFrom("#EADDC0")!, CornerRadius = new CornerRadius(8), Padding = new Thickness(6, 0, 6, 0), VerticalAlignment = VerticalAlignment.Top };
        b.Child = new TextBlock { Text = badge, FontSize = 11, Foreground = (Brush)new BrushConverter().ConvertFrom("#8A7350")! };
        DockPanel.SetDock(b, Dock.Right);
        head.Children.Add(b);
        head.Children.Add(t);
        panel.Children.Add(head);
        var d = new TextBlock { Text = desc };
        d.SetResourceReference(StyleProperty, "CardDesc");
        panel.Children.Add(d);

        var btn = new Button { Content = panel, IsEnabled = enabled, Margin = new Thickness(0, 0, 0, 0), HorizontalAlignment = HorizontalAlignment.Stretch };
        btn.SetResourceReference(StyleProperty, "Card");
        if (onClick != null)
            btn.Click += async (_, _) =>
            {
                try { await onClick(); }
                catch (Exception ex) { SetStatus("出错：" + ex.Message); }
            };
        // 卡片放在一个圆角容器里，交给 WrapPanel 排版
        return new Border { Child = btn, Margin = new Thickness(0, 0, 12, 12) };
    }

    private void OpenEditor(string path)
    {
        // 每个编辑器一个独立窗口：可以同时开着地块/归属/国家
        var url = ServerHost.Url(path);
        if (_editors.TryGetValue(path, out var open) && open.IsVisible)
        {
            open.Activate();
            return;
        }
        var win = new EditorWindow(url, _repo) { Owner = this };
        _editors[path] = win;
        win.Closed += (_, _) => _editors.Remove(path);
        win.Show();
        SetStatus("已打开 " + url);
    }

    protected override void OnClosed(EventArgs e)
    {
        foreach (var w in _editors.Values.ToArray()) w.Close();
        base.OnClosed(e);
    }
}
