#!/usr/bin/env python3
"""koai_mcp_stdio — tiny bridge: MCP stdio client  <->  Ko〜AI /mcp (HTTP).

For agents that speak MCP but only via stdio. Point them at:
    command: python3, args: ["/path/to/scripts/koai_mcp_stdio.py"]
Optional: KOAI_BRIDGE=http://host:8500 (default http://127.0.0.1:8500)
"""
import json
import os
import sys
import urllib.request

BRIDGE = os.environ.get("KOAI_BRIDGE", "http://127.0.0.1:8500").rstrip("/")

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        req = urllib.request.Request(BRIDGE + "/mcp", data=line.encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            out = r.read().decode()
    except Exception as e:
        try:
            rid = json.loads(line).get("id")
        except Exception:
            rid = None
        out = json.dumps({"jsonrpc": "2.0", "id": rid,
                          "error": {"code": -32000, "message": "koai bridge unreachable: %s" % e}})
    sys.stdout.write(out + "\n")
    sys.stdout.flush()
