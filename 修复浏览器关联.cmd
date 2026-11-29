@echo off
setlocal
cd /d "%~dp0"

rem Repair the broken http/https handler on this machine.
rem State found on 2026-11-29:
rem   UserChoice -> FirefoxURL-F5C03364E3C153A5  (http and https both)
rem   but that ProgId does NOT exist anywhere (Firefox was removed),
rem   so every "open link" silently does nothing.
rem This script creates HKCU\Software\Classes\<ProgId>\shell\open\command -> Edge.
rem Per-user, and fully reversible with 修正浏览器关联-还原.cmd.
rem Needs administrator only because writing HKCU\Software\Classes is blocked for normal processes here.

net session >nul 2>&1
if errorlevel 1 (
  echo.
  echo Need administrator. Right-click this file and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)

set "PROGID=FirefoxURL-F5C03364E3C153A5"
set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo Edge not found in the usual two locations. Abort.
  pause
  exit /b 1
)

echo.
echo    ProgId : %PROGID%
echo    Edge   : %EDGE%
echo.

echo Current state:
reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve >nul 2>&1
if errorlevel 1 (
  echo   key not present  ^(this is exactly why links do nothing^)
) else (
  reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve
  reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve > "%USERPROFILE%\zhanhuo-browser-assoc-backup.txt" 2>&1
  echo   saved to %USERPROFILE%\zhanhuo-browser-assoc-backup.txt
)
echo.

echo Writing new command ...
reg add "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve /t REG_SZ /d "\"%EDGE%\" --single-argument \"%%1\"" /f >nul
if errorlevel 1 (
  echo FAILED to write registry.
  pause
  exit /b 1
)

echo New value:
reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve
echo.
echo Expected:  "%EDGE%" --single-argument "%%1"
echo.
echo Done. Test: click any web action in the launcher, or any http link.
echo Rollback: run 修正浏览器关联-还原.cmd  ^(as administrator^)
echo.
pause
