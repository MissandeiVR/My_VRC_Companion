import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
DATA_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
ACTIVE_PROFILE_FILE = os.path.join(DATA_DIR, ".active_profile")
LORE_PATH = os.path.join(DATA_DIR, "lore.txt")


def get_active_config_path():
    if os.path.exists(ACTIVE_PROFILE_FILE):
        try:
            with open(ACTIVE_PROFILE_FILE, "r", encoding="utf-8") as f:
                name = os.path.basename(f.read().strip())
            if name.startswith("config") and name.endswith(".json"):
                cand = os.path.join(DATA_DIR, name)
                if os.path.exists(cand):
                    return cand
        except Exception:
            pass
    return CONFIG_PATH

