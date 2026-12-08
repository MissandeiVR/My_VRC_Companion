# My VRC Companion v2.1.1
[![CodeQL](https://github.com/MissandeiVR/My_VRC_Companion/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/MissandeiVR/My_VRC_Companion/actions/workflows/github-code-scanning/codeql)

A VRChat Embodied Digital Being companion that runs on an Alt VRChat account—seeing, hearing, speaking, following you, picking up or interacting with items, reacting to headpats/earpulls, toggling avatar clothing/props via OSC, and giving you a live browser dashboard (`http://127.0.0.1:8765`).

## 1. Quick Start (First-Time Setup)
1. **Install Prerequisites:**
   - **Python 3.10+** (Windows: check *"Add Python to PATH"* during install).
   - **Ollama** ([ollama.com](https://ollama.com)) — `setup.bat` / `setup.sh` attempts to install Ollama automatically, or install it from [ollama.com](https://ollama.com) and run `ollama pull llama3.2:1b && ollama pull moondream` in your terminal.
   - **VRChat** with **OSC Enabled** in the Action Menu (`Options -> OSC -> Enabled`).
2. **Launch Your Companion (Auto-Runs Setup on First Launch):**
   - **Windows:** Double-click `My_VRC_Companion.bat` (automatically runs `setup.bat` if `venv` isn't created yet).
   - **Linux / SteamOS / Bazzite:** Double-click `My_VRC_Companion.sh` or run `./My_VRC_Companion.sh` (automatically runs `setup.sh` on first launch).
   - **Dashboard-First Startup:** The Web Dashboard opens first at **`http://127.0.0.1:8765`**. Open the **System** tab and click **Launch Alt VRChat** (`Desktop Mode (--no-vr)` active; full SteamVR/OpenVR `VR Mode` previewed for v3.0).

## What's New
### What's New in v2.2-beta
- **OS-Specific Setup & Drivers Tab:** Live health checks for Ollama, AI models (`llama3.2:1b` & `moondream`), Linux PipeWire virtual sinks (`Alt_Ears_Sink` & `Alt_Virtual_Mic`), and Windows virtual audio drivers, plus 1-click setup & safe purge tools.
- **Locked Audio Routing & Live Monitor Toggles:** Separate selectors for Ear Input, Direct Mic Input, and Virtual Mic Output with `[In use]` detection and **Listen to Ears / Mic / Voice** monitor toggles.
- **Cleaner Project Structure:** Organized internal modules into `src/` and retired separate setup scripts (`My_VRC_Companion.sh` and `My_VRC_Companion.bat` now handle first-time environment setup automatically).
- **VRAM-Safe Brain Lock:** Prevents `moondream` and `llama3.2:1b` from colliding in GPU memory while VRChat is running.

### v2.1.1-beta
- **Built-In GitHub Update Checker:** Check for and install new releases directly from the **Setup & Updates** tab (100% offline-safe—only checks when you click).
- **Automatic User-Data Protection:** `config.json`, `lore.txt`, and `avatars.json` are auto-generated only if missing so updates never overwrite your settings.
- **Clean Shutdown (`/kill`):** Use `/kill` (or `/quit` / `/exit`) in chat or **EMERGENCY STOP** in the dashboard to stop all background subsystems cleanly.

### v2.1-beta
- **Dashboard-First Launch (`ui.py` & Launchers):** Opens the control panel first so you can verify audio, lore, and launch mode before starting the `854x480` Alt VRChat client.
- **Hands & Interaction Module (`hands.py`):** Auto-detects `--no-vr` Desktop mode vs. OpenVR, adds voice commands for picking up/dropping items, clicking world buttons, and triggering OSC hand gestures, and includes early OpenVR virtual hand hooks for v3.0.
- **Anti-Spam & Reply Stability Guards (`ears.py` & `follower.py`):** Filters duplicate heard phrases within 6 seconds and applies a 15-second cooldown to rapid headpat/avatar triggers so replies never pile up.

## 3. Important Windows & Linux Notes (Capture & First-Time Ollama)
- **Windows First-Time Ollama Setup:** If `setup.bat` installs Ollama via `winget` (or if you install Ollama manually), open Command Prompt once and run `ollama pull llama3.2:1b && ollama pull moondream` so the local AI server (`localhost:11434`) initializes and downloads both models.
- **Windows Window Capture (No OBS Required):** Captures the `854x480` Alt VRChat window directly even behind other windows—just make sure Alt VRChat is **not minimized** to the taskbar (leave it open behind your browser or main game window) and **Steam is open** before clicking **Launch Alt VRChat**.
- **Linux Wayland (Bazzite, SteamOS Desktop, KDE/GNOME Wayland):** Because Wayland's security model isolates windows from direct screen capture, **OBS Virtual Camera** may be required for some Linux users. If the dashboard video feed shows blank (`NO VIDEO FOUND`), open **OBS**, capture the `854x480` Alt VRChat window, click **Start Virtual Camera**, and click **Restart Vision** in the dashboard.

## 4. Optional Voice Engines (`config.json` or Web UI)
- **`auto` (Default):** Uses Amazon Polly if `rootkey.csv` is placed in the folder -> falls back to free Microsoft Edge Neural TTS -> falls back to 100% offline local TTS.
- **`edge`:** Free online neural voices (`en-US-AnaNeural`, etc.) with zero API keys required.
- **`offline`:** 100% local eSpeak / Windows SAPI5 voice with zero internet required.

## 5. Built-In Commands & Voice Triggers
- **Movement & Tracking:** Click your avatar on the dashboard video feed to lock target, or say *"Follow me"*, *"Stay here"*, *"Look at me"*, *"180"*, *"Back up"*.
- **Postures & Interactions:** *"Sit down"*, *"Lay down"*, *"Stand up"*, *"Can I pet you?"*, *"Wave"*, *"Dance"*, *"Jump"*.
- **Hands & Gestures (`hands.py`):** *"Pick that up"* / *"Grab that"*, *"Drop it"* / *"Let go"*, *"Interact"* / *"Press that"*, *"Peace sign"*, *"Thumbs up"*, *"Point at"*, *"Finger gun"*.
- **Vision & Memory:** *"What do you see?"*, *"Where are you?"*
- **Dashboard & Chat Slash Commands:** `/help`, `/idle`, `/wake`, `/stats`, `/restart`, `/sit`, `/lay`, `/stand`, `/lore <personality>`

### Audio Routing & Two-PC Setup (Ear Input vs. Voice Input)
In **Personality & Subsystems**, you can configure two independent audio inputs along with TTS virtual mic output:

* **Ear Input (VRChat Audio Monitor):** Captures in-world VRChat audio so your companion hears players around them.
  * **Linux (PipeWire / `qpwgraph`):** Route Alt VRChat's audio output into `Alt_Ears_Sink` and select **`Alt_Ears_Sink.monitor`**.
  * **Windows (VB-Cable / Virtual Audio):** Route Alt VRChat's playback output to a virtual cable and select **`CABLE Output (VB-Audio Virtual Cable)`**.
  * **Pro Tip (Proximity Hearing):** Turn on **Earmuff Mode** (`2m–4m`) in Alt VRChat's Quick Menu so they only hear players standing close to them instead of across the map.

* **Speaking Into VRChat (`TTS Output` -> Virtual Mic):** Routes your companion's generated voice into Alt VRChat's microphone.
  * **Linux (PipeWire / `qpwgraph`):** `voice.py` plays TTS audio into `Alt_Virtual_Mic`, and Alt VRChat's in-game microphone is set to **`Alt_Virtual_Mic.monitor`**.
  * **Windows (VB-Cable / VoiceMeeter):** Route `voice.py` TTS playback directly into **`CABLE Input (VB-Audio Virtual Cable)`** (via Windows Volume Mixer or a dedicated TTS output selector) and set Alt VRChat's in-game microphone to **`CABLE Output (VB-Audio Virtual Cable)`**.

* **Voice Input (Microphone):** Optional secondary input if you want to speak directly into a physical mic on the same PC.
  * **Dedicated Second PC / Isolated Setup:** If you run your companion on a separate computer or don't want a live room mic picking up background noise, set **Voice Input** to **`Auto`** (or a muted dummy virtual input) so they listen exclusively through **Ear Input**.
