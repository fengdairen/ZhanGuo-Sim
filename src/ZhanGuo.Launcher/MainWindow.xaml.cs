using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace ZhanGuo.Launcher;

public partial class MainWindow : Window
{
    private readonly string _repo = Repo.Locate();
    private readonly List<Button> _buttons = new();
    private readonly string _logPath;
    private bool _busy;
    private readonly PipelineBoard _board = new();
    private PipelineStatus _pipe = new();

    public int ButtonCount => _buttons.Count;

    public MainWindow()
    {
        InitializeComponent();
        _logPath = System.IO.Path.Combine(_repo, ".cache", "launcher.log");
        try
        {
            System.IO.Directory.CreateDirectory(System.IO.Path.GetDirectoryName(_logPath)!);
        }
        catch
        {
            // 日志写不进去不影响使用
        }

        // 标题里带构建时间：避免"开着旧实例不知道"（本机踩过）
        var stamp = System.IO.File.GetLastWriteTime(typeof(MainWindow).Assembly.Location);
        Title = $"战国演义 · 工具台（构建 {stamp:MM-dd HH:mm}）";

        RepoText.Text = "仓库：" + _repo;
        BuildTabs();
        _board.Build(BoardPanel, OnBoardAction);
        BoardRunAllBtn.Click += async (_, _) => await RunAllSteps();
        RefreshStatus();
        RefreshBoard();
        var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        timer.Tick += (_, _) => { if (!_busy) RefreshBoard(); };
        timer.Start();
        Activated += (_, _) => RefreshBoard();
        if (Integrity.IsRestricted)
        {
            IntegrityBanner.Visibility = Visibility.Visible;
            IntegrityBanner.Text = $"⚠ 当前进程完整性：{Integrity.Describe()}"
                                   + "　浏览器交接/自动打开会失败（Godot、烘焙、编辑器服务不受影响）。"
                                   + "Windows 只允许“高→中”交接，所以点右上「以管理员身份重启」即可让浏览器能开；"
                                   + "不想提权就用「复制网址」+ Ctrl+V。";
            ElevateBtn.Visibility = Visibility.Visible;
        }
        RefreshBtn.Click += (_, _) => RefreshStatus();
        CancelBtn.Click += (_, _) =>
        {
            Runner.Cancel();
            Log("已请求中止");
        };
        Log($"工具台就绪（{stamp:MM-dd HH:mm}）。每个按钮的完整命令写在卡片下方；输出会进下面的日志。");
    }

    private static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(0x2B, 0x21, 0x18));
    private static readonly Brush Muted = new SolidColorBrush(Color.FromRgb(0x75, 0x64, 0x50));
    private static readonly Brush Line = new SolidColorBrush(Color.FromRgb(0xCD, 0xBB, 0x9A));
    private static readonly Brush Card = new SolidColorBrush(Color.FromRgb(0xFB, 0xF6, 0xEA));
    private static readonly Brush Accent = new SolidColorBrush(Color.FromRgb(0x8B, 0x2E, 0x2E));

    private void BuildTabs()
    {
        foreach (var group in Actions.Groups)
        {
            var panel = new StackPanel { Margin = new Thickness(2) };
            if (group == Actions.GroupEditors) panel.Children.Add(BuildServerBar());
            foreach (var action in Actions.All.Where(a => a.Group == group))
            {
                panel.Children.Add(BuildRow(action));
            }
            var scroll = new ScrollViewer
            {
                Content = panel,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                Padding = new Thickness(10, 10, 10, 4),
            };
            Tabs.Items.Add(new TabItem { Header = group, Content = scroll });
        }
    }

    private TextBox _urlBox = null!;

    /// <summary>编辑器页顶部的数据台地址：能选、能复制、能交给已运行的 Edge。</summary>
    private Border BuildServerBar()
    {
        _urlBox = new TextBox
        {
            Text = "http://127.0.0.1:8765/",
            IsReadOnly = true,
            FontFamily = new FontFamily("Consolas"),
            FontSize = 14,
            VerticalContentAlignment = VerticalAlignment.Center,
            Padding = new Thickness(6, 4, 6, 4),
            Background = new SolidColorBrush(Color.FromRgb(0xFF, 0xFD, 0xF7)),
            BorderBrush = Line,
        };

        var copy = new Button
        {
            Content = "复制网址",
            Margin = new Thickness(8, 0, 0, 0),
            Padding = new Thickness(12, 6, 12, 6),
        };
        copy.Click += (_, _) =>
        {
            try
            {
                Clipboard.SetText(_urlBox.Text);
                Log("已复制：" + _urlBox.Text);
            }
            catch (Exception ex)
            {
                Log("复制失败：" + ex.Message);
            }
        };

        var handoff = new Button
        {
            Content = "交给已运行的 Edge",
            Margin = new Thickness(8, 0, 0, 0),
            Padding = new Thickness(12, 6, 12, 6),
        };
        handoff.Click += (_, _) =>
        {
            Log("交给浏览器：" + _urlBox.Text);
            Browser.Handoff(_urlBox.Text, Log);
        };

        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        Grid.SetColumn(_urlBox, 0);
        Grid.SetColumn(copy, 1);
        Grid.SetColumn(handoff, 2);
        grid.Children.Add(_urlBox);
        grid.Children.Add(copy);
        grid.Children.Add(handoff);

        var stack = new StackPanel();
        stack.Children.Add(grid);
        stack.Children.Add(new TextBlock
        {
            Text = "脚本启动的 Edge 在本机渲染不出页面（实测空白），所以先自己开一个 Edge 并保持运行，再点下面的动作或「交给已运行的 Edge」；没反应就「复制网址」粘到地址栏。",
            FontSize = 12,
            Foreground = Muted,
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 6, 0, 0),
        });

        return new Border
        {
            Background = new SolidColorBrush(Color.FromRgb(0xFF, 0xF7, 0xE4)),
            BorderBrush = new SolidColorBrush(Color.FromRgb(0xE0, 0xC8, 0x9A)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(12, 10, 12, 10),
            Margin = new Thickness(0, 0, 0, 10),
            Child = stack,
        };
    }

    private Border BuildRow(LauncherAction action)
    {
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

        var text = new StackPanel();
        text.Children.Add(new TextBlock
        {
            Text = action.Name,
            FontSize = 15,
            FontWeight = FontWeights.SemiBold,
            Foreground = Ink,
        });
        text.Children.Add(new TextBlock
        {
            Text = action.Desc,
            FontSize = 12,
            Foreground = Muted,
            Margin = new Thickness(0, 2, 0, 0),
            TextWrapping = TextWrapping.Wrap,
        });
        text.Children.Add(new TextBlock
        {
            Text = action.CommandPreview,
            FontSize = 11,
            FontFamily = new FontFamily("Consolas"),
            Foreground = new SolidColorBrush(Color.FromRgb(0x8A, 0x7A, 0x62)),
            Margin = new Thickness(0, 4, 0, 0),
            TextWrapping = TextWrapping.Wrap,
        });
        Grid.SetColumn(text, 0);
        grid.Children.Add(text);

        var run = new Button
        {
            Content = action.PrimaryLabel,
            MinWidth = 74,
            VerticalAlignment = VerticalAlignment.Center,
            Background = Accent,
            Foreground = Brushes.White,
            BorderBrush = Accent,
            FontSize = 13,
            IsEnabled = !_busy,
        };
        run.Click += async (_, _) => await RunAsync(action, run);
        Grid.SetColumn(run, 1);
        grid.Children.Add(run);
        _buttons.Add(run);

        return new Border
        {
            Background = Card,
            BorderBrush = Line,
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(12, 9, 12, 9),
            Margin = new Thickness(0, 0, 0, 8),
            Child = grid,
        };
    }

    private async Task RunAsync(LauncherAction action, Button? button)
    {
        if (_busy) return;
        _busy = true;
        CancelBtn.IsEnabled = true;
        foreach (var b in _buttons) b.IsEnabled = false;
        Log("");
        Log($"=== {action.Group} / {action.Name} ===");

        // 任何网页动作都先把网址放进剪贴板：浏览器万一没起来，Ctrl+V 一次就能到
        var url = action.Steps.FirstOrDefault(s => s.Mode is StepMode.EnsureServer or StepMode.OpenUrl)?.Target;
        if (!string.IsNullOrEmpty(url))
        {
            if (_urlBox != null) _urlBox.Text = url;
            try
            {
                Clipboard.SetText(url);
                Log($"网址已复制到剪贴板：{url}");
            }
            catch
            {
                // 剪贴板被别的程序占用时会失败，不影响主流程
            }
        }

        try
        {
            await Task.Run(() => Runner.RunAsync(action.Steps, Log));
        }
        catch (Exception ex)
        {
            Log("✗ " + ex.Message);
        }
        finally
        {
            _busy = false;
            CancelBtn.IsEnabled = false;
            foreach (var b in _buttons) b.IsEnabled = true;
            RefreshStatus();
        }
    }

    private void RefreshStatus()
    {
        try
        {
            var s = StatusProbe.Run(_repo);
            StatusText.Text = $"git：{s.Git}    构建：{s.Build}    烘焙：{s.Bake}    Python：{s.Python}";
        }
        catch (Exception ex)
        {
            StatusText.Text = "状态读取失败：" + ex.Message;
        }
    }

    private void RefreshBoard()
    {
        _pipe = PipelineStatus.Load(_repo);
        _board.Update(_pipe);
    }

    private async void OnBoardAction(string key)
    {
        try { await OnBoardActionCore(key); }
        catch (Exception ex) { Log("✗ " + ex.Message); }
    }

    private async Task OnBoardActionCore(string key)
    {
        switch (key)
        {
            case "border_editor":
                await RunAsync(FindAction("边界 / 地块编辑器"), null);
                break;
            case "parcel_owners":
                await RunAsync(FindAction("地块归属控制台"), null);
                break;
            case "id":
                await RunAsync(FindAction("只重建 ID 图 + 一地一色"), null);
                RefreshBoard();
                break;
            case "dist":
                await RunAsync(FindAction("只重建距离场（含 G1'）"), null);
                RefreshBoard();
                break;
            case "owners":
                await RunAsync(FindAction("同步归属到运行时（控制台 → 游戏）"), null);
                RefreshBoard();
                break;
            case "run":
                await RunAsync(FindAction("构建 + 启动（Debug）"), null);
                break;
        }
    }

    private async Task RunAllSteps()
    {
        try
        {
            // 顺序不能错：边界掩码要读 derive 写出的 assets 归属表/国色，
            // 所以必须是 ID → 距离场 → 归属 → 边界
            foreach (var name in new[] { "只重建 ID 图 + 一地一色", "只重建距离场（含 G1'）",
                                         "同步归属到运行时（控制台 → 游戏）", "重建国名锚点", "重建边界掩码", "重建山地斜线" })
            {
                await RunAsync(FindAction(name), null);
                RefreshBoard();
            }
            Log("资产已全部更新：Godot 需要重启才会读到新贴图");
        }
        catch (Exception ex)
        {
            Log("✗ 全部跑一遍失败：" + ex.Message);
        }
    }

    private static LauncherAction FindAction(string name) =>
        Actions.All.FirstOrDefault(a => a.Name == name)
        ?? throw new InvalidOperationException($"找不到动作「{name}」（改名了？）");

    private void OnElevateRestart(object sender, RoutedEventArgs e)
    {
        try
        {
            var exe = Environment.ProcessPath ?? typeof(MainWindow).Assembly.Location;
            Process.Start(new ProcessStartInfo
            {
                FileName = exe,
                UseShellExecute = true,
                Verb = "runas",
                WorkingDirectory = _repo,
                ArgumentList = { "--new" },   // 绕过单实例：本进程随后就退出
            });
            Log("已请求以管理员身份重启；UAC 点“是”后新窗口会以 High 完整性运行，浏览器交接可用");
            Application.Current.Shutdown();
        }
        catch (Exception ex)
        {
            Log("提权重启失败：" + ex.Message);
        }
    }

    private void OnClearLog(object sender, RoutedEventArgs e) => LogBox.Clear();

    /// <summary>任意线程可调；UI 线程直接写，后台线程走 Dispatcher。同时落盘到 .cache/launcher.log。</summary>
    private void Log(string line)
    {
        if (!Dispatcher.CheckAccess())
        {
            Dispatcher.BeginInvoke(() => Log(line));
            return;
        }
        var text = $"[{DateTime.Now:HH:mm:ss}] {line}{Environment.NewLine}";
        LogBox.AppendText(text);
        LogBox.ScrollToEnd();
        try
        {
            System.IO.File.AppendAllText(_logPath, text);
        }
        catch
        {
            // 日志文件写不进去就算了
        }
    }
}
