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
SILENCE_THRESHOLD = 180
SILENCE_DURATION = 0.85
MIN_SPEECH_SEC = 0.40
recognizer = sr.Recognizer()
_listening = True
_listen_gen = 0
_active_ear_procs = []
_ear_procs_lock = threading.Lock()
_whisper_model = None
_whisper_model_name = None
_whisper_tok = None
_whisper_mel_filters = None
_whisper_lock = threading.Lock()


def _get_mel_filters(n_mels: int = 80) -> np.ndarray:
    global _whisper_mel_filters
    if _whisper_mel_filters is not None:
        return _whisper_mel_filters
    from paths import DATA_DIR
    os.makedirs(DATA_DIR, exist_ok=True)
    cache_path = os.path.join(DATA_DIR, "mel_filters.npz")
    if not os.path.exists(cache_path):
        import urllib.request
        url = "https://raw.githubusercontent.com/openai/whisper/main/whisper/assets/mel_filters.npz"
        urllib.request.urlretrieve(url, cache_path)
    with np.load(cache_path) as data:
        _whisper_mel_filters = data[f"mel_{n_mels}"].astype(np.float32)
    return _whisper_mel_filters

def _log_mel_spectrogram(audio_f32: np.ndarray, n_mels: int = 80) -> np.ndarray:
    n_fft, hop_length = 400, 160
    filters = _get_mel_filters(n_mels)
    target_len = SAMPLE_RATE * 30
    audio_f32 = np.pad(audio_f32, (0, max(0, target_len - len(audio_f32))))[:target_len]
    window = np.hanning(n_fft + 1)[:-1].astype(np.float32)
    padded = np.pad(audio_f32, n_fft // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, n_fft)[::hop_length]
    stft = np.fft.rfft(frames * window, axis=-1)
    magnitudes = (np.abs(stft) ** 2).T[:, :-1]
    mel_spec = filters @ magnitudes
    log_spec = np.log10(np.maximum(mel_spec, 1e-10))
    log_spec = np.maximum(log_spec, log_spec.max() - 8.0)
    return ((log_spec + 4.0) / 4.0).astype(np.float32)



def _get_whisper_model():
    global _whisper_model, _whisper_model_name, _whisper_tok
    low_ram = bool(_load_config().get("low_ram_mode", False))
    target_name = "tiny.en" if low_ram else "base.en"
    with _whisper_lock:
        if _whisper_model is not None and _whisper_model_name == target_name:
            return _whisper_model
        try:
            import json
            import ctranslate2
            from huggingface_hub import snapshot_download
            print(f"[Ears]: Loading offline Whisper model ({target_name} on CPU)...", flush=True)
            repo = f"Systran/faster-whisper-{target_name}"
            try:
                model_dir = snapshot_download(repo_id=repo, local_files_only=True)
            except Exception:
                model_dir = snapshot_download(repo_id=repo)
            id_map = {}
            tok_path = os.path.join(model_dir, "tokenizer.json")
            if os.path.exists(tok_path):
                with open(tok_path, "r", encoding="utf-8") as tf:
                    tdata = json.load(tf)
                for tok_str, tok_id in tdata.get("model", {}).get("vocab", {}).items():
                    id_map[int(tok_id)] = tok_str
                for item in tdata.get("added_tokens", []):
                    if "id" in item and "content" in item:
                        id_map[int(item["id"])] = item["content"]
            _whisper_tok = id_map
            _whisper_model = ctranslate2.models.Whisper(model_dir, device="cpu", compute_type="int8")
            _whisper_model_name = target_name
            print(f"[Ears]: Offline Whisper ({target_name}) ready ({len(id_map)} tokens)!", flush=True)
            return _whisper_model
        except Exception as e:
            print(f"[Ears Warning]: Offline Whisper unavailable ({e}).", flush=True)
            return None


def _transcribe_pcm(pcm_bytes: bytes) -> str:
    model = _get_whisper_model()
    if model is not None and _whisper_tok is not None:
        import ctranslate2
        audio_f32 = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        mel = _log_mel_spectrogram(audio_f32)
        features = ctranslate2.StorageView.from_array(mel[np.newaxis, :, :])
        prompt_ids = [50257, 50362]
        res = model.generate(
            features,
            [prompt_ids],
            beam_size=2,
            max_length=48,
            suppress_blank=True,
            repetition_penalty=1.2,
            no_repeat_ngram_size=3,
        )
        if getattr(res[0], "no_speech_prob", 0.0) > 0.65:
            return ""
        raw_txt = "".join(_whisper_tok.get(tid, "") for tid in res[0].sequences_ids[0] if tid < 50256)
        cleaned = raw_txt.replace("\u0120", " ").replace("\u010a", " ").strip()
        # Ignore classic Whisper silence/breath hallucinations
        if cleaned.lower().strip(".,!? ") in ("you", "bye", "bye bye", "mm", "mmm", "mm-hmm", "mhm", "hmm", "uh", "um", "uh-huh", "thank you", "thanks for watching"):
            return ""
        if not any(c.isalnum() for c in cleaned):
            return ""
        return cleaned


    if not _load_config().get("allow_online_stt_fallback", False):
        return ""

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_bytes)
    audio = sr.AudioData(buf.getvalue(), SAMPLE_RATE, 2)
    return recognizer.recognize_google(audio).strip()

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
    _last_stop_time = 0.0
    threading.Thread(target=_get_whisper_model, daemon=True).start()
    threading.Thread(target=_get_mel_filters, daemon=True).start()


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

                samples = np.frombuffer(raw, dtype=np.int16)
                volume = np.abs(samples).mean()

                if volume > SILENCE_THRESHOLD:
                    is_speaking = True
                    silence_time = 0.0
                    audio_frames.append(raw)
                elif is_speaking:
                    audio_frames.append(raw)
                    silence_time += 0.1

                if is_speaking and (silence_time >= SILENCE_DURATION or len(audio_frames) >= 40):
                    speech_sec = len(audio_frames) * 0.1
                    pcm_data = b"".join(audio_frames)
                    captured_at = time.time()
                    audio_frames = []
                    is_speaking = False
                    silence_time = 0.0

                    if speech_sec >= MIN_SPEECH_SEC:
                        def _transcribe(pcm=pcm_data, cap_ts=captured_at):
                            try:
                                heard = _transcribe_pcm(pcm)
                                if heard and my_gen == _listen_gen:
                                    low_h = heard.lower().strip(".,!?")
                                    is_priority_stop = any(
                                        k == low_h or low_h.startswith(k + " ") or low_h.endswith(" " + k)
                                        for k in ("stop", "come back", "halt", "quiet", "hush", "stay", "freeze", "wait")
                                    )
                                    nonlocal _last_heard_text, _last_heard_time, _last_stop_time
                                    if is_priority_stop:
                                        _last_stop_time = time.time()
                                    elif cap_ts < _last_stop_time:
                                        return
                                    try:
                                        import voice as _v
                                        last = getattr(_v, "last_spoken_text", "")
                                        if last and len(heard) >= 6 and heard.lower() in last:
                                            return
                                        if _v.is_speaking_now() and not is_priority_stop:
                                            return
                                    except Exception:
                                        pass
                                    now_t = time.time()
                                    norm_h = heard.strip().lower()
                                    if norm_h == _last_heard_text and (now_t - _last_heard_time) < 6.0:
                                        return
                                    _last_heard_text = norm_h
                                    _last_heard_time = now_t
                                    print(f"[Heard]: {heard}", flush=True)
                                    on_heard_callback(heard)
                            except Exception as ex:
                                print(f"[Ears Transcribe Error]: {ex}", flush=True)
                        threading.Thread(target=_transcribe, daemon=True).start()
        finally:
            if sd_stream:
                try:
                    sd_stream.stop()
                    sd_stream.close()
                except Exception:
                    pass
            if sd_mon_stream:
                try:
                    sd_mon_stream.stop()
                    sd_mon_stream.close()
                except Exception:
                    pass
            for p in (proc, mon_proc):
                if p:
                    try:
                        p.terminate()
                    except Exception:
                        pass

    inputs = _get_selected_inputs()
    if not inputs:
        print("Ears disabled (all audio inputs set to None).", flush=True)
        return
    for dev_id, lbl, mon_flag in inputs:
        threading.Thread(target=_listen_loop, args=(dev_id, lbl, mon_flag), daemon=True).start()
                        
