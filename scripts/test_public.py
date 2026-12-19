"""Test generated all-Chinese public files, AI analysis validator, and mocked Feishu card delivery."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

from analyze_public import has_chinese, validate_analysis
from feishu_digest import ROOT, SITE, build_card_payload, build_text, deliver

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

# Verify UI chrome is Chinese-first
index_html = (directory / "index.html").read_text(encoding="utf-8")
assert "脉动情报" in index_html and "DAILY BRIEF" not in index_html and "PULSE &nbsp;" not in index_html

# Verify AI analysis validator accepts grounded Chinese output and rejects hype/untranslated output
ok_valid, cleaned, _ = validate_analysis(
    {
        "title_zh": "美光发布 2027 财年一季度财报",
        "summary_zh": "美光 2027 财年第一季度营收 636.13 亿美元，高于上季 542.29 亿美元，毛利率为 86.7%。",
        "evidence_scope": "已核验正文",
        "credibility": "监管披露",
        "importance": "营收环比继续增长并创季度新高。",
        "impact": "反映高带宽存储与 AI 服务器需求仍具韧性。",
        "risk": "高盈利水平能否维持以及后续扩产周期仍需观察。",
        "watch": "下季度实际营收与 HBM 出货指引。",
        "note": "仅基于公开财报摘要，不包含市场一致预期对比。",
    },
    "Revenue 636.13 billion 542.29 billion gross margin 86.7% FY2027 Q1",
)
assert ok_valid and has_chinese(cleaned["title_zh"])

ok_bad, _, errs_bad = validate_analysis(
    {
        "title_zh": "NVIDIA rally",
        "summary_zh": "稳赚不赔立刻买入",
        "evidence_scope": "已核验正文",
        "credibility": "官方一手",
        "importance": "重要",
        "impact": "利好",
        "risk": "无",
        "watch": "价格",
        "note": "无",
    },
    "NVIDIA",
)
assert not ok_bad and errs_bad

# Verify Feishu interactive card payload & text fallback
card = build_card_payload(feed)
assert card["msg_type"] == "interactive"
header_title = card["card"]["header"]["title"]["content"]
assert "科技简报" in header_title
card_json = json.dumps(card, ensure_ascii=False)
assert SITE in card_json and "原文地址" in card_json and len(card_json.encode("utf-8")) < 28000

text = build_text(feed)
assert SITE in text and "科技简报" in text and "原文地址" in text and len(text.encode("utf-8")) < 18000

with patch.dict(
    os.environ,
    {
        "FEISHU_WEBHOOK": "https://open.feishu.cn/open-apis/bot/v2/hook/example",
        "FEISHU_SECRET": "test-only",
    },
), patch("urllib.request.urlopen") as post:
    post.return_value.__enter__.return_value.read.return_value = b'{"code":0}'
    deliver(card)
    body = json.loads(post.call_args.args[0].data)
    assert body["msg_type"] == "interactive" and body["sign"] and body["timestamp"]

    post.return_value.__enter__.return_value.read.return_value = b'{"code":123,"msg":"bad sign"}'
    try:
        deliver(card)
    except SystemExit:
        pass
    else:
        raise AssertionError("Expected a failed Feishu delivery")

    os.environ.pop("FEISHU_WEBHOOK")
    deliver(card)
    assert post.call_count == 2

print("Public Chinese feed, AI analysis validator, and mocked Feishu card delivery passed.")
