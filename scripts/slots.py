"""Decide Beijing-time issues from actual delivery and publication markers."""
import json
import os
from datetime import datetime
from pathlib import Path
from common import CST

WEB_CRON = "31 * * * *"
WEB_AGE_SECONDS = 55 * 60
PUSH_CRONS = {"23 23 * * *": 443, "17 0 * * *": 497, "37 2 * * *": 637,
              "53 11 * * *": 1193, "47 12 * * *": 1247, "27 14 * * *": 1347}


def slot(now, schedule=""):
    now = now.astimezone(CST)
    m = now.hour * 60 + now.minute
    expected = "am" if 440 <= m < 690 else "pm" if 1190 <= m < 1410 else ""
    if schedule:
        planned = PUSH_CRONS.get(schedule)
        if planned is None or m < planned or (planned < 690) != (expected == "am"):
            return ""
    return now.strftime("%Y-%m-%d-") + expected if expected else ""


def pending_push(now, state, schedule=""):
    issue = slot(now, schedule)
    receipt = state.get("receipt", {})
    if issue and receipt.get("slot") == issue:
        if receipt["status"] != "rejected" or now.timestamp() - receipt["time"] < 900:
            return ""
    if state.get("disabled"):
        return "" if issue == state.get("published") else issue
    if not issue or issue != state.get("last-feishu-slot"):
        return issue
    # Old pre-dawn pushes claimed the wrong issue. Unknown timestamps fail closed.
    stamp = state.get("last-feishu-push", "")
    if stamp.isdigit() and len(stamp) <= 11:
        sent = datetime.fromtimestamp(int(stamp), CST)
        if not slot(sent) and sent.hour < 7 and issue.endswith("-am"):
            return issue
    return ""


def pending_web(now, state):
    # Key recovery to the last successful build, even across midnight. A late
    # queued request will see a new marker and cannot rebuild the same edition.
    raw = str(state.get("last-pages-build", "")).strip()
    last = int(raw) if raw.isdigit() and len(raw) <= 11 else 0
    if now.timestamp() - last < WEB_AGE_SECONDS:
        return ""
    return f"since-web-{last}"


def decide(now, state, cron="", expected="", dedup=False, send=False):
    """Return (skip, issue label for the site, deliver, reason)."""
    enabled = not state.get("disabled")
    send = enabled and send
    if expected == "probe-web-check":
        return True, "", False, "Google Apps Script dispatch verified"
    if expected == "hourly":
        return not pending_web(now, state), "", False, "external hourly check"
    if expected:
        due = pending_web(now, state) if "-web-" in expected else pending_push(now, state)
        if due != expected:
            return True, "", False, "already handled or expired"
        web = "-web-" in due
        return False, "" if web else due, bool(send and not web), "catch-up"
    if cron == WEB_CRON:
        return not pending_web(now, state), "", False, "web-only"
    if cron or dedup:
        issue = pending_push(now, state, cron)
        return not issue, issue, bool(enabled and issue and (cron or send)), "scheduled delivery"
    return False, slot(now) if send else "", send, "manual"


def main():
    now = datetime.now(CST)
    root = Path(os.getenv("STATE_DIR", "/tmp/pulse-data"))
    state = {}
    for key in ("last-feishu-slot", "last-feishu-push", "last-pages-build"):
        path = root / (key + ".txt")
        state[key] = path.read_text().strip() if path.exists() else ""
    if (root/"delivery.json").exists():
        state["receipt"] = json.loads((root/"delivery.json").read_text())
    mode = os.getenv("PLAN_MODE")
    setting = os.getenv("FEISHU_ENABLED", "").strip().lower()
    missing = os.getenv("HAS_WEBHOOK") == "false"
    state["disabled"] = setting in ("false", "0", "off") or missing
    if missing and setting not in ("false", "0", "off"):
        print("::warning::No Feishu webhook. Website editions only.")
    current = slot(now)
    if current and (root / "editions" / (current + ".json")).exists():
        state["published"] = current
    if mode == "watch":
        # Prefer a missing brief over an optional website refresh.
        due = pending_push(now, state) or pending_web(now, state)
        result = {"due": due, "send": bool(not state["disabled"] and due and "-web-" not in due)}
    elif mode == "build":
        if os.getenv("DEDUP_PUSH") == "true" and not (os.getenv("EXPECTED") or os.getenv("CRON_EXPR")):
            raise SystemExit("Automatic requests require expected_issue or cron")
        skip, issue, send, reason = decide(
            now, state, os.getenv("CRON_EXPR", ""), os.getenv("EXPECTED", ""),
            os.getenv("DEDUP_PUSH") == "true", os.getenv("SEND") == "true")
        snapshot = bool(issue and (os.getenv("EXPECTED") or os.getenv("CRON_EXPR")))
        result = {"edition": snapshot, "skip_run": skip, "slot": issue, "deliver": send, "reason": reason}
    else:
        print(slot(now, os.getenv("CRON_EXPR", "")))
        return
    summary = now.isoformat(timespec="minutes") + " " + json.dumps(result)
    print(summary)
    with open(os.environ["GITHUB_OUTPUT"], "a") as fp:
        for k, v in result.items():
            print(f"{k}={str(v).lower() if isinstance(v, bool) else v}", file=fp)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fp:
        print(summary, file=fp)


if __name__ == "__main__":
    main()
