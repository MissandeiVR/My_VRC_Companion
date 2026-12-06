@echo off
cd /d "%~dp0"
echo ==================================================
echo    My VRC Companion v2.1.1 - Opening Dashboard...
echo ==================================================

if not exist venv\Scripts\activate.bat (
    if exist setup.bat (
        echo [Setup] First-time launch detected - running setup.bat...
        call setup.bat
    )
)

if exist venv\Scripts\activate.bat (
    call venv\Scripts\activate.bat
)

set "OLLAMA_CMD=ollama"
where ollama >nul 2>&1
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_CMD=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
)

"%OLLAMA_CMD%" --version >nul 2>&1
if not errorlevel 1 (
    tasklist /FI "IMAGENAME eq ollama.exe" 2>NUL | find /I /N "ollama.exe">NUL
    if errorlevel 1 (
        echo [Ollama] Starting local AI server in background...
        start "" /B "%OLLAMA_CMD%" serve >nul 2>&1
        timeout /t 4 /nobreak >nul
    )
)

set "ENTRY_SCRIPT=main.py"
if exist "src\main.py" set "ENTRY_SCRIPT=src\main.py"

echo [Launcher] Starting Companion Nervous System: http://127.0.0.1:8765
python "%ENTRY_SCRIPT%" %*
if errorlevel 1 pause
