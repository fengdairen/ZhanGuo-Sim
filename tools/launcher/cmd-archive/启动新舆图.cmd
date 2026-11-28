@echo off
setlocal
cd /d "%~dp0"
set DOTNET_CLI_UI_LANGUAGE=en

echo [1/2] dotnet build src\ZhanGuo.Map -c Debug
dotnet build src\ZhanGuo.Map -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - fix the errors above, then run this file again.
  pause
  exit /b 1
)

echo [2/2] starting Godot - console window keeps the log
start "ZhanGuo.Map" "Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe" --path src\ZhanGuo.Map -- --center=6800,3700,1.0

endlocal
