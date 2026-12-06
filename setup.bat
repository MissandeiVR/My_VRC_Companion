@echo off
cd /d "%~dp0"
echo ==================================================
echo    My VRC Companion v2.1 - Windows Setup
echo ==================================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10+ from python.org and check "Add Python to PATH".
    pause
    exit /b 1
)

echo [1/4] Creating Python virtual environment (venv)...
python -m venv venv
call venv\Scripts\activate.bat

echo [2/4] Installing Python dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt

echo [3/4] Checking Ollama local AI engine...
set "OLLAMA_CMD=ollama"
where ollama >nul 2>&1
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
        set "OLLAMA_CMD=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    ) else (
        echo [Ollama] Installing Ollama via winget...
        winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements
        if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_CMD=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    )
)

"%OLLAMA_CMD%" --version >nul 2>&1
if not errorlevel 1 (
    tasklist /FI "IMAGENAME eq ollama.exe" 2>NUL | find /I /N "ollama.exe">NUL
    if errorlevel 1 (
        echo [Ollama] Starting local AI server...
        start "" /B "%OLLAMA_CMD%" serve >nul 2>&1
        timeout /t 5 /nobreak >nul
    )
    echo [Ollama] Pulling chat model (llama3.2:1b)...
    "%OLLAMA_CMD%" pull llama3.2:1b
    echo [Ollama] Pulling vision model (moondream)...
    "%OLLAMA_CMD%" pull moondream
) else (
    echo [Ollama] Please install Ollama from https://ollama.com then run:
    echo          ollama pull llama3.2:1b
    echo          ollama pull moondream
)

echo [4/4] Checking default config files...
if not exist config.json (
    echo {"companion_name":"Nova","master_name":"Creator","voice_engine":"auto","polly_voice":"Ivy","edge_voice":"en-US-AnaNeural","ollama_chat_model":"llama3.2:1b","ollama_vision_model":"moondream","low_ram_mode":false,"unload_vram_on_idle":true,"max_ram_mb":4096,"osc_send_port":9010,"osc_recv_port":9011,"pet_wait_seconds":18.0}> config.json
)
if not exist lore.txt (
    echo You are a playful, witty, expressive VRChat companion.> lore.txt
)
if not exist avatars.json (
    echo {}> avatars.json
)

echo ==================================================
echo    Setup Complete! Double-click My_VRC_Companion.bat
echo ==================================================
pause
