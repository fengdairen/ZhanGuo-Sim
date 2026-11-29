@echo off
setlocal
cd /d "%~dp0"

rem Repair the broken http/https handler on this machine.
rem Current state: UserChoice -> FirefoxURL-F5C03364E3C153A5 -> "E:\huohu\firefox.exe" (file missing),
rem so every "open link" silently does nothing.
rem This script rewrites that ProgId's open command to Microsoft Edge (per-user, reversible).
rem Requires administrator only because writing HKCU\Software\Classes is blocked for normal processes here.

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
echo Current command:
reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve 2>nul
echo.
echo Backing up to  %%USERPROFILE%%\zhanhuo-browser-assoc-backup.txt ...
reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve > "%USERPROFILE%\zhanhuo-browser-assoc-backup.txt" 2>&1

echo Writing new command ...
reg add "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve /t REG_SZ /d "\"%EDGE%\" --single-argument \"%%1\"" /f >nul
if errorlevel 1 (
  echo FAILED to write registry.
  pause
  exit /b 1
)

echo New command:
reg query "HKCU\Software\Classes\%PROGID%\shell\open\command" /ve
echo.
echo Done. Open any http link (or click a web action in the launcher) to test.
echo Rollback: run  修正浏览器关联-还原.cmd
echo.
pause
