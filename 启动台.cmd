@echo off
setlocal
cd /d "%~dp0"
set DOTNET_CLI_UI_LANGUAGE=en

rem NOTE: keep this file pure ASCII. cmd.exe reads .cmd in the OEM codepage (GBK),
rem so UTF-8 Chinese comments get split into bogus commands and the script dies early.

rem Already running: just bring it to front (no kill, no rebuild).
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
  pause
  exit /b 1
)

echo [2/2] starting launcher...
start "" "src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"

endlocal
