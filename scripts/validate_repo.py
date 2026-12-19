"""Validate JSON configs, required files, and public-repo privacy hygiene."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBHOOK_SECRET_RE = re.compile(r"open\.feishu\.cn/open-apis/bot/v2/hook/[0-9a-f]{8}-[0-9a-f-]{20,}", re.I)

REQUIRED_FILES = [
    "README.md",
    ".gitignore",
    "config/watchlist.json",
    "config/sources.json",
    "config/rules.json",
    "config/schedule.json",
    "docs/architecture.md",
    "docs/today-setup.md",
    "docs/roadmap.md",
    "docs/decisions-and-sources.md",
    "docs/setup.html",
    "prompts/01-morning-brief.md",
    "prompts/02-evening-brief.md",
    "prompts/03-weekly-review.md",
    "prompts/04-major-event-monitor.md",
    "prompts/05-fact-check-manual.md",
    "fixtures/sample_feed_v1.xml",
    "fixtures/sample_feed_v2_revised.xml",
    "scripts/common.py",
    "scripts/fetch_digest.py",
    "scripts/check_sources.py",
    "scripts/build_setup_html.py",
    "scripts/test_acceptance.py",
    "workers/README.md",
    "workers/schema.sql",
    "workers/wrangler.toml.example",
    "workers/src/index.js",
]

TEXT_SUFFIXES = {".md", ".json", ".py", ".js", ".sql", ".yml", ".yaml", ".xml", ".html", ".toml", ".example", ".txt"}


def main() -> int:
    errors: list[str] = []

    for rel in REQUIRED_FILES:
        if not (ROOT / rel).is_file():
            errors.append(f"Missing required file: {rel}")

    rules_path = ROOT / "config" / "rules.json"
    forbidden: list[str] = []
    if rules_path.is_file():
        try:
            rules = json.loads(rules_path.read_text(encoding="utf-8"))
            forbidden = rules.get("forbidden_in_public_repo_patterns", [])
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in config/rules.json: {exc}")

    for cfg in sorted((ROOT / "config").glob("*.json")):
        try:
            json.loads(cfg.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {cfg.relative_to(ROOT)}: {exc}")

    # Scan repository files for accidental local paths, secrets, or private copy-trading phrases
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        parts = set(rel.parts)
        if ".git" in parts or "__pycache__" in parts or "live" in parts or "local" in parts:
            continue
        if rel.as_posix() in {"config/rules.json", "scripts/validate_repo.py"}:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and not path.name.endswith(".example"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pat in forbidden:
            if pat in text:
                errors.append(f"Forbidden public-repo pattern {pat!r} found in {rel.as_posix()}")
        if WEBHOOK_SECRET_RE.search(text):
            errors.append(f"Potential live Feishu webhook URL found in {rel.as_posix()}")

    if errors:
        print("VALIDATION FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"VALIDATION OK: {len(REQUIRED_FILES)} required files checked, JSON valid, privacy scan clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
