#!/usr/bin/env bash
# organ_setup.sh — one-time provisioning of Ko〜AI's built-in mini organ:
#   ears: sherpa-onnx nightly CLI + TinyASR int8 language packs (Apache-2.0)
#   mouth: NeuTTS Mini (NeuTTS Open License 1.1 — shown before download)
# Layout: $KOAI_ORGAN_HOME (default ~/.local/share/koai-organ)
# Usage: organ_setup.sh [--langs zh,en] [--yes] [--with-tts|--without-tts]
set -euo pipefail
ORGAN_HOME="${KOAI_ORGAN_HOME:-$HOME/.local/share/koai-organ}"
SH_VER="nightly"   # TinyASR support is master-only; v2.0.4 rejects these models — pinned nightly on purpose
LANGS="zh"; YES=0; TTS="ask"
while [[ $# -gt 0 ]]; do case "$1" in
  --langs) LANGS="$2"; shift 2;; --yes) YES=1; shift;;
  --with-tts) TTS=1; shift;; --without-tts) TTS=0; shift;; *) shift;; esac; done
mkdir -p "$ORGAN_HOME/sherpa" "$ORGAN_HOME/models"

echo "== ears: sherpa-onnx ($SH_VER) =="
if [[ ! -x "$ORGAN_HOME/sherpa/bin/sherpa-onnx-offline" ]]; then
    curl -sL "https://github.com/k2-fsa/sherpa-onnx/releases/download/$SH_VER/sherpa-onnx-$SH_VER-linux-x64-shared.tar.bz2" \
      | tar xj -C "$ORGAN_HOME/sherpa" --strip-components=1
fi
declare -A PACK=( [zh]="tiny-asr-zipformer-zh-hans-int8" [zh-hant]="tiny-asr-zipformer-zh-hant-int8"
  [en]="tiny-asr-zipformer-en-int8" [fr]="tiny-asr-zipformer-fr-int8" [es]="tiny-asr-zipformer-es-int8"
  [de]="tiny-asr-zipformer-de-int8" [ja]="tiny-asr-zapformer-ja-int8" )
IFS=',' read -ra LS <<< "$LANGS"
for l in "${LS[@]}"; do
    p="${PACK[$l]:-}"
    [[ -z "$p" ]] && { echo "unknown lang: $l"; continue; }
    if [[ ! -f "$ORGAN_HOME/models/$l/tokens.txt" ]]; then
        echo "-- pack $l ($p)"; curl -sL "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-$p.tar.bz2" \
          | tar xj -C "$ORGAN_HOME/models" && mv "$ORGAN_HOME/models/sherpa-onnx-$p" "$ORGAN_HOME/models/$l"
    fi
done

if [[ "$TTS" == ask ]]; then
    if [[ $YES -eq 1 ]]; then TTS=1; else
        read -r -p "== mouth: NeuTTS Mini (~80MB). License: NeuTTS Open License 1.1 — free for research/nonprofit; commercial use requires <\$1M annual revenue (paid license above). Accept? [y/N] " a
        [[ "$a" == [yY]* ]] && TTS=1 || TTS=0
    fi
fi
if [[ "$TTS" == 1 && ! -x "$ORGAN_HOME/venv/bin/python" ]]; then
    python3 -m venv "$ORGAN_HOME/venv"
    "$ORGAN_HOME/venv/bin/pip" -q install neutts && echo "neutts installed in $ORGAN_HOME/venv"
    echo "  weights: keep/use organ-weights/neutts-mini-1 (sha256-verified, see NOTES.md)"
    echo "  or fetch from the gated HF repo once: accept model terms with your account, then hf auth login."
fi

UNIT_DIR="$HOME/.config/systemd/user"
PY="$ORGAN_HOME/venv/bin/python"; [[ -x "$PY" ]] || PY="$(command -v python3)"
mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/koai-organ.service" <<EOF
[Unit]
Description=Ko~AI built-in mini organ (TinyASR + NeuTTS)
[Service]
ExecStart=$PY $HOME/Documents/koai/scripts/koai_organ.py
Restart=on-failure
Environment=KOAI_ORGAN_HOME=$ORGAN_HOME
Environment=LD_LIBRARY_PATH=$ORGAN_HOME/sherpa/lib
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload && systemctl --user enable --now koai-organ.service
echo "organ up on 127.0.0.1:8510 — bridge uses it whenever the settings page leaves ears/mouth blank."
