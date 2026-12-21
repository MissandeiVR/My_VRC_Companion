import json
import os
import threading
from paths import DATA_DIR

MEMORY_PATH = os.path.join(DATA_DIR, "memories.json")
_mem_lock = threading.Lock()

def load_memories():
    with _mem_lock:
        if not os.path.exists(MEMORY_PATH):
            return []
        try:
            with open(MEMORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

def add_memory(fact):
    clean = str(fact).strip()
    if not clean:
        return False
    items = load_memories()
    if clean not in items:
        items.append(clean)
        with _mem_lock:
            with open(MEMORY_PATH, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2)
    return True
