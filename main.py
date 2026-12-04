import os
import gc
import sys
import json
import time
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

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

_log_fp = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "companion.log"), "w", encoding="utf-8")
sys.stdout = _TeeLogger(sys.stdout, _log_fp)
sys.stderr = _TeeLogger(sys.stderr, _log_fp)




def _load_config():
    defaults = {
        "max_ram_mb": 4096,
        "low_ram_mode": False,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults


class CompanionSupervisor:
    def __init__(self):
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
