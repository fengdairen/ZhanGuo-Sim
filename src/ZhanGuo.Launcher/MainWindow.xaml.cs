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
        RefreshStatus();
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

    private async Task RunAsync(LauncherAction action, Button button)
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
