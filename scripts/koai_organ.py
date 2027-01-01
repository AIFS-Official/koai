#!/usr/bin/env python3
"""koai-organ — built-in mini ears & mouth for Ko〜AI (the starter organ sidecar).

Ko〜AI's zero-dependency promise lives in bridge.py (stdlib only). This sidecar
holds the heavy parts so a stranger can talk to her before configuring any
endpoints: when the settings page leaves ears/mouth blank, the bridge falls
back to this server (http://127.0.0.1:8510/v1, OpenAI-shaped).

  ears:  TinyASR int8 packs (Telegram, Apache-2.0) via a pinned sherpa-onnx
         nightly CLI — v2.0.4 cannot load these models, do NOT downgrade.
         Packs live in ~/.local/share/koai-organ/models/<lang>/ (see
         scripts/organ_setup.sh).
  mouth: NeuTTS Mini (Neuphonic) if importable in this interpreter; until then
         the endpoint answers 503 honestly — the bridge degrades to silence.

Run: python3 koai_organ.py [--port 8510]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~")
ORGAN_HOME = os.environ.get("KOAI_ORGAN_HOME", HOME + "/.local/share/koai-organ")
BIN = os.environ.get("KOAI_ORGAN_BIN", ORGAN_HOME + "/sherpa/bin/sherpa-onnx-offline")
MODELS = os.environ.get("KOAI_ORGAN_MODELS", ORGAN_HOME + "/models")
# bridge LANG_STT codes -> candidate pack dirs; zh-TW owner can set KOAI_ORGAN_ZH=zh-hant
ZH = os.environ.get("KOAI_ORGAN_ZH", "zh")
LANG_DIR = {"zh": ZH, "en": "en", "ja": "ja", "fr": "fr", "es": "es", "de": "de"}
LOCK = threading.Lock()
_TTS = None  # lazy neutts handle
VOICES_DIR = os.environ.get("KOAI_ORGAN_VOICES", os.path.dirname(os.path.abspath(__file__)) + "/../organ-weights")
# six stock faces -> six of NeuTTS's 22 built-in voices (owner 1/2 拍板; $ORGAN_HOME/voices.json overrides)
VOICE_MAP = {"luna": "nora", "nova": "lena", "momo": "giulia",
             "ash": "arthur", "kai": "jonas", "ren": "jun"}
# haruka/ren built-ins are Japanese-only (need the 107MB japanese/ dictionary) — not stock picks
DEFAULT_SPEAKER = "nora"
_CLONES = set()          # voices registered into the live engine this session


def _speaker_for(voice):
    """koai voice name -> NeuTTS speaker: override file, stock map, clone files
    on disk, raw name if built-in, honest default otherwise."""
    v = (voice or "").strip().lower()
    try:
        with open(os.path.join(ORGAN_HOME, "voices.json")) as f:
            VOICE_MAP.update(json.load(f))
    except Exception:
        pass
    if v in VOICE_MAP:
        return VOICE_MAP[v]
    if v in DEFAULT_BUILTINS:
        return v
    for d in (os.path.join(ORGAN_HOME, "voices"), VOICES_DIR):
        if os.path.exists(os.path.join(d, v + ".mtv")):
            return v
    return DEFAULT_SPEAKER


DEFAULT_BUILTINS = {"arthur", "nora", "jonas", "lena", "javier", "valeria", "camille", "louis",
                    "elise", "giulia", "luca", "haruka", "ren", "minji", "junho", "rafael",
                    "sofia", "wei", "lin", "jun"}


def _ensure_clone(name):
    """Register <name>.mtv (+ paired transcript line) from the voices dir into the engine.
    NeuTTS voice packs are married to their transcript — keep <name>.mtv.txt beside them."""
    global _TTS
    if name in _CLONES or name in DEFAULT_BUILTINS:
        return True
    for d in (os.path.join(ORGAN_HOME, "voices"), VOICES_DIR):
        mtv = os.path.join(d, name + ".mtv")
        if os.path.exists(mtv):
            tpath = mtv + ".txt"
            if not os.path.exists(tpath):
                return False
            _TTS.add_voice(name, audio=mtv, transcript=open(tpath, encoding="utf-8").read().strip())
            _CLONES.add(name)
            return True
    return False


def model_dir(lang_code):
    code = lang_code or "zh"
    for cand in (LANG_DIR.get(code, code), code):     # mapped name first, raw code as fallback
        d = os.path.join(MODELS, cand)
        if os.path.exists(os.path.join(d, "tokens.txt")):
            return d
    return None


def stt(wav_bytes, lang_code):
    """TinyASR decode. Temp wav -> nightly CLI (resamples internally)."""
    d = model_dir(lang_code)
    if not d:
        raise RuntimeError("no mini-ear pack for '%s' — run scripts/organ_setup.sh (have: %s)"
                           % (lang_code or "zh", ",".join(sorted(os.listdir(MODELS))) if os.path.isdir(MODELS) else "none"))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(wav_bytes)
        path = f.name
    try:
        out = subprocess.run(
            [BIN, "--tokens=" + d + "/tokens.txt", "--encoder=" + d + "/encoder.int8.onnx",
             "--decoder=" + d + "/decoder.onnx", "--joiner=" + d + "/joiner.int8.onnx",
             "--num-threads=8", path],
            capture_output=True, text=True, timeout=120)
        for line in out.stdout.splitlines():
            if line.startswith("{"):
                return json.loads(line).get("text", "")
        return ""
    finally:
        os.unlink(path)


def _neutts_repo():
    """Weights lookup order: env KOAI_ORGAN_NEUTTS -> $ORGAN_HOME/neutts-mini-1 ->
    the project's organ-weights/ (owner 1/2: 下載好裝進項目，運行時不碰 HF) -> HF repo id."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.environ.get("KOAI_ORGAN_NEUTTS"),
                 os.path.join(ORGAN_HOME, "neutts-mini-1"),
                 os.path.join(here, "..", "organ-weights", "neutts-mini-1")):
        if cand and os.path.exists(os.path.join(cand, "neutts-backbone-q8_0.gguf")):
            return cand
    return "neuphonic/neutts-mini-1"


def tts(text, voice=None):
    """NeuTTS Mini synth -> wav bytes (24 kHz); RuntimeError until weights load.
    Weights may live in the project (organ-weights/, verified against upstream
    SHA256SUMS) — then no Hugging Face account is needed to run. A fresh
    download from the gated HF repo still needs the user's own account."""
    global _TTS
    if _TTS is None:
        try:
            from neutts import NeuTTSMini
            eng = NeuTTSMini(_neutts_repo(), language="zh", n_threads=8)
            eng.warmup()
            _TTS = eng
        except Exception as e:
            raise RuntimeError("NeuTTS unavailable (pip + weights?) — %s" % e)
    import numpy as np
    import wave
    from io import BytesIO
    sp = _speaker_for(voice)
    if sp not in DEFAULT_BUILTINS and not _ensure_clone(sp):
        sp = DEFAULT_SPEAKER                       # clone file missing — speak anyway, no fake voice
    audio = np.asarray(_TTS.infer(text, speaker=sp), dtype="float32").flatten()
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] == "/v1/models":   # LAN-scan beacon: yes, organs live here
            self._send(200, {"object": "list", "data": [{"id": "tinyasr"}, {"id": "neutts-mini"}]})
        else:
            self._send(404, {"error": "mini organ: /v1/models only"})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(n)
        except Exception:
            return self._send(400, {"error": "body read failed"})
        if path == "/v1/audio/transcriptions":
            m = re.search(rb"filename=\"[^\"]*\"\r\n[^\n]*\r\n\r\n(.*?)\r\n--", body, re.S)
            if not m:
                return self._send(400, {"error": "multipart file part missing"})
            lang = ""
            ml = re.search(rb'name="language"\r\n\r\n(\w+)', body)
            if ml:
                lang = ml.group(1).decode()
            try:
                with LOCK:                                  # one CLI at a time on weak CPUs
                    text = stt(m.group(1), lang)
                return self._send(200, {"text": text})
            except Exception as e:
                return self._send(503, {"error": str(e)})
        if path == "/v1/audio/speech":
            try:
                req = json.loads(body)
                wav = tts(req.get("input", ""), req.get("voice"))
                return self._send(200, wav, "audio/wav")
            except Exception as e:
                return self._send(503, {"error": str(e)})
        self._send(404, {"error": "unknown path"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("KOAI_ORGAN_PORT", "8510")))
    a = ap.parse_args()
    if not shutil.which(BIN) and not os.path.exists(BIN):
        print("koai-organ: sherpa CLI not found at %s — run scripts/organ_setup.sh" % BIN, file=sys.stderr)
    print("koai-organ: ears=%s mouth=%s on :%d" % (
        "ready" if os.path.isdir(MODELS) else "no-packs", "ready" if _TTS else "neutts?", a.port), file=sys.stderr)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
