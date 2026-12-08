@echo off
rem PromptGuard launcher for cmd / PowerShell (bin\promptguard doctor, ...).
rem Hooks do not use this file: they call the Python interpreter directly.
setlocal
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 "%~dp0promptguard" %*
) else (
  python "%~dp0promptguard" %*
)
exit /b %ERRORLEVEL%
