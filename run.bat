@echo off
setlocal EnableExtensions
cd /d "%~dp0"

:: Prevent global/user Python env vars from hijacking the local venv
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"

:: 1. Fast-path: Locate local venv (.venv, venv, or env) without relying on system PATH
set "VENV_DIR="
for %%D in (".venv" "venv" "env") do (
    if not defined VENV_DIR (
        if exist "%~dp0%%~D\Scripts\python.exe" (
            set "VENV_DIR=%~dp0%%~D"
        )
    )
)

if defined VENV_DIR goto :run_venv

:: 2. First-time setup fallback: Locate system Python to build local venv
where py >nul 2>&1
if %errorlevel% equ 0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel% equ 0 (
        set "PY_CMD=python"
    ) else (
        echo ============================================================
        echo [!] ERROR: Python is not installed or not added to PATH!
        echo [!] Please download and install Python ^(64-bit^) from:
        echo     https://www.python.org/downloads/
        echo [!] Make sure to check "Add Python to PATH" during installation.
        echo ============================================================
        pause
        exit /b 1
    )
)

echo [*] No local venv found. Initializing first-time setup...
%PY_CMD% "%~dp0setup.py"
set "SETUP_RC=%errorlevel%"
if not "%SETUP_RC%"=="0" (
    echo [!] setup.py exited with code %SETUP_RC%.
    pause
    exit /b %SETUP_RC%
)

:: Re-check for newly created .venv, venv, or env after setup
for %%D in (".venv" "venv" "env") do (
    if not defined VENV_DIR (
        if exist "%~dp0%%~D\Scripts\python.exe" (
            set "VENV_DIR=%~dp0%%~D"
        )
    )
)

if defined VENV_DIR goto :run_venv

echo [RUN] Using system Python: %PY_CMD%
%PY_CMD% "%~dp0main.py" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%

:run_venv
:: Set VIRTUAL_ENV and PATH directly instead of calling activate.bat (which may hardcode a moved path)
set "VIRTUAL_ENV=%VENV_DIR%"
set "PATH=%VENV_DIR%\Scripts;%PATH%"
echo [RUN] Using venv: "%VENV_DIR%\Scripts\python.exe"
"%VENV_DIR%\Scripts\python.exe" "%~dp0main.py" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
