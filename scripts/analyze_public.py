"""Evidence-grounded Chinese translation & AI analysis for public news stories.

Zero external dependencies (Python stdlib only).
Supports:
  - Gemini API via GEMINI_API_KEY (default model: gemini-3.8-flash)
  - OpenAI-compatible Chat Completions API via OPENAI_API_KEY (+ optional OPENAI_BASE_URL / OPENAI_MODEL)

Safety & honesty guarantees:
  - Strictly public news only; never reads personal accounts, keys, or private files.
  - Uses data/ai-analysis-cache.json so unchanged items consume zero API quota.
  - Never fabricates an AI analysis when no API key is set (returns cached entry or None).
  - Runs programmatic checks for Chinese coverage, required fields, banned hype phrases,
    and numeric tokens not found in the source text.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from common import CST

ROOT = Path(__file__).resolve().parent.parent
CACHE_PATH = ROOT / "data" / "ai-analysis-cache.json"

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-5-mini"

REQUIRED_FIELDS = (
    "title_zh",
    "summary_zh",
    "evidence_scope",
    "credibility",
    "importance",
    "impact",
    "risk",
    "watch",
    "note",
)

BANNED_HYPE = ("稳赚", "必涨", "暴涨必然", "梭哈", "立刻买入", "强烈建议买入", "闭眼抄底", "无风险收益")
VALID_SCOPES = {"已核验正文", "仅基于摘要", "聚合线索"}
VALID_CREDIBILITY = {"官方一手", "监管披露", "权威媒体", "聚合转载", "待核实"}


def cache_key_for_story(story: dict) -> str:
    raw_title = story.get("orig_title") or story.get("title") or ""
    raw_summary = story.get("raw_summary") or story.get("summary") or ""
    return hashlib.sha256(f"{story.get('url', '')}\n{raw_title}".encode("utf-8")).hexdigest()[:24]


def load_cache(path: Path = CACHE_PATH) -> dict[str, dict]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("entries", {})
        return entries if isinstance(entries, dict) else {}
    except Exception:
        return {}


def save_cache(entries: dict[str, dict], path: Path = CACHE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "updated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "notes": "Public news Chinese translation and evidence-grounded AI analysis cache. Contains no private data.",
        "entries": dict(sorted(entries.items())),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def has_chinese(text: str, min_chars: int = 2) -> bool:
    return len(re.findall(r"[\u4e00-\u9fff]", text or "")) >= min_chars


def _is_safe_public_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except Exception:
        return False
    return True


def fetch_article_text(url: str, user_agent: str, max_chars: int = 6000, timeout: int = 10) -> str:
    if not _is_safe_public_url(url):
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "").lower()
            if "text/html" not in ctype and "text/plain" not in ctype:
                return ""
            raw = resp.read(250_000).decode("utf-8", errors="replace")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav).*?>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    cleaned = re.sub(r"\s+", " ", html.unescape(raw)).strip()
    return cleaned[:max_chars]


def _build_prompt(story: dict, source_name: str, evidence_text: str, evidence_scope: str) -> str:
    return (
        "你是一位严谨的科技与金融研究编辑。请仅基于以下提供的公开材料，输出简体中文的忠实翻译、事实总结与克制、高质量、可核验的深度分析。\n"
        "严格要求：\n"
        "1. 全部字段必须使用自然、准确的简体中文（仅允许保留必要专有名词/代码/单位，如 NVDA、MU、ANT、SOXL、BTC、ETH、SOL、SEC 8-K、HBM、API、token）。\n"
        "2. 严禁编造材料中未出现的数字、日期、人物引述、财报指引或市场一致预期。\n"
        "3. 若材料仅为摘要或聚合线索，必须在 note 中明确写出局限性与待核实点。\n"
        "4. 涉及 SOXL 时须对照 NYSE Semiconductor Index 单日 300% 目标，禁止单股涨幅直接乘三。\n"
        "5. 涉及 13F 须注明季末与披露日及股数/市值区分；涉及链上转账须注明转账不等于卖出；涉及期权大单须注明开平仓与对冲不确定性。\n"
        "6. 严禁给出交易指令或夸大情绪词汇（如稳赚、必涨、立刻买入、梭哈）。\n"
        "7. 仅返回合法 JSON 对象，包含以下字段（全部为非空字符串）：\n"
        '   "title_zh": "准确的简体中文标题",\n'
        '   "summary_zh": "忠实于材料的中文核心总结（80-180字，只放事实与数据）",\n'
        '   "evidence_scope": "已核验正文 或 仅基于摘要 或 聚合线索",\n'
        '   "credibility": "官方一手 或 监管披露 或 权威媒体 或 聚合转载 或 待核实",\n'
        '   "importance": "为什么值得关注（1-2句，具体说明增量变化）",\n'
        '   "impact": "直接影响与潜在传导路径（说明受益/承压对象及前提条件，不写空泛废话）",\n'
        '   "risk": "最强反方解释、局限性或可能推翻判断的因素",\n'
        '   "watch": "接下来最值得跟踪的可验证指标或时间点",\n'
        '   "note": "证据范围、信息缺口及核验提示"\n\n'
        f"来源：{source_name}（类型：{story.get('kind', '未知')}）\n"
        f"发布时间：{story.get('time', 'unknown')}\n"
        f"证据范围建议：{evidence_scope}\n"
        f"原始标题：{story.get('orig_title') or story.get('title', '')}\n"
        f"来源链接：{story.get('url', '')}\n"
        f"可用公开材料：\n{evidence_text}\n"
    )


def _extract_json_object(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("LLM output did not contain a JSON object.")
    return json.loads(text[start : end + 1])


def validate_analysis(obj: dict, source_text: str) -> tuple[bool, dict, list[str]]:
    """Validate structure, Chinese coverage, hype ban, and lightweight number grounding."""
    warnings: list[str] = []
    if not isinstance(obj, dict):
        return False, {}, ["analysis_not_dict"]

    cleaned: dict[str, str] = {}
    for field in REQUIRED_FIELDS:
        val = obj.get(field)
        if not isinstance(val, str) or not val.strip():
            return False, {}, [f"missing_field:{field}"]
        cleaned[field] = val.strip()

    if not has_chinese(cleaned["title_zh"], 2):
        return False, {}, ["title_zh_not_chinese"]
    if not has_chinese(cleaned["summary_zh"], 8):
        return False, {}, ["summary_zh_not_chinese"]
    if not has_chinese(cleaned["impact"], 6) or not has_chinese(cleaned["risk"], 6):
        return False, {}, ["analysis_not_chinese"]

    if cleaned["evidence_scope"] not in VALID_SCOPES:
        cleaned["evidence_scope"] = "仅基于摘要"
        warnings.append("normalized_evidence_scope")
    if cleaned["credibility"] not in VALID_CREDIBILITY:
        cleaned["credibility"] = "待核实"
        warnings.append("normalized_credibility")

    joined = " ".join(cleaned.values())
    for bad in BANNED_HYPE:
        if bad in joined:
            return False, {}, [f"banned_phrase:{bad}"]

    # Lightweight numeric grounding check on summary_zh (ignore common single digits / years like 2026).
    src_norm = (source_text or "").replace(",", "")
    for num in set(re.findall(r"\d+(?:\.\d+)?%?", cleaned["summary_zh"].replace(",", ""))):
        base = num.rstrip("%")
        if len(base) <= 1 or base in {"10", "12", "100", "2025", "2026", "2027", "300"}:
            continue
        if base not in src_norm:
            warnings.append(f"ungrounded_number:{num}")

    if warnings:
        ungrounded = [w.split(":", 1)[1] for w in warnings if w.startswith("ungrounded_number:")]
        if ungrounded:
            cleaned["note"] = (
                f"{cleaned['note']}（自动校验提示：摘要中数字 {', '.join(ungrounded[:5])} 未在输入文本中直接匹配，请打开原文核对。）"
            )

    return True, cleaned, warnings


def _call_gemini(prompt: str, api_key: str, model: str, timeout: int = 30) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.15, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _extract_json_object(text)


def _call_openai_compat(prompt: str, api_key: str, base_url: str, model: str, timeout: int = 30) -> dict:
    url = base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": model,
        "temperature": 0.15,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "你是严谨的科技与金融研究编辑，只输出合法 JSON 对象。"},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    text = data["choices"][0]["message"]["content"]
    return _extract_json_object(text)


def analyze_story_with_env(story: dict, source_name: str, user_agent: str) -> dict | None:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        return None

    is_agg = story.get("kind") == "聚合"
    fulltext = "" if is_agg else fetch_article_text(story.get("url", ""), user_agent=user_agent)
    rss_snippet = (story.get("raw_summary") or story.get("summary") or "").strip()

    if fulltext and len(fulltext) >= 240:
        evidence_scope = "已核验正文"
        evidence_text = f"【摘要】\n{rss_snippet}\n\n【正文节选】\n{fulltext}"
    elif is_agg:
        evidence_scope = "聚合线索"
        evidence_text = rss_snippet or story.get("orig_title") or story.get("title", "")
    else:
        evidence_scope = "仅基于摘要"
        evidence_text = rss_snippet or story.get("orig_title") or story.get("title", "")

    prompt = _build_prompt(story, source_name, evidence_text, evidence_scope)

    if gemini_key:
        model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        raw_obj = _call_gemini(prompt, gemini_key, model)
        analyzer = f"Gemini API（{model}）"
    else:
        base_url = os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).strip() or DEFAULT_OPENAI_BASE_URL
        model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
        raw_obj = _call_openai_compat(prompt, openai_key, base_url, model)
        analyzer = f"LLM API（{model}）"

    ok, cleaned, warnings = validate_analysis(raw_obj, f"{story.get('orig_title', '')}\n{evidence_text}")
    if not ok:
        print(f"Analysis rejected for {story.get('id')}: {warnings}")
        return None

    cleaned["analyzer"] = analyzer
    cleaned["verified_at"] = datetime.now(CST).strftime("%Y-%m-%d %H:%M CST")
    cleaned["source_title"] = story.get("orig_title") or story.get("title") or ""
    return cleaned


def apply_cached_or_live_analyses(
    stories: list[dict],
    pick_ids: list[str],
    source_names: dict[str, str],
    user_agent: str,
    max_live_calls: int = 12,
    persist_cache: bool = True,
) -> int:
    """Attach Chinese translation and AI analysis to stories in place.

    Returns the number of stories that received a new live API analysis.
    """
    cache = load_cache()
    has_provider = bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip())
    pick_set = set(pick_ids)
    # Prioritize picks first, then English titles that still need translation.
    ordered = sorted(
        stories,
        key=lambda s: (0 if s["id"] in pick_set else 1, 0 if not has_chinese(s.get("title", ""), 2) else 1),
    )

    live_done = 0
    cache_dirty = False
    for story in ordered:
        key = cache_key_for_story(story)
        cached = cache.get(key)
        orig_title = story.get("orig_title") or story.get("title") or ""

        if cached and isinstance(cached, dict) and cached.get("source_title") in ("", orig_title):
            ok, cleaned, _ = validate_analysis(cached, orig_title) if "title_zh" in cached else (False, {}, [])
            if ok:
                cleaned["analyzer"] = cached.get("analyzer", "已核验缓存分析")
                cleaned["verified_at"] = cached.get("verified_at", "")
                # Preserve original note if it already includes grounding notes
                cleaned["note"] = cached.get("note", cleaned["note"])
                _attach_analysis(story, cleaned)
                continue

        if has_provider and live_done < max_live_calls:
            try:
                result = analyze_story_with_env(story, source_names.get(story["source"], story["source"]), user_agent)
                if result:
                    cache[key] = result
                    cache_dirty = True
                    live_done += 1
                    _attach_analysis(story, result)
            except Exception as exc:
                print(f"Live AI analysis skipped for {story.get('id')}: {type(exc).__name__}: {exc}")

    if cache_dirty and persist_cache:
        save_cache(cache)
    return live_done


def _attach_analysis(story: dict, entry: dict) -> None:
    if not story.get("orig_title"):
        story["orig_title"] = story["title"]
    story["title"] = entry["title_zh"]
    story["summary"] = entry["summary_zh"]
    story["translated"] = True
    story["analysis"] = {
        "evidence_scope": entry["evidence_scope"],
        "credibility": entry["credibility"],
        "importance": entry["importance"],
        "impact": entry["impact"],
        "risk": entry["risk"],
        "watch": entry["watch"],
        "note": entry["note"],
        "analyzer": entry.get("analyzer", ""),
        "verified_at": entry.get("verified_at", ""),
    }
