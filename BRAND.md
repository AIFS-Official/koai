# Ko〜AI — Brand & Product Spec (canonical)

## Name
- **Ko〜AI** — display form uses U+301C wave dash (`〜`, not ASCII `~`).
- Engineering identifiers NEVER carry the tilde: repo/handle/CLI/paths = `koai`.
- Pronounced *ko-ai*. Pun layers (all intentional): 可愛 kě'ài (cute) · 口愛 letter-play · 小愛 (JP ko = 小, "little love").
- By AI Fantasy Studio. Rejected names & reasons: AITOMO (same-niche Japanese waifu-chat app), QAI (Apple-acquired airspace), AIQ (multi-tenant crowding), KOAI bare (Korea SEO blackhole — it's a city).
- No "Desk" in the brand: mobile-first, home-self-hosted. Distribution = PWA/sideload from your own server — no app-store shelf; revisit naming only if native iOS ever ships.

## Territory
| Layer | Value |
|---|---|
| GitHub | `AIFS-Official` (display: AI Fantasy Studio) → repo `AIFS-Official/koai` |
| Home | GitHub Pages `aifs-official.github.io` ($0) + this README as product page |
| Domain | buy later, only if justified — candidate `aifs.fun` (~$13); `aifs.studio` ($37) rejected as too pricey |

## Product pillars (owner rulings)
1. **Lives on your computer.** `python bridge.py` + browser. No VPS, no domain, no account, no subscription.
2. **Local-first.** Bridge auto-scans LAN for Ollama/LM Studio/OVMS/vLLM etc. and offers one-click adoption; per-plug speed-test buttons show measured ms; endpoints classified 屋內/屋外 (LAN/tailnet vs cloud) with a data-egress manifest in settings. Architecture tax <1% — she is as fast as your hardware.
3. **Agent interop = MCP ONLY.** Ko〜AI ships one MCP server exposing `speak(text, emotion)`, `set_face(state)`, `read_room()`, `listen(timeout)`. Mainstream agents are MCP clients — one config line each. No per-agent adapters; no CLI bridges; no webhook vendor lock. (Internal event relay `{state, speak}` stays as the bus everything writes to.)
4. **Security = Hermes-grade, nothing more.** Plaintext keys file separated from config, chmod 600 + startup self-check, `${VAR}` indirection, secrets never echoed to the browser (masked only), writes gated by PIN+rate-limit ONLY when binding non-loopback. No accounts, ever — the network layer is the lock (loopback default / tailnet / public = token).
5. **Pluggable organs.** Brain/ears/mouth/eyes = four OpenAI-compatible endpoint plugs (`/v1/chat/completions`, `/v1/audio/transcriptions`, `/v1/audio/speech`, vision chat). The soul (profile JSON: persona prompt, voice id, palette, greetings) is injected bridge-side — brain determines IQ, profile determines WHO.

## UI spec
- Pure black `#000` (OLED), card layers `#0a0a0c`/`#141418`; profile soul-color only as glow accent; contrast ≥ AA; honor prefers-reduced-motion.
- Responsive panes (CSS Grid, zero framework): phone landscape 2 cols [face|chat, drawer for the rest] · tablet ≥768px 3 cols [+vitals] · desktop ≥1200px 4 cols [+soul/settings] · ratio ≈1:1.6:1:1 · portrait fallback face-top/chat-bottom · 100dvh + safe-area insets.
- Gestures: tap = talk (VAD auto-end) · double-tap = eyes (self-drawn eyelids, no native camera UI) · long-press = pet ♡ · swipe-up = event drawer · swipe L/R = swap soul.

## Milestones
M0 face+bridge+profiles ✔ · M1 event-driven expressions ✔ · M1.5 settings (plugs, speed-test, egress badges) ✔ · M2 mouth (server TTS w/ subs; amplitude lip-sync pending) ✔ · M3 ears (tap-to-talk STT loop) ✔ · MCP server (speak/set_face/read_room; HTTP + stdio shim) ✔ · M4 eyes art & avatar layers · public release.

## Copy discipline (trademark-distance insurance)
Always "self-hosted companion"; never anime/waifu positioning words; first-post timestamp = prior-use evidence (GitHub commit / release date).
