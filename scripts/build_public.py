"""Build the all-Chinese public Pulse site from curated high-signal feeds,
cross-source event clustering, zero-token market snapshots, and AI analysis cache.

No local account data, private positions, or secrets are ever included.
"""

from __future__ import annotations

import hashlib
import html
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
from urllib.parse import urlsplit

from analyze_public import apply_cached_or_live_analyses, has_chinese
from common import CST, fetch_raw_bytes, load_json, normalize_url, parse_feed_xml, sha256_text
from market_snapshot import fetch_market_snapshot

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports/live/pages"
CONFIG = load_json(ROOT / "config/sources.json")

CN_SOURCE_IDS = {"ithome", "qbit", "infoq_cn", "solidot", "panews", "ftchinese", "leiphone"}

TOPICS = ["AI 科技", "芯片与美股", "加密市场", "宏观经济"]

CHIPS = re.compile(
    r"NVIDIA|Micron|NVDA|HBM|DRAM|GPU|AMD\b|AVGO|Broadcom|TSMC|ASML|NASDAQ|S&P 500|SOXL|SOX\b|Etched|"
    r"semiconductor|chipmaker|memory chip|data center|英伟达|半导体|美光|台积电|芯片|纳斯达克|标普|科创50|算力|晶圆|光刻",
    re.I,
)
CRYPTO = re.compile(
    r"bitcoin|ethereum|solana|\b(BTC|ETH|SOL|USDT|USDC|ETF|ether)\b|crypto|aave|uniswap|defi|stablecoin|"
    r"blockchain|比特币|以太坊|稳定币|加密货币|区块链|爆仓|链上|巨鲸|加密",
    re.I,
)
AI = re.compile(
    r"GPT|Claude|Anthropic|\bANT\b|OpenAI|DeepMind|Gemini|Codex|\bAgent\b|DeepSeek|MiniMax|Qwen|\bMuse\b|"
    r"Llama|Mistral|LLM|AI model|AI 模型|大模型|开源模型|人工智能|机器学习|AI 编程|智能体|推理模型|语言模型|多模态|算力",
    re.I,
)
MACRO = re.compile(
    r"美联储|央行|降息|加息|利率|通胀|非农|CPI|PCE|FOMC|恒生科技|沪深300|创业板指|科创50|A股|港股|国债|关税|出口管制|"
    r"Federal Reserve|interest rate|inflation|payroll|treasury|tariff|export control|Bank of Japan|ECB|stock market|S&P|Nasdaq|Dow\b|Fed\b",
    re.I,
)

FED_ALLOW = re.compile(
    r"FOMC|monetary policy|interest rate|inflation|balance sheet|discount rate|liquidity|stress test|"
    r"Chair Powell|Powell|speech|testimony|economic projections|Beige Book|reserve|capital requirement",
    re.I,
)

NOISE = re.compile(
    r"低过\s*11\.11|元\s*/\s*月|领券|大促|特惠|限时补贴|最会买|好价|"
    r"金毛犬|喂鸡|毁掉我|比《GTA》还魔幻|"
    r"what happened in crypto today|^Live updates:|Crypto for Advisors|year in summary|"
    r"PerfectTed|small wealth firm|Market beyond your means|Global post-election report|"
    r"Arabic ASR|Memo Series|robot arm from an 8 GB|"
    r"enforcement action|Heritage State Bank|Peoples-Marion|consent order",
    re.I,
)

SEC_TITLES_ZH = [
    (r"^8-K\b", "重大事项临时报告（Form 8-K）"),
    (r"^10-Q\b", "季度财务报告（Form 10-Q）"),
    (r"^10-K\b", "年度财务报告（Form 10-K）"),
    (r"^S-1\b", "上市注册声明（Form S-1）"),
    (r"^424B\d*\b", "招股书补充文件（424B）"),
    (r"^6-K\b", "外国发行人临时报告（Form 6-K）"),
    (r"^4\s*-\s*Statement of changes", "高管/大股东持股变动申报（Form 4）"),
]

# High-precision event cluster signatures for bilingual cross-source deduplication.
EVENT_SIGNATURES = [
    ("anthropic_pretraining_block", re.compile(r"anthropic|claude", re.I), re.compile(r"pretraining|预训练|opus", re.I)),
    ("openai_etched_kernel", re.compile(r"openai", re.I), re.compile(r"etched|kimi-k3", re.I)),
    ("openai_codex_oversight", re.compile(r"openai|codex", re.I), re.compile(r"oversight|43%|16x|监督", re.I)),
    ("meta_muse_glimmer", re.compile(r"meta", re.I), re.compile(r"glimmer|32gb|1\.5", re.I)),
    ("google_gemini_helium", re.compile(r"google|gemini|谷歌", re.I), re.compile(r"helium", re.I)),
    ("btc_waystone_quantum", re.compile(r"bitcoin|btc|比特币", re.I), re.compile(r"waystone", re.I)),
    ("boj_rate_btc", re.compile(r"japan|boj|日本", re.I), re.compile(r"rate|加息|1\.5%", re.I)),
    ("openai_gpt_live_12", re.compile(r"gpt-live-1\.2", re.I), re.compile(r"video|duplex|视频|全双工|打电话", re.I)),
    ("base_quantum_coalition", re.compile(r"\bbase\b", re.I), re.compile(r"quantum|量子", re.I)),
    ("anthropic_2t_mcap", re.compile(r"anthropic|\bant\b", re.I), re.compile(r"2t|2\s*万亿|2\s*trillion|12\.78%", re.I)),
]

KIND_PRIORITY = {"监管": 4, "官方": 3, "媒体": 2, "聚合": 1}


def topic(sid: str, title: str) -> int | None:
    if sid == "fed_press":
        return 3 if FED_ALLOW.search(title) else None
    if sid.startswith("sec_") or sid in ("nvidia_news", "semianalysis"):
        return 1
    if sid in ("the_block", "dl_news", "ethereum_blog"):
        return 2
    if sid == "panews":
        if CRYPTO.search(title):
            return 2
        if CHIPS.search(title):
            return 1
        if MACRO.search(title):
            return 3
        if AI.search(title):
            return 0
        return 2
    if CRYPTO.search(title):
        return 2
    if sid in ("cnbc_top", "marketwatch", "ftchinese"):
        if CHIPS.search(title):
            return 1
        if AI.search(title):
            return 0
        if MACRO.search(title):
            return 3
        return None
    if CHIPS.search(title):
        return 1
    if MACRO.search(title):
        return 3
    if AI.search(title) or sid in ("openai_news", "deepmind_blog", "import_ai", "the_verge_ai"):
        return 0
    return None


def translate_sec_title(sid: str, name: str, title: str) -> tuple[str, bool]:
    if not sid.startswith("sec_"):
        return title, False
    company = name.replace("美国证监会 · ", "")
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


def read_source(src: dict, now: datetime) -> tuple[dict, list[dict]]:
    sid = src["id"]
    name = src["name"]
    url = src["url"]
    is_agg = bool(src.get("is_aggregator", False))
    result = {"name": name, "id": sid, "status": "ok", "count": 0}
    try:
        # Keep polite contact User-Agent for SEC EDGAR; some CN RSS hosts reject generic bot UAs.
        ua = CONFIG["user_agent"]
        if sid in ("infoq_cn", "panews", "leiphone", "ftchinese"):
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
        raw = fetch_raw_bytes(url, ua, 15)
        items = parse_feed_xml(raw, sid, name, int(src.get("tier", 2)), src.get("category", "general"), limit=40, is_aggregator=is_agg)
    except Exception as exc:
        print(f"{name} ({sid}) {type(exc).__name__}")
        result["status"] = "failed"
        return result, []

    rows = []
    for item in items:
        orig_title = item.title.strip()
        if NOISE.search(orig_title):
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
            "聚合"
            if is_agg
            else "监管"
            if sid.startswith("sec_")
            else "官方"
            if sid in ("openai_news", "deepmind_blog", "nvidia_news", "fed_press", "hf_blog", "ethereum_blog")
            else "媒体"
        )
        raw_snippet = re.split(r"#欢迎|欢迎关注|本文来自", item.summary_display)[0].strip()
        zh_title, sec_translated = translate_sec_title(sid, name, orig_title)
        if sid.startswith("sec_"):
            snippet = translate_sec_summary(raw_snippet)
        elif sid not in CN_SOURCE_IDS:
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
                "source_name": name,
                "time": ts.isoformat(),
                "category": cat,
                "kind": kind,
                "summary": snippet,
                "raw_summary": raw_snippet[:400],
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
    ascii_words = {w for w in re.findall(r"[a-z0-9]{3,}", low) if w not in {"the", "and", "for", "with", "that", "from", "says", "new", "how", "why"}}
    return ascii_words


def cluster_duplicate_events(candidates: list[dict]) -> list[dict]:
    """Deduplicate identical URLs/titles and merge cross-source coverage of the same event."""
    # Prefer higher credibility first so official/regulatory sources become the canonical card.
    ordered = sorted(
        candidates,
        key=lambda r: (KIND_PRIORITY.get(r["kind"], 0), r["time"]),
        reverse=True,
    )
    kept: list[dict] = []
    seen_ids: set[str] = set()
    seen_norm_titles: set[str] = set()
    sig_index: dict[str, dict] = {}
    counts: Counter[str] = Counter()

    for row in ordered:
        norm_title = re.sub(r"\W+", "", row["orig_title"].casefold())
        if row["id"] in seen_ids or norm_title in seen_norm_titles:
            continue

        matched_target: dict | None = None
        row_ts = datetime.fromisoformat(row["time"])

        # 1) Curated bilingual signature match within 36 hours (include source_name so official blogs cluster cleanly)
        sig = _event_cluster_key(f"{row['source_name']} {row['orig_title']}")
        if sig and sig in sig_index:
            target = sig_index[sig]
            if abs((datetime.fromisoformat(target["time"]) - row_ts).total_seconds()) <= 36 * 3600:
                matched_target = target

        # 2) ASCII entity token Jaccard overlap for near-identical English stories within 24 hours
        if matched_target is None:
            t_tokens = _title_tokens(row["orig_title"])
            if len(t_tokens) >= 4:
                for target in kept:
                    if abs((datetime.fromisoformat(target["time"]) - row_ts).total_seconds()) > 24 * 3600:
                        continue
                    k_tokens = _title_tokens(target["orig_title"])
                    if len(k_tokens) >= 4:
                        inter = len(t_tokens & k_tokens)
                        union = len(t_tokens | k_tokens)
                        if union > 0 and inter / union >= 0.58:
                            matched_target = target
                            break

        if matched_target is not None:
            src_label = row["source_name"]
            if src_label != matched_target["source_name"] and src_label not in matched_target["also_reported_by"]:
                matched_target["also_reported_by"].append(src_label)
            seen_ids.add(row["id"])
            seen_norm_titles.add(norm_title)
            continue

        if counts[row["source"]] >= row["max_items"]:
            continue

        counts[row["source"]] += 1
        seen_ids.add(row["id"])
        seen_norm_titles.add(norm_title)
        kept.append(row)
        if sig and sig not in sig_index:
            sig_index[sig] = row

    kept.sort(key=lambda r: r["time"], reverse=True)
    return kept


EXTERNAL_RELEVANT = re.compile(
    r"AI\b|LLM|GPT|Claude|Anthropic|\bANT\b|OpenAI|DeepMind|Gemini|Codex|DeepSeek|MiniMax|Qwen|Llama|Mistral|Agent|"
    r"NVIDIA|NVDA|Micron|\bMU\b|AMD\b|TSMC|ASML|GPU|HBM|DRAM|semiconductor|chip|cuda|TPU|Etched|inference|model|"
    r"bitcoin|ethereum|solana|\b(BTC|ETH|SOL|USDT|USDC)\b|crypto|blockchain|stablecoin|defi|quantum|"
    r"Federal Reserve|FOMC|interest rate|inflation|CPI|tariff|export control|Nasdaq|S&P|SOXL",
    re.I,
)

TOPIC_ENTITIES = [
    ("Anthropic / ANT", "Anthropic", re.compile(r"anthropic|\bANT\b", re.I)),
    ("OpenAI", "OpenAI", re.compile(r"openai|gpt-live|codex", re.I)),
    ("Gemini / Google", "Gemini", re.compile(r"gemini|deepmind|helium", re.I)),
    ("Bitcoin / BTC", "BTC", re.compile(r"bitcoin|\bBTC\b|比特币", re.I)),
    ("Nvidia / NVDA", "Nvidia", re.compile(r"nvidia|\bNVDA\b|英伟达", re.I)),
    ("Micron / MU", "Micron", re.compile(r"micron|\bMU\b|美光", re.I)),
    ("DeepSeek", "DeepSeek", re.compile(r"deepseek", re.I)),
    ("Ethereum / ETH", "ETH", re.compile(r"ethereum|\bETH\b|以太坊", re.I)),
    ("Solana / SOL", "SOL", re.compile(r"solana|\bSOL\b", re.I)),
    ("Meta / Muse", "Meta", re.compile(r"\bmeta\b|muse|glimmer", re.I)),
    ("美联储 / 宏观", "美联储", re.compile(r"federal reserve|fomc|powell|美联储|加息|降息|通胀|boj|japan", re.I)),
    ("纳指 / 半导体", "纳斯达克", re.compile(r"nasdaq|s&p|soxl|semiconductor|纳斯达克|标普|半导体|科创50|恒生科技", re.I)),
]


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


def fetch_discussion_signals(now: datetime) -> tuple[list[dict], list[dict], list[dict]]:
    """Best-effort fetch of real HN Algolia, Lobsters, and CoinGecko trending signals (0 AI tokens)."""
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
    cutoff = int(time.time()) - 7 * 86400

    hn_by_id: dict[str, dict] = {}
    for hn_url in (
        "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30",
        f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>{cutoff},points>60&hitsPerPage=80",
    ):
        try:
            data = json.loads(fetch_raw_bytes(hn_url, ua, 12).decode("utf-8"))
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
        lb_data = json.loads(fetch_raw_bytes("https://lobste.rs/hottest.json", ua, 12).decode("utf-8"))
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

    coin_trending: list[dict] = []
    try:
        cg = json.loads(fetch_raw_bytes("https://api.coingecko.com/api/v3/search/trending", ua, 12).decode("utf-8"))
        for entry in (cg.get("coins") or [])[:6]:
            item = entry.get("item") or {}
            sym = str(item.get("symbol") or "").strip()
            name = str(item.get("name") or "").strip()
            slug = str(item.get("slug") or item.get("id") or "").strip()
            if not sym or not slug:
                continue
            chg = (item.get("data") or {}).get("price_change_percentage_24h", {}).get("usd")
            coin_trending.append(
                {
                    "symbol": sym,
                    "name": name,
                    "rank": item.get("market_cap_rank"),
                    "chg24h": round(float(chg), 2) if chg is not None else None,
                    "url": f"https://www.coingecko.com/en/coins/{slug}",
                }
            )
    except Exception:
        pass

    return list(hn_by_id.values()), lobsters, coin_trending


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
            inter = len(r_tokens & sig["tokens"])
            union = len(r_tokens | sig["tokens"])
            if union > 0 and inter / union >= 0.48:
                return sig
    return None


def attach_hot_scores(
    rows: list[dict],
    now: datetime,
    hn_signals: list[dict],
    lobsters_signals: list[dict],
) -> tuple[list[str], list[dict]]:
    """Attach logarithmic multi-platform heat scores and return (hot_ids, external_hot)."""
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

        # Logarithmic community engagement score (prevents one giant thread from dominating linearly)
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
        if r["kind"] in ("官方", "监管"):
            authority += 7.0
            reasons.append("官方/监管一手")
        if re.search(r"NVIDIA|NVDA|Micron|\bMU\b|Anthropic|\bANT\b|Bitcoin|BTC|ETH|SOL|SOXL", orig_title, re.I):
            authority += 5.0

        # Two honest windows: 24h emphasizes velocity/freshness; 7d emphasizes sustained discussion mass.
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

    by_hot = sorted(
        rows,
        key=lambda x: (int(x["hot"]["has_signal"]), x["hot"]["score_24h"], x["time"]),
        reverse=True,
    )
    hot_ids = [x["id"] for x in by_hot[:20]]

    # Build real global community trending feed (domain-relevant HN + Lobsters threads)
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
        if len(external_hot) >= 10:
            break

    return hot_ids, external_hot


def build_hot_topics(rows: list[dict]) -> list[dict]:
    """Compute top recurring entities/topics from real collected stories."""
    results: list[dict] = []
    for label, query, pat in TOPIC_ENTITIES:
        matched = [r for r in rows if pat.search(f"{r.get('title', '')} {r.get('orig_title', '')}")]
        if len(matched) < 2:
            continue
        unique_sources = len({r["source"] for r in matched})
        results.append(
            {
                "label": label,
                "query": query,
                "count": len(matched),
                "sources": unique_sources,
            }
        )
    results.sort(key=lambda x: (x["count"], x["sources"]), reverse=True)
    return results[:10]


def export_daily_archive(public_rows: list[dict], archive_dir: Path) -> list[dict]:
    """Merge current stories into per-day archive JSON files (YYYY-MM-DD.json) and index.json."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    by_day: dict[str, list[dict]] = defaultdict(list)
    for row in public_rows:
        day = str(row.get("time", ""))[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            by_day[day].append(row)

    for day, new_rows in by_day.items():
        day_file = archive_dir / f"{day}.json"
        existing: dict[str, dict] = {}
        if day_file.is_file():
            try:
                old_payload = json.loads(day_file.read_text(encoding="utf-8"))
                for old_row in old_payload.get("stories", []):
                    if isinstance(old_row, dict) and old_row.get("id"):
                        existing[old_row["id"]] = old_row
            except Exception:
                pass
        for row in new_rows:
            rid = row["id"]
            prev = existing.get(rid)
            if prev and prev.get("analysis") and not row.get("analysis"):
                merged = dict(row)
                merged["title"] = prev.get("title", row["title"])
                merged["summary"] = prev.get("summary", row["summary"])
                merged["translated"] = prev.get("translated", row.get("translated"))
                merged["analysis"] = prev["analysis"]
                existing[rid] = merged
            else:
                existing[rid] = row
        merged_rows = sorted(existing.values(), key=lambda x: x.get("time", ""), reverse=True)
        day_file.write_text(
            json.dumps(
                {
                    "date": day,
                    "count": len(merged_rows),
                    "stories": merged_rows,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ).replace("<", "\\u003c"),
            encoding="utf-8",
        )

    dates_list: list[dict] = []
    for fp in sorted(archive_dir.glob("????-??-??.json"), reverse=True):
        try:
            payload = json.loads(fp.read_text(encoding="utf-8"))
            dates_list.append({"date": fp.stem, "count": int(payload.get("count", len(payload.get("stories", []))))})
        except Exception:
            continue
    index_payload = {
        "updated": datetime.now(CST).strftime("%Y-%m-%d %H:%M"),
        "earliest": dates_list[-1]["date"] if dates_list else "",
        "dates": dates_list,
    }
    (archive_dir / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return dates_list


def main() -> None:
    now = datetime.now(CST)
    sources = [s for s in CONFIG["sources"] if s.get("enabled", True)]

    states, candidates = [], []
    with ThreadPoolExecutor(6) as pool:
        for state, batch in pool.map(lambda s: read_source(s, now), sources):
            states.append(state)
            candidates.extend(batch)

    rows = cluster_duplicate_events(candidates)
    if not rows:
        raise SystemExit("No usable news. Keeping last deployment.")

    counts = Counter(r["source"] for r in rows)
    for s in states:
        s["count"] = counts[s["id"]]

    hn_signals, lobsters_signals, coin_trending = fetch_discussion_signals(now)
    hot_ids, external_hot = attach_hot_scores(rows, now, hn_signals, lobsters_signals)
    hot_topics = build_hot_topics(rows)

    def score(r: dict) -> float:
        age = (now - datetime.fromisoformat(r["time"])).total_seconds() / 3600
        orig = r["orig_title"]
        bonus = 0.0
        if r["kind"] in ("官方", "监管"):
            bonus += 10
        if r["also_reported_by"]:
            bonus += min(len(r["also_reported_by"]) * 5, 12)
        if r["source"] in ("semianalysis", "the_block", "cnbc_tech", "import_ai", "ftchinese", "infoq_cn", "panews", "qbit"):
            bonus += 5
        if re.search(
            r"发布|开源|推出|更新|模型|财报|业绩|指引|市值|预训练|安全|8-K|10-Q|10-K|Helium|\bMuse\b|Opus|Etched|interest rate|rate|加息|降息|通胀",
            orig,
            re.I,
        ):
            bonus += 9
        if re.search(r"NVIDIA|NVDA|Micron|\bMU\b|Anthropic|\bANT\b|Bitcoin|BTC|ETH|SOL|SOXL", orig, re.I):
            bonus += 6
        if re.search(r"^4\s*-\s*Statement of changes", orig, re.I):
            bonus -= 8
        return bonus - age * 0.55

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

    ai_stats = apply_cached_or_live_analyses(
        rows,
        pick_ids=pick_ids,
        source_names=source_names,
        user_agent=CONFIG["user_agent"],
        max_live_calls=max_live_calls,
        persist_cache=True,
    )
    market = fetch_market_snapshot()

    public_rows = []
    for r in rows:
        item = {k: v for k, v in r.items() if k not in ("raw_summary", "max_items", "source_name")}
        if item.get("orig_title") == item.get("title"):
            item.pop("orig_title", None)
        if not item.get("also_reported_by"):
            item.pop("also_reported_by", None)
        public_rows.append(item)

    archive_out = Path(os.getenv("ARCHIVE_OUT", str(ROOT / "reports" / "live" / "archive")))
    archive_dates = export_daily_archive(public_rows, archive_out)

    market_out_env = os.getenv("MARKET_OUT", "").strip()
    if market_out_env:
        mp = Path(market_out_env)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(market, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    data = {
        "generated": now.isoformat(timespec="seconds"),
        "sources": states,
        "categories": TOPICS,
        "market": market,
        "stories": public_rows,
        "picks": pick_ids,
        "hot_ids": hot_ids,
        "hot_topics": hot_topics,
        "external_hot": external_hot,
        "coin_trending": coin_trending,
        "archive_dates": archive_dates,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for filename in ("pulse.css", "pulse.js"):
        shutil.copyfile(ROOT / "web" / filename, OUT / filename)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (OUT / "feed.json").write_text(payload, encoding="utf-8")
    feed_js = "window.PULSE=" + payload + ";\n"
    (OUT / "feed.js").write_text(feed_js, encoding="utf-8")

    # Cache-bust static assets so returning visitors never load new HTML with stale CSS/JS.
    css_ver = hashlib.sha256((OUT / "pulse.css").read_bytes()).hexdigest()[:8]
    js_ver = hashlib.sha256((OUT / "pulse.js").read_bytes()).hexdigest()[:8]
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
        f"({ai_stats['live_done']} live), hn={len(hn_signals)}, lobsters={len(lobsters_signals)}, "
        f"ext_hot={len(external_hot)}, topics={len(hot_topics)}, coins={len(coin_trending)}, "
        f"archive_days={len(archive_dates)}, market={len(market['items'])}, failed {[s['id'] for s in states if s['status'] == 'failed']}"
    )


if __name__ == "__main__":
    main()
