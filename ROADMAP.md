# My VRC Companion — Development Roadmap

## v2.1 (Current Release)
- [x] **Dashboard-First Launch & `Launch Alt VRChat` Button** (`ui.py`, `My_VRC_Companion.sh` / `.bat`)
- [x] **Desktop Hands & Interaction Subsystem (`hands.py`)**: `/grab`, `/drop`, `/interact`, `/point`, `/peace`, `/thumbsup`, `/gun`, `/neutral`, `/open` with KWin DBus window focusing & `YDOTOOL_SOCKET` support
- [x] **Conversation Expressions & `gesture_until` Guard** (`actions.py`, `follower.py`, `hands.py`)
- [x] **Expanded `/help` & Slash Command Routing** (`commands.py`)
- [x] **Clean Packaging & Leak Verification Scripts** (`Sync_Clean_Zip.sh`, `Verify_Zip_Sync.sh`)
- [x] **Dashboard Console Input & Stdout Echo** (`ui.py` — show `> /command` and `[Command]` / `[Stats]` output directly inside the web dashboard log)
- [x] **Crowded Room / Noise Reaction** (`ears.py` / `follower.py` — detect sustained loud chatter and trigger *"It's getting kinda loud in here—can we go somewhere quieter?"*)
- [x] **Audio Device Dropdown Polish** (`ui.py` — cleanly apply selected headphone/output device and refresh voice playback)
- [ ] **`/happy` Command & Expression Check** (`commands.py`, `follower.py`)

## v2.2 / v3.0 (Upcoming)
- [ ] **VR vs. Non-VR Launch Toggle UI** (`ui.py` — switch between `--no-vr` Desktop Mode and OpenVR/SteamVR launch)
- [ ] **Full OpenVR 6DOF Virtual Hand Tracking** (`hands.py` — real SteamVR controller poses, prop grabbing, and headpats)
- [ ] **Dashboard Log Filter Tabs** (`ui.py` — filter `[Avatar OSC]`, `[Voice]`, `[Brain]`, `[Hands]` logs inside the browser)
