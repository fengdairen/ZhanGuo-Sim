@echo off
setlocal
cd /d "%~dp0"

net session >nul 2>&1
if errorlevel 1 (
  echo Need administrator. Right-click this file and choose "Run as administrator".
  pause
  exit /b 1
)

set "PROGID=FirefoxURL-F5C03364E3C153A5"
echo Removing per-user override: HKCU\Software\Classes\%PROGID%
reg delete "HKCU\Software\Classes\%PROGID%" /f
echo.
echo Done. The http handler falls back to the machine-wide setting again.
echo Backup of the old command (if any): %USERPROFILE%\zhanhuo-browser-assoc-backup.txt
pause
