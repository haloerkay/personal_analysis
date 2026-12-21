"""Build the AI tools desk from published stories, stable SDK releases and text API rates."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
import re
import urllib.request

from common import CST, fetch_raw_bytes, MAX_FEED_BYTES
from publication import write_json

REPOS = {
    "modelcontextprotocol/python-sdk": ("MCP Python SDK", "mcp"),
    "modelcontextprotocol/typescript-sdk": ("MCP TypeScript SDK", "mcp"),
    "openai/openai-agents-python": ("OpenAI Agents SDK · Python", "agents"),
    "anthropics/claude-agent-sdk-python": ("Claude Agent SDK · Python", "agents"),
    "microsoft/agent-framework": ("Microsoft Agent Framework", "agents"),
    "openai/codex": ("OpenAI Codex", "coding"),
    "anthropics/claude-code": ("Claude Code", "coding"),
}


def topics(story):
    title, source = story["title"], story["source"]
    if story.get("category") != 0 or not story.get("translated"):
        return []
    if re.search(r"年度回顾|周报|研究简报|研究者介绍|财报|股价|行业报告|融资|峰会|传闻", title):
        return []
    if story.get("kind") == "聚合" and story.get("summary") in ("", "详见来源原文。", None):
        return []
    if source.startswith("hf_") and source not in {"hf_blog", "hf_papers"}:
        return ["models"]
    groups = []
    update = re.search(r"发布|推出|上线|新增|接入|更新|升级|开放|开源|支持|集成|停用|下线|登陆|适配|预览|公测|launch|release", title, re.I)
    if re.search(r"\bMCP\b|Model Context Protocol|模型上下文协议", title, re.I | re.ASCII):
        groups.append("mcp")
    if source in {"codex_releases", "claude_releases", "cursor_updates", "antigravity"} or (
        update and re.search(r"Codex|Claude Code|Cursor|Copilot|Antigravity|Windsurf|编程助手|编程工具|代码编辑器|代码扫描|生成代码|编程代理", title, re.I)
    ):
        groups.append("coding")
    if update and re.search(r"\bagents?\b|智能体|智能代理", title, re.I | re.ASCII):
        groups.append("agents")
    if re.search(r"API|token|令牌|百万词元", title, re.I) and re.search(r"价格|定价|降价|涨价|费率|收费|计费|免费|美元|调价", title):
        groups.append("pricing")
    if not groups and re.search(r"发布|推出|上线|更新|升级|开放|开源|预览|公测|launch|release", title, re.I) and re.search(
        r"模型|LLM|GPT[- ]?\d|Gemini|Qwen|豆包|通义千问|DeepSeek[- ]?[VR]\d|Claude (Opus|Sonnet|Haiku)|大语言模型", title, re.I
    ) and not re.search(r"论文|回顾|排行榜|研究报告|评测", title):
        groups.append("models")
    return groups


def prices(data):
    rows = {}
    for item in data["data"]:
        try:
            key, arch, rate = item["id"], item["architecture"], item["pricing"]
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", key, re.ASCII) or ".." in key:
                continue
            if arch["output_modalities"] != ["text"] or "text" not in arch["input_modalities"]:
                continue
            amounts = [Decimal(str(rate[field])) for field in ("prompt", "completion")]
            if not all(v.is_finite() and 0 <= v < 1000 for v in amounts):
                continue
            rows[key] = dict(id=key, name=item["name"].strip()[:100], created=int(item["created"]),
                             context=int(item.get("context_length") or 0),
                             input=float(amounts[0]*1000000), output=float(amounts[1]*1000000))
        except (KeyError, TypeError, AttributeError, ValueError, InvalidOperation, OverflowError):
            continue
    return sorted(rows.values(), key=lambda m: -m["created"])


def release(repo, data):
    name, group = REPOS[repo]
    url = data["html_url"]
    if data.get("draft") or data.get("prerelease") or not url.startswith(f"https://github.com/{repo}/releases/tag/"):
        raise ValueError("invalid stable release")
    stamp = datetime.fromisoformat(data["published_at"].replace("Z", "+00:00")).astimezone(CST)
    note = ""
    for line in (data.get("body") or "").splitlines():
        if line.startswith("```"):
            break
        line = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"\([#,\d\s]+\)|\([0-9a-f]{7,}\)|[*`]", "", line).strip(" -")
        if len(line) >= 24 and not line.startswith("#") and "http" not in line:
            note = line[:350]
            break
    groups = [group]
    if group != "mcp" and re.search(r"\bMCP\b", note):
        groups.append("mcp")
    return dict(id=hashlib.sha256(url.encode()).hexdigest()[:16], title=f"{name} 发布 {data['tag_name'][:64]}",
                source=repo, kind="官方", time=stamp.isoformat(), category=0, tags=[0],
                url=url, productTopics=groups, summary=note)


def fetch_source(source):
    try:
        if source == "rates":
            return prices(json.loads(fetch_raw_bytes("https://openrouter.ai/api/v1/models", "Pulse", 12)))
        headers = {"User-Agent": "Pulse"}
        if os.getenv("GH_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
        req = urllib.request.Request(f"https://api.github.com/repos/{source}/releases/latest", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as response:
            return release(source, json.loads(response.read(MAX_FEED_BYTES)))
    except Exception as exc:
        print("Product source unavailable", source, type(exc).__name__)
        return None


def refresh(archive, now):
    path = archive / "products.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    cutoff = (now.date()-timedelta(days=29)).isoformat()
    releases = {s["url"]: s for s in cache.get("releases", []) if s["time"] >= cutoff}
    stale = []
    if os.getenv("PRODUCTS_LIVE") == "true":
        with ThreadPoolExecutor(max_workers=4) as pool:
            sources = ["rates", *REPOS]
            for key, item in zip(sources, pool.map(fetch_source, sources)):
                if not item:
                    stale.append(key)
                elif key == "rates":
                    cache.update(prices=item, pricedAt=now.isoformat(timespec="minutes"))
                elif item["url"] not in releases and cutoff <= item["time"] <= now.isoformat():
                    releases[item["url"]] = item
    else:
        stale.append("rates")
    cache.update(releases=list(releases.values()), unavailable=stale)
    return cache


def release_notes(cache):
    return [{"title": row["summary"], "url": row["url"]} for row in cache["releases"]
            if row["summary"] and not row.get("summary_zh")]


def build_products(archive, now, cache, translations):
    translated = {note["url"]: note["title_zh"] for note in translations if note.get("title_zh")}
    for row in cache["releases"]:
        if row["url"] in translated:
            row["summary_zh"] = translated[row["url"]]
    write_json(archive / "products.json", cache)
    seen, items = set(), []
    for day in range(30):
        path = archive / ((now.date()-timedelta(days=day)).isoformat()+".json")
        if not path.exists():
            continue
        for story in json.loads(path.read_text())["stories"]:
            groups = topics(story)
            if not groups or seen.intersection((story["id"], story["url"], story.get("event_id"))):
                continue
            seen.update((story["id"], story["url"]))
            if story.get("event_id"):
                seen.add(story["event_id"])
            items.append(dict(story, productTopics=groups))
    for row in cache["releases"]:
        if row["url"] not in seen:
            items.append(dict(row, summary=row.get("summary_zh") or row["summary"]))
    items.sort(key=lambda s: s["time"], reverse=True)
    return {"prices": cache.get("prices", []), "pricedAt": cache.get("pricedAt"),
            "unavailable": cache["unavailable"], "items": items}
