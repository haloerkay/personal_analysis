"""Build the all-Chinese public Pulse intelligence hub from curated Tier-1 feeds,
SEC EDGAR modern JSON API, Wallstreetcn JSON API, cross-source bilingual clustering,
multi-platform discussion heat, zero-token major index & Fear/Greed snapshots,
and tiered Gemini AI analysis + Executive Brief.

No local account data, private positions, copy-trading relations, or secrets are included.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import urllib.request
import urllib.error
from urllib.parse import quote, urlsplit

from analyze_public import (
    has_chinese,
)
from events import calendar
import products
import social_hot
from jin10_source import integrate as integrate_jin10
from trending import trending
from discovery import collect as collect_discovery
from brief import prepare, speed_read
from tracking import backfill_events, tokens, same_event, link_events, enrich, save_version, archive_indexes, market_history
from publication import write_json, compare_edition, history
from analyze_public import PublicModels, translate_external_hot
from common import CST, CRYPTO_MAJOR, CRYPTO_NOISE, is_major_crypto_news, fetch_raw_bytes, load_json, normalize_url, parse_feed_xml, sha256_text
from market_snapshot import fetch_market_snapshot, STOCKS, WATCH

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports/live/pages"
CONFIG = load_json(ROOT / "config/sources.json")

BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
CN_SOURCE_IDS = {"infoq_cn", "panews", "qbit", "wscn_articles", "wscn_lives", "chinanews_finance"}
OFFICIAL_IDS = {"sol_status", "gh_changelog", "fed_policy", "bea_news", "bis_press", "hkex_en", "amd_ir", "openai_news", "google_ai_blog", "deepmind_blog", "nvidia_news", "fed_press", "hf_blog", "ethereum_blog", "vitalik_eth", "openai_math", "anthropic_rattle", "gh_lab_repos"}

TOPICS = ["AI 科技", "芯片与美股", "加密市场", "宏观经济"]

CHIPS = re.compile(
    r"NVIDIA|Micron|NVDA|HBM|DRAM|GPU|AMD\b|AVGO|Broadcom|TSMC|\bTSM\b|ASML|NASDAQ|S&P 500|SOXL|SOX\b|Etched|"
    r"semiconductor|chipmaker|memory chip|data center|foundry|lithography|export control|"
    r"英伟达|半导体|美光|台积电|博通|阿斯麦|芯片|纳斯达克|纳指|标普|科创50|算力|晶圆|光刻|数据中心",
    re.I,
)
CRYPTO = re.compile(
    r"bitcoin|ethereum|solana|\b(BTC|ETH|SOL|USDT|USDC|ETF|ether|defi|tvl)\b|crypto|aave|uniswap|stablecoin|"
    r"blockchain|on-?chain|whale|glassnode|funding rate|liquidation|"
    r"比特币|以太坊|稳定币|加密货币|区块链|爆仓|链上|巨鲸|加密|资金费率|鲸鱼",
    re.I,
)
AI = re.compile(
    r"GPT|Claude|Anthropic|\bANT\b|OpenAI|DeepMind|Gemini|Codex|\bAgent\b|DeepSeek|MiniMax|Qwen|\bMuse\b|"
    r"Llama|Mistral|LLM|AI model|AI 模型|大模型|开源模型|人工智能|机器学习|AI 编程|智能体|推理模型|语言模型|多模态|算力|强化学习|RLHF|Agentic|"
    r"\bRattle\b|formal verification|形式化验证|programming language|编程语言|conjecture|theorem|猜想|定理",
    re.I,
)
MACRO = re.compile(
    r"美联储|央行|降息|降准|加息|利率|通胀|非农|CPI|PCE|FOMC|恒生科技|沪深300|创业板指|科创50|A股|港股|国债|关税|出口管制|日元|美债|高盛|摩根|"
    r"Federal Reserve|interest rate|inflation|payroll|treasury|tariff|Bank of Japan|ECB|stock market|S&P|Nasdaq|Dow\b|Fed\b|bond yield|rate cut|rate hike",
    re.I,
)

FED_ALLOW = re.compile(
    r"FOMC|monetary policy|interest rate|inflation|balance sheet|discount rate|liquidity|stress test|"
    r"Chair Powell|Powell|speech|testimony|economic projections|Beige Book|reserve|capital requirement",
    re.I,
)
SCMP_ALLOW = re.compile(
    r"Nvidia|Micron|AMD|TSMC|ASML|SMIC|HBM|chip|semiconductor|AI\b|DeepSeek|Qwen|Tencent|Alibaba|Huawei|Hang Seng|export control|tariff|GPU",
    re.I,
)
CRYPTO_SOURCE_IDS = {"sol_status", "glassnode_research", "coinmetrics_sub", "arthur_hayes", "a16zcrypto", "vitalik_eth", "ethereum_blog", "the_block", "dl_news", "coindesk", "panews", "decrypt"}

CHINANEWS_ALLOW = re.compile(
    r"A股|沪深300|创业板|科创|恒生科技|港股|芯片|半导体|人工智能|AI|大模型|算力|美联储|央行|降息|降准|通胀|美股|纳斯达克",
    re.I,
)
WSCN_LIVE_ALLOW = re.compile(
    r"英伟达|NVDA|美光|AMD|博通|台积电|ASML|Anthropic|OpenAI|Gemini|DeepSeek|Claude|SOXL|费城半导体|纳斯达克|纳指|标普500|道指|"
    r"比特币|BTC|以太坊|ETH|Solana|SOL|美联储|FOMC|鲍威尔|CPI|非农|降息|加息|上证|深证|恒生|科创50|创业板指|沪深300",
    re.I,
)

NOISE = re.compile(
    r"低过\s*11\.11|元\s*/\s*月|领券|大促|特惠|限时补贴|最会买|好价|"
    r"what happened in crypto today|^Live updates:|Crypto for Advisors|year in summary|"
    r"PerfectTed|small wealth firm|Market beyond your means|Global post-election report|"
    r"Arabic ASR|Memo Series|robot arm from an 8 GB|"
    r"enforcement action|Heritage State Bank|Peoples-Marion|consent order|noodle battery",
    re.I,
)

SEC_FORM_LABELS = {
    "8-K": "重大事项临时报告（Form 8-K）",
    "8-K/A": "重大事项修订报告（Form 8-K/A）",
    "10-Q": "季度财务报告（Form 10-Q）",
    "10-K": "年度财务报告（Form 10-K）",
    "S-1": "上市注册声明（Form S-1）",
    "6-K": "外国发行人临时报告（Form 6-K）",
    "20-F": "外国发行人年报（Form 20-F）",
    "4": "高管/大股东持股变动（Form 4）",
}

EVENT_SIGNATURES = [
    ("anthropic_pretraining_block", re.compile(r"anthropic|claude", re.I), re.compile(r"pretraining|预训练|opus|safeguards", re.I)),
    ("openai_etched_kernel", re.compile(r"openai", re.I), re.compile(r"etched|kimi-k3", re.I)),
    ("openai_codex_oversight", re.compile(r"openai|codex", re.I), re.compile(r"oversight|43%|16x|监督", re.I)),
    ("meta_muse_glimmer", re.compile(r"meta", re.I), re.compile(r"glimmer|32gb|1\.5", re.I)),
    ("google_gemini_helium", re.compile(r"google|gemini|谷歌", re.I), re.compile(r"helium", re.I)),
    ("btc_waystone_quantum", re.compile(r"bitcoin|btc|比特币", re.I), re.compile(r"waystone", re.I)),
    ("boj_rate_btc", re.compile(r"japan|boj|日本", re.I), re.compile(r"rate|加息|1\.5%", re.I)),
    ("openai_gpt_live_12", re.compile(r"gpt-live-1\.2", re.I), re.compile(r"video|duplex|视频|全双工|打电话", re.I)),
    ("base_quantum_coalition", re.compile(r"\bbase\b", re.I), re.compile(r"quantum|量子", re.I)),
    ("anthropic_2t_mcap", re.compile(r"anthropic|\bant\b", re.I), re.compile(r"2t|2\s*万亿|2\s*trillion|12\.78%", re.I)),
    ("microsoft_pqc_2027", re.compile(r"microsoft|微软", re.I), re.compile(r"quantum|后量子|2027|nsa", re.I)),
]

KIND_PRIORITY = {"监管": 5, "官方": 4, "镜像": 3, "研究": 3, "媒体": 2, "聚合": 1}

TICKER_PATTERNS = [
    ("NVDA", re.compile(r"\bnvidia\b|\bnvda\b|英伟达", re.I)),
    ("MU", re.compile(r"\bmicron\b|\bmu\b|美光", re.I)),
    ("ANT", re.compile(r"\banthropic\b|\bant\b", re.I)),
    ("SOXL", re.compile(r"\bsoxl\b|三倍做多半导体|费城半导体|nyse半导体", re.I)),
    ("^NDX", re.compile(r"nasdaq[- ]?100|纳斯达克\s*100|纳指\s*100", re.I)),
    ("^GSPC", re.compile(r"s&p\s*500|标普\s*500", re.I)),
    ("^DJI", re.compile(r"dow\s+jones|道琼斯|道指", re.I)),
    ("BTC-USD", re.compile(r"\bbitcoin\b|\bbtc\b|比特币", re.I)),
    ("ETH-USD", re.compile(r"\bethereum\b|\beth\b|以太坊", re.I)),
    ("SOL-USD", re.compile(r"\bsolana\b|\bsol\b", re.I)),
    ("000001", re.compile(r"上证指数|沪指", re.I)),
    ("399001", re.compile(r"深证成指", re.I)),
    ("000300", re.compile(r"沪深\s*300", re.I)),
    ("399006", re.compile(r"创业板", re.I)),
    ("000688", re.compile(r"科创\s*50|科创板", re.I)),
    ("HSI", re.compile(r"恒生指数|恒指", re.I)),
    ("HSTECH", re.compile(r"恒生科技", re.I)),
]

EXTERNAL_RELEVANT = re.compile(
    r"AI\b|LLM|GPT|Claude|Anthropic|\bANT\b|OpenAI|DeepMind|Gemini|Codex|DeepSeek|MiniMax|Qwen|Llama|Mistral|Agent|"
    r"NVIDIA|NVDA|Micron|\bMU\b|AMD\b|TSMC|ASML|GPU|HBM|DRAM|semiconductor|chip|cuda|TPU|Etched|inference|model|"
    r"Federal Reserve|FOMC|interest rate|inflation|CPI|tariff|export control|Nasdaq|S&P|Dow\b|SOXL|quantum|"
    r"conjecture|theorem|millennium problem|birch and swinnerton|swinnerton-dyer|\bbsd\b|elliptic curve|"
    r"lean\s*4|formal verification|formal proof|compiler|programming language|\brattle\b|alphaxiv",
    re.I,
)

TOPIC_ENTITIES = [
    ("Anthropic / ANT", "Anthropic", re.compile(r"anthropic|\bANT\b", re.I)),
    ("OpenAI", "OpenAI", re.compile(r"openai|gpt-live|codex", re.I)),
    ("Gemini / Google", "Gemini", re.compile(r"gemini|deepmind|helium", re.I)),
    ("Nvidia / NVDA", "Nvidia", re.compile(r"nvidia|\bNVDA\b|英伟达", re.I)),
    ("Micron / MU", "Micron", re.compile(r"micron|\bMU\b|美光", re.I)),
    ("AMD / AVGO / TSM", "TSMC", re.compile(r"\bAMD\b|\bAVGO\b|Broadcom|\bTSM\b|TSMC|ASML|台积电|博通|阿斯麦", re.I)),
    ("DeepSeek", "DeepSeek", re.compile(r"deepseek", re.I)),
    ("美联储 / 宏观", "美联储", re.compile(r"federal reserve|fomc|powell|美联储|加息|降息|通胀|boj|japan", re.I)),
    ("中美主要股指", "沪深300", re.compile(r"nasdaq|s&p|dow\b|soxl|semiconductor|纳斯达克|标普|道琼斯|道指|半导体|上证|深证|沪深300|科创50|创业板|恒生", re.I)),
]

RESEARCH_IDS = {
    "semianalysis", "stratechery", "import_ai", "interconnects", "ahead_of_ai",
    "dwarkesh", "lilian_weng", "latent_space", "glassnode_research", "coinmetrics_sub",
    "arthur_hayes", "a16zcrypto",
}


EXTRA_PATTERNS = [(s["ticker"], re.compile(r"\b"+s["ticker"]+r"\b|"+s["aliases"], re.I))
                  for s in STOCKS if s.get("aliases")]
TICKER_PATTERNS.extend(EXTRA_PATTERNS)


def extract_tags(sid: str, title: str) -> list[int]:
    """Return ordered list of matching category indices (0=AI, 1=Chips/US, 2=Crypto, 3=Macro)."""
    if sid in {"codex_releases","claude_releases","cursor_updates","github_ai","arxiv_ai","ms_research","meituan_tech","ruanyf_weekly","hello_github","openai_math","anthropic_rattle","gh_lab_repos"}:
        return [0]
    if sid in {"bea_news", "fed_policy"}:
        return [3] if re.search("GDP|Gross Domestic|Personal Income|Trade in Goods|FOMC|monetary policy|interest rate", title, re.I) else []
    if sid == "sol_status":
        return [2] if is_major_crypto_news(title) else []
    if sid == "gh_changelog":
        return [0] if re.search("Copilot|agent|model|Claude|Codex", title, re.I) else []
    if sid == "fed_press":
        return [3] if FED_ALLOW.search(title) else []
    if sid == "bis_press":
        return [3] if re.search(r"central bank|monetary|interest rate|inflation|liquidity|stability|payment|CBDC|credit|Basel|policy|FX|bond|debt|report|speech|BIS", title, re.I) else []
    if sid == "hkex_en":
        return [3] if re.search(r"index|Hang Seng|HSTECH|ETF|IPO|listing|Connect|derivatives|futures|market|trading|settlement|clearing|rule|consult|data|China|HK|semiconductor|manufacturing|AI\b", title, re.I) else []
    if sid == "scmp_tech" and not SCMP_ALLOW.search(title):
        return []
    if sid == "chinanews_finance" and not CHINANEWS_ALLOW.search(title):
        return []
    if sid == "wscn_lives" and not WSCN_LIVE_ALLOW.search(title):
        return []

    tags: list[int] = []
    if AI.search(title):
        tags.append(0)
    if CHIPS.search(title) or any(p.search(title) for sym, p in EXTRA_PATTERNS):
        tags.append(1)
    if CRYPTO.search(title) and is_major_crypto_news(title):
        tags.append(2)
    if MACRO.search(title):
        tags.append(3)

    if sid.startswith("sec_") and 1 not in tags:
        tags.insert(0, 1)
    elif sid in ("nvidia_news", "amd_ir", "semianalysis", "semieng") and 1 not in tags:
        tags.insert(0, 1)
    elif sid in CRYPTO_SOURCE_IDS:
        return [2] if is_major_crypto_news(title) else []
    elif sid in ("openai_news", "google_ai_blog", "deepmind_blog", "anthropic_mirror", "anthropic_eng_mirror", "latent_space", "import_ai", "interconnects", "ahead_of_ai", "dwarkesh", "lilian_weng", "the_verge_ai") and 0 not in tags:
        tags.insert(0, 0)
    elif sid in ("wscn_articles", "cnbc_top", "marketwatch", "ft_tech", "stratechery", "cnbc_tech"):
        return tags[:3]
    elif sid in ("infoq_cn", "qbit", "simon_willison", "hf_blog", "coindesk", "techmeme"):
        return tags[:3]

    return tags[:3]


def extract_tickers(title: str, sid: str) -> list[str]:
    found: list[str] = []
    for sym, pat in TICKER_PATTERNS:
        if pat.search(title):
            found.append(sym)
    # Always attach ticker for SEC issuer filings
    sec_map = {"sec_"+s["ticker"].lower(): s["ticker"] for s in STOCKS}
    if sid in sec_map and sec_map[sid] not in found:
        found.insert(0, sec_map[sid])
    return found[:3]


def _source_kind(src: dict) -> str:
    sid = src["id"]
    if src.get("is_aggregator"):
        return "聚合"
    if src.get("is_mirror"):
        return "镜像"
    if sid.startswith("sec_"):
        return "监管"
    if sid in OFFICIAL_IDS:
        return "官方"
    if sid in RESEARCH_IDS:
        return "研究"
    return "媒体"


def _fetch_sec_json(src: dict, now: datetime) -> list[dict]:
    sid = src["id"]
    name = src["name"]
    cik = src["cik"]
    raw = fetch_raw_bytes(src["url"], CONFIG["user_agent"], 18)
    data = json.loads(raw.decode("utf-8"))
    rec = (data.get("filings") or {}).get("recent") or {}
    forms = rec.get("form") or []
    dates = rec.get("filingDate") or []
    accs = rec.get("accessionNumber") or []
    docs = rec.get("primaryDocument") or []
    company = name.replace("美国证监会 · ", "")
    cik_num = str(int(cik))
    rows: list[dict] = []
    accepted = rec.get("acceptanceDateTime") or []
    for form, fdate, acc, doc, stamp in zip(forms, dates, accs, docs, accepted):
        form_s = str(form).strip()
        if form_s not in SEC_FORM_LABELS or not stamp:
            continue
        try:
            ts = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                continue
            ts = ts.astimezone(CST)
        except ValueError:
            continue
        if not (now - timedelta(days=7) <= ts <= now):
            continue
        acc_clean = str(acc).replace("-", "")
        link = f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_clean}/{doc}" if doc else f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"
        zh_title = f"{company} 提交{SEC_FORM_LABELS[form_s]}"
        snippet = f"申报日期：{fdate}；表单：{form_s}；归档号：{acc}（SEC EDGAR 官方 JSON 披露）"
        tags = extract_tags(sid, zh_title)
        rows.append(
            {
                "id": sha256_text(link)[:16],
                "title": zh_title,
                "orig_title": f"{form_s} - {company} ({fdate})",
                "url": link,
                "source": sid,
                "source_name": name,
                "time": min(ts, now).isoformat(),
                "category": tags[0] if tags else 1,
                "tags": tags or [1],
                "tickers": extract_tickers(zh_title, sid),
                "kind": "监管",
                "summary": snippet,
                "raw_summary": snippet,
                "translated": True,
                "analysis": None,
                "also_reported_by": [],
                "max_items": int(src.get("max_items", 2)),
            }
        )
        if len(rows) >= 6:
            break
    return rows


def _fetch_wscn(src: dict, now: datetime) -> list[dict]:
    sid = src["id"]
    name = src["name"]
    raw = fetch_raw_bytes(src["url"], BROWSER_UA, 15)
    data = json.loads(raw.decode("utf-8"))
    if data.get("code") != 20000:
        raise ValueError(f"WSCN unexpected code {data.get('code')}")
    items = (data.get("data") or {}).get("items") or []
    rows: list[dict] = []
    for entry in items:
        it = entry.get("resource") if isinstance(entry, dict) and "resource" in entry else entry
        if not isinstance(it, dict):
            continue
        link = str(it.get("uri") or "").strip()
        if not link.startswith("https://"):
            continue
        ts_raw = it.get("display_time")
        if not ts_raw:
            continue
        ts = datetime.fromtimestamp(int(ts_raw), tz=CST)
        if not (now - timedelta(days=7) <= ts <= now + timedelta(minutes=10)):
            continue
        if sid == "wscn_lives":
            body = re.sub(r"<[^>]+>", "", str(it.get("content_text") or "")).strip()
            if len(body) < 16:
                continue
            title = (str(it.get("title") or "").strip() or body[:72] + ("…" if len(body) > 72 else ""))
            snippet = body[:180] + ("…" if len(body) > 180 else "")
        else:
            title = str(it.get("title") or "").strip()
            snippet = re.sub(r"<[^>]+>", "", str(it.get("content_short") or it.get("content_text") or "")).strip()[:180]
            if not title:
                continue
        if NOISE.search(title):
            continue
        tags = extract_tags(sid, f"{title} {snippet[:80]}")
        if not tags:
            continue
        rows.append(
            {
                "id": sha256_text(link)[:16],
                "title": title[:190],
                "orig_title": title[:220],
                "url": link,
                "source": sid,
                "source_name": name,
                "time": min(ts, now).isoformat(),
                "category": tags[0],
                "tags": tags,
                "tickers": extract_tickers(f"{title} {snippet[:80]}", sid),
                "kind": "媒体",
                "summary": snippet,
                "raw_summary": snippet[:400],
                "translated": True,
                "analysis": None,
                "also_reported_by": [],
                "max_items": int(src.get("max_items", 3)),
            }
        )
    return rows


def _fetch_gh_repos(src: dict, now: datetime) -> list[dict]:
    since = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    query = quote(f"org:openai org:anthropics created:>={since}")
    url = f"{src['url']}?q={query}&sort=stars&per_page=10"
    headers = {"User-Agent": BROWSER_UA, "Accept": "application/vnd.github+json"}
    gh_tok = os.getenv("GH_TOKEN", "").strip()
    if gh_tok:
        headers["Authorization"] = f"Bearer {gh_tok}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=16) as resp:
        raw = resp.read()
    return collect_discovery(src, raw, now)


def read_source(src: dict, now: datetime) -> tuple[dict, list[dict]]:
    sid = src["id"]
    name = src["name"]
    fmt = src.get("format", "rss")
    result = {"name": name, "id": sid, "status": "ok", "count": 0}
    try:
        if fmt == "hn_fallback":
            return result, []
        if fmt == "gh_repos":
            return result, _fetch_gh_repos(src, now)
        if fmt == "sec_json":
            return result, _fetch_sec_json(src, now)
        if fmt in ("wscn_articles", "wscn_lives"):
            return result, _fetch_wscn(src, now)

        # Keep polite contact UA for SEC; use browser UA for Substack/Glassnode/CN/FT/SCMP hosts.
        ua = CONFIG["user_agent"] if sid.startswith("sec_") else BROWSER_UA
        timeout = 25 if sid in ("import_ai", "ahead_of_ai", "dwarkesh", "arthur_hayes", "coinmetrics_sub", "latent_space") else 16
        try:
            raw = fetch_raw_bytes(src["url"], ua, timeout)
        except (urllib.error.URLError,TimeoutError) as exc:
            if getattr(exc, "code", 503) not in (408,500,502,503,504):
                raise
            time.sleep(2)
            raw = fetch_raw_bytes(src["url"], ua, timeout)
            result["retried"] = True
        if fmt in ("hf_papers","hf_models","antigravity"):
            return result, collect_discovery(src, raw, now)
        items = parse_feed_xml(
            raw,
            sid,
            name,
            int(src.get("tier", 2)),
            src.get("category", "general"),
            limit=35,
            is_aggregator=bool(src.get("is_aggregator", False)),
        )
    except Exception as exc:
        if isinstance(exc, urllib.error.HTTPError):
            result["error"] = "HTTP " + str(exc.code)
        print(f"{name} ({sid}) {type(exc).__name__}", result.get("error",""))
        result["status"] = "failed"
        return result, []

    kind = "研究" if sid=="arxiv_ai" else "官方" if sid in {"codex_releases","claude_releases","cursor_updates","github_ai","openai_math","anthropic_rattle","gh_lab_repos"} else _source_kind(src)
    rows = []
    for item in items:
        orig_title = item.title.strip()
        if sid in ("codex_releases","claude_releases","cursor_updates"):
            if re.search(r"alpha|nightly|prerelease|beta",orig_title,re.I):
                continue
            orig_title = name+" · "+orig_title
        elif sid in ("openai_math", "anthropic_rattle"):
            if re.match(r"^Merge pull request\b", orig_title, re.I):
                continue
            repo_label = "openai/math" if sid == "openai_math" else "anthropics/rattle"
            orig_title = f"{repo_label} · {orig_title}"
        if NOISE.search(orig_title) or re.search(r"杀疯了|听声就能修|favorite Installer|settlement from a|Lake Ontario|钱包私钥|助记词",orig_title,re.I):
            continue
        tags = extract_tags(sid, orig_title)
        try:
            link = urlsplit(item.link)
            date = re.match(r"^/(\d{4}/\d\d/\d\d)/", link.path)
            if sid == "meituan_tech" and item.published_cst == "unknown" and date:
                ts = datetime.strptime(date[1], "%Y/%m/%d").replace(tzinfo=CST)
            else:
                ts = datetime.strptime(item.published_cst, "%Y-%m-%d %H:%M CST").replace(tzinfo=CST)
        except ValueError:
            continue
        if (
            not tags
            or link.scheme not in ("https", "http")
            or not link.hostname
            or link.username
            or not now - timedelta(days={"hello_github": 45, "ruanyf_weekly": 14, "meituan_tech": 30}.get(sid, 7)) <= ts <= now + timedelta(minutes=15)
        ):
            continue
        raw_snippet = re.split(r"#欢迎|欢迎关注|本文来自", item.summary_full)[0].strip()
        if sid not in CN_SOURCE_IDS:
            snippet = " ".join(raw_snippet.split()[:28])
            snippet = snippet[:155] + ("…" if len(raw_snippet) > len(snippet) and snippet else "")
        else:
            snippet = raw_snippet[:150] + ("…" if len(raw_snippet) > 150 else "")
        is_zh = has_chinese(orig_title, 2)
        rows.append(
            {
                "id": sha256_text(item.link)[:16],
                "title": orig_title[:190],
                "orig_title": orig_title[:220],
                "url": item.link,
                "source": sid,
                "source_name": name,
                "time": min(ts, now).isoformat(),
                "category": tags[0],
                "tags": tags,
                "tickers": extract_tickers(orig_title, sid),
                "kind": kind,
                "summary": snippet,
                "raw_summary": raw_snippet[:1200],
                "revision": item.content_hash,
                "translated": is_zh,
                "analysis": None,
                "also_reported_by": [],
                "max_items": int(src.get("max_items", 3)),
            }
        )
    return result, rows


def _event_cluster_key(title: str) -> str | None:
    for cname, p1, p2 in EVENT_SIGNATURES:
        if p1.search(title) and p2.search(title):
            return cname
    return None


def _title_tokens(title: str) -> set[str]:
    low = title.lower()
    stop = {"the", "and", "for", "with", "that", "from", "says", "new", "how", "why", "into", "over", "after", "about", "what"}
    return {w for w in re.findall(r"[a-z0-9]{3,}", low) if w not in stop}


def _zh_bigrams(title: str) -> set[str]:
    zh_only = "".join(re.findall(r"[\u4e00-\u9fff]+", title))
    return {zh_only[i : i + 2] for i in range(len(zh_only) - 1)} if len(zh_only) >= 4 else set()


def cluster_duplicate_events(candidates: list[dict], now: datetime | None = None) -> list[dict]:
    """Deduplicate identical URLs/titles and merge bilingual cross-source coverage of the same event.

    Unmatched `lead_fallback` (Techmeme) items can keep at most 1 item strictly within the latest 24h.
    """
    priority_tiers = (
        (3, re.compile(r"\b(OpenAI|Anthropic|Claude|Gemini|DeepMind|DeepSeek|Nvidia|NVDA|Micron|AMD|TSMC|ASML)\b", re.I)),
        (2, re.compile(r"\b(Rattle|conjecture|BSD|theorem|programming language|formal verification|Lean\s*4|compiler)\b", re.I)),
        (1, re.compile(r"\b(release[sd]?|launch(?:es|ed)?|open[- ]source[sd]?|earnings|guidance|FOMC|tariff|export control)\b", re.I)),
    )
    def _fallback_score(title: str) -> int:
        return sum(w for w, pat in priority_tiers if pat.search(title))
    ordered = sorted(
        candidates,
        key=lambda r: (
            not (r.get("lead_only") or r.get("lead_fallback")),
            not r.get("lead_fallback"),
            _fallback_score(r["orig_title"]) if r.get("lead_fallback") else 0,
            KIND_PRIORITY.get(r["kind"], 0),
            r["time"],
        ),
        reverse=True,
    )
    kept: list[dict] = []
    seen_ids: set[str] = set()
    seen_norm_titles = {}
    concepts = {}
    sig_index: dict[str, dict] = {}
    counts: Counter[str] = Counter()
    fallback_counts: Counter[str] = Counter()
    ref_now = now or datetime.now(CST)

    for row in ordered:
        norm_title = re.sub(r"\W+", "", row["orig_title"].casefold())
        if row["id"] in seen_ids:
            continue

        matched_target = seen_norm_titles.get(norm_title)
        keys = tokens(row["orig_title"])
        row_ts = datetime.fromisoformat(row["time"])

        sig = _event_cluster_key(f"{row['source_name']} {row['orig_title']}")
        if sig and sig in sig_index:
            target = sig_index[sig]
            if abs((datetime.fromisoformat(target["time"]) - row_ts).total_seconds()) <= 48 * 3600:
                matched_target = target

        if matched_target is None:
            t_tokens = _title_tokens(row["orig_title"])
            t_bi = _zh_bigrams(row["orig_title"])
            for target in kept:
                if abs((datetime.fromisoformat(target["time"]) - row_ts).total_seconds()) > 24 * 3600:
                    continue
                if same_event(keys, concepts[target["id"]]):
                    matched_target = target
                    break
                if len(t_tokens) >= 4:
                    k_tokens = _title_tokens(target["orig_title"])
                    if len(k_tokens) >= 4:
                        union = len(t_tokens | k_tokens)
                        if union > 0 and len(t_tokens & k_tokens) / union >= 0.52:
                            matched_target = target
                            break
                if len(t_bi) >= 5:
                    k_bi = _zh_bigrams(target["orig_title"])
                    if len(k_bi) >= 5:
                        union = len(t_bi | k_bi)
                        if union > 0 and len(t_bi & k_bi) / union >= 0.48:
                            matched_target = target
                            break

        if matched_target is not None:
            src_label = row["source_name"]
            matched_target.setdefault("coverage",[]).append({
                "id": row["id"], "url":row["url"], "time":row["time"], "source":src_label,
                "title": row["orig_title"], "kind":row["kind"]})
            if src_label != matched_target["source_name"] and src_label not in matched_target["also_reported_by"]:
                matched_target["also_reported_by"].append(src_label)
            # Merge multi-category tags and tickers onto canonical card
            for tg in row.get("tags") or []:
                if tg not in matched_target["tags"]:
                    matched_target["tags"].append(tg)
            for tk in row.get("tickers") or []:
                if tk not in matched_target["tickers"] and len(matched_target["tickers"]) < 4:
                    matched_target["tickers"].append(tk)
            seen_ids.add(row["id"])
            seen_norm_titles[norm_title] = matched_target
            continue

        if row.get("lead_only"):
            continue
        if row.get("lead_fallback"):
            age_sec = (ref_now - row_ts).total_seconds()
            if age_sec > 24 * 3600 or fallback_counts[row["source"]] >= 1:
                continue
            fallback_counts[row["source"]] += 1
        elif counts[row["source"]] >= row["max_items"]:
            continue

        counts[row["source"]] += 1
        seen_ids.add(row["id"])
        seen_norm_titles[norm_title] = row
        concepts[row["id"]] = keys
        kept.append(row)
        if sig and sig not in sig_index:
            sig_index[sig] = row

    kept.sort(key=lambda r: r["time"], reverse=True)
    return kept


def _parse_iso_to_cst(ts_str: str, fallback: datetime) -> datetime:
    if not ts_str:
        return fallback
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CST)
        return dt.astimezone(CST)
    except ValueError:
        return fallback


def fetch_discussion_signals(now: datetime) -> tuple[list[dict], list[dict]]:
    """Fetch real HN Algolia and Lobsters trending signals (0 AI tokens)."""
    cutoff = int(time.time()) - 7 * 86400
    hn_by_id: dict[str, dict] = {}
    for hn_url in (
        "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30",
        f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>{cutoff},points>60&hitsPerPage=80",
    ):
        try:
            data = json.loads(fetch_raw_bytes(hn_url, BROWSER_UA, 12).decode("utf-8"))
        except Exception:
            continue
        for hit in data.get("hits", []):
            oid = str(hit.get("objectID") or "").strip()
            title = str(hit.get("title") or "").strip()
            if not oid or not title or oid in hn_by_id:
                continue
            points = int(hit.get("points") or 0)
            comments = int(hit.get("num_comments") or 0)
            if points <= 0 and comments <= 0:
                continue
            art = str(hit.get("url") or "").strip()
            created = _parse_iso_to_cst(str(hit.get("created_at") or ""), now)
            hn_by_id[oid] = {
                "platform": "HN",
                "title": title,
                "url": art or f"https://news.ycombinator.com/item?id={oid}",
                "article_url": normalize_url(art) if art else "",
                "comments_url": f"https://news.ycombinator.com/item?id={oid}",
                "points": points,
                "comments": comments,
                "time": created.isoformat(timespec="minutes"),
                "age_hours": max(0.0, (now - created).total_seconds() / 3600),
                "tokens": _title_tokens(title),
                "sig": _event_cluster_key(title),
                "matched": False,
            }

    lobsters: list[dict] = []
    try:
        lb_data = json.loads(fetch_raw_bytes("https://lobste.rs/hottest.json", BROWSER_UA, 12).decode("utf-8"))
        if isinstance(lb_data, list):
            for it in lb_data[:30]:
                title = str(it.get("title") or "").strip()
                if not title:
                    continue
                score = int(it.get("score") or 0)
                comments = int(it.get("comment_count") or 0)
                art = str(it.get("url") or "").strip()
                discuss = str(it.get("short_id_url") or "").strip()
                created = _parse_iso_to_cst(str(it.get("created_at") or ""), now)
                lobsters.append(
                    {
                        "platform": "Lobsters",
                        "title": title,
                        "url": art or discuss,
                        "article_url": normalize_url(art) if art else "",
                        "comments_url": discuss,
                        "points": score,
                        "comments": comments,
                        "time": created.isoformat(timespec="minutes"),
                        "age_hours": max(0.0, (now - created).total_seconds() / 3600),
                        "tokens": _title_tokens(title),
                        "sig": _event_cluster_key(title),
                        "tags": [str(t) for t in (it.get("tags") or [])[:4]],
                        "matched": False,
                    }
                )
    except Exception:
        pass

    return list(hn_by_id.values()), lobsters


def _match_signal(row: dict, signals: list[dict]) -> dict | None:
    norm_url = normalize_url(row["url"])
    orig_title = row.get("orig_title") or row["title"]
    r_sig = _event_cluster_key(f"{row.get('source_name', '')} {orig_title}")
    r_tokens = _title_tokens(orig_title)
    for sig in signals:
        if sig["article_url"] and sig["article_url"] == norm_url:
            return sig
        if r_sig and sig["sig"] == r_sig:
            return sig
        if len(r_tokens) >= 3 and len(sig["tokens"]) >= 3:
            union = len(r_tokens | sig["tokens"])
            if union > 0 and len(r_tokens & sig["tokens"]) / union >= 0.48:
                return sig
    return None


def attach_hot_scores(
    rows: list[dict],
    now: datetime,
    hn_signals: list[dict],
    lobsters_signals: list[dict],
) -> tuple[list[str], list[dict]]:
    for r in rows:
        orig_title = r.get("orig_title") or r["title"]
        sources_count = 1 + len(r.get("also_reported_by") or [])
        matched_hn = _match_signal(r, hn_signals)
        matched_lb = _match_signal(r, lobsters_signals)
        if matched_hn:
            matched_hn["matched"] = True
        if matched_lb:
            matched_lb["matched"] = True

        age_hours = max(0.0, (now - datetime.fromisoformat(r["time"])).total_seconds() / 3600)
        reasons: list[str] = []

        comm_eng = 0.0
        if matched_hn:
            pts, cmts = matched_hn["points"], matched_hn["comments"]
            comm_eng += math.log10(max(1.0, pts + 2.0 * cmts)) * 16.0
            reasons.append(f"HN {pts} 赞 · {cmts} 评")
        if matched_lb:
            pts, cmts = matched_lb["points"], matched_lb["comments"]
            comm_eng += math.log10(max(1.0, pts * 2.5 + cmts * 3.0)) * 10.0
            reasons.append(f"Lobsters {pts} 赞 · {cmts} 评")

        corrob = (sources_count - 1) * 19.0
        if sources_count > 1:
            reasons.append(f"{sources_count} 家信源同步")

        authority = 0.0
        if r["kind"] in ("官方", "监管", "研究"):
            authority += 7.0
            reasons.append(f"{r['kind']}一手" if r["kind"] != "研究" else "机构/学者深度")
        if r.get("tickers"):
            authority += 5.0

        recency_24h = max(0.0, 26.0 - age_hours * 0.72) if age_hours <= 48 else 0.0
        recency_7d = max(0.0, 12.0 - age_hours * 0.06)
        raw_24h = (comm_eng + corrob) * (1.0 if age_hours <= 30 else 0.55) + authority + recency_24h
        raw_7d = comm_eng * 1.15 + corrob * 1.05 + authority + recency_7d

        has_signal = bool(matched_hn or matched_lb or sources_count >= 2)
        if age_hours <= 24:
            reasons.append("近 24 小时")

        hot_obj: dict = {
            "score": round(min(100.0, raw_24h), 1),
            "score_24h": round(min(100.0, raw_24h), 1),
            "score_7d": round(min(100.0, raw_7d), 1),
            "sources_count": sources_count,
            "has_signal": has_signal,
            "reasons": reasons or ["时效排序"],
        }
        if matched_hn:
            hot_obj["hn_points"] = matched_hn["points"]
            hot_obj["hn_comments"] = matched_hn["comments"]
            if matched_hn["comments_url"]:
                hot_obj["hn_url"] = matched_hn["comments_url"]
        if matched_lb:
            hot_obj["lb_points"] = matched_lb["points"]
            hot_obj["lb_comments"] = matched_lb["comments"]
            if matched_lb["comments_url"]:
                hot_obj["lb_url"] = matched_lb["comments_url"]
        r["hot"] = hot_obj

    by_hot = sorted(rows, key=lambda x: (int(x["hot"]["has_signal"]), x["hot"]["score_24h"], x["time"]), reverse=True)
    hot_ids = [x["id"] for x in by_hot[:20]]

    ext_candidates = []
    for sig in hn_signals + lobsters_signals:
        tag_text = " ".join(sig.get("tags") or [])
        if not EXTERNAL_RELEVANT.search(f"{sig['title']} {tag_text}"):
            continue
        engagement = sig["points"] + 2 * sig["comments"]
        if sig["platform"] == "Lobsters":
            engagement *= 3
        ext_candidates.append((engagement, sig))
    ext_candidates.sort(key=lambda pair: (pair[0], pair[1]["time"]), reverse=True)
    external_hot: list[dict] = []
    seen_ext: set[str] = set()
    for _, sig in ext_candidates:
        key = sig["article_url"] or sig["title"].lower()
        if key in seen_ext:
            continue
        seen_ext.add(key)
        external_hot.append(
            {
                "platform": sig["platform"],
                "title": sig["title"],
                "url": sig["url"],
                "discuss_url": sig["comments_url"],
                "points": sig["points"],
                "comments": sig["comments"],
                "time": sig["time"],
                "matched": bool(sig["matched"]),
            }
        )
        if len(external_hot) >= 24:
            break

    return hot_ids, external_hot


def build_hn_fallback_rows(
    existing_rows: list[dict],
    hn_signals: list[dict],
    limit: int = 2,
    min_points: int = 200,
    max_age_hours: float = 48.0,
) -> list[dict]:
    """Promote up to `limit` high-signal unmatched HN threads as aggregator clues (never picks)."""
    existing_urls = {normalize_url(r["url"]) for r in existing_rows}
    existing_tokens = [_title_tokens(r.get("orig_title") or r["title"]) for r in existing_rows]
    cands = []
    for sig in hn_signals:
        if sig.get("matched") or sig.get("points", 0) < min_points or sig.get("age_hours", 999) > max_age_hours:
            continue
        title = sig["title"]
        if not EXTERNAL_RELEVANT.search(title) or NOISE.search(title):
            continue
        # Skip meta/rant posts like Ask HN or Twitter rants so fallback captures concrete releases/research.
        if re.match(r"^(Ask|Tell)\s+HN\b", title, re.I) or "twitter.com/" in sig["url"] or "x.com/" in sig["url"]:
            continue
        if sig["article_url"] and sig["article_url"] in existing_urls:
            continue
        toks = sig["tokens"]
        if len(toks) >= 3 and any(len(kt) >= 3 and len(toks & kt) / len(toks | kt) >= 0.45 for kt in existing_tokens):
            continue
        cands.append(((sig["points"] + 2 * sig["comments"]) / (1.0 + sig.get("age_hours", 0.0) / 12.0), sig))
    cands.sort(key=lambda p: (p[0], p[1]["time"]), reverse=True)
    out = []
    for _, sig in cands[:limit]:
        tags = extract_tags("hn_top", sig["title"]) or [0]
        ts = _parse_iso_to_cst(sig["time"], datetime.now(CST))
        out.append(
            {
                "id": sha256_text(sig["url"])[:16],
                "title": sig["title"][:190],
                "orig_title": sig["title"][:220],
                "url": sig["url"],
                "source": "hn_top",
                "source_name": "Hacker News 高赞线索",
                "time": ts.isoformat(),
                "category": tags[0],
                "tags": tags,
                "tickers": extract_tickers(sig["title"], "hn_top"),
                "kind": "聚合",
                "summary": f"HN 讨论 {sig['points']} 赞 · {sig['comments']} 评；聚合线索，请核对原文或官方发布。",
                "raw_summary": f"Hacker News {sig['points']} points, {sig['comments']} comments. {sig['title']}",
                "revision": sha256_text(sig["title"]),
                "translated": False,
                "analysis": None,
                "also_reported_by": [],
                "max_items": limit,
                "hot": {
                    "score": round(min(100.0, math.log10(max(1.0, sig["points"] + 2 * sig["comments"])) * 16.0 + 18.0), 1),
                    "score_24h": round(min(100.0, math.log10(max(1.0, sig["points"] + 2 * sig["comments"])) * 16.0 + 18.0), 1),
                    "score_7d": round(min(100.0, math.log10(max(1.0, sig["points"] + 2 * sig["comments"])) * 16.0 + 14.0), 1),
                    "sources_count": 1,
                    "has_signal": True,
                    "reasons": [f"HN {sig['points']} 赞 · {sig['comments']} 评", "高赞聚合兜底"],
                    "hn_points": sig["points"],
                    "hn_comments": sig["comments"],
                    "hn_url": sig["comments_url"],
                },
            }
        )
        sig["matched"] = True
    return out


def select_external_hot_top(external_hot: list[dict], limit: int = 12) -> list[dict]:
    """Filter for Chinese-translated titles FIRST, then cap at `limit` so #11+ backfill cleanly."""
    translated_only = [x for x in external_hot if has_chinese(x.get("title_zh") or x["title"])]
    return translated_only[:limit]


def build_hot_topics(rows: list[dict]) -> list[dict]:
    results: list[dict] = []
    for label, query, pat in TOPIC_ENTITIES:
        matched = [r for r in rows if pat.search(f"{r.get('title', '')} {r.get('orig_title', '')}")]
        if len(matched) < 2:
            continue
        results.append(
            {
                "label": label,
                "query": query,
                "count": len(matched),
                "sources": len({r["source"] for r in matched}),
            }
        )
    results.sort(key=lambda x: (x["count"], x["sources"]), reverse=True)
    return results[:10]


def export_daily_archive(public_rows: list[dict], archive_dir: Path) -> list[dict]:
    archive_dir.mkdir(parents=True, exist_ok=True)
    index = archive_dir / "index.json"
    if index.exists():
        for entry in json.loads(index.read_text())["dates"]:
            fp = archive_dir / (entry["date"]+".json")
            if not fp.is_file():
                raise ValueError("Missing indexed archive "+entry["date"])
            if entry.get("version") and hashlib.sha256(fp.read_bytes()).hexdigest()[:16] != entry["version"]:
                raise ValueError("Archive hash mismatch "+entry["date"])
    by_day: dict[str, list[dict]] = defaultdict(list)
    for row in public_rows:
        day = datetime.fromisoformat(row["time"]).date().isoformat()
        if not row.get("id") or not row["time"].startswith(day):
            raise ValueError("Invalid archive row")
        by_day[day].append(row)

    for day, new_rows in by_day.items():
        day_file = archive_dir / f"{day}.json"
        existing: dict[str, dict] = {}
        if day_file.is_file():
            old_payload = json.loads(day_file.read_text(encoding="utf-8"))
            if old_payload["date"] != day or len(old_payload["stories"]) != old_payload["count"]:
                raise ValueError(f"Invalid archive for {day}")
            for old_row in old_payload["stories"]:
                rid = old_row["id"]
                if not rid or rid in existing or old_row["time"][:10] != day:
                    raise ValueError(f"Invalid record for {day}")
                existing[rid] = old_row
        for row in new_rows:
            rid = row["id"]
            prev = existing.get(rid)
            if prev and "event_id" not in row:
                row = {**row, **{k:prev[k] for k in ("event_id","first_report","timeline") if k in prev}}
            if prev and (prev.get("revision"),prev.get("summary"),prev.get("title"),prev.get("analysis")) != (row.get("revision"),row.get("summary"),row.get("title"),row.get("analysis")):
                save_version(archive_dir, prev)
            if prev and prev.get("revision") == row.get("revision") and prev.get("evidence_revision") == row.get("evidence_revision") and prev.get("analysis") and not row.get("analysis"):
                merged = dict(row)
                merged["title"] = prev.get("title", row["title"])
                merged["summary"] = prev.get("summary", row["summary"])
                merged["translated"] = prev.get("translated", row.get("translated"))
                merged["analysis"] = prev["analysis"]
                existing[rid] = merged
            else:
                existing[rid] = row
        merged_rows = sorted(existing.values(), key=lambda x: x.get("time", ""), reverse=True)
        write_json(day_file, {"date": day, "count": len(merged_rows), "stories": merged_rows})

    backfill_events(archive_dir)
    dates_list = []
    for fp in sorted(archive_dir.glob("????-??-??.json"), reverse=True):
        raw = fp.read_bytes()
        payload = json.loads(raw)
        records = payload["stories"]
        if payload["date"] != fp.stem or payload["count"] != len(records):
            raise ValueError(f"Invalid archive index entry {fp.stem}")
        dates_list.append({"date": fp.stem, "count": len(records),
                           "readable": sum(bool(x.get("translated")) for x in records),
                           "version": hashlib.sha256(raw).hexdigest()[:16]})
    archive_indexes(archive_dir, dates_list)
    write_json(archive_dir / "index.json", {
        "updated": datetime.now(CST).isoformat(timespec="seconds"),
        "events_version": 1, "earliest": dates_list[-1]["date"] if dates_list else "", "dates": dates_list})
    return dates_list


ENGINEERING = re.compile(r"agent|inferenc|token|LLM|模型|智能体|推理|编程|AI coding|LongCat", re.I)
DISTRACTION = re.compile(r"\b(movie|film|celebrity|giveaway|internship)\b|招聘|电影|八卦|无人机配送|年度盘点|科协成立|会议速记|实习岗位", re.I)
CHAIN = CRYPTO_MAJOR
POLICY = re.compile(r"FOMC|monetary policy|interest rate|inflation|balance sheet|discount rate|liquidity|economic projections|Beige Book", re.I)
MARKETS = re.compile(r"earnings|guidance|capex|revenue|outlook|盈利|财报|营收|资本开支|业绩|指引|出口管制|CPI|PCE|FOMC|非农|降息|加息|降准|利率|美债|通胀|美联储|上证|深证|恒生|创业板指|科创50|沪深300|道指|标普|纳指", re.I)


def relevant(row, mode):
    title, sid = row["orig_title"], row["source"]
    if DISTRACTION.search(title) or title.startswith(("4 - ", "4/A - ")):
        return False
    # Drop promos, generic buyer guides and paywall taglines before per-source caps.
    if re.search(r"供应商评估|座舱助手|Sharp Tech on Video|sponsored by|报名参会|限时优惠|year in review|年度研究回顾", title, re.I):
        return False
    if sid == "wscn_articles" and len(row.get("raw_summary", "").strip()) < 18:
        return False
    if mode == "weekly" and re.search(r"\binterview\b|专访", title, re.I):
        if len(row.get("raw_summary", "").strip()) < 180:
            return False
    if sid == "github_ai" and not re.search(r"Copilot|agents?|\bAI\b|LLM|models?", title, re.I):
        return False
    if sid in {"nvidia_news", "ft_tech", "cnbc_tech"} and re.search(
            r"^(what should|what.s next|how to|why you should)\b", title, re.I):
        # A price-only teaser cannot explain a policy hearing or product decision.
        if not re.search(r"guidance|forecast|export control|revenue|HBM|earnings|capex", row.get("raw_summary", ""), re.I):
            return False
    if mode == "trial":
        return bool(ENGINEERING.search(title))
    if sid == "fed_press":
        return bool(POLICY.search(title))
    if sid == "bis_press":
        return bool(re.search(r"central bank|monetary|interest rate|inflation|liquidity|stability|CBDC|Basel|credit|FX|debt|policy", title, re.I))
    if sid == "hkex_en":
        return bool(re.search(r"index|ETF|IPO|listing|Connect|futures|derivatives|trading|clearing|rule|consult|manufacturing|tech", title, re.I))
    if sid == "semieng":
        return bool(re.search(r"HBM|DRAM|NAND|foundry|lithography|packaging|EUV|chiplet|TSMC|ASML|Nvidia|AMD|Micron|Intel|AI\s+chip|data center|inference|memory|node|2nm|3nm|wafer|photonics", title, re.I))
    if sid in CRYPTO_SOURCE_IDS:
        return is_major_crypto_news(title)
    if CRYPTO.search(title) and CRYPTO_NOISE.search(title) and not (AI.search(title) or CHIPS.search(title)):
        return False
    if CRYPTO.search(title) and not (AI.search(title) or CHIPS.search(title) or MACRO.search(title)):
        return is_major_crypto_news(title)
    if mode in ("weekly", "focused"):
        if sid in {"ft_tech", "cnbc_tech", "wscn_articles"}:
            return bool(CHIPS.search(title) or MARKETS.search(title) or
                        (AI.search(title) and re.search(r"发布|定价|限制|训练|开源|模型|融资|launch|release|pricing|training|regulat", title, re.I)))
        return bool(AI.search(title) or ENGINEERING.search(title) or CHIPS.search(title)
                    or (CRYPTO.search(title) and is_major_crypto_news(title)) or MARKETS.search(title))
    return True


def publish_months(archive, target, dates):
    """Pin the readable monthly indexes to the same release as the website."""
    target.mkdir(exist_ok=True)
    files = {}
    for month in sorted({entry["date"][:7] for entry in dates}):
        source = archive / "months" / (month+".json")
        if not source.exists() and not any(x["readable"] for x in dates if x["date"].startswith(month)):
            continue
        data = source.read_bytes()
        name = month + "." + hashlib.sha256(data).hexdigest()[:16] + ".json"
        (target / name).write_bytes(data)
        files[month] = name
    for old in target.glob("????-??.*.json"):
        if old.name not in files.values():
            old.unlink()
    return files


def main() -> None:
    now = datetime.now(CST)
    sources = [s for s in CONFIG["sources"] if s.get("enabled", True)
               and (s.get("mode") != "weekly" or now.weekday() == 6)]
    reading = []

    states, candidates = [], []
    def collect(source):
        if source["format"] == "sec_json":
            time.sleep(0.2)
        return read_source(source, now)
    with ThreadPoolExecutor(8) as pool, ThreadPoolExecutor(1) as sec_pool:
        jobs = [(sec_pool if src["format"] == "sec_json" else pool).submit(collect, src) for src in sources]
        for src, job in zip(sources, jobs):
            state, batch = job.result()
            mode = src.get("mode", "core")
            state["mode"] = mode
            states.append(state)
            if mode == "reading":
                for row in sorted(batch, key=lambda x: x["time"], reverse=True):
                    link = urlsplit(row["url"])
                    host = urlsplit(src["url"]).hostname
                    if link.scheme in ("http", "https") and link.hostname == host:
                        if src["id"] == "ruanyf_weekly" and "/weekly-issue-" not in link.path:
                            continue
                        reading.append(dict(title=src["name"], url=link._replace(scheme="https").geturl()))
                        break
                continue
            batch = [row for row in batch if relevant(row, mode)]
            if mode == "trial":
                print("Trial", src["id"], "matches", len(batch))
                continue
            if mode == "lead":
                for row in batch:
                    row["lead_only"] = True
            elif mode == "lead_fallback":
                for row in batch:
                    row["lead_fallback"] = True
            elif mode == "signal_fallback":
                continue
            if mode == "weekly":
                batch = batch[:1]
            candidates.extend(batch)

    rows = cluster_duplicate_events(candidates, now)
    if not rows:
        raise SystemExit("No usable news. Keeping last deployment.")

    hn_signals, lobsters_signals = fetch_discussion_signals(now)
    # Attach initial hot signals before promoting unmatched high-engagement HN clues.
    hot_ids, external_hot = attach_hot_scores(rows, now, hn_signals, lobsters_signals)
    hn_limit = next((s["max_items"] for s in sources if s["id"] == "hn_top"), 0)
    hn_clues = build_hn_fallback_rows(rows, hn_signals, limit=hn_limit, min_points=200, max_age_hours=48.0)
    if hn_clues:
        rows.extend(hn_clues)

    archive_out = Path(os.getenv("ARCHIVE_OUT", str(ROOT / "reports" / "live" / "archive")))
    link_events(rows, archive_out, now)
    last = history(archive_out.parent)
    if last:
        previous = json.loads((archive_out.parent/"editions"/(last[0]+".json")).read_text())
        known = {r["id"]:r.get("revision") for r in previous["stories"]}
        for r in rows:
            if r["id"] in known and known[r["id"]] == r.get("revision",sha256_text(r["orig_title"]+"\n"+r["raw_summary"])):
                r["carried"] = True
    cap = os.getenv("GEMINI_MAX_LIVE_CALLS", "0")
    router = PublicModels()
    top = prepare(rows, now, CONFIG["user_agent"], int(cap) if cap.isdigit() else 0, router)
    if not top:
        raise SystemExit("No evidence-backed Chinese picks. Keeping last deployment.")
    pick_ids = [r["id"] for r in top]
    pending = len(rows)
    rows = [r for r in rows if r.get("translated") and has_chinese(r["title"])]
    pending -= len(rows)
    # Collect authorized site-only items after all story analysis and translation.
    jin10 = integrate_jin10(rows, states, now, extract_tags, extract_tickers)
    if jin10:
        fresh, indicators, calendar_ok = jin10
        link_events(fresh,archive_out,now)
        attach_hot_scores(fresh, now, [], [])
        rows.extend(fresh)
        rows.sort(key=lambda r:r["time"],reverse=True)
    counts = Counter(r["source"] for r in rows)
    for row in rows:
        if not has_chinese(row["summary"]):
            row["summary"] = "详见来源原文。"
    for state in states:
        state["count"] = counts[state["id"]]
    # Recompute hot IDs over visible Chinese rows only.
    by_hot = sorted(rows, key=lambda x: (int(x["hot"]["has_signal"]), x["hot"]["score_24h"], x["time"]), reverse=True)
    hot_ids = [x["id"] for x in by_hot[:20]]
    hot_topics = build_hot_topics(rows)
    projects = trending(router)
    projects["reading"] = reading
    product_cache = products.refresh(archive_out, now)
    notes = products.release_notes(product_cache)
    translate_external_hot(external_hot + notes, persist_cache=True, router=router)
    external_hot = select_external_hot_top(external_hot, limit=12)
    market = fetch_market_snapshot()
    agenda = calendar(datetime.now(CST))
    overview = speed_read(top, market)
    if jin10:
        agenda["indicators"] = indicators
        if not calendar_ok:
            agenda["missing"].append("金十数据")
        for section in overview["sections"]:
            matching = [r for r in fresh if r["category"]==section["category"]
                        and now-datetime.fromisoformat(r["time"])<timedelta(hours=24)]
            if matching:
                focus = re.compile(r"OpenAI|Anthropic|DeepSeek|英伟达|HBM|出口管制|美光|台积电|美联储|央行|通胀|非农|利率|上证|恒生|标普|纳指|道指",re.I)
                matching.sort(key=lambda r:(bool(focus.search(r["title"])),r["time"]),reverse=True)
                section["updates"] = [r["id"] for r in matching[:max(1, 3-len(section["ids"]))]]
    if not agenda["events"] and agenda["missing"]:
        print("Calendar incomplete")

    enrich(rows,archive_out,now)
    public_rows = []
    for r in rows:
        item = {k: v for k, v in r.items() if k not in ("raw_summary", "max_items", "source_name")}
        if item.get("orig_title") == item.get("title"):
            item.pop("orig_title", None)
        if not item.get("also_reported_by"):
            item.pop("also_reported_by", None)
        if not item.get("tickers"):
            item.pop("tickers", None)
        public_rows.append(item)

    archive_dates = export_daily_archive(public_rows, archive_out)

    market_out_env = os.getenv("MARKET_OUT", "").strip()
    if market_out_env and (market.get("items") or market.get("fear_greed")):
        mp = Path(market_out_env)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(market, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    social = social_hot.build(archive_out, now, public_rows, router)
    print("Public AI requests", router.calls, "DeepSeek requests", router.paid_calls)
    logs_path = archive_out / "health.json"
    logs = json.loads(logs_path.read_text()) if logs_path.exists() else []
    logs.append({"at":now.isoformat(timespec="seconds"),"failed":[s["id"] for s in states if s["status"]=="failed"],
                 "calls":router.calls,"paid":router.paid_calls,"visible":len(rows)})
    logs = logs[-168:]
    write_json(logs_path,logs)
    OUT.mkdir(parents=True, exist_ok=True)
    for filename in ("pulse.css", "pulse.js"):
        shutil.copyfile(ROOT / "web" / filename, OUT / filename)
    css_ver = hashlib.sha256((OUT / "pulse.css").read_bytes()).hexdigest()[:8]
    js_ver = hashlib.sha256((OUT / "pulse.js").read_bytes()).hexdigest()[:8]
    ui_ver = hashlib.sha256((css_ver + js_ver).encode("ascii")).hexdigest()[:8]
    products_payload = json.dumps(
        products.build_products(archive_out, now, product_cache, notes),
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    (OUT / "products.json").write_text(products_payload, encoding="utf-8")
    products_ver = hashlib.sha256(products_payload.encode("utf-8")).hexdigest()[:8]

    data = {
        "health_history":logs[-24:],
        "usage": {"requests":router.calls,"paid":router.paid_calls,"candidates":len(candidates)+(len(fresh) if jin10 else 0),"visible":len(public_rows),
                  "analyzed":sum(bool(r.get("analysis")) for r in public_rows)},
        "market_history": market_history(archive_out, market),
        "editions": history(archive_out.parent),
        "changes": compare_edition(archive_out.parent, top),
        "slot": os.getenv("BRIEF_SLOT", ""),
        "generated": now.isoformat(timespec="seconds"),
        "ui_version": ui_ver,
        "products_version": products_ver,
        "sources": states,
        "categories": TOPICS,
        "market": market,
        "projects": projects,
        "overview": overview,
        "calendar": agenda,
        "pending": pending,
        "stories": public_rows,
        "picks": pick_ids,
        "hot_ids": hot_ids,
        "hot_topics": hot_topics,
        "external_hot": external_hot,
        "social": social,
        "archive_dates": archive_dates,
    }
    data["archive_months"] = publish_months(archive_out, OUT / "months", archive_dates)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (OUT / "feed.json").write_text(payload, encoding="utf-8")
    feed_js = "window.PULSE=" + payload + ";\n"
    (OUT / "feed.js").write_text(feed_js, encoding="utf-8")

    feed_ver = hashlib.sha256(feed_js.encode("utf-8")).hexdigest()[:8]
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    index_html = (
        index_html.replace('href="pulse.css"', f'href="pulse.css?v={css_ver}"')
        .replace('src="feed.js"', f'src="feed.js?v={feed_ver}"')
        .replace('src="pulse.js"', f'src="pulse.js?v={js_ver}"')
    )
    (OUT / "index.html").write_text(index_html, encoding="utf-8")

    analyzed_count = sum(1 for r in public_rows if r.get("analysis"))
    print(
        f"{len(public_rows)} clustered items (from {len(candidates)} candidates), {analyzed_count} with AI analysis "
        f"{pending} pending translation, "
        f"hn={len(hn_signals)}, lobsters={len(lobsters_signals)}, ext_hot={len(external_hot)}, "
        f"topics={len(hot_topics)}, market={len(market['items'])}, "
        f"failed {[s['id'] for s in states if s['status'] == 'failed']}"
    )


if __name__ == "__main__":
    main()
