"""Persistent daily limits and confirmed Pages edition snapshots."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from common import CST


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"), encoding="utf8")
    tmp.replace(path)


def reserve_paid():
    """Reserve before sending. A failed push cannot authorize a charge."""
    cap = os.getenv("DEEPSEEK_DAILY_CALLS", "30").strip()
    if not re.fullmatch(r"[0-9]{1,4}", cap) or not int(cap):
        return False
    day = datetime.now(CST).date().isoformat()
    try:
        root = os.getenv("PULSE_BUDGET_REPO")
        if root:
            def git(*args):
                subprocess.run(["git", "-C", root, *args], check=True, timeout=25,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            git("pull", "--ff-only", "origin", "pulse-data")
            path = Path(root) / "paid-calls.json"
            state = json.loads(path.read_text()) if path.exists() else {}
            used = state.get(day, 0)
            if type(used) is not int or not 0 <= used < int(cap):
                return False
            state[day] = used + 1
            write_json(path, state)
            git("add", path.name)
            git("commit", "-m", "chore: reserve daily fallback call", "--", path.name)
            git("push", "origin", "HEAD:pulse-data")
        else:
            if os.getenv("GITHUB_ACTIONS"):
                return False
            path = Path(__file__).resolve().parents[1] / ".cache/paid.sqlite"
            path.parent.mkdir(exist_ok=True)
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE IF NOT EXISTS budget (day TEXT PRIMARY KEY, used INTEGER NOT NULL)")
                db.execute("INSERT OR IGNORE INTO budget VALUES (?, 0)", (day,))
                if not db.execute("UPDATE budget SET used=used+1 WHERE day=? AND used<?", (day, int(cap))).rowcount:
                    return False
        return datetime.now(CST).date().isoformat() == day
    except (OSError, ValueError, AttributeError, sqlite3.Error, subprocess.SubprocessError):
        print("Paid budget unavailable. Pausing fallback.")
        return False


def history(root):
    index = root / "editions/index.json"
    return json.loads(index.read_text()) if index.exists() else []


def compare_edition(root, rows):
    editions = [slot for slot in history(root) if slot != os.getenv("BRIEF_SLOT")]
    if not editions:
        return None
    prior = json.loads((root / "editions" / (editions[0] + ".json")).read_text())
    versions = {r["id"]: r.get("revision") for r in prior["stories"] if r["id"] in prior["picks"]}
    return {"slot": prior["slot"],
            "added": [r["id"] for r in rows if r["id"] not in versions],
            "updated": [r["id"] for r in rows if r["id"] in versions and r.get("revision") != versions[r["id"]]]}


def record_edition(root, feed):
    slot = feed.get("slot", "")
    if not re.fullmatch(r"\d{4}-\d\d-\d\d-(am|pm)", slot):
        raise ValueError("Invalid edition")
    folder = root / "editions"
    folder.mkdir(exist_ok=True)
    target = folder / (slot + ".json")
    if target.exists():
        return
    rows = {s["id"]: s for s in feed["stories"]}
    snapshot = {k: feed[k] for k in ("slot", "generated", "overview", "picks", "sources")}
    snapshot["changes"] = feed.get("changes")
    updates = [key for section in (feed.get("overview") or {}).get("sections",[]) for key in section.get("updates",[])]
    snapshot["stories"] = [rows[k] for k in dict.fromkeys(feed["picks"] + updates)]
    write_json(target, snapshot)
    write_json(folder / "index.json", sorted(set(history(root)) | {slot}, reverse=True))


if __name__ == "__main__":
    record_edition(Path("/tmp/pulse-data"), json.loads(Path("reports/live/pages/feed.json").read_text()))
