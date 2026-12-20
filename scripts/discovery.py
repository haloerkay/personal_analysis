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
                         source=source["id"], source_name=source["name"], category=0, tags=[0], tickers=[],
                         title=title, orig_title=title, summary=desc[:180], raw_summary=desc[:1500],
                         revision=sha256_text(title+"\n"+desc), translated=source["format"]=="hf_models",
                         kind="研究" if source["format"]=="hf_papers" else "官方", analysis=None,
                         also_reported_by=[], max_items=source["max_items"]))
    if source['format']=='antigravity' and 'rn-date' not in raw.decode('utf8'):
        raise ValueError("Unexpected Antigravity response")
    return rows
