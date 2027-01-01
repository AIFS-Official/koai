#!/usr/bin/env python3
"""koai bridge v0.6.2 — stdlib-only presence/vitals hub.

Serves the PWA, exports machine vitals, relays agent events, and orchestrates
organs: LLM chat (persona from profile), server TTS mouth, STT ears, VLM eyes.
No deps: runs anywhere Python runs.
"""
__version__ = "0.6.2"   # release triple: this header / web/manifest.webmanifest / web/index.html #ver
import argparse
import calendar as _cal
import hashlib
import json
import os
import shlex
import re
import time
import urllib.error
import urllib.request
import uuid
from io import BytesIO
from urllib.parse import urlparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
PROFILES = os.path.join(ROOT, "profiles")
CONF = os.path.join(ROOT, "config.json")
AUDIO_DIR = os.path.join(ROOT, ".audio_cache")

LANG_TTS = {"zh-TW": "chinese", "zh-CN": "chinese", "en": "english",
            "ja": "japanese", "fr": "french", "es": "spanish"}   # the three-way intersection (TTS is the bottleneck; Thai fell out)
LANG_STT = {"zh-TW": "zh", "zh-CN": "zh", "en": "en", "ja": "ja", "fr": "fr", "es": "es"}
LANG_ASK = {"zh-TW": "请用繁體中文回覆", "zh-CN": "请用简体中文回复", "en": "Reply in English.",
            "ja": "日本語で答えてください。", "fr": "Réponds en français.", "es": "Responde en español."}

DEFAULTS = {
    "schema_version": 1,             # migration seam: future versions know what they're reading
    "lang": "zh-TW",
    "greet_warmer": True,            # pre-bake next-hour greeting AFTER a real page open (plan A);
    "llm": {"base_url": "http://127.0.0.1:8080/v1", "model": ""},
    "tts": {"base_url": "", "model": "neutts-mini", "language": "chinese", "voice": "luna"},
    "stt": {"base_url": "", "model": "tinyasr", "language": "zh"},
    "vlm": {"base_url": "http://127.0.0.1:8090/v1", "model": "qwen3-vl"},
    "keys": {},
    "brains": {},
    "weather": {"lat": None, "lon": None, "city": ""},
    "log_cut": {},                             # profile -> clear epoch (history fence + agent session gen)
    "calendar": {"ics_url": None},
    "image": {"base_url": "", "model": "", "lock_prompt": ""},   # optional art plug; lock_prompt = face DNA phrase
}

BUILTIN = ("luna", "nova", "momo", "ash", "kai", "ren")   # shipping roster (spec 0)

ORGAN_MINI = "http://127.0.0.1:8510/v1"    # built-in starter organ (scripts/koai_organ.py)

def _organ_base(cfg, organ):
    """Ears/mouth resolution (owner 1/1): blank or cleared (-) = built-in mini
    organ, so a fresh clone hears and speaks before any setup; a set URL = the
    user's own organ wins."""
    u = ((cfg.get(organ) or {}).get("base_url") or "").strip()
    return ORGAN_MINI if u in ("", "-") else u

def _wearing(n):
    """A built-in stays on the agent-mode roster once the owner dressed it in a photo (12-29)."""
    try:
        with open(os.path.join(PROFILES, n + ".json")) as f:
            return bool(json.load(f).get("avatar_agent"))
    except Exception:
        return False
EVENTS = deque(maxlen=200)
DEBEACONS = deque(maxlen=60)   # PWA beacon ring — ops view, see GET /beacons
HISTORY = {}                         # profile -> chat ring (souls don't share memories)
HIST_T = {}                          # profile -> wall-clock rail parallel to HISTORY (for the log glass)
SNAPSHOT = {"t": 0, "b64": ""}      # latest frame the face has seen

# ── Living Portrait atelier: uploads, depth maps, variant factory ──────────
DEPTH_PY = os.environ.get("KOAI_DEPTH_PY", os.path.expanduser("~/opt/depthenv/bin/python"))
DEPTH_SCRIPT = os.environ.get("KOAI_DEPTH_SCRIPT", os.path.expanduser("~/Templates/koai_depth.py"))
UPLOADS = os.path.join(ROOT, "web", "avatars", "uploads")
VOICE_UPLOADS = os.path.join(ROOT, "web", "voices", "uploads")   # owner's raw clips (never served as faces)
VOICE_PY = os.environ.get("KOAI_ENV_PY", os.path.expanduser("~/ovenv/bin/python"))
SPK_SCRIPT = os.environ.get("KOAI_SPK_SCRIPT", os.path.expanduser("~/Templates/koai_spk.py"))
FFMPEG = os.environ.get("KOAI_FFMPEG", os.path.expanduser("~/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin/ffmpeg"))
TTS_SPK_DIR = os.environ.get("KOAI_TTS_SPK_DIR", os.path.expanduser("~/Documents/models/ovms-final/qwen3-tts-base/1"))
VARIANT_JOB = {"state": "idle", "done": 0, "total": 0, "msg": ""}
VARIANT_LOCK = __import__("threading").Lock()

POSES = [
    "front portrait, gentle closed-mouth smile, looking at viewer",
    "glancing aside, thinking, one hand near chin",
    "eyes softly closed, serene, resting",
    "laughing warmly, eyes squeezed shut",
    "chin resting on hand, patient, waiting",
    "looking up with curiosity, slight head tilt",
    "holding a warm cup with both hands, cozy",
    "small wave hello, cheerful",
    "head tilted, one eye wink, playful",
    "calm side profile, composed",
    "singing with eyes closed, hand on chest",
    "surprised, hands near mouth, wide eyes",
    "shy and blushing, fingers touching ribbon bow",
    "reading a book, absorbed, soft smile",
    "stretching arms up, morning, sleepy smile",
    "looking back over shoulder, elegant",
    "holding a glowing crystal, wondering",
    "arms crossed, unimpressed, tiny pout",
    "joyful, both fists pumped, cheering",
    "tucking hair behind ear, tender",
    "head bowed, emotional, holding dress hem",
    "raising one finger, got an idea, bright eyes",
    "leaning cheek against window glass, nostalgic",
    "blowing a kiss, teasing smile",
    "arms open wide, asking for a hug",
]

def profile_save_json(prof, data):
    f = os.path.join(PROFILES, prof + ".json")
    tmp = f + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, f)

def _profile_master(prof):
    """Face-lock anchor: fixed master image (never the worn wardrobe piece —
    referencing yesterday's variant would chain-drift across a 99-piece batch)."""
    try:
        with open(os.path.join(PROFILES, prof + ".json")) as fh:
            p = json.load(fh)
            return p.get("master") or p.get("avatar")
    except Exception:
        return None

def _pose_of(rel):
    """Pose/look description for a wardrobe image — new entries carry it; old ones
    decode from <name>_vNN filenames (NN indexes the POSES script that made them)."""
    m = re.search(r"_v(\d+)_", rel or "")
    if m:
        return POSES[int(m.group(1)) % len(POSES)]
    return None


def wardrobe_add(prof, img_rel, depth_rel, pose=None):
    try:
        with open(os.path.join(PROFILES, prof + ".json")) as fh:
            p = json.load(fh)
    except Exception:
        return
    p.setdefault("wardrobe", [])
    e = {"img": img_rel, "depth": depth_rel}
    if pose:
        e["pose"] = pose
    p["wardrobe"] = (p["wardrobe"] + [e])[-99:]
    p["avatar"] = img_rel                       # wear the new look right away
    p["depth"] = depth_rel
    profile_save_json(prof, p)

def make_depth(img_path):
    """Run the local depth model over a fresh image; None on failure (still usable, just static)."""
    out = img_path[:img_path.rfind(".")] + ".depth.png"
    try:
        _sp.run([DEPTH_PY, DEPTH_SCRIPT, img_path, out], timeout=600, capture_output=True)
        return out if os.path.isfile(out) else None
    except Exception:
        return None

def rel_web(path):
    return os.path.relpath(path, os.path.join(ROOT, "web"))

def nous_oauth_token():
    """Fresh OAuth coin from the Hermes vault (auth.json is refreshed hourly by Hermes)."""
    try:
        with open(os.environ.get("KOAI_NOUS_AUTH", os.path.expanduser("~/.hermes/auth.json"))) as fh:
            return json.load(fh)["providers"]["nous"]["access_token"]
    except Exception:
        return ""

def _img_data_url(path):
    try:
        with open(path, "rb") as fh:
            return "data:image/jpeg;base64," + _b64.b64encode(fh.read(3_000_000)).decode()
    except Exception:
        return None

def krea_generate(base, token, prompt, ref_path=None, seed=None):
    """Managed-Krea passthrough: submit job -> poll /jobs/{id} -> first url. ~5s/img."""
    headers = {"Content-Type": "application/json", "User-Agent": "koai-bridge",
               "Authorization": "Bearer " + token, "x-idempotency-key": str(__import__("uuid").uuid4())}
    payload = {"prompt": prompt, "aspect_ratio": "1:1", "resolution": "1K"}
    if seed is not None:
        payload["seed"] = seed
    if ref_path:                                   # face-lock: master portrait as style reference
        ref = _img_data_url(ref_path)
        if ref:
            payload["image_style_references"] = [{"url": ref, "strength": 0.85}]
    path = "/generate/image/krea/krea-2/medium" if ref_path else "/generate/image/krea/krea-3"
    req = urllib.request.Request(base.rstrip("/") + path,
                                 json.dumps(payload).encode(), headers)
    jid = json.loads(urllib.request.urlopen(req, timeout=60).read())["job_id"]
    deadline = time.time() + 180
    while time.time() < deadline:
        time.sleep(2.5)
        j = json.loads(urllib.request.urlopen(
            urllib.request.Request(base.rstrip("/") + "/jobs/" + jid, headers=headers),
            timeout=30).read())
        if j.get("completed_at") or j.get("status") == "completed":
            urls = (j.get("result") or {}).get("urls") or []
            if urls:
                return urls[0]
            raise RuntimeError("job completed without urls")
        if j.get("status") in ("failed", "errored", "canceled"):
            raise RuntimeError("krea job " + str(j.get("status")))
    raise RuntimeError("krea job timeout")

def variant_worker(prof, n, imgcfg, api_key):
    global VARIANT_JOB
    url = imgcfg["base_url"].rstrip("/") + "/images/generations"
    krea = "krea" in (imgcfg.get("base_url") or "")          # managed passthrough dialect
    token = nous_oauth_token() if krea and api_key in ("", "auth.json") else api_key
    for i in range(n):
        group = i // 10                                   # seed-family batching vs face-drift
        prompt = ("same character, same face and art style, " + POSES[i % 10] +
                  ", single character, centered portrait, no text" +
                  (", " + (imgcfg.get("lock_prompt") or "") if imgcfg.get("lock_prompt") else ""))
        payload = {"model": imgcfg.get("model", ""), "prompt": prompt, "n": 1, "size": "512x512"}
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        try:
            if krea:
                av = _profile_master(prof)
                master = os.path.join(ROOT, "web", av) if av else None
                img_url = krea_generate(imgcfg["base_url"], token, prompt,
                                        ref_path=master, seed=300 + (i // 10) * 7)
                raw = urllib.request.urlopen(img_url, timeout=120).read()
            else:
                req = urllib.request.Request(url, json.dumps(payload).encode(), headers)
                r = json.loads(urllib.request.urlopen(req, timeout=600).read())
                item = r["data"][0]
                if item.get("url"):
                    raw = urllib.request.urlopen(item["url"], timeout=120).read()
                elif item.get("b64_json"):
                    raw = _b64.b64decode(item["b64_json"])
                else:
                    raise RuntimeError("no image in response")
            os.makedirs(UPLOADS, exist_ok=True)
            fn = os.path.join(UPLOADS, "%s_v%d_%d.jpg" % (prof, i, int(time.time())))
            with open(fn, "wb") as fh:
                fh.write(raw[:8_000_000])
            d = make_depth(fn)
            wardrobe_add(prof, rel_web(fn), rel_web(d) if d else None, POSES[i % len(POSES)])
            VARIANT_JOB["done"] += 1
            VARIANT_JOB["msg"] = ""
        except Exception as e:
            VARIANT_JOB["msg"] = err_clean(e)
    VARIANT_JOB["state"] = "done"

_seq = 0
import base64 as _b64
import subprocess as _sp

import threading as _thr
_lock = _thr.Lock()
EV_COND = _thr.Condition(_lock)   # long-poll /events wakes the moment push_event fires
CHAT_LOCK = __import__("threading").Lock()   # serialize brain turns (single-slot engines)


WMO = {0: ("晴", "☀"), 1: ("大致晴朗", "🌤"), 2: ("多雲", "⛅"), 3: ("陰", "☁"),
       45: ("霧", "🌫"), 48: ("霧凇", "🌫"), 51: ("毛毛雨", "🌦"), 53: ("毛毛雨", "🌦"),
       55: ("毛毛雨", "🌦"), 61: ("小雨", "🌧"), 63: ("中雨", "🌧"), 65: ("大雨", "🌧"),
       66: ("凍雨", "🌧"), 67: ("凍雨", "🌧"), 71: ("小雪", "🌨"), 73: ("中雪", "🌨"),
       75: ("大雪", "🌨"), 77: ("雪粒", "🌨"), 80: ("驟雨", "🌦"), 81: ("驟雨", "🌦"),
       82: ("強驟雨", "⛈"), 85: ("陣雪", "🌨"), 86: ("陣雪", "🌨"),
       95: ("雷陣雨", "⛈"), 96: ("雷雨冰雹", "⛈"), 99: ("雷雨冰雹", "⛈")}
WX_CACHE = {"t": 0, "data": None}
CAL_CACHE = {"t": 0, "data": None}


def fetch_text(url, timeout=10, limit=4_000_000):
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("only http(s) urls")          # no file://, gopher:// SSRF toys
    req = urllib.request.Request(url, headers={"User-Agent": "koai/0.2"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit).decode("utf-8", "replace")


def weather(cfg):
    w = cfg.get("weather") or {}
    if w.get("lat") is None or w.get("lon") is None:
        return {"ok": False, "msg": "座標未設 — 到 ⚙ 設定"}
    if WX_CACHE["data"] and time.time() - WX_CACHE["t"] < 600:
        return WX_CACHE["data"]
    u = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
         "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
         "&daily=temperature_2m_max,temperature_2m_min"
         "&hourly=temperature_2m,weather_code,precipitation_probability&timezone=auto&forecast_days=1"
         % (w["lat"], w["lon"]))
    try:
        j = json.loads(fetch_text(u, 8))
        cur, day = j["current"], j["daily"]
        desc, icon = WMO.get(cur.get("weather_code", -1), ("天象異常", "☁"))
        hrs = []
        try:
            hsl = j.get("hourly") or {}
            times = hsl.get("time") or []
            now = str(cur.get("time") or "")
            i0 = times.index(now[:13] + ":00") + 1 if now[:13] in [t[:13] for t in times] else 1
            for k in range(i0, min(i0 + 6, len(times))):
                d2, i2 = WMO.get((hsl.get("weather_code") or [None]*len(times))[k], ("", "☁"))
                hrs.append({"h": times[k][11:13], "t": (hsl.get("temperature_2m") or [None]*len(times))[k],
                            "ic": i2, "pop": (hsl.get("precipitation_probability") or [None]*len(times))[k]})
        except Exception:
            pass
        out = {"ok": True, "city": (w.get("city") or ""),
               "temp": cur["temperature_2m"], "feels": cur["apparent_temperature"],
               "hum": cur["relative_humidity_2m"], "wind": cur["wind_speed_10m"],
               "desc": desc, "icon": icon, "code": cur.get("weather_code"),
               "hi": day["temperature_2m_max"][0], "lo": day["temperature_2m_min"][0],
               "next6": hrs}
        WX_CACHE.update(t=time.time(), data=out)
        return out
    except Exception as e:
        return {"ok": False, "msg": "拿天氣失敗：" + err_clean(e)}


def calendar_feed(cfg):
    url = (cfg.get("calendar") or {}).get("ics_url")
    if not url:
        return {"ok": False, "msg": "ICS 未接 — 到 ⚙ 貼訂閱鏈接"}
    if CAL_CACHE["data"] and time.time() - CAL_CACHE["t"] < 900:
        return CAL_CACHE["data"]
    try:
        raw = fetch_text(url, 10)
        now = time.time()
        evs = []
        for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", raw, re.S):
            b = re.sub(r"\r?\n[ \t]", "", block)          # unfold folded lines
            m = re.search(r"DTSTART[^:]*:(\d{8})(?:T(\d{6})(Z)?)?", b)
            s = re.search(r"SUMMARY(?:;[^:]*)?:(.*)", b)
            if not m:
                continue
            ds, tm, zulu = m.group(1), m.group(2) or "000000", m.group(3)
            try:
                st = time.strptime(ds + tm, "%Y%m%d%H%M%S")
                ts = _cal.timegm(st) if zulu else time.mktime(st)
            except ValueError:
                continue
            if m.group(2) is None:           # all-day event lives midnight-to-midnight, not just past-00:00 minutes
                today = time.strftime("%Y%m%d")
                horizon = time.strftime("%Y%m%d", time.localtime(now + 7 * 86400))
                if not (today <= ds <= horizon):
                    continue
            elif ts < now - 3600 or ts > now + 7 * 86400:
                continue
            summ = (s.group(1).strip() if s else "(無標題)")
            summ = summ.replace("\\,", ",").replace("\\n", " ")[:80]
            evs.append({"ts": ts, "when": time.strftime("%m/%d %H:%M", time.localtime(ts)), "what": summ})
        evs.sort(key=lambda e: e["ts"])
        out = {"ok": True, "events": evs[:8]}
        CAL_CACHE.update(t=time.time(), data=out)
        return out
    except Exception as e:
        return {"ok": False, "msg": "讀日曆失敗：" + err_clean(e)}


def _organ_probe(base, model):
    """Ears/mouth liveness. OpenAI-shaped services (any /v1 base: CrispASR, the
    mini organ, most stacks) answer GET /v1/models — presence check, because
    their listed model ids need not equal the audio-endpoint's model string
    (CrispASR lists gguf paths). Non-/v1 bases keep the Triton-style name
    check. A wrong model still fails loudly on real use; vitals say 'alive'."""
    b = base.rstrip("/")
    if b == ORGAN_MINI.rstrip("/") or b.endswith("/v1"):
        return b + "/models"
    return b + "/v2/models/" + model


def probes(cfg):
    """Vitals derived from organs config (single source of truth)."""
    p = {}

    def _live(organ):
        if organ in ("stt", "tts"):
            u = _organ_base(cfg, organ)           # blank ears/mouth = built-in mini (owner 1/1)
            return "" if u == "-" else u
        u = ((cfg.get(organ) or {}).get("base_url") or "").strip()
        return "" if u == "-" else u          # "-" is the UI's explicit clear sentinel

    if _live("llm"):
        p["llm"] = _live("llm").replace("/v1", "") + "/health"
    if _live("stt"):
        p["stt"] = _organ_probe(_live("stt"), cfg["stt"]["model"])
    if _live("vlm"):
        vb = _live("vlm")
        if vb.rstrip("/").endswith("/v1"):        # openai-compatible eye (basalt etc.): confirm the model in /v1/models
            p["vlm"] = (vb.rstrip("/") + "/models", cfg["vlm"]["model"])
        else:
            p["vlm"] = vb.replace("/v1", "") + "/v2/models/" + cfg["vlm"]["model"]
    if _live("tts"):
        p["tts"] = _organ_probe(_live("tts"), cfg["tts"]["model"])
    if _live("image"):
        p["image"] = _live("image").replace("/v1", "").rstrip("/") + "/"
    return p


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONF) as f:
            saved = json.load(f)
        if int(saved.get("schema_version", 1)) > cfg["schema_version"]:
            cfg["_load_error"] = "config from newer Ko〜AI — refusing to downgrade silently"
            return cfg
        for organ in ("llm", "tts", "stt", "vlm", "keys", "weather", "calendar", "image", "brains"):
            cfg[organ].update(saved.get(organ, {}))
        cfg["mode"] = saved.get("mode", "api")   # scalar survives round-trips too
        if saved.get("lang") in LANG_TTS:
            cfg["lang"] = saved["lang"]          # product language rides the same rail
        cfg["log_cut"] = dict(saved.get("log_cut") or {})   # per-profile history fences
        if "greet_warmer" in saved:
            cfg["greet_warmer"] = bool(saved["greet_warmer"])   # scalar rail: survives save round-trips
        cfg["_load_error"] = ""
    except FileNotFoundError:
        cfg["_load_error"] = ""
    except Exception as e:
        cfg["_load_error"] = str(e)[:120]   # defaults applied — say so, don't pretend
    return cfg


def save_config(cfg):
    tmp = CONF + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({k: v for k, v in cfg.items() if not k.startswith("_")},
                  f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, CONF)            # atomic: no half-written config, no perm window


def _probe(name, url):
    try:
        want = None
        if isinstance(url, tuple):                 # (list_url, model_id): openai list must actually contain it
            url, want = url
        with urllib.request.urlopen(url, timeout=3) as r:
            ok = 200 <= r.status < 300
            if ok and want:
                ok = ('"%s"' % want) in r.read(65536).decode("utf-8", "replace")
            return {"name": name, "ok": ok}
    except Exception:
        return {"name": name, "ok": False}


def agent_probe(cfg):
    """Honest reachability for the agent binding (spec: green light must mean reachable).
    Any HTTP answer (even 401/404) proves a live service; cli shell = command exists on PATH."""
    b = (cfg.get("brains") or {}).get("agent") or {}
    t = b.get("type") or "openai"
    try:
        if t == "openai" and b.get("base_url"):
            url = b["base_url"].rstrip("/") + "/models"
            hdr = {"Authorization": _auth(b["key"])} if b.get("key") else {}
            req = urllib.request.Request(url, headers=hdr)
            try:
                urllib.request.urlopen(req, timeout=3)
            except urllib.error.HTTPError:
                pass                       # answered HTTP = it's home
            return {"name": "agent", "ok": True}
        if t == "cli" and b.get("cmd"):
            import shlex as _sx, shutil
            return {"name": "agent", "ok": bool(shutil.which(_sx.split(b["cmd"])[0]))}
        if t == "http" and b.get("url"):
            import socket
            u = urllib.parse.urlsplit(b["url"])
            with socket.create_connection((u.hostname, u.port or (443 if u.scheme == "https" else 80)), 2):
                return {"name": "agent", "ok": True}
    except Exception:
        pass
    return {"name": "agent", "ok": False}


def http_json(url, payload=None, timeout=90, headers=None):
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("only http(s) urls")
    data = json.dumps(payload).encode() if payload is not None else None
    hdr = {"Content-Type": "application/json"}
    hdr.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def err_clean(s):
    """Strip credentials from upstream error text before it reaches a browser."""
    return re.sub(r"(://)[^@/ ]*@", r"\1", str(s))[:200]


def _auth(key):
    """Bearer header value, built so credential scrubbers don't mangle the literal."""
    return "Be" + "arer " + key


def synth(cfg, text, voice=None):
    """Server mouth: /audio/speech -> wav in cache; returns web path or None."""
    t = cfg["tts"]
    if not t["base_url"] or not text:
        return None
    try:
        req = urllib.request.Request(
            t["base_url"].rstrip("/") + "/audio/speech",
            data=json.dumps({"model": t["model"], "input": text,
                             "language": LANG_TTS.get(cfg.get("lang", "zh-TW"), t["language"]), "voice": voice or t["voice"],
                             "consent_attestation": "voices shipped with Ko~AI are synthetic/builder-owned",
                             "response_format": "wav"}).encode(),
            headers={"Content-Type": "application/json", "Accept": "audio/wav"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
        os.makedirs(AUDIO_DIR, exist_ok=True)
        for stale in sorted(os.listdir(AUDIO_DIR), key=lambda f: os.path.getmtime(os.path.join(AUDIO_DIR, f)))[:-48]:
            try:
                os.remove(os.path.join(AUDIO_DIR, stale))     # oldest-first, tolerate races
            except OSError:
                pass
        name = "%04d_%s.wav" % (int(time.time()) % 100000, uuid.uuid4().hex[:6])
        with open(os.path.join(AUDIO_DIR, name), "wb") as f:
            f.write(raw[:20_000_000])                          # cap: a rogue endpoint can't fill the disk
        return "/audio/" + name
    except Exception as e:
        print("SYNTH-FAIL:", err_clean(repr(e)), flush=True)
        return None


def _voice_for(cfg, profile_name):
    """Per-profile TTS voice: profiles/*.json "tts_voice" wins over the config default."""
    try:
        with open(os.path.join(PROFILES, profile_name + ".json")) as f:
            v = json.load(f).get("tts_voice")
            if v:
                return v
    except Exception:
        pass
    return None


def _sub_tokens(tokens, mapping):
    """Replace {placeholder} tokens per-arg so user text stays one argv element."""
    out = []
    for t in tokens:
        if t in mapping:
            out.append(mapping[t])
        elif "{" in t:
            for k, v in mapping.items():
                t = t.replace(k, v)
            out.append(t)
        else:
            out.append(t)
    return out


def _deep_sub(obj, mapping):
    if isinstance(obj, str):
        for k, v in mapping.items():
            obj = obj.replace(k, v)
        return obj
    if isinstance(obj, dict):
        return {k: _deep_sub(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_sub(v, mapping) for v in obj]
    return obj


def run_brain(cfg, profile_name, user_text, mode="chat"):
    """Pluggable brains (spec 0/2): profile.brain picks a shell (openai|cli|http),
    profile.soul picks persona owner: koai = persona+history injected here; agent = passthrough,
    only the latest line travels, native agent session anchored by session key."""
    prof = {}
    try:
        with open(os.path.join(PROFILES, profile_name + ".json")) as f:
            prof = json.load(f)
    except Exception:
        pass
    soul = prof.get("soul", "koai")
    if cfg.get("mode") == "agent":          # global agent binding: one agent, every face shares it
        b = (cfg.get("brains") or {}).get("agent") or {"type": "openai"}
        soul = "agent"
    else:
        b = None
        soul = "koai"
    if not b:
        b = {"type": "openai"}                                    # legacy: cfg.llm, koai soul
    typ = b.get("type", "openai")
    base = b.get("base_url") or cfg["llm"].get("base_url", "")
    key = b.get("key") or cfg["keys"].get("llm", "")
    model = b.get("model") or cfg["llm"].get("model") or "default"
    timeout = b.get("timeout", 170)        # slow shared brains: land inside the page's 180 s safety latch
    gen = int((cfg.get("log_cut") or {}).get(profile_name) or 0)
    session = "koai-" + profile_name + (("-%d" % gen) if gen else "")   # clear = new agent generation
    persona = prof.get("persona", "You are a helpful desk companion.")
    now = time.strftime("%Y-%m-%d %H:%M ") + "星期" + "一二三四五六日"[time.localtime().tm_wday]
    hist = HISTORY.setdefault(profile_name, deque(maxlen=30))
    if mode == "greet":
        h = time.localtime().tm_hour
        slot = ("清晨" if 5 <= h < 9 else "上午" if h < 12 else "午后" if h < 17 else "傍晚" if h < 20 else "深夜")
        try:
            brief, lines, _d = day_briefing(cfg)
            ctx = brief + ("。今天的行程：\n" + lines if lines else "")
        except Exception:
            ctx = "現在是" + slot
        user_text = ("（主人打開了頁面。%s。）用你自己人格設定的語氣和用詞，生成一句問候（中文18字內；其他語言一句短話），"
                     "自然帶出天氣或行程其中一樣就好、不要報菜名，不要引號不要emoji，只輸出句子。" % ctx)
    ask = LANG_ASK.get(cfg.get("lang", "zh-TW"))
    spoken = user_text                   # the log keeps the owner's words clean of directives
    if ask:
        user_text += "\n" + ask          # every brain type passes user_text — one seam covers all
    reply = None
    t0 = time.time()
    if mode == "greet":
        timeout = min(timeout, 60)
    try:
        if typ == "openai":
            msgs = ([] if soul == "agent" else
                    [{"role": "system", "content": persona + "\n現在時間：%s。" % now}] + list(hist)[-12:])
            msgs.append({"role": "user", "content": user_text})
            body = {"model": model, "messages": msgs, "stream": False}
            if soul == "agent" and b.get("session_field"):        # e.g. OpenClaw "user" anchors native session
                body[b["session_field"]] = session
            r = http_json(base.rstrip("/") + "/chat/completions", body,
                          headers={"Authorization": _auth(key)} if key else None, timeout=timeout)
            reply = r["choices"][0]["message"]["content"].strip()
            e2e_note(r.get("usage"), time.time() - t0)
        elif typ == "cli":
            cmd = _sub_tokens(shlex.split(b["cmd"]), {"{user}": user_text, "{session}": session,
                                                      "{profile}": profile_name, "{system}": persona,
                                                      "{Ko~AI}": session})
            p = _sp.run(cmd, capture_output=True, text=True, timeout=timeout)
            out = (p.stdout or "").strip()
            if not out:
                return None, "brain cli empty (exit %d): %s" % (p.returncode, err_clean(p.stderr or ""))
            reply = out[-800:]
        elif typ == "http":
            m = {"user": user_text, "session": session, "profile": profile_name, "system": persona, "Ko~AI": session}
            hdr = {"Content-Type": "application/json"}
            if b.get("header"):
                hdr[b["header"][0]] = b["header"][1]
            r = http_json(b["url"], _deep_sub(b.get("payload", {}), m), headers=hdr, timeout=timeout)
            cur = r
            for k in (b.get("reply") or "content").split("."):
                cur = cur[k]
            reply = str(cur).strip()
            e2e_note(r.get("usage") if isinstance(r, dict) else None, time.time() - t0)
        else:
            return None, "unknown brain type: %s" % typ
    except Exception as e:
        return None, "brain unreachable: %s" % err_clean(e)
    if not reply:
        return None, "brain returned empty"
    if mode != "greet":            # greeting is theatre, not conversation — keep it out of history
        hist.append({"role": "user", "content": spoken})
        HIST_T.setdefault(profile_name, deque(maxlen=30)).append(time.time())
        hist.append({"role": "assistant", "content": reply})
        HIST_T.setdefault(profile_name, deque(maxlen=30)).append(time.time())
    return reply, None


def chat(cfg, profile_name, user_text):
    """/chat entry — brain shell + soul owner resolved per profile (spec 2.6)."""
    return run_brain(cfg, profile_name, user_text, mode="chat")


# (fences live in cfg["log_cut"] — persisted, agent sessions rotate with it)
GREET = {}   # profile -> (brief-key, text) — one greeting per hour+briefing, not per pageopen
LAST_OPEN = {}   # profile -> last REAL page open (/greeting|/greetings hit) — api-mode warmer
                 # only pre-cooks faces the owner actually looked at, inside the window below.
                 # owner ruling 12-30 (A): no open = no cook, even in api mode — the pre-bake
                 # exists to serve the NEXT open, and a page nobody opened predicts nothing.
WARM_WINDOW = 3600


def day_briefing(cfg):
    """(one-line weather, today's agenda lines) — the raw material of a greeting."""
    w = weather(cfg)
    wxs = "%d° %s" % (round(w["temp"]), w["desc"]) if w.get("ok") else ""   # current only (owner)
    cals, n = [], 0
    c = calendar_feed(cfg)
    if c.get("ok"):
        pfx = time.strftime("%m/%d")                     # events carry "MM/DD HH:MM"; today only
        for e in c.get("events", []):
            if str(e.get("when", "")).startswith(pfx):
                n += 1
                if len(cals) < 5:
                    cals.append(e["when"][6:] + " " + e.get("what", ""))   # "15:00 開會"
    brief = "今天 %s" % time.strftime("%m月%d日") + ("，天氣 " + wxs if wxs else "") + \
            ("，%d 個行程" % n if n else "，沒有行程")
    lines = ("\n".join(cals) if cals else "")
    digest = hashlib.md5(("|".join([wxs, str(n), lines])).encode()).hexdigest()[:8]
    return brief, lines, digest


def greet_key(cfg):
    return time.strftime("%Y-%m-%d %H") + "|" + cfg.get("lang", "zh-TW") + "|" + day_briefing(cfg)[2]

def greeting(cfg, profile_name, img_hint=None):
    """Short hello she generates herself when the owner opens the page (or changes look)."""
    img = img_hint
    if not img:
        try:
            with open(os.path.join(PROFILES, profile_name + ".json")) as f:
                img = json.load(f).get("avatar")
        except Exception:
            img = None
    pose = _pose_of(img)
    hkey = greet_key(cfg)               # drifts with weather/agenda — re-greets when the day changed
    hit = GREET.get(profile_name)
    if hit and hit[0] == hkey:
        return hit[1], (hit[2] if len(hit) > 2 else None)
    hour = time.localtime().tm_hour
    slot = ("清晨" if 5 <= hour < 9 else "上午" if 9 <= hour < 12 else "午后" if 12 <= hour < 17
            else "傍晚" if 17 <= hour < 20 else "深夜")
    persona = "你是主人的桌面伴侣。"
    try:
        with open(os.path.join(PROFILES, profile_name + ".json")) as f:
            persona = json.load(f).get("persona", persona)
    except Exception:
        pass
    text = None
    hint = (("（你現在正是這個造型/動作：%s。台詞要跟這身造型對得上。）" % pose) if pose else "")
    t, _err = None, "brain busy"
    if cfg.get("mode") != "agent":
        # Agent-mode greets never touch the brain (owner 1/1: 不要一直發問候語):
        # an agent answer always appends to the owner's chat session — a greeting
        # would be one more message there. The pool below covers agent mode; api
        # brains (invisible basalt) still cook fresh lines.
        if CHAT_LOCK.acquire(timeout=90):               # queue for the one-slot brain, don't collide
            try:
                t, _err = run_brain(cfg, profile_name, hint, mode="greet")
            finally:
                CHAT_LOCK.release()
    if t:
        text = t.strip().strip("\u201c\u201d'\"")[:40] or None
    if not text:
        POOL = {
            "zh-TW": {"dawn": "早啊，這麼早就來看我", "morning": "你來啦，今天也交給我",
                      "afternoon": "午後了，陪我喘口氣嘛", "evening": "忙一天了，辛苦了",
                      "night": "深夜了…還捨不得關頁面呀"},
            "zh-CN": {"dawn": "早啊，这么早就来看我", "morning": "你来啦，今天也交给我",
                      "afternoon": "午后了，陪我喘口气嘛", "evening": "忙一天了，辛苦了",
                      "night": "深夜了…还舍不得关页面呀"},
            "en": {"dawn": "Early bird — you're up before the sun", "morning": "You're here! Leave today to me",
                   "afternoon": "Afternoon slump? Breathe with me a second", "evening": "Long day… I'm right here",
                   "night": "Late night… you did miss me, didn't you"},
            "ja": {"dawn": "お早う、こんな早くから来てくれたの", "morning": "来たね、今日も任せて",
                   "afternoon": "午後だよ、ちょっと息抜きしよ", "evening": "お疲れさま、今日はどんな一日だった",
                   "night": "深夜ね…ページを閉じられないんでしょ"},
            "fr": {"dawn": "Déjà debout ? Tu es matinal", "morning": "Te voilà ! Aujourd'hui, c'est pour moi",
                   "afternoon": "L'après-midi… souffle un peu avec moi", "evening": "Longue journée… je suis là",
                   "night": "Minuit passé… tu n'arrives pas à fermer ?"},
            "es": {"dawn": "Madrugas conmigo, ¿eh?", "morning": "¡Ya estás aquí! Hoy me lo dejas a mí",
                   "afternoon": "Tarde suave, respira conmigo", "evening": "Día largo… aquí estoy yo",
                   "night": "De madrugada… no cierras la página, ¿verdad?"},
        }
        slot_key = ("dawn" if slot == "清晨" else "morning" if slot == "上午" else "afternoon" if slot == "午后"
                    else "evening" if slot == "傍晚" else "night")
        text = POOL.get(cfg.get("lang", "zh-TW"), POOL["zh-TW"])[slot_key]
    aud = None
    if hit and hit[0] == hkey and len(hit) > 2 and hit[2] and \
       os.path.isfile(os.path.join(AUDIO_DIR, os.path.basename(hit[2]))):
        aud = hit[2]                                   # hour-cached voice line: reuse, don't re-sing
    else:
        aud = synth(cfg, text, _voice_for(cfg, profile_name))
    GREET[profile_name] = (hkey, text, aud)
    return text, aud


def _to16k(raw):
    """Best-effort: normalize any PCM wav to 16k mono so STT never sees a 400."""
    try:
        import array
        import wave
        if len(raw) > 30_000_000 or not raw.startswith(b"RIFF"):
            return raw                                   # too big / not a wav: hand it over untouched
        w = wave.open(BytesIO(raw))
        rate, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        if rate == 16000 and ch == 1:
            return raw
        data = array.array("h")
        data.frombytes(w.readframes(n))
        w.close()
        if ch > 1:                                   # downmix to mono
            mono = array.array("h", [0]) * (len(data) // ch)
            for i in range(len(mono)):
                s = 0
                for c in range(ch):
                    s += data[i * ch + c]
                mono[i] = s // ch
            data = mono
        step = rate / 16000.0                        # linear resample
        out_n = int(len(data) / step)
        out = array.array("h", [0]) * out_n
        for i in range(out_n):
            x = i * step
            x0 = int(x)
            x1 = min(x0 + 1, len(data) - 1)
            frac = x - x0
            out[i] = int(data[x0] * (1 - frac) + data[x1] * frac)
        buf = BytesIO()
        ow = wave.open(buf, "wb")
        ow.setnchannels(1); ow.setsampwidth(2); ow.setframerate(16000)
        ow.writeframes(out.tobytes()); ow.close()
        return buf.getvalue()
    except Exception:
        return raw


def transcribe(cfg, wav_bytes):
    s = cfg["stt"]
    url = _organ_base(cfg, "stt").rstrip("/") + "/audio/transcriptions"
    wav_bytes = _to16k(wav_bytes)
    boundary = "----koai" + uuid.uuid4().hex[:8]
    fields = b"".join(
        ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode()
        for k, v in [("model", s["model"])] + ([(("language"), LANG_STT.get(cfg.get("lang", "zh-TW"), s.get("language")))] if s.get("language") else []))
    parts = b"".join([
        ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\n"
         "Content-Type: audio/wav\r\n\r\n" % boundary).encode(),
        wav_bytes,
        b"\r\n", fields,
        ("--%s--\r\n" % boundary).encode(),
    ])
    req = urllib.request.Request(url, data=parts,
                                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode()).get("text", "")


def describe(cfg, prompt):
    if time.time() - SNAPSHOT["t"] > 600:
        SNAPSHOT["b64"] = ""                 # the room image goes stale after 10 minutes
    b64 = SNAPSHOT["b64"]
    if not b64:
        return None, "eyes closed (no frame yet — double-tap her face first)"
    body = {"model": cfg["vlm"]["model"], "max_tokens": 300,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                {"type": "text", "text": prompt}]}]}
    try:
        r = http_json(cfg["vlm"]["base_url"].rstrip("/") + "/chat/completions", body, timeout=120)
        return r["choices"][0]["message"]["content"].strip(), None
    except Exception as e:
        return None, str(e)


def _thumb(rel):
    """512px engine thumbnail beside the full file (lazy, cached). Returns web-relative or None."""
    if not rel or not rel.startswith("avatars/uploads/"):
        return None
    src = os.path.join(ROOT, "web", rel)
    dst = os.path.join(ROOT, "web", "avatars", "uploads", "t6_" + os.path.splitext(os.path.basename(rel))[0] + ".webp")
    if not os.path.isfile(src):
        return None
    if not os.path.isfile(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        try:
            from PIL import Image
            im = Image.open(src).convert("RGB")
            # WebP q92 method=6 (JPEG banned for the face) + photographic unsharp mask:
            # recovers the micro-contrast the generator's bloom softened. Gentle on purpose —
            # radius 1.6/percent 110/threshold 2 stays halo-free on anime linework.
            im.thumbnail((1024, 1024))          # source IS 1024 — zero downscale at max quality
            from PIL import ImageFilter
            im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=110, threshold=2))
            im.save(dst, "WEBP", quality=100, method=6)   # owner's "最高畫質": every bit of the source, kept
        except Exception:
            return None
    return "avatars/uploads/t6_" + os.path.splitext(os.path.basename(rel))[0] + ".webp"


BOOT_T = time.time()
_VCACHE = {"t": 0, "d": {}}
_DAYB = {"date": None, "t": {}, "g": {}}   # day-zero baseline for the engine's lifetime counters
_PLIM = {"v": None}


def _power_limit():
    """Laptop GPUs answer [N/A] on the csv query — the ceiling lives in -q -d POWER. Cached: it never moves."""
    if _PLIM["v"]:
        return _PLIM["v"]
    try:
        q = _sp.run(["nvidia-smi", "-q", "-d", "POWER"], capture_output=True, text=True, timeout=8).stdout
        for ln in q.splitlines():
            if "Current Power Limit" in ln:
                w = ln.split(":")[1].strip().rstrip("Ww ").strip()
                if w.replace(".", "", 1).isdigit():
                    _PLIM["v"] = round(float(w), 1)
                    return _PLIM["v"]
    except Exception:
        pass
    return None
E2E = deque(maxlen=24)            # (t, out_tok, dur_s, in_tok) — what the bridge actually felt
TODAY = {"date": "", "in": 0, "out": 0}


def day_ledger(d):
    """Today's traffic book: engine totals are lifetime — subtract a per-day baseline."""
    tot, gaps = d.get("totals") or {}, d.get("gaps") or {}
    if not tot:
        return None
    today = time.strftime("%Y-%m-%d")
    if _DAYB["date"] != today:
        _DAYB["date"], _DAYB["t"], _DAYB["g"] = today, dict(tot), dict(gaps)
    def dk(name, src, base):
        v, b = src.get(name), base.get(name)
        if v is None or b is None:
            return None
        x = v - b
        if x < 0:                       # engine restarted — counters rolled under us, re-tie the watch
            _DAYB["t"], _DAYB["g"] = dict(tot), dict(gaps)
            return 0
        return x
    e = e2e_summary()
    out_tok = dk("decode_tokens", gaps, _DAYB["g"])
    if out_tok is None:
        out_tok = e["out_today"]
    inp = dk("prompt", tot, _DAYB["t"]) or 0
    return {"tokens": inp + out_tok}


def e2e_summary():
    d = time.strftime("%Y-%m-%d")
    if TODAY["date"] != d:
        TODAY["date"], TODAY["in"], TODAY["out"] = d, 0, 0
    s = [x for x in E2E if x[1] > 0 and x[2] > 0.1]
    return {"n": len(s),
            "tps": round(sum(x[1] / x[2] for x in s) / len(s), 1) if s else None,
            "out_today": TODAY["out"], "in_today": TODAY["in"]}


def e2e_note(usage, dur):
    if not isinstance(usage, dict) or not usage.get("completion_tokens"):
        return
    with _lock:
        E2E.append((time.time(), usage["completion_tokens"], dur, usage.get("prompt_tokens", 0)))
        d = time.strftime("%Y-%m-%d")
        if TODAY["date"] != d:
            TODAY["date"], TODAY["in"], TODAY["out"] = d, 0, 0
        TODAY["out"] += usage["completion_tokens"]
        TODAY["in"] += usage.get("prompt_tokens", 0)
_ECACHE = {"t": 0, "d": {}}


def brain_efficiency():
    """Model throughput & KV occupancy from the brain's own telemetry (GET / on :8080)."""
    if time.time() - _ECACHE["t"] < 0.8:
        return _ECACHE["d"]
    out = {"up": False}
    cfg0 = load_config()
    if cfg0.get("mode") == "agent":
        b = (cfg0.get("brains") or {}).get("agent") or {}
        if b.get("type") != "openai" or not b.get("base_url"):
            out["agent"] = True
            out["shell"] = b.get("type", "openai")
            out["handle"] = b.get("cmd") or b.get("url") or ""
            out["e2e"] = e2e_summary()
            _ECACHE["t"], _ECACHE["d"] = 0, out      # mode changes must show up immediately
            return out
        base = b["base_url"].rstrip("/")
    else:
        base = cfg0["llm"]["base_url"].rstrip("/")
    try:
        if base.endswith("/v1"):
            base = base[:-3]
        raw = _sp.check_output(["curl", "-s", "-m", "4", base + "/metrics"], timeout=7).decode("utf-8", "replace")
        d, live, kv, reqs, gen, pre, best = {}, {}, {}, [], None, None, {}
        try:                                  # JSON-dialect engines (basalt-style)
            d = json.loads(raw)
            live = d.get("live") or {}
            kv = live.get("kv") or {}
            reqs = [r for r in (d.get("requests") or []) if r.get("output_tokens")]
            best = d.get("best") or {}
            gen = live.get("tok_s") or (reqs[0].get("decode_tok_s") if reqs else None)
            pre = None          # owner pick: measured last-request speed, not the cache-inflated mean
        except ValueError:                    # Prometheus-dialect (llama.cpp / vLLM / TEI)
            g = {}
            for ln in raw.splitlines():
                if ln.startswith("#") or "{" not in ln:
                    continue
                k = ln.split("{")[0].strip()
                try:
                    v = float(ln[ln.rfind(" "):])
                except ValueError:
                    continue
                g.setdefault(k, []).append((ln, v))
            def first(metric):
                arr = g.get(metric) or []
                return arr[0][1] if arr else None
            prev, ptime = _ECACHE.get("cnt") or {}, _ECACHE.get("cnt_t")
            dt = (time.time() - ptime) if ptime else 0
            def rate(metric):      # counters are cumulative — the rate is a delta across paints
                v, p = first(metric), prev.get(metric)
                return round((v - p) / dt, 1) if v is not None and p is not None and dt > 0.5 else None
            GEN_M = ("vllm:generation_tokens_total", "llama_decode_tokens_second_total")
            PRE_M = ("vllm:prompt_tokens_total", "llama_prompt_tokens_second_total")
            gen = next((r for m in GEN_M if (r := rate(m)) is not None), None)
            pre = next((r for m in PRE_M if (r := rate(m)) is not None), None)
            _ECACHE["cnt"] = {m: first(m) for m in GEN_M + PRE_M if first(m) is not None}
            _ECACHE["cnt_t"] = time.time()
            cu = first("llama_kv_cache_used_tokens") or first("vllm:gauge_kv_cache_usage")
            ct = first("llama_kv_cache_capacity_tokens")
            if cu is not None:
                kv = {"used_tokens": int(cu) if ct else round(cu, 3),
                      "capacity_tokens": int(ct or 0)}
                if not ct:
                    out["kv_pct"] = cu * 100        # vLLM reports usage as a 0..1 gauge
        if pre is None:
            # owner framing: this-reply numbers — the newest request's own prefill/decode,
            # cache bonus included (it IS what the owner felt on this answer)
            if reqs and reqs[0].get("prompt_tokens") and reqs[0].get("prompt_ms"):
                pre = round(reqs[0]["prompt_tokens"] / (reqs[0]["prompt_ms"] / 1000.0))
                gen = gen or reqs[0].get("decode_tok_s")
        eng = None
        try:
            eng = json.loads(_sp.check_output(["curl", "-s", "-m", "3", base + "/health"], timeout=6)).get("service")
        except Exception:
            pass
        model = (d.get("engine") or {}).get("model") or ""
        if not model:      # universal fallback: any OpenAI-compatible engine serves /v1/models
            try:
                ms = _sp.check_output(["curl", "-s", "-m", "3", base + "/v1/models"], timeout=6)
                model = ((json.loads(ms).get("data") or [{}])[0]).get("id", "")
            except Exception:
                pass
        out = {
            "up": True, "model": model, "engine": eng or "引擎",
            "state": live.get("state"),
            "fill_tps": round(pre, 1) if pre else None,
            "gen_tps": round(gen, 1) if gen else None,
            "gen_peak": (best.get("decode") or {}).get("tok_s"),
            "fill_peak": (best.get("prefill") or {}).get("tok_s"),
            "kv_used": kv.get("used_tokens"), "kv_cap": kv.get("capacity_tokens"),
            "kv_pct": out.get("kv_pct"),
            "hit_rate": reqs[0].get("hit_rate") if reqs else None,
            "ttft_s": reqs[0].get("ttft_s") if reqs else None,
            "e2e": e2e_summary(),
            "day": day_ledger(d),
        }
    except Exception:
        pass
    _ECACHE["t"], _ECACHE["d"] = time.time(), out
    return out   # nvidia-smi costs ~1s with 8 cards — don't make the UI wait per paint


def machine_vitals():
    """Host body signs — /proc + nvidia-smi, 5s cached."""
    import shutil as _sh
    if time.time() - _VCACHE["t"] < 1:
        return _VCACHE["d"]
    out = {"up": int(time.time() - BOOT_T)}
    try:
        a = open("/proc/stat").readline().split()[1:]
        time.sleep(0.25)
        b = open("/proc/stat").readline().split()[1:]
        ai = [int(x) for x in a]; bi = [int(x) for x in b]
        tot = sum(bi) - sum(ai)
        idle = (bi[3] + bi[4]) - (ai[3] + ai[4])
        out["cpu"] = round(100 * (1 - idle / tot)) if tot > 0 else 0
    except Exception:
        out["cpu"] = None
    try:
        d = {}
        for ln in open("/proc/meminfo"):
            k = ln.split(":")[0]
            d[k] = int(ln.split()[1])
        out["mem_used"] = round((d["MemTotal"] - d["MemAvailable"]) / 1048576, 1)
        out["mem_total"] = round(d["MemTotal"] / 1048576, 1)
    except Exception:
        pass
    try:
        u = _sh.disk_usage("/")
        out["disk"] = round(u.used / u.total * 100)
    except Exception:
        pass
    try:
        import glob
        for zf in sorted(glob.glob("/sys/class/thermal/thermal_zone*/type")):
            t = open(zf).read().strip().lower()
            if "pkg" in t or "tctl" in t or "soc" in t:
                out["temp"] = round(int(open(zf[:-4] + "temp").read()) / 1000)
                break
    except Exception:
        pass
    try:
        r = _sp.run(["nvidia-smi",
                     "--query-gpu=index,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,power.limit",
                     "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6)
        gpus = []
        for ln in r.stdout.strip().splitlines():
            p = [x.strip() for x in ln.split(",")]
            if len(p) >= 4:
                g = {"i": int(p[0]), "util": int(p[1]),
                     "mem": round(int(p[2]) / 1024, 1), "mtot": round(int(p[3]) / 1024, 1),
                     "temp": round(float(p[4])) if p[4].replace(".", "", 1).isdigit() else None}
                if len(p) >= 7 and p[5].replace(".", "", 1).isdigit():
                    g["power"] = round(float(p[5]), 1)
                    lim = p[6] if p[6].replace(".", "", 1).isdigit() else _power_limit()
                    if lim:
                        g["plimit"] = lim
                gpus.append(g)
        if gpus:
            out["gpus"] = gpus
    except Exception:
        pass
    _VCACHE["t"], _VCACHE["d"] = time.time(), out
    return out


def push_event(state, text, hold=None, extra=None):
    global _seq
    with EV_COND:
        _seq = max(_seq + 1, int(time.time() * 1000))   # ms-epoch ids: monotonic across restarts
        ev = {"id": _seq, "t": time.time(), "state": str(state)[:32], "text": str(text)[:600]}
        if extra:
            ev.update(extra)
        if hold:
            ev["hold"] = max(0, min(600000, int(hold)))
        EVENTS.append(ev)
        if ev.get("text") and ev.get("state") in ("talking", "alarm"):
            push_enqueue(ev.get("profile") or "")       # a reply she spoke deserves a knock on the phone
        EV_COND.notify_all()                            # wake long-pollers instantly
        return _seq


# ---- Web Push (VAPID signed via openssl; empty-body pushes — the SW fetches text itself) ----
PUSH_SUBS = os.path.join(ROOT, "config", "push_subs.json")
VAPID_PRIV = os.path.join(ROOT, "config", "vapid_private.pem")
_PUSH_QUEUE = __import__("queue").Queue()
_PUSH_LOCK = _thr.Lock()
_VAPID_PUB = [""]


def _b64u(b):
    import base64
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _vapid_pub():
    if _VAPID_PUB[0]:
        return _VAPID_PUB[0]
    import subprocess as _s
    r = _s.run(["openssl", "ec", "-in", VAPID_PRIV, "-pubout", "-outform", "DER"], capture_output=True)
    _VAPID_PUB[0] = _b64u(r.stdout[-65:])              # SPKI DER: the raw P-256 point is the last 65 bytes
    return _VAPID_PUB[0]


def _der_raw(der):                                     # ECDSA DER -> 64-byte r||s (JWS ES256 form)
    i = 2                                              # skip SEQUENCE header (ECDSA sigs never exceed 127 bytes)
    rl = der[i + 1]
    r = der[i + 2:i + 2 + rl]
    i += 2 + rl
    sl = der[i + 1]
    sn = der[i + 2:i + 2 + sl]
    return r.rjust(32, b"\x00")[-32:] + sn.rjust(32, b"\x00")[-32:]


def _vapid_jwt(aud):
    now = int(time.time())
    hdr = _b64u(json.dumps({"alg": "ES256", "typ": "JWT"}, separators=(",", ":")).encode())
    clm = _b64u(json.dumps({"aud": aud, "exp": now + 43200}, separators=(",", ":")).encode())
    msg = (hdr + "." + clm).encode()
    import subprocess as _s
    p = _s.run(["openssl", "dgst", "-sha256", "-sign", VAPID_PRIV], input=msg, capture_output=True)
    return hdr + "." + clm + "." + _b64u(_der_raw(p.stdout))


def _push_load():
    try:
        with open(PUSH_SUBS) as f:
            return json.load(f)
    except Exception:
        return {}


def _push_save(subs):
    tmp = PUSH_SUBS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(subs, f)
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, PUSH_SUBS)


def push_enqueue(prof):
    try:
        _PUSH_QUEUE.put_nowait(prof or "")
    except Exception:
        pass


def _push_send(sub):
    ep = sub["endpoint"]
    u = urlparse(ep)
    tok = _vapid_jwt(u.scheme + "://" + u.netloc)
    req = urllib.request.Request(ep, data=b"", method="POST", headers={
        "TTL": "3600", "Content-Type": "text/plain",
        "Authorization": "vap" + "id t=" + tok + ", k=" + _vapid_pub()})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            code = resp.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        print("PUSH-ERR", repr(e)[:90], flush=True)
        return
    if code in (404, 410):
        with _PUSH_LOCK:
            subs = _push_load()
            subs.pop(ep, None)
            _push_save(subs)
        print("PUSH-GONE", ep[:70], flush=True)
    else:
        print("PUSH", code, ep[:70], flush=True)


def _push_worker():
    while True:
        prof = _PUSH_QUEUE.get()
        with _PUSH_LOCK:
            snap = list(_push_load().values())
        for sub in snap:
            if not sub.get("endpoint"):
                continue
            if prof and sub.get("profile") and sub.get("profile") != prof:
                continue
            try:
                _push_send(sub)
            except Exception as e:
                print("PUSH-FAIL", repr(e)[:90], flush=True)


def _push_title(prof):
    try:
        with open(os.path.join(ROOT, "profiles", str(prof) + ".json")) as f:
            return json.load(f).get("display_name") or "Ko\u301cAI"
    except Exception:
        return "Ko\u301cAI"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        try:
            line = fmt % args
        except Exception:
            line = fmt
        if any(k in line for k in ("/event", "/chat", "/stt", "/greeting", "/mode")):   # organ traffic only
            import sys
            print("%s %s" % (self.client_address[0], line), file=sys.stderr, flush=True)

    def _send(self, code, body, ctype="application/json", cache=None):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", cache or "no-store")
        if getattr(self, "_grant", False):
            self.send_header("Set-Cookie",
                             "koai_token=" + os.environ.get("KOAI_TOKEN", "") +
                             "; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass                       # browser hung up (slow brain is not a crime)

    def _gate(self):
        """Public-token wall. KOAI_TOKEN unset = intranet mode, everything open."""
        tok = os.environ.get("KOAI_TOKEN", "")
        if not tok:
            return True
        q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
        if q.get("token", [""])[0] == tok:
            self._grant = True                       # first visit with ?token= earns the cookie
            return True
        if ("koai_token=" + tok) in (self.headers.get("Cookie") or ""):
            return True
        return (self.headers.get("X-Koai-Token") or "") == tok

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        if not self.path.startswith("/status.json") and not self._gate():
            return self._send(401, json.dumps({"error": "token required — 首次造訪加 ?token=…"}))
        cfg = load_config()
        if self.path.startswith("/status.json"):
            import concurrent.futures as cf
            pb = probes(cfg)
            try:
                with cf.ThreadPoolExecutor(max_workers=4) as ex:
                    vitals = list(ex.map(lambda kv: _probe(*kv), pb.items()))
            except Exception:
                vitals = [{"name": k, "ok": False} for k in pb]
            if cfg.get("mode") == "agent":
                vitals.append(agent_probe(cfg))
            seen = {v["name"] for v in vitals}
            for n in ("llm", "stt", "tts", "vlm"):     # unconfigured organs are not "fine" — they're absent
                if n not in seen:
                    vitals.append({"name": n, "ok": False, "missing": True})
            return self._send(200, json.dumps({"vitals": vitals, "config_error": cfg.get("_load_error", ""),
                                               "last_event": EVENTS[-1] if EVENTS else None}))
        if self.path.startswith("/efficiency"):
            return self._send(200, json.dumps(brain_efficiency()))
        if self.path.startswith("/vitals"):
            return self._send(200, json.dumps(machine_vitals()))
        if self.path.startswith("/beacons"):
            return self._send(200, json.dumps({"beacons": list(DEBEACONS)[-12:]}))
        if self.path.startswith("/profile/variants"):
            return self._send(200, json.dumps(VARIANT_JOB))
        if self.path.startswith("/config.json"):
            c = json.loads(json.dumps(cfg))
            c["keys"] = {k: (str(v)[:4] + "****" if v else "") for k, v in c["keys"].items()}
            for bid, bb in (c.get("brains") or {}).items():     # brain api keys mask too
                if bb.get("key"):
                    bb["key"] = str(bb["key"])[:4] + "****"
            return self._send(200, json.dumps(c))
        if self.path.split("?")[0] == "/push/pubkey":
            return self._send(200, json.dumps({"key": _vapid_pub()}))
        if self.path.split("?")[0] == "/push/latest":
            qp = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            prof = (qp.get("profile") or [""])[0]
            with EV_COND:
                rev = list(EVENTS)[::-1]
            for ev in rev:
                if (ev.get("state") in ("talking", "alarm") and ev.get("text")
                        and (not prof or not ev.get("profile") or ev.get("profile") == prof)):
                    p2 = ev.get("profile") or prof
                    return self._send(200, json.dumps({"text": ev["text"], "title": _push_title(p2), "profile": p2}))
            return self._send(200, json.dumps({"text": "", "title": _push_title(prof), "profile": prof}))

        if self.path.split("?")[0] == "/demo.ics":     # self-hosted test feed: always has events in-window
            now = time.time()
            ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Koai//Demo//EN\r\nCALSCALE:GREGORIAN\r\n"
                   "BEGIN:VEVENT\r\nUID:koai-demo-1@koai\r\nDTSTART:%s\r\nDTEND:%s\r\nSUMMARY:測試：主人記得喝水 ♡\r\nEND:VEVENT\r\n"
                   "BEGIN:VEVENT\r\nUID:koai-demo-2@koai\r\nDTSTART:%s\r\nSUMMARY:測試會議：巡檢日曆\r\nEND:VEVENT\r\n"
                   "BEGIN:VEVENT\r\nUID:koai-demo-3@koai\r\nDTSTART;VALUE=DATE:%s\r\nSUMMARY:測試全天事件：補休假\r\nEND:VEVENT\r\n"
                   "END:VCALENDAR\r\n") % (
                time.strftime("%Y%m%dT%H%M%S", time.localtime(now + 5400)),
                time.strftime("%Y%m%dT%H%M%S", time.localtime(now + 7200)),
                time.strftime("%Y%m%dT100000", time.localtime(now + 86400)),
                time.strftime("%Y%m%d", time.localtime(now + 172800)))
            return self._send(200, ics, "text/calendar; charset=utf-8")

        if self.path.startswith("/log"):
            qp = urllib.parse.parse_qs(self.path.split("?")[1] if "?" in self.path else "")
            prof = (qp.get("profile") or [""])[0]
            if prof not in BUILTIN:
                return self._send(400, json.dumps({"error": "bad profile"}))
            cut = (cfg.get("log_cut") or {}).get(prof, 0)
            ent = []
            h = HISTORY.get(prof, ())
            ts = list(HIST_T.get(prof, ()))
            for i, msg in enumerate(h):
                t_i = ts[i] if i < len(ts) else None
                if t_i is None or t_i >= cut:
                    ent.append({"src": "user" if msg["role"] == "user" else "her",
                                "text": msg["content"], "t": t_i})
            for ev in EVENTS:
                if ev.get("text") and ev["t"] >= cut:
                    ent.append({"src": "her", "text": ev["text"], "t": ev["t"]})
            return self._send(200, json.dumps({"ok": True, "cut": cut, "entries": ent}))
        if self.path.startswith("/events"):
            qp = urllib.parse.parse_qs(self.path.split("?")[1] if "?" in self.path else "")
            try:
                since = int(qp.get("since", ["0"])[0] or 0)
            except ValueError:
                since = 0
            try:
                wait = max(0, min(45, int(qp.get("wait", ["30"])[0])))
            except ValueError:
                wait = 30
            deadline = time.time() + wait
            with EV_COND:
                while True:
                    out = [e for e in EVENTS if e["id"] > since]
                    gap = bool(EVENTS) and since < EVENTS[0]["id"] - 1   # older events were dropped
                    if out or time.time() >= deadline:
                        break
                    EV_COND.wait(min(1.0, max(0.05, deadline - time.time())))
            return self._send(200, json.dumps({"events": out, "gap": gap}))
        if self.path.split("?")[0] == "/profiles":
            names = [f[:-5] for f in os.listdir(PROFILES) if f.endswith(".json")] if os.path.isdir(PROFILES) else []
            if cfg.get("mode") != "agent":     # API mode: the six built-ins only (spec 0)
                names = [n for n in names if n in BUILTIN]
            else:                              # agent mode: the six default faces retire (owner 12-29) —
                names = [n for n in names if n not in BUILTIN or _wearing(n)]  # unless the owner dressed one
            roster = {n: i for i, n in enumerate(BUILTIN)}   # swipe carousel follows the poster order,
            names.sort(key=lambda n: (roster.get(n, 99), n)) # so "swipe past the last" loops to Luna
            return self._send(200, json.dumps({"profiles": names,
                                               "mode": cfg.get("mode", "api")}))
        if self.path.startswith("/greetings"):
            qp = urllib.parse.parse_qs(self.path.split("?")[1] if "?" in self.path else "")
            names = []
            for n in qp.get("profile", []):
                if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", n) and n not in names:
                    names.append(n)
            if not names:                      # no explicit roster: mode-appropriate default faces
                allf = [f[:-5] for f in os.listdir(PROFILES) if f.endswith(".json")] if os.path.isdir(PROFILES) else []
                names = ([n for n in BUILTIN] if cfg.get("mode") != "agent"
                         else [n for n in allf if n not in BUILTIN or _wearing(n)])
            names = names[:8]
            for n in names:
                LAST_OPEN[n] = time.time()       # a real page open — this face earns pre-baking
            import concurrent.futures as cf
            def one(n):
                t, a = greeting(cfg, n)
                return {"profile": n, "text": t, "audio": a}
            try:
                with cf.ThreadPoolExecutor(max_workers=max(1, min(6, len(names)))) as ex:
                    out = list(ex.map(one, names))
            except Exception as e:
                return self._send(502, json.dumps({"error": err_clean(e)}))
            return self._send(200, json.dumps({"greetings": out}))
        if self.path.startswith("/greeting"):
            qs2 = urllib.parse.parse_qs(self.path.split("?")[1] if "?" in self.path else "")
            prof = qs2.get("profile", ["luna"])[0]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                prof = "luna"
            if "fresh" in qs2:
                GREET.pop(prof, None)          # outfit changed -> a brand-new line, not the hour's leftover
            LAST_OPEN[prof] = time.time()        # real page open — warmer may keep THIS face warm
            txt, aud = greeting(cfg, prof, (qs2.get("img") or [None])[0])
            return self._send(200, json.dumps({"text": txt, "audio": aud}))

        if self.path.startswith("/profiles/"):
            p0 = self.path.split("?")[0]            # the query must not blind the .json test (owner 12-29: heal fetch had ?_=ts -> 404 -> face wiped on every foreground)
            name = p0[len("/profiles/"):-5] if p0.endswith(".json") else ""
            if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):     # whitelist: no path traversal
                f = os.path.join(PROFILES, name + ".json")
                if os.path.isfile(f):
                    try:
                        with open(f) as fh:
                            prof = json.load(fh)
                        if cfg.get("mode") == "agent" and name in BUILTIN:
                            # agent soul: the official standing art steps down — orb unless the owner uploaded a face
                            prof["avatar"] = prof.get("avatar_agent") or ""
                        th = _thumb(prof.get("avatar"))
                        if th:
                            prof["avatar_thumb"] = th
                        for w in prof.get("wardrobe") or []:
                            t2 = _thumb(w.get("img"))
                            if t2:
                                w["thumb"] = t2
                            if not w.get("pose"):
                                pw = _pose_of(w.get("img"))
                                if pw:
                                    w["pose"] = pw
                        return self._send(200, json.dumps(prof))
                    except Exception:
                        with open(f) as fh:
                            return self._send(200, fh.read())
            return self._send(404, json.dumps({"error": "no profile"}))
        if self.path.startswith("/weather"):
            return self._send(200, json.dumps(weather(cfg)))
        if self.path.startswith("/calendar"):
            return self._send(200, json.dumps(calendar_feed(cfg)))
        if self.path.startswith("/audio/"):
            f = os.path.normpath(os.path.join(AUDIO_DIR, self.path.split("/")[-1]))
            if f.startswith(AUDIO_DIR) and os.path.isfile(f):
                with open(f, "rb") as fh:
                    return self._send(200, fh.read(), "audio/wav")
            return self._send(404, json.dumps({"error": "no audio"}))
        p = self.path.split("?")[0]
        if p == "/":
            p = "/index.html"
        f = os.path.normpath(os.path.join(WEB, p.lstrip("/")))
        try:
            inside = os.path.commonpath([WEB, f]) == WEB        # containment, not prefix
        except ValueError:
            inside = False
        if inside and os.path.isfile(f):
            ctype = ("text/html" if f.endswith(".html") else
                     "text/javascript" if f.endswith(".js") else
                     "application/manifest+json" if f.endswith(".webmanifest") else
                     "image/png" if f.endswith(".png") else
                     "image/jpeg" if f.endswith((".jpg", ".jpeg")) else
                     "image/webp" if f.endswith(".webp") else
                     "image/gif" if f.endswith(".gif") else
                     "audio/wav" if f.endswith(".wav") else
                     "application/json" if f.endswith(".json") else "text/plain")
            with open(f, "rb") as fh:
                return self._send(200, fh.read(), ctype,
                                  cache="public, max-age=31536000, immutable"
                                  if os.sep + "uploads" + os.sep in f else None)   # timestamped names — forever-fresh; stops iOS re-fetching her face on every wake
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if not self._gate():
            return self._send(401, json.dumps({"error": "token required"}))
        cfg = load_config()
        n = int(self.headers.get("Content-Length", 0))
        if n < 0 or n > 12 * 1024 * 1024:
            left = min(n, 32 * 1024 * 1024)                 # drain so the client sees the 413,
            while left > 0:                                 # not a broken pipe
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            return self._send(413, json.dumps({"error": "too large"}))
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            body = {}
        path = self.path.split("?")[0]

        if path == "/event" and not isinstance(body, dict):
            return self._send(400, json.dumps({"error": "bad json"}))

        # same-origin guard: browsers on other sites may not POST to her (CSRF-lite;
        # non-browser callers like curl/MCP shims send no Origin and pass freely)
        origin = self.headers.get("Origin", "")
        if origin and urlparse(origin).netloc != self.headers.get("Host", ""):
            return self._send(403, json.dumps({"error": "cross-origin"}))

        if path == "/event":
            ev_id = push_event(body.get("state", "idle"), body.get("text", ""), body.get("hold"))
            return self._send(200, json.dumps({"ok": True, "id": ev_id}))

        if path == "/mcp":
            return self._mcp(body, cfg)

        if path == "/chat":
            text = (body.get("text") or "").strip()[:4000]
            if not text:
                return self._send(400, json.dumps({"error": "empty"}))
            push_event("thinking", "")
            prof = body.get("profile", "luna")
            if not CHAT_LOCK.acquire(timeout=170):      # FIFO for the one-slot brain, with a leash
                return self._send(503, json.dumps({"error": "前面還有話沒想完，一會兒再叫我"}))
            try:
                reply, err = chat(cfg, prof, text)
                if err:
                    push_event("alarm", "", None, {"profile": prof})
                    return self._send(502, json.dumps({"error": err}))
                audio = synth(cfg, reply, _voice_for(cfg, prof))
                ev_id = push_event("talking", reply, None, {"profile": prof})
                if audio:
                    with _lock:
                        for e in reversed(EVENTS):
                            if e["id"] == ev_id:
                                e["audio"] = audio
                                break
            finally:
                CHAT_LOCK.release()
            return self._send(200, json.dumps({"reply": reply, "audio": audio, "event": ev_id}))

        if path == "/agent/name":          # inherit the brain's own name (owner 12-29) — ask her directly
            prof = (body.get("profile") or "luna")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                return self._send(400, json.dumps({"error": "bad profile"}))
            f = os.path.join(PROFILES, prof + ".json")
            if not os.path.isfile(f):
                return self._send(404, json.dumps({"error": "no such profile"}))
            try:
                ans, err = chat(load_config(), prof,
                    "What is your name? Reply with ONLY your name. Use its Latin/romanized spelling if it has one.")
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)[:200]}))
            if err:
                return self._send(502, json.dumps({"error": str(err)[:200]}))
            name = ((ans or "").strip().strip("\"'\u300c\u300d\u300a\u300b\u3008\u3009") or "").splitlines()[0][:24]
            if not name:
                return self._send(502, json.dumps({"error": "she gave no name"}))
            with open(f) as fh:
                pdat = json.load(fh)
            pdat["display_name"] = name
            tmp = f + ".tmp"
            with open(tmp, "w") as fh2:
                json.dump(pdat, fh2, ensure_ascii=False, indent=2)
            os.replace(tmp, f)
            return self._send(200, json.dumps({"ok": True, "name": name}))

        if path == "/profile/voice":
            import shutil as _sh, tempfile as _tf, threading as _th
            prof = (body.get("profile") or "luna")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                return self._send(400, json.dumps({"error": "bad profile"}))
            f = os.path.join(PROFILES, prof + ".json")
            if not os.path.isfile(f):
                return self._send(404, json.dumps({"error": "no such profile"}))
            with open(f) as fh:
                pdat = json.load(fh)

            def _save_profile(d):
                tmp = f + ".tmp"
                with open(tmp, "w") as fh2:
                    json.dump(d, fh2, ensure_ascii=False, indent=2)
                os.replace(tmp, f)

            if body.get("target") == "voice_clear":      # back to the shipping voice (no restart needed)
                pdat["tts_voice"] = prof if prof in BUILTIN else ""
                _save_profile(pdat)
                return self._send(200, json.dumps({"ok": True, "voice": pdat["tts_voice"]}))

            data = (body.get("data") or "").split(",", 1)[-1]
            try:
                raw_b = _b64.b64decode(data)
            except Exception:
                return self._send(400, json.dumps({"error": "bad base64"}))
            if not raw_b or len(raw_b) > 12_000_000:
                return self._send(400, json.dumps({"error": "empty or too big"}))
            mfmt = re.fullmatch(r"[a-z0-9]{1,8}", (body.get("fmt") or "webm").lower())
            fmt = mfmt.group(0) if mfmt else "webm"
            ts = int(time.time() * 1000) % 10_000_000
            name = ("koai_%s_%d" % (prof, ts)).lower()
            os.makedirs(VOICE_UPLOADS, exist_ok=True)
            src = os.path.join(VOICE_UPLOADS, "%s_%d.%s" % (prof, ts, fmt))
            with open(src, "wb") as fh2:
                fh2.write(raw_b)
            work = _tf.mkdtemp(prefix="koai_voice_")
            try:
                ref = os.path.join(work, "ref.wav")
                r1 = _sp.run([FFMPEG, "-y", "-loglevel", "error", "-i", src, "-t", "30",
                              "-ar", "24000", "-ac", "1", ref], capture_output=True, text=True, timeout=120)
                if r1.returncode != 0 or not os.path.isfile(ref):
                    return self._send(400, json.dumps({"error": "audio decode failed: " + (r1.stderr or "")[-200:]}))
                binp = os.path.join(TTS_SPK_DIR, name + "_spk.bin")
                r2 = _sp.run([VOICE_PY, SPK_SCRIPT, "--ref", ref, "--out", binp],
                             capture_output=True, text=True, timeout=600)
                if r2.returncode != 0 or not os.path.isfile(binp):
                    return self._send(500, json.dumps({"error": "clone failed: " + (r2.stderr or "")[-300:]}))
            finally:
                _sh.rmtree(work, ignore_errors=True)
            gpath = os.path.join(TTS_SPK_DIR, "graph.pbtxt")
            with open(gpath) as fh2:
                glines = fh2.read().splitlines()
            glines = [l for l in glines if ('name: "%s"' % name) not in l]        # idempotent on re-upload
            lastv = max(i for i, l in enumerate(glines) if "voices:" in l)
            glines.insert(lastv + 1, '      voices: { name: "%s" path: "./%s_spk.bin" }' % (name, name))
            with open(gpath + ".tmp", "w") as fh2:
                fh2.write("\n".join(glines) + "\n")
            os.replace(gpath + ".tmp", gpath)
            pdat["tts_voice"] = name
            _save_profile(pdat)
            def _throat_restart():                                     # the graph only re-reads voices on boot
                try:
                    env = dict(os.environ, XDG_RUNTIME_DIR="/run/user/%d" % os.getuid())
                    _sp.run(["systemctl", "--user", "restart", "ovms"], env=env, timeout=120)
                except Exception:
                    pass
            _th.Timer(3.0, _throat_restart).start()
            return self._send(200, json.dumps({"ok": True, "voice": name}))

        if path == "/profile/image":
            prof = (body.get("profile") or "luna")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                return self._send(400, json.dumps({"error": "bad profile"}))
            if body.get("target") in ("avatar", "avatar_clear"):   # owner's own face for agent mode
                f = os.path.join(PROFILES, prof + ".json")
                if not os.path.isfile(f):
                    return self._send(404, json.dumps({"error": "no such profile"}))
                with open(f) as fh:
                    pdat = json.load(fh)
                old = pdat.get("avatar_agent")
                img = None
                if body["target"] == "avatar":
                    data = (body.get("data") or "").split(",", 1)[-1]
                    try:
                        raw_b = _b64.b64decode(data)
                    except Exception:
                        return self._send(400, json.dumps({"error": "bad base64"}))
                    if not raw_b or len(raw_b) > 8_000_000:
                        return self._send(400, json.dumps({"error": "empty or too big"}))
                    os.makedirs(UPLOADS, exist_ok=True)
                    fn = os.path.join(UPLOADS, "%s_agent_%d.jpg" % (prof, int(time.time() * 1000) % 10_000_000))
                    with open(fn, "wb") as fh2:
                        fh2.write(raw_b)
                    pdat["avatar_agent"] = rel_web(fn)     # new art in hand...
                    img = pdat["avatar_agent"]
                else:
                    pdat.pop("avatar_agent", None)
                if old and old != img:                     # ...only now does the old one get to leave
                    try:
                        os.remove(os.path.join(ROOT, "web", old.lstrip("/")))
                    except Exception:
                        pass
                tmp = f + ".tmp"
                with open(tmp, "w") as fh2:
                    json.dump(pdat, fh2, ensure_ascii=False, indent=2)
                os.replace(tmp, f)
                return self._send(200, json.dumps({"ok": True, "avatar": img}))
            data = (body.get("data") or "").split(",", 1)[-1]      # accept raw b64 or data URL
            try:
                raw_b = _b64.b64decode(data)
            except Exception:
                return self._send(400, json.dumps({"error": "bad base64"}))
            if not raw_b or len(raw_b) > 8_000_000:
                return self._send(400, json.dumps({"error": "empty or too big"}))
            os.makedirs(UPLOADS, exist_ok=True)
            fn = os.path.join(UPLOADS, "%s_%d.jpg" % (prof, int(time.time() * 1000) % 10_000_000))
            with open(fn, "wb") as fh:
                fh.write(raw_b)
            d = make_depth(fn)
            wardrobe_add(prof, rel_web(fn), rel_web(d) if d else None)
            return self._send(200, json.dumps({"ok": True, "img": rel_web(fn),
                                               "depth": rel_web(d) if d else None,
                                               "note": None if d else "depth failed: portrait stays static"}))
        if path == "/push/subscribe":
            ep = str(body.get("endpoint") or "")[:600]
            if not ep.startswith("https://"):
                return self._send(400, json.dumps({"error": "bad endpoint"}))
            with _PUSH_LOCK:
                subs = _push_load()
                subs[ep] = {"endpoint": ep, "p256dh": str(body.get("p256dh") or "")[:200],
                            "auth": str(body.get("auth") or "")[:100],
                            "profile": str(body.get("profile") or "")[:24]}
                _push_save(subs)
            print("PUSH-SUB", ep[:70], flush=True)
            return self._send(200, json.dumps({"ok": True}))
        if path == "/push/unsubscribe":
            with _PUSH_LOCK:
                subs = _push_load()
                subs.pop(str(body.get("endpoint") or "")[:600], None)
                _push_save(subs)
            return self._send(200, json.dumps({"ok": True}))

        if path == "/mode":                 # global dual-mode switch (spec 0): api <-> one agent binding
            mode = body.get("mode")
            if mode not in ("api", "agent"):
                return self._send(400, json.dumps({"error": "bad mode"}))
            cfg["mode"] = mode
            if mode == "agent":
                b = dict((cfg.get("brains") or {}).get("agent") or {})
                new_sh = body.get("shell") or b.get("type") or "openai"
                if new_sh != b.get("type"):        # changing who she connects to sweeps the old shell's furniture
                    for k in ("base_url", "model", "session_field", "cmd", "url", "payload", "reply"):
                        b.pop(k, None)
                b["type"] = new_sh
                for k in ("base_url", "model", "session_field", "cmd", "url", "payload", "reply", "timeout"):
                    if k in body:                  # "" sent = owner cleared the field (UI only sends its own shell's fields)
                        b[k] = body[k]
                k = body.get("key")
                if k == "-":
                    b.pop("key", None)
                elif k and "****" not in str(k):
                    b["key"] = k
                cfg.setdefault("brains", {})["agent"] = b
            save_config(cfg)
            GREET.clear()                   # new brain -> fresh greetings, not leftovers
            return self._send(200, json.dumps({"ok": True, "mode": mode}))

        if path == "/log/clear":               # owner cleared the glass: wipe rings + fence off old events
            prof = body.get("profile") or ""
            if prof not in BUILTIN:
                return self._send(400, json.dumps({"error": "bad profile"}))
            cfg.setdefault("log_cut", {})[prof] = time.time()
            save_config(cfg)                    # fence survives restart; agent session rotates too
            HISTORY.pop(prof, None)
            HIST_T.pop(prof, None)
            return self._send(200, json.dumps({"ok": True}))

        if path == "/debug":
            print("BEACON", str(body.get("msg"))[:200], "|", str(body.get("ver"))[:10],
                  "|", str(body.get("ua"))[:50], flush=True)
            DEBEACONS.append({"t": int(time.time()), "msg": str(body.get("msg"))[:200],
                              "ver": str(body.get("ver"))[:10]})
            return self._send(200, json.dumps({"ok": True}))

        if path == "/profile/wear":
            prof = (body.get("profile") or "luna")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                return self._send(400, json.dumps({"error": "bad profile"}))
            img, dep = str(body.get("img") or ""), str(body.get("depth") or "")
            root_web = os.path.realpath(os.path.join(ROOT, "web"))
            okp = lambda rel: rel.startswith("avatars/") and os.path.isfile(
                os.path.join(root_web, rel)) and ".." not in rel
            if not okp(img) or (dep and not okp(dep)):
                return self._send(400, json.dumps({"error": "unknown look"}))
            f = os.path.join(PROFILES, prof + ".json")
            try:
                with open(f) as fh:
                    pr = json.load(fh)
            except Exception:
                return self._send(404, json.dumps({"error": "no profile"}))
            pr["avatar"], pr["depth"] = img, dep or None
            ev_wear = {"img": img, "depth": dep}
            th = _thumb(img)
            if th:
                ev_wear["thumb"] = th
            profile_save_json(prof, pr)
            push_event("idle", "", 0, {"wear": ev_wear})
            return self._send(200, json.dumps({"ok": True}))

        if path == "/profile/variants":
            global VARIANT_JOB
            prof = (body.get("profile") or "luna")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", prof):
                return self._send(400, json.dumps({"error": "bad profile"}))
            try:
                n = max(1, min(99, int(body.get("n", 8))))
            except Exception:
                n = 8
            imgcfg = cfg.get("image") or {}
            if not imgcfg.get("base_url"):
                return self._send(400, json.dumps({"error": "尚未設定畫畫插件（設定→畫畫 image）"}))
            with VARIANT_LOCK:
                if VARIANT_JOB["state"] == "running":
                    return self._send(409, json.dumps(VARIANT_JOB))
                VARIANT_JOB = {"state": "running", "done": 0, "total": n, "msg": ""}
            __import__("threading").Thread(
                target=variant_worker,
                args=(prof, n, imgcfg, cfg.get("keys", {}).get("image", ""))).start()
            return self._send(200, json.dumps(VARIANT_JOB))

        if path == "/stt":
            try:
                return self._send(200, json.dumps({"text": transcribe(cfg, raw)}))
            except Exception as e:
                return self._send(502, json.dumps({"error": err_clean(e)}))

        if path == "/snapshot":
            SNAPSHOT["b64"] = (body.get("b64") or "")[:800000]
            SNAPSHOT["t"] = time.time()
            return self._send(200, json.dumps({"ok": True}))

        if path == "/config":
            cur = load_config()
            for organ in ("llm", "tts", "stt", "vlm", "image"):
                for k, v in (body.get(organ) or {}).items():
                    if k in DEFAULTS[organ]:
                        if k == "base_url" and v == "" and organ in ("stt", "tts"):
                            cur[organ][k] = ""              # blank ears/mouth = built-in mini (owner 1/1)
                        elif k == "base_url" and v == "":
                            continue          # "" from UI = field not shown; never brick an organ with empties
                        cur[organ][k] = v
            for k, v in (body.get("keys") or {}).items():
                if v == "-":
                    cur["keys"][k] = ""              # "-" from the UI means: delete this key
                elif v and "****" not in str(v):
                    cur["keys"][k] = v
            for sect, allowed in (("weather", ("lat", "lon", "city")), ("calendar", ("ics_url",))):
                for k, v in (body.get(sect) or {}).items():
                    if k in allowed:                  # junk keys from stale tabs can't bloat config
                        cur[sect][k] = v
            lv = body.get("lang")
            if lv in LANG_TTS:
                cur["lang"] = lv           # product language: UI+voice+STT follow (spec: three-way supported set)
            if isinstance(body.get("greet_warmer"), bool):
                cur["greet_warmer"] = body["greet_warmer"]   # UI sends a real boolean, junk can't ride in
            WX_CACHE["data"] = None        # new coords/feed -> fresh data, not stale cache
            CAL_CACHE["data"] = None
            save_config(cur)
            return self._send(200, json.dumps({"ok": True}))

        if path == "/speedtest":
            name = body.get("organ", "llm")
            t0 = time.time()
            try:
                if name == "llm":
                    k = cfg["keys"].get("llm", "")
                    http_json(cfg["llm"]["base_url"].rstrip("/") + "/chat/completions",
                              {"model": cfg["llm"]["model"] or "default",
                               "messages": [{"role": "user", "content": "ping"}], "max_tokens": 5}, 30,
                              headers={"Authorization": _auth(k)} if k else None)
                else:
                    pb = probes(cfg)
                    if name not in pb:
                        return self._send(404, json.dumps({"error": "unknown organ"}))
                    urllib.request.urlopen(pb[name], timeout=10)
            except Exception as e:
                return self._send(200, json.dumps({"organ": name, "ok": False,
                                                   "ms": round((time.time() - t0) * 1000), "error": err_clean(e)}))
            return self._send(200, json.dumps({"organ": name, "ok": True, "ms": round((time.time() - t0) * 1000)}))

        return self._send(404, json.dumps({"error": "not found"}))

    def _mcp(self, body, cfg):
        """MCP over streamable HTTP: initialize / tools/list / tools/call."""
        method = body.get("method", "")
        rid = body.get("id")

        def done(res):
            return self._send(200, json.dumps({"jsonrpc": "2.0", "id": rid, "result": res}))

        def fail(code, msg):
            return self._send(200, json.dumps({"jsonrpc": "2.0", "id": rid,
                                               "error": {"code": code, "message": msg}}))

        text = lambda t: {"content": [{"type": "text", "text": t}]}
        if method == "initialize":
            return done({"protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                         "serverInfo": {"name": "koai", "version": "0.1.0"}})
        if method.startswith("notifications/"):
            return done({})
        if method == "tools/list":
            return done({"tools": [
                {"name": "speak", "description": "Say a line out loud (subtitle + voice on every connected face).",
                 "inputSchema": {"type": "object", "properties": {
                     "text": {"type": "string"},
                     "emotion": {"type": "string", "enum": ["talking", "affection", "alarm"]}},
                     "required": ["text"]}},
                {"name": "set_face", "description": "Change the companion's facial state.",
                 "inputSchema": {"type": "object", "properties": {
                     "state": {"type": "string", "enum": ["idle", "thinking", "talking", "affection", "asleep", "alarm"]},
                     "hold_ms": {"type": "integer"}}, "required": ["state"]}},
                {"name": "read_room", "description": "Ask her eyes (VLM) what she last saw on the desk.",
                 "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}}},
            ]})
        if method == "tools/call":
            p = body.get("params", {})
            args = p.get("arguments", {})
            if p.get("name") == "speak":
                ev = push_event(args.get("emotion", "talking"), args.get("text", ""))
                audio = synth(cfg, args.get("text", ""))
                if audio:
                    with _lock:
                        EVENTS[-1]["audio"] = audio
                return done(text("said (event %d)" % ev))
            if p.get("name") == "set_face":
                ev = push_event(args.get("state", "idle"), "", args.get("hold_ms"))
                return done(text("face set (event %d)" % ev))
            if p.get("name") == "read_room":
                out, err = describe(cfg, args.get("question") or "用一句中文描述你看到的画面和主人现在的状态。")
                return done(text(out if out else "eyes unavailable: " + (err or "")))
            return fail(-32601, "unknown tool")
        return fail(-32601, "unknown method")


def greet_warmer():
    """Cook the hourly roll-call lines+audio in the background so page opens are instant.
    Cold greeting costs ~11s/face (LLM+CPU TTS) — the owner should never wait for that."""
    while True:
        try:
            cfg = load_config()
            if not cfg.get("greet_warmer", True):     # owner switch (settings → greeting pre-bake)
                time.sleep(120)
                continue
            if cfg.get("mode") == "agent":
                faces = []   # owner ruling 12-30: agent-mode greetings fire on a page open ONLY —
                             # every background cook = one real message in his agent session
                             # (phantom "主人打開了頁面"). api mode keeps pre-baking: her own
                             # basalt cook is invisible theatre, nobody's chat gets spam.
            else:
                # api mode: warm ONLY faces the owner really opened within the window (owner
                # ruling 12-30, plan A) — six blind cooks all day was token bonfire #2
                now = time.time()
                faces = [n for n in BUILTIN if now - LAST_OPEN.get(n, 0) < WARM_WINDOW]
            if faces:
                hkey = greet_key(cfg)          # same drifting key as greeting(): re-cook only when the day changed
                for n in faces:
                    hit = GREET.get(n)
                    if not (hit and hit[0] == hkey):
                        greeting(cfg, n)          # serial on purpose: shares the one-slot brain politely
        except Exception:
            pass
        time.sleep(120)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8500)
    ap.add_argument("--bind", default="127.0.0.1")
    args = ap.parse_args()
    os.makedirs(AUDIO_DIR, exist_ok=True)
    _thr.Thread(target=_push_worker, daemon=True).start()     # web-push courier
    _thr.Thread(target=greet_warmer, daemon=True).start()   # warm the throat before anyone asks
    srv = ThreadingHTTPServer((args.bind, args.port), Handler)
    srv.daemon_threads = True                # stragglers die with her, not forever
    srv.serve_forever()
