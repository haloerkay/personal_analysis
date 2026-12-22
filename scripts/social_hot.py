"""Read okdata's CC BY 4.0 trend snapshots, independently of the news archive."""
import csv
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from common import CST, fetch_raw_bytes
from publication import write_json
from tracking import same_event, tokens

USER_AGENT = "Pulse/1.0 (+https://github.com/haloerkay/personal_analysis)"
BASE = "https://okdata.online/data/trends/"
PLATFORMS = ("xiaohongshu", "douyin", "bilibili")
PAGES = {
    "douyin-index-rising": "douyin/index-rising",
    "douyin-challenges": "douyin/challenges",
    "douyin-videos-low-fan": "douyin/videos-low-fan",
    "douyin-videos-high-like": "douyin/videos-high-like",
    "x": "x",
    "x-us": "x/us",
}
EXTRA = {name: name.split("-")[0] for name in (*PAGES, "bilibili-videos")}
VIDEO = {"douyin-videos-low-fan", "douyin-videos-high-like"}
X_BOARDS = {"x", "x-us"}

CREDIT = {"creator": "okdata", "source": "https://okdata.online/zh/tools/hot-search/",
          "license": "https://creativecommons.org/licenses/by/4.0/", "changes": "筛选、归类、合并与排名对比"}
TOPICS = {
    "AI 工具": r"Claude\s*Code|Codex|Cursor|Copilot|Antigravity|智能体|AI\s*(?:编程|工具|应用|办公|绘图)|Agent|MCP|GitHub|API价格|开源项目|可灵|豆包|即梦",
    "AI 科技": r"人工智能|大模型|语言模型|多模态|生成式|具身智能|推理模型|OpenAI|Anthropic|DeepSeek|深度求索|Gemini|Claude|Kimi|千问|Qwen|智谱|MiniMax|DeepMind|(?<![a-z])(?:AI|GPT|LLM|AGI|Grok)(?![a-z])",
    "芯片与美股": r"semiconductor|micron|nasdaq|tesla|芯片|半导体|英伟达|英特尔|台积电|美光|海力士|内存|显卡|光刻机|算力|博通|美股|纳指|纳斯达克|标普|道指|华尔街|特斯拉|马斯克|谷歌|微软|NVIDIA|NVDA|TSMC|ASML|HBM|(?<![a-z])(?:AMD|GPU|CPU)(?![a-z])",
    "加密市场": r"bitcoin|ethereum|crypto|加密货币|加密资产|比特币|以太坊|稳定币|区块链|币安|币圈|数字货币|链上|Solana|(?<![a-z])(?:ETH|BTC|USDT|USDC|OKX)(?![a-z])",
    "宏观经济": r"federal reserve|\bfed\b|inflation|央行|美联储|非农|降息|加息|通胀|利率|汇率|人民币|美债|金价|黄金价格|油价|原油|关税|港股|A股|沪指|大盘|GDP|CPI|PPI|ETF|经济增速|经济工作会议",
    "消费科技": r"智能眼镜|机器人|无人驾驶|自动驾驶|新能源车|新能源汽车|华为|小米|iPhone|MacBook|安卓|折叠屏|手机评测|苹果公司|苹果发布|无人机|大疆|数码相机",
}
RULES = [(name, re.compile(pattern, re.I)) for name, pattern in TOPICS.items()]


def key(title):
    return re.sub(r"[\W_]", "", title.casefold())


def category(title):
    text = re.sub(r"\s+", " ", title)
    for name, regex in RULES:
        if regex.search(text):
            return name
    return ""


def parse(rows, stamp, now, name=""):
    at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    limit = timedelta(days=7) if name in X_BOARDS else timedelta(hours=48)
    if not at.tzinfo or not -timedelta(minutes=5) <= now-at < limit:
        raise ValueError("outdated or invalid sample")
    items, seen, ranks = [], set(), set()
    for row in rows:
        title = " ".join(row["name"].split())
        rank = int(row["rank"])
        if rank not in range(1, 101) or rank in ranks:
            raise ValueError("invalid chart")
        ranks.add(rank)
        if not title or len(title) > 280:
            continue
        item = {"title": title, "rank": rank}
        if name in VIDEO:
            if re.fullmatch(r"[0-9]{15,22}", str(row.get("video", ""))):
                item["video"] = str(row["video"])
            if type(row.get("plays")) is int and 0 <= row["plays"] < 10**12:
                item["plays"] = row["plays"]
        identity = item.get("video") or title.casefold()
        if identity not in seen:
            seen.add(identity)
            items.append(item)
    if not items:
        raise ValueError("empty chart")
    return {"at": at.astimezone(CST).isoformat(timespec="seconds"),
            "items": sorted(items, key=lambda item: item["rank"])}


def daily(raw, day, now):
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    stamps = {r["read_at_utc"] for r in rows}
    if len(stamps) != 1:
        raise ValueError("mixed snapshots")
    board = parse(rows, stamps.pop(), now)
    if board["at"][:10] != day or len(board["items"]) < 5:
        raise ValueError("wrong date or partial chart")
    return board


def request(path):
    return fetch_raw_bytes(BASE+path, USER_AGENT, 8)


def page_board(name, now):
    """Use the public Dataset's ordered items for ranks beyond the JSON top ten and video IDs."""
    url = CREDIT["source"] + PAGES[name] + "/"
    html = fetch_raw_bytes(url, USER_AGENT, 8).decode()
    stamp = re.search(r"读取于\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", html)
    if not stamp:
        raise ValueError("missing sample time")
    at = datetime.fromisoformat(stamp[1]).replace(tzinfo=CST)
    scripts = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    nodes = [node for script in scripts for node in json.loads(script).get("@graph", [])]
    if not any(node.get("@type") == "Dataset" and node.get("url") == url and
               node.get("license") == CREDIT["license"] for node in nodes):
        raise ValueError("missing dataset attribution")
    listing = next(node for node in nodes if node.get("@type") == "ItemList")
    rows = []
    for item in listing["itemListElement"]:
        row = dict(rank=item["position"], name=item["name"])
        video = re.fullmatch(r"https://www\.douyin\.com/video/([0-9]{15,22})", item.get("url", ""))
        if video:
            row["video"] = video[1]
        rows.append(row)
    return parse(rows, at.isoformat(), now, name)


def merge_snapshot(boards, name, incoming):
    old = boards.get(name)
    if old and old["at"][:16] == incoming["at"][:16]:
        # The page has links, while latest.json has play counts. Only combine exact matches.
        if name in VIDEO:
            plays = {(i["rank"], i["title"]): i["plays"] for i in old["items"] + incoming["items"]
                     if "plays" in i}
            target = incoming if any("video" in i for i in incoming["items"]) else old
            for item in target["items"]:
                identity = (item["rank"], item["title"])
                if identity in plays:
                    item["plays"] = plays[identity]
            boards[name] = target
        elif len(incoming["items"]) > len(old["items"]):
            boards[name] = incoming
    elif not old or old["at"] < incoming["at"]:
        boards[name] = incoming


def collect(now):
    days = [(now.astimezone(CST).date()-timedelta(days=i)).isoformat() for i in range(2)]
    boards = {}
    with ThreadPoolExecutor(5) as pool:
        jobs = {(platform, day): pool.submit(request, f"{platform}/{day}.csv")
                for day in days for platform in PLATFORMS}
        extra = pool.submit(request, "latest.json")
        pages = {name: pool.submit(page_board, name, now) for name in PAGES}
        for (platform, day), job in jobs.items():
            try:
                board = daily(job.result(), day, now)
            except Exception as exc:
                print("Trends unavailable", platform, day, type(exc).__name__)
                continue
            if platform not in boards:
                boards[platform] = board
            else:
                yesterday = {key(x["title"]): x["rank"] for x in board["items"]}
                for item in boards[platform]["items"]:
                    item["previous"] = yesterday.get(key(item["title"]))
        for name, job in pages.items():
            try:
                merge_snapshot(boards, name, job.result())
            except Exception as exc:
                print("Trend page unavailable", name, type(exc).__name__)
        try:
            for board in json.loads(extra.result())["boards"]:
                name = board["id"]
                if name in EXTRA or name in PLATFORMS:
                    try:
                        plays = (board.get("heat") or {}).get("zh") == "播放"
                        rows = (dict(rank=r["rank"], name=r["zh"], plays=r.get("heat") if plays else None)
                                for r in board["items"])
                        snapshot = parse(rows, board["fetched_at"], now, name)
                        if name in EXTRA or snapshot["at"][:10] > boards.get(name, {}).get("at", "")[:10]:
                            merge_snapshot(boards, name, snapshot)
                    except (TypeError, KeyError, ValueError, AttributeError):
                        continue
        except Exception as exc:
            print("Supplementary trends unavailable", type(exc).__name__)
    return boards


def related(a, b):
    x, y = key(a), key(b)
    if not x or not y or ("不" in x) != ("不" in y):
        return False
    if re.findall(r"\d+(?:\.\d+)*", a) != re.findall(r"\d+(?:\.\d+)*", b):
        return False
    if x == y:
        return True
    if min(len(x), len(y)) >= 6 and SequenceMatcher(None, x, y).ratio() >= .79:
        return True
    return same_event(tokens(a), tokens(b))


def news_match(a, b):
    # Distinct model identifiers can link different coverage of the same model.
    models = r"gpt[- ]?[a-z0-9.]+|(?:kimi|deepseek|claude|gemini)[- ]?[a-z]?\d+(?:\.\d+)*"
    left, right = (set(re.findall(models, title.casefold())) for title in (a, b))
    return bool(left & right) or related(a, b)


def focus(boards, stories):
    groups = []
    for name in (*PLATFORMS, *EXTRA):
        board = boards.get(name)
        if not board or board.get("delayed"):
            continue
        for item in board["items"]:
            title = item["title"]
            topic = category(title)
            if not topic:
                continue
            group = next((g for g in groups if related(g["title"], title)), None)
            if group is None:
                group = dict(title=title, topic=topic, hits=[], news=[])
                groups.append(group)
            platform = EXTRA.get(name, name)
            if not any(h["platform"] == platform for h in group["hits"]):
                hit = dict(platform=platform, board=name, rank=item["rank"], title=title)
                if "video" in item:
                    hit["video"] = item["video"]
                group["hits"].append(hit)
    for group in groups:
        for s in stories:
            if any(news_match(hit["title"], s["title"]) for hit in group["hits"]):
                group["news"].append(s["id"])
                if len(group["news"]) == 3:
                    break
    return sorted(groups, key=lambda g: (-len(g["hits"]), min(h["rank"] for h in g["hits"])))


def build(folder, now, stories):
    path = folder / "social.json"
    boards = collect(now)
    if path.exists():
        try:
            saved = json.loads(path.read_text())["boards"]
            for name in (*PLATFORMS, *EXTRA):
                if name not in saved:
                    continue
                old = saved[name]
                if name in PAGES or old["at"] > boards.get(name, {}).get("at", ""):
                    try:
                        rows = (dict(i, name=i["title"]) for i in old["items"])
                        merge_snapshot(boards, name, parse(rows, old["at"], now, name))
                    except (ValueError, TypeError, KeyError):
                        continue
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            print("Cached trends unavailable")
    if boards:
        if "bilibili-videos" in boards:
            board = boards["bilibili-videos"]
            board["items"] = [i for i in board["items"] if category(i["title"])]
        for name in X_BOARDS & boards.keys():
            board = boards[name]
            board["delayed"] = now - datetime.fromisoformat(board["at"]) > timedelta(hours=8)
        write_json(path, {"credit": CREDIT, "boards": boards})
    print("Trends", {name: len(b["items"]) for name, b in boards.items()})
    return {"credit": CREDIT, "boards": {k: v for k,v in boards.items() if k in PLATFORMS or k in PAGES},
            "times": {k: v["at"] for k,v in boards.items()}, "focus": focus(boards, stories)}
