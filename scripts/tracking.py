"""Conservative bilingual matching and append-only public evidence history."""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from common import sha256_text
from publication import write_json

ALIASES = {
    "nvidia": "英伟达|nvidia", "micron": "美光|micron", "google": "谷歌|google",
    "microsoft": "微软|microsoft", "meta": "meta", "apple": "苹果|apple", "tesla": "特斯拉|tesla",
    "tsmc": "台积电|tsmc", "bitcoin": "比特币|bitcoin", "bitcoin-etf": "比特币现货ETF|spot bitcoin etf",
    "senate": "参议院|senate", "house": "众议院|house of representatives",
    "chip": r"芯片|半导体|chips?\b|semiconductor", "export": "出口|export",
    "control": "管制|限制|controls?|restrictions?", "bill": "法案|立法|bill|legislation",
    "integration": r"接入|集成|integrat(?:ed|es|ion)|adds support",
    "model": r"模型|models?\b", "launch": r"发布|推出|launch(?:ed|es)?|releases?|unveils?",
    "approval": "通过|批准|passes|approves", "earnings": "财报|业绩|earnings",
    "funding": "融资|funding", "ipo": "上市|ipo", "price": "定价|pricing",
    "lender": r"贷款方|放贷方|lenders?", "collateral": "抵押|chip-backed",
    "open-source": "开源|open.source", "invest": "投资|invests",
}
RULES = [(k,re.compile(v,re.I)) for k,v in ALIASES.items()]
GENERIC = {"the","and","for","has","new","its","from","says","with","now","model","approval"}


def tokens(title):
    text = title.lower()
    for key, pattern in RULES:
        text = pattern.sub(" "+key+" ", text)
    return set(re.findall(r"[a-z][a-z0-9.-]{2,}|\d+(?:\.\d+)+", text)) - GENERIC


def same_event(a, b):
    common = a & b
    if {"chip","export","senate"} <= common and common & {"control","house","bill"}:
        return True
    if {"openai","lender","collateral"} <= common:
        return True
    # A shared vendor and product family alone do not identify a release.
    if "launch" in common:
        names = common - {"launch","model","google","gemini","openai","gpt","anthropic","claude",
                          "microsoft","nvidia","apple","meta","chip","bitcoin","open-source","price"}
        if not names:
            return False
    if ("integration" in a) != ("integration" in b):
        return False
    if not common & {"launch","integration","earnings","ipo","price","funding","open-source","export","control","invest","lender","collateral"}:
        return False
    if {t for t in a if re.search(r"\d",t)} != {t for t in b if re.search(r"\d",t)}:
        return False
    return len(common) >= 3 and len(common) >= .72 * min(len(a),len(b)) and bool(
        common & {"openai","anthropic","claude","google","nvidia","microsoft","meta","bitcoin","tesla","tsmc","micron"})


def link_events(rows, folder, now):
    history = {}
    candidates = []
    for path in sorted(folder.glob("????-??-??.json"),reverse=True)[:15]:
        for row in json.loads(path.read_text())["stories"]:
            if not row.get("translated"):
                continue
            event = row.get("event_id",row["id"])
            history.setdefault(row["id"],event)
            candidates.append((event,row,tokens(row.get("orig_title") or row["title"])))
    for row in rows:
        keys = tokens(row["orig_title"])
        related = {r["id"] for r in row.get("coverage",[])}
        event = history.get(row["id"])
        if not event:
            event = next((eid for eid,old,tags in candidates if old["id"] in related or
                          (abs(datetime.fromisoformat(row["time"])-datetime.fromisoformat(old["time"])) <= timedelta(days=7)
                           and same_event(keys,tags))), row["id"])
        row["event_id"] = event
        candidates.append((event,row,keys))


def enrich(rows, folder, now):
    groups = defaultdict(dict)
    seen = {}
    for path in sorted(folder.glob("????-??-??.json"),reverse=True)[:15]:
        for old in json.loads(path.read_text())["stories"]:
            if not old.get("translated"):
                continue
            seen.setdefault(old["id"],old)
            groups[old.get("event_id",old["id"])][old["id"]] = old
    for row in rows:
        old = seen.get(row["id"],{})
        row["first_seen"] = old.get("first_seen",old.get("time",now.isoformat(timespec="seconds")))
        row["correction"] = bool(re.search(r"更正|勘误|撤回|\bcorrection\b|\bretract", row["orig_title"],re.I))
        groups[row["event_id"]][row["id"]] = row
    for row in rows:
        stories = sorted(groups[row["event_id"]].values(),key=lambda r:r["time"])
        row["first_report"] = stories[0]["id"] == row["id"]
        row["timeline"] = [{k:r[k] for k in ("id","title","source","time","url")} for r in stories
                           if r["id"]!=row["id"]][-12:]
        prior = seen.get(row["id"])
        if prior and prior.get("revision")!=row.get("revision"):
            row["previous_summary"] = prior.get("summary","")
        elif prior and prior.get("previous_summary"):
            row["previous_summary"] = prior["previous_summary"]


def save_version(folder, row):
    if not row.get("translated"):
        return
    data = {k:v for k,v in row.items() if k not in ("hot","coverage","timeline","previous_summary","also_reported_by")}
    key = sha256_text(json.dumps(data,ensure_ascii=False,sort_keys=True))
    dest = folder / "versions" / row["time"][:7] / (key+".json")
    if not dest.exists():
        dest.parent.mkdir(parents=True,exist_ok=True)
        write_json(dest,data)


def backfill_events(folder):
    """Add event metadata to pre-migration articles without changing the underlying reports."""
    if (folder / "index.json").exists() and json.loads((folder / "index.json").read_text()).get("events_version")==1:
        return
    files = sorted(folder.glob("????-??-??.json"))
    old = []
    linked = []
    for path in files:
        payload = json.loads(path.read_text())
        for row in payload["stories"]:
            if not row.get("translated"):
                continue
            terms = tokens(row.get("orig_title") or row["title"]) | tokens(row["title"])
            record = (row,terms)
            if row.get("event_id"):
                linked.append(record)
            else:
                old.append((path,payload,record))
    dirty = {}
    for path,payload,(row,terms) in old:
        stamp = datetime.fromisoformat(row["time"])
        row["event_id"] = next((item["event_id"] for item,tags in linked
            if row["id"]==item["id"] or (abs(stamp-datetime.fromisoformat(item["time"]))<=timedelta(days=7)
            and same_event(terms,tags))),row["id"])
        linked.append((row,terms))
        dirty[path] = payload
    if not dirty:
        return
    groups = defaultdict(dict)
    for row,_ in linked:
        groups[row["event_id"]].setdefault(row["id"],row)
    for _,_,(row,_) in old:
        group = sorted(groups[row["event_id"]].values(),key=lambda r:r["time"])
        row["first_report"] = group[0]["id"] == row["id"]
        row["timeline"] = [{k:r[k] for k in ("id","title","source","time","url") if k in r}
                           for r in group if r["id"]!=row["id"]][-12:]
    for path,payload in dirty.items():
        write_json(path,payload)


def archive_indexes(folder, dates):
    months = defaultdict(list)
    for info in dates:
        day = info["date"]
        rows = json.loads((folder/(day+".json")).read_text())["stories"]
        for row in rows:
            if row.get("translated"):
                months[day[:7]].append({k:row[k] for k in ("id","time","title","source","tickers","summary","kind","tags","category","url","event_id","analysis","first_report","hot","facts_url","first_seen","revision","orig_title","coverage","timeline","correction","previous_summary","also_reported_by","translated") if k in row})
    target = folder / "months"
    target.mkdir(exist_ok=True)
    for month, rows in months.items():
        write_json(target/(month+".json"),rows)


def market_history(folder, market):
    path = folder / "markets.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    if market.get("items"):
        day = market["updated"][:10]
        values = data.setdefault(day,{})
        values.update({item["symbol"]: item["price"] for item in market["items"] if item.get("price") is not None})
        for flow in (market.get("liquidity") or {}).get("flows",[]):
            for point in flow.get("history",[]) + [flow]:
                data.setdefault(point["day"],{})["ETF-"+flow["coin"]] = point["usd_m"]
        write_json(path,data)
    return {day:data[day] for day in sorted(data)[-14:]}
