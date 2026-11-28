@echo off
setlocal
cd /d "%~dp0"
set DOTNET_CLI_UI_LANGUAGE=en

rem 构建启动台（4 s），然后把所有入口交给它；旧的 .cmd 已归档到 tools\launcher\cmd-archive\
dotnet build src\ZhanGuo.Launcher -c Debug --nologo -v q >nul 2>&1
if errorlevel 1 (
  echo.
  echo Launcher build failed. Run this to see the errors:
  echo   dotnet build src\ZhanGuo.Launcher -c Debug
  pause
  exit /b 1
)

start "" "src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"
endlocal
