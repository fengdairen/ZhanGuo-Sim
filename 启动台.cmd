@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem Legacy toolbox (baking / gates / ownership console).
rem Keep this file pure ASCII - see the note in the editor script.

set "CODE="
for /d %%I in ("%~dp0*") do (
  if exist "%%I\src\ZhanGuo.Launcher\ZhanGuo.Launcher.csproj" set "CODE=%%~sI"
)
if not defined CODE (
  echo.
  echo [ERROR] project dir not found - expected a folder containing src\ZhanGuo.Launcher
  pause
  exit /b 1
)

set "DOTNET_CLI_HOME=%CODE%\.cache\dotnet"
set "NUGET_PACKAGES=%CODE%\.nuget\packages"
set "TEMP=%CODE%\.cache\temp"
set "TMP=%CODE%\.cache\temp"
set DOTNET_CLI_UI_LANGUAGE=en
set DOTNET_CLI_TELEMETRY_OPTOUT=1
if not exist "%CODE%\.cache\temp" mkdir "%CODE%\.cache\temp"

tasklist /FI "IMAGENAME eq ZhanGuo.Launcher.exe" 2>nul | find /I "ZhanGuo.Launcher.exe" >nul
if not errorlevel 1 (
  if /I not "%~1"=="/rebuild" (
    start "" "%CODE%\src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"
    exit /b 0
  )
  taskkill /IM ZhanGuo.Launcher.exe /F >nul 2>&1
  timeout /t 1 /nobreak >nul
)

echo [1/2] dotnet build src\ZhanGuo.Launcher -c Debug
dotnet build "%CODE%\src\ZhanGuo.Launcher" -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - fix the errors above, then run this file again.
  pause
  exit /b 1
)

echo [2/2] starting the toolbox...
start "" "%CODE%\src\ZhanGuo.Launcher\bin\Debug\net10.0-windows\ZhanGuo.Launcher.exe"

endlocal
