# Ko〜AI

**She lives on your computer.** Ko〜AI is an open-source desk companion: a face that wakes when you do, listens when you tap, speaks when she has news, and keeps her conversations inside your house.

No account. No subscription. No cloud dependency you didn't choose.

```bash
git clone https://github.com/AIFS-Official/koai
cd koai
python3 bridge/bridge.py
# open http://localhost:8500 on any device on your network, then add it to your home screen
```

Python 3.9+ and a browser are the whole runtime.

## What she is

| | |
|---|---|
| **A face** | A zero-dependency PWA that installs on phones, tablets, and desktops. Pure-black (`#000`) OLED design with one soul-colored glow accent. Tap to talk, double-tap to open her eyes, long-press to pet her. Honors reduced-motion preferences. |
| **A body, not a brain** | Four OpenAI-compatible plugs: brain (`/v1/chat/completions`), ears (`/v1/audio/transcriptions`), mouth (`/v1/audio/speech`), and eyes (vision chat). Ollama, LM Studio, OVMS, vLLM, and OpenRouter all work. She knows plugs, not vendors. |
| **A soul file** | `profiles/*.json` holds persona, voice, palette, and greetings. The bridge injects them into every call. Swap the JSON and you swap who she is. The brain sets how capable she is; the profile sets who she is. |
| **An agent mode** | Point her at an outside agent (Hermes, OpenClaw, and other CLI agents) and that agent wears her body: it answers through her chat, and she can show the agent's name and face on the stage. |
| **An MCP server** | Exposes `speak`, `set_face`, and `read_room` over HTTP at `/mcp`, with a stdio shim in `scripts/`. Any MCP client, including Claude Code, Codex, Gemini CLI, and Hermes, can give her lines and expressions with one config line. |

## Features

- **Six interface languages:** 繁體中文 (zh-TW), 简体中文 (zh-CN), English, 日本語, Français, and Español. Switching language repaints the stage and settings live.
- **Custom voice:** upload a short clip and she learns it. The bridge converts the clip, registers a voice, and points her profile at it. A built-in default voice is one click away if you want to go back.
- **Custom faces:** upload your own portrait. The bridge stores it per profile and crops it to a square in the browser.
- **Agent mode:** let an outside agent run the conversation. Faces, greetings, and names can come from the agent's own brain.
- **Web push notifications:** her words can reach your locked screen. See [Notifications](#notifications).
- **Settings dashboard:** every organ shows a measured latency badge. A data-egress manifest lists which sentences leave the house and where they go. Unconfigured organs show as absent, not as false green.
- **LAN discovery:** the bridge scans your network for inference servers and offers one-click adoption.

## Local-first, provably

Every plug shows a measured latency badge, and the data-egress manifest in settings tells you exactly which sentences leave the house and where they go. Want 100% local? Point all four plugs at machines you own. The architecture overhead is under 1%, so she runs at your hardware's limit.

Endpoints are classified as indoor (LAN or tailnet) or outdoor (cloud), so you can see the difference at a glance.

## Security, sized honestly

Ko〜AI has no login. The network is the lock: it binds to loopback by default, and you can reach it over a tailnet or with a single token.

- API keys live in a separate file with `chmod 600`. They are masked in the browser and never sent back in full.
- Settings writes require a PIN and rate limiting only when you bind beyond localhost.
- Keys are not encrypted at rest. This is a deliberate choice for a machine you own. If your threat model is different, add your own protection.

## Layout that fits every room

- **Phone, landscape:** face and conversation side by side, with everything else in a swipe-up drawer.
- **Tablet:** adds a vitals column.
- **Desktop:** adds soul and settings.
- **Portrait:** face on top, chat below.

Pure CSS Grid, no framework, no build step.

## Notifications

Web push lets her words reach you when the screen is locked. Requirements: iOS 16.4 or later (home-screen install), Android, or desktop. No app store and no cloud push vendor.

The bridge generates its own VAPID keys with `openssl` (ES256), so there are no pip dependencies. Pushes carry no content. The service worker wakes on an empty ping and fetches the words from the bridge before it shows them, so replies never pass through a third party while your screen is locked.

1. Open her URL in the browser and choose **Add to Home Screen** (iOS).
2. Open her from the home-screen icon, tap anywhere, and tap **Allow** on the prompt.
3. From then on, replies and alarms appear as system notifications, even when the device is locked. Tap one to jump back to her.

## Status

**v0.6.2.** Current release includes:

- Face state machine, event bridge, and profile soul packs
- Text and voice chat (LLM, server-side TTS, tap-to-talk STT)
- Six-language interface with key-parity checks across all languages
- Custom voice upload and custom face upload, with per-profile reset
- Agent mode, including agent-supplied names and faces
- Pure-black OLED design and responsive four-pane layout
- Web push with self-managed VAPID keys
- Settings dashboard with latency badges, egress manifest, and an honest status checkup
- MCP server at `/mcp` with `speak`, `set_face`, and `read_room`
- Self-hosted calendar test feed and ICS calendar subscriptions

See [BRAND.md](BRAND.md) for the full product spec and roadmap.

---

A [AI Fantasy Studio](https://github.com/AIFS-Official) project · MIT License · Name pronounced *ko-ai*. It's also 可愛, 口愛, and 小愛, if you read it three ways.