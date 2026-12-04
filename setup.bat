@echo off
cd /d "%~dp0"
echo ==================================================
echo    My VRC Companion v2.0 - Windows Setup
echo ==================================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10+ from python.org and check "Add Python to PATH".
    pause
    exit /b 1
)

echo [1/3] Creating Python virtual environment (venv)...
python -m venv venv
call venv\Scripts\activate.bat

echo [2/3] Installing Python dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt

echo [3/3] Checking default config files...
if not exist config.json (
    echo {"companion_name":"Nova","master_name":"Creator","voice_engine":"auto","polly_voice":"Ivy","edge_voice":"en-US-AnaNeural","low_ram_mode":false,"unload_vram_on_idle":true,"max_ram_mb":4096,"osc_send_port":9010,"osc_recv_port":9011,"pet_wait_seconds":18.0}> config.json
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
