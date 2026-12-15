import os
import time
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
LORE_PATH = os.path.join(ROOT_DIR, "lore.txt")


def handle_slash_command(raw_text, follower_mod, supervisor):
    text = raw_text.strip()
    lower = text.lower()

    if any(p in lower for p in ["restart ears", "reset ears"]):
        supervisor.restart_ears()
        follower_mod.say_line("Ears restarted!")
        return True
    if any(p in lower for p in ["restart vision", "restart eyes", "reset vision"]):
        supervisor.restart_vision()
        follower_mod.say_line("Vision tracker restarted!")
        return True
    if any(p in lower for p in ["restart brain", "flush ram", "reset brain"]):
        supervisor.restart_brain()
        follower_mod.say_line("Brain memory cleared and reloaded!")
        return True
    if any(p in lower for p in ["restart voice", "reset voice"]):
        supervisor.restart_voice()
        follower_mod.say_line("Voice engine refreshed!")
        return True
    if any(p in lower for p in ["restart all", "reset all"]):
        supervisor.restart_all()
        follower_mod.say_line("All subsystems refreshed!")
        return True

    if not text.startswith("/"):
        return False

    parts = text.split(" ", 1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if cmd == "/help":
        print("[Command]: /idle | /wake | /explore | /happy | /stats | /restart [ears|vision|voice|brain] | /sit | /lay | /stand | /look | /180 | /grab | /drop | /interact | /point | /peace | /thumbsup | /gun | /neutral | /open | /lore <text> | /kill", flush=True)
        return True
    if cmd in ("/kill", "/quit", "/exit"):
        print("[Command]: Shutting down My VRC Companion...", flush=True)
        follower_mod.say_line("Going offline now, bye bye!")
        if hasattr(supervisor, "shutdown"):
            threading.Thread(target=supervisor.shutdown, daemon=True).start()
        else:
            def _delayed_exit():
                time.sleep(0.6)
                os._exit(0)
            threading.Thread(target=_delayed_exit, daemon=True).start()
        return True
    if cmd == "/idle":
        follower_mod.set_idle_mode(True)
        return True
    if cmd == "/wake":
        follower_mod.set_idle_mode(False)
        return True
    if cmd == "/stats":
        ram_mb = supervisor.get_ram_mb()
        status = "IDLE" if follower_mod.idle_mode else ("STAY" if follower_mod.stay_put else "FOLLOW")
        print(f"[Stats]: Status={status} | RAM={ram_mb:.0f} MB | Mode={follower_mod.SPEAK_MODES[follower_mod.mode_idx]}", flush=True)
        return True
    if cmd == "/restart":
        target = arg.lower()
        if "ear" in target:
            supervisor.restart_ears()
            follower_mod.say_line("Ears restarted!")
        elif "vis" in target or "eye" in target:
            supervisor.restart_vision()
            follower_mod.say_line("Vision restarted!")
        elif "voice" in target:
            supervisor.restart_voice()
            follower_mod.say_line("Voice refreshed!")
        else:
            supervisor.restart_brain()
            follower_mod.say_line("Brain refreshed and RAM flushed!")
        return True
    if cmd == "/sit":
        follower_mod.handle_input_text("sit down")
        return True
    if cmd == "/lay":
        follower_mod.handle_input_text("lay down")
        return True
    if cmd == "/stand":
        follower_mod.handle_input_text("stand up")
        return True
    if cmd == "/look":
        follower_mod.handle_input_text("look at me")
        return True
    if cmd == "/180":
        follower_mod.handle_input_text("180")
        return True
    if cmd == "/lore" and arg:
        with open(LORE_PATH, "w", encoding="utf-8") as f:
            f.write(arg + "\n")
        supervisor.restart_brain()
        follower_mod.say_line("Updated my personality lore!")
        return True
    if cmd in ("/grab", "/pickup"):
        if getattr(follower_mod, "hands", None):
            follower_mod.hands.grab()
        follower_mod.say_line("Got it! *grabs item*", priority="chat")
        return True
    if cmd == "/drop":
        if getattr(follower_mod, "hands", None):
            follower_mod.hands.drop()
        follower_mod.say_line("Okay, letting go!", priority="chat")
        return True
    if cmd == "/interact":
        if getattr(follower_mod, "hands", None):
            follower_mod.hands.interact()
        follower_mod.say_line("Boop! *interacts*", priority="chat")
        return True
    if cmd == "/explore":
        if hasattr(follower_mod, "set_explore_mode"):
            follower_mod.set_explore_mode(True)
        else:
            follower_mod.handle_input_text("go explore")
        return True
    if cmd == "/happy":
        follower_mod.handle_input_text("/happy")
        return True    
    if cmd in ("/point", "/peace", "/thumbsup", "/gun", "/neutral", "/open"):
        if getattr(follower_mod, "hands", None):
            g_map = {
                "/point": "point",
                "/peace": "peace",
                "/thumbsup": "thumbs_up",
                "/gun": "gun",
                "/neutral": "neutral",
                "/open": "open",
            }
            dur = 0 if cmd == "/neutral" else 4.0
            follower_mod.hands.set_gesture(g_map[cmd], hand="right", duration=dur)
        follower_mod.say_line("Back to normal!" if cmd == "/neutral" else "Like this?~", priority="chat")
        return True

    return False
