#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

if [ ! -t 0 ]; then
    if command -v konsole >/dev/null 2>&1; then
        exec konsole -e "$0" "$@"
    elif command -v gnome-terminal >/dev/null 2>&1; then
        exec gnome-terminal -- "$0" "$@"
    elif command -v xterm >/dev/null 2>&1; then
        exec xterm -e "$0" "$@"
    fi
fi

echo "=================================================="
echo "   My VRC Companion v2.2.0 - Opening Dashboard..."
echo "=================================================="

if [ ! -x "$SCRIPT_DIR/venv/bin/python" ]; then
    echo "[Setup] First-time launch detected — creating Python environment..."
    python3 -m venv "$SCRIPT_DIR/venv"
    "$SCRIPT_DIR/venv/bin/pip" install --upgrade pip
    if [ -f "$SCRIPT_DIR/src/requirements.txt" ]; then
        "$SCRIPT_DIR/venv/bin/pip" install -r "$SCRIPT_DIR/src/requirements.txt"
    elif [ -f "$SCRIPT_DIR/requirements.txt" ]; then
        "$SCRIPT_DIR/venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"
    fi
fi

ENTRY_SCRIPT="$SCRIPT_DIR/src/main.py"
if [ ! -f "$ENTRY_SCRIPT" ]; then
    ENTRY_SCRIPT="$SCRIPT_DIR/main.py"
fi

echo "[Launcher] Starting Companion Nervous System: http://127.0.0.1:8765"
"$SCRIPT_DIR/venv/bin/python" "$ENTRY_SCRIPT" "$@"
