import json
import os
import threading
from paths import get_active_config_path

_config_lock = threading.Lock()

# Master default settings — add new v2.2 / v3.0 keys here once
DEFAULT_CONFIG = {
    "companion_name": "Nova",
    "master_name": "Creator",
    "ollama_model": "llama3.2:1b",
    "vision_model": "moondream",
    "osc_send_port": 9010,
    "osc_recv_port": 9011,
    "faces_enabled": True,
    "voice_enabled": True,
    "ears_enabled": True,
    "vr_mode": False,
    "virtual_mic_sink": "auto",
    "voice_engine": "auto",
    "aws_region": "us-east-1",
    "polly_voice": "Ivy",
    "polly_engine": "neural",
    "edge_voice": "en-US-AnaNeural",
    "monitor_tts": False,
    "ears_mode": "auto",
    "mic_source": "auto",
    "vision_mode": "screen",
    "camera_index": 0,
    "follow_enabled": True,
    "idle_chat_enabled": True,
    "chatbox_enabled": True,
}

def load_config(overrides=None):
    """Load the active profile JSON merged on top of DEFAULT_CONFIG."""
    cfg = dict(DEFAULT_CONFIG)
    if overrides:
        cfg.update(overrides)

    cfg_path = get_active_config_path()
    with _config_lock:
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    cfg.update(data)
            except Exception as e:
                print(f"[config.py] Failed to read {cfg_path}: {e}", flush=True)
    return cfg

def save_config(updates):
    """Safely merge new key-value updates into the active config file."""
    cfg = load_config()
    if isinstance(updates, dict):
        cfg.update(updates)

    cfg_path = get_active_config_path()
    with _config_lock:
        try:
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            return True
        except Exception as e:
            print(f"[config.py] Failed to save {cfg_path}: {e}", flush=True)
            return False

def get_setting(key, default=None):
    """Quick helper to fetch a single setting without loading manually."""
    return load_config().get(key, default)
