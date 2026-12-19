@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Job AI Helper - Regression Harness
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" goto missing
if not exist "tools\achievement_regression_replay.py" goto missing
set "LOGDIR=%~dp0benchmark_results\harness"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
if not exist "%LOGDIR%" goto missing
:menu
cls
echo Job AI Helper - Regression Harness
echo [1] Quick public regression
echo [2] Public native fitting
echo [3] Private frozen cohort
echo [4] Latest private cases
echo [5] Run all checks
echo [6] Harness help
echo [0] Exit
choice /c 1234560 /n /m "Select: "
if errorlevel 7 exit /b 0
if errorlevel 6 goto help
if errorlevel 5 goto all
if errorlevel 4 goto latest
if errorlevel 3 goto frozen
if errorlevel 2 goto native
if errorlevel 1 goto public
goto menu
:public
call :run public
goto finished
:native
call :run public --native
goto finished
:frozen
call :run private --packet .private-replay/frozen-cohort
goto finished
:latest
call :run private --packet .private-replay/latest-confirmed
goto finished
:help
"%PY%" -B -m tools.achievement_regression_replay --help
goto finished
:all
set "FAILED=0"
call :run public
if errorlevel 1 set "FAILED=1"
call :run public --native
if errorlevel 1 set "FAILED=1"
call :run private --packet .private-replay/frozen-cohort
if errorlevel 1 set "FAILED=1"
call :run private --packet .private-replay/latest-confirmed
if errorlevel 1 set "FAILED=1"
if "%FAILED%"=="0" (echo ALL CHECKS PASSED) else (echo ONE OR MORE CHECKS FAILED)
goto finished
:run
set "STAMP="
for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss_fff"') do set "STAMP=%%T"
if not defined STAMP set "STAMP=%RANDOM%_%RANDOM%"
set "LOG=%LOGDIR%\%STAMP%_%1.log"
echo Running: %*
echo Log: "%LOG%"
"%PY%" -B -u -m tools.achievement_regression_replay %* > "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
type "%LOG%"
if "%RC%"=="0" (echo [PASS] Exit code 0) else (echo [FAIL] Exit code %RC%)
exit /b %RC%
:finished
echo.
pause
goto menu
:missing
echo ERROR: Place this launcher in the repository root with .venv and the harness installed.
echo Ensure the log directory is writable.
pause
exit /b 1
