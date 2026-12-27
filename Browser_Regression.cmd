@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo BLOCKED: .venv Python not found.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -B tools\b2550h_browser_launcher.py %*
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
