"""Build the public page from curated feeds only. No local account data or reports."""
import json
import re
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from common import CST, fetch_raw_bytes, load_json, parse_feed_xml, sha256_text

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports/live/pages"
CONFIG = load_json(ROOT / "config/sources.json")
CN = {
    "ithome": ("IT之家", "https://www.ithome.com/rss/"),
    "ifanr": ("爱范儿", "https://www.ifanr.com/feed"),
    "qbit": ("量子位", "https://www.qbitai.com/feed")
}
NAMES = {
    "openai_news": "OpenAI", "deepmind_blog": "Google DeepMind",
    "nvidia_news": "NVIDIA", "sec_mu": "SEC · MU", "sec_nvda": "SEC · NVDA",
    "sec_ant": "SEC · ANT", "fed_press": "美联储", "coindesk": "CoinDesk",
    "cointelegraph": "Cointelegraph", "techmeme": "Techmeme", "hf_blog": "Hugging Face"
}
TOPICS = ["AI 科技", "芯片与美股", "加密市场", "宏观经济"]
CHIPS = re.compile(r"NVIDIA|Micron|NVDA|HBM|DRAM|GPU|AMD\b|TSMC|NASDAQ|S&P 500|SOXL|英伟达|半导体|美光|台积电|芯片|纳斯达克|标普", re.I)
CRYPTO = re.compile(r"bitcoin|ethereum|solana|\b(BTC|ETH|SOL)\b|crypto|比特币|以太坊|稳定币|加密货币", re.I)
AI = re.compile(r"GPT|Claude|Anthropic|OpenAI|DeepMind|Gemini|Codex|Agent|DeepSeek|MiniMax|Qwen|AI 模型|大模型|开源模型|人工智能|机器学习|AI 编程|智能体|推理模型", re.I)
MACRO = re.compile(r"美联储|恒生科技|沪深300|创业板指|科创50|CPI|FOMC|央行|非农|降息|加息|Federal Reserve", re.I)


def topic(sid, title):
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


def read_source(source, now):
    sid, name, url = source
    result = {"name": name, "id": sid, "status": "ok", "count": 0}
    try:
        raw = fetch_raw_bytes(url, CONFIG["user_agent"], 15)
        items = parse_feed_xml(raw, sid, name, 1, "public", limit=48)
    except Exception as exc:
        print(name, type(exc).__name__)
        result["status"] = "failed"
        return result, []
    rows = []
    for item in items:
        title = item.title.strip()
        cat = topic(sid, title)
        try:
            ts = datetime.strptime(item.published_cst, "%Y-%m-%d %H:%M CST").replace(tzinfo=CST)
            link = urlsplit(item.link)
        except ValueError:
            continue
        if (cat is None or link.scheme not in ("https", "http") or not link.hostname
                or link.username or not now - timedelta(days=7) <= ts <= now):
            continue
        if sid.startswith("sec_") and not re.match(r"^(8-K|10-[QK]|S-1|424B|6-K|4 )", title):
            continue
        kind = "媒体" if sid in CN or sid in ("coindesk", "cointelegraph") else "聚合" if sid == "techmeme" else "官方"
        snippet = re.split(r"#欢迎|欢迎关注|本文来自", item.summary_display)[0].strip()
        if sid not in CN:
            snippet = " ".join(snippet.split()[:18])
        row = dict(id=sha256_text(item.link)[:16], title=title[:190], url=item.link,
                   source=sid, time=ts.isoformat(), category=cat, kind=kind,
                   summary=snippet[:80] + ("…" if len(snippet) >= 80 or len(snippet) < len(item.summary_display) and snippet else ""))
        rows.append(row)
    return result, rows


def main():
    now = datetime.now(CST)
    sources = [(k, *v) for k, v in CN.items()]
    sources += [(s["id"], NAMES[s["id"]], s["url"]) for s in CONFIG["sources"]
                if s["id"] in NAMES and s.get("enabled", True)]
    states, candidates = [], []
    with ThreadPoolExecutor(4) as pool:
        for state, batch in pool.map(lambda s: read_source(s, now), sources):
            states.append(state)
            candidates.extend(batch)
    candidates.sort(key=lambda row: row["time"], reverse=True)
    seen, rows, counts = set(), [], Counter()
    for row in candidates:
        key = re.sub(r"\W+", "", row["title"].casefold())
        if key in seen or row["id"] in seen or counts[row["source"]] >= 9:
            continue
        seen.update((key, row["id"]))
        counts[row["source"]] += 1
        rows.append(row)
    if not rows:
        raise SystemExit("No usable news. Keeping last deployment.")
    for s in states:
        s["count"] = counts[s["id"]]
    # Editorial ranking favours primary reports, Chinese coverage and variety.
    def score(r):
        age = (now - datetime.fromisoformat(r["time"])).total_seconds() / 3600
        return (15 if r["source"] in CN else 0) + (12 if r["kind"] == "官方" else 0) + (
            8 if re.search(r"发布|开源|上线|推出|更新|模型|财报|^(Introducing|Announcing)", r["title"]) else 0) - age
    ordered = sorted(rows, key=score, reverse=True)
    top = []
    for r in ordered:
        if len(top) < 5 and r["source"] not in {t["source"] for t in top} and sum(t["category"] == r["category"] for t in top) < 2:
            top.append(r)
    top = (top + [r for r in ordered if r not in top])[:5]
    data = dict(generated=now.isoformat(timespec="seconds"), sources=states, categories=TOPICS,
                stories=rows, picks=[r["id"] for r in top])
    OUT.mkdir(parents=True, exist_ok=True)
    for filename in ("index.html", "pulse.css", "pulse.js"):
        shutil.copyfile(ROOT / "web" / filename, OUT / filename)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (OUT / "feed.json").write_text(payload, encoding="utf-8")
    (OUT / "feed.js").write_text("window.PULSE=" + payload + ";\n", encoding="utf-8")
    print(len(rows), "items", counts, "failed", [s["id"] for s in states if s["status"] == "failed"])


if __name__ == "__main__":
    main()
