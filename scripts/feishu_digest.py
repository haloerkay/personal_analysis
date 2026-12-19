"""Feishu group delivery. Run without --send to preview locally."""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://haloerkay.github.io/personal_analysis/"


def build_text(data):
    now = datetime.fromisoformat(data["generated"])
    issue = "早报" if now.hour < 12 else "晚报" if now.hour >= 18 else "精选"
    healthy = sum(s["status"] == "ok" for s in data["sources"])
    lines = [f"科技简报 · Pulse {issue}  |  {now:%m/%d %H:%M} 北京时间",
             f"公开来源 {healthy}/{len(data['sources'])} · 近七日精选 {len(data['stories'])} 篇"]
    lookup = {s["id"]: s for s in data["stories"]}
    names = {s["id"]: s["name"] for s in data["sources"]}
    for i, key in enumerate(data["picks"], 1):
        row = lookup[key]
        title = re.sub(r"https?://\S+|@all|<[^>]*>", "", row["title"], flags=re.I)
        lines.append(f"\n{i:02} · {names[row['source']]} / {row['time'][5:10]}\n{title[:110]}")
    lines.append("\n阅读全文与来源链接\n" + SITE)
    return "\n".join(lines)


def deliver(text):
    endpoint = os.getenv("FEISHU_WEBHOOK", "").strip()
    if not endpoint:
        print("Feishu not configured. Website remains available.")
        return
    if not re.fullmatch(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-zA-Z0-9-]+", endpoint):
        raise SystemExit("Invalid Feishu bot webhook. Check the repository secret.")
    payload = {"msg_type": "text", "content": {"text": text}}
    secret = os.getenv("FEISHU_SECRET", "").strip()
    if secret:
        stamp = str(int(time.time()))
        digest = hmac.new(f"{stamp}\n{secret}".encode(), b"", hashlib.sha256).digest()
        payload.update(timestamp=stamp, sign=base64.b64encode(digest).decode("ascii"))
    req = urllib.request.Request(endpoint, data=json.dumps(payload, ensure_ascii=False).encode(),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            result = json.load(response)
        code = result.get("code", result.get("StatusCode"))
    except Exception:
        raise SystemExit("Feishu delivery unconfirmed. Check the group before retrying.") from None
    if str(code) != "0":
        raise SystemExit("Feishu rejected delivery. Check robot keyword, signature and IP restrictions.")
    print("Feishu API accepted the digest.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    data = json.loads((ROOT / "reports/live/pages/feed.json").read_text(encoding="utf-8"))
    message = build_text(data)
    if args.send:
        deliver(message)
    else:
        print(message)
