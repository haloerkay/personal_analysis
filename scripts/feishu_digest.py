"""All-Chinese Feishu interactive card delivery with title, AI analysis/summary, and original URL.

Run without --send to preview the rendered JSON payload locally.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://haloerkay.github.io/personal_analysis/"


def _clean_md(text: str, max_len: int) -> str:
    cleaned = re.sub(r"@all|<[^>]*>", "", str(text or ""), flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"[\[\]<>*]", "", cleaned)
    return cleaned[:max_len] + ("…" if len(cleaned) > max_len else "")


def build_card_payload(data: dict) -> dict:
    now = datetime.fromisoformat(data["generated"])
    issue = {"am":"早报", "pm":"晚报"}.get(data.get("slot","").split("-")[-1], "精选")
    healthy = sum(s["status"] == "ok" for s in data["sources"])
    analyzed_total = sum(1 for s in data["stories"] if s.get("analysis"))
    lookup = {s["id"]: s for s in data["stories"]}
    names = {s["id"]: s["name"] for s in data["sources"]}


    elements: list[dict] = [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": (
                    f"**更新时间**：{now:%Y-%m-%d %H:%M}（北京时间）　｜　"
                    f"**信源状态**：{healthy}/{len(data['sources'])} 正常　｜　"
                    f"**近七日精选**：{len(data['stories'])} 篇（{analyzed_total} 篇含 AI 分析）"
                ),
            },
        },
    ]

    market = data.get("market") or {}
    m_items = {it["symbol"]: it for it in (market.get("items") or [])}
    m_parts = []
    for sym, tag in [("NVDA", "NVDA"), ("MU", "MU"), ("ANT", "ANT"), ("SOXL", "SOXL"), ("BTC-USD", "BTC"), ("000300", "沪深300"), ("HSTECH", "恒科")]:
        it = m_items.get(sym)
        if it and it.get("pct") is not None:
            m_parts.append(f"{tag} {it['pct']:+.2f}%")
    if market.get("fear_greed"):
        fg = market["fear_greed"]
        m_parts.append(f"恐慌贪婪 {fg['value']}（{fg['label']}）")
    liq = market.get("liquidity") or {}
    if liq.get("stablecoin_total_b"):
        m_parts.append(f"稳定币 ${liq['stablecoin_total_b']}B")
    btc_fr = next((x for x in (liq.get("okx_funding") or []) if x.get("symbol") == "BTC"), None)
    if btc_fr is not None:
        m_parts.append(f"BTC费率 {btc_fr['funding_pct']:+.4f}%")
    for flow in liq.get("flows", []):
        m_parts.append(f"{flow['coin']} ETF {flow['day'][5:]} 净流量 {flow['usd_m']:+g} 百万美元")
    if m_parts:
        elements.append(
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": "**市场与资金快照（延迟参考）**：" + " · ".join(m_parts)},
            }
        )
    overview = data.get("overview") or {}
    if overview.get("bullets"):
        lead = ["**3 分钟速读 · 今日一页纸总览**"]
        lead.extend(_clean_md(line, 240) for line in overview["bullets"][:4])
        elements.insert(1, {"tag": "div", "text": {"tag":"lark_md", "content":"\n".join(lead)}})
    upcoming = (data.get("calendar") or {}).get("events", [])
    if upcoming:
        lines = ["**未来七天 · 北京时间**"]
        for ev in upcoming[:6]:
            lines.append(ev["time"][5:16].replace("T", " ") + "  ["+ev["title"]+"]("+ev["url"]+")")
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}})
    card_picks = [lookup[k] for k in data["picks"] if lookup[k].get("analysis")][:5]
    if not card_picks:
        raise ValueError("No analyzed stories for delivery")
    for i, row in enumerate(card_picks, 1):
        info = row["analysis"]
        story = (
            f"**{i:02d}  {_clean_md(row['title'], 60)}**\n"
            f"{_clean_md(row['summary'], 120)}\n"
            f"**AI 简析**　{_clean_md(info['impact'], 105)}\n"
            f"[原文地址]({row['url']}) · {names[row['source']]} · {info['evidence_scope']} · "
            f"{row['time'][5:16].replace('T',' ')}"
        )
        elements.append({"tag": "hr"})
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": story}})

    elements.append(
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "打开简报与七天日历"},
                    "url": SITE,
                    "type": "primary",
                }
            ],
        }
    )
    elements.append(
        {
            "tag": "note",
            "elements": [
                {
                    "tag": "plain_text",
                    "content": "日历以官方更新为准，行情可能延迟。AI 简析仅供参考。",
                }
            ],
        }
    )

    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": f"科技简报 · 脉动情报{issue}（{now:%m/%d %H:%M}）",
                },
                "template": "turquoise",
            },
            "elements": elements,
        },
    }


def build_text(data: dict) -> str:
    """Plain-text fallback summary containing keyword '科技简报', Chinese titles, analysis, and URLs."""
    now = datetime.fromisoformat(data["generated"])
    issue = {"am":"早报", "pm":"晚报"}.get(data.get("slot","").split("-")[-1], "精选")
    healthy = sum(s["status"] == "ok" for s in data["sources"])
    lookup = {s["id"]: s for s in data["stories"]}
    names = {s["id"]: s["name"] for s in data["sources"]}
    lines = [
        f"科技简报 · 脉动情报{issue} | {now:%Y-%m-%d %H:%M} 北京时间",
        f"公开信源 {healthy}/{len(data['sources'])} 正常 · 近七日精选 {len(data['stories'])} 篇",
    ]
    for i, key in enumerate(data["picks"], 1):
        row = lookup[key]
        title = _clean_md(row["title"], 90)
        summary = _clean_md(row.get("summary", ""), 160)
        analysis = row.get("analysis")
        block = [
            f"\n{i:02d} · {names.get(row['source'], row['source'])} / {row['time'][5:10]}",
            f"标题：{title}",
            f"总结：{summary}",
        ]
        if analysis:
            block.append(f"AI 简析　{_clean_md(analysis['impact'], 105)}")
        block.append(f"原文地址：{row['url']}")
        lines.append("\n".join(block))
    lines.append(f"\n完整中文网页版：{SITE}")
    return "\n".join(lines)


class Rejected(SystemExit):
    """Explicit rejection, safe to retry after correcting configuration."""


def deliver(payload: dict) -> None:
    endpoint = os.getenv("FEISHU_WEBHOOK", "").strip()
    if not endpoint:
        print("Feishu webhook not configured. Skipping delivery.")
        return
    if not re.fullmatch(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-zA-Z0-9-]+", endpoint):
        raise SystemExit("Invalid Feishu bot webhook. Check the repository secret.")

    body_dict = dict(payload)
    secret = os.getenv("FEISHU_SECRET", "").strip()
    if secret:
        stamp = str(int(time.time()))
        digest = hmac.new(f"{stamp}\n{secret}".encode(), b"", hashlib.sha256).digest()
        body_dict.update(timestamp=stamp, sign=base64.b64encode(digest).decode("ascii"))

    encoded = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
    if len(encoded) > 28000:
        raise SystemExit(f"Feishu card payload too large ({len(encoded)} bytes).")

    req = urllib.request.Request(
        endpoint,
        data=encoded,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.load(response)
        code = result.get("code", result.get("StatusCode"))
        msg = result.get("msg", result.get("StatusMessage", ""))
    except Exception:
        raise SystemExit("Feishu delivery unconfirmed. Check the group before retrying.") from None
    if code is None:
        raise SystemExit("Missing Feishu receipt")
    if str(code) != "0":
        raise Rejected(f"Feishu rejected delivery (code={code}, msg={msg}). Check keyword/signature/IP limits.")
    print("Feishu API accepted the Chinese interactive card digest.")


def build_alert_payload(message: str, run_url: str = "") -> dict:
    """Short failure alert card/text so scheduled build failures are never silent."""
    text = f"科技简报 · 脉动情报定时任务异常提醒\n{_clean_md(message, 400)}"
    if run_url and run_url.startswith("https://github.com/"):
        text += f"\n运行日志：{run_url}"
    return {"msg_type": "text", "content": {"text": text}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--text", action="store_true", help="Send plain-text payload instead of interactive card.")
    parser.add_argument("--alert", default="", help="Send a short failure alert message (skips feed.json).")
    parser.add_argument("--run-url", default="", help="Optional GitHub Actions run URL for --alert.")
    args = parser.parse_args()
    if args.alert:
        payload = build_alert_payload(args.alert, args.run_url)
    else:
        data = json.loads((ROOT / "reports/live/pages/feed.json").read_text(encoding="utf-8"))
        if args.text:
            message = build_text(data)
            payload = {"msg_type": "text", "content": {"text": message}}
        else:
            payload = build_card_payload(data)
    if args.send:
        deliver(payload)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
