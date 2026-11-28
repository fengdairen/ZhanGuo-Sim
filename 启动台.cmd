@echo off
setlocal
cd /d "%~dp0"
set DOTNET_CLI_UI_LANGUAGE=en

rem 旧实例会锁住 exe：不先关掉，dotnet build 写不进去，等于一直在跑旧代码。
tasklist /FI "IMAGENAME eq ZhanGuo.Launcher.exe" 2>nul | find /I "ZhanGuo.Launcher.exe" >nul
if not errorlevel 1 (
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
