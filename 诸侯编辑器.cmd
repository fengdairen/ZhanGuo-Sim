@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem Editor shell for the pixel-era toolbox (parcel editor).
rem Keep this file pure ASCII: a Chinese path is decoded with the console code page
rem and turns into mojibake in cmd. We locate the project dir through a glob and
rem take its 8.3 short name, which is always ASCII.

set "CODE="
for /d %%I in ("%~dp0*") do (
  if exist "%%I\src\ZhanGuo.Lords\ZhanGuo.Lords.csproj" set "CODE=%%~sI"
)
if not defined CODE (
  echo.
  echo [ERROR] project dir not found - expected a folder containing src\ZhanGuo.Lords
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

tasklist /FI "IMAGENAME eq ZhanGuo.Lords.exe" 2>nul | find /I "ZhanGuo.Lords.exe" >nul
if not errorlevel 1 (
  if /I not "%~1"=="/rebuild" (
    start "" "%CODE%\src\ZhanGuo.Lords\bin\Debug\net10.0-windows\ZhanGuo.Lords.exe"
    exit /b 0
  )
  taskkill /IM ZhanGuo.Lords.exe /F >nul 2>&1
  timeout /t 1 /nobreak >nul
)

echo [1/2] dotnet build src\ZhanGuo.Lords -c Debug
dotnet build "%CODE%\src\ZhanGuo.Lords" -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - fix the errors above, then run this file again.
  pause
  exit /b 1
)

echo [2/2] starting the editor...
start "" "%CODE%\src\ZhanGuo.Lords\bin\Debug\net10.0-windows\ZhanGuo.Lords.exe"

endlocal
