"""Source-specific collectors for official releases, public models and papers."""
import json
import re
from datetime import datetime, timedelta
from urllib.parse import quote
from common import CST, sha256_text, strip_html
from events import plain


def entries(source, raw):
    fmt = source["format"]
    if fmt == "antigravity":
        for match in re.finditer(r'<time class="rn-date[^"]*" datetime="(\d{4}-\d\d-\d\d)"[^>]*>.*?</time>.{0,500}?<h3[^>]*>(.*?)</h3>.{0,300}?<p>(.*?)</p>', raw, re.S):
            day, title, desc = match.groups()
            yield day+"T00:00:00+08:00", "Antigravity · "+plain(title), plain(desc), source["url"]
    elif fmt == "hf_papers":
        for item in json.loads(raw):
            pid = item["paper"]["id"]
            if re.fullmatch(r"\d{4}\.\d{4,6}", pid):
                yield item["publishedAt"], item["title"], item["summary"], "https://huggingface.co/papers/"+pid
    elif fmt == "hf_models":
        for item in json.loads(raw):
            if item.get("private") or not item.get("createdAt"):
                continue
            name = item["id"]
            if not re.fullmatch(r"[\w.-]+/[\w.-]+",name):
                continue
            task = item.get("pipeline_tag") or ""
            title = source["name"].split(" · ")[0]+" 新增模型仓库 "+name
            summary = "模型仓库 "+name+" 已创建。仓库创建时间不代表正式发布或权重已开放。"
            if task:
                summary += " 任务标签为 "+task+"。"
            yield item["createdAt"], title, summary, "https://huggingface.co/"+quote(name)
    elif fmt == "gh_repos":
        min_stars = int(source.get("min_stars", 500))
        for item in json.loads(raw).get("items", []):
            if item.get("private") or item.get("fork") or not item.get("created_at"):
                continue
            stars = int(item.get("stargazers_count") or 0)
            name = str(item.get("full_name") or "").strip()
            if stars < min_stars or not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
                continue
            owner = name.split("/", 1)[0]
            label = {"openai": "OpenAI", "anthropics": "Anthropic"}.get(owner.lower(), owner)
            desc = plain(str(item.get("description") or "")).strip()
            lang = str(item.get("language") or "").strip()
            created_day = str(item["created_at"])[:10]
            title = f"{label} 新开源仓库 {name}（{stars:,}★）"
            parts = [f"开源于 {created_day}"]
            if lang:
                parts.append(f"主语言 {lang}")
            if desc:
                parts.append(f"简介：{desc[:120]}")
            parts.append("GitHub 公开元数据，生产可用性请核对仓库说明。")
            yield item["created_at"], title, "；".join(parts), f"https://github.com/{name}"
    else:
        raise ValueError("Unknown source format")


def collect(source, raw, now):
    rows = []
    for stamp, title, desc, url in entries(source, raw.decode("utf-8")):
        dt = datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(CST)
        if not now-timedelta(days=7) <= dt <= now:
            continue
        desc = strip_html(desc)
        rows.append(dict(id=sha256_text(url)[:16], url=url, time=dt.isoformat(),
                         source=source["id"], source_name=source["name"], category=0, tags=[0],
                         tickers=["ANT"] if source["format"]=="gh_repos" and title.startswith("Anthropic ") else [],
                         title=title, orig_title=title, summary=desc[:180], raw_summary=desc[:1500],
                         revision=sha256_text(title+"\n"+desc), translated=source["format"] in ("hf_models","gh_repos"),
                         kind="研究" if source["format"]=="hf_papers" else "官方", analysis=None,
                         also_reported_by=[], max_items=source["max_items"]))
    if source['format']=='antigravity' and 'rn-date' not in raw.decode('utf8'):
        raise ValueError("Unexpected Antigravity response")
    return rows
