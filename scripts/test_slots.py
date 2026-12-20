"""Exercise production schedule strings, including hourly web-only cron."""
from datetime import datetime
from pathlib import Path
import re
from slots import CST, PUSH_CRONS, WEB_CRON, decide, pending_push, pending_web, slot

def at(hour, minute):
    return datetime(2026, 12, 20, hour, minute, tzinfo=CST)

workflow = (Path(__file__).resolve().parents[1]/".github/workflows/public-brief.yml").read_text()
exprs = re.findall(r"- cron: '([^']+)'", workflow)
assert set(exprs) == set(PUSH_CRONS) | {WEB_CRON}
web = []
am, pm = "2026-12-20-am", "2026-12-20-pm"
for expr in exprs:
    minute, hours = expr.split()[:2]
    for hour in (range(24) if hours=="*" else hours.split(",")):
        now = at((int(hour)+8)%24, int(minute))
        skip, issue, send, _ = decide(now, {}, expr)
        assert not skip
        if expr == WEB_CRON:
            web.append(now.hour*60 + now.minute)
            assert not send and not issue
            assert decide(now, {"last-pages-build": str(int(now.timestamp()))}, expr)[0]
        else:
            assert issue == (am if now.hour < 12 else pm) and send
            assert decide(now, {"last-feishu-slot": issue}, expr)[0]
assert sorted(web) == [60*h + 31 for h in range(24)]
assert not slot(at(0, 4), "53 11 * * *")
assert not slot(at(19, 58), "23 23 * * *")
assert not slot(at(11, 30)) and not slot(at(23, 30))
assert pending_push(at(10, 1), {"last-feishu-slot":am, "last-feishu-push":str(int(at(0,6).timestamp()))}) == am
assert not decide(at(7, 23), {})[2]
assert decide(at(7,23), {}, expected="probe-web-check", send=True)[:3] == (True,"",False)
assert decide(at(7, 8), {}, "23 23 * * *")[0]
assert decide(at(10, 1), {}, expected=am, send=True)[:3] == (False,am,True)
assert decide(at(20, 1), {}, expected=am, send=True)[0]
assert decide(at(8, 1), {"last-feishu-slot":am}, expected=am, send=True)[0]
prior = {"last-pages-build":str(int(at(13,15).timestamp()))}
target = pending_web(at(14, 10), prior)
assert target and not pending_web(at(14,9), prior)
for expected in (target, "hourly"):
    assert decide(at(14, 11), prior, expected=expected, send=True)[:3] == (False,"",False)
    fresh = {"last-pages-build":str(int(at(14,11).timestamp()))}
    assert decide(at(14, 12), fresh, expected=expected, send=True)[0]
assert decide(at(16, 31), fresh, expected=target, send=True)[0]
assert decide(at(16, 31), fresh, expected="hourly")[:3] == (False,"",False)
assert not decide(at(0, 31), {}, WEB_CRON)[2]
assert decide(at(7, 23), {"last-pages-build":str(int(at(7,20).timestamp()))}, "23 23 * * *")[2]
print("24 web checks, 6 delivery times, stale request and duplicate protections passed.")
