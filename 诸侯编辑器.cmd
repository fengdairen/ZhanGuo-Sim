@echo off
setlocal
cd /d "%~dp0"

rem 诸侯编辑器：像素图时代的工作台。构建 + 启动。
rem 代码改过之后重跑本文件即可（会先关掉正在跑的实例）。

set "DOTNET_CLI_HOME=%~dp0工程\.cache\dotnet"
set "NUGET_PACKAGES=%~dp0工程\.nuget\packages"
set "TEMP=%~dp0工程\.cache\temp"
set "TMP=%~dp0工程\.cache\temp"
set DOTNET_CLI_UI_LANGUAGE=en
if not exist "%~dp0工程\.cache\temp" mkdir "%~dp0工程\.cache\temp"

tasklist /FI "IMAGENAME eq ZhanGuo.Lords.exe" 2>nul | find /I "ZhanGuo.Lords.exe" >nul
if not errorlevel 1 (
  if /I not "%~1"=="/rebuild" (
    start "" "工程\src\ZhanGuo.Lords\bin\Debug\net10.0-windows\ZhanGuo.Lords.exe"
    exit /b 0
  )
  taskkill /IM ZhanGuo.Lords.exe /F >nul 2>&1
  timeout /t 1 /nobreak >nul
)

echo [1/2] dotnet build 工程\src\ZhanGuo.Lords -c Debug
dotnet build 工程\src\ZhanGuo.Lords -c Debug --nologo -v q
if errorlevel 1 (
  echo.
  echo BUILD FAILED - 先修上面的报错，再跑本文件。
  pause
  exit /b 1
)

echo [2/2] starting 诸侯编辑器...
start "" "工程\src\ZhanGuo.Lords\bin\Debug\net10.0-windows\ZhanGuo.Lords.exe"

endlocal
