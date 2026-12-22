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

BASE = "https://okdata.online/data/trends/"
PLATFORMS = ("xiaohongshu", "douyin", "bilibili")
EXTRA = {"douyin-index-rising": "douyin", "douyin-index-topics": "douyin", "bilibili-videos": "bilibili"}
CREDIT = {"creator": "okdata", "source": "https://okdata.online/zh/tools/hot-search/",
          "license": "https://creativecommons.org/licenses/by/4.0/", "changes": "筛选、归类、合并与排名对比"}
TOPICS = {
    "AI 工具": r"Claude Code|Codex|Cursor|Copilot|Antigravity|智能体|AI编程|AI工具|AI应用|AI办公|AI绘图|Agent|MCP|GitHub|API价格|开源项目|可灵|豆包|即梦",
    "AI 科技": r"人工智能|大模型|语言模型|多模态|生成式|具身智能|推理模型|OpenAI|Anthropic|DeepSeek|深度求索|Gemini|Claude|Kimi|千问|Qwen|智谱|MiniMax|DeepMind|(?<![a-z])(?:AI|GPT|LLM|AGI|Grok)(?![a-z])",
    "芯片与美股": r"芯片|半导体|英伟达|英特尔|台积电|美光|海力士|内存|显卡|光刻机|算力|博通|美股|纳指|纳斯达克|标普|道指|华尔街|特斯拉|马斯克|谷歌|微软|NVIDIA|NVDA|TSMC|ASML|HBM|(?<![a-z])(?:AMD|GPU|CPU)(?![a-z])",
    "加密市场": r"加密货币|加密资产|比特币|以太坊|稳定币|区块链|币安|币圈|数字货币|链上|Solana|(?<![a-z])(?:ETH|BTC|USDT|USDC|OKX)(?![a-z])",
    "宏观经济": r"央行|美联储|非农|降息|加息|通胀|利率|汇率|人民币|美债|金价|黄金价格|油价|原油|关税|港股|A股|沪指|大盘|GDP|CPI|PPI|ETF|经济增速|经济工作会议",
    "消费科技": r"智能眼镜|机器人|无人驾驶|自动驾驶|新能源车|新能源汽车|华为|小米|iPhone|MacBook|安卓|折叠屏|手机评测|苹果公司|苹果发布|无人机|大疆|数码相机",
}
RULES = [(name, re.compile(pattern, re.I)) for name, pattern in TOPICS.items()]


def key(title):
    return re.sub(r"[^a-z0-9一-鿿]", "", title.casefold())


def category(title):
    return next((name for name, regex in RULES if regex.search(key(title))), "")


def parse(rows, stamp, now):
    at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if not at.tzinfo or not -timedelta(minutes=5) <= now-at < timedelta(hours=48):
        raise ValueError("outdated or invalid sample")
    items, seen, ranks = [], set(), set()
    for row in rows:
        title = " ".join(row["name"].split())
        rank = int(row["rank"])
        if not key(title) or len(title) > 160 or rank not in range(1, 101) or rank in ranks:
            raise ValueError("invalid chart")
        ranks.add(rank)
        if key(title) in seen:
            continue
        seen.add(key(title))
        items.append({"title": title, "rank": rank})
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
    return fetch_raw_bytes(BASE+path, "Pulse/1.0 (+https://github.com/haloerkay/personal_analysis)", 8)


def collect(now):
    days = [(now.astimezone(CST).date()-timedelta(days=i)).isoformat() for i in range(2)]
    with ThreadPoolExecutor(4) as pool:
        jobs = {(platform, day): pool.submit(request, f"{platform}/{day}.csv")
                for day in days for platform in PLATFORMS}
        extra = pool.submit(request, "latest.json")
        boards = {}
        for (platform, day), job in jobs.items():
            try:
                board = daily(job.result(), day, now)
            except Exception as exc:
                print("Trends unavailable", platform, day, type(exc).__name__)
                continue
            if platform not in boards:
                boards[platform] = board
            else:
                current = boards[platform]
                yesterday = {key(x["title"]): x["rank"] for x in board["items"]}
                for item in current["items"]:
                    item["previous"] = yesterday.get(key(item["title"]))
        try:
            for board in json.loads(extra.result())["boards"]:
                name = board["id"]
                # A partial JSON snapshot is preferable to yesterday's CSV,
                # but never replace the complete list for the same sample.
                if name in EXTRA or name in PLATFORMS:
                    try:
                        rows = (dict(rank=r["rank"], name=r["zh"]) for r in board["items"])
                        snapshot = parse(rows, board["fetched_at"], now)
                        if name in EXTRA or snapshot["at"][:10] > boards.get(name, {}).get("at", "")[:10]:
                            boards[name] = snapshot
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
        if not board:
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
                group["hits"].append(dict(platform=platform, board=name, rank=item["rank"], title=title))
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
                if old["at"] > boards.get(name, {}).get("at", ""):
                    try:
                        boards[name] = parse((dict(name=i["title"], rank=i["rank"]) for i in old["items"]), old["at"], now)
                    except (ValueError, TypeError, KeyError):
                        continue
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            print("Cached trends unavailable")
    if boards:
        # Cache only the supplementary topics actually used in this section.
        for name in EXTRA.keys() & boards.keys():
            board = boards[name]
            board["items"] = [i for i in board["items"] if category(i["title"])]
        write_json(path, {"credit": CREDIT, "boards": boards})
    print("Trends", {name: len(b["items"]) for name,b in boards.items()})
    return {"credit": CREDIT, "boards": {k: v for k,v in boards.items() if k in PLATFORMS},
            "times": {k: v["at"] for k,v in boards.items()}, "focus": focus(boards, stories)}
