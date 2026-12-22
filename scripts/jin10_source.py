"""Collect the authorized public subset separately from models, caches and web assets."""
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

from common import CST, is_major_crypto_news, sha256_text
from jin10 import Jin10
from publication import write_json

NAMES = {"jin10_flash":"金十快讯", "jin10_news":"金十资讯"}
FLASH_CAP = 10
FLASH_PRIORITY = re.compile(r"美联储|央行|降息|加息|降准|CPI|PCE|非农|GDP|利率|关税|出口管制|OpenAI|Anthropic|DeepSeek|英伟达|NVDA|美光|台积电|HBM|标普500|纳指|道指|上证|沪深300|恒生", re.I)
MACRO = re.compile(r"美元指数|黄金|白银|外汇|原油|欧佩克|OPEC|布伦特|美股|股指期货|美指|金价|油价|金银|日经|人民币|标普|道指|PMI|PPI|GDP|经济数据|就业|失业率|零售销售|LPR|财新|降准|欧洲央行",re.I)
IGNORE = re.compile(r"扫码|点击查看|立即订阅|广告推广|金十图示|排行一览|财经早餐|期货早餐|要闻速递|会员专享|金十VIP|点击进入|直播中|点击收听|金十数据APP",re.I)


def clean(value):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(str(value or ""))).split())


def stamp(value):
    dt = datetime.fromisoformat(value)
    return dt.astimezone(CST) if dt.tzinfo else dt.replace(tzinfo=CST)


def article(item, sid, now, tags_for, symbols_for):
    url = item["url"]
    feed = "flash" if sid=="jin10_flash" else "xnews"
    if not re.fullmatch(r"https://"+feed+r"\.jin10\.com/[\w./-]+",url):
        return
    at = stamp(item["time"])
    if not now-timedelta(hours=36) <= at <= now+timedelta(minutes=2):
        return
    title, body = clean(item.get("title")), clean(item.get("introduction"))
    if feed=="flash":
        body = clean(item["content"])
        headline = re.match(r"^【(.{3,100}?)】",body)
        if headline:
            title, body = headline[1], body[headline.end():]
        body = re.sub(r"^金十数据\d+月\d+日讯[，,]?\s*", "", body)
        if not title:
            title = re.split(r"[。！？]",body,1)[0]
            if len(title)>96:
                title = title[:96]+"…"
    text = title+" "+body
    if not re.search("[一-龥]",title) or IGNORE.search(text):
        return
    tags = tags_for(sid,title) or tags_for(sid,text)
    if re.search(r"晶圆厂|芯片制造|HBM|存储芯片",title,re.I) and 1 not in tags:
        tags.insert(0,1)
    if 2 in tags and (not re.search(r"比特币|以太坊|以太币|稳定币|加密(?:货币|资产|市场|交易|行业|基金|公司)|虚拟货币|区块链|数字货币|币安|链上资产|BTC|ETH|SOL\b|USDC|USDT|Solana|DeFi",text,re.I) or not is_major_crypto_news(text)):
        tags.remove(2)
    if not tags and MACRO.search(text):
        tags = [3]
    if not tags:
        return
    if feed=="flash" and tags[0]==3 and not re.search(
            r"利率|通胀|非农|CPI|PCE|PPI|PMI|GDP|美联储|央行|联储|降息|加息|关税|出口管制|"
            r"国债|美债|原油|欧佩克|LPR|就业|失业率|美元指数|现货黄金|离岸人民币|"
            r"纳指|标普500|道指|沪深300|恒生科技指数|创业板指",title,re.I):
        return
    if body.rstrip("。！？") == title:
        body = title
    if len(body)>420:
        body = body[:420]+"…"
    return dict(id=sha256_text(url)[:16], url=url, source=sid,source_name=NAMES[sid],kind="媒体",
                title=title,orig_title=title,summary=body or title,translated=True,
                time=at.isoformat(timespec="seconds"),category=tags[0],tags=tags,tickers=symbols_for(text,sid),
                revision=sha256_text(title+"\n"+body),also_reported_by=[])


def event(item, now):
    at = stamp(item["pub_time"])
    title = clean(item["title"])
    if not title or at.date()<now.date() or at>=now+timedelta(days=7):
        return
    result = dict(title=title, time=at.isoformat(timespec="minutes"), source="金十数据",
                  star=max(0,min(5,int(item.get("star") or 0))))
    for key in ("previous","consensus","actual","revised"):
        value = item.get(key)
        result[key] = clean(str(value))[:60] if value is not None else ""
    return result


def collect(path):
    client = Jin10()
    data = {}
    for tool, count in (("list_flash",3), ("list_news",1), ("list_calendar",1)):
        records = []
        try:
            for page in client.pages(tool,{},count):
                items = page if tool=="list_calendar" else page["items"]
                if not isinstance(items,list):
                    raise ValueError("Invalid response")
                records.extend(items)
                data[tool] = records
                write_json(path,data)
        except (KeyError,TypeError,ValueError,RuntimeError,OSError) as exc:
            print(tool, type(exc).__name__,getattr(exc,"code",""))
        print(tool,len(records))


def integrate(rows,states,now,tags_for,symbols_for):
    path = os.getenv("JIN10_SNAPSHOT")
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text())
    except (OSError,ValueError):
        data = {}
    normalize = lambda t: re.sub(r"\W","",t.casefold())
    seen = {normalize(r["title"]):r for r in rows}
    urls = {r["url"] for r in rows}
    fresh = []
    for sid in ("jin10_news","jin10_flash"):
        tool = sid.replace("jin10_", "list_")
        state = dict(id=sid,name=NAMES[sid],status="ok" if tool in data else "failed",mode="focused",count=0)
        states.append(state)
        picked = []
        for item in data.get(tool,[]):
            try:
                r = article(item,sid,now,tags_for,symbols_for)
            except (ValueError,KeyError,TypeError):
                continue
            if not r or r["url"] in urls:
                continue
            urls.add(r["url"])
            key = normalize(r["title"])
            other = seen.get(key)
            if other and len(key)>=10 and not other["source"].startswith("jin10_"):
                other.setdefault("coverage",[]).append({k:r[k] for k in ("id","time","title","url","source")})
                labels = other.setdefault("also_reported_by",[])
                if NAMES[sid] not in labels:
                    labels.append(NAMES[sid])
                    other["hot"]["sources_count"] = 1+len(labels)
                    other["hot"]["has_signal"] = True
                continue
            if other and (other["summary"]==r["summary"] or (len(key)>=10 and other["source"]!=sid)):
                continue
            seen[key] = r
            picked.append(r)
        if sid == "jin10_flash" and len(picked) > FLASH_CAP:
            picked.sort(key=lambda r: (bool(FLASH_PRIORITY.search(r["title"])), r["time"]), reverse=True)
            picked = picked[:FLASH_CAP]
        fresh.extend(picked)
        state["count"] = len(picked)
    events = {}
    for item in data.get("list_calendar",[]):
        try:
            ev = event(item,now)
            if ev:
                events[ev["time"],ev["title"]] = ev
        except (ValueError,KeyError,TypeError):
            continue
    return fresh, sorted(events.values(),key=lambda e:e["time"]), "list_calendar" in data


if __name__ == "__main__":
    try:
        collect(Path(sys.argv[1]))
    except (KeyError,TypeError,ValueError,RuntimeError,OSError) as exc:
        print("Jin10 unavailable", type(exc).__name__,getattr(exc,"code",""))
        sys.exit(1)
