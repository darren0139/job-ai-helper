@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\..\.venv\Scripts\python.exe"
if not exist "%PY%" (
 echo BLOCKED: Expected main repository virtual environment.
 exit /b 1
)
"%PY%" -B tools\disposable_streamlit.py %*
exit /b %ERRORLEVEL%
