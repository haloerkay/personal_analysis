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
    return cleaned[:max_len] + ("…" if len(cleaned) > max_len else "")


def build_card_payload(data: dict) -> dict:
    now = datetime.fromisoformat(data["generated"])
    issue = "早报" if now.hour < 12 else "晚报" if now.hour >= 18 else "精选"
    healthy = sum(s["status"] == "ok" for s in data["sources"])
    analyzed_total = sum(1 for s in data["stories"] if s.get("analysis"))
    lookup = {s["id"]: s for s in data["stories"]}
    names = {s["id"]: s["name"] for s in data["sources"]}
    cats = data["categories"]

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
    if m_parts:
        elements.append(
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": "**市场与资金快照（延迟参考）**：" + " · ".join(m_parts)},
            }
        )
    ov = data.get("overview")
    if isinstance(ov, dict) and ov.get("headline") and ov.get("bullets"):
        ov_lines = [f"**今日主线总览**：{_clean_md(ov['headline'], 60)}"]
        for b in ov["bullets"][:4]:
            ov_lines.append("• " + _clean_md(b, 110))
        if ov.get("try_it"):
            ov_lines.append("• **值得亲测**：" + _clean_md(ov["try_it"], 100))
        elements.append({"tag": "hr"})
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(ov_lines)}})
    elements.append({"tag": "hr"})

    card_picks = list(data["picks"][:5])
    for i, key in enumerate(card_picks, 1):
        row = lookup[key]
        src_name = names.get(row["source"], row["source"])
        cat_name = cats[row["category"]]
        title = _clean_md(row["title"], 90)
        url = row["url"]
        pub = row["time"][5:16].replace("T", " ")
        analysis = row.get("analysis")

        if analysis:
            multi = f" · 多源印证（{len(row['also_reported_by']) + 1} 家）" if row.get("also_reported_by") else ""
            badge = f"{analysis['credibility']} · {analysis['evidence_scope']}{multi}"
            summary = _clean_md(row.get("summary", ""), 180)
            impact = _clean_md(analysis.get("impact", ""), 150)
            risk = _clean_md(analysis.get("risk", ""), 120)
            watch = _clean_md(analysis.get("watch", ""), 90)
            md = (
                f"**{i:02d}｜{cat_name}｜{src_name}｜{pub}｜{badge}**\n"
                f"**标题**：{title}\n"
                f"**核心总结**：{summary}\n"
                f"**AI 深度分析（影响与传导）**：{impact}\n"
                f"**风险与局限**：{risk}\n"
                f"**后续观察**：{watch}\n"
                f"**原文地址**：[点击查看来源]({url})\n"
                f"`{url}`"
            )
        else:
            summary = _clean_md(row.get("summary", "") or "暂未生成 AI 深度分析，请点击原文链接核实。", 140)
            md = (
                f"**{i:02d}｜{cat_name}｜{src_name}｜{pub}｜待 AI 分析**\n"
                f"**标题**：{title}\n"
                f"**摘要**：{summary}\n"
                f"**原文地址**：[点击查看来源]({url})\n"
                f"`{url}`"
            )

        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": md}})
        if i < len(card_picks):
            elements.append({"tag": "hr"})

    elements.append(
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "打开完整中文网页版（含弹窗深度分析）"},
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
                    "content": "说明：内容基于公开信息源整理与核验，聚合线索不等同于官方一手证明；所有分析仅供研究参考，不构成投资建议。",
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
    issue = "早报" if now.hour < 12 else "晚报" if now.hour >= 18 else "精选"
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
            block.append(f"AI分析：{_clean_md(analysis.get('impact', ''), 140)} 风险：{_clean_md(analysis.get('risk', ''), 90)}")
        block.append(f"原文地址：{row['url']}")
        lines.append("\n".join(block))
    lines.append(f"\n完整中文网页版：{SITE}")
    return "\n".join(lines)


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
    if str(code) != "0":
        raise SystemExit(f"Feishu rejected delivery (code={code}, msg={msg}). Check keyword/signature/IP limits.")
    print("Feishu API accepted the Chinese interactive card digest.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--text", action="store_true", help="Send plain-text payload instead of interactive card.")
    args = parser.parse_args()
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
