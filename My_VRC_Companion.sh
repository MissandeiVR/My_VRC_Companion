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
echo "   My VRC Companion v2.1.1 - Opening Dashboard..."
echo "=================================================="

if [ ! -f "$SCRIPT_DIR/venv/bin/python" ] && [ -f "$SCRIPT_DIR/setup.sh" ]; then
    echo "[Setup] First-time launch detected — running setup.sh..."
    bash "$SCRIPT_DIR/setup.sh"
fi

ENTRY_SCRIPT="$SCRIPT_DIR/main.py"
if [ -f "$SCRIPT_DIR/src/main.py" ]; then
    ENTRY_SCRIPT="$SCRIPT_DIR/src/main.py"
fi

echo "[Launcher] Starting Companion Nervous System: http://127.0.0.1:8765"
if [ -x "$SCRIPT_DIR/venv/bin/python" ]; then
    "$SCRIPT_DIR/venv/bin/python" "$ENTRY_SCRIPT" "$@"
else
    python3 "$ENTRY_SCRIPT" "$@"
fi
