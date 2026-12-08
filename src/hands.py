"""
hands.py - Companion Hand & Interaction Controller (v2.1)

[DEV NOTE / EASTER EGG]:
If you're reading this in the source code... yes, full OpenVR virtual hand
tracking (grabbing props, pointing, and headpats in SteamVR) is already being
wired up for a future update! Right now, if SteamVR/OpenVR isn't active or
Alt VRChat is running in --no-vr desktop mode, this module automatically falls
back to desktop interactions and OSC hand gestures.
"""

import os
import subprocess
import sys
import time

try:
    import openvr   #type: ignore
    OPENVR_LIB_AVAILABLE = True
except Exception:
    openvr = None
    OPENVR_LIB_AVAILABLE = False


def is_vr_running():
    """Returns True only if Alt VRChat is NOT in --no-vr mode and SteamVR/OpenVR is active."""
    try:
        if sys.platform.startswith("linux"):
            out = subprocess.check_output(["pgrep", "-af", "9010:127.0.0.1:9011"], text=True, stderr=subprocess.DEVNULL)
            if "--no-vr" in out:
                return False
    except Exception:
        pass

    if not OPENVR_LIB_AVAILABLE:
        return False

    try:
        return bool(openvr.isRuntimeInstalled() and openvr.isHmdPresent())
    except Exception:
        return False


def get_hands_mode():
    """Returns 'vr' when OpenVR/SteamVR is active for the companion, otherwise 'desktop'."""
    return "vr" if is_vr_running() else "desktop"


try:
    from pythonosc.udp_client import SimpleUDPClient
    OSC_AVAILABLE = True
except Exception:
    SimpleUDPClient = None
    OSC_AVAILABLE = False

# [DEV NOTE]: VRChat built-in GestureLeft / GestureRight integer codes:
# 0=Neutral, 1=Fist, 2=HandOpen, 3=FingerPoint, 4=Victory/Peace, 5=RockNRoll, 6=HandGun, 7=ThumbsUp
GESTURE_MAP = {
    "neutral": 0,
    "reset": 0,
    "fist": 1,
    "grab": 1,
    "open": 2,
    "wave": 2,
    "point": 3,
    "peace": 4,
    "victory": 4,
    "rock": 5,
    "gun": 6,
    "thumbs_up": 7,
    "thumbs up": 7,
}


class CompanionHands:
    def __init__(self, osc_ip="127.0.0.1", osc_port=9010):
        self.mode = get_hands_mode()
        self.osc = SimpleUDPClient(osc_ip, osc_port) if OSC_AVAILABLE else None
        self.holding_item = False
        self.gesture_until = 0.0

    def set_gesture(self, gesture_name, hand="right", duration=3.5):
        """Triggers VRChat hand gestures via Desktop Shift+F1..F8 keys (in --no-vr) and OSC."""
        code = GESTURE_MAP.get(gesture_name.lower().strip(), 0)
        self.gesture_until = time.time() + float(duration) if (code != 0 and duration > 0) else 0.0

        if self.mode == "desktop":
            self._desktop_gesture_key(code)
            if code != 0 and duration > 0:
                import threading
                def _reset_desktop():
                    time.sleep(duration)
                    self._desktop_gesture_key(0)
                threading.Thread(target=_reset_desktop, daemon=True).start()

        if self.osc:
            params = []
            if hand in ("right", "both"):
                params.append("/avatar/parameters/GestureRight")
            if hand in ("left", "both"):
                params.append("/avatar/parameters/GestureLeft")
            for p in params:
                self.osc.send_message(p, int(code))
            if code != 0 and duration > 0:
                import threading
                def _reset_osc():
                    time.sleep(duration)
                    for p in params:
                        self.osc.send_message(p, 0)
                threading.Thread(target=_reset_osc, daemon=True).start()
        return True

    def _find_alt_vrc_window(self):
        """Finds the 854x480 Alt VRChat XWayland window ID so keys/clicks work without stealing focus."""
        try:
            wids = subprocess.check_output(["xdotool", "search", "--name", "VRChat"], text=True, stderr=subprocess.DEVNULL).splitlines()
            for wid in wids:
                geom = subprocess.check_output(["xdotool", "getwindowgeometry", "--shell", wid], text=True, stderr=subprocess.DEVNULL)
                if "WIDTH=854" in geom or "HEIGHT=480" in geom:
                    return wid.strip()
            if wids:
                return wids[-1].strip()
        except Exception:
            pass
        return None
    def _ydotool_env(self):
        env = os.environ.copy()
        sock = f"/run/user/{os.getuid()}/.ydotool_socket" if hasattr(os, "getuid") else "/run/user/1000/.ydotool_socket"
        if os.path.exists(sock):
            env["YDOTOOL_SOCKET"] = sock
        return env

    def _focus_alt_vrc_wayland(self):
        """Focuses the Alt VRChat window via KDE KWin DBus (zero cursor movement) with raw-pixel fallback."""
        wid = self._find_alt_vrc_window()
        if not wid:
            return False
        try:
            subprocess.run(["xdotool", "windowmap", wid], stderr=subprocess.DEVNULL, timeout=1.0)
            import shutil, tempfile
            qdbus = shutil.which("qdbus-qt6") or shutil.which("qdbus")
            if qdbus:
                js = 'workspace.windowList().forEach(w => { if (w.caption === "VRChat" && w.width <= 900) { workspace.activeWindow = w; } });'
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                    tf.write(js)
                    js_path = tf.name
                try:
                    num = subprocess.check_output([qdbus, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", js_path], text=True, stderr=subprocess.DEVNULL).strip()
                    subprocess.run([qdbus, "org.kde.KWin", f"/Scripting/Script{num}", "org.kde.kwin.Script.run"], stderr=subprocess.DEVNULL, timeout=1.0)
                    time.sleep(0.08)
                    return True
                finally:
                    os.unlink(js_path)

            geom = subprocess.check_output(["xdotool", "getwindowgeometry", "--shell", wid], text=True, stderr=subprocess.DEVNULL)
            vals = {k.strip(): int(v.strip()) for line in geom.splitlines() if "=" in line for k, v in [line.split("=", 1)]}
            px = vals.get("X", 0) + 65
            py = vals.get("Y", 0) + 12
            env = self._ydotool_env()
            subprocess.run(["ydotool", "mousemove", "--absolute", "-x", str(px), "-y", str(py)], env=env, stderr=subprocess.DEVNULL, timeout=1.0)
            time.sleep(0.04)
            subprocess.run(["ydotool", "click", "0xC0"], env=env, stderr=subprocess.DEVNULL, timeout=1.0)
            time.sleep(0.08)
            return True
        except Exception:
            return False

    def _desktop_gesture_key(self, code):
        """Sends Shift + F1..F8 via kernel uinput (ydotool) after focusing Alt VRChat."""
        try:
            idx = max(0, min(7, int(code)))
            if sys.platform.startswith("linux"):
                self._focus_alt_vrc_wayland()
                fkey = 59 + idx  # Linux evdev: 59=F1 .. 66=F8, 42=LeftShift
                env = self._ydotool_env()
                subprocess.run(["ydotool", "key", "42:1"], env=env, stderr=subprocess.DEVNULL, timeout=1.0)
                time.sleep(0.06)
                subprocess.run(["ydotool", "key", f"{fkey}:1", f"{fkey}:0"], env=env, stderr=subprocess.DEVNULL, timeout=1.0)
                time.sleep(0.06)
                subprocess.run(["ydotool", "key", "42:0"], env=env, stderr=subprocess.DEVNULL, timeout=1.0)
                return True
            elif sys.platform == "win32":
                import ctypes
                vk_f = 0x70 + idx
                ctypes.windll.user32.keybd_event(0x10, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.keybd_event(vk_f, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.keybd_event(vk_f, 0, 0x0002, 0)
                ctypes.windll.user32.keybd_event(0x10, 0, 0x0002, 0)
                return True
        except Exception:
            pass
        return False

    def grab(self):
        """Picks up a nearby object (OpenVR controller grip in VR, or left-click in Desktop)."""
        if self.mode == "vr":
            return self._vr_grab()
        self.holding_item = True
        self.set_gesture("fist", hand="right", duration=0)
        return self._desktop_click(button="left")

    def drop(self):
        """Drops a held object (OpenVR release in VR, or right-click / gesture reset in Desktop)."""
        if self.mode == "vr":
            return self._vr_release()
        self.holding_item = False
        self.set_gesture("neutral", hand="right", duration=0)
        return self._desktop_click(button="right")

    def interact(self):
        """Interacts with a world button or switch (Left-Click crosshair in Desktop, trigger in VR)."""
        if self.mode == "vr":
            return self._vr_interact()
        return self._desktop_click(button="left")

    def _desktop_click(self, button="left"):
        """[DEV NOTE]: Focuses Alt VRChat via KWin and clicks at current crosshair without moving cursor."""
        try:
            if sys.platform.startswith("linux"):
                self._focus_alt_vrc_wayland()
                time.sleep(0.15)
                code = "0xC0" if button == "left" else "0xC1"
                subprocess.run(["ydotool", "click", code], env=self._ydotool_env(), stderr=subprocess.DEVNULL, timeout=1.0)
                return True
            elif sys.platform == "win32":
                import ctypes
                down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
                ctypes.windll.user32.mouse_event(down, 0, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.mouse_event(up, 0, 0, 0, 0)
                return True
        except Exception:
            pass
        return False

    # --- [DEV NOTE / EASTER EGG]: Future OpenVR Virtual Hand Hooks (v2.2+) ---
    # Once virtual SteamVR controller drivers are wired up, these three methods will
    # send real 6DOF hand poses & trigger/grip states instead of desktop clicks!
    def _vr_grab(self):
        self.holding_item = True
        return False

    def _vr_release(self):
        self.holding_item = False
        return False

    def _vr_interact(self):
        return False

if __name__ == "__main__":
    print(f"[Hands Self-Test]: Mode = {get_hands_mode()} (openvr installed = {OPENVR_LIB_AVAILABLE})")
