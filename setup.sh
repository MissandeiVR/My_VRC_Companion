#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=================================================="
echo "   My VRC Companion v2.0 - Linux Setup"
echo "=================================================="

if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] python3 is not installed. Please install Python 3.10+ first."
    exit 1
fi

echo "[1/3] Creating Python virtual environment (venv)..."
python3 -m venv venv
source venv/bin/activate

echo "[2/3] Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

echo "[3/3] Checking default config files & permissions..."
[ -f config.json ] || cat << 'CFG' > config.json
{
  "companion_name": "Nova",
  "master_name": "Creator",
  "voice_engine": "auto",
  "polly_voice": "Ivy",
  "edge_voice": "en-US-AnaNeural",
  "low_ram_mode": false,
  "unload_vram_on_idle": true,
  "max_ram_mb": 4096,
  "osc_send_port": 9010,
  "osc_recv_port": 9011,
  "pet_wait_seconds": 18.0
}
CFG

[ -f lore.txt ] || echo "You are a playful, witty, expressive VRChat companion." > lore.txt
[ -f avatars.json ] || echo "{}" > avatars.json
chmod +x My_VRC_Companion.sh setup.sh

echo "=================================================="
echo "   Setup Complete! Run ./My_VRC_Companion.sh to start"
echo "=================================================="
