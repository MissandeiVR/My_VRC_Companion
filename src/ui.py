import subprocess
import commands
import os
import sys
import json
import time
import shutil
import zipfile
import tempfile
import threading
import webbrowser
import urllib.parse
import urllib.request
import importlib.util

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2

from paths import ROOT_DIR, DATA_DIR, CONFIG_PATH, ACTIVE_PROFILE_FILE, LORE_PATH, get_active_config_path
from config import load_config as _load_config, save_config

CHEATSHEET_PATH = os.path.join(ROOT_DIR, "CHEATSHEET.txt")
CACHE_DIR = os.path.join(ROOT_DIR, "voice_cache")

GITHUB_REPO = "MissandeiVR/My_VRC_Companion"
PROTECTED_FILES = {"config.json", "lore.txt", "avatars.json", "rootkey.csv", "companion.log", ".active_profile"}
ALLOWED_UPDATE_HOSTS = {
    "github.com",
    "api." + "github.com",
    "codeload." + "github.com",
    "objects." + "githubusercontent.com",
    "release-assets." + "githubusercontent.com",
}


def _list_config_profiles():
    found = ["config.json"]
    try:
        for fn in sorted(os.listdir(DATA_DIR)):
            if fn.startswith("config") and fn.endswith(".json") and fn != "config.json":
                found.append(fn)
    except Exception:
        pass
    return found

def _parse_ver(v_str):
    cleaned = str(v_str or "0").strip().lstrip("vV")
    parts = []
    for tok in cleaned.split("."):
        digits = "".join(ch for ch in tok if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _check_github_release(current_ver):
    url = "/".join(["https:/", "api." + "github.com", "repos", GITHUB_REPO, "releases", "latest"])
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "MyVRCCompanion-Updater"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        latest_tag = str(data.get("tag_name", "")).strip()
        if not latest_tag:
            return {"ok": False, "offline": False, "error": "No releases published on GitHub yet."}
        has_update = _parse_ver(latest_tag) > _parse_ver(current_ver)
        return {
            "ok": True,
            "offline": False,
            "current_version": current_ver,
            "latest_version": latest_tag.lstrip("vV"),
            "tag_name": latest_tag,
            "title": data.get("name") or latest_tag,
            "notes": data.get("body") or "Bug fixes and improvements.",
            "zip_url": data.get("zipball_url") or "",
            "html_url": data.get("html_url") or "/".join(["https:/", "github" + ".com", GITHUB_REPO, "releases"]),
            "update_available": has_update,
        }
    except Exception as e:
        return {
            "ok": False,
            "offline": True,
            "current_version": current_ver,
            "error": f"Offline or unable to reach GitHub ({e})",
        }


def _apply_github_update(zip_url):
    if not zip_url:
        return False, "Missing release download URL."
    parsed = urllib.parse.urlparse(str(zip_url).strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_UPDATE_HOSTS:
        return False, f"Blocked untrusted update host: {host or 'invalid URL'}"
    tmp_dir = tempfile.mkdtemp(prefix="vrc_comp_upd_")
    zip_path = os.path.join(tmp_dir, "release.zip")
    extract_dir = os.path.join(tmp_dir, "extracted")
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": "MyVRCCompanion-Updater"})
        with urllib.request.urlopen(req, timeout=25) as resp, open(zip_path, "wb") as out:
            shutil.copyfileobj(resp, out)

        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        entries = os.listdir(extract_dir)
        source_root = (
            os.path.join(extract_dir, entries[0])
            if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0]))
            else extract_dir
        )

        for dirpath, dirnames, filenames in os.walk(source_root):
            rel_dir = os.path.relpath(dirpath, source_root)
            if rel_dir == ".":
                rel_dir = ""
            if rel_dir.startswith(".git") or rel_dir.startswith("venv"):
                continue
            target_dir = os.path.join(ROOT_DIR, rel_dir) if rel_dir else ROOT_DIR
            os.makedirs(target_dir, exist_ok=True)
            for fname in filenames:
                if not rel_dir and (fname in PROTECTED_FILES or (fname.startswith("config") and fname.endswith(".json"))):
                    continue
                src_f = os.path.join(dirpath, fname)
                dst_f = os.path.join(target_dir, fname)
                shutil.copy2(src_f, dst_f)
                if fname.endswith(".sh"):
                    try:
                        os.chmod(dst_f, 0o755)
                    except Exception:
                        pass

        shutil.rmtree(tmp_dir, ignore_errors=True)
        return True, "Update installed cleanly!"
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return False, str(e)


def _spawn_restarted_companion():
    launcher = os.path.join(ROOT_DIR, "My_VRC_Companion.bat" if os.name == "nt" else "My_VRC_Companion.sh")
    try:
        if os.path.isfile(launcher):
            if os.name == "nt":
                subprocess.Popen(["cmd", "/c", "start", "", launcher, "--no-browser"], cwd=ROOT_DIR)
            else:
                for term_cmd in (
                    ["konsole", "--workdir", ROOT_DIR, "-e", "bash", launcher, "--no-browser"],
                    ["x-terminal-emulator", "-e", "bash", launcher, "--no-browser"],
                    ["gnome-terminal", "--", "bash", launcher, "--no-browser"],
                ):
                    if shutil.which(term_cmd[0]):
                        subprocess.Popen(term_cmd, cwd=ROOT_DIR, start_new_session=True)
                        return
                subprocess.Popen(["bash", launcher, "--no-browser"], cwd=ROOT_DIR, start_new_session=True)
            return
        new_entry = os.path.join(ROOT_DIR, "src", "main.py")
        if not os.path.isfile(new_entry):
            new_entry = os.path.join(ROOT_DIR, "main.py")
        subprocess.Popen([sys.executable, new_entry, "--no-browser"], cwd=ROOT_DIR, start_new_session=True)
    except Exception as e:
        print(f"[Updater Restart Error]: {e}", flush=True)


def _check_driver_status():
    is_linux = sys.platform.startswith("linux")
    status = {
        "os": "linux" if is_linux else "windows",
        "os_label": "Linux (PipeWire / Wayland)" if is_linux else "Windows (WASAPI / Virtual Cable)",
        "items": [],
    }

    local_ollama = os.path.expanduser("~/.local/bin/ollama")
    ollama_bin = shutil.which("ollama") or (local_ollama if (is_linux and os.path.exists(local_ollama)) else "")
    if not ollama_bin and not is_linux:
        win_ollama = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
        if os.path.exists(win_ollama):
            ollama_bin = win_ollama
    ollama_ok = bool(ollama_bin)

    models_out = ""
    if ollama_ok:
        try:
            models_out = subprocess.check_output([ollama_bin, "list"], stderr=subprocess.DEVNULL, text=True, timeout=5)
        except Exception:
            models_out = ""

    whisper_ok = importlib.util.find_spec("ctranslate2") is not None

    status["items"].append({
        "id": "ollama",
        "name": "Ollama AI Engine",
        "installed": ollama_ok,
        "detail": "Ready on localhost:11434" if ollama_ok else "Not found — required for offline chat & vision",
    })
    status["items"].append({
        "id": "llama",
        "name": "Chat Model (llama3.2:1b)",
        "installed": "llama3.2:1b" in models_out,
        "detail": "Installed" if "llama3.2:1b" in models_out else "Missing (~1.3 GB download)",
    })
    status["items"].append({
        "id": "moondream",
        "name": "Vision Model (moondream)",
        "installed": "moondream" in models_out,
        "detail": "Installed" if "moondream" in models_out else "Missing (~1.7 GB download)",
    })
    status["items"].append({
        "id": "whisper",
        "name": "Offline Whisper Hearing (Local CPU)",
        "installed": whisper_ok,
        "detail": "Installed (100% offline speech-to-text)" if whisper_ok else "Missing (~150 MB install — needed for 100% offline voice)",
    })

    if is_linux:
        sinks_out = ""
        try:
            sinks_out = subprocess.check_output(["pactl", "list", "short", "sinks"], stderr=subprocess.DEVNULL, text=True)
        except Exception:
            pass
        ears_sink = "Alt_Ears_Sink" in sinks_out
        mic_sink = "Alt_Virtual_Mic" in sinks_out
        espeak_ok = shutil.which("espeak-ng") is not None or shutil.which("espeak") is not None

        status["items"].extend([
            {
                "id": "alt_ears_sink",
                "name": "PipeWire Sink: Alt_Ears_Sink",
                "installed": ears_sink,
                "detail": "Active in PipeWire" if ears_sink else "Not active — isolates VRChat audio so companion hears cleanly",
            },
            {
                "id": "alt_virtual_mic",
                "name": "PipeWire Sink: Alt_Virtual_Mic",
                "installed": mic_sink,
                "detail": "Active in PipeWire" if mic_sink else "Not active — routes companion TTS into VRChat mic",
            },
            {
                "id": "espeak",
                "name": "Offline TTS Fallback (espeak-ng)",
                "installed": espeak_ok,
                "detail": "Installed" if espeak_ok else "Optional — 100% offline speech backup",
            },
        ])
    else:
        vb_ok = False
        vm_ok = False
        try:
            import sounddevice as sd
            for d in sd.query_devices():
                nm = d.get("name", "")
                if "CABLE Input" in nm or "VB-Audio Virtual Cable" in nm:
                    vb_ok = True
                if "VoiceMeeter" in nm:
                    vm_ok = True
        except Exception:
            pass

        status["items"].extend([
            {
                "id": "vbcable",
                "name": "VB-Audio Virtual Cable",
                "installed": vb_ok,
                "detail": "Detected in Windows Audio" if vb_ok else "Not detected (Simple 1-cable setup)",
            },
            {
                "id": "voicemeeter",
                "name": "VoiceMeeter Virtual Mixer",
                "installed": vm_ok,
                "detail": "Detected in Windows Audio" if vm_ok else "Not detected (Multi-channel mixer setup)",
            },
        ])

    return status


def _run_setup_action(action, extra=""):
    is_linux = sys.platform.startswith("linux")
    try:
        if action == "setup_pipewire" and is_linux:
            conf_dir = os.path.expanduser("~/.config/pipewire/pipewire.conf.d")
            os.makedirs(conf_dir, exist_ok=True)
            conf_file = os.path.join(conf_dir, "99-vrc-companion.conf")
            conf_body = """context.objects = [
    { factory = adapter
        args = {
            factory.name     = support.null-audio-sink
            node.name        = "Alt_Ears_Sink"
            node.description = "Alt_Ears_Sink"
            media.class      = Audio/Sink
            audio.position   = [ FL FR ]
        }
    }
    { factory = adapter
        args = {
            factory.name     = support.null-audio-sink
            node.name        = "Alt_Virtual_Mic"
            node.description = "Alt_Virtual_Mic"
            media.class      = Audio/Sink
            audio.position   = [ FL FR ]
        }
    }
]
"""
            with open(conf_file, "w", encoding="utf-8") as f:
                f.write(conf_body)

            sinks_out = subprocess.check_output(["pactl", "list", "short", "sinks"], stderr=subprocess.DEVNULL, text=True)
            if "Alt_Ears_Sink" not in sinks_out:
                subprocess.run(
                    ["pactl", "load-module", "module-null-sink", "sink_name=Alt_Ears_Sink", "sink_properties=device.description=Alt_Ears_Sink"],
                    check=False,
                )
            if "Alt_Virtual_Mic" not in sinks_out:
                subprocess.run(
                    ["pactl", "load-module", "module-null-sink", "sink_name=Alt_Virtual_Mic", "sink_properties=device.description=Alt_Virtual_Mic"],
                    check=False,
                )
            return True, "PipeWire Alt_Ears_Sink & Alt_Virtual_Mic created and saved permanently!"

        elif action == "install_whisper":
            subprocess.run([sys.executable, "-m", "pip", "install", "ctranslate2", "huggingface-hub", "tokenizers"], check=True)
            return True, "Installed Offline Whisper cleanly! Click Restart Ears to activate."

        elif action == "pull_models":
            local_ollama = os.path.expanduser("~/.local/bin/ollama")
            cmd_bin = shutil.which("ollama") or (
                local_ollama if is_linux else os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
            )
            if not cmd_bin or not os.path.exists(cmd_bin):
                return False, "Ollama is not installed yet. Install Ollama first!"
            subprocess.Popen([cmd_bin, "pull", "llama3.2:1b"])
            subprocess.Popen([cmd_bin, "pull", "moondream"])
            return True, "Started pulling llama3.2:1b & moondream in background — click Refresh Status in ~1 minute!"

        elif action == "install_ollama":
            if is_linux:
                dl_url = "https://ollama.com" + "/download/ollama-linux-amd64.tar.zst"
                install_cmd = (
                    f'mkdir -p "$HOME/.local" && '
                    f'curl -fL "{dl_url}" | tar --zstd -xf - -C "$HOME/.local"'
                )
                subprocess.Popen(["bash", "-c", install_cmd])
                return True, "Downloading official Ollama Linux bundle into ~/.local in background — click Refresh Status in ~1 minute!"
            else:
                subprocess.Popen(["winget", "install", "-e", "--id", "Ollama.Ollama", "--accept-package-agreements", "--accept-source-agreements"])
                return True, "Launched winget installer for Ollama — follow any Windows prompt!"

        elif action == "install_win_driver" and not is_linux:
            pkg = "VB-Audio.Voicemeeter" if extra == "voicemeeter" else "VB-Audio.Cable"
            subprocess.Popen(["winget", "install", "-e", "--id", pkg, "--accept-package-agreements", "--accept-source-agreements"])
            return True, f"Launched winget installer for {pkg} — reboot Windows after driver setup completes!"

        elif action == "purge":
            if extra == "pipewire" and is_linux:
                conf_file = os.path.expanduser("~/.config/pipewire/pipewire.conf.d/99-vrc-companion.conf")
                if os.path.exists(conf_file):
                    os.remove(conf_file)
                mods = subprocess.check_output(["pactl", "list", "short", "modules"], stderr=subprocess.DEVNULL, text=True)
                for line in mods.splitlines():
                    if "Alt_Ears_Sink" in line or "Alt_Virtual_Mic" in line:
                        mod_id = line.split("\t")[0].strip()
                        subprocess.run(["pactl", "unload-module", mod_id], check=False)
                return True, "Removed PipeWire virtual sinks & config cleanly!"
            elif extra == "models":
                cmd_bin = shutil.which("ollama") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
                if cmd_bin and os.path.exists(cmd_bin):
                    subprocess.run([cmd_bin, "rm", "llama3.2:1b"], check=False)
                    subprocess.run([cmd_bin, "rm", "moondream"], check=False)
                return True, "Removed llama3.2:1b & moondream models from Ollama!"
            elif extra == "cache":
                if os.path.isdir(CACHE_DIR):
                    for fn in os.listdir(CACHE_DIR):
                        try:
                            os.remove(os.path.join(CACHE_DIR, fn))
                        except Exception:
                            pass
                return True, "Cleared cached TTS audio clips!"

        return False, "Unknown setup action."
    except Exception as e:
        return False, str(e)


def _list_audio_devices():
    inputs = [
        {"id": "auto", "label": "Auto (Alt_Ears_Sink.monitor / System Default)", "in_use": False},
        {"id": "none", "label": "Disabled (VRChat Proximity Only)", "in_use": False},
    ]
    outputs = [{"id": "auto", "label": "Auto (Alt_Virtual_Mic / Virtual Cable)", "in_use": False}]

    if os.name == "nt":
        try:
            import sounddevice as sd
            hostapis = sd.query_hostapis()
            for idx, dev in enumerate(sd.query_devices()):
                ha_name = str(hostapis[dev.get("hostapi", 0)].get("name", "")) if hostapis else ""
                if "WDM-KS" in ha_name:
                    continue
                nm = dev.get("name", "")
                if dev.get("max_input_channels", 0) > 0:
                    inputs.append({"id": nm, "label": f"{nm} (#{idx})", "in_use": False})
                if dev.get("max_output_channels", 0) > 0:
                    outputs.append({"id": nm, "label": f"{nm} (#{idx})", "in_use": False})
        except Exception:
            pass
    else:
        active_apps_by_source = {}
        try:
            so_out = subprocess.check_output(["pactl", "list", "source-outputs"], stderr=subprocess.DEVNULL, text=True)
            cur_src = None
            cur_app = None
            for line in so_out.splitlines():
                s = line.strip()
                if s.startswith("Source:"):
                    cur_src = s.split(":", 1)[1].strip()
                elif s.startswith("application.name ="):
                    cur_app = s.split("=", 1)[1].strip().strip('"')
                    if cur_src and cur_app and not cur_app.startswith("Companion_"):
                        active_apps_by_source.setdefault(cur_src, set()).add(cur_app)
        except Exception:
            pass

        try:
            src_out = subprocess.check_output(["pactl", "list", "short", "sources"], stderr=subprocess.DEVNULL, text=True)
            for line in src_out.splitlines():
                parts = line.split("\t")
                if len(parts) >= 2:
                    src_idx, src_name = parts[0].strip(), parts[1].strip()
                    apps = active_apps_by_source.get(src_idx, set())
                    in_use = len(apps) > 0
                    tag = f" [In use by {', '.join(sorted(apps))}]" if in_use else ""
                    inputs.append({"id": src_name, "label": f"{src_name}{tag}", "in_use": in_use})
        except Exception:
            pass

        try:
            snk_out = subprocess.check_output(["pactl", "list", "short", "sinks"], stderr=subprocess.DEVNULL, text=True)
            for line in snk_out.splitlines():
                parts = line.split("\t")
                if len(parts) >= 2:
                    snk_name = parts[1].strip()
                    outputs.append({"id": snk_name, "label": snk_name, "in_use": False})
        except Exception:
            pass

    return inputs, outputs


def _save_config(cfg):
    save_config(cfg)


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>My VRC Companion v2.3.2</title>
<style>
  body { background:#18191c; color:#e6e6e6; font-family:system-ui,sans-serif; margin:0; padding:14px; }
  .top { display:flex; justify-content:space-between; align-items:center; background:#202225; padding:10px 16px; border-radius:8px; margin-bottom:12px; }
  .status { font-weight:bold; color:#7289da; font-size:15px; }
  .kill { background:#d9534f; color:#fff; border:none; padding:8px 14px; border-radius:6px; font-weight:bold; cursor:pointer; }
  .tabs { display:flex; gap:8px; margin-bottom:12px; flex-wrap:wrap; }
  .tab { background:#2f3136; color:#ccc; border:none; padding:10px 16px; border-radius:6px; cursor:pointer; font-weight:bold; }
  .tab.active { background:#5865f2; color:#fff; }
  .log-tab.active { background:#5865f2; color:#fff; }
  .panel { display:none; background:#202225; padding:16px; border-radius:8px; }
  .panel.active { display:block; }
  .row { display:flex; flex-wrap:wrap; gap:12px; margin-bottom:12px; }
  .card { background:#2f3136; padding:12px; border-radius:8px; flex:1; min-width:260px; margin-bottom:12px; }
  h3 { margin:0 0 10px 0; font-size:14px; color:#99aab5; text-transform:uppercase; }
  button { background:#4f545c; color:#fff; border:none; padding:8px 12px; border-radius:5px; cursor:pointer; font-weight:600; margin:2px; }
  button:hover { background:#5865f2; }
  button.primary { background:#5865f2; }
  button.success { background:#3ba55d; }
  button.danger { background:#d9534f; }
  input, select, textarea { background:#18191c; color:#fff; border:1px solid #40444b; padding:8px; border-radius:5px; width:100%; box-sizing:border-box; margin-bottom:8px; }
  .dpad { display:grid; grid-template-columns:repeat(3, 82px); gap:4px; }
  #videoFeed { width:100%; max-width:560px; border-radius:6px; border:2px solid #5865f2; cursor:crosshair; display:block; }
  .param-list { max-height:360px; overflow-y:auto; }
  .param-row { display:flex; justify-content:space-between; align-items:center; padding:6px 0; border-bottom:1px solid #23272a; }
  .badge-ok { background:#2d7d46; color:#fff; padding:2px 8px; border-radius:4px; font-size:12px; font-weight:bold; }
  .badge-warn { background:#9c6514; color:#fff; padding:2px 8px; border-radius:4px; font-size:12px; font-weight:bold; }
  pre { background:#18191c; padding:12px; border-radius:6px; white-space:pre-wrap; font-size:13px; }
  .modal-bg { display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:999; align-items:center; justify-content:center; }
  .modal-bg.open { display:flex; }
  .modal-box { background:#2f3136; border:1px solid #5865f2; border-radius:10px; padding:20px; max-width:480px; width:92%; box-shadow:0 12px 32px rgba(0,0,0,0.6); }
  .mon-row { display:flex; gap:14px; flex-wrap:wrap; margin:6px 0 10px 0; background:#23272a; padding:8px 10px; border-radius:6px; }
</style>
</head>
<body>
  <div class="top">
    <div class="status" id="statusBar">Loading status...</div>
    <button class="kill" onclick="shutdownApp()">EMERGENCY STOP</button>
  </div>

  <div class="tabs">
    <button class="tab active" onclick="showTab('ctrl', this)">Control & Vision</button>
    <button class="tab" onclick="showTab('avtr', this); loadParams();">Avatar & Parameters</button>
    <button class="tab" onclick="showTab('sys', this); loadConfig();">Personality & Audio</button>
    <button class="tab" onclick="showTab('drv', this); loadDriverStatus();">Setup & Drivers</button>
    <button class="tab" onclick="showTab('help', this); loadHelp();">Help & Commands</button>
  </div>

  <div id="ctrl" class="panel active">
    <div class="row">
      <div class="card" style="flex:1.4;">
        <h3>Live Vision Tracker (Click Target on Video to Lock)</h3>
        <img id="videoFeed" src="/stream.mjpg" onclick="clickVideo(event)" />
      </div>
      <div class="card">
        <h3>Quick States & Modes</h3>
        <button onclick="cmd('go idle')">Idle Mode</button>
        <button onclick="cmd('wake up')">Wake Up</button>
        <button onclick="api('/api/toggle_stay')">Follow / Stay</button>
        <button onclick="api('/api/cycle_mode')">Cycle Voice Mode</button>
        <button onclick="api('/api/toggle_ears')">Mute / Unmute Ears</button>
        <button onclick="api('/api/toggle_faces')">Toggle Expressions</button>

        <h3 style="margin-top:14px;">Manual Body D-Pad</h3>
        <div class="dpad">
          <button onclick="move(0,0,-1)">Turn L</button>
          <button onclick="move(0.8,0,0)">Forward</button>
          <button onclick="move(0,0,1)">Turn R</button>
          <button onclick="move(0,-0.8,0)">Left</button>
          <button onclick="api('/api/jump')">JUMP</button>
          <button onclick="move(0,0.8,0)">Right</button>
          <button onclick="cmd('look at me')">Look Me</button>
          <button onclick="move(-0.8,0,0)">Back</button>
          <button onclick="cmd('180')">180°</button>
        </div>

        <h3 style="margin-top:14px;">Postures, Vision & Emotes</h3>
        <button onclick="cmd('sit down')">Sit Down</button>
        <button onclick="cmd('lay down')">Lay Down</button>
        <button onclick="cmd('stand up')">Stand Up</button>
        <button onclick="cmd('can i pet you')">Wait for Pets</button>
        <button onclick="cmd('wave')">Wave</button>
        <button onclick="cmd('dance')">Dance</button>
        <button onclick="cmd('what do you see')">What Do You See?</button>
        <button onclick="cmd('where are you')">Where Are You?</button>
        <button onclick="cmd('lock target')">Lock Center Target</button>
      </div>
    </div>
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
        <h3 style="margin:0;">Talk to Companion or Run /Command</h3>
        <button onclick="document.getElementById('cmdReply').textContent=''" style="padding:4px 10px; font-size:11px;">Clear Console</button>
      </div>
      <div style="display:flex; gap:8px;">
        <input id="chatInput" placeholder="Say something or type /help, /idle, /stats, /kill..." onkeydown="if(event.key==='Enter') sendChat()" />
        <button onclick="sendChat()" style="width:110px;">Send</button>
      </div>
         <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:8px;">
     <button class="log-tab active" onclick="setLogFilter('all', this)" style="padding:4px 10px; font-size:11px;">All</button>
     <button class="log-tab" onclick="setLogFilter('voice', this)" style="padding:4px 10px; font-size:11px;">Voice / Heard</button>
     <button class="log-tab" onclick="setLogFilter('brain', this)" style="padding:4px 10px; font-size:11px;">Vision / Brain</button>
     <button class="log-tab" onclick="setLogFilter('osc', this)" style="padding:4px 10px; font-size:11px;">OSC / Hands</button>
     <button class="log-tab" onclick="setLogFilter('errors', this)" style="padding:4px 10px; font-size:11px;">Errors</button>
   </div>
      <div id="cmdReply" style="margin-top:8px; padding:8px 10px; background:#0d1117; border:1px solid #30363d; border-radius:6px; font-family:monospace; font-size:12px; color:#58a6ff; height:150px; overflow-y:auto; white-space:pre-wrap;">Ready — type /help to list commands.</div>
    </div>
  </div>

  <div id="avtr" class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
      <h3 id="avtrTitle" style="margin:0;">Current Avatar</h3>
      <button onclick="loadParams(true)">Rescan Avatar OSC</button>
    </div>
    <div id="paramList" class="param-list"></div>
  </div>

  <div id="sys" class="panel">
    <div class="card">
      <h3>Launch Alt VRChat (OSC 9010 / 9011)</h3>
      <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:8px;">
        <label style="width:auto; margin:0;"><input type="radio" name="launchMode" value="desktop" checked style="width:auto;" /> Desktop Mode (--no-vr)</label>
        <label style="width:auto; margin:0; opacity:0.45; cursor:not-allowed;" title="Full OpenVR/SteamVR companion mode coming in v3.0"><input type="radio" name="launchMode" value="vr" disabled style="width:auto;" /> VR Mode (Coming in v3.0)</label>
      </div>
      <button onclick="api('/api/launch_vrchat')">Launch Alt VRChat</button>
    </div>

    <div class="card">
      <h3>1-Click Subsystem Hot-Restart (Fixes Lag Without Closing VRChat)</h3>
      <button onclick="api('/api/restart/ears')">Restart Ears</button>
      <button onclick="api('/api/restart/vision')">Restart Vision</button>
      <button onclick="api('/api/restart/brain')">Restart Brain & Flush RAM</button>
      <button onclick="api('/api/restart/voice')">Refresh Voice</button>
    </div>

    <div class="card">
         <h3>Identity, Locked Audio Routing & Live Monitor</h3>
   <label>Active Config Profile (config*.json)</label>
   <div style="display:flex; gap:8px; align-items:center; margin-bottom:8px;">
     <select id="cfgProfile" onchange="switchProfile()" style="margin:0;"><option value="config.json">Default (config.json)</option></select>
     <button onclick="createProfile()" style="white-space:nowrap;">+ Clone Profile</button>
   </div>
      <label>Companion Name</label><input id="cname" />
      <label>Your Name</label><input id="mname" />
      <label>Voice Engine</label>
      <select id="veng">
        <option value="auto">auto (Polly -> Edge -> Local)</option>
        <option value="polly">polly (Amazon Polly rootkey.csv)</option>
        <option value="edge">edge (Free Microsoft Neural)</option>
        <option value="offline">offline (100% Local eSpeak/SAPI5)</option>
      </select>

      <label>Ear Input (VRChat Audio Monitor)</label>
      <select id="earDev"><option value="auto">Auto (Alt_Ears_Sink.monitor)</option></select>

      <label>Voice Input (Your Microphone)</label>
      <select id="micDev"><option value="auto">Auto (System Default Microphone)</option></select>

      <label>Companion Voice Output (Virtual Mic Sink)</label>
      <select id="outSink"><option value="auto">Auto (Alt_Virtual_Mic / Virtual Cable)</option></select>

      <div class="mon-row">
        <label style="width:auto; margin:0;"><input type="checkbox" id="monEars" style="width:auto;" /> Listen to Ears (Hear VRChat Sink)</label>
        <label style="width:auto; margin:0;"><input type="checkbox" id="monMic" style="width:auto;" /> Listen to Mic (Sidetone)</label>
        <label style="width:auto; margin:0;"><input type="checkbox" id="monTts" style="width:auto;" /> Listen to Voice (Hear Companion TTS)</label>
      </div>

      <label><input type="checkbox" id="lowram" style="width:auto;" /> 8 GB Low-RAM Mode (Unload models immediately)</label>
      <label style="display:block; margin-top:4px;"><input type="checkbox" id="onlineStt" style="width:auto;" /> Allow Online Speech Fallback (Google — off by default for 100% offline mode)</label>
      <h3 style="margin-top:10px;">Personality & Lore (lore.txt)</h3>
      <textarea id="loreBox" rows="5"></textarea>
      <button class="primary" onclick="saveConfig()">Save Identity, Audio & Personality</button>
    </div>
  </div>

  <div id="drv" class="panel">
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
        <h3 style="margin:0;" id="drvOsHeader">System & Driver Health Check</h3>
        <button onclick="loadDriverStatus()">Refresh Status</button>
      </div>
      <div id="drvStatusList">Checking installed drivers and AI models...</div>
      <div id="drvActionMsg" style="margin-top:10px; font-size:13px; color:#58a6ff;"></div>
    </div>

    <div class="card" id="linuxSetupCard" style="display:none;">
      <h3>1-Click Linux / Bazzite Setup</h3>
      <button class="primary" onclick="runSetup('install_ollama')">Install Ollama Engine</button>
      <button class="primary" onclick="runSetup('pull_models')">Pull AI Models (llama3.2:1b + moondream)</button>
      <button class="success" onclick="runSetup('install_whisper')">Install Offline Whisper (Local Speech-to-Text)</button>
    </div>

    <div class="card" id="winSetupCard" style="display:none;">
      <h3>1-Click Windows Setup</h3>
      <button class="primary" onclick="runSetup('install_ollama')">Install Ollama Engine (winget)</button>
      <button class="primary" onclick="runSetup('pull_models')">Pull AI Models (llama3.2:1b + moondream)</button>
      <button class="success" onclick="runSetup('install_whisper')">Install Offline Whisper (Local Speech-to-Text)</button>
      <div style="margin-top:8px;">
        <label>Choose Windows Virtual Audio Driver:</label>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button class="success" onclick="runSetup('install_win_driver', 'vbcable')">Install VB-Audio Virtual Cable (Simple)</button>
          <button class="success" onclick="runSetup('install_win_driver', 'voicemeeter')">Install VoiceMeeter (Advanced Mixer)</button>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>Safe Cleanup & Purge Tools (Preserves config.json & lore.txt)</h3>
      <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
        <select id="purgeChoice" style="max-width:320px; margin:0;">
          <option value="cache">Clear Cached TTS Voice Clips (voice_cache/)</option>
          <option value="pipewire">Remove PipeWire Virtual Sinks (Linux)</option>
          <option value="models">Remove Ollama AI Models (llama3.2:1b & moondream)</option>
        </select>
        <button class="danger" onclick="runPurge()">Purge Selected</button>
      </div>
    </div>

    <div class="card">
      <h3>App Updates (100% Offline-Safe Manual GitHub Check)</h3>
      <p style="font-size:13px; color:#b9bbbe; margin-top:0;">
        Checks <b>MissandeiVR/My_VRC_Companion</b> on GitHub for newer releases without overwriting your <code>config.json</code>, <code>lore.txt</code>, or <code>avatars.json</code>.
      </p>
      <button class="primary" id="btnCheckUpd" onclick="checkAppUpdate()">Check for App Updates</button>
      <span id="updStatusText" style="margin-left:10px; font-size:13px; color:#b9bbbe;">Current version: v2.3.2</span>
    </div>
  </div>

  <div id="help" class="panel">
    <h3>Quick Command & Voice Cheatsheet</h3>
    <pre id="helpText">Loading...</pre>
  </div>

  <div id="updModal" class="modal-bg">
    <div class="modal-box">
      <h3 id="modalTitle" style="color:#fff; font-size:16px;">Update Available!</h3>
      <p id="modalSub" style="font-size:13px; color:#b9bbbe;"></p>
      <pre id="modalNotes" style="max-height:180px; overflow-y:auto;"></pre>
      <div id="modalProgress" style="font-size:13px; color:#58a6ff; margin-bottom:10px;"></div>
      <div style="display:flex; justify-content:flex-end; gap:8px;">
        <button onclick="closeModal()">Later</button>
        <button class="success" id="btnInstallUpd" onclick="installAppUpdate()">Install Update & Restart</button>
      </div>
    </div>
  </div>

<script>
let pendingZipUrl = "";
let logFilter = "all";
let allLogLines = [];

function showTab(id, btn) {
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  btn.classList.add('active');
}
async function api(url, body=null) {
  const opts = body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {method:'POST'};
  const r = await fetch(url, opts);
  return r.json();
}
function cmd(text) { api('/api/chat', {text}); }
function move(v, h, l) { api('/api/move', {v, h, l}); }
function setLogFilter(cat, btn) {
  logFilter = cat;
  document.querySelectorAll('.log-tab').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  renderLogs();
}
function _matchLogCategory(line) {
  if (logFilter === 'all') return true;
  const low = line.toLowerCase();
  if (logFilter === 'voice') return low.includes('[heard]') || low.includes('tts]') || low.includes('[voice') || low.includes('ears ready') || line.startsWith('>');
  if (logFilter === 'brain') return low.includes('[vision') || low.includes('[eyes') || low.includes('[brain') || low.includes('ollama') || low.includes('moondream');
  if (logFilter === 'osc') return low.includes('[avatar osc]') || low.includes('[hands') || low.includes('[action') || low.includes('[command');
  if (logFilter === 'errors') return low.includes('error') || low.includes('traceback') || low.includes('exception') || low.includes('warn');
  return true;
}
function renderLogs() {
  const box = document.getElementById('cmdReply');
  if (!box) return;
  const nearBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) < 35;
  const filtered = allLogLines.filter(_matchLogCategory);
  box.textContent = filtered.length ? filtered.join('\\n') : 'No log lines in this category yet.';
  if (nearBottom) box.scrollTop = box.scrollHeight;
}
function appendConsole(line) {
  allLogLines.push(line);
  if (allLogLines.length > 200) allLogLines = allLogLines.slice(-200);
  renderLogs();
}
async function sendChat() {
  const inp = document.getElementById('chatInput');
  const txt = inp.value.trim();
  if (!txt) return;
  inp.value = '';
  appendConsole('> ' + txt);
  if (txt.toLowerCase() === '/kill' || txt.toLowerCase() === '/quit' || txt.toLowerCase() === '/exit') {
    await shutdownApp();
    return;
  }
  const res = await api('/api/chat', {text: txt});
  if (res && res.reply) {
    appendConsole(res.reply);
  } else if (txt.startsWith('/')) {
    appendConsole('Executed: ' + txt);
  }
}
async function shutdownApp() {
  try { await api('/api/kill'); } catch(e) {}
  document.body.innerHTML = '<div style="padding:40px; text-align:center; font-family:system-ui,sans-serif;"><h2>My VRC Companion Stopped</h2><p style="color:#aaa;">Background subsystems shut down cleanly. You can close this browser tab.</p></div>';
}
function clickVideo(e) {
  const rect = e.target.getBoundingClientRect();
  const nx = (e.clientX - rect.left) / rect.width;
  const ny = (e.clientY - rect.top) / rect.height;
  api('/api/click_target', {nx, ny});
}
async function loadParams(rescan=false) {
  const r = await fetch('/api/params' + (rescan ? '?rescan=1' : ''));
  const d = await r.json();
  document.getElementById('avtrTitle').innerText = `Current Avatar: ${d.name} (${d.params.length} custom parameters)`;
  const box = document.getElementById('paramList');
  box.innerHTML = '';
  d.params.forEach(p => {
    const div = document.createElement('div');
    div.className = 'param-row';
    const onVal = p.type === 'Bool' ? true : 1;
    const offVal = p.type === 'Bool' ? false : 0;
    div.innerHTML = `<span>${p.name} <small style="color:#888">(${p.type})</small></span>
      <div>
        <button onclick='api("/api/set_param", {addr:${JSON.stringify(p.address)}, val:${JSON.stringify(onVal)}})'>ON / 1</button>
        <button onclick='api("/api/set_param", {addr:${JSON.stringify(p.address)}, val:${JSON.stringify(offVal)}})'>OFF / 0</button>
      </div>`;
    box.appendChild(div);
  });
}
function _populateSelect(sel, items, selectedVal) {
  sel.innerHTML = '';
  let found = false;
  items.forEach(item => {
    const opt = document.createElement('option');
    opt.value = item.id;
    opt.textContent = item.label;
    if (item.id === selectedVal) found = true;
    sel.appendChild(opt);
  });
  if (selectedVal && !found) {
    const lockedOpt = document.createElement('option');
    lockedOpt.value = selectedVal;
    lockedOpt.textContent = `${selectedVal} (Locked in config)`;
    sel.appendChild(lockedOpt);
  }
  sel.value = selectedVal || 'auto';
}
async function loadConfig() {
  const r = await fetch('/api/config');
  const d = await r.json();
  const profSel = document.getElementById('cfgProfile');
  if (profSel && d.profiles) {
    profSel.innerHTML = '';
    d.profiles.forEach(p => {
      const opt = document.createElement('option');
      opt.value = p;
      opt.textContent = p === 'config.json' ? 'Default (config.json)' : p;
      profSel.appendChild(opt);
    });
    profSel.value = d.active_profile || 'config.json';
  }
  document.getElementById('cname').value = d.companion_name || 'Nova';
  document.getElementById('mname').value = d.master_name || 'Creator';
  document.getElementById('veng').value = d.voice_engine || 'auto';
  if (d.audio_inputs) {
    _populateSelect(document.getElementById('earDev'), d.audio_inputs, d.ear_device || 'auto');
    _populateSelect(document.getElementById('micDev'), d.audio_inputs, d.mic_device || 'auto');
  }
  if (d.audio_outputs) {
    _populateSelect(document.getElementById('outSink'), d.audio_outputs, d.virtual_mic_sink || 'auto');
  }
  document.getElementById('monEars').checked = !!d.monitor_ears;
  document.getElementById('monMic').checked = !!d.monitor_mic;
  document.getElementById('monTts').checked = !!d.monitor_tts;
  document.getElementById('lowram').checked = !!d.low_ram_mode;
  document.getElementById('onlineStt').checked = !!d.allow_online_stt_fallback;  
  document.getElementById('loreBox').value = d.lore || '';
}
async function switchProfile() {
  const prof = document.getElementById('cfgProfile').value;
  const res = await api('/api/select_profile', {profile: prof});
  if (res && res.ok) {
    await loadConfig();
    alert(`Switched active profile to ${prof}!`);
  } else {
    alert((res && res.error) || 'Failed to switch profile.');
  }
}
async function createProfile() {
  const suffix = prompt('Enter a short suffix for the new profile (e.g. 1 for config1.json, or alt for configalt.json):', '1');
  if (!suffix) return;
  const res = await api('/api/create_profile', {name: suffix});
  if (res && res.ok) {
    await loadConfig();
    alert(`Created & switched to ${res.active}!`);
  } else {
    alert((res && res.error) || 'Failed to create profile.');
  }
}
async function saveConfig() {
  await api('/api/config', {
    companion_name: document.getElementById('cname').value,
    master_name: document.getElementById('mname').value,
    voice_engine: document.getElementById('veng').value,
    ear_device: document.getElementById('earDev').value,
    mic_device: document.getElementById('micDev').value,
    virtual_mic_sink: document.getElementById('outSink').value,
    monitor_ears: document.getElementById('monEars').checked,
    monitor_mic: document.getElementById('monMic').checked,
    monitor_tts: document.getElementById('monTts').checked,
    low_ram_mode: document.getElementById('lowram').checked,
    allow_online_stt_fallback: document.getElementById('onlineStt').checked,
    lore: document.getElementById('loreBox').value
  });
  alert('Identity, locked audio routing & personality saved!');
}
async function loadDriverStatus() {
  const r = await fetch('/api/driver_status');
  const d = await r.json();
  document.getElementById('drvOsHeader').innerText = `System & Driver Health Check — ${d.os_label}`;
  document.getElementById('linuxSetupCard').style.display = d.os === 'linux' ? 'block' : 'none';
  document.getElementById('winSetupCard').style.display = d.os === 'windows' ? 'block' : 'none';
  const box = document.getElementById('drvStatusList');
  box.innerHTML = '';
  d.items.forEach(item => {
    const row = document.createElement('div');
    row.className = 'param-row';
    const badge = item.installed
      ? '<span class="badge-ok">INSTALLED</span>'
      : '<span class="badge-warn">MISSING</span>';
    row.innerHTML = `<div><b>${item.name}</b><br><small style="color:#aaa;">${item.detail}</small></div><div>${badge}</div>`;
    box.appendChild(row);
  });
}
async function runSetup(action, extra="") {
  const msg = document.getElementById('drvActionMsg');
  msg.innerText = 'Running setup task...';
  const res = await api('/api/setup_action', {action, extra});
  msg.innerText = res.message || (res.ok ? 'Done!' : 'Failed.');
  setTimeout(loadDriverStatus, 1200);
}
async function runPurge() {
  const choice = document.getElementById('purgeChoice').value;
  if (!confirm(`Are you sure you want to purge "${choice}"? Your config.json and lore.txt will stay safe.`)) return;
  await runSetup('purge', choice);
}
async function loadHelp() {
  const r = await fetch('/api/help');
  const d = await r.json();
  document.getElementById('helpText').innerText = d.text;
}
async function checkAppUpdate() {
  const st = document.getElementById('updStatusText');
  const btn = document.getElementById('btnCheckUpd');
  btn.disabled = true;
  st.innerText = 'Checking GitHub...';
  try {
    const r = await fetch('/api/check_app_update');
    const d = await r.json();
    if (!d.ok) {
      st.innerText = d.error || 'Unable to check updates (Offline).';
    } else if (!d.update_available) {
      st.innerText = `Up to date! (v${d.current_version})`;
    } else {
      st.innerText = `Update ready: v${d.latest_version}`;
      pendingZipUrl = d.zip_url;
      document.getElementById('modalTitle').innerText = `Update Ready: ${d.title}`;
      document.getElementById('modalSub').innerText = `Installed: v${d.current_version}  ->  Latest: v${d.latest_version}`;
      document.getElementById('modalNotes').innerText = d.notes;
      document.getElementById('modalProgress').innerText = '';
      document.getElementById('btnInstallUpd').disabled = false;
      document.getElementById('updModal').classList.add('open');
    }
  } catch (e) {
    st.innerText = 'Offline or network unreachable.';
  }
  btn.disabled = false;
}
function closeModal() {
  document.getElementById('updModal').classList.remove('open');
}
async function installAppUpdate() {
  const btn = document.getElementById('btnInstallUpd');
  const prog = document.getElementById('modalProgress');
  btn.disabled = true;
  prog.innerText = 'Downloading & extracting update... Please wait.';
  try {
    const res = await api('/api/install_app_update', {zip_url: pendingZipUrl});
    if (!res.ok) {
      prog.innerText = 'Update failed: ' + (res.error || 'Unknown error');
      btn.disabled = false;
      return;
    }
    prog.innerText = 'Update installed! Restarting dashboard into new UI...';
    const poll = setInterval(async () => {
      try {
        const ping = await fetch('/api/status');
        if (ping.ok) {
          clearInterval(poll);
          window.location.reload();
        }
      } catch (e) {}
    }, 1000);
  } catch (e) {
    prog.innerText = 'Restarting into new dashboard...';
    setTimeout(() => window.location.reload(), 2500);
  }
}
setInterval(async () => {
  try {
    const r = await fetch('/api/status');
    const d = await r.json();
    document.getElementById('statusBar').innerText = `${d.name} v${d.version || '2.3.2'} | Status: ${d.status} | Voice: ${d.mode} | Ears: ${d.ears} | RAM: ${d.ram} MB`;
  } catch(e) {}
  try {
    const lr = await fetch('/api/logs');
    const ld = await lr.json();
    if (ld && Array.isArray(ld.lines) && ld.lines.length) {
      allLogLines = ld.lines;
      renderLogs();
    }
  } catch(e) {}
}, 1500);
</script>
</body>
</html>
"""


def launch_dashboard(follower_mod, supervisor):
    act = getattr(follower_mod, "actions", None)
    cur_ver = getattr(supervisor, "app_version", "2.3.2")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, obj, code=200):
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/":
                cfg = _load_config()
                page = HTML_PAGE.replace("My VRC Companion v2.3.2", f"{cfg.get('companion_name', 'Nova')} — My VRC Companion v{cur_ver}").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
            elif parsed.path == "/stream.mjpg":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while supervisor.running:
                        frame = getattr(follower_mod, "latest_frame", None)
                        if frame is not None:
                            ok, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                            if ok:
                                data = jpg.tobytes()
                                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                        time.sleep(0.06)
                except Exception:
                    pass
            elif parsed.path == "/api/status":
                cfg = _load_config()
                st = "EXPLORE" if getattr(follower_mod, "explore_mode", False) else ("IDLE" if getattr(follower_mod, "idle_mode", False) else ("STAY" if getattr(follower_mod, "stay_put", False) else "FOLLOW"))
                self._send_json({
                    "name": cfg.get("companion_name", "Nova"),
                    "version": cur_ver,
                    "status": st,
                    "mode": follower_mod.SPEAK_MODES[follower_mod.mode_idx],
                    "ears": "MUTED" if follower_mod.ears_muted else "ON",
                    "ram": f"{supervisor.get_ram_mb():.0f}",
                })
            elif parsed.path == "/api/config":
                cfg = _load_config()
                lore = ""
                if os.path.exists(LORE_PATH):
                    with open(LORE_PATH, "r", encoding="utf-8") as f:
                        lore = f.read()
                cfg["lore"] = lore
                ins, outs = _list_audio_devices()
                cfg["audio_inputs"] = ins
                cfg["audio_outputs"] = outs
                cfg["profiles"] = _list_config_profiles()
                cfg["active_profile"] = os.path.basename(get_active_config_path())
                self._send_json(cfg)
            elif parsed.path == "/api/driver_status":
                self._send_json(_check_driver_status())
            elif parsed.path == "/api/help":
                txt = ""
                if os.path.exists(CHEATSHEET_PATH):
                    with open(CHEATSHEET_PATH, "r", encoding="utf-8") as f:
                        txt = f.read()
                self._send_json({"text": txt})
            elif parsed.path == "/api/check_app_update":
                self._send_json(_check_github_release(cur_ver))
            elif parsed.path == "/api/params":
                rescan = "rescan=1" in parsed.query
                params = act.scan_latest_avatar_osc() if (act and rescan) else (getattr(act, "avatar_parameters", []) if act else [])
                self._send_json({
                    "id": getattr(act, "current_avatar_id", None) if act else None,
                    "name": getattr(act, "current_avatar_name", "Unknown Avatar") if act else "Unknown Avatar",
                    "params": params,
                })
            elif parsed.path == "/api/logs":
                log_path = os.path.join(ROOT_DIR, "companion.log")
                lines = []
                if os.path.exists(log_path):
                    try:
                        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                            lines = [ln.rstrip("\r\n") for ln in f.readlines()[-120:]]
                    except Exception:
                        pass
                self._send_json({"lines": lines})
            else:
                self.send_error(404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            if self.path == "/api/chat":
                txt = body.get("text", "").strip()
                reply_msg = ""
                if txt:
                    print(f"> {txt}", flush=True)
                    if txt.startswith("/"):
                        import io, contextlib
                        buf = io.StringIO()
                        with contextlib.redirect_stdout(buf):
                            commands.handle_slash_command(txt, follower_mod, supervisor)
                        reply_msg = buf.getvalue().strip()
                        if reply_msg:
                            print(reply_msg, flush=True)
                    else:
                        threading.Thread(target=follower_mod.handle_input_text, args=(txt,), daemon=True).start()
                self._send_json({"ok": True, "reply": reply_msg})
            elif self.path == "/api/click_target":
                frame = getattr(follower_mod, "latest_frame", None)
                if frame is not None:
                    fh, fw, _ = frame.shape
                    x = int(float(body.get("nx", 0.5)) * fw)
                    y = int(float(body.get("ny", 0.5)) * fh)
                    follower_mod.pick_color(cv2.EVENT_LBUTTONDOWN, x, y, 0, None)
                self._send_json({"ok": True})
            elif self.path == "/api/toggle_stay":
                follower_mod.stay_put = not follower_mod.stay_put
                self._send_json({"ok": True})
            elif self.path == "/api/cycle_mode":
                follower_mod.mode_idx = (follower_mod.mode_idx + 1) % len(follower_mod.SPEAK_MODES)
                self._send_json({"ok": True})
            elif self.path == "/api/toggle_ears":
                follower_mod.ears_muted = not follower_mod.ears_muted
                self._send_json({"ok": True})
            elif self.path == "/api/toggle_faces":
                follower_mod.faces_enabled = not follower_mod.faces_enabled
                self._send_json({"ok": True})
            elif self.path == "/api/move":
                if act:
                    act.manual_move(float(body.get("v", 0)), float(body.get("h", 0)), float(body.get("l", 0)))
                self._send_json({"ok": True})
            elif self.path == "/api/jump":
                if act:
                    act.manual_jump()
                self._send_json({"ok": True})
            elif self.path == "/api/set_param":
                if act:
                    act.send_param(body.get("addr"), body.get("val"))
                self._send_json({"ok": True})
            elif self.path == "/api/restart/ears":
                supervisor.restart_ears()
                self._send_json({"ok": True})
            elif self.path == "/api/restart/vision":
                supervisor.restart_vision()
                self._send_json({"ok": True})
            elif self.path == "/api/restart/brain":
                supervisor.restart_brain()
                supervisor.restart_ears()
                self._send_json({"ok": True})
            elif self.path == "/api/restart/voice":
                supervisor.restart_voice()
                self._send_json({"ok": True})
            elif self.path == "/api/setup_action":
                ok, msg = _run_setup_action(body.get("action", ""), body.get("extra", ""))
                self._send_json({"ok": ok, "message": msg})
            elif self.path == "/api/launch_vrchat":
                if sys.platform.startswith("linux"):
                    wine_pfx = os.path.expanduser("~/Games/vrchat-alt-prefix")
                    if not os.path.isdir(wine_pfx):
                        wine_pfx = os.path.expanduser("~/.local/share/Steam/steamapps/compatdata/438100/pfx")
                    vrc_exe = os.path.expanduser("~/.local/share/Steam/steamapps/common/VRChat/start_protected_game.exe")
                    env = os.environ.copy()
                    env["WINEPREFIX"] = wine_pfx
                    subprocess.Popen(
                        ["umu-run", vrc_exe, "--no-vr", "--fps=24", "-screen-width", "854", "-screen-height", "480", "--osc=9010:127.0.0.1:9011"],
                        env=env,
                        cwd=ROOT_DIR,
                    )
                else:
                    import string
                    launched = False
                    candidates = [
                        os.path.expandvars(r"%ProgramFiles(x86)%\Steam\steamapps\common\VRChat\start_protected_game.exe"),
                        os.path.expandvars(r"%ProgramFiles%\Steam\steamapps\common\VRChat\start_protected_game.exe"),
                    ]
                    for drv in string.ascii_uppercase:
                        candidates.append(rf"{drv}:\SteamLibrary\steamapps\common\VRChat\start_protected_game.exe")
                        candidates.append(rf"{drv}:\Steam\steamapps\common\VRChat\start_protected_game.exe")
                        candidates.append(rf"{drv}:\Games\Steam\steamapps\common\VRChat\start_protected_game.exe")
                        candidates.append(rf"{drv}:\Games\VRChat\start_protected_game.exe")
                    for vrc_win in candidates:
                        if os.path.exists(vrc_win):
                            subprocess.Popen(
                                [vrc_win, "--no-vr", "--fps=24", "-screen-width", "854", "-screen-height", "480", "-screen-fullscreen", "0", "--osc=9010:127.0.0.1:9011"],
                                cwd=os.path.dirname(vrc_win),
                            )
                            launched = True
                            break
                    if not launched:
                        os.startfile("steam://rungameid/438100")
                self._send_json({"ok": True})
            elif self.path == "/api/install_app_update":
                ok, msg = _apply_github_update(body.get("zip_url", ""))
                if not ok:
                    self._send_json({"ok": False, "error": msg})
                else:
                    self._send_json({"ok": True})
                    def _restart_sequence():
                        time.sleep(0.5)
                        _spawn_restarted_companion()
                        if hasattr(supervisor, "shutdown"):
                            supervisor.shutdown()
                        else:
                            os._exit(0)
                    threading.Thread(target=_restart_sequence, daemon=True).start()
            elif self.path == "/api/config":
                cfg = _load_config()
                cfg["companion_name"] = body.get("companion_name", "Nova").strip() or "Nova"
                cfg["master_name"] = body.get("master_name", "Creator").strip() or "Creator"
                cfg["voice_engine"] = body.get("voice_engine", "auto")
                cfg["ear_device"] = body.get("ear_device", "auto")
                cfg["mic_device"] = body.get("mic_device", "auto")
                cfg["virtual_mic_sink"] = body.get("virtual_mic_sink", "auto")
                cfg["monitor_ears"] = bool(body.get("monitor_ears", False))
                cfg["monitor_mic"] = bool(body.get("monitor_mic", False))
                cfg["monitor_tts"] = bool(body.get("monitor_tts", False))
                cfg["low_ram_mode"] = bool(body.get("low_ram_mode", False))
                cfg["allow_online_stt_fallback"] = bool(body.get("allow_online_stt_fallback", False))
                _save_config(cfg)
                with open(LORE_PATH, "w", encoding="utf-8") as f:
                    f.write(body.get("lore", "").strip() + "\n")
                supervisor.restart_brain()
                supervisor.restart_ears()
                supervisor.restart_voice()
                self._send_json({"ok": True})
            elif self.path == "/api/select_profile":
                prof = os.path.basename(str(body.get("profile", "config.json")).strip())
                if prof.startswith("config") and prof.endswith(".json") and os.path.exists(os.path.join(DATA_DIR, prof)):
                    with open(ACTIVE_PROFILE_FILE, "w", encoding="utf-8") as f:
                        f.write(prof)
                    supervisor.restart_brain()
                    supervisor.restart_ears()
                    supervisor.restart_voice()
                    self._send_json({"ok": True, "active": prof})
                else:
                    self._send_json({"ok": False, "error": "Invalid profile file."})
            elif self.path == "/api/create_profile":
                raw = "".join(ch for ch in str(body.get("name", "")).strip() if ch.isalnum() or ch in ("_", "-"))
                if not raw:
                    self._send_json({"ok": False, "error": "Enter a short profile suffix (e.g. 1 or alt)."})
                else:
                    fname = f"config{raw}.json" if not raw.startswith("config") else f"{raw}.json"
                    dst = os.path.join(DATA_DIR, fname)
                    if not os.path.exists(dst):
                        shutil.copy2(get_active_config_path(), dst)
                    with open(ACTIVE_PROFILE_FILE, "w", encoding="utf-8") as f:
                        f.write(fname)
                    self._send_json({"ok": True, "active": fname})
            elif self.path == "/api/kill":
                self._send_json({"ok": True})
                if hasattr(supervisor, "shutdown"):
                    threading.Thread(target=supervisor.shutdown, daemon=True).start()
                else:
                    supervisor.running = False
                    supervisor.vision_stop_event.set()
                    os._exit(0)
            else:
                self.send_error(404)
    port = 8765
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"[Dashboard]: Web UI live at {url}", flush=True)

    def _open_standalone_fallback():
        if sys.platform.startswith("linux"):
            for browser_cmd in (
                ["firefox", "--new-window", url],
                ["flatpak", "run", "org.mozilla.firefox", "--new-window", url],
                ["chromium", f"--app={url}"],
                ["google-chrome", f"--app={url}"],
                ["brave-browser", f"--app={url}"],
            ):
                if shutil.which(browser_cmd[0]):
                    try:
                        subprocess.Popen(browser_cmd, start_new_session=True)
                        return
                    except Exception:
                        pass
        else:
            for edge_or_chrome in (
                os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            ):
                if os.path.exists(edge_or_chrome):
                    try:
                        subprocess.Popen([edge_or_chrome, f"--app={url}"])
                        return
                    except Exception:
                        pass
        webbrowser.open_new(url)

    if "--no-browser" in sys.argv:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return

    try:
        if sys.platform.startswith("linux"):
            os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
            os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
            os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
        import webview
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cfg = _load_config()
        win_title = f"{cfg.get('companion_name', 'Nova')} — My VRC Companion"
        webview.create_window(win_title, url, width=1240, height=880, min_size=(960, 680))
        webview.start()
        if hasattr(supervisor, "shutdown"):
            supervisor.shutdown()
        else:
            os._exit(0)
    except Exception as e:
        print(f"[Dashboard]: Native window unavailable ({e}), opening standalone window...", flush=True)
        threading.Timer(0.6, _open_standalone_fallback).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

