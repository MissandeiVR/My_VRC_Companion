import os
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

import gc
import json
import struct
import cv2
import numpy as np
import time
import random
import threading
import subprocess
from pythonosc.udp_client import SimpleUDPClient
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
ACTIVE_PROFILE_FILE = os.path.join(ROOT_DIR, ".active_profile")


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
    return os.path.join(ROOT_DIR, "config.json")


def _load_config():
    defaults = {
        "osc_send_port": 9010,
        "osc_recv_port": 9011,
        "low_ram_mode": False,
        "pet_wait_seconds": 18.0,
    }
    cfg_path = _get_active_config_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults



try:
    import voice
    VOICE_AVAILABLE = True
except Exception as e:
    print(f"Voice unavailable (TTT-only mode): {e}", flush=True)
    VOICE_AVAILABLE = False

try:
    import brain
    BRAIN_AVAILABLE = True
except Exception as e:
    print(f"Brain unavailable (using built-in lines): {e}", flush=True)
    BRAIN_AVAILABLE = False

try:
    import ears
    EARS_AVAILABLE = True
except Exception as e:
    print(f"Ears unavailable (press T to type): {e}", flush=True)
    EARS_AVAILABLE = False

from actions import CompanionActions

try:
    from hands import CompanionHands
    HANDS_AVAILABLE = True
except Exception:
    CompanionHands = None
    HANDS_AVAILABLE = False

_cfg = _load_config()
osc = SimpleUDPClient("127.0.0.1", int(_cfg.get("osc_send_port", 9010)))

SPEAK_MODES = ["AUTO", "BOTH", "TTT"]
mode_idx = 0
ears_muted = False
faces_enabled = True
stay_put = False
idle_mode = False
turn_override_until = 0.0
scan_stop_turn_until = 0.0
back_up_until = 0.0
auto_lock_center = False
explore_mode = False
_explore_turn_dir = 1
_next_explore_turn = 0.0
_next_explore_comment = 0.0


def set_explore_mode(enabled):
    global explore_mode, stay_put, is_parked, _next_explore_turn, _next_explore_comment
    explore_mode = bool(enabled)
    if explore_mode:
        stay_put = False
        is_parked = False
        _next_explore_turn = time.time() + random.uniform(3.5, 6.5)
        _next_explore_comment = time.time() + 10.0
        if actions and actions.current_posture != "stand":
            actions.stand(resume_tracking=True)
        react_event(
            "Your best friend just told you to go explore the room on your own. Give a short excited reply!",
            "Ooh, going exploring! Shout if you need me~",
            priority="chat",
        )
    else:
        osc.send_message("/input/LookLeft", 0)
        osc.send_message("/input/LookRight", 0)
        osc.send_message("/input/Vertical", 0.0)

latest_frame = None
clean_frame = None
actions = None


class DirectWindowCapture:
    """Zero-lag capture of the 854x480 Alt VRChat window (Windows PrintWindow + mss / Linux xwd + mss)."""
    def __init__(self):
        self.wid = None
        self.geom = None
        self.sct = None
        self.fallback_cap = None
        self._has_xwd = (os.name != "nt") and (subprocess.call(["which", "xwd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0)
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                try:
                    ctypes.windll.user32.SetProcessDPIAware()
                except Exception:
                    pass
        try:
            import mss
            self.sct = mss.mss()
        except Exception:
            self.sct = None

    def _find_alt_window(self):
        if os.name == "nt":
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                matches = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def _enum_cb(hwnd, _lparam):
                    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if buf.value.strip() == "VRChat":
                        rect = wintypes.RECT()
                        if user32.GetClientRect(hwnd, ctypes.byref(rect)):
                            w = rect.right - rect.left
                            h = rect.bottom - rect.top
                            if w > 1100:
                                user32.MoveWindow(hwnd, 40, 40, 870, 520, True)
                                user32.GetClientRect(hwnd, ctypes.byref(rect))
                                w = rect.right - rect.left
                                h = rect.bottom - rect.top
                            pt = wintypes.POINT(0, 0)
                            user32.ClientToScreen(hwnd, ctypes.byref(pt))
                            if w > 100 and h > 100:
                                matches.append((hwnd, {"left": pt.x, "top": pt.y, "width": w, "height": h}))
                    return True

                user32.EnumWindows(_enum_cb, 0)
                if not matches:
                    return None, None
                matches.sort(key=lambda item: item[1]["width"])
                return matches[0]
            except Exception:
                return None, None

        try:
            wids = subprocess.check_output(["xdotool", "search", "--name", "^VRChat$"], stderr=subprocess.DEVNULL).decode().split()
            if not wids:
                return None, None
            best = None
            for wid in wids:
                out = subprocess.check_output(["xwininfo", "-id", wid], stderr=subprocess.DEVNULL).decode()
                info = {}
                for line in out.splitlines():
                    line = line.strip()
                    if line.startswith("Absolute upper-left X:"):
                        info["left"] = int(line.split(":")[1].strip())
                    elif line.startswith("Absolute upper-left Y:"):
                        info["top"] = int(line.split(":")[1].strip())
                    elif line.startswith("Width:"):
                        info["width"] = int(line.split(":")[1].strip())
                    elif line.startswith("Height:"):
                        info["height"] = int(line.split(":")[1].strip())
                if info.get("width", 0) > 100 and info.get("height", 0) > 100:
                    if best is None or info["width"] < best[1]["width"]:
                        best = (wid, info)
            return best if best else (None, None)
        except Exception:
            return None, None

    def _grab_win32(self, hwnd, geom):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
            return None
        w, h = geom["width"], geom["height"]
        if w <= 0 or h <= 0:
            return None

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        hwnd_dc = user32.GetDC(hwnd)
        if not hwnd_dc:
            return None
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_bmp = gdi32.SelectObject(mem_dc, bmp)
        try:
            ok = user32.PrintWindow(hwnd, mem_dc, 3)
            if not ok:
                return None
            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0
            buf = ctypes.create_string_buffer(w * h * 4)
            lines = gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
            if lines != h:
                return None
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))
            frame = arr[:, :, :3].copy()
            return frame if np.mean(frame) > 1.0 else None
        finally:
            gdi32.SelectObject(mem_dc, old_bmp)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)

    def _grab_xwd(self, wid):
        raw = subprocess.check_output(["xwd", "-id", wid, "-silent"], stderr=subprocess.DEVNULL)
        if len(raw) < 100:
            return None
        header_size, file_ver, pixmap_format, pixmap_depth, width, height, xoffset, byte_order, bitmap_unit, bitmap_bit_order, bitmap_pad, bits_per_pixel, bytes_per_line = struct.unpack(">13I", raw[:52])
        if width <= 0 or height <= 0 or bits_per_pixel not in (24, 32):
            return None
        pixel_data = raw[header_size:]
        expected = height * bytes_per_line
        if len(pixel_data) < expected:
            return None
        arr = np.frombuffer(pixel_data[:expected], dtype=np.uint8).reshape((height, bytes_per_line))
        bpp = bits_per_pixel // 8
        img = arr[:, :width * bpp].reshape((height, width, bpp))
        return img[:, :, :3].copy()

    def read(self):
        if self.fallback_cap is not None and self.fallback_cap.isOpened():
            ret, frame = self.fallback_cap.read()
            if ret and frame is not None and frame.size > 0:
                return True, frame

        if os.name != "nt":
            for idx in range(5):
                if os.path.exists(f"/dev/video{idx}"):
                    cap_try = cv2.VideoCapture(idx)
                    if cap_try.isOpened():
                        ret, frame = cap_try.read()
                        if ret and frame is not None and frame.size > 0:
                            if self.fallback_cap is not None:
                                self.fallback_cap.release()
                            self.fallback_cap = cap_try
                            print(f"[Eyes]: Connected to live camera /dev/video{idx}!", flush=True)
                            return True, frame
                    cap_try.release()

        if os.name == "nt" or not self.wid or not self.geom:
            self.wid, self.geom = self._find_alt_window()

        if os.name == "nt" and self.wid and self.geom:
            try:
                frame = self._grab_win32(self.wid, self.geom)
                if frame is not None:
                    return True, frame
            except Exception:
                self.wid = None

        if self.wid and self._has_xwd:
            try:
                frame = self._grab_xwd(self.wid)
                if frame is not None and np.mean(frame) > 1.0:
                    return True, frame
            except Exception:
                self.wid = None

        if self.sct and self.geom:
            try:
                raw = np.array(self.sct.grab(self.geom))
                if raw.size > 0 and np.mean(raw[:, :, :3]) > 1.0:
                    return True, raw[:, :, :3].copy()
            except Exception:
                self.geom = None

        if os.name == "nt":
            return False, None


def set_alt_face(fkey, duration=4.0):
    if not faces_enabled:
        return
    def _face():
        try:
            wids = subprocess.check_output(["xdotool", "search", "--name", "^VRChat$"], stderr=subprocess.DEVNULL).decode().split()
            if not wids:
                return
            def _win_width(wid):
                out = subprocess.check_output(["xwininfo", "-id", wid], stderr=subprocess.DEVNULL).decode()
                for line in out.splitlines():
                    if "Width:" in line:
                        return int(line.split(":")[1].strip())
                return 99999
            target_wid = min(wids, key=_win_width)
            prev_wid = subprocess.check_output(["xdotool", "getactivewindow"], stderr=subprocess.DEVNULL).decode().strip()
            subprocess.run(["xdotool", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if os.name != "nt" and __import__("shutil").which("xdotool") else None
            if prev_wid and prev_wid != target_wid:
                subprocess.run(["xdotool", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if os.name != "nt" and __import__("shutil").which("xdotool") else None
            if fkey != "F1" and duration > 0:
                time.sleep(duration)
                prev_wid = subprocess.check_output(["xdotool", "getactivewindow"], stderr=subprocess.DEVNULL).decode().strip()
                subprocess.run(["xdotool", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if os.name != "nt" and __import__("shutil").which("xdotool") else None
                if prev_wid and prev_wid != target_wid:
                    subprocess.run(["xdotool", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if os.name != "nt" and __import__("shutil").which("xdotool") else None
        except Exception as e:
            print(f"[Face Expression Error]: {e}", flush=True)
    threading.Thread(target=_face, daemon=True).start()


def say_line(text, priority="chat"):
    if actions and faces_enabled:
        low_rep = text.lower()
        if any(w in low_rep for w in ["fine", "whatever", "ugh", "hmph", "bossy", "happy now", "sassy", "mean"]):
            actions.set_expression("smug", 3.5)
        elif any(w in low_rep for w in ["angry", "mad", "grumpy", "stop it", "hey!"]):
            actions.set_expression("angry", 3.5)
        elif any(w in low_rep for w in ["what?!", "whoa", "no way", "shocked", "really?"]):
            actions.set_expression("surprised", 3.5)
        elif priority == "chat":
            low_t = text.lower()
            if any(w in low_t for w in ["blush", "shy", "cute", "fluster"]):
                actions.set_expression("blush", 3.5)
            elif any(w in low_t for w in ["wink", "tease", "smirk", "gotcha"]):
                actions.set_expression("wink", 3.5)
            elif any(w in low_t for w in ["sad", "aww", "sorry", "miss you"]):
                actions.set_expression("sad", 3.5)
            elif any(w in low_t for w in ["angry", "grr", "hmph", "meanie"]):
                actions.set_expression("angry", 3.5)
            else:
                actions.set_expression("smile", 3.5)
    if actions and priority == "chat":
        actions.wiggle_tail(duration=3.5, speed=0.8)
        actions.twitch_nose(duration=2.0)


    osc.send_message("/chatbox/input", [text, True])
    current_mode = SPEAK_MODES[mode_idx]
    should_speak = (
        VOICE_AVAILABLE
        and (current_mode == "BOTH" or (current_mode == "AUTO" and priority == "chat"))
    )
    if should_speak:
        voice.speak(text)


def execute_action_tags(reply):
    global stay_put
    upper = reply.upper()
    if "[STAY]" in upper:
        stay_put = True
    if "[FOLLOW]" in upper:
        stay_put = False
    if "[JUMP]" in upper and actions:
        actions.manual_jump()
    if "[WAVE]" in upper and actions:
        actions.trigger_emote(1, 3.5)
    if "[DANCE]" in upper and actions:
        actions.trigger_emote(5, 5.0)
    if "[SIT]" in upper and actions:
        actions.sit()
    if "[LAY]" in upper and actions:
        actions.lay()
    if "[STAND]" in upper and actions:
        actions.stand(resume_tracking=True)

    for tag in ["[STAY]", "[FOLLOW]", "[JUMP]", "[HAPPY]", "[WAVE]", "[DANCE]", "[ANGRY]", "[SMUG]",
                "[SURPRISED]", "[WINK]", "[SIT]", "[LAY]", "[STAND]",
                "[stay]", "[follow]", "[jump]", "[happy]", "[wave]", "[dance]", "[angry]", "[smug]",
                "[surprised]", "[wink]", "[sit]", "[lay]", "[stand]"]:
        reply = reply.replace(tag, "")
    return reply.strip()


def react_event(event_prompt, fallback_lines="", priority="chat", literal_text=None):
    if literal_text:
        say_line(literal_text, priority=priority)
        return
    fallback = random.choice(fallback_lines) if isinstance(fallback_lines, list) else fallback_lines
    def _worker():
        raw_line = brain.ask_ollama(event_prompt, fallback) if BRAIN_AVAILABLE else fallback
        clean_line = execute_action_tags(raw_line)
        if clean_line:
            say_line(clean_line, priority=priority)
    threading.Thread(target=_worker, daemon=True).start()


def set_idle_mode(enabled):
    global idle_mode, stay_put
    idle_mode = bool(enabled)
    if idle_mode:
        stay_put = True
        osc.send_message("/input/LookLeft", 0)
        osc.send_message("/input/LookRight", 0)
        osc.send_message("/input/Vertical", 0.0)
        if actions:
            actions.sit()
        if BRAIN_AVAILABLE and _load_config().get("unload_vram_on_idle", True):
            threading.Thread(target=brain.unload_vram, daemon=True).start()
        if VOICE_AVAILABLE:
            voice.play_cue("idle")
        osc.send_message("/chatbox/input", ["Idle mode active — resting!", True])
    else:
        stay_put = False
        if actions:
            actions.stand(resume_tracking=True)
        if VOICE_AVAILABLE:
            voice.play_cue("wake")
        react_event("You just woke back up from idle rest mode. Give a short cheerful greeting.", "I'm awake! What are we doing?", priority="chat")


import collections
_speech_bursts = collections.deque(maxlen=8)
_last_crowd_react_time = 0.0


def handle_input_text(text):
    global scan_stop_turn_until, back_up_until, turn_override_until, prev_gray_small, stuck_frames, explore_mode, _explore_turn_dir, _next_explore_turn, _next_explore_comment
    raw_txt = text.strip()
    lower = raw_txt.lower().strip(".,!?")

    if any(w in lower for w in ["go idle", "idle mode", "take a break", "go to sleep", "rest mode"]):
        set_idle_mode(True)
        return

    if any(w in lower for w in ["wake up", "i'm back", "im back", "resume", "exit idle"]):
        set_idle_mode(False)
        return

    if idle_mode:
        return

    # [v2.1]: Crowded room / sustained loud chatter reaction
    if raw_txt and not raw_txt.startswith("/"):
        now = time.time()
        _speech_bursts.append(now)
        if len(_speech_bursts) >= 5 and (now - _speech_bursts[0]) <= 20.0 and (now - _last_crowd_react_time) >= 300.0:
            _last_crowd_react_time = now
            _speech_bursts.clear()
            if actions:
                actions.set_expression("sad", 4.5)
            react_event(
                "A bunch of people are talking all at once around you and it's getting loud and overwhelming. Ask your best friend if you two can move somewhere quieter.",
                "Whoa, it's getting kinda loud in here—can we go somewhere quieter?",
                priority="chat",
            )
            return

    if any(w in lower for w in ["can i pet you", "headpats", "want pets", "sit for pets"]):
        if actions:
            actions.start_petting_wait(sit_down=True)
        react_event("Your best friend asked if they can pet you, so you sat down happily waiting for headpats. Say something cute!", "Ooh yes please! *sits down*", priority="chat")
        return

    if any(w in lower for w in ["sit down", "take a seat", "sit"]):
        if actions:
            actions.sit()
        react_event("Your best friend told you to sit down. Give a short playful reply.", "Okay, taking a seat!", priority="chat")
        return

    if any(w in lower for w in ["lay down", "lie down", "nap"]):
        if actions:
            actions.lay()
        react_event("Your best friend told you to lay down. Give a short cozy reply.", "Comfy time~", priority="chat")
        return

    if any(w in lower for w in ["stand up", "get up"]):
        if actions:
            actions.stand(resume_tracking=True)
        react_event("Your best friend told you to stand back up. Give a short reply.", "Up and ready!", priority="chat")
        return

    if actions:
        prof = actions.get_avatar_profile()
        for phrase, binding in prof.get("voice_triggers", {}).items():
            if phrase.lower() in lower:
                p_name = binding.get("param")
                p_val = binding.get("value", True)
                if p_name:
                    actions.send_param(p_name, p_val)
                    say_line(f"Toggled {p_name}!", priority="chat")
                    return
        for p in actions.avatar_parameters:
            pname_clean = p["name"].split("/")[-1].replace("_", " ").lower()
            if len(pname_clean) >= 3 and pname_clean in lower and any(v in lower for v in ["put on", "take off", "wear", "toggle", "equip", "remove"]):
                turn_on = not any(v in lower for v in ["take off", "remove"])
                actions.send_param(p["address"], turn_on if p["type"] == "Bool" else (1 if turn_on else 0))
                say_line(f"{'Putting on' if turn_on else 'Taking off'} {p['name'].split('/')[-1]}!", priority="chat")
                return

    if any(w in lower for w in ["expressions off", "face off", "disable expressions", "stop faces"]):
        faces_enabled = False
        osc.send_message("/chatbox/input", ["Facial expressions disabled!", True])
        return

    if any(w in lower for w in ["expressions on", "face on", "enable expressions"]):
        faces_enabled = True
        say_line("Facial expressions are back on!", priority="chat")
        return


    if any(w in lower for w in ["/happy", "be happy", "look happy", "big smile"]):
        if actions:
            actions.set_expression("happy", 4.0)
        react_event("Your best friend asked you to look happy. Give a short cheerful reply!", "Yay! *smiles brightly*", priority="chat")
        return

    if any(w in lower for w in ["/explore", "go explore", "explore around", "wander around", "look around the room"]):
        set_explore_mode(True)
        return

    if any(w in lower for w in ["stay", "wait", "stop", "freeze", "hold on", "don't move", "dont move"]):
        stay_put = True
        explore_mode = False
        react_event("Your best friend told you to stay right where you are. Give a short sassy agreement.", "Fine, I will stay right here!", priority="chat")
        return

    if any(w in lower for w in ["follow them", "lock target", "in front of you", "new target", "follow this person"]):
        auto_lock_center = True
        explore_mode = False
        return

    if any(w in lower for w in ["follow", "come", "come back", "let's go", "lets go", "with me"]):
        stay_put = False
        explore_mode = False
        if actions and actions.current_posture != "stand":
            actions.stand(resume_tracking=True)
        react_event("Your best friend told you to follow them again. Give a short playful reply.", "Alright, right behind you!", priority="chat")
        return

    if any(w in lower for w in ["where are you", "are you stuck", "where did you go"]):
        if VOICE_AVAILABLE:
            voice.play_cue("curious")
        back_up_until = time.time() + 0.5
        scan_stop_turn_until = time.time() + 3.2
        def _where_worker():
            if latest_frame is not None and BRAIN_AVAILABLE:
                room_desc = brain.ask_vision(clean_frame if clean_frame is not None else latest_frame, "where am I landmark location")
                say_line(f"Looking around! {room_desc}", priority="chat")
            else:
                say_line("Turning around to find you right now!", priority="chat")
        threading.Thread(target=_where_worker, daemon=True).start()
        return

    if any(w in lower for w in ["what do you see", "what are you looking at", "describe", "read that", "read this", "look at this", "what is that", "take a look"]):
        if VOICE_AVAILABLE:
            voice.play_cue("curious")
        def _look_worker():
            if latest_frame is not None and BRAIN_AVAILABLE:
                ans = brain.ask_vision(clean_frame if clean_frame is not None else latest_frame, text)
                say_line(ans, priority="chat")
            else:
                say_line("My camera isn't ready yet!", priority="chat")
        threading.Thread(target=_look_worker, daemon=True).start()
        return

    if any(w in lower for w in ["back up", "step back", "personal space", "too close", "give me space", "move back"]):
        back_up_until = time.time() + 1.1
        react_event("Your best friend asked you to step back and give them personal space. Give a short sassy reply.", "Alright, alright, stepping back!", priority="chat")
        return

    if "180" in lower or "flip around" in lower:
        turn_override_until = time.time() + 1.55
        react_event("Your best friend asked you to do a full 180 turn. Give a short playful reply.", "Doing a full 180!", priority="chat")
        return

    if any(w in lower for w in ["look at me", "turn around", "over here", "face me", "unstuck"]):
        back_up_until = time.time() + 0.45
        scan_stop_turn_until = time.time() + 3.2
        react_event("Your best friend told you to look at them and turn around. Give a short playful reply.", "Turning to look at you!", priority="chat")
        return

    if any(w in lower for w in ["wave", "say hi"]):
        if actions:
            actions.trigger_emote(1, 3.5)
        react_event("Your best friend asked you to wave. Wave and say hi playfully.", "Hii! *waves*", priority="chat")
        return

    if any(w in lower for w in ["dance", "boogie"]):
        if actions:
            actions.trigger_emote(5, 5.0)
        react_event("Your best friend asked you to dance. React cheerfully.", "Watch these moves!", priority="chat")
        return

    if any(w in lower for w in ["jump", "hop", "bounce"]):
        if actions:
            actions.manual_jump()
        react_event("Your best friend told you to jump and you just hopped. Give a short sassy reaction.", "Boing! Happy now?", priority="chat")
        return

    if any(w in lower for w in ["quiet mode", "text only", "be quiet", "mute voice", "silent"]):
        mode_idx = SPEAK_MODES.index("TTT")
        osc.send_message("/chatbox/input", ["Fine, switching to quiet text mode!", True])
        return

    if any(w in lower for w in ["voice on", "speak", "talk mode", "unmute"]):
        mode_idx = SPEAK_MODES.index("AUTO")
        say_line("My voice is back on!", priority="chat")
        return
    if any(w in lower for w in ["/grab", "/pickup", "pick that up", "grab that", "grab it", "hold this"]):
        if hands:
            hands.grab()
        react_event("Your best friend asked you to pick up an item. Give a short cute reply.", "Got it! *grabs item*", priority="chat")
        return

    if any(w in lower for w in ["/drop", "drop it", "let go", "put that down", "drop that"]):
        if hands:
            hands.drop()
        react_event("Your best friend asked you to drop what you're holding. Give a short reply.", "Okay, letting go!", priority="chat")
        return

    if any(w in lower for w in ["/interact", "press that", "click that", "interact", "push the button"]):
        if hands:
            hands.interact()
        react_event("Your best friend asked you to interact with something nearby. Give a short reply.", "Boop! *interacts*", priority="chat")
        return

    if any(w in lower for w in ["/point", "/peace", "/thumbsup", "/gun", "/neutral", "/open", "peace sign", "thumbs up", "point at", "finger gun", "default face", "normal face", "reset face", "hands open", "open hand"]):
        if hands:
            if any(w in lower for w in ["/neutral", "default face", "normal face", "reset face"]):
                hands.set_gesture("neutral", hand="right", duration=0)
            elif any(w in lower for w in ["/open", "hands open", "open hand"]):
                hands.set_gesture("open", hand="right", duration=4.0)
            else:
                g = "peace" if "peace" in lower else ("thumbs_up" if "thumbs" in lower else ("gun" if "gun" in lower else "point"))
                hands.set_gesture(g, hand="right", duration=4.0)
        react_event("Your best friend asked you to change your hand gesture or expression. React playfully.", "Like this?~", priority="chat")
        return

    react_event(text, f"I heard you say: {text}", priority="chat")


def _on_vrc_chatbox(address, *args):
    if args and isinstance(args[0], str):
        msg = args[0].strip()
        if msg:
            print(f"[VRChat Chatbox]: {msg}", flush=True)
            handle_input_text(msg)


try:
    _disp = Dispatcher()
    _disp.map("/chatbox/input", _on_vrc_chatbox)
    _osc_srv = ThreadingOSCUDPServer(("127.0.0.1", 9001), _disp)
    threading.Thread(target=_osc_srv.serve_forever, daemon=True).start()
except Exception as e:
    print(f"[OSC Ears Warning]: Could not bind port 9001 ({e})", flush=True)
hands = CompanionHands() if HANDS_AVAILABLE else None


def on_voice_heard(spoken_text):
    if not ears_muted:
        handle_input_text(spoken_text)


def _on_pause_tracking(paused):
    global stay_put
    stay_put = bool(paused)


_last_action_react = 0.0


def _on_action_react(prompt, literal_text=None):
    global _last_action_react
    now = time.time()
    if now - _last_action_react < 15.0:
        return
    _last_action_react = now
    react_event(prompt, "", priority="chat", literal_text=literal_text)


actions = CompanionActions(
    on_react=_on_action_react,
    on_pause_tracking=_on_pause_tracking,
)


if EARS_AVAILABLE:
    ears.start_listening(on_voice_heard)

LOCKED_LINE = "Gotcha! Following along~"
LOST_LINES = [
    "Hey, where'd you run off to?",
    "Wait up, I lost sight of you!",
    "Hold on, looking around for you...",
    "Did you sneak off without me?",
]
FOUND_LINES = [
    "There you are!",
    "Found ya!",
    "Oh, there you went!",
    "Back on your trail~",
]

WALK_SPEED = 0.85
MIN_BOX_HEIGHT = 14
PARK_HEIGHT = 140
RESUME_WALK_HEIGHT = 95
TURN_START = 0.22
TURN_STOP = 0.10
PARKED_TURN_START = 0.50
SCAN_DELAY_SEC = 1.5
MAX_SCAN_SEC = 18.0

target_hsv = None
last_seen_side = 1
last_seen_time = 0.0
is_scanning = False
is_parked = False
is_turning = False
frame_count = 0
prev_gray_small = None
stuck_frames = 0


def pick_color(event, x, y, flags, param):
    global target_hsv, last_seen_time, is_parked
    if event == cv2.EVENT_LBUTTONDOWN and latest_frame is not None:
        y1, y2 = max(0, y - 2), min(latest_frame.shape[0], y + 3)
        x1, x2 = max(0, x - 2), min(latest_frame.shape[1], x + 3)
        patch = latest_frame[y1:y2, x1:x2]
        hsv_patch = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        med_h = int(np.median(hsv_patch[:, :, 0]))
        med_s = int(np.median(hsv_patch[:, :, 1]))
        med_v = int(np.median(hsv_patch[:, :, 2]))
        if med_v < 20 and med_s < 20:
            print("[Eyes Safety]: Refused to lock onto pitch-black pixel (0,0,0)!", flush=True)
            return
        target_hsv = (med_h, med_s, med_v)
        last_seen_time = time.time()
        is_parked = False
        print(f"Locked onto HSV: {target_hsv}", flush=True)
        react_event("You just locked onto your best friend and started following them. Say a short sassy confirmation.", LOCKED_LINE, priority="chat")


def prompt_chat_input():
    def _input_worker():
        try:
            msg = input("\n[Chat to Alt] Type message and press Enter: ").strip()
            if msg:
                handle_input_text(msg)
        except Exception:
            pass
    threading.Thread(target=_input_worker, daemon=True).start()


def run_vision_loop(stop_event=None):
    global latest_frame, clean_frame, auto_lock_center, target_hsv, last_seen_side, last_seen_time
    global is_scanning, is_parked, is_turning, frame_count, mode_idx, faces_enabled, ears_muted
    global scan_stop_turn_until, back_up_until, turn_override_until, prev_gray_small, stuck_frames, explore_mode, _explore_turn_dir, _next_explore_turn, _next_explore_comment

    cap = DirectWindowCapture()
    window_name = "Alt Vision Tracker (Click Target | M: Mode | E: Ears | T: Type | Q: Quit)"
    # Headless feed to ui.py
    # Mouse click handled in ui.py

    react_event("You just booted up in VRChat next to your best friend. Greet them with playful sass.", "Ready when you are!", priority="chat")

    try:
        while True:
            if stop_event and stop_event.is_set():
                break

            if idle_mode:
                time.sleep(0.25)
                if False:
                    break
                continue

            ret, raw_frame = cap.read()
            if not ret or raw_frame is None:
                blank = np.zeros((360, 640, 3), dtype=np.uint8)
                cv2.putText(blank, "WAITING FOR VRCHAT WINDOW...", (140, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 255), 2)
                latest_frame = blank
                time.sleep(0.1)
                if False:
                    break
                continue

            frame_count += 1
            frame = cv2.resize(raw_frame, (640, 360))
            clean_frame = frame.copy()
            del raw_frame
            clean_frame = frame.copy()
            latest_frame = frame
            h, w, _ = frame.shape

            if auto_lock_center:
                auto_lock_center = False
                cx, cy = w // 2, h // 2
                patch = frame[cy - 3:cy + 4, cx - 3:cx + 4]
                hsv_patch = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
                target_hsv = (
                    int(np.median(hsv_patch[:, :, 0])),
                    int(np.median(hsv_patch[:, :, 1])),
                    int(np.median(hsv_patch[:, :, 2])),
                )
                last_seen_time = time.time()
                is_parked = False
                print(f"[Eyes]: Auto-locked center target HSV: {target_hsv}", flush=True)
                react_event("You just locked onto the person right in front of you. Say a short playful confirmation.", LOCKED_LINE, priority="chat")

            look_left = 0
            look_right = 0
            move = 0.0
            target_found = False

            if target_hsv is not None:
                th, ts, tv = target_hsv
                hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

                low = np.array([max(0, th - 10), max(50, ts - 55), max(50, tv - 65)])
                high = np.array([min(179, th + 10), min(255, ts + 65), min(255, tv + 65)])

                mask = cv2.inRange(hsv, low, high)
                mask = cv2.erode(mask, None, iterations=2)
                mask = cv2.dilate(mask, None, iterations=3)
                if cv2.countNonZero(mask) > (w * h * 0.40):
                    target_hsv = None
                    print("[Eyes Safety]: Mask exceeded 40% of screen — auto-unlocked to save RAM/CPU!", flush=True)
                    continue

                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                valid_contours = [c for c in contours if cv2.contourArea(c) >= 120]

                if valid_contours:
                    largest = max(valid_contours, key=cv2.contourArea)
                    lx, ly, lw, lh = cv2.boundingRect(largest)
                    l_cx = lx + lw // 2
                    l_cy = ly + lh // 2

                    body_parts = []
                    for c in valid_contours:
                        cx, cy, cw, ch = cv2.boundingRect(c)
                        if abs((cx + cw // 2) - l_cx) < 90 and abs((cy + ch // 2) - l_cy) < 160:
                            body_parts.append(c)

                    all_points = np.vstack(body_parts)
                    x, y, bw, bh = cv2.boundingRect(all_points)

                    if bh >= MIN_BOX_HEIGHT:
                        target_found = True
                        last_seen_time = time.time()
                        if time.time() < scan_stop_turn_until:
                            scan_stop_turn_until = 0.0
                        if is_scanning:
                            is_scanning = False
                            if not stay_put:
                                react_event("You just spotted your best friend again after losing sight of them. React playfully.", FOUND_LINES, priority="status")

                        center_x = x + bw // 2
                        offset_x = (center_x - (w / 2)) / (w / 2)
                        last_seen_side = -1 if offset_x < 0 else 1

                        if not is_parked and bh >= PARK_HEIGHT:
                            is_parked = True
                        elif is_parked and bh < RESUME_WALK_HEIGHT:
                            is_parked = False

                        status = "STAYING PUT" if stay_put else ("PARKED (STILL)" if is_parked else "FOLLOWING")
                        cv2.rectangle(frame, (x, y), (x + bw, y + bh), (0, 255, 180), 2)
                        cv2.putText(frame, f"{status} | HEIGHT: {bh}px", (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 180), 2)

                        turn_threshold = PARKED_TURN_START if (is_parked or stay_put) else TURN_START
                        if not is_turning and abs(offset_x) > turn_threshold:
                            is_turning = True
                        elif is_turning and abs(offset_x) < TURN_STOP:
                            is_turning = False

                        if is_turning and (frame_count % 3 == 0):
                            if offset_x < 0:
                                look_left = 1
                            else:
                                look_right = 1

                        if not is_parked and not stay_put:
                            move = 0.28 if bh > (PARK_HEIGHT - 35) else WALK_SPEED

                if not target_found and not stay_put:
                    is_parked = False
                    is_turning = False
                    time_lost = time.time() - last_seen_time
                    if SCAN_DELAY_SEC <= time_lost <= (SCAN_DELAY_SEC + MAX_SCAN_SEC):
                        if not is_scanning:
                            is_scanning = True
                            react_event("Your best friend walked out of view and you are looking around for them. Say a short sassy line.", LOST_LINES, priority="chat")
                        if frame_count % 4 == 0:
                            if last_seen_side < 0:
                                look_left = 1
                            else:
                                look_right = 1
                        cv2.putText(frame, "LOOKING FOR YOU...", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 165, 255), 2)
                    elif time_lost > (SCAN_DELAY_SEC + MAX_SCAN_SEC):
                        cv2.putText(frame, "WAITING...", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 255), 2)
            elif explore_mode and not stay_put:
                move = 0.65
                now = time.time()
                if now >= _next_explore_turn:
                    _explore_turn_dir = random.choice([-1, 1])
                    turn_override_until = now + random.uniform(0.55, 1.15)
                    _next_explore_turn = now + random.uniform(4.0, 7.5)
                if now >= _next_explore_comment and BRAIN_AVAILABLE and latest_frame is not None:
                    _next_explore_comment = now + 22.0
                    def _explore_look():
                        desc = brain.ask_vision(clean_frame if clean_frame is not None else latest_frame, "what interesting thing do you see while exploring")
                        if desc and explore_mode:
                            say_line(desc, priority="chat")
                    threading.Thread(target=_explore_look, daemon=True).start()
                cv2.putText(frame, "EXPLORING ROOM... (SAY 'COME BACK' TO STOP)", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 200, 0), 2)
            else:
                cv2.putText(frame, "CLICK TARGET TO LOCK | VOICE & /COMMANDS READY", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 220, 255), 2)

            if move > 0.1 and frame_count % 10 == 0:
                gray_small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 36))
                if prev_gray_small is not None:
                    diff = float(np.mean(cv2.absdiff(gray_small, prev_gray_small)))
                    if diff < 1.8:
                        stuck_frames += 1
                        if stuck_frames >= 3:
                            stuck_frames = 0
                            back_up_until = time.time() + 0.55
                            scan_stop_turn_until = time.time() + 1.2
                            print("[Eyes]: Wall/corner detected — backing up & doing 90-degree scan turn!", flush=True)
                    else:
                        stuck_frames = 0
                prev_gray_small = gray_small

            if time.time() < back_up_until:
                move = -0.28

            if time.time() < scan_stop_turn_until and not target_found:
                move = 0.0
                phase = (time.time() * 1.4) % 1.0
                if phase < 0.55 and (frame_count % 2 == 0):
                    look_right = 1
                    look_left = 0

            if time.time() < turn_override_until:
                look_left = 0
                look_right = 1
                move = 0.0

            ear_status = "MUTED" if ears_muted else "ON"
            face_status = "ON" if faces_enabled else "OFF"
            cv2.putText(frame, f"MODE [M]: {SPEAK_MODES[mode_idx]} | EARS [E]: {ear_status} | FACE [F]: {face_status} | [T]: TYPE | [Q]: QUIT", (10, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

            osc.send_message("/input/LookLeft", look_left)
            osc.send_message("/input/LookRight", look_right)
            osc.send_message("/input/Vertical", move)

            if frame_count % 40 == 0:
                gc.collect()

            latest_frame = frame
            time.sleep(0.12)
            key = 255
            if key == ord('q'):
                break
            elif key == ord('m'):
                mode_idx = (mode_idx + 1) % len(SPEAK_MODES)
            elif key == ord('f'):
                faces_enabled = not faces_enabled
            elif key == ord('e'):
                ears_muted = not ears_muted
            elif key == ord('t'):
                prompt_chat_input()

    finally:
        if EARS_AVAILABLE:
            ears.stop_listening()
        osc.send_message("/input/LookLeft", 0)
        osc.send_message("/input/LookRight", 0)
        osc.send_message("/input/Vertical", 0.0)
        osc.send_message("/chatbox/input", ["Taking a break!", True])
        if cap is not None and hasattr(cap, "release"):
            cap.release()
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass


if __name__ == "__main__":
    run_vision_loop()
