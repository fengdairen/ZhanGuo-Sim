@echo off
setlocal
cd /d "%~dp0"

rem Repair the broken http/https handler.
rem State on 2026-11-29:
rem   UserChoice -> FirefoxURL-F5C03364E3C153A5 (http and https)
rem   but that ProgId exists in neither HKCU nor HKLM (Firefox was removed),
rem   so every "open link" silently does nothing.
rem This creates HKCU\Software\Classes\<ProgId>\shell\open\command -> Edge (per-user).
rem Reversible: run the restore .cmd next to this file.
rem Needs administrator only because HKCU\Software\Classes writes are blocked for normal processes here.

net session >nul 2>&1
if errorlevel 1 (
  echo.
  echo Need administrator. Right-click this file and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)

set "PROGID=FirefoxURL-F5C03364E3C153A5"
set "KEY=HKCU\Software\Classes\%PROGID%\shell\open\command"
set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo Edge not found in the usual two locations. Abort.
  pause
  exit /b 1
)

echo.
echo   ProgId : %PROGID%
echo   Edge   : %EDGE%
echo.

echo Current state:
reg query "%KEY%" /ve >nul 2>&1
if errorlevel 1 (
  echo   key not present - this is why links do nothing
) else (
  reg query "%KEY%" /ve
  reg query "%KEY%" /ve > "%USERPROFILE%\zhanhuo-browser-assoc-backup.txt" 2>&1
  echo   saved to %USERPROFILE%\zhanhuo-browser-assoc-backup.txt
)
echo.

echo Writing new command ...
reg add "%KEY%" /ve /t REG_SZ /d "\"%EDGE%\" --single-argument \"%%1\"" /f >nul
if errorlevel 1 (
  echo FAILED to write registry.
  pause
  exit /b 1
)

echo New value:
reg query "%KEY%" /ve
echo.
echo Expected:  "%EDGE%" --single-argument "%%1"
echo.
echo Done. Test: click any web action in the launcher, or any http link.
echo Rollback: run the restore .cmd (same folder), as administrator.
echo.
pause
