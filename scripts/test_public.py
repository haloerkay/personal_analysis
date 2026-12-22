"""Test generated all-Chinese public files, gemini-helium analysis flow, 429 pause/resume, and Feishu card delivery."""

from __future__ import annotations

import json
import hashlib
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from analyze_public import (
    DEFAULT_GEMINI_FALLBACK_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_THINKING_LEVEL,
    DEFAULT_REQUEST_TIMEOUT_SEC,
    RateLimitError,
    TransientServiceError,
    analyze_story_with_env,
    apply_cached_or_live_analyses,
    build_gemini_payload,
    extract_gemini_text,
    has_chinese,
    load_merged_cache,
    validate_analysis,
)
from feishu_digest import ROOT, SITE, build_card_payload, build_text, deliver

directory = ROOT / "reports/live/pages"
assert {p.name for p in directory.iterdir()} == {"feed.json", "feed.js", "products.json", "pulse.css", "pulse.js", "index.html", "months"}
assert not any(p.is_symlink() for p in directory.iterdir())

raw = (directory / "feed.json").read_text(encoding="utf-8")
assert (directory / "feed.js").read_text(encoding="utf-8") == "window.PULSE=" + raw + ";\n"

feed = json.loads(raw)
months = directory / "months"
assert {x.name for x in months.iterdir()} == set(feed["archive_months"].values())
for month,name in feed["archive_months"].items():
    assert not (months/name).is_symlink()
    payload = (months/name).read_bytes()
    assert name == month+"."+hashlib.sha256(payload).hexdigest()[:16]+".json"
    records = json.loads(payload)
    assert all(s["translated"] and s["time"].startswith(month) and "raw_summary" not in s for s in records)
    for date in feed["archive_dates"]:
        if date["date"].startswith(month):
            assert sum(s["time"].startswith(date["date"]) for s in records)==date["readable"]
assert feed["stories"] and 1 <= len(feed["picks"]) <= 8
assert sum(s["count"] for s in feed["sources"]) == len(feed["stories"])
assert len({s["url"] for s in feed["stories"]}) == len(feed["stories"])
assert all(s["url"].startswith(("https://", "http://")) for s in feed["stories"])

for removed in ("ifanr", "leiphone", "solidot", "ithome", "cointelegraph", "ftchinese"):
    assert removed not in {s["id"] for s in feed["sources"]}, f"{removed} should be removed"
assert isinstance(feed.get("hot_ids"), list) and feed["hot_ids"], "hot_ids must be populated"
assert all("hot" in s and "score" in s["hot"] and "score_24h" in s["hot"] and "score_7d" in s["hot"] and "has_signal" in s["hot"] for s in feed["stories"]), "every story must include upgraded hot metadata"
assert isinstance(feed.get("hot_topics"), list), "hot_topics must be a list"
assert isinstance(feed.get("external_hot"), list), "external_hot must be a list"
assert "coin_trending" not in feed, "coin_trending must be removed"
assert "products" not in feed and feed.get("products_version") and feed.get("ui_version"), "products must be split out with version hashes"
assert isinstance(feed.get("archive_dates"), list) and feed["archive_dates"], "archive_dates must be populated"

# Verify bilingual cross-source event clustering picks official source and records corroboration
from build_public import cluster_duplicate_events
clustered = cluster_duplicate_events(
    [
        {
            "id": "a1", "title": "OpenAI and Etched build Kimi-K3 kernel", "orig_title": "OpenAI and Etched build Kimi-K3 kernel",
            "url": "https://example.com/1", "source": "techmeme", "source_name": "Techmeme 科技聚合",
            "time": "2026-12-19T10:00:00+08:00", "kind": "聚合", "max_items": 5, "also_reported_by": [], "tags": [0], "tickers": [],
        },
        {
            "id": "a2", "title": "From better models to faster inference with Etched", "orig_title": "From better models to faster inference with Etched",
            "url": "https://example.com/2", "source": "openai_news", "source_name": "OpenAI 官方",
            "time": "2026-12-19T08:00:00+08:00", "kind": "官方", "max_items": 4, "also_reported_by": [], "tags": [0], "tickers": [],
        },
        {
            "id": "a3", "title": "OpenAI 联合 Etched 芯片测试", "orig_title": "OpenAI 联合 Etched 芯片测试",
            "url": "https://example.com/3", "source": "qbit", "source_name": "量子位",
            "time": "2026-12-19T12:00:00+08:00", "kind": "媒体", "max_items": 3, "also_reported_by": [], "tags": [0, 1], "tickers": [],
        },
    ]
)
assert len(clustered) == 1 and clustered[0]["source"] == "openai_news"
assert set(clustered[0]["also_reported_by"]) == {"Techmeme 科技聚合", "量子位"}

# Verify UI chrome is Chinese-first and static assets are cache-busted
index_html = (directory / "index.html").read_text(encoding="utf-8")
assert "脉动情报" in index_html and "DAILY BRIEF" not in index_html and "PULSE &nbsp;" not in index_html
assert 'href="pulse.css?v=' in index_html and 'src="feed.js?v=' in index_html and 'src="pulse.js?v=' in index_html, "assets must be cache-busted"

# Verify gemini-helium defaults and thinkingConfig payload + thought-part skipping
assert DEFAULT_GEMINI_MODEL == "gemini-helium"
assert DEFAULT_GEMINI_FALLBACK_MODEL == "gemini-3.8-flash"
assert DEFAULT_GEMINI_THINKING_LEVEL == "medium"
assert DEFAULT_REQUEST_TIMEOUT_SEC == 75
g_payload = build_gemini_payload("test prompt", "medium")
assert g_payload["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "medium"
extracted = extract_gemini_text(
    {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"thought": True, "text": "internal reasoning..."},
                        {"text": '{"title_zh":"测试标题"}'},
                    ]
                }
            }
        ]
    }
)
assert extracted == '{"title_zh":"测试标题"}'

# Verify AI analysis validator accepts grounded Chinese output and rejects hype/untranslated output
sample_analysis = {
    "title_zh": "美光发布 2027 财年一季度财报",
    "summary_zh": "美光 2027 财年第一季度营收 636.13 亿美元，高于上季 542.29 亿美元，毛利率为 86.7%。",
    "evidence_scope": "已核验正文",
    "credibility": "监管披露",
    "importance": "营收环比继续增长并创季度新高。",
    "impact": "反映高带宽存储与 AI 服务器需求仍具韧性。",
    "risk": "高盈利水平能否维持以及后续扩产周期仍需观察。",
    "watch": "下季度实际营收与 HBM 出货指引。",
    "note": "仅基于公开财报摘要，不包含市场一致预期对比。",
}
ok_valid, cleaned, _ = validate_analysis(
    sample_analysis,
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

# Verify archive merger preserves prior AI analysis if a rerun lacks one
from build_public import export_daily_archive
with tempfile.TemporaryDirectory() as arch_tmp:
    ad = Path(arch_tmp) / "archive"
    export_daily_archive(
        [{"id": "keep1", "title": "中文标题", "summary": "中文摘要", "translated": True, "time": "2026-12-19T10:00:00+08:00", "analysis": sample_analysis}],
        ad,
    )
    export_daily_archive(
        [{"id": "keep1", "title": "English raw", "summary": "raw", "translated": False, "time": "2026-12-19T10:00:00+08:00", "analysis": None}],
        ad,
    )
    saved_day = json.loads((ad / "2026-12-19.json").read_text(encoding="utf-8"))
    assert saved_day["stories"][0]["analysis"] is not None and saved_day["stories"][0]["title"] == "中文标题"
    idx_data = json.loads((ad / "index.json").read_text(encoding="utf-8"))
    assert idx_data["dates"][0]["count"] == 1 and idx_data["dates"][0]["readable"] == 1

# Verify Chinese stories are NOT skipped, and HTTP 429 pauses remaining live calls while saving progress.
with tempfile.TemporaryDirectory() as tmp:
    rt_cache = Path(tmp) / "ai-cache.json"
    stories = [
        {
            "id": "zh1",
            "title": "这是一篇未缓存的中文科技新闻测试",
            "orig_title": "这是一篇未缓存的中文科技新闻测试",
            "url": "https://example.com/zh-1",
            "source": "ithome",
            "time": "2026-12-19T14:00:00+08:00",
            "kind": "媒体",
            "summary": "中文摘要测试",
            "raw_summary": "中文摘要测试",
            "translated": True,
            "analysis": None,
        },
        {
            "id": "zh2",
            "title": "第二篇中文新闻触发限流测试",
            "orig_title": "第二篇中文新闻触发限流测试",
            "url": "https://example.com/zh-2",
            "source": "ithome",
            "time": "2026-12-19T13:00:00+08:00",
            "kind": "媒体",
            "summary": "第二篇摘要",
            "raw_summary": "第二篇摘要",
            "translated": True,
            "analysis": None,
        },
        {
            "id": "zh3",
            "title": "第三篇应因限流暂停跳过",
            "orig_title": "第三篇应因限流暂停跳过",
            "url": "https://example.com/zh-3",
            "source": "ithome",
            "time": "2026-12-19T12:00:00+08:00",
            "kind": "媒体",
            "summary": "第三篇摘要",
            "raw_summary": "第三篇摘要",
            "translated": True,
            "analysis": None,
        },
    ]
    calls: list[str] = []

    def fake_analyze(story, source_name, user_agent, sleep_fn=None, force_model=None, analyzer_note=""):
        calls.append(story["id"])
        if story["id"] == "zh2":
            raise RateLimitError("HTTP 429: per day quota", is_daily_quota=True)
        out = dict(sample_analysis)
        out["source_title"] = story["orig_title"]
        out["analyzer"] = "Gemini API（gemini-helium · medium）"
        out["verified_at"] = "2026-12-19 14:55 CST"
        return out

    with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_FALLBACK_MODEL": "", "AI_CACHE_PATH": str(rt_cache)}), patch(
        "analyze_public.analyze_story_with_env", side_effect=fake_analyze
    ):
        stats = apply_cached_or_live_analyses(
            stories,
            pick_ids=["zh1"],
            source_names={"ithome": "IT之家"},
            user_agent="test-agent",
            max_live_calls=0,
            persist_cache=True,
            interval_sec=0.0,
            sleep_fn=lambda _: None,
        )
    assert stats["live_done"] == 1 and stats["rate_limited"] is True and stats["remaining_uncached"] == 2, stats
    assert calls == ["zh1", "zh2"], f"Expected zh3 to be skipped after daily 429 pause, got {calls}"
    assert rt_cache.is_file() and stories[0]["analysis"] is not None and stories[1]["analysis"] is None
    merged = load_merged_cache(seed_path=Path(tmp) / "missing.json", runtime_path=rt_cache)
    from analyze_public import cache_key_for_story, load_cache
    assert cache_key_for_story(stories[0]) in merged
    assert len(merged) == len(load_cache()) + 1

# Verify daily 429 hands off cleanly to GEMINI_FALLBACK_MODEL when configured
with tempfile.TemporaryDirectory() as tmp2:
    fb_cache = Path(tmp2) / "ai-cache-fb.json"
    fb_models: list[str] = []

    def fake_handoff(story, source_name, user_agent, sleep_fn=None, force_model=None, analyzer_note=""):
        fb_models.append(force_model or "gemini-helium")
        if not force_model:
            raise RateLimitError("HTTP 429: per day quota", is_daily_quota=True)
        out = dict(sample_analysis)
        out["source_title"] = story["orig_title"]
        out["analyzer"] = f"Gemini API（{force_model} · medium，{analyzer_note}）"
        out["verified_at"] = "2026-12-19 20:05 CST"
        return out

    handoff_stories = [
        {"id": "h1", "title": "English title one", "orig_title": "English title one", "url": "https://example.com/h1", "source": "techmeme", "time": "2026-12-19T14:00:00+08:00", "kind": "聚合", "summary": "s1", "raw_summary": "s1", "translated": False, "analysis": None},
        {"id": "h2", "title": "English title two", "orig_title": "English title two", "url": "https://example.com/h2", "source": "techmeme", "time": "2026-12-19T13:00:00+08:00", "kind": "聚合", "summary": "s2", "raw_summary": "s2", "translated": False, "analysis": None},
    ]
    with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_FALLBACK_MODEL": "gemini-3.8-flash", "AI_CACHE_PATH": str(fb_cache)}), patch(
        "analyze_public.analyze_story_with_env", side_effect=fake_handoff
    ):
        fb_stats = apply_cached_or_live_analyses(handoff_stories, pick_ids=["h1"], source_names={"techmeme": "Techmeme"}, user_agent="ua", max_live_calls=0, persist_cache=True, interval_sec=0.0, sleep_fn=lambda _: None)
    assert fb_stats["live_done"] == 2 and fb_stats["fallback_done"] == 2 and fb_models == ["gemini-helium", "gemini-3.8-flash", "gemini-3.8-flash"], (fb_stats, fb_models)

# Verify 503 transient retry and fallback model selection
retry_story = {
    "id": "fb1",
    "title": "美光发布 2027 财年一季度财报",
    "orig_title": "美光发布 2027 财年一季度财报",
    "url": "https://example.com/fb-1",
    "source": "sec_mu",
    "time": "2026-12-19T14:00:00+08:00",
    "kind": "监管",
    "summary": "Revenue 636.13 billion 542.29 billion gross margin 86.7% FY2027 Q1",
    "raw_summary": "Revenue 636.13 billion 542.29 billion gross margin 86.7% FY2027 Q1",
}
models_called: list[str] = []

def fake_gemini_retry_ok(prompt, api_key, model, thinking_level, timeout=75):
    models_called.append(model)
    if len(models_called) == 1:
        raise TransientServiceError("Gemini HTTP 503: high demand")
    return dict(sample_analysis)

with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-helium", "GEMINI_FALLBACK_MODEL": "gemini-3.8-flash"}), patch(
    "analyze_public._call_gemini", side_effect=fake_gemini_retry_ok
), patch("analyze_public.fetch_article_text", return_value=""):
    res_retry = analyze_story_with_env(retry_story, "美国证监会 · 美光", "ua", sleep_fn=lambda _: None)
assert res_retry is not None and models_called == ["gemini-helium", "gemini-helium"]
assert res_retry["analyzer"] == "Gemini API（gemini-helium · medium）"

models_called.clear()

def fake_gemini_fallback(prompt, api_key, model, thinking_level, timeout=75):
    models_called.append(model)
    if model == "gemini-helium":
        raise TransientServiceError("Gemini HTTP 503: persistent spike")
    return dict(sample_analysis)

with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-helium", "GEMINI_FALLBACK_MODEL": "gemini-3.8-flash"}), patch(
    "analyze_public._call_gemini", side_effect=fake_gemini_fallback
), patch("analyze_public.fetch_article_text", return_value=""):
    res_fb = analyze_story_with_env(retry_story, "美国证监会 · 美光", "ua", sleep_fn=lambda _: None)
assert res_fb is not None and models_called == ["gemini-helium", "gemini-helium", "gemini-3.8-flash"]
assert "拥堵兜底" in res_fb["analyzer"] and "gemini-3.8-flash" in res_fb["analyzer"]

# Verify Feishu interactive card payload & text fallback
card = build_card_payload(feed)
assert card["msg_type"] == "interactive"
assert "科技简报" in card["card"]["header"]["title"]["content"]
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

print("Public Chinese feed, gemini-helium 429 pause/resume, and mocked Feishu card delivery passed.")

# Production publication gates, including stale seed cache and date differences.
from datetime import datetime, timedelta
from brief import valid
from events import parse_bea, parse_bls, parse_fed
from market_snapshot import YAHOO_SYMBOLS
assert {s[1] for s in YAHOO_SYMBOLS} == {"GC=F", "^TNX", "CNY=X", "^GSPC", "^NDX", "^DJI", "BTC-USD", "ETH-USD", "SOL-USD"}
assert all(has_chinese(row["title"]) and has_chinese(row["summary"]) for row in feed["stories"])
selected = {r["id"]: r for r in feed["stories"] if r["id"] in feed["picks"]}
assert all(x["analysis"] and 4 <= len(x["analysis"]["impact"]) <= 105 for x in selected.values())
assert all(x["url"] in card_json for x in [selected[i] for i in feed["picks"][:5]])
assert "亲测" not in card_json and "try_it" not in raw
assert all(bad not in card_json for bad in ("稳定币", "BTC费率", "恐慌贪婪", "ETF")), "Feishu card must exclude crypto indicators"
start = datetime.fromisoformat(feed["calendar"]["asof"])
assert all(start <= datetime.fromisoformat(e["time"]) < start+timedelta(days=7)
           and e["url"].startswith("https://") for e in feed["calendar"]["events"])
for month, expected in [(1,21),(7,20)]:
    feed_text = f"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;TZID=America/New_York:2027{month:02}08T083000\nSUMMARY:Employment Situation"
    assert list(parse_bls(feed_text))[0][0].hour == expected
sample = {"title":"企业发布季度业绩","summary":"公司收入增长20%","impact":"仍需核实成本变化才能判断盈利质量","quote":"Revenue grew by 20%"}
assert valid(sample, sample["quote"])
assert not valid(dict(sample, impact="下季度增长90%"),sample["quote"])
assert not valid(dict(sample,quote="Unrelated source material"),sample["quote"])
assert not valid(dict(sample,impact="直接影响是收入上升，限制在于材料未提供更多细节。"),sample["quote"])
assert not valid(dict(sample,impact="该产品的价格将上涨30%，带动营收。"),
                 "Title\nRevenue grew by 20%\nUnrelated metric: 30%")
assert valid(dict(sample,impact="这笔收入将在合同期内按月确认。"),sample["quote"])
assert not valid(dict(sample,impact="这次调整为企业带来了算力优化红利。"),sample["quote"])
assert not valid(sample,"Interview with the CEO\n"+sample["quote"])
assert valid(dict(sample,summary="公司在采访中称收入增长20%"),"Interview with the CEO\n"+sample["quote"])
print("Short Chinese analysis, evidence gates and calendar tests passed.")

assert len(feed["overview"]["bullets"]) == 4
assert all(not i or i in feed["picks"] for i in feed["overview"]["ids"])
assert "今日一页纸总览" in card_json
page_js = (directory/"pulse.js").read_text(encoding="utf-8")
assert "今日要闻" in page_js and 'id="feature"' in index_html
assert all(f'id="{key}"' in index_html for key in ("ring", "legend", "sideTopics", "quality", "sources"))
assert "内容质量与 AI 用量" in page_js
assert "brief-stats" not in page_js and "marketBySymbol" not in page_js
assert 'data-view="future" role="tab" aria-controls="agenda">日历</button>' in index_html
assert index_html.index('id="agenda"') < index_html.index('class="body"')
assert 'data-view="market" role="tab" aria-controls="marketPanel">市场</button>' in index_html
assert index_html.index('id="marketPanel"') < index_html.index('class="body"')

from feishu_digest import build_alert_payload
alert_msg = build_alert_payload("测试异常", "https://github.com/haloerkay/personal_analysis/actions/runs/1")
assert alert_msg["msg_type"] == "text"
assert "科技简报" in alert_msg["content"]["text"]
assert "https://github.com/haloerkay/personal_analysis/actions/runs/1" in alert_msg["content"]["text"]
print("Market tab & Feishu alert payload assertions passed.")

from slots import slot
from common import CST
for hour,minute,expr,expected in [
    (0,4,"53 11 * * *",""),(10,1,"23 23 * * *","2026-12-20-am"),
    (21,50,"23 23 * * *",""),(21,50,"53 11 * * *","2026-12-20-pm"),
    (7,19,"",""),(7,20,"","2026-12-20-am"),(19,45,"","")]:
    assert slot(datetime(2026,12,20,hour,minute,tzinfo=CST),expr)==expected
from trending import parse
example = '<article><a href="/org/repo/stargazers">10,195</a> <p>Example</p> <span>1,130 stars today</span></article>'
assert parse(example,"daily")[0]["gain"]==1130 and not parse(example,"weekly")
assert 'data-view="hot" role="tab" aria-controls="hotPanel"' in index_html and 'data-mode="hot"' not in index_html
assert all(f'data-hot="{mode}"' in index_html for mode in ("charts", "douyin", "videos", "x", "focus"))
assert 'data-view="tools"' in index_html and 'data-mode="products"' not in index_html
products_data = json.loads((directory / "products.json").read_text(encoding="utf-8"))
assert all(s["productTopics"] for s in products_data["items"])
assert all(m["input"] >= 0 and m["output"] >= 0 for m in products_data["prices"])
assert "projects" in feed and 'data-view="github"' in index_html and 'data-view="models"' not in index_html and 'id="ghReading"' in index_html
print("Delayed schedules, repository counters and navigation passed.")

from brief import balanced, rank
now = datetime.now(CST)
major_crypto = dict(time=now.isoformat(), kind="媒体", source="the_block", category=2, tickers=["BTC-USD"], orig_title="SEC approves spot Ethereum ETF options")
whale_event = dict(time=now.isoformat(), kind="媒体", source="panews", category=2, tickers=["BTC-USD"], orig_title="巨鲸平仓 BTC 多单")
assert rank(major_crypto, now) > rank(whale_event, now)
assert rank(major_crypto, now) > rank(dict(whale_event, orig_title="法院要求交出钱包私钥"), now)
pick_pool = [
    dict(id="c1", category=2, source="the_block"),
    dict(id="c2", category=2, source="ethereum_blog"),
    dict(id="ai1", category=0, source="openai_news"),
    dict(id="ch1", category=1, source="nvidia_news"),
    dict(id="m1", category=3, source="fed_press"),
]
chosen = balanced(pick_pool, 4)
assert sum(1 for x in chosen if x["category"] == 2) <= 1
assert {x["id"] for x in balanced([x for x in pick_pool if x["category"] != 2], 3)} == {"ai1", "ch1", "m1"}

from analyze_public import PublicModels
from build_public import relevant, CONFIG

enabled = {s["id"]: s.get("mode", "core") for s in CONFIG["sources"] if s.get("enabled", True)}
assert not {"marketwatch", "chinanews_finance", "meituan_tech", "ms_research", "wscn_lives", "cnbc_top", "amd_ir", "ruanyf_weekly", "hello_github", "hf_meta_llama", "hf_papers", "arxiv_ai", "cursor_updates", "sol_status", "ethereum_blog", "anthropic_eng_mirror", "the_verge_ai", "scmp_tech", "panews", "dl_news", "coindesk", "glassnode_research", "coinmetrics_sub", "arthur_hayes", "a16zcrypto", "vitalik_eth"} & enabled.keys()
from jin10_source import NAMES
enabled.update(dict.fromkeys(NAMES, "focused"))
for s in feed["stories"]:
    if s["source"] in NAMES:
        assert not s.get("analysis") and s["id"] not in feed["picks"]
        assert s["url"] not in card_json and s["translated"]
assert all(row["source"]=="金十数据" and 0<=row["star"]<=5 for row in feed["calendar"].get("indicators",[]))
assert {k for section in feed["overview"]["sections"] for k in section["ids"]} == set(feed["picks"])
assert all(k in {s["id"] for s in feed["stories"]} for group in feed["overview"]["sections"] for k in group.get("updates",[]))
assert all(enabled[x["source"]] not in {"lead", "trial", "reading"} for x in feed["stories"])
assert not relevant(dict(whale_event, orig_title="4 - NVIDIA"), "core")
assert not relevant(dict(whale_event, source="ft_tech", orig_title="An OpenAI movie"), "focused")
assert not relevant(whale_event, "focused")
assert not relevant(dict(whale_event, source="the_block", orig_title="Strategy 增持 1,500 枚比特币，Strive 另购 40 枚"), "focused")
assert not relevant(dict(whale_event, source="the_block", orig_title="Saylor 警告勿急于推进比特币量子升级，以太坊早期地址转移 1.52 亿美元"), "focused")
assert not relevant(dict(whale_event, source="the_block", orig_title="The Block：Bitmine 买入 17 个月后达到以太坊供应量 5% 的目标"), "focused")
assert not relevant(dict(whale_event, source="the_block", orig_title="Michael Saylor：即使比特币跌至8美元，Strategy也不会被清算"), "focused")
assert not relevant(dict(whale_event, orig_title="普通代币空投"), "focused")
assert relevant(major_crypto, "focused")
assert relevant(dict(major_crypto, orig_title="美国国会通过稳定币法案"), "focused")
assert relevant(dict(major_crypto, source="sol_status", orig_title="Solana mainnet outage halts block production"), "focused")
assert relevant(dict(whale_event, source="cnbc_tech", orig_title="Micron earnings"), "focused")
assert not relevant(dict(whale_event,source="wscn_articles",orig_title="利率与股市",raw_summary="撑不了多久。"),"focused")
assert not relevant(dict(whale_event,source="infoq_cn",orig_title="Agentic AI 供应商评估"),"focused")
assert not relevant(dict(whale_event,source="stratechery",orig_title="Sharp Tech on Video: OpenAI"),"weekly")

env = dict(GEMINI_API_KEY="test", GEMINI_MODEL="primary", GEMINI_FALLBACK_MODEL="secondary",
           DEEPSEEK_API_KEY="fixture", DEEPSEEK_MAX_CALLS="1")
with patch("analyze_public.reserve_paid", return_value=True), patch.dict(os.environ, env), patch("analyze_public._call_gemini", side_effect=RateLimitError("429")) as gem, \
        patch("analyze_public.urllib.request.urlopen") as send:
    send.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"choices": [{"message": {"content": '{"ok":true}'}}]}).encode()
    router = PublicModels()
    assert router.generate("JSON") == {"ok": True}
    assert router.generate("limit") == {}
    assert gem.call_count == 2 and send.call_count == 1
    req = send.call_args.args[0]
    body = json.loads(req.data)
    assert req.full_url == "https://api.deepseek.com/chat/completions"
    assert body["model"] == router.last_model == "deepseek-flash"
    assert body["thinking"]["type"] == "disabled" and "fixture" not in str(body)
    assert req.get_header("Authorization") == "Bearer fixture"
    with patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
        assert PublicModels().generate("no key") == {}
    with patch.dict(os.environ, {"DEEPSEEK_MAX_CALLS": "0"}):
        assert PublicModels().generate("disabled") == {}
    gem.side_effect = [RateLimitError("429"), {"ok": True}]
    assert PublicModels().generate("secondary works") == {"ok": True}
    gem.side_effect = [TimeoutError(), RateLimitError("429")]
    assert PublicModels().generate("only one limited") == {}
    assert send.call_count == 1
print("Source filters and quota-only fallback passed.")

# Regression tests: GitHub lab repos, Techmeme 24h/1-item fallback, HN rescue, and external_hot backfill.
from build_public import EXTERNAL_RELEVANT, build_hn_fallback_rows, cluster_duplicate_events, select_external_hot_top
from discovery import collect as collect_discovery

assert EXTERNAL_RELEVANT.search("The rank conjecture of Birch and Swinnerton-Dyer for elliptic curves over Q")
assert EXTERNAL_RELEVANT.search("Anthropic's Rattle Language")
from brief import numbers as brief_numbers, title_numbers as brief_title_numbers
assert not (brief_numbers("openai/math 新增 12 月 19 日数学手稿与 Lean 形式化") - brief_title_numbers("openai/math · Add December 19 mathematics manuscripts and Lean formalizations"))
assert brief_numbers("营收增长 30%") - brief_title_numbers("December 19 revenue report") == {"30%"}

old_tm = dict(id="tm_old", orig_title="Anthropic releases Rattle old", title="Anthropic releases Rattle old",
              url="https://techmeme.com/old", source="techmeme", source_name="Techmeme 科技聚合",
              time=(now - timedelta(hours=30)).isoformat(), kind="聚合", tags=[0], tickers=["ANT"],
              also_reported_by=[], max_items=5, lead_fallback=True)
fresh_tm1 = dict(old_tm, id="tm_1", orig_title="Anthropic releases Rattle formally verified language",
                 title="Anthropic releases Rattle formally verified language", url="https://techmeme.com/1",
                 time=(now - timedelta(hours=4)).isoformat())
fresh_tm2 = dict(old_tm, id="tm_2", orig_title="Minor startup raises small seed round",
                 title="Minor startup raises small seed round", url="https://techmeme.com/2",
                 time=(now - timedelta(hours=1)).isoformat())
clustered = cluster_duplicate_events([old_tm, fresh_tm1, fresh_tm2], now)
assert [r["id"] for r in clustered] == ["tm_1"], clustered

fake_hn = [
    dict(platform="HN", title="The rank conjecture of Birch and Swinnerton-Dyer for elliptic curves over Q",
         url="https://www.alphaxiv.org/abs/2612.bsd", article_url="https://www.alphaxiv.org/abs/2612.bsd",
         comments_url="https://news.ycombinator.com/item?id=1", points=210, comments=162,
         time=(now - timedelta(hours=6)).isoformat(timespec="minutes"), age_hours=6.0,
         tokens={"rank", "conjecture", "birch", "swinnerton", "dyer", "elliptic", "curves"}, sig=None, matched=False),
    dict(platform="HN", title="Ask HN: How do you deal with AI anxiety?",
         url="https://news.ycombinator.com/item?id=2", article_url="", comments_url="https://news.ycombinator.com/item?id=2",
         points=689, comments=779, time=(now - timedelta(hours=5)).isoformat(timespec="minutes"), age_hours=5.0,
         tokens={"deal", "anxiety"}, sig=None, matched=False),
]
rescued = build_hn_fallback_rows(clustered, fake_hn, limit=2, min_points=200, max_age_hours=48.0)
assert len(rescued) == 1 and rescued[0]["kind"] == "聚合" and rescued[0]["source"] == "hn_top"

ext_pool = [{"title": f"Model {i}", "title_zh": "" if i in (0, 4, 8) else f"中文条目 {i}"} for i in range(16)]
ext_top = select_external_hot_top(ext_pool, limit=12)
assert len(ext_top) == 12 and all("中文" in x["title_zh"] for x in ext_top) and ext_top[11]["title_zh"] == "中文条目 14"

gh_payload = json.dumps({"items": [
    {"full_name": "anthropics/rattle", "stargazers_count": 22263, "created_at": (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"), "description": "Formally verified language", "language": "Rattle"},
    {"full_name": "anthropics/via-align", "stargazers_count": 65, "created_at": (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"), "description": "Small tool", "language": "Rust"},
]}).encode("utf-8")
gh_rows = collect_discovery({"id": "gh_lab_repos", "name": "头部实验室新开源仓库", "format": "gh_repos", "min_stars": 500, "max_items": 2}, gh_payload, now)
assert len(gh_rows) == 1 and "anthropics/rattle" in gh_rows[0]["title"] and gh_rows[0]["translated"] is True
print("Discovery, Techmeme 24h/1-item fallback, HN rescue, and external_hot backfill tests passed.")
