import os
import gc
import sys
import json
import time
import shutil
import threading

APP_VERSION = "2.3.0"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

CONFIG_PATH = os.path.join(ROOT_DIR, "config.json")
ACTIVE_PROFILE_FILE = os.path.join(ROOT_DIR, ".active_profile")
LORE_PATH = os.path.join(ROOT_DIR, "lore.txt")
AVATARS_PATH = os.path.join(ROOT_DIR, "avatars.json")

DEFAULT_CONFIG = {
    "companion_name": "Nova",
    "master_name": "Creator",
    "osc_send_port": 9010,
    "osc_recv_port": 9011,
    "virtual_mic_sink": "auto",
    "voice_engine": "auto",
    "aws_region": "us-east-1",
    "polly_voice": "Ivy",
    "polly_engine": "neural",
    "edge_voice": "en-US-AnaNeural",
    "ollama_chat_model": "llama3.2:1b",
    "ollama_vision_model": "moondream",
    "low_ram_mode": False,
    "unload_vram_on_idle": True,
    "pet_wait_seconds": 18.0,
    "max_ram_mb": 4096,
    "wine_prefix": "~/Games/vrchat-alt-prefix",
}

def _get_active_config_path():
    if os.path.exists(ACTIVE_PROFILE_FILE):
        try:
            with open(ACTIVE_PROFILE_FILE, "r", encoding="utf-8") as f:
                name = os.path.basename(f.read().strip())
            if name.startswith("config") and name.endswith(".json"):
                cand = os.path.join(ROOT_DIR, name)
                if os.path.exists(cand):
                    return cand
        except Exception:
            pass
    return CONFIG_PATH

DEFAULT_LORE = (
    "You are Nova, a witty, playful, slightly sassy VRChat companion avatar who loves teasing "
    "Creator (your best friend) while still loyally hanging out with them. "
    "Give cheeky, fun banter—never mean, just playful sass. "
    "Keep every reply to 1 short sentence under 15 words with no asterisks, stage directions, or emojis."
)
DEFAULT_AVATARS = {}

def _bootstrap_workspace():
    if not os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
        except Exception:
            pass
    else:
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                existing = json.load(f)
            changed = False
            for k, v in DEFAULT_CONFIG.items():
                if k not in existing:
                    existing[k] = v
                    changed = True
            if changed:
                with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                    json.dump(existing, f, indent=2)
        except Exception:
            pass

    if not os.path.exists(LORE_PATH):
        try:
            with open(LORE_PATH, "w", encoding="utf-8") as f:
                f.write(DEFAULT_LORE)
        except Exception:
            pass

    if not os.path.exists(AVATARS_PATH):
        try:
            with open(AVATARS_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_AVATARS, f, indent=2)
        except Exception:
            pass

    src_dir = os.path.join(ROOT_DIR, "src")
    if os.path.isdir(src_dir):
        internal_modules = [
            "main.py", "ui.py", "brain.py", "ears.py", "voice.py",
            "follower.py", "hands.py", "actions.py", "commands.py", "requirements.txt"
        ]
        for fname in internal_modules:
            root_file = os.path.join(ROOT_DIR, fname)
            src_file = os.path.join(src_dir, fname)
            if os.path.isfile(root_file):
                try:
                    if not os.path.isfile(src_file):
                        shutil.move(root_file, src_file)
                    else:
                        os.remove(root_file)
                except Exception:
                    pass

        for legacy in ("setup.bat", "setup.sh", "Setup_linux_audio.sh"):
            legacy_path = os.path.join(ROOT_DIR, legacy)
            if os.path.isfile(legacy_path):
                try:
                    os.remove(legacy_path)
                except Exception:
                    pass


_bootstrap_workspace()

import follower
import commands
import ui


class _TeeLogger:
    def __init__(self, stream, log_file):
        self._stream = stream
        self._log_file = log_file

    def write(self, data):
        self._stream.write(data)
        self._log_file.write(data)
        self._log_file.flush()

    def flush(self):
        self._stream.flush()
        self._log_file.flush()


_log_fp = open(os.path.join(ROOT_DIR, "companion.log"), "w", encoding="utf-8")
sys.stdout = _TeeLogger(sys.stdout, _log_fp)
sys.stderr = _TeeLogger(sys.stderr, _log_fp)


def _load_config():
    defaults = dict(DEFAULT_CONFIG)
    cfg_path = _get_active_config_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults


class CompanionSupervisor:
    def __init__(self):
        self.app_version = APP_VERSION
        self.root_dir = ROOT_DIR
        self.vision_stop_event = threading.Event()
        self.vision_thread = None
        self.running = True
        self._hook_slash_commands()

    def _hook_slash_commands(self):
        orig_handle = follower.handle_input_text

        def _wrapped_handle(text):
            if commands.handle_slash_command(text, follower, self):
                return
            orig_handle(text)

        follower.handle_input_text = _wrapped_handle

    def start_vision(self):
        if self.vision_thread and self.vision_thread.is_alive():
            return
        self.vision_stop_event.clear()
        self.vision_thread = threading.Thread(
            target=follower.run_vision_loop,
            args=(self.vision_stop_event,),
            daemon=True,
        )
        self.vision_thread.start()
        print("[Supervisor]: Vision tracker started.", flush=True)

    def restart_vision(self):
        print("[Supervisor]: Restarting Vision tracker...", flush=True)
        self.vision_stop_event.set()
        if self.vision_thread and self.vision_thread.is_alive():
            self.vision_thread.join(timeout=3.0)
        gc.collect()
        self.start_vision()

    def restart_ears(self):
        print("[Supervisor]: Restarting Ears...", flush=True)
        if getattr(follower, "EARS_AVAILABLE", False):
            try:
                follower.ears.stop_listening()
                time.sleep(0.4)
                follower.ears.start_listening(follower.on_voice_heard)
            except Exception as e:
                print(f"[Supervisor Ears Restart Error]: {e}", flush=True)

    def restart_brain(self):
        print("[Supervisor]: Restarting Brain & flushing RAM...", flush=True)
        if getattr(follower, "BRAIN_AVAILABLE", False):
            try:
                follower.brain.reset_history()
                follower.brain.unload_vram()
            except Exception as e:
                print(f"[Supervisor Brain Restart Error]: {e}", flush=True)
        gc.collect()

    def restart_voice(self):
        print("[Supervisor]: Refreshing Voice engine...", flush=True)
        if getattr(follower, "VOICE_AVAILABLE", False):
            try:
                import importlib
                importlib.reload(follower.voice)
            except Exception as e:
                print(f"[Supervisor Voice Restart Error]: {e}", flush=True)

    def restart_all(self):
        self.restart_ears()
        self.restart_brain()
        self.restart_voice()
        self.restart_vision()

    def shutdown(self):
        print("[Supervisor]: Stopping all subsystems and exiting...", flush=True)
        self.running = False
        self.vision_stop_event.set()
        if getattr(follower, "EARS_AVAILABLE", False):
            try:
                follower.ears.stop_listening()
            except Exception:
                pass
        time.sleep(0.6)
        gc.collect()
        os._exit(0)

    def get_ram_mb(self):
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) / 1024.0
        except Exception:
            pass
        try:
            import psutil
            return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)
        except Exception:
            return 0.0

    def _ram_watchdog_loop(self):
        while self.running:
            time.sleep(3.0)
            cfg = _load_config()
            limit_mb = float(cfg.get("max_ram_mb", 4096))
            ram_mb = self.get_ram_mb()
            if ram_mb > limit_mb and not follower.idle_mode:
                print(f"[RAM Watchdog]: Memory ({ram_mb:.0f} MB) exceeded {limit_mb:.0f} MB — flushing brain & entering Idle safety mode!", flush=True)
                self.restart_brain()
                follower.set_idle_mode(True)

    def run(self):
        print(f"[Supervisor]: My VRC Companion v{APP_VERSION} starting...", flush=True)
        self.start_vision()
        threading.Thread(target=self._ram_watchdog_loop, daemon=True).start()
        try:
            ui.launch_dashboard(follower, self)
        finally:
            self.running = False
            self.vision_stop_event.set()
            gc.collect()


if __name__ == "__main__":
    CompanionSupervisor().run()