@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

rem Prefer workspace-bundled Python; fall back to PATH.
set "PY=%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo === 1/2  sync data snapshot ===
"%PY%" tools\pipeline\sync_game_data.py
if errorlevel 1 goto failed

echo.
echo === 2/2  bake nation ID + borders ===
"%PY%" tools\pipeline\bake_map.py
if errorlevel 1 goto failed

echo.
echo ============================================================
echo  OK  src\ZhanGuo.Game\assets\map
echo      then run the map viewer cmd
echo ============================================================
pause
exit /b 0

:failed
echo.
echo ERROR: bake failed. See tools\_game_sync.log / tools\_map_bake.log
pause
exit /b 1
