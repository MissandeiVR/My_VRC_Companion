My VRC Companion v2.3.1

[![CodeQL](https://github.com/MissandeiVR/My_VRC_Companion/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/MissandeiVR/My_VRC_Companion/actions/workflows/github-code-scanning/codeql)

A VRChat Embodied Digital Being companion that runs on an Alt VRChat account—seeing, hearing, speaking, following you, picking up or interacting with items, reacting to headpats/earpulls, toggling avatar clothing/props via OSC, and giving you a live desktop/browser dashboard (http://127.0.0.1:8765).

Hardware Notes & Disclaimer

• Minimum Tested Specs: 8 GB+ system RAM (16 GB+ recommended when running VRChat + local Ollama models simultaneously).
• Use at Your Own Risk: This project is provided as-is for testing and personal use. Running local AI models alongside VRChat puts heavy load on your CPU, RAM, and GPU—always monitor system temperatures and close heavy background apps on lower-spec systems.

Quick Start (Windows & Linux)

1. Download & Extract the latest release (My_VRC_Companion).
2. Launch the Companion:
	• Windows: Double-click My_VRC_Companion.bat
	• Linux / Bazzite: Run ./My_VRC_Companion.sh
	• First launch automatically creates venv/ and installs all Python dependencies, then opens the desktop/web dashboard at http://127.0.0.1:8765.
3. 1-Click Driver & Model Setup:
	• Open the Setup & Drivers tab in the dashboard to check your system status and install Ollama, llama3.2:1b, moondream, and your OS virtual audio drivers (PipeWire Virtual Sinks on Linux, or VB-Cable / VoiceMeeter on Windows) with one click.
4. Configure Audio & Personality:
	• Open Personality & Audio to set your companion's name, lore, and locked audio routing devices, then click Launch Alt VRChat!
Note: Intended for private / invite-only VRChat instances in accordance with VRChat's Terms of Service. All AI models and lore.txt prompts run 100% locally on your own machine—users are solely responsible for their companion's configuration and behavior.

Disclaimer & Terms Compliance

• Independent Project: My VRC Companion is an independent, community-made open-source project and is not affiliated with, endorsed by, or connected to VRChat Inc. (or Ollama, OBS, Discord, or any third-party service).
• 100% Official VRChat OSC & Standard Audio: As of v2.3.1, all movement, turning, posture, emotes, gestures, and chatbox interactions communicate strictly through VRChat's official Open Sound Control (OSC) protocol (127.0.0.1:9000 / 9001 or custom ports) and standard system audio routing. This software does not inject into the game client, modify game files/memory, or simulate OS-level keyboard/mouse inputs.
• User Responsibility: This software is provided "AS IS" without warranty of any kind (see LICENSE for full details). Users are solely responsible for how they configure and use this tool and for complying with VRChat's Terms of Service and Community Guidelines.

What's New


v2.3.1

• 100% Pure VRChat OSC Input (Zero Cursor or Focus Hijacking): Removed all OS-level input utilities (ydotool, xdotool, wmctrl, qdbus, and user32 keyboard/mouse fallbacks) across Linux and Windows. All movement, automatic turning, posture changes, gestures, and avatar emotes now run natively over official VRChat OSC.
• Explore Mode Commentary Cooldown & Mid-Sentence Voice Interrupt: Added a 60–90 second commentary cooldown and active-speech guard during Explore Mode, plus an instant priority voice interrupt ("stop", "come back", "quiet", "stay") that cuts off TTS playback mid-sentence and halts movement immediately.
• Modular Core Refactor & Clean data/ Storage: Centralized shared helpers (paths.py, config.py, osc.py, memory.py, logger.py, vr_tracker.py) and moved user profiles, config.json, lore.txt, and memories.json into data/ with automatic migration.
• Native Desktop Window & Stability Fixes: Added native desktop window support (pywebview) with browser fallback (--no-browser), PipeWire TTS stream locking, camera read guards, and /api/params avatar parameter refresh support.

v2.3.0-beta

• Multi-Config Profile Switching (config*.json): Auto-detects config.json, config1.json, config2.json, etc. in Personality & Audio with a + Clone Profile button to swap companion names, TTS voices, Ollama models, and audio setups in one click while protecting all config*.json files on updates.
• Explore Mode (/explore & Voice Triggers): Say "go explore" or run /explore to let your companion autonomously wander the room with wall/corner avoidance and moondream vision remarks until you call her back ("come back", "follow", or "stay").
• /happy Command & Expression Trigger: Trigger a cheerful smile expression via /happy or "look happy" / "big smile".
• Live Console Log Stream & Category Tabs: Streams companion.log live into the dashboard console with clickable filter tabs (All, Voice / Heard, Vision / Brain, OSC / Hands, Errors).
• GitHub Update Host Allowlist & Port Reuse: Validates GitHub release download hosts via urllib.parse.urlparse and enables allow_reuse_address on the dashboard HTTP server for clean update restarts.

v2.2.0-beta

• OS-Specific Setup & Drivers Tab: Built-in health check for Ollama, AI models (llama3.2:1b & moondream), Linux PipeWire virtual sinks (Alt_Ears_Sink & Alt_Virtual_Mic), and Windows virtual audio drivers, plus 1-click setup & safe purge tools.
• Locked Audio Routing & Live Monitor Toggles: Separate selectors for Ear Input, Direct Mic Input, and Virtual Mic Output with [In use] detection and Listen to Ears / Mic / Voice monitor toggles.
• Zero-Script First-Time Setup: My_VRC_Companion.bat and My_VRC_Companion.sh now create the Python virtual environment and install dependencies automatically on first launch—no separate setup scripts required.
• Cleaner src/ Layout & VRAM-Safe Brain Lock: Internal modules live inside src/, and Ollama requests are serialized so vision and chat never collide in GPU memory.

v2.1.1-beta

• Built-In GitHub Update Checker: Check for and install new releases directly from the dashboard without overwriting config.json, lore.txt, or avatars.json.
• Clean Shutdown (/kill): Use /kill (or /quit / /exit) in chat or EMERGENCY STOP in the dashboard to stop all background subsystems cleanly.

v2.1-beta

• Dashboard-First Launch (ui.py & Launchers): Opens the control panel first so you can verify audio, lore, and launch mode before starting the 854x480 Alt VRChat client.
• Hands & Interaction Module (hands.py): Auto-detects --no-vr Desktop mode vs. OpenVR, adds voice commands for picking up/dropping items, clicking world buttons, and triggering OSC hand gestures, and includes early OpenVR virtual hand hooks for v3.0.
• Anti-Spam & Reply Stability Guards (ears.py & follower.py): Filters duplicate heard phrases within 6 seconds and applies a 15-second cooldown to rapid headpat/avatar triggers so replies never pile up.

3. Important Windows & Linux Notes (Capture & First-Time Ollama)

• Windows First-Time Ollama Setup: Use the Setup & Drivers tab in the dashboard (or open Command Prompt once and run ollama pull llama3.2:1b && ollama pull moondream) so the local AI server (localhost:11434) initializes and downloads both models.
• Windows Window Capture (No OBS Required): Captures the 854x480 Alt VRChat window directly even behind other windows—just make sure Alt VRChat is not minimized to the taskbar (leave it open behind your browser or main game window) and Steam is open before clicking Launch Alt VRChat.
• Linux Wayland (Bazzite, SteamOS Desktop, KDE/GNOME Wayland): Because Wayland's security model isolates windows from direct screen capture, OBS Virtual Camera may be required for some Linux users. If the dashboard video feed shows blank (NO VIDEO FOUND), open OBS, capture the 854x480 Alt VRChat window, click Start Virtual Camera, and click Restart Vision in the dashboard.

4. Optional Voice Engines (config.json or Web UI)

• auto (Default): Uses Amazon Polly if rootkey.csv is placed in the folder -> falls back to free Microsoft Edge Neural TTS -> falls back to 100% offline local TTS.
• edge: Free online neural voices (en-US-AnaNeural, etc.) with zero API keys required.
• offline: 100% local eSpeak / Windows SAPI5 voice with zero internet required.

5. Built-In Commands & Voice Triggers

• Movement & Tracking: Click your avatar on the dashboard video feed to lock target, or say "Follow me", "Stay here", "Look at me", "180", "Back up".
• Postures & Interactions: "Sit down", "Lay down", "Stand up", "Can I pet you?", "Wave", "Dance", "Jump".
• Hands & Gestures (hands.py): "Pick that up" / "Grab that", "Drop it" / "Let go", "Interact" / "Press that", "Peace sign", "Thumbs up", "Point at", "Finger gun".
• Vision & Memory: "What do you see?", "Where are you?"
• Dashboard & Chat Slash Commands: /help, /idle, /wake, /stats, /restart, /sit, /lay, /stand, /lore <personality>

Audio Routing & Two-PC Setup (Ear Input vs. Voice Input)

In Personality & Audio, you can lock two independent audio inputs along with TTS virtual mic output—and toggle Listen to Ears, Listen to Mic, or Listen to Voice anytime to monitor audio in your headphones:
• Ear Input (VRChat Audio Monitor): Captures in-world VRChat audio so your companion hears players around them.
	• Linux (PipeWire / qpwgraph): Route Alt VRChat's audio output into Alt_Ears_Sink and select Alt_Ears_Sink.monitor.
	• Windows (VB-Cable / Virtual Audio): Route Alt VRChat's playback output to a virtual cable and select CABLE Output (VB-Audio Virtual Cable).
	• Pro Tip (Proximity Hearing): Turn on Earmuff Mode (2m–4m) in Alt VRChat's Quick Menu so they only hear players standing close to them instead of across the map.
• Speaking Into VRChat (TTS Output -> Virtual Mic): Routes your companion's generated voice into Alt VRChat's microphone.
	• Linux (PipeWire / qpwgraph): voice.py plays TTS audio into Alt_Virtual_Mic, and Alt VRChat's in-game microphone is set to Alt_Virtual_Mic.monitor.
	• Windows (VB-Cable / VoiceMeeter): Route voice.py TTS playback directly into CABLE Input (VB-Audio Virtual Cable) (via Windows Volume Mixer or a dedicated TTS output selector) and set Alt VRChat's in-game microphone to CABLE Output (VB-Audio Virtual Cable).
• Voice Input (Microphone): Optional secondary input if you want to speak directly into a physical mic on the same PC.
	• Dedicated Second PC / Isolated Setup: If you run your companion on a separate computer or don't want a live room mic picking up background noise, set Voice Input to Auto (or a muted dummy virtual input) so they listen exclusively through Ear Input.
