"""Test the generated public files and a simulated Feishu request. No external writes."""
import json
import os
from unittest.mock import patch

from feishu_digest import ROOT, SITE, build_text, deliver

directory = ROOT / "reports/live/pages"
assert {p.name for p in directory.iterdir()} == {"feed.json", "feed.js", "pulse.css", "pulse.js", "index.html"}
assert not any(p.is_symlink() for p in directory.iterdir())
raw = (directory / "feed.json").read_text(encoding="utf-8")
assert (directory / "feed.js").read_text(encoding="utf-8") == "window.PULSE=" + raw + ";\n"
feed = json.loads(raw)
assert feed["stories"] and 1 <= len(feed["picks"]) <= 5
assert sum(s["count"] for s in feed["sources"]) == len(feed["stories"])
assert len({s["url"] for s in feed["stories"]}) == len(feed["stories"])
assert all(s["url"].startswith(("https://", "http://")) for s in feed["stories"])
text = build_text(feed)
assert SITE in text and "科技简报" in text and len(text.encode()) < 18000
with patch.dict(os.environ, {"FEISHU_WEBHOOK": "https://open.feishu.cn/open-apis/bot/v2/hook/example",
                             "FEISHU_SECRET": "test-only"}), patch("urllib.request.urlopen") as post:
    post.return_value.__enter__.return_value.read.return_value = b'{"code":0}'
    deliver(text)
    body = json.loads(post.call_args.args[0].data)
    assert body["content"]["text"] == text and body["sign"] and body["timestamp"]
    post.return_value.__enter__.return_value.read.return_value = b'{"code":123}'
    try:
        deliver(text)
    except SystemExit:
        pass
    else:
        raise AssertionError("Expected a failed Feishu delivery")
    os.environ.pop("FEISHU_WEBHOOK")
    deliver(text)
    assert post.call_count == 2
print("Public feed checks and mocked delivery passed.")
