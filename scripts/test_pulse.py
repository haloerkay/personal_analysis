"""Offline regression tests for publication, archives, budgets and private MCP."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
from datetime import datetime

from brief import supported_numbers
from build_public import export_daily_archive
from jin10 import Jin10, ProtocolError, ToolError
from publication import compare_edition, record_edition, reserve_paid
from slots import decide, CST

assert not supported_numbers("收入5亿美元", "Revenue of $5 million")
assert supported_numbers("收入500万美元", "Revenue of $5 million")
assert not supported_numbers("收入500万欧元", "Revenue of $5 million")
assert not supported_numbers("收入增长20%", "Revenue dropped by 20%")
assert not supported_numbers("收入下降20个百分点", "Revenue dropped by 20%")
assert supported_numbers("公司于12月19日发布", "Company released on December 19")
assert not supported_numbers("公司要发布5款产品", "Company may release products")
assert not supported_numbers("上升20%", "-20%")
assert not supported_numbers("20%", "-20%")
now = datetime(2026,12,20,7,23,tzinfo=CST)
issue = "2026-12-20-am"
disabled = {"disabled": True}
assert decide(now, disabled, "23 23 * * *")[:3] == (False, issue, False)
assert decide(now, dict(disabled, published=issue), "23 23 * * *")[0]
assert not decide(now, disabled, send=True)[2]
assert not decide(now, disabled, expected=issue, send=True)[2]

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    folder = root / "archive"
    day = "2026-12-19"
    rows = [dict(id=str(i), title="新闻标题", summary="新闻内容", translated=True, revision="v1",
                 time=day+"T10:00:00+08:00") for i in range(72)]
    index = export_daily_archive(rows, folder)
    assert index == export_daily_archive(rows[:9], folder)
    assert index[0]["readable"] == 72
    target = folder / (day+".json")
    target.write_text("{")
    try:
        export_daily_archive(rows, folder)
        raise AssertionError("Corrupted input must fail closed")
    except ValueError:
        assert target.read_text() == "{"
    data = dict(slot=issue, generated=now.isoformat(), stories=rows, picks=["1","0"], overview={}, sources=[])
    assert compare_edition(root, rows) is None
    record_edition(root,data)
    record_edition(root,dict(data,picks=["3"]))
    changes = compare_edition(root,[dict(rows[0],revision="v2"),rows[1],rows[3]])
    assert changes == {"slot":issue,"added":["3"],"updated":["0"]}

    def git(*args):
        subprocess.run(["git", *args], check=True, cwd=tmp, capture_output=True)
    git("init","--bare","--initial-branch=pulse-data","remote")
    git("clone","remote","repo")
    repo = root/"repo"
    git("-C","repo","config","user.name","Tests")
    git("-C","repo","config","user.email","tests@example.com")
    git("-C","repo","commit","--allow-empty","-m","init")
    git("-C","repo","push","origin","pulse-data")
    with patch.dict(os.environ, PULSE_BUDGET_REPO=str(repo), DEEPSEEK_DAILY_CALLS="2"):
        assert reserve_paid() and reserve_paid() and not reserve_paid()
        (repo/"paid-calls.json").write_text("invalid")
        assert not reserve_paid()

with patch("jin10.authorization",return_value="Bearer fixture"), patch.object(Jin10,"rpc") as rpc:
    rpc.side_effect = [
        {"protocolVersion":"2025-11-25"}, None,
        {"tools":[{"name":"list_flash","inputSchema":{"properties":{"cursor":{}}}}]},
        {"resources":[{"uri":"quote://codes"}]},
        {"structuredContent":{"data":{"items":[1],"has_more":True,"next_cursor":"abc"}},"content":[{"text":"not JSON"}]},
        {"structuredContent":{"data":{"items":[2],"has_more":False}}},
        {"isError":True,"content":[{"text":"今日该工具调用次数已达上限，请明日再试"}]},
    ]
    j = Jin10()
    assert [x["items"] for x in j.pages("list_flash",{},3)] == [[1],[2]]
    assert [x.args[0] for x in rpc.call_args_list] == ["initialize","notifications/initialized","tools/list","resources/list","tools/call","tools/call"]
    assert rpc.call_args.args[1]["arguments"] == {"cursor":"abc"}
    for args,error in [({"offset":"1"},ProtocolError),({},ToolError)]:
        try:
            j.call("list_flash",**args)
            raise AssertionError("Expected MCP failure")
        except error:
            pass
print("Evidence, archive, snapshots, quota, delivery and MCP tests passed.")

from delivery import send, Rejected
from recover_archive import recover, audit
from tracking import tokens, same_event
from unittest.mock import Mock

assert not supported_numbers("净利润500万美元", "Revenue was $5 million")
assert not supported_numbers("英伟达营收500万美元", "Micron revenue was $5 million")
assert not supported_numbers("营收500万美元", "Forecast revenue of $5 million")
assert not supported_numbers("营收环比增长20%", "Revenue grew year-over-year by 20%")
assert supported_numbers("美光预计营收500万美元", "Micron expects revenue of $5 million")
assert same_event(tokens("参议院通过芯片出口管制法案"),tokens("Senate passes chip export control bill"))
assert not same_event(tokens("Nvidia chip pricing for model 2.1"), tokens("Nvidia chip pricing for model 3.0"))

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)/"live"
    backup = Path(tmp)/"backup"
    entries = [dict(r,url="https://example.org/"+r["id"]) for r in rows[:2]]
    export_daily_archive(entries,backup)
    export_daily_archive(entries[:1],folder)
    export_daily_archive([dict(entries[0],revision="v2")],folder)
    recover(folder, backup)
    assert len(audit(folder)) == 2 and audit(folder)[day,"0"]["revision"] == "v2"
    assert len(list((folder/"versions").rglob("*.json"))) == 1

for outcome, err in [("unknown",TimeoutError()), ("rejected",Rejected()), ("confirmed",None)]:
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, FEISHU_WEBHOOK="mock"), patch("delivery.build_card_payload"):
        root = Path(tmp)
        post = Mock(side_effect=err)
        log = []
        def persist(*args):
            log.append(json.loads((root/"delivery.json").read_text())["status"])
        try:
            send(root,data,lambda:now,post,persist)
        except (TimeoutError,Rejected):
            assert err is not None
        assert log == ["sending",outcome]
        if outcome != "rejected":
            send(root,data,lambda:now,post,persist)
        assert post.call_count == 1
        assert (root/"last-feishu-slot.txt").exists() == (outcome == "confirmed")
print("Financial context, event matching, backup recovery and send receipts passed.")


from datetime import timedelta
from build_public import read_source
from market_snapshot import YAHOO_SYMBOLS
from tracking import market_history
from urllib.error import HTTPError

syms = {s[1] for s in YAHOO_SYMBOLS}
assert syms == {"GC=F", "^TNX", "CNY=X", "^GSPC", "^NDX", "^DJI", "BTC-USD", "ETH-USD", "SOL-USD"}
with tempfile.TemporaryDirectory() as mtmp:
    hist = market_history(Path(mtmp), {"updated": "2026-12-22 20:00", "items": [{"symbol": "^DJI", "price": 49800.0}]})
    assert hist["2026-12-22"]["^DJI"] == 49800.0

with patch("build_public.fetch_raw_bytes",side_effect=[TimeoutError(),b"<rss/>"]) as get, patch("build_public.time.sleep"), patch("build_public.parse_feed_xml",return_value=[]):
    source = dict(name="Fixture",id="sample",url="https://example.org")
    assert read_source(source,now)[0]["retried"] and get.call_count == 2
    get.side_effect = HTTPError(source["url"],403,"Forbidden",None,None)
    assert read_source(source,now)[0]["error"] == "HTTP 403" and get.call_count == 3
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    export_daily_archive([dict(entries[0],title="美国参议院通过芯片出口法案，等待众议院审议"),
                          dict(entries[1],title="参议院通过芯片出口管制法案",event_id="1")],folder)
    recovered = audit(folder)
    assert recovered[day,"0"]["event_id"] == "1"
    assert recovered[day,"0"]["timeline"][0]["id"] == "1"
print("Market index history, temporary source failures and event migration passed.")

assert not same_event(tokens("谷歌发布轻量模型 Gemini Helium"),tokens("GitHub Copilot 正式接入谷歌 Gemini Helium"))
assert not same_event(tokens("Michael Saylor 谈比特币"),tokens("Michael Saylor 发布比特币消息"))

assert not same_event(tokens("谷歌发布 Gemini Live"),tokens("谷歌发布 Gemini Helium"))
assert same_event(tokens("谷歌发布 Gemini Helium"),tokens("Google launches Gemini Helium"))

from jin10_source import integrate
from build_public import extract_tags, extract_tickers
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)/"source.json"
    flash = dict(time=now.isoformat(),url="https://flash.jin10.com/detail/123",content="【美联储利率决议】金十数据12月20日讯，利率维持不变。")
    news = dict(time=now.isoformat(),url="https://xnews.jin10.com/details/321",title="台积电公布晶圆厂计划",introduction="公司确认新进展。")
    calendar = dict(pub_time="2026-12-20 07:00",title="测试经济数据",previous="0.5",actual=0,star=4)
    with patch.dict(os.environ, JIN10_SNAPSHOT=str(path)):
        states = []
        fresh,events,ok = integrate([],states,now,extract_tags,extract_tickers)
        assert not fresh and not ok and all(s["status"]=="failed" for s in states)
        path.write_text(json.dumps(dict(list_flash=[flash, flash, dict(flash,url="https://flash.jin10.com/detail/124",content="加密开行冷链班列")],
            list_news=[news,dict(news,url="https://example.org/bad")],list_calendar=[calendar,calendar])))
        states = []
        fresh,events,ok = integrate([],states,now,extract_tags,extract_tickers)
        assert ok and len(events)==1 and events[0]["actual"]=="0"
        assert len(fresh)==2 and {s["category"] for s in fresh}=={1,3}
        assert all(s["count"]==1 and s["status"]=="ok" for s in states)
        assert all("analysis" not in s for s in fresh)
        assert fresh[-1]["title"]=="美联储利率决议" and fresh[-1]["summary"]=="利率维持不变。"
        many = [dict(flash, url=f"https://flash.jin10.com/detail/{200+i}", content=f"【国际原油价格变动第{i}报】金十数据12月20日讯，行情波动。") for i in range(12)]
        many.append(dict(flash, url="https://flash.jin10.com/detail/999", content="【美联储公布最新利率决议】金十数据12月20日讯，利率维持不变。"))
        path.write_text(json.dumps(dict(list_flash=many, list_news=[], list_calendar=[])))
        cap_states = []
        capped, _, _ = integrate([], cap_states, now, extract_tags, extract_tickers)
        assert len(capped) == 10 and any("美联储" in x["title"] for x in capped)
print("Jin10 public news, attribution, topic exclusions, deduplication, calendar and fallback passed.")
