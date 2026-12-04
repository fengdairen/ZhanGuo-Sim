<#
.SYNOPSIS
  把《战国演义 · 舆图》(ZhanGuo.Map) 打包成**单个 exe**：pck 与 .NET 程序集全部内嵌，目标机不用装 .NET。

.DESCRIPTION
  实现方式（Godot 官方口径，PR #76305）：
    binary_format/embed_pck=1        → pck 追加进 exe 尾部
    dotnet/embed_build_outputs=1     → 自包含 publish 的输出打进 pck，运行时解压到 %LOCALAPPDATA%
  两者同时开，导出目录里就只有一个 exe。

  这条链上有五个坑，脚本都替你绕开了：
    1. 导出模板只认 %APPDATA%\Godot\export_templates；沙箱里 %APPDATA% 不可写，
       所以把 APPDATA 重定向到 工程\.cache\godot-user，并预先把模板复制过去（约 204 MB）。
    2. Godot 调 dotnet publish 时带 BuildLogger，日志写在 %APPDATA%\Godot\mono\build_logs；
       该目录不可写会直接 MSB1029 失败——所以必须重定向 APPDATA（同 1）。
    3. Godot 4.7 强制 `--self-contained true`，要 3 个 runtime pack（见 $Packs）。
       本机 nuget.org 不可达，只能从 工程\.cache\nuget-local 离线供给。
    4. 运行时读的 .csv 会被 Godot 当「翻译表」导入，源文件不进 pck → 已统一改成 .txt。
       非资源文件（.bin/.txt/.json）靠 preset 的 include_filter 进包。
    5. embed_build_outputs 的 exe 首次运行会把 ~83 MB 程序集解压到
       %LOCALAPPDATA%\data_ZhanGuo.Map_windows_x86_64，所以冒烟测试要把 LOCALAPPDATA 指到可写处。

.PARAMETER Out
  输出路径，默认 工程\build\release\战国演义-舆图.exe

.PARAMETER Console
  保留控制台窗口（debug/export_console_wrapper=1），便于看启动日志；跑完恢复为 0。

.PARAMETER SkipSmoke
  跳过 --map-smoke 验证（会清空解压目录后真跑一次）。

.EXAMPLE
  pwsh 工程\tools\build\export_map_exe.ps1
#>
param(
    [string]$Out = "",
    [switch]$Console,
    [switch]$SkipSmoke
)

$ErrorActionPreference = 'Stop'

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$proj = Join-Path $repo '工程\src\ZhanGuo.Map'
$preset = Join-Path $proj 'export_presets.cfg'
$godot = Join-Path $repo '工程\Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe'
$build = Join-Path $repo '工程\build'
$godotData = Join-Path $repo '工程\.cache\godot-user'
$localAppData = Join-Path $repo '工程\.cache\localappdata'
$feed = Join-Path $repo '工程\.cache\nuget-local'
if (-not $Out) { $Out = Join-Path $build 'release\战国演义-舆图.exe' }

$Packs = @(
    'microsoft.netcore.app.runtime.win-x64.10.0.13.nupkg',
    'microsoft.windowsdesktop.app.runtime.win-x64.10.0.13.nupkg',
    'microsoft.aspnetcore.app.runtime.win-x64.10.0.13.nupkg'
)

function Step($msg) { Write-Host "[打包] $msg" -ForegroundColor Cyan }

# PowerShell 5.1 会把原生命令的 stderr 当异常（Godot 每次都往 stderr 写一条证书库噪声），
# 所以调外部程序时不许 Stop。
function Invoke-Native([string]$Exe, [string[]]$CmdArgs, [string]$Log = '') {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($Log) { & $Exe @CmdArgs *>&1 | Out-File $Log -Encoding utf8 }
        else { & $Exe @CmdArgs *>&1 | Out-Null }
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
}

# ---------------------------------------------------------------- 前置检查
if (-not (Test-Path $godot)) { throw "找不到 Godot：$godot" }

$missing = $Packs | Where-Object { -not (Test-Path (Join-Path $feed $_)) }
if ($missing) {
    throw @"
缺少自包含 publish 要的 runtime pack（10.0.13 / win-x64），把它们放进：
  $feed
缺：
$($missing | ForEach-Object { "  - $_" } | Out-String)
下载（浏览器打开即下）：
  https://www.nuget.org/api/v2/package/Microsoft.NETCore.App.Runtime.win-x64/10.0.13
  https://www.nuget.org/api/v2/package/Microsoft.WindowsDesktop.App.Runtime.win-x64/10.0.13
  https://www.nuget.org/api/v2/package/Microsoft.AspNetCore.App.Runtime.win-x64/10.0.13
"@
}

# 导出模板：真实 APPDATA（ApplicationData 永远是真路径，不受环境变量重定向影响）
$realTemplates = Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Godot\export_templates'
if (-not (Test-Path $realTemplates)) { throw "没装导出模板：$realTemplates" }
$tpl = Get-ChildItem $realTemplates -Directory | Where-Object { $_.Name -like '*.mono' } |
    Sort-Object Name -Descending | Select-Object -First 1
if (-not $tpl) { throw "没装 mono 版导出模板（$realTemplates 下没有 *.mono 目录）" }
$templateVersion = $tpl.Name
$localTemplates = Join-Path $godotData "Godot\export_templates\$templateVersion"
if (-not (Test-Path $localTemplates)) {
    Step "复制导出模板 $templateVersion → 工程\.cache\godot-user（一次性，约 204 MB）"
    New-Item -ItemType Directory -Force (Split-Path $localTemplates) | Out-Null
    Copy-Item $tpl.FullName $localTemplates -Recurse -Force
}

New-Item -ItemType Directory -Force $localAppData, (Split-Path $Out) | Out-Null

# ---------------------------------------------------------------- 环境
$env:APPDATA = $godotData
$env:LOCALAPPDATA = $localAppData
$env:DOTNET_CLI_HOME = Join-Path $repo '工程\.cache\dotnet'
$env:NUGET_PACKAGES = Join-Path $repo '工程\.nuget\packages'
$env:DOTNET_CLI_UI_LANGUAGE = 'en'
$env:DOTNET_NOLOGO = '1'

# 目标 exe 被占用会导致末尾「重命名临时文件」失败
Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($Out)) -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Host "[打包] 结束占用进程 $($_.Id)"; Stop-Process -Id $_.Id -Force }
Start-Sleep -Milliseconds 300
Remove-Item $Out -Force -ErrorAction SilentlyContinue

# ---------------------------------------------------------------- 导出
# 注意：必须写「无 BOM」的 UTF-8。PowerShell 5.1 的 Set-Content -Encoding utf8 会加 BOM，
# Godot 的 ConfigFile 会把 BOM 读进第一节名，报「Invalid export preset name」。
function Write-Utf8NoBom([string]$Path, [string]$Text) {
    [IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false)))
}

$originalPreset = Get-Content $preset -Raw -Encoding utf8
$wantConsole = if ($Console) { '1' } else { '0' }
$patched = $originalPreset -replace 'debug/export_console_wrapper=\d', "debug/export_console_wrapper=$wantConsole"
Write-Utf8NoBom $preset $patched

try {
    Step "导出 $Out"
    $log = Join-Path $build 'export.log'
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $code = Invoke-Native $godot @('--headless', '--path', $proj,
        '--export-release', 'Windows Desktop', $Out) $log
    $sw.Stop()
    if ($code -ne 0) { throw "导出失败（exit $code），看 $log" }

    # Godot 的 .NET publish 失败时只 WARNING，照样产出一个没程序集的空壳 exe —— 必须自己查
    $files = Get-ChildItem (Split-Path $Out) -File
    if ($files.Count -ne 1) {
        throw "产物不止一个文件（$($files.Count) 个）：$($files.Name -join ', ')。embed_pck / embed_build_outputs 没生效？"
    }
    $sizeMb = [math]::Round((Get-Item $Out).Length / 1MB, 1)
    Step "产物 $sizeMb MB，用时 $([int]$sw.Elapsed.TotalSeconds)s"
    if ($sizeMb -lt 180) {
        throw "exe 只有 $sizeMb MB，偏小：多半 publish 又没成功（自包含运行时没进去），查 $log"
    }
} finally {
    Write-Utf8NoBom $preset $originalPreset
}

# ---------------------------------------------------------------- 验证
if (-not $SkipSmoke) {
    $extract = Join-Path $localAppData 'data_ZhanGuo.Map_windows_x86_64'
    Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
    Step '冒烟：清空解压目录后真跑一次 --map-smoke'
    $code = Invoke-Native $Out @('--headless', '--quit-after', '8000', '--', '--map-smoke')
    if ($code -ne 0) { throw "冒烟失败（exit $code）：地图文件或程序集没进包" }
    $n = (Get-ChildItem $extract -Recurse -File -ErrorAction SilentlyContinue).Count
    if (-not $n) { throw '冒烟退出 0，但没找到解压出来的 .NET 程序集，结论不可信' }
    Step "冒烟通过：解压 $n 个文件到 %LOCALAPPDATA%\data_ZhanGuo.Map_windows_x86_64"
}

Write-Host ""
Write-Host "完成：$Out" -ForegroundColor Green
Write-Host "单文件，自带 .NET 运行时；首次运行会把约 83 MB 程序集解压到 %LOCALAPPDATA%\data_ZhanGuo.Map_windows_x86_64（之后复用）。" -ForegroundColor DarkGray
