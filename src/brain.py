import re
import os
import gc
import json
import base64
import threading
import cv2
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
ACTIVE_PROFILE_FILE = os.path.join(ROOT_DIR, ".active_profile")
LORE_PATH = os.path.join(ROOT_DIR, "lore.txt")

OLLAMA_ENABLED = True
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"

DEFAULT_LORE = (
    "You are {companion_name}, a witty, playful, slightly sassy VRChat companion avatar who loves teasing "
    "{master_name} (your best friend) while still loyally hanging out with them. "
    "Give cheeky, fun banter—never mean, just playful sass. "
    "Keep every reply to 1 short sentence under 15 words with no asterisks, stage directions, or emojis."
)

_brain_lock = threading.Lock()
_ollama_req_lock = threading.Lock()
_chat_history = []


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
        "companion_name": "Nova",
        "master_name": "Creator",
        "ollama_chat_model": "llama3.2:1b",
        "ollama_vision_model": "moondream",
        "low_ram_mode": False,
        "unload_vram_on_idle": True,
    }
    cfg_path = _get_active_config_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception as e:
            print(f"[Brain Config Error]: {e}", flush=True)
    return defaults

def _build_system_prompt(cfg):
    if not os.path.exists(LORE_PATH):
        try:
            with open(LORE_PATH, "w", encoding="utf-8") as f:
                f.write(DEFAULT_LORE + "\n")
        except Exception:
            pass

    raw_lore = DEFAULT_LORE
    if os.path.exists(LORE_PATH):
        try:
            with open(LORE_PATH, "r", encoding="utf-8") as f:
                text = f.read().strip()
                if text:
                    raw_lore = text
        except Exception as e:
            print(f"[Brain Lore Read Error]: {e}", flush=True)

    c_name = cfg.get("companion_name", "Nova")
    m_name = cfg.get("master_name", "Creator")
    prompt = raw_lore.replace("{companion_name}", c_name).replace("{master_name}", m_name)
    if c_name not in prompt:
        prompt = f"Your name is {c_name} and your best friend is {m_name}. " + prompt
    prompt += (
        f" Speak ONLY out loud as {c_name} in first person (using 'I' and 'you'). "
        f"NEVER narrate actions, stage directions, or third-person stories like '{c_name} chuckles' or '{m_name} giggles'. "
        "Reply in 1 short spoken sentence under 18 words."
    )
    return prompt


def reset_history():
    with _brain_lock:
        _chat_history.clear()
    gc.collect()


def unload_vram():
    cfg = _load_config()
    for model_key in ("ollama_chat_model", "ollama_vision_model"):
        model_name = cfg.get(model_key)
        if not model_name:
            continue
        try:
            requests.post(
                OLLAMA_URL,
                json={"model": model_name, "messages": [], "keep_alive": 0},
                timeout=5.0,
            )
        except Exception:
            pass
    gc.collect()
    print("[Brain]: Unloaded Ollama models from VRAM/RAM.", flush=True)


def ask_ollama(user_prompt, fallback_text=None):
    if not OLLAMA_ENABLED:
        return fallback_text

    cfg = _load_config()
    sys_prompt = _build_system_prompt(cfg)
    model_name = cfg.get("ollama_chat_model", "llama3.2:1b")
    keep_alive = "15s" if cfg.get("low_ram_mode", False) else "60s"

    with _brain_lock:
        if not _chat_history or _chat_history[0].get("role") != "system":
            _chat_history[:] = [{"role": "system", "content": sys_prompt}]
        else:
            _chat_history[0]["content"] = sys_prompt

        messages = list(_chat_history) + [{"role": "user", "content": user_prompt}]

    try:
        with _ollama_req_lock:
            opts = {"num_predict": 40, "temperature": 0.75}
            if cfg.get("low_ram_mode", False):
                opts["num_gpu"] = 0
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model": model_name,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": keep_alive,
                    "options": opts,
                },
                timeout=60.0,
            )
            if resp.status_code >= 500:
                opts["num_gpu"] = 0
                resp = requests.post(
                    OLLAMA_URL,
                    json={
                        "model": model_name,
                        "messages": messages,
                        "stream": False,
                        "keep_alive": keep_alive,
                        "options": opts,
                    },
                    timeout=60.0,
                )
        resp.raise_for_status()
        reply = resp.json()["message"]["content"].strip().replace('"', '')
        reply = re.sub(r'\*[^*]+\*', '', reply).strip()
        reply = " ".join(reply.split())
        if reply:
            with _brain_lock:
                _chat_history.append({"role": "user", "content": user_prompt})
                _chat_history.append({"role": "assistant", "content": reply})
                if len(_chat_history) > 13:
                    _chat_history[:] = [_chat_history[0]] + _chat_history[-12:]
            return reply
    except Exception as e:
        print(f"[Brain Error]: {e}", flush=True)
    finally:
        del messages
        gc.collect()

    return fallback_text


def ask_vision(frame_bgr, question="Describe what you see in front of you or read any visible text."):
    cfg = _load_config()
    vision_model = cfg.get("ollama_vision_model", "moondream")
    small = None
    buf = None
    b64_img = None

    try:
        small = cv2.resize(frame_bgr, (256, 144))
        _, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        b64_img = base64.b64encode(buf).decode("utf-8")

        q_lower = question.lower()
        if "read" in q_lower:
            prompt_text = "Read any text shown in this picture."
        elif "where" in q_lower or "location" in q_lower or "landmark" in q_lower:
            prompt_text = "Briefly name the room, furniture, or landmarks visible around you in one short sentence."
        else:
            prompt_text = "Describe what is in this picture in one short sentence."

        with _ollama_req_lock:
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model": vision_model,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt_text,
                            "images": [b64_img],
                        }
                    ],
                    "stream": False,
                    "keep_alive": 0 if cfg.get("low_ram_mode", False) else "60s",
                    "options": {"num_predict": 75, "temperature": 0.6, "num_gpu": 0},
                },
                timeout=90.0,
            )
        resp.raise_for_status()
        raw_desc = resp.json()["message"]["content"].strip().replace('"', '')
        print(f"[Vision]: {raw_desc}", flush=True)
        for prefix in ("The image presents ", "The image shows ", "This image shows ", "In this image, ", "The picture shows "):
            if raw_desc.lower().startswith(prefix.lower()):
                raw_desc = raw_desc[len(prefix):]
                break
        clean_alpha = "".join(c for c in raw_desc if c.isalnum())
        if len(clean_alpha) < 3:
            return "Hmm, I see a blurry scene in front of me!"
        if "read" in q_lower:
            return f"It looks like it says: {raw_desc}"
        return ask_ollama(f"I just looked through my eyes in VRChat and saw: {raw_desc}. Tell my friend what I see in 1 short, cute, natural first-person sentence without mentioning images, screens, or cameras!", fallback_text=f"I see {raw_desc}")
    except Exception as e:
        print(f"[Vision Error]: {e}", flush=True)
        return "My eyes are a little blurry right now!"
    finally:
        del small, buf, b64_img
        gc.collect()