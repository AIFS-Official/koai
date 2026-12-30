#!/usr/bin/env bash
# koai preflight — 装机/上岗前一体检查。用法: bash scripts/preflight.sh
set -u
PASS=0; FAIL=0
ok()   { echo "  ✓ $1"; PASS=$((PASS+1)); }
bad()  { echo "  ✗ $1"; FAIL=$((FAIL+1)); }
PORT="${KOAI_PORT:-8500}"

echo "· Python"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)' && ok "python3 ≥ 3.9" || bad "python3 太旧（要 ≥3.9）"

echo "· 档案"
[ -f config.json ] && ok "config.json 在" || bad "缺 config.json（cp config.brains.example.json 起步）"
python3 -c 'import json;json.load(open("config.json"))' 2>/dev/null && ok "config.json 可解析" || bad "config.json 解析失败"
N=$(ls profiles/*.json 2>/dev/null | wc -l); [ "$N" -ge 1 ] && ok "profiles: $N 张脸" || bad "profiles/ 空空"

echo "· 器官端点"
BASE=$(python3 -c 'import json;print(json.load(open("config.json")).get("llm",{}).get("base_url",""))' 2>/dev/null)
for U in "$BASE"; do
  [ -n "$U" ] && curl -sf -m 3 "$U/models" >/dev/null && ok "大脑可达: $U" || bad "大脑不可达: ${U:-（未设）}"
done
for O in stt tts vlm; do
  U=$(python3 -c "import json;print(json.load(open('config.json')).get('$O',{}).get('base_url',''))" 2>/dev/null)
  [ -n "$U" ] && curl -sf -m 3 "${U%/v1}/v2/models" >/dev/null 2>&1 && ok "$O 可达: $U" || echo "  · $O 端点 ${U:-（未设）}（OVMS 系请按 v2 路由人工确认）"
done

echo "· Agent 模式的 CLI 壳（PATH 依赖）"
MODE=$(python3 -c 'import json;print(json.load(open("config.json")).get("mode","api"))' 2>/dev/null)
if [ "$MODE" = "agent" ]; then
  CMD=$(python3 -c 'import json;print(((json.load(open("config.json")).get("brains") or {}).get("agent") or {}).get("cmd",""))' 2>/dev/null)
  BIN=$(echo "$CMD" | awk '{print $1}')
  [ -n "$BIN" ] && command -v "$BIN" >/dev/null && ok "cli 壳 $BIN 在 PATH" || bad "cli 壳 $BIN 不在 PATH（systemd 环境会找不到）"
else
  echo "  · 当前 api 模式，跳过"
fi

echo "· 桥本体"
curl -sf -m 3 "http://127.0.0.1:$PORT/status.json" >/dev/null && ok "bridge :$PORT 有心跳" || bad "bridge :$PORT 没跑（systemctl --user start koai）"

echo "—— 通过 $PASS / 失败 $FAIL"
[ "$FAIL" -eq 0 ]
