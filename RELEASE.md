# Ko〜AI 公测发版清单

公测前夕按序执行，全绿才开闸：

1. **公网 token 锁**（机制已内置，只差开闸）
   ```bash
   systemctl --user edit koai.service   # 加一行:
   # Environment=KOAI_TOKEN=<现场生成 openssl rand -hex 16>
   systemctl --user daemon-reload && systemctl --user restart koai
   curl -s http://127.0.0.1:8500/ | head -c 60     # 应见 "token required"
   ```
   首访 `?token=` 换 cookie；`/status.json` 豁免（巡检用）。
2. **私房声线不随包**：出厂六张脸各用 `profiles/*.json` 的 `tts_voice`；
   本机自订声纹（voice clone 等）只注册在自己的 OVMS，不进公开包。
   随包 profiles/ 六点名（`git ls-files profiles/`），无多余档案。
3. **装机体检**：`bash scripts/preflight.sh` 全绿（含 cli 壳 PATH 依赖验证）。
4. 版本三连：`package 头注释 / manifest 版本 / index ?ver` 对齐，打 tag。
5. 设定页过一遍 🛰 最近讯息（beacon ring）：无异常飞镖。
