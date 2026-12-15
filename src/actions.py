import os
import glob
import json
import threading
import time
from pythonosc import dispatcher, osc_server, udp_client

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
CONFIG_PATH = os.path.join(ROOT_DIR, "config.json")
AVATARS_DB_PATH = os.path.join(ROOT_DIR, "avatars.json")


def _load_config():
    defaults = {
        "osc_send_port": 9010,
        "osc_recv_port": 9011,
        "wine_prefix": "~/Games/vrchat-alt-prefix",
        "pet_wait_seconds": 18.0,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults


_cfg = _load_config()
OSC_IN_PORT = int(_cfg.get("osc_send_port", 9010))
OSC_OUT_PORT = int(_cfg.get("osc_recv_port", 9011))
osc_client = udp_client.SimpleUDPClient("127.0.0.1", OSC_IN_PORT)

BUILTIN_VRC_PARAMS = {
    "Viseme", "Voice", "GestureLeft", "GestureLeftWeight", "GestureRight", "GestureRightWeight",
    "AngularY", "VelocityX", "VelocityY", "VelocityZ", "Upright", "Grounded", "Seated",
    "AFK", "TrackingType", "VRMode", "MuteSelf", "InStation", "Earmuffs", "ScaleModified",
    "ScaleFactor", "ScaleFactorInverse", "EyeHeightAsMeters", "EyeHeightAsPercent", "IsLocal",
    "AvatarVersion", "IsOnFriendsList", "VRCEmote", "VRCFaceBlendH", "VRCFaceBlendV"
}


class CompanionActions:
    def __init__(self, on_react=None, on_pause_tracking=None, on_avatar_changed=None):
        self.on_react = on_react
        self.on_pause_tracking = on_pause_tracking
        self.on_avatar_changed = on_avatar_changed

        self.waiting_for_pets = False
        self.pet_timer = None
        self.current_posture = "stand"
        self.last_earpull_time = 0.0
        self.last_headpat_time = 0.0
        self.last_custom_touch_time = {}

        self.current_avatar_id = None
        self.current_avatar_name = "Unknown Avatar"
        self.avatar_parameters = []
        self.avatars_db = self._load_avatars_db()

        self.scan_latest_avatar_osc()
        self._start_osc_listener()

    # --- AVATAR OSC AUTO-DISCOVERY & PER-AVATAR PROFILES ---
    def _load_avatars_db(self):
        if os.path.exists(AVATARS_DB_PATH):
            try:
                with open(AVATARS_DB_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def save_avatars_db(self):
        try:
            with open(AVATARS_DB_PATH, "w", encoding="utf-8") as f:
                json.dump(self.avatars_db, f, indent=2)
        except Exception as e:
            print(f"[actions.py] Could not save avatars.json: {e}", flush=True)

    def get_avatar_profile(self, avtr_id=None):
        aid = avtr_id or self.current_avatar_id or "default"
        if aid not in self.avatars_db:
            self.avatars_db[aid] = {
                "name": self.current_avatar_name,
                "favorites": [],
                "voice_triggers": {},
                "touch_sensors": [
                    {
                        "param": "Headpat",
                        "type": "Float",
                        "threshold": 0.1,
                        "reaction_param": "Toggle/TailWiggle",
                        "reaction_value": True,
                        "duration": 4.5,
                        "spoken_lines": [],
                    },
                    {
                        "param": "Earpull_IsGrabbed",
                        "type": "Bool",
                        "threshold": 0.5,
                        "reaction_param": "Toggle/NoseTwitch",
                        "reaction_value": True,
                        "duration": 3.0,
                        "spoken_lines": [],
                    },
                ],
                "ignored_lines": [],
            }
        return self.avatars_db[aid]

    def _find_vrc_osc_folders(self):
        cfg = _load_config()
        candidates = []
        wp = cfg.get("wine_prefix", "")
        if wp:
            candidates.append(os.path.join(wp, "drive_c", "users", "*", "AppData", "LocalLow", "VRChat", "VRChat", "OSC"))
        # Windows native LocalLow
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            low = os.path.join(os.path.dirname(local_app), "LocalLow", "VRChat", "VRChat", "OSC")
            candidates.append(low)
        # Linux default Steam Proton path
        home = os.path.expanduser("~")
        candidates.append(os.path.join(home, ".local/share/Steam/steamapps/compatdata/438100/pfx/drive_c/users/*/AppData/LocalLow/VRChat/VRChat/OSC"))

        found = []
        for pat in candidates:
            found.extend(glob.glob(pat))
        return found

    def scan_latest_avatar_osc(self, specific_avtr_id=None):
        osc_dirs = self._find_vrc_osc_folders()
        json_files = []
        for d in osc_dirs:
            if specific_avtr_id:
                json_files.extend(glob.glob(os.path.join(d, "*", "Avatars", f"{specific_avtr_id}.json")))
            else:
                json_files.extend(glob.glob(os.path.join(d, "*", "Avatars", "avtr_*.json")))

        if not json_files:
            return []

        newest = max(json_files, key=os.path.getmtime)
        try:
            with open(newest, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            self.current_avatar_id = data.get("id", os.path.splitext(os.path.basename(newest))[0])
            self.current_avatar_name = data.get("name", self.current_avatar_id)
            params = []
            for p in data.get("parameters", []):
                name = p.get("name", "")
                inp = p.get("input")
                if not name or name in BUILTIN_VRC_PARAMS or not inp:
                    continue
                params.append({
                    "name": name,
                    "address": inp.get("address", f"/avatar/parameters/{name}"),
                    "type": inp.get("type", "Bool"),
                })
            self.avatar_parameters = params
            prof = self.get_avatar_profile(self.current_avatar_id)
            prof["name"] = self.current_avatar_name
            self.save_avatars_db()
            print(f"[Avatar OSC]: Loaded '{self.current_avatar_name}' ({len(params)} custom parameters)", flush=True)
            if self.on_avatar_changed:
                self.on_avatar_changed(self.current_avatar_id, self.current_avatar_name, params)
            return params
        except Exception as e:
            print(f"[Avatar OSC Scan Error]: {e}", flush=True)
            return []

    def send_param(self, param_name, value):
        addr = param_name if param_name.startswith("/") else f"/avatar/parameters/{param_name}"
        osc_client.send_message(addr, value)

    # --- 1. POSTURES (GoGo Loco / GoGo Loco Beyond + Non-GoGo Fallback) ---
    def _has_gogo(self):
        return any(p.get("name", "").startswith("Go/") for p in self.avatar_parameters)

    def _send_desktop_key(self, key_char):
        if not _load_config().get("faces_enabled", True):
            return
        import subprocess, shutil
        try:
            if shutil.which("ydotool"):
                kc = {"c": "46", "z": "44", "space": "57"}.get(key_char.lower())
                if kc:
                    if shutil.which("wmctrl"):
                        subprocess.run(["wmctrl", "-a", "VRChat"], check=False)
                        time.sleep(0.08)
                    subprocess.run(["ydotool", "key", f"{kc}:1", f"{kc}:0"], check=False)
                    return
            if shutil.which("xdotool"):
                prev = subprocess.run(["xdotool", "getactivewindow"], capture_output=True, text=True).stdout.strip()
                wins = subprocess.run(["xdotool", "search", "--name", "VRChat"], capture_output=True, text=True).stdout.splitlines()
                if wins:
                    target_win = wins[-1]
                    subprocess.run(["xdotool", "windowactivate", "--sync", target_win], check=False)
                    time.sleep(0.06)
                    subprocess.run(["xdotool", "key", "--clearmodifiers", key_char], check=False)
                    time.sleep(0.06)
                    if prev and prev != target_win:
                        subprocess.run(["xdotool", "windowactivate", prev], check=False)
                    return
            if os.name == "nt":
                import ctypes
                vk = {"c": 0x43, "z": 0x5A, "space": 0x20}.get(key_char.lower(), 0x43)
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        except Exception as e:
            print(f"[Posture Fallback]: Could not send key '{key_char}': {e}", flush=True)

    def _trigger_gogo_pose(self, emote_id):
        def _pulse():
            osc_client.send_message("/avatar/parameters/Go/Pose", False)
            time.sleep(0.06)
            osc_client.send_message("/avatar/parameters/VRCEmote", int(emote_id))
            osc_client.send_message("/avatar/parameters/Go/Pose", True)
            time.sleep(0.25)
            osc_client.send_message("/avatar/parameters/VRCEmote", 0)
        threading.Thread(target=_pulse, daemon=True).start()

    def sit(self, sit_emote_id=246):
        if self.current_posture == "sit":
            return
        prev = self.current_posture
        self.current_posture = "sit"
        if self.on_pause_tracking:
            self.on_pause_tracking(True)
        if not self._has_gogo():
            self._send_desktop_key("c")
            return
        def _sit_seq():
            osc_client.send_message("/avatar/parameters/VRCEmote", 255)
            osc_client.send_message("/avatar/parameters/Go/Pose", False)
            time.sleep(0.15)
            osc_client.send_message("/avatar/parameters/VRCEmote", 0)
            osc_client.send_message("/avatar/parameters/Go/Prone", False)
            osc_client.send_message("/avatar/parameters/Go/Crouch", False)
            self._trigger_gogo_pose(sit_emote_id)
        threading.Thread(target=_sit_seq, daemon=True).start()

    def lay(self, lay_emote_id=242):
        if self.current_posture == "lay":
            return
        prev = self.current_posture
        self.current_posture = "lay"
        if self.on_pause_tracking:
            self.on_pause_tracking(True)
        if not self._has_gogo():
            self._send_desktop_key("z")
            return
        def _lay_seq():
            osc_client.send_message("/avatar/parameters/VRCEmote", 255)
            osc_client.send_message("/avatar/parameters/Go/Pose", False)
            time.sleep(0.15)
            osc_client.send_message("/avatar/parameters/VRCEmote", 0)
            osc_client.send_message("/avatar/parameters/Go/Crouch", False)
            osc_client.send_message("/avatar/parameters/Go/Prone", False)
            self._trigger_gogo_pose(lay_emote_id)
        threading.Thread(target=_lay_seq, daemon=True).start()

    def stand(self, resume_tracking=True):
        prev = self.current_posture
        self.current_posture = "stand"
        if not self._has_gogo():
            if prev == "sit":
                self._send_desktop_key("c")
            elif prev == "lay":
                self._send_desktop_key("z")
            if resume_tracking and self.on_pause_tracking:
                self.on_pause_tracking(False)
            return
        def _reset_pose():
            osc_client.send_message("/avatar/parameters/VRCEmote", 255)
            osc_client.send_message("/avatar/parameters/Go/Pose", False)
            time.sleep(0.25)
            osc_client.send_message("/avatar/parameters/VRCEmote", 0)
        threading.Thread(target=_reset_pose, daemon=True).start()
        osc_client.send_message("/avatar/parameters/Go/Stationary", False)
        osc_client.send_message("/avatar/parameters/Go/Crouch", False)
        osc_client.send_message("/avatar/parameters/Go/CrouchIdle", 0)
        osc_client.send_message("/avatar/parameters/Go/Prone", False)
        osc_client.send_message("/avatar/parameters/Go/ProneIdle", 0)
        osc_client.send_message("/avatar/parameters/Go/StandIdle", 0)
        if resume_tracking and self.on_pause_tracking:
            self.on_pause_tracking(False)

    # --- 2. MANUAL D-PAD BODY STEERING ---
    def manual_move(self, vertical=0.0, horizontal=0.0, look_horizontal=0.0, duration=0.45):
        def _step():
            if vertical != 0.0:
                osc_client.send_message("/input/Vertical", float(vertical))
            if horizontal != 0.0:
                osc_client.send_message("/input/Horizontal", float(horizontal))
            if look_horizontal < 0:
                osc_client.send_message("/input/LookLeft", 1)
            elif look_horizontal > 0:
                osc_client.send_message("/input/LookRight", 1)
            time.sleep(duration)
            osc_client.send_message("/input/Vertical", 0.0)
            osc_client.send_message("/input/Horizontal", 0.0)
            osc_client.send_message("/input/LookLeft", 0)
            osc_client.send_message("/input/LookRight", 0)
        threading.Thread(target=_step, daemon=True).start()

    def manual_jump(self):
        def _jump():
            for _ in range(4):
                osc_client.send_message("/input/Jump", 1)
            time.sleep(0.08)
            osc_client.send_message("/input/Jump", 0)
        threading.Thread(target=_jump, daemon=True).start()

    # --- 3. CUTE AVATAR ANIMATIONS ---
    def wiggle_tail(self, duration=4.0, speed=0.8):
        def _run():
            osc_client.send_message("/avatar/parameters/TailWiggleSpeed", float(speed))
            osc_client.send_message("/avatar/parameters/Toggle/TailWiggle", True)
            time.sleep(duration)
            osc_client.send_message("/avatar/parameters/Toggle/TailWiggle", False)
        threading.Thread(target=_run, daemon=True).start()

    def twitch_nose(self, duration=2.5):
        def _run():
            osc_client.send_message("/avatar/parameters/Toggle/NoseTwitch", True)
            time.sleep(duration)
            osc_client.send_message("/avatar/parameters/Toggle/NoseTwitch", False)
        threading.Thread(target=_run, daemon=True).start()

    def trigger_emote(self, emote_id, duration=3.5):
        def _run():
            osc_client.send_message("/avatar/parameters/VRCEmote", int(emote_id))
            if duration > 0:
                time.sleep(duration)
                osc_client.send_message("/avatar/parameters/VRCEmote", 0)
        threading.Thread(target=_run, daemon=True).start()

    def set_expression(self, mood="smile", duration=3.5):
        # Standard VRChat GestureLeft/GestureRight mapping (1=Fist, 2=Open, 3=Point, 4=Peace, 5=RockNRoll, 6=Gun, 7=ThumbsUp)
        mood_map = {
            "neutral": (0, 0, "neutral"),
            "angry": (1, 0, "angry"),
            "surprised": (2, 0, "open"),
            "point": (3, 0, "point"),
            "happy": (4, 0, "peace"),
            "smile": (4, 0, "peace"),
            "smug": (5, 0, "rock"),
            "giggle": (4, 4, "peace"),
            "wink": (5, 0, "rock"),
            "blush": (6, 0, "gun"),
            "sad": (7, 0, "thumbs_up"),
        }
        gl, gr, gesture_name = mood_map.get(mood.lower(), (4, 0, "peace"))
        has_ft = any(p.get("name", "").startswith("FT/v2/") for p in self.avatar_parameters)

        def _run():
            if has_ft:
                ft_presets = {
                    "smile": {"FT/v2/SmileFrownLeft": 0.75, "FT/v2/SmileFrownRight": 0.75, "FT/v2/EyeSquintLeft": 0.35, "FT/v2/EyeSquintRight": 0.35},
                    "happy": {"FT/v2/SmileFrownLeft": 0.9, "FT/v2/SmileFrownRight": 0.9, "FT/v2/EyeSquintLeft": 0.5, "FT/v2/EyeSquintRight": 0.5},
                    "smug": {"FT/v2/SmileFrownLeft": 0.65, "FT/v2/SmileFrownRight": -0.15, "FT/v2/BrowExpressionLeft": -0.3, "FT/v2/BrowExpressionRight": 0.4},
                    "wink": {"FT/v2/SmileFrownLeft": 0.7, "FT/v2/SmileFrownRight": 0.7, "FT/v2/EyeLidLeft": 0.0, "FT/v2/EyeLidRight": 1.0},
                    "angry": {"FT/v2/BrowExpressionLeft": -0.8, "FT/v2/BrowExpressionRight": -0.8, "FT/v2/SmileFrownLeft": -0.5, "FT/v2/SmileFrownRight": -0.5},
                    "sad": {"FT/v2/BrowExpressionLeft": 0.6, "FT/v2/BrowExpressionRight": 0.6, "FT/v2/SmileFrownLeft": -0.6, "FT/v2/SmileFrownRight": -0.6},
                    "surprised": {"FT/v2/BrowExpressionLeft": 0.85, "FT/v2/BrowExpressionRight": 0.85, "FT/v2/JawOpen": 0.55},
                    "blush": {"FT/v2/SmileFrownLeft": 0.5, "FT/v2/SmileFrownRight": 0.5, "FT/v2/CheekPuffSuckLeft": 0.3, "FT/v2/CheekPuffSuckRight": 0.3},
                }
                active = ft_presets.get(mood.lower(), ft_presets["smile"])
                for addr, val in active.items():
                    osc_client.send_message(f"/avatar/parameters/{addr}", float(val))
                if duration > 0 and mood.lower() != "neutral":
                    time.sleep(duration)
                    for addr in active:
                        osc_client.send_message(f"/avatar/parameters/{addr}", 0.0)
                return

            osc_client.send_message("/avatar/parameters/GestureLeft", int(gl))
            osc_client.send_message("/avatar/parameters/GestureRight", int(gr))
            try:
                import follower as _flw
                _h = getattr(_flw, "hands", None)
                if _h is None:
                    from hands import CompanionHands
                    _h = CompanionHands()
                if time.time() >= getattr(_h, "gesture_until", 0.0):
                    _h.set_gesture(gesture_name, hand="left", duration=duration)
            except Exception:
                pass
            if duration > 0 and (gl != 0 or gr != 0):
                time.sleep(duration)
                osc_client.send_message("/avatar/parameters/GestureLeft", 0)
                osc_client.send_message("/avatar/parameters/GestureRight", 0)
        threading.Thread(target=_run, daemon=True).start()

    # --- 4. "CAN I PET YOU?" TIMER & REACTIONS ---
    def start_petting_wait(self, timeout=None, sit_down=True):
        if timeout is None:
            timeout = float(_load_config().get("pet_wait_seconds", 18.0))
        self.waiting_for_pets = True
        if sit_down:
            self.sit()
        elif self.on_pause_tracking:
            self.on_pause_tracking(True)

        if self.pet_timer:
            self.pet_timer.cancel()

        self.pet_timer = threading.Timer(timeout, self._on_pet_timeout)
        self.pet_timer.daemon = True
        self.pet_timer.start()

    def _on_pet_timeout(self):
        if not self.waiting_for_pets:
            return
        self.waiting_for_pets = False
        self.stand(resume_tracking=True)
        prof = self.get_avatar_profile()
        custom_ignored = prof.get("ignored_lines", [])
        if self.on_react:
            if custom_ignored:
                import random
                self.on_react(None, literal_text=random.choice(custom_ignored))
            else:
                self.on_react("You asked to pet me, waited still, and never got any headpats. Complain playfully!")

    def _handle_headpat(self, address, value):
        if float(value) <= 0.1:
            return
        now = time.time()
        if now - self.last_headpat_time < 5.0:
            return
        self.last_headpat_time = now

        self.wiggle_tail(duration=4.5, speed=0.9)
        self.twitch_nose(duration=2.5)

        prof = self.get_avatar_profile()
        custom_lines = []
        for s in prof.get("touch_sensors", []):
            if s.get("param") == "Headpat" and s.get("spoken_lines"):
                custom_lines = s["spoken_lines"]
                break

        if self.waiting_for_pets:
            self.waiting_for_pets = False
            if self.pet_timer:
                self.pet_timer.cancel()
            if self.on_react:
                if custom_lines:
                    import random
                    self.on_react(None, literal_text=random.choice(custom_lines))
                else:
                    self.on_react("Someone finally gave you the headpats you were waiting for! React happily.")
            threading.Timer(4.0, lambda: self.stand(resume_tracking=True)).start()
        else:
            if self.on_react:
                if custom_lines:
                    import random
                    self.on_react(None, literal_text=random.choice(custom_lines))
                else:
                    self.on_react("Someone just patted your head out of nowhere! React happily.")

    def _handle_earpull(self, address, value):
        if not bool(value):
            return
        now = time.time()
        if now - self.last_earpull_time < 4.0:
            return
        self.last_earpull_time = now

        self.twitch_nose(duration=3.0)
        if self.on_react:
            self.on_react("Someone just grabbed and pulled your bunny ears! React playfully.")

    def _handle_any_param(self, address, *args):
        a_str = str(next((v for v in locals().values() if isinstance(v, str) and v.startswith("/")), "")); vals = [v for k, v in locals().items() if k != "self" and v != a_str];
        if any(k in a_str for k in ("Go/", "VRCEmote", "Upright", "Pose")): print(f"[GoGo Spy]: {a_str} = {vals}", flush=True)
        if not args:
            return
        param_name = address.replace("/avatar/parameters/", "")
        if param_name in ("Headpat", "Earpull_IsGrabbed"):
            return
        val = args[0]
        prof = self.get_avatar_profile()
        for sensor in prof.get("touch_sensors", []):
            if sensor.get("param") != param_name:
                continue
            try:
                num_val = float(val)
            except Exception:
                num_val = 1.0 if bool(val) else 0.0
            if num_val <= float(sensor.get("threshold", 0.5)):
                continue
            now = time.time()
            if now - self.last_custom_touch_time.get(param_name, 0.0) < 4.5:
                return
            self.last_custom_touch_time[param_name] = now

            r_param = sensor.get("reaction_param")
            r_val = sensor.get("reaction_value", True)
            r_dur = float(sensor.get("duration", 3.5))
            if r_param:
                def _pulse(rp=r_param, rv=r_val, rd=r_dur):
                    self.send_param(rp, rv)
                    if rd > 0 and isinstance(rv, bool):
                        time.sleep(rd)
                        self.send_param(rp, not rv)
                threading.Thread(target=_pulse, daemon=True).start()

            lines_list = sensor.get("spoken_lines", [])
            if self.on_react:
                if lines_list:
                    import random
                    self.on_react(None, literal_text=random.choice(lines_list))
                else:
                    self.on_react(f"Someone just touched or interacted with your {param_name}! React playfully.")

    def _on_avatar_change(self, address, *args):
        if args and isinstance(args[0], str):
            avtr_id = args[0]
            print(f"[OSC]: Avatar changed to {avtr_id}", flush=True)
            threading.Timer(1.0, lambda: self.scan_latest_avatar_osc(avtr_id)).start()

    # --- 5. BACKGROUND OSC SENSOR LISTENER ---
    def _start_osc_listener(self):
        disp = dispatcher.Dispatcher()
        disp.map("/avatar/parameters/Headpat", self._handle_headpat)
        disp.map("/avatar/parameters/Earpull_IsGrabbed", self._handle_earpull)
        disp.map("/avatar/change", self._on_avatar_change)
        disp.set_default_handler(self._handle_any_param)

        def _serve():
            try:
                server = osc_server.ThreadingOSCUDPServer(("127.0.0.1", OSC_OUT_PORT), disp)
                server.serve_forever()
            except OSError as e:
                print(f"[actions.py] OSC listener port {OSC_OUT_PORT} busy or unavailable: {e}", flush=True)

        threading.Thread(target=_serve, daemon=True).start()
