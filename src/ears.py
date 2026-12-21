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

from paths import get_active_config_path
from config import load_config as _load_config

SAMPLE_RATE = 16000
SILENCE_THRESHOLD = 850
SILENCE_DURATION = 1.1
MIN_SPEECH_SEC = 0.6

recognizer = sr.Recognizer()
_listening = True
_listen_gen = 0
_active_ear_procs = []
_ear_procs_lock = threading.Lock()


def stop_listening():
    global _listening, _listen_gen
    _listening = False
    _listen_gen += 1
    with _ear_procs_lock:
        for p in list(_active_ear_procs):
            try:
                p.terminate()
            except Exception:
                pass
        _active_ear_procs.clear()


def _get_selected_inputs():
    """Returns configured (device_id, role_label, monitor_flag) tuples."""
    cfg = _load_config()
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
    stop_listening()
    global _listening, _listen_gen
    _listening = True
    my_gen = _listen_gen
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
            with _ear_procs_lock:
                _active_ear_procs.append(proc)
            if monitor_enabled:
                try:
                    mon_proc = subprocess.Popen(
                        ["pacat", f"--client-name=Companion_{label}_Monitor", f"--stream-name=Companion_{label}_Monitor", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1"],
                        stdin=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                    with _ear_procs_lock:
                        _active_ear_procs.append(mon_proc)
                except Exception:
                    mon_proc = None

        print(f"{label} ready ({selected_dev}){' [Monitor ON]' if monitor_enabled else ''}! Speak anytime.", flush=True)

        audio_frames = []
        is_speaking = False
        silence_time = 0.0

        try:
            while _listening and my_gen == _listen_gen:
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
                    if _v.is_speaking_now() and len(audio_frames) > 22:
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
                                    if heard and my_gen == _listen_gen:
                                        try:
                                            import voice as _v
                                            last = getattr(_v, "last_spoken_text", "")
                                            if last and len(heard) >= 6 and heard.lower() in last:
                                                return
                                            low_h = heard.lower().strip(".,!?")
                                            is_priority_stop = any(
                                                k == low_h or low_h.startswith(k + " ") or low_h.endswith(" " + k)
                                                for k in ("stop", "come back", "halt", "quiet", "hush", "stay", "freeze")
                                            )
                                            if _v.is_speaking_now() and not is_priority_stop:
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