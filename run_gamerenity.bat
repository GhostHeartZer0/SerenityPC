@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0Training Station\cartridges\game_assistants\gamerenity_ui.py" %*
    exit /b 0
)

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0Training Station\cartridges\game_assistants\gamerenity_ui.py" %*
    exit /b %errorlevel%
)

python "%~dp0Training Station\cartridges\game_assistants\gamerenity_ui.py" %*
if errorlevel 1 pause
