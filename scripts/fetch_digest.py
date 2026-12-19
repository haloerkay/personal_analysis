"""Fetch public RSS/Atom feeds or offline fixtures with SQLite dedup and correction detection.

Zero external dependencies (Python stdlib only).
Exit codes:
  0 - At least one source succeeded.
  2 - All configured sources failed (prevents silent outage).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    CST,
    FeedItem,
    classify_and_upsert,
    fetch_raw_bytes,
    init_state_db,
    load_json,
    parse_feed_xml,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch public RSS/Atom digest with dedup & corrections.")
    parser.add_argument("--sources", type=Path, default=ROOT / "config" / "sources.json")
    parser.add_argument("--fixture", type=Path, action="append", help="Offline XML feed file(s) instead of HTTP sources.")
    parser.add_argument("--only", help="Comma-separated source IDs to fetch from sources.json.")
    parser.add_argument("--limit-per-source", type=int, default=10)
    parser.add_argument("--state-db", type=Path, default=ROOT / "reports" / "live" / "state.sqlite3")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "live" / "latest-digest.md")
    parser.add_argument("--json-out", type=Path, help="Optional machine-readable summary JSON output.")
    parser.add_argument("--timeout", type=int, default=12)
    parser.add_argument("--ephemeral", action="store_true", help="Do not persist state across runs (e.g. GitHub Actions).")
    return parser.parse_args()


def _select_sources(args: argparse.Namespace) -> tuple[str, list[dict]]:
    if args.fixture:
        sources = []
        for idx, fp in enumerate(args.fixture, start=1):
            sources.append(
                {
                    "id": f"fixture_{idx}",
                    "name": f"Fixture: {fp.name}",
                    "url": str(fp.resolve()),
                    "tier": 1,
                    "category": "fixture",
                    "enabled": True,
                }
            )
        return "personal-analysis-fixture/0.1", sources

    cfg = load_json(args.sources)
    user_agent = cfg.get("user_agent", "personal-analysis-bot/0.1")
    only_ids = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    sources = [
        src
        for src in cfg.get("sources", [])
        if src.get("enabled", True) and (only_ids is None or src.get("id") in only_ids)
    ]
    return user_agent, sources


def _render_markdown(
    generated_cst: str,
    ephemeral: bool,
    ok_sources: list[str],
    failed_sources: list[tuple[str, str]],
    corrections: list[dict],
    new_items: list[dict],
    unchanged_count: int,
) -> str:
    lines: list[str] = [
        "# 公开情报原始采集简报（未经 AI 二次解读）",
        "",
        f"- **生成时间**：{generated_cst}",
        f"- **去重状态**：{'临时运行（无跨次持久化，无法保证跨天去重）' if ephemeral else '本地 SQLite 持久化（支持去重与修订检测）'}",
        f"- **信源覆盖**：成功 {len(ok_sources)} / {len(ok_sources) + len(failed_sources)}；失败 {len(failed_sources)}",
        f"- **本轮统计**：更正 {len(corrections)} 条｜新增 {len(new_items)} 条｜未变化跳过 {unchanged_count} 条",
        "",
    ]

    if failed_sources:
        lines.append("## ⚠️ 采集失败或不可达信源")
        lines.append("")
        for name, err in failed_sources:
            lines.append(f"- **{name}**：`{err}`")
        lines.append("")

    if corrections:
        lines.append("## 🔴 更正与修订（优先置顶）")
        lines.append("")
        for entry in corrections:
            item: FeedItem = entry["item"]
            lines.extend(
                [
                    f"### [更正 #{entry['revision_number']}] {item.title}",
                    f"- **来源**：{item.source_name}（Tier {item.tier} / `{item.category}`）",
                    f"- **修订时间**：{item.published_cst}（原：{entry['previous_published'] or 'unknown'}）",
                    f"- **原始链接**：{item.link or '（无链接）'}",
                    f"- **原标题**：{entry['previous_title']}",
                    f"- **原摘要**：{entry['previous_summary'] or '（空）'}",
                    f"- **新摘要**：{item.summary or '（空）'}",
                    "",
                ]
            )

    lines.append("## 🆕 新增条目")
    lines.append("")
    if not new_items:
        lines.append("本轮无新增条目（查过无变化）。")
        lines.append("")
    else:
        for entry in new_items:
            item = entry["item"]
            lines.extend(
                [
                    f"### {item.title}",
                    f"- **来源**：{item.source_name}（Tier {item.tier} / `{item.category}`）",
                    f"- **发布时间**：{item.published_cst}",
                    f"- **原始链接**：{item.link or '（无链接）'}",
                    f"- **摘要**：{item.summary or '（无摘要）'}",
                    "",
                ]
            )

    lines.append("---")
    lines.append("> 说明：本报告仅汇总公开源原始标题、时间、链接与摘要，不包含任何私人账户或交易建议。")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    user_agent, sources = _select_sources(args)
    if not sources:
        print("ERROR: No sources selected.", file=sys.stderr)
        return 2

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    generated_cst = now_utc.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S CST")

    ok_sources: list[str] = []
    failed_sources: list[tuple[str, str]] = []
    collected: list[FeedItem] = []

    for src in sources:
        try:
            raw = fetch_raw_bytes(src["url"], user_agent=user_agent, timeout=args.timeout)
            items = parse_feed_xml(
                raw,
                source_id=src["id"],
                source_name=src["name"],
                tier=int(src.get("tier", 2)),
                category=src.get("category", "general"),
                limit=args.limit_per_source,
            )
            ok_sources.append(src["name"])
            collected.extend(items)
        except Exception as exc:  # noqa: BLE001
            failed_sources.append((src["name"], f"{type(exc).__name__}: {exc}"))

    if not ok_sources:
        print("ERROR: All sources failed. Refusing silent success.", file=sys.stderr)
        for name, err in failed_sources:
            print(f"  - {name}: {err}", file=sys.stderr)
        return 2

    if args.ephemeral:
        corrections = []
        new_items = [{"status": "NEW", "item": item} for item in collected]
        unchanged_count = 0
    else:
        conn = init_state_db(args.state_db)
        try:
            corrections, new_items, unchanged_count = classify_and_upsert(conn, collected, now_iso)
        finally:
            conn.close()

    md = _render_markdown(
        generated_cst=generated_cst,
        ephemeral=args.ephemeral,
        ok_sources=ok_sources,
        failed_sources=failed_sources,
        corrections=corrections,
        new_items=new_items,
        unchanged_count=unchanged_count,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(md, encoding="utf-8")

    summary = {
        "generated_at": generated_cst,
        "ephemeral": args.ephemeral,
        "ok_sources": len(ok_sources),
        "failed_sources": len(failed_sources),
        "corrections": len(corrections),
        "new_items": len(new_items),
        "unchanged": unchanged_count,
        "report_path": str(args.out),
    }
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
