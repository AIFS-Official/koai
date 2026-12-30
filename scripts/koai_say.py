#!/usr/bin/env python3
"""koai_say — one-shot event pusher for agents, cron jobs and scripts.

Any brain that can run one command (or one curl) can give Ko〜AI a line:
    python3 scripts/koai_say.py "欢迎回家，主人" --state affection
    python3 scripts/koai_say.py "报告写好了" --url http://nas:8500
"""
import argparse
import json
import sys
import urllib.request


def main():
    ap = argparse.ArgumentParser(description="Push a state/speech event to a Ko〜AI bridge.")
    ap.add_argument("text", nargs="?", default="", help="what she should say ('' = state-only)")
    ap.add_argument("--state", default="talking",
                    help="idle|thinking|talking|affection|asleep|alarm (default talking)")
    ap.add_argument("--hold", type=int, default=0, help="ms to hold a state-only event")
    ap.add_argument("--url", default="http://127.0.0.1:8500", help="bridge base URL")
    args = ap.parse_args()

    body = {"state": args.state, "text": args.text}
    if args.hold:
        body["hold"] = args.hold
    req = urllib.request.Request(args.url.rstrip("/") + "/event",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            print(r.read().decode())
    except Exception as e:
        print(f"koai_say: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
