"""Evidence-grounded Chinese translation & AI analysis for all public news stories (ZH & EN).

Zero external dependencies (Python stdlib only).
Supports:
  - Gemini API via GEMINI_API_KEY
      Default model: gemini-helium
      Thinking level via GEMINI_THINKING_LEVEL (minimal | low | medium | high | xhigh; default: medium)
  - OpenAI-compatible Chat Completions API via OPENAI_API_KEY (+ optional OPENAI_BASE_URL / OPENAI_MODEL)

Key guarantees:
  - Analyzes EVERY uncached story regardless of language (Chinese and English alike).
  - Merges committed baseline seed cache (data/ai-analysis-cache.json) with persistent runtime cache
    (.cache/ai-analysis-cache.json, persisted via actions/cache in GitHub Actions) so each article is
    analyzed only once.
  - Saves cache incrementally after every successful API call.
  - Applies polite request spacing and backoff; on persistent HTTP 429 (rate limit / daily quota),
    pauses remaining live calls cleanly for this run and resumes next run with zero wasted calls.
  - Never fabricates an AI analysis when no API key is configured or quota is paused.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from common import CST

ROOT = Path(__file__).resolve().parent.parent
SEED_CACHE_PATH = ROOT / "data" / "ai-analysis-cache.json"
DEFAULT_RUNTIME_CACHE_PATH = ROOT / ".cache" / "ai-analysis-cache.json"

DEFAULT_GEMINI_MODEL = "gemini-helium"
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_THINKING_LEVEL = "medium"
VALID_THINKING_LEVELS = {"minimal", "low", "medium", "high", "xhigh"}

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-5-mini"

DEFAULT_REQUEST_INTERVAL_SEC = 6.5
DEFAULT_REQUEST_TIMEOUT_SEC = 75
DEFAULT_TRANSIENT_BACKOFF_SEC = 8.0
MAX_CACHE_AGE_DAYS = 45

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


class RateLimitError(RuntimeError):
    """Raised when the AI provider returns HTTP 429."""

    def __init__(self, detail: str, retry_after_sec: float | None = None, is_daily_quota: bool = False) -> None:
        super().__init__(detail)
        self.retry_after_sec = retry_after_sec
        self.is_daily_quota = is_daily_quota


class TransientServiceError(RuntimeError):
    """Raised on temporary upstream congestion (HTTP 502/503/504 or read timeout)."""


def get_runtime_cache_path() -> Path:
    raw = os.getenv("AI_CACHE_PATH", "").strip()
    return Path(raw) if raw else DEFAULT_RUNTIME_CACHE_PATH


def get_gemini_config() -> tuple[str, str]:
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    level = os.getenv("GEMINI_THINKING_LEVEL", DEFAULT_GEMINI_THINKING_LEVEL).strip().lower()
    if level not in VALID_THINKING_LEVELS:
        level = DEFAULT_GEMINI_THINKING_LEVEL
    return model, level


def get_gemini_fallback_model(primary_model: str) -> str:
    if "GEMINI_FALLBACK_MODEL" in os.environ:
        fb = os.environ["GEMINI_FALLBACK_MODEL"].strip()
    else:
        fb = DEFAULT_GEMINI_FALLBACK_MODEL
    return "" if not fb or fb == primary_model else fb


def cache_key_for_story(story: dict) -> str:
    raw_title = story.get("orig_title") or story.get("title") or ""
    return hashlib.sha256(f"{story.get('url', '')}\n{raw_title}".encode("utf-8")).hexdigest()[:24]


def _read_cache_file(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("entries", {})
        return entries if isinstance(entries, dict) else {}
    except Exception:
        return {}


def load_cache(path: Path = SEED_CACHE_PATH) -> dict[str, dict]:
    return _read_cache_file(path)


def load_merged_cache(seed_path: Path = SEED_CACHE_PATH, runtime_path: Path | None = None) -> dict[str, dict]:
    merged = _read_cache_file(seed_path)
    rt_path = runtime_path if runtime_path is not None else get_runtime_cache_path()
    if rt_path != seed_path:
        merged.update(_read_cache_file(rt_path))
    return merged


def _prune_old_entries(entries: dict[str, dict], max_age_days: int = MAX_CACHE_AGE_DAYS) -> dict[str, dict]:
    cutoff = datetime.now(CST) - timedelta(days=max_age_days)
    kept: dict[str, dict] = {}
    for key, val in entries.items():
        if not isinstance(val, dict):
            continue
        ts_raw = str(val.get("verified_at", "")).replace(" CST", "").strip()
        if ts_raw:
            try:
                dt = datetime.strptime(ts_raw, "%Y-%m-%d %H:%M").replace(tzinfo=CST)
                if dt < cutoff:
                    continue
            except ValueError:
                pass
        kept[key] = val
    return kept


def save_cache(entries: dict[str, dict], path: Path = SEED_CACHE_PATH) -> None:
    pruned = _prune_old_entries(entries)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "updated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "notes": "Public news Chinese translation and evidence-grounded AI analysis cache. Contains no private data.",
        "entries": dict(sorted(pruned.items())),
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
        "你是一位严谨的科技与金融研究编辑。请仅基于以下提供的公开材料，输出简体中文的忠实整理、事实总结与克制、高质量、可核验的深度分析（无论原文是中文还是英文都必须给出完整深度分析）。\n"
        "严格要求：\n"
        "1. 全部字段必须使用自然、准确的简体中文（仅保留必要专有名词/代码/单位，如 NVDA、MU、ANT、SOXL、BTC、ETH、SOL、SEC 8-K、HBM、API、token）。\n"
        "2. 严禁编造材料中未出现的数字、日期、人物引述、财报指引或市场一致预期。\n"
        "3. 若材料仅为摘要或聚合线索，必须在 note 中明确写出局限性与待核实点。\n"
        "4. 涉及 SOXL 时须对照 NYSE Semiconductor Index 单日 300% 目标，禁止单股涨幅直接乘三。\n"
        "5. 涉及 13F 须注明季末与披露日及股数/市值区分；涉及链上转账须注明转账不等于卖出；涉及期权大单须注明开平仓与对冲不确定性；涉及 Form 4 不得臆测减持原因。\n"
        "6. 严禁给出交易指令或夸大情绪词汇（如稳赚、必涨、立刻买入、梭哈）。\n"
        "7. 仅返回合法 JSON 对象，包含以下字段（全部为非空字符串）：\n"
        '   "title_zh": "准确的简体中文标题（若原标题已为中文且准确，可保留或微调更清晰）",\n'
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


def extract_gemini_text(response_data: dict) -> str:
    """Extract non-thought text parts from a Gemini generateContent JSON response."""
    candidates = response_data.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini response contained no candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    non_thought = [p["text"] for p in parts if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)]
    if non_thought:
        return "\n".join(non_thought).strip()
    fallback = [p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    if fallback:
        return fallback[-1].strip()
    raise ValueError("Gemini candidate contained no text parts.")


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


def build_gemini_payload(prompt: str, thinking_level: str = DEFAULT_GEMINI_THINKING_LEVEL) -> dict:
    level = thinking_level.lower().strip()
    if level not in VALID_THINKING_LEVELS:
        level = DEFAULT_GEMINI_THINKING_LEVEL
    return {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.15,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingLevel": level},
        },
    }


def _parse_http_error(exc: urllib.error.HTTPError) -> tuple[str, float | None, bool]:
    retry_raw = exc.headers.get("Retry-After") if exc.headers else None
    retry_after: float | None = None
    if retry_raw:
        try:
            retry_after = float(retry_raw)
        except ValueError:
            retry_after = None
    try:
        body_text = exc.read(1000).decode("utf-8", errors="replace")
    except Exception:
        body_text = ""
    compact = re.sub(r"\s+", " ", body_text)[:240]
    is_daily = bool(re.search(r"PerDay|per day|daily|RPD", body_text, re.I))
    return compact, retry_after, is_daily


def _call_gemini(
    prompt: str,
    api_key: str,
    model: str,
    thinking_level: str,
    timeout: int = DEFAULT_REQUEST_TIMEOUT_SEC,
) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent"
    body = build_gemini_payload(prompt, thinking_level)
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail, retry_after, is_daily = _parse_http_error(exc)
        if exc.code == 429:
            raise RateLimitError(f"HTTP 429: {detail}", retry_after_sec=retry_after, is_daily_quota=is_daily) from None
        if exc.code in {502, 503, 504}:
            raise TransientServiceError(f"Gemini HTTP {exc.code}: {detail}") from None
        raise RuntimeError(f"Gemini HTTP {exc.code}: {detail}") from None
    except (TimeoutError, socket.timeout) as exc:
        raise TransientServiceError(f"Gemini timeout after {timeout}s: {exc}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TransientServiceError(f"Gemini timeout after {timeout}s: {exc.reason}") from None
        raise
    text = extract_gemini_text(data)
    return _extract_json_object(text)


def _call_openai_compat(
    prompt: str,
    api_key: str,
    base_url: str,
    model: str,
    timeout: int = DEFAULT_REQUEST_TIMEOUT_SEC,
) -> dict:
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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail, retry_after, is_daily = _parse_http_error(exc)
        if exc.code == 429:
            raise RateLimitError(f"HTTP 429: {detail}", retry_after_sec=retry_after, is_daily_quota=is_daily) from None
        if exc.code in {502, 503, 504}:
            raise TransientServiceError(f"OpenAI-compatible HTTP {exc.code}: {detail}") from None
        raise RuntimeError(f"OpenAI-compatible HTTP {exc.code}: {detail}") from None
    except (TimeoutError, socket.timeout) as exc:
        raise TransientServiceError(f"OpenAI-compatible timeout after {timeout}s: {exc}") from None
    text = data["choices"][0]["message"]["content"]
    return _extract_json_object(text)


def analyze_story_with_env(
    story: dict,
    source_name: str,
    user_agent: str,
    sleep_fn=time.sleep,
    force_model: str | None = None,
    analyzer_note: str = "",
) -> dict | None:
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
        primary_model, thinking_level = get_gemini_config()
        model = force_model or primary_model
        fallback_model = "" if force_model else get_gemini_fallback_model(model)
        raw_obj = None
        suffix = f"，{analyzer_note}" if analyzer_note else ""
        analyzer = f"Gemini API（{model} · {thinking_level}{suffix}）"
        last_transient: TransientServiceError | None = None

        for attempt in range(2):
            try:
                raw_obj = _call_gemini(prompt, gemini_key, model, thinking_level)
                last_transient = None
                break
            except TransientServiceError as exc:
                last_transient = exc
                if attempt == 0:
                    print(f"Transient error on {model} for {story.get('id')}; retrying once after {DEFAULT_TRANSIENT_BACKOFF_SEC:.0f}s: {exc}")
                    sleep_fn(DEFAULT_TRANSIENT_BACKOFF_SEC)

        if raw_obj is None and last_transient is not None:
            if not fallback_model:
                raise last_transient
            print(f"Primary {model} still unavailable for {story.get('id')}; falling back to {fallback_model}.")
            raw_obj = _call_gemini(prompt, gemini_key, fallback_model, thinking_level)
            analyzer = f"Gemini API（{fallback_model} · {thinking_level}，{model} 拥堵兜底）"
    else:
        base_url = os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).strip() or DEFAULT_OPENAI_BASE_URL
        model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
        raw_obj = None
        for attempt in range(2):
            try:
                raw_obj = _call_openai_compat(prompt, openai_key, base_url, model)
                break
            except TransientServiceError as exc:
                if attempt == 1:
                    raise
                print(f"Transient error on {model} for {story.get('id')}; retrying once after {DEFAULT_TRANSIENT_BACKOFF_SEC:.0f}s: {exc}")
                sleep_fn(DEFAULT_TRANSIENT_BACKOFF_SEC)
        analyzer = f"LLM API（{model}）"

    ok, cleaned, warnings = validate_analysis(raw_obj, f"{story.get('orig_title', '')}\n{evidence_text}")
    if not ok:
        print(f"Analysis rejected for {story.get('id')}: {warnings}")
        return None

    cleaned["analyzer"] = analyzer
    cleaned["verified_at"] = datetime.now(CST).strftime("%Y-%m-%d %H:%M CST")
    cleaned["source_title"] = story.get("orig_title") or story.get("title") or ""
    return cleaned


def _story_priority(story: dict, pick_set: set[str], hot_set: set[str]) -> tuple:
    """Highest value first: Picks -> Hot/Multi-source -> Official/SEC -> Newest."""
    has_sig = bool((story.get("hot") or {}).get("has_signal"))
    is_auth = story.get("kind") in ("监管", "官方")
    tier = 0 if story["id"] in pick_set else 1 if (story["id"] in hot_set or has_sig) else 2 if is_auth else 3
    return (tier, -datetime.fromisoformat(story["time"]).timestamp())


def apply_cached_or_live_analyses(
    stories: list[dict],
    pick_ids: list[str],
    source_names: dict[str, str],
    user_agent: str,
    max_live_calls: int = 0,
    persist_cache: bool = True,
    interval_sec: float | None = None,
    sleep_fn=time.sleep,
    hot_ids: list[str] | None = None,
) -> dict:
    """Attach Chinese translation and AI analysis to EVERY story (Chinese and English).

    Priority: top picks -> hot/multi-source -> official/SEC -> remaining newest.
    When Gemini primary model hits HTTP 429, hands off cleanly to GEMINI_FALLBACK_MODEL
    (labeled honestly) so all cards still receive Chinese summaries/analysis.
    """
    runtime_path = get_runtime_cache_path()
    cache = load_merged_cache(SEED_CACHE_PATH, runtime_path)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    has_provider = bool(gemini_key or openai_key)
    primary_model, thinking_level = get_gemini_config()
    fallback_model = get_gemini_fallback_model(primary_model) if gemini_key else ""
    fallback_on_429 = os.getenv("GEMINI_FALLBACK_ON_429", "true").strip().lower() != "false"
    if interval_sec is None:
        raw_interval = os.getenv("GEMINI_REQUEST_INTERVAL_SEC", "").strip()
        try:
            interval_sec = float(raw_interval) if raw_interval else DEFAULT_REQUEST_INTERVAL_SEC
        except ValueError:
            interval_sec = DEFAULT_REQUEST_INTERVAL_SEC

    pick_set = set(pick_ids)
    hot_set = set(hot_ids or [])
    ordered = sorted(stories, key=lambda s: _story_priority(s, pick_set, hot_set))

    cached_hits = 0
    live_done = 0
    fallback_done = 0
    failed = 0
    remaining_uncached = 0
    primary_exhausted = False
    rate_limited = False
    made_live_request = False

    for story in ordered:
        key = cache_key_for_story(story)
        cached = cache.get(key)
        orig_title = story.get("orig_title") or story.get("title") or ""

        if cached and isinstance(cached, dict) and cached.get("source_title") in ("", orig_title):
            ok, cleaned, _ = validate_analysis(cached, orig_title) if "title_zh" in cached else (False, {}, [])
            if ok:
                cleaned["analyzer"] = cached.get("analyzer", "已核验缓存分析")
                cleaned["verified_at"] = cached.get("verified_at", "")
                cleaned["note"] = cached.get("note", cleaned["note"])
                _attach_analysis(story, cleaned)
                cached_hits += 1
                continue

        if not has_provider or rate_limited or (max_live_calls > 0 and live_done >= max_live_calls):
            remaining_uncached += 1
            continue

        if made_live_request and interval_sec > 0:
            sleep_fn(interval_sec)

        result = None
        used_fallback = False
        while True:
            use_fb = bool(primary_exhausted and fallback_model and fallback_on_429)
            if primary_exhausted and not use_fb:
                rate_limited = True
                break
            made_live_request = True
            try:
                src_name = source_names.get(story["source"], story["source"])
                if use_fb:
                    result = analyze_story_with_env(
                        story,
                        src_name,
                        user_agent,
                        sleep_fn=sleep_fn,
                        force_model=fallback_model,
                        analyzer_note="配额接力",
                    )
                    used_fallback = True
                else:
                    result = analyze_story_with_env(story, src_name, user_agent, sleep_fn=sleep_fn)
                break
            except RateLimitError as exc:
                if not primary_exhausted and fallback_model and fallback_on_429 and exc.is_daily_quota:
                    print(f"Primary {primary_model} hit daily 429 at {story.get('id')}; handing off to {fallback_model}.")
                    primary_exhausted = True
                    continue
                if use_fb:
                    print(f"Fallback {fallback_model} also hit 429 at {story.get('id')}; pausing remaining live calls: {exc}")
                    rate_limited = True
                    break
                if exc.is_daily_quota:
                    print(f"Rate limit/quota reached at {story.get('id')}; pausing remaining live calls: {exc}")
                    rate_limited = True
                    break
                print(f"Transient HTTP 429 for {story.get('id')}; backing off 15s before 1 retry.")
                sleep_fn(min(max(exc.retry_after_sec or 15.0, 5.0), 25.0))
                try:
                    result = analyze_story_with_env(story, source_names.get(story["source"], story["source"]), user_agent, sleep_fn=sleep_fn)
                    break
                except RateLimitError:
                    if fallback_model and fallback_on_429:
                        primary_exhausted = True
                        continue
                    rate_limited = True
                    break
            except Exception as exc:
                print(f"Live AI analysis skipped for {story.get('id')}: {type(exc).__name__}: {exc}")
                failed += 1
                break

        if result:
            cache[key] = result
            live_done += 1
            if used_fallback:
                fallback_done += 1
            _attach_analysis(story, result)
            if persist_cache:
                save_cache(cache, runtime_path)
        else:
            remaining_uncached += 1

    if persist_cache and cache:
        save_cache(cache, runtime_path)

    model_label = primary_model if gemini_key else os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
    level_label = thinking_level if gemini_key else "n/a"
    stats = {
        "cached_hits": cached_hits,
        "live_done": live_done,
        "fallback_done": fallback_done,
        "failed": failed,
        "remaining_uncached": remaining_uncached,
        "rate_limited": rate_limited,
        "model": model_label if has_provider else "none",
        "thinking_level": level_label if has_provider else "none",
        "cache_path": str(runtime_path) if persist_cache else "memory_only",
    }
    print(f"AI analysis summary: {json.dumps(stats, ensure_ascii=False)}")
    return stats


def generate_daily_overview(
    stories: list[dict],
    pick_ids: list[str],
    market: dict | None,
    day_str: str,
    persist_cache: bool = True,
) -> dict | None:
    """Generate a single concise Chinese Executive Brief per day, cached in runtime cache."""
    runtime_path = get_runtime_cache_path()
    cache = load_merged_cache(SEED_CACHE_PATH, runtime_path)
    ov_key = f"__overview__{day_str}"
    cached = cache.get(ov_key)
    if isinstance(cached, dict) and cached.get("headline") and isinstance(cached.get("bullets"), list):
        return cached

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key or not stories:
        return None

    lookup = {s["id"]: s for s in stories}
    top_rows = [lookup[i] for i in pick_ids if i in lookup]
    extra = [s for s in stories if s["id"] not in set(pick_ids)][:8]
    lines = []
    for i, r in enumerate(top_rows + extra, 1):
        lines.append(f"{i}. [{r.get('kind', '')}] {r['title']} — {str(r.get('summary') or '')[:90]}")

    m_snap = []
    for it in (market or {}).get("items") or []:
        if it.get("symbol") in ("^NDX", "^GSPC", "SOXL", "NVDA", "MU", "ANT", "BTC-USD", "ETH-USD", "SOL-USD", "000300", "HSTECH"):
            pct = f"{it['pct']:+.2f}%" if it.get("pct") is not None else "—"
            m_snap.append(f"{it['label']} {pct}")
    fg = (market or {}).get("fear_greed")
    if fg:
        m_snap.append(f"恐慌贪婪 {fg['value']}({fg['label']})")
    liq = (market or {}).get("liquidity") or {}
    if liq.get("stablecoin_total_b"):
        m_snap.append(f"稳定币总市值 ${liq['stablecoin_total_b']}B")

    prompt = (
        "你是客观克制的科技与金融研究助理。严格依据下面给出的当日已核验新闻标题/摘要与公开市场快照，"
        "生成一页纸中文总览，禁止编造任何未给出的数字，禁止投资建议/喊单。\n"
        "只输出合法 JSON 对象，字段：\n"
        '{"headline":"一句话概括今日核心主线（<=32字）",'
        '"bullets":["【AI科技】...","【芯片与美股】...","【加密资金】...","【宏观/A港股】..."],'
        '"try_it":"若当天有值得亲测的AI新模型/工具，写出名称+1步验证法；没有则留空字符串"}\n\n'
        f"日期：{day_str}\n"
        f"市场快照：{' · '.join(m_snap)}\n\n"
        "核心素材：\n" + "\n".join(lines[:14])
    )
    primary_model, thinking_level = get_gemini_config()
    fb_model = get_gemini_fallback_model(primary_model)
    obj = None
    used = ""
    for mdl, level in [(primary_model, thinking_level)] + ([(fb_model, "low")] if fb_model else []):
        try:
            obj = _call_gemini(prompt, gemini_key, mdl, level)
            used = f"Gemini API（{mdl} · {level}）"
            break
        except (RateLimitError, TransientServiceError) as exc:
            print(f"Overview model {mdl} unavailable: {exc}")
            continue
        except Exception as exc:
            print(f"Overview generation skipped on {mdl}: {type(exc).__name__}: {exc}")
            break

    if not isinstance(obj, dict) or not obj.get("headline") or not isinstance(obj.get("bullets"), list):
        return None
    bullets = [str(b).strip()[:160] for b in obj["bullets"] if str(b).strip()][:5]
    if not bullets or not has_chinese(str(obj["headline"]), 4):
        return None
    entry = {
        "date": day_str,
        "headline": str(obj["headline"]).strip()[:60],
        "bullets": bullets,
        "try_it": str(obj.get("try_it") or "").strip()[:140],
        "analyzer": used,
        "verified_at": datetime.now(CST).strftime("%Y-%m-%d %H:%M CST"),
    }
    cache[ov_key] = entry
    if persist_cache:
        save_cache(cache, runtime_path)
    return entry


def translate_external_hot(ext_items: list[dict], persist_cache: bool = True) -> None:
    """Batch-translate external HN/Lobsters English titles in 1 lightweight API call."""
    if not ext_items:
        return
    runtime_path = get_runtime_cache_path()
    cache = load_merged_cache(SEED_CACHE_PATH, runtime_path)
    missing: list[tuple[str, dict]] = []
    for it in ext_items:
        title = str(it.get("title") or "").strip()
        if not title or has_chinese(title, 2):
            continue
        ekey = "__ext__" + hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
        hit = cache.get(ekey)
        if isinstance(hit, dict) and hit.get("zh"):
            it["title_zh"] = hit["zh"]
        else:
            missing.append((ekey, it))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not missing or not gemini_key:
        return

    primary_model, _ = get_gemini_config()
    fb_model = get_gemini_fallback_model(primary_model) or primary_model
    numbered = "\n".join(f"{idx}: {it['title']}" for idx, (_, it) in enumerate(missing))
    prompt = (
        "把以下 Hacker News / Lobsters 英文科技标题忠实准确翻译成简洁中文（保留专业术语如 AI 模型名、公司名、代码名，不夸大、不删改事实）。\n"
        '仅输出 JSON 对象，key 为序号字符串，value 为中文标题，如 {"0":"...","1":"..."}。\n\n'
        + numbered
    )
    try:
        res = _call_gemini(prompt, gemini_key, fb_model, "low")
    except Exception as exc:
        print(f"External hot batch translation skipped: {type(exc).__name__}: {exc}")
        return
    if not isinstance(res, dict):
        return
    updated = False
    for idx, (ekey, it) in enumerate(missing):
        zh = str(res.get(str(idx)) or "").strip()[:140]
        if zh and has_chinese(zh, 2):
            it["title_zh"] = zh
            cache[ekey] = {"zh": zh, "verified_at": datetime.now(CST).strftime("%Y-%m-%d %H:%M CST")}
            updated = True
    if updated and persist_cache:
        save_cache(cache, runtime_path)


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
