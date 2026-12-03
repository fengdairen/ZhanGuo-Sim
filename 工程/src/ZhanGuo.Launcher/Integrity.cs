using System.Runtime.InteropServices;

namespace ZhanGuo.Launcher;

/// <summary>
/// 读当前进程的完整性级别（Mandatory Label）。
/// 本机实测：DSH 环境给的是 Low（S-1-16-4096），而 Edge 是 Medium。
/// Windows 禁止低完整性进程把 URL / 窗口消息交给中完整性进程，
/// 于是 Edge 会误报"现有实例正在以提升的权限运行"。
/// Godot、Python、dotnet 不受影响，只有浏览器交接与"再拉起一个浏览器"会失败。
/// </summary>
public static class Integrity
{
    public enum Level
    {
        Unknown = 0,
        Untrusted = 1,
        Low = 2,
        Medium = 3,
        High = 4,
        System = 5,
    }

    public static Level Current()
    {
        try
        {
            return ReadLevel();
        }
        catch
        {
            return Level.Unknown;
        }
    }

    public static bool IsRestricted => Current() < Level.Medium;

    public static string Describe()
    {
        var lv = Current();
        var name = lv switch
        {
            Level.Low => "Low",
            Level.Medium => "Medium",
            Level.High => "High (elevated)",
            Level.System => "System",
            Level.Untrusted => "Untrusted",
            _ => "Unknown",
        };
        return IsRestricted ? $"{name}（受限：浏览器交接不可用）" : name;
    }

    private const int TokenIntegrityLevel = 25;

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool GetTokenInformation(IntPtr token, int infoClass, IntPtr info, int length,
        out int returnLength);

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();

    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);

    [DllImport("advapi32.dll")]
    private static extern IntPtr GetSidSubAuthority(IntPtr sid, int index);

    [DllImport("advapi32.dll")]
    private static extern IntPtr GetSidSubAuthorityCount(IntPtr sid);

    private static Level ReadLevel()
    {
        if (!OpenProcessToken(GetCurrentProcess(), 0x0008, out var token)) return Level.Unknown;   // TOKEN_QUERY
        try
        {
            // TOKEN_MANDATORY_LABEL = SID_AND_ATTRIBUTES(SID*, DWORD) = 16 bytes on x64
            var size = 64;
            var buffer = Marshal.AllocHGlobal(size);
            try
            {
                if (!GetTokenInformation(token, TokenIntegrityLevel, buffer, size, out _)) return Level.Unknown;
                var sid = Marshal.ReadIntPtr(buffer);          // Label.Sid
                if (sid == IntPtr.Zero) return Level.Unknown;
                var count = Marshal.ReadByte(GetSidSubAuthorityCount(sid));
                if (count == 0) return Level.Unknown;
                var ridPtr = GetSidSubAuthority(sid, count - 1);
                var rid = (uint)Marshal.ReadInt32(ridPtr);
                return rid switch
                {
                    >= 0x4000 => Level.System,
                    >= 0x3000 => Level.High,
                    >= 0x2000 => Level.Medium,
                    >= 0x1000 => Level.Low,
                    _ => Level.Untrusted,
                };
            }
            finally
            {
                Marshal.FreeHGlobal(buffer);
            }
        }
        finally
        {
            CloseHandle(token);
        }
    }
}
