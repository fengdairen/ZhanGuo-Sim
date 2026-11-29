"""Rewrite the three .cmd files with CRLF + pure ASCII.

Why: the `write` tool writes LF. cmd.exe expects CRLF; LF-only files get mis-parsed
(we saw lines split into fragments like "Repair"/"RL-F5C03364E3C153A5").
ASCII-only keeps us out of the OEM-codepage trap as well.
"""

from pathlib import Path

LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0"

rem Keep dotnet away from %USERPROFILE%: in restricted environments MSBuild cannot
rem create its temp dir under %LOCALAPPDATA%. Everything goes into .cache instead.
set "DOTNET_CLI_HOME=%~dp0.cache\dotnet"
set "NUGET_PACKAGES=%~dp0.nuget\packages"
set "TEMP=%~dp0.cache\temp"
set "TMP=%~dp0.cache\temp"
set DOTNET_CLI_UI_LANGUAGE=en
if not exist "%~dp0.cache\temp" mkdir "%~dp0.cache\temp"

rem Already running: only bring it to front (no kill, no rebuild).
rem After changing code run:  %~nx0 /rebuild
tasklist /FI "IMAGENAME eq ZhanGuo.Launcher.exe" 2>nul | find /I "ZhanGuo.Launcher.exe" >nul
if not errorlevel 1 (
  if /I not "%~1"=="/rebuild" (
    echo Launcher is already running - bringing it to front.
    echo To rebuild after code changes run:  %~nx0 /rebuild
    start "" "src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"
    exit /b 0
  )
  echo [0/2] closing running launcher...
  taskkill /IM ZhanGuo.Launcher.exe /F >nul 2>&1
  timeout /t 1 /nobreak >nul
)

echo [1/2] dotnet build src\ZhanGuo.Launcher -c Debug
dotnet build src\ZhanGuo.Launcher -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - fix the errors above, then run this file again.
  echo If the launcher window is still open, close it first.
  echo An elevated instance cannot be killed by this script.
  pause
  exit /b 1
)

echo [2/2] starting launcher...
start "" "src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"

endlocal
"""

REPAIR = r"""@echo off
setlocal
cd /d "%~dp0"

rem Repair the broken http/https handler.
rem State on 2026-11-29:
rem   UserChoice -> FirefoxURL-F5C03364E3C153A5 (http and https)
rem   but that ProgId exists in neither HKCU nor HKLM (Firefox was removed),
rem   so every "open link" silently does nothing.
rem This creates HKCU\Software\Classes\<ProgId>\shell\open\command -> Edge (per-user).
rem Reversible: run the restore .cmd next to this file.
rem Needs administrator only because HKCU\Software\Classes writes are blocked for normal processes here.

net session >nul 2>&1
if errorlevel 1 (
  echo.
  echo Need administrator. Right-click this file and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)

set "PROGID=FirefoxURL-F5C03364E3C153A5"
set "KEY=HKCU\Software\Classes\%PROGID%\shell\open\command"
set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo Edge not found in the usual two locations. Abort.
  pause
  exit /b 1
)

echo.
echo   ProgId : %PROGID%
echo   Edge   : %EDGE%
echo.

echo Current state:
reg query "%KEY%" /ve >nul 2>&1
if errorlevel 1 (
  echo   key not present - this is why links do nothing
) else (
  reg query "%KEY%" /ve
  reg query "%KEY%" /ve > "%USERPROFILE%\zhanhuo-browser-assoc-backup.txt" 2>&1
  echo   saved to %USERPROFILE%\zhanhuo-browser-assoc-backup.txt
)
echo.

echo Writing new command ...
reg add "%KEY%" /ve /t REG_SZ /d "\"%EDGE%\" --single-argument \"%%1\"" /f >nul
if errorlevel 1 (
  echo FAILED to write registry.
  pause
  exit /b 1
)

echo New value:
reg query "%KEY%" /ve
echo.
echo Expected:  "%EDGE%" --single-argument "%%1"
echo.
echo Done. Test: click any web action in the launcher, or any http link.
echo Rollback: run the restore .cmd (same folder), as administrator.
echo.
pause
"""

RESTORE = r"""@echo off
setlocal
cd /d "%~dp0"

net session >nul 2>&1
if errorlevel 1 (
  echo Need administrator. Right-click this file and choose "Run as administrator".
  pause
  exit /b 1
)

set "PROGID=FirefoxURL-F5C03364E3C153A5"
echo Removing per-user override: HKCU\Software\Classes\%PROGID%
reg delete "HKCU\Software\Classes\%PROGID%" /f
echo.
echo Done. The http handler falls back to the machine-wide setting again.
echo Backup of the old command (if any): %USERPROFILE%\zhanhuo-browser-assoc-backup.txt
pause
"""

ROOT = Path(__file__).resolve().parents[2]
for name, text in [
    ("启动台.cmd", LAUNCHER),
    ("修复浏览器关联.cmd", REPAIR),
    ("修正浏览器关联-还原.cmd", RESTORE),
]:
    path = ROOT / name
    body = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(body.encode("ascii"))
    raw = path.read_bytes()
    print(f"{name}: {len(raw)} bytes, crlf={raw.count(b'\r\n')}, lf={raw.count(b'\n')}, "
          f"non-ascii={sum(1 for b in raw if b > 127)}")
