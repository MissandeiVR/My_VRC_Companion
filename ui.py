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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
CONFIG_PATH = os.path.join(ROOT_DIR, "config.json")
LORE_PATH = os.path.join(ROOT_DIR, "lore.txt")
CHEATSHEET_PATH = os.path.join(ROOT_DIR, "CHEATSHEET.txt")

GITHUB_REPO = "MissandeiVR/My_VRC_Companion"
PROTECTED_FILES = {"config.json", "lore.txt", "avatars.json", "rootkey.csv", "companion.log"}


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
            "html_url": data.get("html_url") or ("https://github" + ".com/" + GITHUB_REPO + "/releases"),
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
    tmp_dir = tempfile.mkdtemp(prefix="vrc_comp_upd_")
    zip_path = os.path.join(tmp_dir, "release.zip")
    extract_dir = os.path.join(tmp_dir, "extracted")
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": "MyVRCCompanion-Updater"})
        with urllib.request.urlopen(req, timeout=20) as resp, open(zip_path, "wb") as out:
            shutil.copyfileobj(resp, out)

        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        entries = os.listdir(extract_dir)
        source_root = os.path.join(extract_dir, entries[0]) if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0])) else extract_dir

        for dirpath, dirnames, filenames in os.walk(source_root):
            rel_dir = os.path.relpath(dirpath, source_root)
            if rel_dir == ".":
                rel_dir = ""
            if rel_dir.startswith(".git") or rel_dir.startswith("venv"):
                continue
            target_dir = os.path.join(ROOT_DIR, rel_dir) if rel_dir else ROOT_DIR
            os.makedirs(target_dir, exist_ok=True)
            for fname in filenames:
                if not rel_dir and fname in PROTECTED_FILES:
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
    new_entry = os.path.join(ROOT_DIR, "src", "main.py")
    if not os.path.isfile(new_entry):
        new_entry = os.path.join(ROOT_DIR, "main.py")
    try:
        subprocess.Popen([sys.executable, new_entry, "--no-browser"], cwd=ROOT_DIR)
    except Exception as e:
        print(f"[Updater Restart Error]: {e}", flush=True)


def _list_audio_inputs():
    items = [{"id": "auto", "label": "Auto (Alt_Ears_Sink.monitor / System Default)"}]
    try:
        if os.name == "nt":
            try:
                import sounddevice as sd
                hostapis = sd.query_hostapis()
                for idx, dev in enumerate(sd.query_devices()):
                    if dev.get("max_input_channels", 0) > 0:
                        ha_name = str(hostapis[dev.get("hostapi", 0)].get("name", "")) if hostapis else ""
                        if "WDM-KS" in ha_name:
                            continue
                        items.append({"id": dev["name"], "label": f"{dev['name']} (#{idx})"})
            except Exception:
                pass
        else:
            out = subprocess.check_output(["pactl", "list", "short", "sources"], stderr=subprocess.DEVNULL, text=True)
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) >= 2:
                    items.append({"id": parts[1], "label": parts[1]})
    except Exception:
        pass
    return items


def _load_config():
    defaults = {
        "companion_name": "Nova",
        "master_name": "Creator",
        "voice_engine": "auto",
        "mic_device": "auto",
        "polly_voice": "Ivy",
        "edge_voice": "en-US-AnaNeural",
        "low_ram_mode": False,
        "unload_vram_on_idle": True,
        "max_ram_mb": 4096,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults


def _save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        print(f"[UI Config Save Error]: {e}", flush=True)


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>My VRC Companion v2.1.1</title>
<style>
  body { background:#18191c; color:#e6e6e6; font-family:system-ui,sans-serif; margin:0; padding:16px; }
  .top { display:flex; justify-content:space-between; align-items:center; background:#202225; padding:12px 16px; border-radius:8px; margin-bottom:12px; }
  .status { font-weight:bold; color:#7289da; font-size:15px; }
  .kill { background:#d9534f; color:#fff; border:none; padding:8px 14px; border-radius:6px; font-weight:bold; cursor:pointer; }
  .tabs { display:flex; gap:8px; margin-bottom:12px; flex-wrap:wrap; }
  .tab { background:#2f3136; color:#ccc; border:none; padding:10px 16px; border-radius:6px; cursor:pointer; font-weight:bold; }
  .tab.active { background:#5865f2; color:#fff; }
  .panel { display:none; background:#202225; padding:16px; border-radius:8px; }
  .panel.active { display:block; }
  .row { display:flex; flex-wrap:wrap; gap:12px; margin-bottom:12px; }
  .card { background:#2f3136; padding:12px; border-radius:8px; flex:1; min-width:260px; }
  h3 { margin:0 0 10px 0; font-size:14px; color:#99aab5; text-transform:uppercase; }
  button { background:#4f545c; color:#fff; border:none; padding:8px 12px; border-radius:5px; cursor:pointer; font-weight:600; margin:2px; }
  button:hover { background:#5865f2; }
  button.primary { background:#5865f2; }
  button.success { background:#3ba55d; }
  input, select, textarea { background:#18191c; color:#fff; border:1px solid #40444b; padding:8px; border-radius:5px; width:100%; box-sizing:border-box; margin-bottom:8px; }
  .dpad { display:grid; grid-template-columns:repeat(3, 82px); gap:4px; }
  #videoFeed { width:100%; max-width:560px; border-radius:6px; border:2px solid #5865f2; cursor:crosshair; display:block; }
  .param-list { max-height:360px; overflow-y:auto; }
  .param-row { display:flex; justify-content:space-between; align-items:center; padding:5px 0; border-bottom:1px solid #2f3136; }
  pre { background:#18191c; padding:12px; border-radius:6px; white-space:pre-wrap; font-size:13px; }
  .modal-bg { display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:999; align-items:center; justify-content:center; }
  .modal-bg.open { display:flex; }
  .modal-box { background:#2f3136; border:1px solid #5865f2; border-radius:10px; padding:20px; max-width:480px; width:92%; box-shadow:0 12px 32px rgba(0,0,0,0.6); }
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
    <button class="tab" onclick="showTab('sys', this); loadConfig();">Personality & Subsystems</button>
    <button class="tab" onclick="showTab('upd', this)">Setup & Updates</button>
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
    <div class="card" style="margin-bottom:12px;">
      <h3>Launch Alt VRChat (OSC 9010 / 9011)</h3>
      <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:8px;">
        <label style="width:auto; margin:0;"><input type="radio" name="launchMode" value="desktop" checked style="width:auto;" /> Desktop Mode (--no-vr)</label>
        <label style="width:auto; margin:0; opacity:0.45; cursor:not-allowed;" title="Full OpenVR/SteamVR companion mode coming in v3.0"><input type="radio" name="launchMode" value="vr" disabled style="width:auto;" /> VR Mode (Coming in v3.0)</label>
      </div>
      <button onclick="api('/api/launch_vrchat')">Launch Alt VRChat</button>
      <span id="vrcLaunchStatus" style="margin-left:10px; font-size:0.9em; opacity:0.85;"></span>
    </div>
    <div class="card" style="margin-bottom:12px;">
      <h3>1-Click Subsystem Hot-Restart (Fixes Lag Without Closing VRChat)</h3>
      <button onclick="api('/api/restart/ears')">Restart Ears</button>
      <button onclick="api('/api/restart/vision')">Restart Vision</button>
      <button onclick="api('/api/restart/brain')">Restart Brain & Flush RAM</button>
      <button onclick="api('/api/restart/voice')">Refresh Voice</button>
    </div>
    <div class="card">
      <h3>Identity, Voice & 8 GB Low-RAM Settings</h3>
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
      <select id="earDev">
        <option value="auto">Auto (Alt_Ears_Sink.monitor / VRChat Audio)</option>
      </select>
      <label>Voice Input (Microphone)</label>
      <select id="micDev">
        <option value="auto">Auto (System Default Microphone)</option>
      </select>
      <label><input type="checkbox" id="lowram" style="width:auto;" /> 8 GB Low-RAM Mode (Unload models immediately)</label>
      <h3 style="margin-top:10px;">Personality & Lore (lore.txt)</h3>
      <textarea id="loreBox" rows="5"></textarea>
      <button onclick="saveConfig()">Save Identity, Settings & Personality</button>
    </div>
  </div>

  <div id="upd" class="panel">
    <div class="card">
      <h3>App Updates (100% Offline-Safe Manual GitHub Check)</h3>
      <p style="font-size:13px; color:#b9bbbe; margin-top:0;">
        Your companion runs 100% offline. Clicking below checks <b>MissandeiVR/My_VRC_Companion</b> on GitHub for a newer release without overwriting your <code>config.json</code>, <code>lore.txt</code>, or <code>avatars.json</code>.
      </p>
      <button class="primary" id="btnCheckUpd" onclick="checkAppUpdate()">Check for App Updates</button>
      <span id="updStatusText" style="margin-left:10px; font-size:13px; color:#b9bbbe;">Current version: v2.1.1</span>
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
function appendConsole(line) {
  const box = document.getElementById('cmdReply');
  const nearBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) < 30;
  box.textContent += (box.textContent ? '\\n' : '') + line;
  if (nearBottom) box.scrollTop = box.scrollHeight;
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
async function loadConfig() {
  const r = await fetch('/api/config');
  const d = await r.json();
  document.getElementById('cname').value = d.companion_name || 'Nova';
  document.getElementById('mname').value = d.master_name || 'Creator';
  document.getElementById('veng').value = d.voice_engine || 'auto';
  const earSel = document.getElementById('earDev');
  const micSel = document.getElementById('micDev');
  if (d.audio_inputs && Array.isArray(d.audio_inputs)) {
    earSel.innerHTML = '';
    micSel.innerHTML = '';
    d.audio_inputs.forEach(item => {
      const opt1 = document.createElement('option');
      opt1.value = item.id;
      opt1.textContent = item.label;
      earSel.appendChild(opt1);

      const opt2 = document.createElement('option');
      opt2.value = item.id;
      opt2.textContent = item.label;
      micSel.appendChild(opt2);
    });
  }
  earSel.value = d.ear_device || d.mic_device || 'auto';
  micSel.value = d.mic_device || 'auto';
  document.getElementById('lowram').checked = !!d.low_ram_mode;
  document.getElementById('loreBox').value = d.lore || '';
}
async function saveConfig() {
  await api('/api/config', {
    companion_name: document.getElementById('cname').value,
    master_name: document.getElementById('mname').value,
    voice_engine: document.getElementById('veng').value,
    ear_device: document.getElementById('earDev').value,
    mic_device: document.getElementById('micDev').value,
    low_ram_mode: document.getElementById('lowram').checked,
    lore: document.getElementById('loreBox').value
  });
  alert('Settings & personality saved!');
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
    document.getElementById('statusBar').innerText = `${d.name} v${d.version || '2.1.1'} | Status: ${d.status} | Voice: ${d.mode} | Ears: ${d.ears} | RAM: ${d.ram} MB`;
  } catch(e) {}
}, 1500);
</script>
</body>
</html>
"""


def launch_dashboard(follower_mod, supervisor):
    act = getattr(follower_mod, "actions", None)
    cur_ver = getattr(supervisor, "app_version", "2.1.1")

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
                page = HTML_PAGE.replace("My VRC Companion v2.1.1", f"{cfg.get('companion_name', 'Nova')} — My VRC Companion v{cur_ver}").encode("utf-8")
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
                st = "IDLE" if follower_mod.idle_mode else ("STAY" if follower_mod.stay_put else "FOLLOW")
                self._send_json({
                    "name": cfg.get("companion_name", "Nova"),
                    "version": cur_ver,
                    "status": st,
                    "mode": follower_mod.SPEAK_MODES[follower_mod.mode_idx],
                    "ears": "MUTED" if follower_mod.ears_muted else "ON",
                    "ram": f"{supervisor.get_ram_mb():.0f}",
                })
            elif parsed.path == "/api/params":
                if act:
                    if "rescan=1" in parsed.query:
                        act.scan_latest_avatar_osc()
                    self._send_json({"name": act.current_avatar_name, "params": act.avatar_parameters})
                else:
                    self._send_json({"name": "None", "params": []})
            elif parsed.path == "/api/config":
                cfg = _load_config()
                lore = ""
                if os.path.exists(LORE_PATH):
                    with open(LORE_PATH, "r", encoding="utf-8") as f:
                        lore = f.read()
                cfg["lore"] = lore
                cfg["audio_inputs"] = _list_audio_inputs()
                self._send_json(cfg)
            elif parsed.path == "/api/help":
                txt = ""
                if os.path.exists(CHEATSHEET_PATH):
                    with open(CHEATSHEET_PATH, "r", encoding="utf-8") as f:
                        txt = f.read()
                self._send_json({"text": txt})
            elif parsed.path == "/api/check_app_update":
                self._send_json(_check_github_release(cur_ver))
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
                cfg["low_ram_mode"] = bool(body.get("low_ram_mode", False))
                _save_config(cfg)
                with open(LORE_PATH, "w", encoding="utf-8") as f:
                    f.write(body.get("lore", "").strip() + "\n")
                supervisor.restart_brain()
                supervisor.restart_ears()
                supervisor.restart_voice()
                self._send_json({"ok": True})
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
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"[Dashboard]: Web UI live at {url}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
