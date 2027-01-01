# Ko〜AI

**She lives on your computer.** An open-source desk companion: a face that wakes when you do, listens when you tap, speaks when she has news — and keeps every byte of it inside your house.

No account. No subscription. No cloud dependency you didn't choose.

```bash
git clone https://github.com/AIFS-Official/koai
python3 bridge/bridge.py
# open http://localhost:8500 on any device in your home → add to home screen → she's awake
```

## What she is

| | |
|---|---|
| **A face** | Zero-dependency PWA — installs on phones, tablets, desktops. Pure-black OLED design, one soul-glow accent color. Tap = talk, double-tap = see, long-press = pet. |
| **A body, not a brain** | Four OpenAI-compatible plugs: brain (`/v1/chat/completions`), ears (`/v1/audio/transcriptions`), mouth (`/v1/audio/speech`), eyes (vision chat). Ollama, LM Studio, OVMS, vLLM, OpenRouter — she knows plugs, not vendors. |
| **A soul file** | `profiles/*.json` carries persona, voice, palette, greetings — injected bridge-side into every call. Swap the JSON, swap who she is. Brains set her IQ; profiles set who she is. |
| **An MCP server** | `speak()`, `set_face()`, `read_room()`, `listen()` — Claude Code, Codex, Gemini CLI, Hermes, any MCP client can give her lines and expressions with one config line. Every agent gets a face for free. |

## Local-first, provably

The bridge auto-scans your LAN for inference servers and offers one-click adoption. Every plug shows a measured latency badge, and a **data-egress manifest** tells you exactly which sentences leave the house and where they go. Want 100% local? Point all four plugs at machines you own — the architecture tax is under 1%; she runs at your hardware's physics limit.

## Security, sized honestly

No login (the network is the lock: loopback by default, tailnet or a single token for reach). API keys live in a separate file at `chmod 600`, never echoed to the browser, never required to be encrypted at rest on a machine you own. Settings writes get a PIN + rate limit only when you bind beyond localhost.

## Layout that fits every room

Phone in landscape: face + conversation, everything else in a swipe-up drawer. Tablet: + vitals column. Desktop: + soul & settings. Pure CSS grid, no frameworks, no build step — Python 3.9+ and a browser is the entire runtime.

## 🔔 Notifications (web push, v0.6.2)
Her words survive your locked screen. iOS ≥16.4 home-screen install, Android, desktop — one tap to grant, no app store, no cloud vendor. The bridge signs its own VAPID keys with openssl (still zero pip dependencies); an empty ping wakes the service worker and it fetches the words from the bridge before showing them, so replies never leak to third parties mid-screen-lock.

1. Open her URL in the browser → Add to Home Screen (iOS)
2. Open her from the icon, tap anywhere → tap **Allow** on the prompt
3. From now on replies and alarms land as system notifications even when locked — tap one to jump back to her

## Her voice and ears — built in from the first minute
Leave the ears/mouth fields in Settings blank and she still hears you and speaks: the bridge falls back to a **built-in mini organ** (a small sidecar on `127.0.0.1:8510`, same OpenAI-shaped endpoints — bring your own OVMS/Ollama/anything and it simply wins).

```bash
scripts/organ_setup.sh --langs zh,en   # ~66 MB per language, all Apache-2.0
systemctl --user start koai-organ      # installed by the script
```

- **Ears**: TinyASR int8 packs (75 languages, Apache-2.0) on a pinned sherpa-onnx nightly. Traditional Chinese: install `zh-hant` and set `KOAI_ORGAN_ZH=zh-hant`.
- **Mouth**: your device browser voice works with nothing installed. Want better? NeuTTS Mini (9 languages, seconds-long voice cloning, ~80 MB) runs on CPU too. Its weights live in a **gated Hugging Face repo** (accept the terms with your own account + `hf auth login`); once the files sit in `organ-weights/neutts-mini-1/` — checksum-verified against upstream, see NOTES there — no HF account is needed to run. License: NeuTTS Open License 1.1 (free below $1M annual revenue / research / nonprofit).
- The settings page, vitals and the 503 messages tell you which organ is live. We never fake a green light.

## Status

v0.1 — all five organs live: face state machine, event bridge, profile soul packs, text & voice chat (LLM + server TTS + tap-to-talk STT), self-drawn camera eyes, settings dashboard with latency badges & egress tags, and an **MCP server** (`/mcp` over HTTP, stdio shim in `scripts/`) exposing `speak` / `set_face` / `read_room`. See [BRAND.md](BRAND.md) for the full spec & roadmap (M4 avatar art next).

---

A [AI Fantasy Studio](https://github.com/AIFS-Official) project · MIT · name pronounced *ko-ai* — it's also 可愛, 口愛, and 小愛 if you read it three ways.
