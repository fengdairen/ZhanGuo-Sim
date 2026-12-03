using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace ZhanGuo.Lords;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        if (e.Args.Contains("--selftest"))
        {
            var repo = Repo.Locate();
            var lines = new List<string>
            {
                $"repo={repo}",
                $"python={Repo.Python()}",
                $"pythonExists={File.Exists(Repo.Python())}",
                $"web={ServerHost.BaseUrl}",
                $"webRunning={ServerHost.Ping()}",
            };
            var outFile = Path.Combine(repo, "工程", ".cache", "lords_selftest.txt");
            Directory.CreateDirectory(Path.GetDirectoryName(outFile)!);
            File.WriteAllLines(outFile, lines);
            Shutdown(0);
            return;
        }

        var win = new MainWindow();
        MainWindow = win;

        var shot = e.Args.FirstOrDefault(a => a.StartsWith("--screenshot="));
        if (shot != null)
        {
            var path = shot["--screenshot=".Length..];
            win.WindowStartupLocation = WindowStartupLocation.Manual;
            win.Left = -20000;
            win.Top = -20000;
            win.Show();
            win.Dispatcher.InvokeAsync(() =>
            {
                try
                {
                    var w = (int)win.ActualWidth;
                    var h = (int)win.ActualHeight;
                    var rtb = new RenderTargetBitmap(Math.Max(w, 1), Math.Max(h, 1), 96, 96, PixelFormats.Pbgra32);
                    rtb.Render(win);
                    var enc = new PngBitmapEncoder();
                    enc.Frames.Add(BitmapFrame.Create(rtb));
                    Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
                    using var fs = File.Create(path);
                    enc.Save(fs);
                }
                catch (Exception ex)
                {
                    File.WriteAllText(path + ".err.txt", ex.ToString());
                }
                Shutdown(0);
            }, DispatcherPriority.ApplicationIdle);
            return;
        }

        win.Show();
    }
}
