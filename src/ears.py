import os
import io
import wave
import json
import time
import threading
import subprocess
import numpy as np
import sounddevice as sd
import speech_recognition as sr

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR) if os.path.basename(BASE_DIR) == "src" else BASE_DIR
ACTIVE_PROFILE_FILE = os.path.join(ROOT_DIR, ".active_profile")

SAMPLE_RATE = 16000
SILENCE_THRESHOLD = 850
SILENCE_DURATION = 1.1
MIN_SPEECH_SEC = 0.6

recognizer = sr.Recognizer()
_listening = True


def stop_listening():
    global _listening
    _listening = False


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


def _load_cfg():
    cfg_path = _get_active_config_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as cf:
                return json.load(cf)
        except Exception:
            pass
    return {}


def _get_selected_inputs():
    """Returns configured (device_id, role_label, monitor_flag) tuples."""
    cfg = _load_cfg()
    ear_dev = str(cfg.get("ear_device", "auto")).strip()
    mic_dev = str(cfg.get("mic_device", "auto")).strip()
    mon_ears = bool(cfg.get("monitor_ears", False))
    mon_mic = bool(cfg.get("monitor_mic", False))
    entries = []
    if ear_dev.lower() not in ("none", "disabled", "off"):
        entries.append((ear_dev, "Ears", mon_ears))
    if mic_dev.lower() not in ("none", "disabled", "off") and mic_dev != ear_dev:
        entries.append((mic_dev, "Mic", mon_mic))
    return entries


def start_listening(on_heard_callback):
    global _listening
    _listening = True
    _last_heard_text = ""
    _last_heard_time = 0.0
    

    def _listen_loop(selected_dev="auto", label="Ears", monitor_enabled=False):
        chunk_samples = int(SAMPLE_RATE * 0.1)
        chunk_bytes = chunk_samples * 2

        proc = None
        mon_proc = None
        sd_stream = None
        sd_mon_stream = None

        if os.name == "nt":
            import sounddevice as sd
            dev_idx = None
            if selected_dev and selected_dev != "auto":
                hostapis = sd.query_hostapis()
                for idx, d in enumerate(sd.query_devices()):
                    ha_name = str(hostapis[d.get("hostapi", 0)].get("name", "")) if hostapis else ""
                    if "WDM-KS" in ha_name:
                        continue
                    if d.get("max_input_channels", 0) > 0 and selected_dev.lower() in d.get("name", "").lower():
                        dev_idx = idx
                        break
            sd_stream = sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=chunk_samples, device=dev_idx, dtype="int16", channels=1)
            sd_stream.start()
            if monitor_enabled:
                try:
                    sd_mon_stream = sd.RawOutputStream(samplerate=SAMPLE_RATE, blocksize=chunk_samples, dtype="int16", channels=1)
                    sd_mon_stream.start()
                except Exception:
                    sd_mon_stream = None
        else:
            if selected_dev and selected_dev != "auto":
                dev_args = [f"--device={selected_dev}"]
            else:
                try:
                    srcs = subprocess.check_output(["pactl", "list", "short", "sources"], stderr=subprocess.DEVNULL)
                    dev_args = ["--device=Alt_Ears_Sink.monitor"] if b"Alt_Ears_Sink" in srcs else []
                except Exception:
                    dev_args = []
            proc = subprocess.Popen(
                ["parec", f"--client-name=Companion_{label}", f"--stream-name=Companion_{label}", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1"] + dev_args,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            if monitor_enabled:
                try:
                    mon_proc = subprocess.Popen(
                        ["pacat", f"--client-name=Companion_{label}_Monitor", f"--stream-name=Companion_{label}_Monitor", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1"],
                        stdin=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    mon_proc = None

        print(f"{label} ready ({selected_dev}){' [Monitor ON]' if monitor_enabled else ''}! Speak anytime.", flush=True)

        audio_frames = []
        is_speaking = False
        silence_time = 0.0

        try:
            while _listening:
                if os.name == "nt":
                    raw, _ = sd_stream.read(chunk_samples)
                    raw = bytes(raw)
                else:
                    raw = proc.stdout.read(chunk_bytes)

                if not raw or len(raw) < chunk_bytes:
                    continue

                if sd_mon_stream:
                    try:
                        sd_mon_stream.write(raw)
                    except Exception:
                        pass
                elif mon_proc and mon_proc.stdin:
                    try:
                        mon_proc.stdin.write(raw)
                        mon_proc.stdin.flush()
                    except Exception:
                        pass

                try:
                    import voice as _v
                    if _v.is_speaking_now():
                        audio_frames = []
                        is_speaking = False
                        silence_time = 0.0
                        continue
                except Exception:
                    pass

                samples = np.frombuffer(raw, dtype=np.int16)
                volume = np.abs(samples).mean()

                if volume > SILENCE_THRESHOLD:
                    is_speaking = True
                    silence_time = 0.0
                    audio_frames.append(raw)
                elif is_speaking:
                    audio_frames.append(raw)
                    silence_time += 0.1
                    if silence_time >= SILENCE_DURATION:
                        speech_sec = len(audio_frames) * 0.1
                        pcm_data = b"".join(audio_frames)
                        audio_frames = []
                        is_speaking = False
                        silence_time = 0.0

                        if speech_sec >= MIN_SPEECH_SEC:
                            def _transcribe(pcm=pcm_data):
                                try:
                                    buf = io.BytesIO()
                                    with wave.open(buf, "wb") as wf:
                                        wf.setnchannels(1)
                                        wf.setsampwidth(2)
                                        wf.setframerate(SAMPLE_RATE)
                                        wf.writeframes(pcm)
                                    audio = sr.AudioData(buf.getvalue(), SAMPLE_RATE, 2)
                                    text = recognizer.recognize_google(audio)
                                    heard = text.strip()
                                    if heard:
                                        try:
                                            import voice as _v
                                            if _v.is_speaking_now():
                                                return
                                            last = getattr(_v, "last_spoken_text", "")
                                            if last and len(heard) >= 8 and heard.lower() in last:
                                                return
                                        except Exception:
                                            pass
                                        nonlocal _last_heard_text, _last_heard_time
                                        now_t = time.time()
                                        norm_h = heard.strip().lower()
                                        if norm_h == _last_heard_text and (now_t - _last_heard_time) < 6.0:
                                            return
                                        _last_heard_text = norm_h
                                        _last_heard_time = now_t
                                        print(f"[Heard]: {heard}", flush=True)
                                        on_heard_callback(heard)
                                except Exception:
                                    pass
                            threading.Thread(target=_transcribe, daemon=True).start()
        finally:
            if proc:
                proc.terminate()
            if mon_proc:
                try:
                    mon_proc.terminate()
                except Exception:
                    pass
            if sd_stream:
                sd_stream.stop()
                sd_stream.close()
            if sd_mon_stream:
                sd_mon_stream.stop()
                sd_mon_stream.close()

    for dev, lbl, mon_flag in _get_selected_inputs():
        threading.Thread(target=_listen_loop, args=(dev, lbl, mon_flag), daemon=True).start()