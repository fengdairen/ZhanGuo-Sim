using System.Diagnostics;
using System.IO;
using System.Windows;
using Microsoft.Web.WebView2.Core;

namespace ZhanGuo.Lords;

public partial class EditorWindow : Window
{
    private readonly string _repo;
    private string _url;
    private bool _ready;

    public EditorWindow(string url, string repo)
    {
        InitializeComponent();
        _url = url;
        _repo = repo;
        UrlText.Text = url;
        Loaded += async (_, _) => await InitAsync();
    }

    public void Navigate(string url)
    {
        _url = url;
        UrlText.Text = url;
        if (_ready) Web.Source = new Uri(url);
    }

    private async Task InitAsync()
    {
        try
        {
            // 用户数据目录放在仓库 .cache/ 下：不写系统目录，也方便清理
            var dataDir = Path.Combine(_repo, "工程", ".cache", "webview2");
            Directory.CreateDirectory(dataDir);
            var env = await CoreWebView2Environment.CreateAsync(null, dataDir);
            await Web.EnsureCoreWebView2Async(env);

            var s = Web.CoreWebView2.Settings;
            s.AreDefaultContextMenusEnabled = false;
            s.IsStatusBarEnabled = false;
            s.AreDevToolsEnabled = true;
            s.IsZoomControlEnabled = true;

            // 编辑器里按 Ctrl+S 存盘、F5 刷新这类快捷键，由页面自己处理
            Web.CoreWebView2.Settings.AreBrowserAcceleratorKeysEnabled = false;

            Web.Visibility = Visibility.Visible;
            Fallback.Visibility = Visibility.Collapsed;
            Web.CoreWebView2.Navigate(_url);
            _ready = true;
        }
        catch (Exception ex)
        {
            Fallback.Text = "内嵌浏览器起不来：" + ex.Message +
                            "\n\n可以点右上角「用浏览器打开」继续用。";
        }
    }

    private void OnReload(object sender, RoutedEventArgs e)
    {
        if (_ready) Web.Reload();
    }

    private void OnOpenBrowser(object sender, RoutedEventArgs e)
    {
        try
        {
            Process.Start(new ProcessStartInfo(_url) { UseShellExecute = true });
        }
        catch (Exception ex)
        {
            Clipboard.SetText(_url);
            MessageBox.Show(this, "系统浏览器打不开，网址已复制：\n" + _url + "\n\n" + ex.Message);
        }
    }
}
