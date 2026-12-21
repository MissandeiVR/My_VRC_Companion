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
import osc
import subprocess
import sys
import time
import vr_tracker


try:
    import openvr   #type: ignore
    OPENVR_LIB_AVAILABLE = True
except Exception:
    openvr = None
    OPENVR_LIB_AVAILABLE = False


def is_vr_running():
    """Returns True only if Alt VRChat is NOT in --no-vr mode and SteamVR/OpenVR or VRMode OSC is active."""
    try:
        if sys.platform.startswith("linux"):
            out = subprocess.check_output(["pgrep", "-af", "9010:127.0.0.1:9011"], text=True, stderr=subprocess.DEVNULL)
            if "--no-vr" in out:
                return False
    except Exception:
        pass

    if vr_tracker.is_in_vr():
        return True

    if not OPENVR_LIB_AVAILABLE:
        return False

    try:
        return bool(openvr.isRuntimeInstalled() and openvr.isHmdPresent())
    except Exception:
        return False


def get_hands_mode():
    """Returns 'vr' when OpenVR/SteamVR is active for the companion, otherwise 'desktop'."""
    return "vr" if is_vr_running() else "desktop"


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
    def __init__(self):
        self.mode = get_hands_mode()
        self.holding_item = False
        self.gesture_until = 0.0

    def set_gesture(self, gesture_name, hand="right", duration=3.5):
        """Triggers VRChat hand gestures strictly via OSC (zero desktop mouse/window focus interruption)."""
        code = GESTURE_MAP.get(gesture_name.lower().strip(), 0)
        self.gesture_until = time.time() + float(duration) if (code != 0 and duration > 0) else 0.0

        params = []
        if hand in ("right", "both"):
            params.append("/avatar/parameters/GestureRight")
        if hand in ("left", "both"):
            params.append("/avatar/parameters/GestureLeft")
        for p in params:
            osc.send_param(p, int(code))
        if code != 0 and duration > 0:
            import threading
            def _reset_osc():
                time.sleep(duration)
                for p in params:
                    osc.send_param(p, 0)
            threading.Thread(target=_reset_osc, daemon=True).start()
        return True


    def grab(self, hand="right"):
        """Triggers Grab/Fist strictly via VRChat OSC (zero desktop mouse or window focus calls)."""
        self.holding_item = True
        self.set_gesture("grab", hand=hand, duration=0)
        if hand in ("right", "both"):
            osc.send_input("/input/GrabRight", 1)
            osc.send_param("/avatar/parameters/GrabRight", True)
        if hand in ("left", "both"):
            osc.send_input("/input/GrabLeft", 1)
            osc.send_param("/avatar/parameters/GrabLeft", True)
        print(f"[Hands OSC]: Grab triggered ({hand}).", flush=True)
        return True

    def drop(self, hand="right"):
        """Releases Grab/Fist strictly via VRChat OSC."""
        self.holding_item = False
        self.set_gesture("neutral", hand=hand, duration=0)
        if hand in ("right", "both"):
            osc.send_input("/input/GrabRight", 0)
            osc.send_input("/input/DropRight", 1)
            osc.send_param("/avatar/parameters/GrabRight", False)
            time.sleep(0.05)
            osc.send_input("/input/DropRight", 0)
        if hand in ("left", "both"):
            osc.send_input("/input/GrabLeft", 0)
            osc.send_input("/input/DropLeft", 1)
            osc.send_param("/avatar/parameters/GrabLeft", False)
            time.sleep(0.05)
            osc.send_input("/input/DropLeft", 0)
        print(f"[Hands OSC]: Drop triggered ({hand}).", flush=True)
        return True

    def interact(self, hand="right"):
        """Triggers Use/Interact strictly via VRChat OSC."""
        self.set_gesture("point", hand=hand, duration=1.5)
        if hand in ("right", "both"):
            osc.send_input("/input/UseRight", 1)
            time.sleep(0.1)
            osc.send_input("/input/UseRight", 0)
        if hand in ("left", "both"):
            osc.send_input("/input/UseLeft", 1)
            time.sleep(0.1)
            osc.send_input("/input/UseLeft", 0)
        print(f"[Hands OSC]: Interact triggered ({hand}).", flush=True)
        return True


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
