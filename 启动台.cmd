@echo off
setlocal
cd /d "%~dp0"

rem Keep dotnet away from %USERPROFILE%: in restricted environments MSBuild cannot
rem create its temp dir under %LOCALAPPDATA%. Everything goes into .cache instead.
set "DOTNET_CLI_HOME=%~dp0工程\.cache\dotnet"
set "NUGET_PACKAGES=%~dp0工程\.nuget\packages"
set "TEMP=%~dp0工程\.cache\temp"
set "TMP=%~dp0工程\.cache\temp"
set DOTNET_CLI_UI_LANGUAGE=en
if not exist "%~dp0工程\.cache\temp" mkdir "%~dp0工程\.cache\temp"

rem Already running: only bring it to front (no kill, no rebuild).
rem After changing code run:  %~nx0 /rebuild
tasklist /FI "IMAGENAME eq ZhanGuo.Launcher.exe" 2>nul | find /I "ZhanGuo.Launcher.exe" >nul
if not errorlevel 1 (
  if /I not "%~1"=="/rebuild" (
    echo Launcher is already running - bringing it to front.
    echo To rebuild after code changes run:  %~nx0 /rebuild
    start "" "工程\src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"
    exit /b 0
  )
  echo [0/2] closing running launcher...
  taskkill /IM ZhanGuo.Launcher.exe /F >nul 2>&1
  timeout /t 1 /nobreak >nul
)

echo [1/2] dotnet build 工程\src\ZhanGuo.Launcher -c Debug
dotnet build 工程\src\ZhanGuo.Launcher -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - fix the errors above, then run this file again.
  echo If the launcher window is still open, close it first.
  echo An elevated instance cannot be killed by this script.
  pause
  exit /b 1
)

echo [2/2] starting launcher...
start "" "工程\src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"

endlocal
