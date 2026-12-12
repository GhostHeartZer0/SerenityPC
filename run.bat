@echo off
setlocal EnableExtensions
cd /d "%~dp0"

:: Prevent global/user Python env vars from hijacking the local venv
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"

:: Bundled CUDA runtime DLLs (if present) - needed by CUDA engine wheels
if exist "%~dp0Misc\CUDA" set "PATH=%~dp0Misc\CUDA;%PATH%"

:: 1. Fast-path: Launch existing .venv directly without relying on system PATH
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -c "import PIL, numpy, llama_cpp, requests, cryptography" >nul 2>&1
    if errorlevel 1 (
        echo [*] Incomplete .venv detected. Running setup to finish installing dependencies...
        "%~dp0.venv\Scripts\python.exe" "%~dp0setup.py" --yes
        if errorlevel 1 (
            echo [!] Setup failed or was interrupted.
            pause
            exit /b 1
        )
    )
    goto :run_venv
)

:: 2. First-time setup fallback: Prefer bundled portable Python before system Python
set "BUNDLED_PY=%~dp0python\python.exe"
if exist "%BUNDLED_PY%" (
    echo [*] Bundled Python detected: "%BUNDLED_PY%"
) else (
    set "BUNDLED_PY="
    where py >nul 2>&1
    if %errorlevel% equ 0 (
        set "PY_CMD=py -3"
    ) else (
        where python >nul 2>&1
        if %errorlevel% equ 0 (
            set "PY_CMD=python"
        ) else (
            echo===========
            echo [!] ERROR: Python is not installed or not added to PATH!
            echo [!] Please download and install Python ^(64-bit^) from:
            echo     https://www.python.org/downloads/
            echo [!] Make sure to check "Add Python to PATH" during installation.
            echo===========
            pause
            exit /b 1
        )
    )
)

echo [*] First run detected. Initializing setup...
if defined BUNDLED_PY (
    "%BUNDLED_PY%" "%~dp0setup.py" --yes
) else (
    %PY_CMD% "%~dp0setup.py" --yes
)
if errorlevel 1 (
    echo [!] Setup failed or was interrupted.
    pause
    exit /b 1
)

if exist "%~dp0.venv\Scripts\python.exe" goto :run_venv

if defined BUNDLED_PY (
    echo [RUN] Using bundled Python
    "%BUNDLED_PY%" "%~dp0main.py" %*
) else (
    echo [RUN] Using system Python: %PY_CMD%
    %PY_CMD% "%~dp0main.py" %*
)
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%

:run_venv
:: Make ggml/llama DLLs visible to Tools/llama-diffusion-cli.exe
if exist "%~dp0.venv\Lib\site-packages\llama_cpp\lib" set "PATH=%~dp0.venv\Lib\site-packages\llama_cpp\lib;%PATH%"
set "VIRTUAL_ENV=%~dp0.venv"
set "PATH=%~dp0.venv\Scripts;%PATH%"
echo [RUN] Using venv: "%~dp0.venv\Scripts\python.exe"
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%