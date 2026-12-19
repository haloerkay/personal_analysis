"""Fetch public RSS/Atom feeds or offline fixtures with SQLite dedup and change detection.

Zero external dependencies (Python stdlib only).
Exit codes:
  0 - At least one structurally valid feed succeeded.
  2 - Invalid CLI input or all configured sources failed (prevents silent outage).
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

MIN_LIMIT = 1
MAX_LIMIT = 50


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch public RSS/Atom digest with dedup & change detection.")
    parser.add_argument("--sources", type=Path, default=ROOT / "config" / "sources.json")
    parser.add_argument("--fixture", type=Path, action="append", help="Offline XML feed file(s) instead of HTTP sources.")
    parser.add_argument("--only", help="Comma-separated source IDs to fetch from sources.json.")
    parser.add_argument("--limit-per-source", type=int, default=10, help=f"Integer in [{MIN_LIMIT}, {MAX_LIMIT}].")
    parser.add_argument("--state-db", type=Path, default=ROOT / "reports" / "live" / "state.sqlite3")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "live" / "latest-digest.md")
    parser.add_argument("--json-out", type=Path, help="Optional machine-readable summary JSON output.")
    parser.add_argument("--timeout", type=int, default=12)
    parser.add_argument("--ephemeral", action="store_true", help="Do not persist state across runs (e.g. GitHub Actions).")
    return parser.parse_args()


def _validate_and_select_sources(args: argparse.Namespace) -> tuple[str, list[dict]]:
    if not (MIN_LIMIT <= args.limit_per_source <= MAX_LIMIT):
        raise ValueError(f"--limit-per-source must be between {MIN_LIMIT} and {MAX_LIMIT}, got {args.limit_per_source}")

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
                    "is_aggregator": False,
                    "enabled": True,
                }
            )
        return "personal-analysis-fixture/0.1", sources

    cfg = load_json(args.sources)
    user_agent = cfg.get("user_agent", "personal-analysis-bot/0.1")
    all_enabled = [src for src in cfg.get("sources", []) if src.get("enabled", True)]
    enabled_by_id = {src["id"]: src for src in all_enabled}

    if args.only is not None and args.only.strip():
        requested = [s.strip() for s in args.only.split(",") if s.strip()]
        if not requested:
            raise ValueError("--only was provided but contained no valid source IDs.")
        unknown = [sid for sid in requested if sid not in enabled_by_id]
        if unknown:
            valid_list = ", ".join(sorted(enabled_by_id))
            raise ValueError(f"Unknown or disabled source ID(s) in --only: {', '.join(unknown)}. Valid IDs: {valid_list}")
        # Preserve requested order while deduplicating IDs.
        seen_ids: set[str] = set()
        selected: list[dict] = []
        for sid in requested:
            if sid not in seen_ids:
                seen_ids.add(sid)
                selected.append(enabled_by_id[sid])
        return user_agent, selected

    return user_agent, all_enabled


def _link_label(item: FeedItem) -> str:
    if item.is_aggregator:
        return "来源链接（聚合页，非官方一手证明）"
    return "来源链接"


def _render_markdown(
    generated_cst: str,
    ephemeral: bool,
    ok_sources: list[str],
    empty_sources: list[str],
    failed_sources: list[tuple[str, str]],
    content_changes: list[dict],
    timestamp_changes: list[dict],
    new_items: list[dict],
    unchanged_count: int,
) -> str:
    total_sources = len(ok_sources) + len(failed_sources)
    coverage_note = (
        f"**覆盖不全**（成功 {len(ok_sources)} / {total_sources}，失败 {len(failed_sources)}）"
        if failed_sources
        else f"完整（成功 {len(ok_sources)} / {total_sources}，失败 0）"
    )
    lines: list[str] = [
        "# 公开情报原始采集简报（未经 AI 二次解读）",
        "",
        f"- **生成时间**：{generated_cst}",
        f"- **去重状态**：{'临时运行（无跨次持久化，无法保证跨天去重）' if ephemeral else '本地 SQLite 持久化（内容哈希不含发布时间，支持完整摘要比对）'}",
        f"- **信源覆盖**：{coverage_note}",
        f"- **合法空源**：{len(empty_sources)} 个" + (f"（{', '.join(empty_sources)}）" if empty_sources else ""),
        f"- **本轮统计**：内容变更待核实 {len(content_changes)} 条｜时间变更 {len(timestamp_changes)} 条｜新增 {len(new_items)} 条｜未变化跳过 {unchanged_count} 条",
        "",
    ]

    if failed_sources:
        lines.append("## ⚠️ 采集失败或格式无效信源（覆盖不全）")
        lines.append("")
        for name, err in failed_sources:
            lines.append(f"- **{name}**：`{err}`")
        lines.append("")

    if empty_sources:
        lines.append("## ℹ️ 合法但当前无条目的信源")
        lines.append("")
        for name in empty_sources:
            lines.append(f"- **{name}**：已解析为合法 RSS/Atom feed，当前返回 0 条（不代表异常，也不等同于“全源检查完毕”）。")
        lines.append("")

    if content_changes:
        lines.append("## 🔴 内容变更待核实（优先置顶）")
        lines.append("")
        for entry in content_changes:
            item: FeedItem = entry["item"]
            lines.extend(
                [
                    f"### [内容变更 #{entry['revision_number']}] {item.title}",
                    f"- **来源**：{item.source_name}（Tier {item.tier} / `{item.category}`）",
                    f"- **发布时间**：{item.published_cst}（原：{entry['previous_published'] or 'unknown'}）",
                    f"- **{_link_label(item)}**：{item.link or '（无链接）'}",
                    f"- **原标题**：{entry['previous_title']}",
                    f"- **原摘要（截断展示）**：{entry['previous_summary'] or '（空）'}",
                    f"- **新摘要（截断展示）**：{item.summary_display or '（空）'}",
                    "",
                ]
            )

    if timestamp_changes:
        lines.append("## 🕒 仅发布时间变更（正文未变）")
        lines.append("")
        for entry in timestamp_changes:
            item = entry["item"]
            lines.extend(
                [
                    f"- **{item.title}**（{item.source_name}）：`{entry['previous_published'] or 'unknown'}` → `{item.published_raw or 'unknown'}`（{_link_label(item)}：{item.link or '（无链接）'}）",
                ]
            )
        lines.append("")

    lines.append("## 🆕 新增条目")
    lines.append("")
    if not new_items:
        if failed_sources:
            lines.append("本轮未检出新增条目，但**存在失败信源，覆盖不全，不能视为查过无变化**。")
        elif len(empty_sources) == len(ok_sources):
            lines.append("本轮所有成功解析的信源均为合法空 feed（0 条），未检出新增条目。")
        else:
            lines.append("本轮无新增条目（在已成功解析的非空信源范围内查过无变化）。")
        lines.append("")
    else:
        for entry in new_items:
            item = entry["item"]
            lines.extend(
                [
                    f"### {item.title}",
                    f"- **来源**：{item.source_name}（Tier {item.tier} / `{item.category}`）",
                    f"- **发布时间**：{item.published_cst}",
                    f"- **{_link_label(item)}**：{item.link or '（无链接）'}",
                    f"- **摘要**：{item.summary_display or '（无摘要）'}",
                    "",
                ]
            )

    lines.append("---")
    lines.append("> 说明：本报告仅汇总公开源标题、时间、来源链接与摘要，聚合源链接不等同于官方一手证明；自动内容变更标签需人工核实原文，不包含任何私人账户或交易建议。")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    try:
        user_agent, sources = _validate_and_select_sources(args)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not sources:
        print("ERROR: No sources selected.", file=sys.stderr)
        return 2

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    generated_cst = now_utc.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S CST")

    ok_sources: list[str] = []
    empty_sources: list[str] = []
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
                is_aggregator=bool(src.get("is_aggregator", False)),
            )
            ok_sources.append(src["name"])
            if not items:
                empty_sources.append(src["name"])
            collected.extend(items)
        except Exception as exc:  # noqa: BLE001
            failed_sources.append((src["name"], f"{type(exc).__name__}: {exc}"))

    if not ok_sources:
        print("ERROR: All sources failed or returned invalid feed format. Refusing silent success.", file=sys.stderr)
        for name, err in failed_sources:
            print(f"  - {name}: {err}", file=sys.stderr)
        return 2

    if args.ephemeral:
        content_changes = []
        timestamp_changes = []
        new_items = [{"status": "NEW", "item": item} for item in collected]
        unchanged_count = 0
    else:
        conn = init_state_db(args.state_db)
        try:
            content_changes, timestamp_changes, new_items, unchanged_count = classify_and_upsert(
                conn, collected, now_iso
            )
        finally:
            conn.close()

    md = _render_markdown(
        generated_cst=generated_cst,
        ephemeral=args.ephemeral,
        ok_sources=ok_sources,
        empty_sources=empty_sources,
        failed_sources=failed_sources,
        content_changes=content_changes,
        timestamp_changes=timestamp_changes,
        new_items=new_items,
        unchanged_count=unchanged_count,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(md, encoding="utf-8")

    summary = {
        "generated_at": generated_cst,
        "ephemeral": args.ephemeral,
        "ok_sources": len(ok_sources),
        "empty_sources": len(empty_sources),
        "failed_sources": len(failed_sources),
        "partial_coverage": len(failed_sources) > 0,
        "content_changes": len(content_changes),
        "timestamp_changes": len(timestamp_changes),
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
