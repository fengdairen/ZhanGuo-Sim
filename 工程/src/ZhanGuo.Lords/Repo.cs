using System.IO;

namespace ZhanGuo.Lords;

/// <summary>从 exe 所在目录向上找仓库根（含 AGENTS.md 与 src/），支持 ZHANGUO_REPO 覆盖。</summary>
public static class Repo
{
    public static string Locate()
    {
        var env = Environment.GetEnvironmentVariable("ZHANGUO_REPO");
        if (!string.IsNullOrWhiteSpace(env) && Directory.Exists(env)) return Path.GetFullPath(env);

        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        for (var i = 0; i < 10 && dir != null; i++, dir = dir.Parent)
        {
            if (File.Exists(Path.Combine(dir.FullName, "AGENTS.md"))
                && Directory.Exists(Path.Combine(dir.FullName, "工程", "src")))
                return dir.FullName;
        }
        return Directory.GetCurrentDirectory();
    }

    /// <summary>工作区自带的 Python（有 Pillow/numpy），找不到再退回 PATH 上的 python。</summary>
    public static string Python()
    {
        var bundled = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            @".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe");
        return File.Exists(bundled) ? bundled : "python";
    }
}
