"""Claim one scheduled send durably before contacting Feishu."""
import json
import os
from pathlib import Path
import subprocess
import time
from datetime import datetime
from common import CST
from slots import slot
from feishu_digest import build_card_payload, deliver, Rejected
from publication import write_json

ROOT = Path(__file__).resolve().parents[1]


def sync(message, *paths):
    subprocess.run(["bash", str(ROOT / "scripts/sync_state.sh"), message, *paths], check=True)


def send(root, feed, now, deliver_fn=deliver, persist=sync):
    issue = feed["slot"]
    if not issue or slot(now()) != issue:
        print("Outside delivery window")
        return
    receipt = root / "delivery.json"
    prior = json.loads(receipt.read_text()) if receipt.exists() else {}
    if prior.get("slot") == issue and prior.get("status") != "rejected":
        print("Delivery already claimed. Verify group before retry.")
        return
    if not os.getenv("FEISHU_WEBHOOK", "").strip():
        raise SystemExit("Missing webhook")
    payload = build_card_payload(feed)

    def mark(status, *paths):
        write_json(receipt, {"slot": issue, "status": status, "time": int(time.time()),
                             "run": os.getenv("GITHUB_RUN_ID", "")})
        persist(f"chore: Feishu {issue} {status}", receipt.name, *paths)

    mark("sending")
    if slot(now()) != issue:
        mark("rejected")
        return
    try:
        deliver_fn(payload)
    except Rejected:
        mark("rejected")
        raise
    except (Exception, SystemExit):
        mark("unknown")
        raise
    (root / "last-feishu-slot.txt").write_text(issue+"\n")
    (root / "last-feishu-push.txt").write_text(str(int(time.time()))+"\n")
    mark("confirmed", "last-feishu-slot.txt", "last-feishu-push.txt")


if __name__ == "__main__":
    send(Path("/tmp/pulse-data"), json.loads((ROOT/"reports/live/pages/feed.json").read_text()), lambda: datetime.now(CST))
