@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "GODOT=Godot_v4.7.2-stable_mono_win64\Godot_v4.7.2-stable_mono_win64_console.exe"
if not exist "%GODOT%" (
  echo ERROR: Godot not found: %GODOT%
  pause
  exit /b 1
)

if not exist "src\ZhanGuo.Game\assets\map\nation_id_8192.png.bin" (
  echo ERROR: baked map missing.
  echo Run  ??????.cmd  first.
  pause
  exit /b 1
)

echo Starting map viewer...
"%GODOT%" --path "%~dp0src\ZhanGuo.Game"
if errorlevel 1 (
  echo.
  echo Game exited with an error. See the log above.
  pause
)
exit /b 0
