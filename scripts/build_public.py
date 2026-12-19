"""Build the all-Chinese public Pulse site from curated feeds and verified AI analysis cache.

No local account data, private positions, or secrets are ever included.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from analyze_public import apply_cached_or_live_analyses, has_chinese
from common import CST, fetch_raw_bytes, load_json, parse_feed_xml, sha256_text

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports/live/pages"
CONFIG = load_json(ROOT / "config/sources.json")

CN = {
    "ithome": ("IT之家", "https://www.ithome.com/rss/"),
    "ifanr": ("爱范儿", "https://www.ifanr.com/feed"),
    "qbit": ("量子位", "https://www.qbitai.com/feed"),
}

NAMES = {
    "openai_news": "OpenAI 官方",
    "deepmind_blog": "谷歌 DeepMind",
    "nvidia_news": "英伟达新闻室",
    "sec_mu": "美国证监会 · 美光",
    "sec_nvda": "美国证监会 · 英伟达",
    "sec_ant": "美国证监会 · Anthropic",
    "fed_press": "美联储官方",
    "coindesk": "CoinDesk 加密媒体",
    "cointelegraph": "Cointelegraph 加密媒体",
    "techmeme": "Techmeme 科技聚合",
    "hf_blog": "抱抱脸官方博客",
}

TOPICS = ["AI 科技", "芯片与美股", "加密市场", "宏观经济"]
CHIPS = re.compile(
    r"NVIDIA|Micron|NVDA|HBM|DRAM|GPU|AMD\b|TSMC|NASDAQ|S&P 500|SOXL|Etched|英伟达|半导体|美光|台积电|芯片|纳斯达克|标普|征程",
    re.I,
)
CRYPTO = re.compile(
    r"bitcoin|ethereum|solana|\b(BTC|ETH|SOL)\b|crypto|ether\b|aave|比特币|以太坊|稳定币|加密货币",
    re.I,
)
AI = re.compile(
    r"GPT|Claude|Anthropic|OpenAI|DeepMind|Gemini|Codex|\bAgent\b|DeepSeek|MiniMax|Qwen|\bMuse\b|AI 模型|大模型|开源模型|人工智能|机器学习|AI 编程|智能体|推理模型",
    re.I,
)
MACRO = re.compile(
    r"美联储|恒生科技|沪深300|创业板指|科创50|CPI|FOMC|央行|非农|降息|加息|Federal Reserve|interest rates",
    re.I,
)
PROMO = re.compile(r"低过\s*11\.11|元\s*/\s*月|领券|大促|特惠|限时补贴|最会买|好价")

SEC_TITLES_ZH = [
    (r"^8-K\b", "重大事项临时报告（Form 8-K）"),
    (r"^10-Q\b", "季度财务报告（Form 10-Q）"),
    (r"^10-K\b", "年度财务报告（Form 10-K）"),
    (r"^S-1\b", "上市注册声明（Form S-1）"),
    (r"^424B\d*\b", "招股书补充文件（424B）"),
    (r"^6-K\b", "外国发行人临时报告（Form 6-K）"),
    (r"^4\s*-\s*Statement of changes", "高管/大股东持股变动申报（Form 4）"),
]


def topic(sid: str, title: str) -> int | None:
    if sid == "fed_press":
        return 3
    if sid.startswith("sec_") or sid == "nvidia_news":
        return 1
    if CRYPTO.search(title):
        return 2
    if MACRO.search(title):
        return 3
    if CHIPS.search(title):
        return 1
    if AI.search(title) or sid in ("openai_news", "deepmind_blog", "hf_blog"):
        return 0
    return None


def translate_sec_title(sid: str, title: str) -> tuple[str, bool]:
    if not sid.startswith("sec_"):
        return title, False
    company = NAMES.get(sid, "上市公司").replace("美国证监会 · ", "")
    for pat, label in SEC_TITLES_ZH:
        if re.search(pat, title, re.I):
            return f"{company} 提交{label}", True
    return title, False


def translate_sec_summary(raw: str) -> str:
    if not raw:
        return ""
    filed = re.search(r"Filed:\s*([0-9-]+)", raw)
    acc = re.search(r"AccNo:\s*([0-9-]+)", raw)
    parts = []
    if filed:
        parts.append(f"申报日期：{filed.group(1)}")
    if acc:
        parts.append(f"归档号：{acc.group(1)}")
    if "Item 2.02" in raw:
        parts.append("含经营业绩与财务状况披露（Item 2.02）")
    if "Item 1.01" in raw:
        parts.append("含重大协议签署（Item 1.01）")
    if "Item 9.01" in raw:
        parts.append("附财务报表及附件（Item 9.01）")
    return "；".join(parts) if parts else raw


def read_source(source: tuple[str, str, str], now: datetime) -> tuple[dict, list[dict]]:
    sid, name, url = source
    result = {"name": name, "id": sid, "status": "ok", "count": 0}
    try:
        raw = fetch_raw_bytes(url, CONFIG["user_agent"], 15)
        items = parse_feed_xml(raw, sid, name, 1, "public", limit=48, is_aggregator=(sid == "techmeme"))
    except Exception as exc:
        print(name, type(exc).__name__)
        result["status"] = "failed"
        return result, []

    rows = []
    for item in items:
        orig_title = item.title.strip()
        if sid in CN and PROMO.search(orig_title):
            continue
        cat = topic(sid, orig_title)
        try:
            ts = datetime.strptime(item.published_cst, "%Y-%m-%d %H:%M CST").replace(tzinfo=CST)
            link = urlsplit(item.link)
        except ValueError:
            continue
        if (
            cat is None
            or link.scheme not in ("https", "http")
            or not link.hostname
            or link.username
            or not now - timedelta(days=7) <= ts <= now
        ):
            continue
        if sid.startswith("sec_") and not re.match(r"^(8-K|10-[QK]|S-1|424B|6-K|4 )", orig_title):
            continue

        kind = (
            "媒体"
            if sid in CN or sid in ("coindesk", "cointelegraph")
            else "聚合"
            if sid == "techmeme"
            else "监管"
            if sid.startswith("sec_")
            else "官方"
        )
        raw_snippet = re.split(r"#欢迎|欢迎关注|本文来自", item.summary_display)[0].strip()
        zh_title, sec_translated = translate_sec_title(sid, orig_title)
        if sid.startswith("sec_"):
            snippet = translate_sec_summary(raw_snippet)
        elif sid not in CN:
            snippet = " ".join(raw_snippet.split()[:28])
            snippet = snippet[:150] + ("…" if len(raw_snippet) > len(snippet) and snippet else "")
        else:
            snippet = raw_snippet[:140] + ("…" if len(raw_snippet) > 140 else "")

        is_zh = sec_translated or has_chinese(zh_title, 2)
        rows.append(
            {
                "id": sha256_text(item.link)[:16],
                "title": zh_title[:190],
                "orig_title": orig_title[:220],
                "url": item.link,
                "source": sid,
                "time": ts.isoformat(),
                "category": cat,
                "kind": kind,
                "summary": snippet,
                "raw_summary": raw_snippet[:400],
                "translated": is_zh,
                "analysis": None,
            }
        )
    return result, rows


def main() -> None:
    now = datetime.now(CST)
    sources = [(k, *v) for k, v in CN.items()]
    sources += [
        (s["id"], NAMES[s["id"]], s["url"])
        for s in CONFIG["sources"]
        if s["id"] in NAMES and s.get("enabled", True)
    ]

    states, candidates = [], []
    with ThreadPoolExecutor(4) as pool:
        for state, batch in pool.map(lambda s: read_source(s, now), sources):
            states.append(state)
            candidates.extend(batch)

    candidates.sort(key=lambda row: row["time"], reverse=True)
    seen, rows, counts = set(), [], Counter()
    for row in candidates:
        key = re.sub(r"\W+", "", row["orig_title"].casefold())
        if key in seen or row["id"] in seen or counts[row["source"]] >= 9:
            continue
        seen.update((key, row["id"]))
        counts[row["source"]] += 1
        rows.append(row)

    if not rows:
        raise SystemExit("No usable news. Keeping last deployment.")

    for s in states:
        s["count"] = counts[s["id"]]

    def score(r: dict) -> float:
        age = (now - datetime.fromisoformat(r["time"])).total_seconds() / 3600
        orig = r["orig_title"]
        bonus = 0.0
        if r["kind"] in ("官方", "监管"):
            bonus += 10
        if r["source"] in CN:
            bonus += 6
        if re.search(
            r"发布|开源|推出|更新|模型|财报|业绩|市值|预训练|安全|8-K|10-Q|10-K|Helium|\bMuse\b|Opus|Etched|interest rates|加息|降息",
            orig,
            re.I,
        ):
            bonus += 10
        if re.search(r"NVIDIA|NVDA|Micron|MU\b|Anthropic|ANT\b|Bitcoin|BTC|ETH|SOL|SOXL", orig, re.I):
            bonus += 6
        if re.search(r"what happened in crypto today|live updates|advisors:|arabic asr|金毛犬|喂鸡|毁掉我", orig, re.I):
            bonus -= 18
        if re.search(r"^4\s*-\s*Statement of changes", orig, re.I):
            bonus -= 8
        return bonus - age * 0.7

    ordered = sorted(rows, key=score, reverse=True)
    top: list[dict] = []
    for r in ordered:
        if (
            len(top) < 5
            and r["source"] not in {t["source"] for t in top}
            and sum(t["category"] == r["category"] for t in top) < 2
        ):
            top.append(r)
    top = (top + [r for r in ordered if r not in top])[:5]
    pick_ids = [r["id"] for r in top]

    source_names = {s["id"]: s["name"] for s in states}
    raw_cap = os.getenv("GEMINI_MAX_LIVE_CALLS", "0").strip()
    try:
        max_live_calls = max(0, int(raw_cap)) if raw_cap else 0
    except ValueError:
        max_live_calls = 0

    # Apply merged seed + runtime cache, then analyze EVERY uncached story (Chinese & English alike).
    # Stops cleanly on HTTP 429 and persists completed items to .cache/ai-analysis-cache.json.
    ai_stats = apply_cached_or_live_analyses(
        rows,
        pick_ids=pick_ids,
        source_names=source_names,
        user_agent=CONFIG["user_agent"],
        max_live_calls=max_live_calls,
        persist_cache=True,
    )
    live_analyzed = ai_stats["live_done"]

    # Strip internal raw_summary from public feed payload to keep it compact.
    public_rows = []
    for r in rows:
        item = {k: v for k, v in r.items() if k != "raw_summary"}
        if item.get("orig_title") == item.get("title"):
            item.pop("orig_title", None)
        public_rows.append(item)

    data = {
        "generated": now.isoformat(timespec="seconds"),
        "sources": states,
        "categories": TOPICS,
        "stories": public_rows,
        "picks": pick_ids,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for filename in ("index.html", "pulse.css", "pulse.js"):
        shutil.copyfile(ROOT / "web" / filename, OUT / filename)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (OUT / "feed.json").write_text(payload, encoding="utf-8")
    (OUT / "feed.js").write_text("window.PULSE=" + payload + ";\n", encoding="utf-8")

    analyzed_count = sum(1 for r in public_rows if r.get("analysis"))
    print(
        f"{len(public_rows)} items, {analyzed_count} with AI analysis ({live_analyzed} live), "
        f"{counts}, failed {[s['id'] for s in states if s['status'] == 'failed']}"
    )


if __name__ == "__main__":
    main()
