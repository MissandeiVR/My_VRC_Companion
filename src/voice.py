import os
import json
import time
import csv
import sys
import hashlib
import subprocess
import threading

from paths import ROOT_DIR, get_active_config_path
from config import load_config as _load_config

ROOTKEY_PATH = os.path.join(ROOT_DIR, "rootkey.csv")
CACHE_DIR = os.path.join(ROOT_DIR, "voice_cache")
SOUNDS_DIR = os.path.join(ROOT_DIR, "sounds")

os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(SOUNDS_DIR, exist_ok=True)

_speech_lock = threading.Lock()
_polly_client = None
_polly_creds = (None, None, None)


def _resolve_output_sink(sink_name):
    if sink_name and sink_name != "auto":
        return sink_name
    if sys.platform.startswith("linux"):
        try:
            out = subprocess.check_output(["pactl", "list", "short", "sinks"], stderr=subprocess.DEVNULL, text=True)
            if "Alt_Virtual_Mic" in out:
                return "Alt_Virtual_Mic"
        except Exception:
            pass
        return ""
    else:
        try:
            import sounddevice as sd
            for d in sd.query_devices():
                if d.get("max_output_channels", 0) > 0:
                    nm = d.get("name", "")
                    if "CABLE Input" in nm or "VoiceMeeter Input" in nm:
                        return nm
        except Exception:
            pass
        return ""


def _load_aws_keys():
    if not os.path.exists(ROOTKEY_PATH):
        return None, None
    try:
        with open(ROOTKEY_PATH, "r", encoding="utf-8-sig") as f:
            lines = [line.strip() for line in f if line.strip()]
        kv = {}
        for line in lines:
            if "=" in line and "," not in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        if "AWSAccessKeyId" in kv and "AWSSecretKey" in kv:
            return kv["AWSAccessKeyId"], kv["AWSSecretKey"]

        rows = list(csv.reader(lines))
        if len(rows) >= 2 and len(rows[1]) >= 2:
            return rows[1][0].strip(), rows[1][1].strip()
    except Exception as e:
        print(f"[Voice rootkey.csv Error]: {e}", flush=True)
    return None, None


def _get_polly(region):
    global _polly_client, _polly_creds
    ak, sk = _load_aws_keys()
    if not ak or not sk:
        return None
    if _polly_client is not None and _polly_creds == (ak, sk, region):
        return _polly_client
    try:
        import boto3
        _polly_client = boto3.client(
            "polly",
            aws_access_key_id=ak,
            aws_secret_access_key=sk,
            region_name=region,
        )
        _polly_creds = (ak, sk, region)
        return _polly_client
    except Exception as e:
        print(f"[Polly Init Error]: {e}", flush=True)
        return None


_active_audio_procs = []
_procs_lock = threading.Lock()


def stop_speaking():
    global _speaking_until
    _speaking_until = 0.0
    with _procs_lock:
        for p in list(_active_audio_procs):
            try:
                p.terminate()
            except Exception:
                pass
        _active_audio_procs.clear()


def _run_tracked_cmd(cmd, env=None):
    proc = None
    try:
        proc = subprocess.Popen(cmd, env=env)
        with _procs_lock:
            _active_audio_procs.append(proc)
        proc.wait()
    except Exception:
        pass
    finally:
        with _procs_lock:
            if proc is not None and proc in _active_audio_procs:
                _active_audio_procs.remove(proc)


def _play_single_target(filepath, target_sink):
    if sys.platform.startswith("linux"):
        dev_args = [f"--device={target_sink}"] if target_sink else []
        if filepath.endswith(".ogg") or filepath.endswith(".wav"):
            _run_tracked_cmd(["paplay"] + dev_args + [filepath])
        else:
            env = os.environ.copy()
            if target_sink:
                env["PULSE_SINK"] = target_sink
            if subprocess.call(["which", "pw-play"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
                _run_tracked_cmd(["pw-play", filepath], env=env)
            elif subprocess.call(["which", "ffplay"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
                _run_tracked_cmd(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", filepath], env=env)
            elif subprocess.call(["which", "mpg123"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
                _run_tracked_cmd(["mpg123", "-q", filepath], env=env)
    else:
        try:
            import sounddevice as sd
            import soundfile as sf
            data, fs = sf.read(filepath, dtype="float32")
            dev_idx = None
            if target_sink:
                for idx, d in enumerate(sd.query_devices()):
                    if d.get("max_output_channels", 0) > 0 and target_sink.lower() in d.get("name", "").lower():
                        dev_idx = idx
                        break
            sd.play(data, fs, device=dev_idx)
            sd.wait()
        except Exception as e:
            print(f"[Windows Audio Playback Error]: {e}", flush=True)


def _play_audio_file(filepath, sink_name, monitor_tts=False):
    if not os.path.exists(filepath):
        return
    resolved = _resolve_output_sink(sink_name)
    if monitor_tts and resolved:
        t1 = threading.Thread(target=_play_single_target, args=(filepath, resolved), daemon=True)
        t2 = threading.Thread(target=_play_single_target, args=(filepath, ""), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
    else:
        _play_single_target(filepath, resolved)


def _synth_polly(clean_text, cfg):
    polly = _get_polly(cfg["aws_region"])
    if polly is None:
        return None
    voice_id = cfg["polly_voice"]
    engine = cfg["polly_engine"]
    file_hash = hashlib.md5(f"polly_{voice_id}_{engine}_{clean_text}".encode("utf-8")).hexdigest()[:12]
    audio_path = os.path.join(CACHE_DIR, f"{voice_id}_{file_hash}.ogg")
    if os.path.exists(audio_path):
        print(f"[Voice Cache]: Playing saved Polly clip ({os.path.basename(audio_path)})", flush=True)
        return audio_path
    print(f"[Polly TTS]: Speaking & caching '{clean_text}'", flush=True)
    resp = polly.synthesize_speech(
        Text=clean_text,
        OutputFormat="ogg_vorbis",
        VoiceId=voice_id,
        Engine=engine,
    )
    with open(audio_path, "wb") as f:
        f.write(resp["AudioStream"].read())
    return audio_path


def _synth_edge(clean_text, cfg):
    try:
        import asyncio
        import edge_tts
    except ImportError:
        return None
    voice_id = cfg["edge_voice"]
    file_hash = hashlib.md5(f"edge_{voice_id}_{clean_text}".encode("utf-8")).hexdigest()[:12]
    audio_path = os.path.join(CACHE_DIR, f"edge_{voice_id}_{file_hash}.mp3")
    if os.path.exists(audio_path):
        return audio_path
    print(f"[Edge TTS]: Speaking & caching '{clean_text}'", flush=True)
    async def _run():
        comm = edge_tts.Communicate(clean_text, voice_id)
        await comm.save(audio_path)
    asyncio.run(_run())
    return audio_path if os.path.exists(audio_path) else None


def _speak_offline(clean_text, sink_name):
    resolved = _resolve_output_sink(sink_name)
    if sys.platform.startswith("linux"):
        env = os.environ.copy()
        if resolved:
            env["PULSE_SINK"] = resolved
        print(f"[Local Offline Voice]: Speaking '{clean_text}'", flush=True)
        if subprocess.call(["which", "espeak-ng"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            subprocess.run(["espeak-ng", "-s", "160", "-p", "55", clean_text], env=env, check=False)
        elif subprocess.call(["which", "espeak"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            subprocess.run(["espeak", "-s", "160", "-p", "55", clean_text], env=env, check=False)
        else:
            print("[Voice Warning]: No TTS engine available (install espeak-ng or add rootkey.csv).", flush=True)
    else:
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say(clean_text)
            engine.runAndWait()
        except Exception as e:
            print(f"[Local SAPI5 Error]: {e}", flush=True)


_speaking_until = 0.0
last_spoken_text = ""


def is_speaking_now():
    return time.time() < _speaking_until


def _speak_worker(text):
    global _speaking_until, last_spoken_text
    clean_text = text.strip()
    last_spoken_text = clean_text.lower()
    _speaking_until = time.time() + 15.0
    if not clean_text:
        return
    cfg = _load_config()
    mode = cfg.get("voice_engine", "auto").lower()
    sink = cfg.get("virtual_mic_sink", "auto")
    mon_tts = bool(cfg.get("monitor_tts", False))

    with _speech_lock:
        audio_path = None
        if mode in ("auto", "polly"):
            try:
                audio_path = _synth_polly(clean_text, cfg)
            except Exception as e:
                print(f"[Polly Fallback]: {e}", flush=True)

        if audio_path is None and mode in ("auto", "edge"):
            try:
                audio_path = _synth_edge(clean_text, cfg)
            except Exception as e:
                print(f"[Edge TTS Fallback]: {e}", flush=True)

        if audio_path:
            _play_audio_file(audio_path, sink, monitor_tts=mon_tts)
        else:
            _speak_offline(clean_text, sink)

    _speaking_until = time.time() + 2.2
_last_queued_text = ""
_last_queued_time = 0.0

def speak(text):
    global _last_queued_text, _last_queued_time
    clean = text.strip().lower()
    if not clean:
        return
    now = time.time()
    if clean == _last_queued_text and (now - _last_queued_time) < 4.0:
        return
    _last_queued_text = clean
    _last_queued_time = now
    threading.Thread(target=_speak_worker, args=(text,), daemon=True).start()


def play_cue(cue_name):
    cfg = _load_config()
    sink = cfg.get("virtual_mic_sink", "auto")
    for ext in (".wav", ".ogg", ".mp3"):
        cue_path = os.path.join(SOUNDS_DIR, f"{cue_name}{ext}")
        if os.path.exists(cue_path):
            threading.Thread(target=_play_audio_file, args=(cue_path, sink, False), daemon=True).start()
            return True
    return False