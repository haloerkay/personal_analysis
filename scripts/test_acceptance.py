"""Single-command offline acceptance & regression test suite for fetch_digest.py.

Verifies:
1. First run on sample_feed_v1.xml ingests 3 NEW items.
2. Second run on identical sample_feed_v1.xml emits 0 NEW items, 0 content/timestamp changes.
3. Timestamp-only change emits 0 content changes and 1 timestamp change (never mislabeled as content change).
4. Revised content emits 1 content change placed FIRST ("内容变更待核实"), and changes past 400 chars are detected.
5. Single HTML error page fixture MUST fail with exit code 2 (no false success).
6. Valid empty RSS feed fixture exits 0 and is explicitly reported as a legal empty feed.
7. Partial failure (1 valid feed + 1 HTML error page) exits 0 and marks report as "覆盖不全".
8. Invalid CLI options (--limit-per-source out of range, unknown --only ID) exit with code 2.
9. HTTP gzip feeds decode before parsing, including a response with no encoding header.
"""

from __future__ import annotations

import gzip
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from common import fetch_raw_bytes

ROOT = Path(__file__).resolve().parent.parent
FETCH = ROOT / "scripts" / "fetch_digest.py"
V1 = ROOT / "fixtures" / "sample_feed_v1.xml"
V2_TS = ROOT / "fixtures" / "sample_feed_v2_timestamp_only.xml"
V2_REV = ROOT / "fixtures" / "sample_feed_v2_revised.xml"
HTML_ERR = ROOT / "fixtures" / "sample_html_error.xml"
EMPTY_RSS = ROOT / "fixtures" / "sample_empty_rss.xml"


def run_fetch(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(FETCH), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = tmp_dir / "state.sqlite3"

        # 1. Initial ingest
        r1 = run_fetch(["--fixture", str(V1), "--state-db", str(db), "--out", str(tmp_dir / "run1.md")])
        assert r1.returncode == 0, f"Run 1 failed: {r1.stderr}"
        s1 = json.loads(r1.stdout)
        assert s1["new_items"] == 3 and s1["content_changes"] == 0 and s1["timestamp_changes"] == 0, s1
        print(f"[PASS] 1. First ingest: {s1}")

        # 2. Same input -> 0 new
        r2 = run_fetch(["--fixture", str(V1), "--state-db", str(db), "--out", str(tmp_dir / "run2.md")])
        assert r2.returncode == 0, f"Run 2 failed: {r2.stderr}"
        s2 = json.loads(r2.stdout)
        assert s2["new_items"] == 0 and s2["content_changes"] == 0 and s2["timestamp_changes"] == 0 and s2["unchanged"] == 3, s2
        print(f"[PASS] 2. Repeat dedup = 0 new: {s2}")

        # 3. Timestamp-only bump -> timestamp_changes=1, content_changes=0
        out3 = tmp_dir / "run3_ts.md"
        r3 = run_fetch(["--fixture", str(V2_TS), "--state-db", str(db), "--out", str(out3)])
        assert r3.returncode == 0, f"Run 3 failed: {r3.stderr}"
        s3 = json.loads(r3.stdout)
        assert s3["content_changes"] == 0 and s3["timestamp_changes"] == 1 and s3["new_items"] == 0 and s3["unchanged"] == 2, s3
        md3 = out3.read_text(encoding="utf-8")
        assert "## 🕒 仅发布时间变更（正文未变）" in md3
        assert "## 🔴 内容变更待核实（优先置顶）" not in md3
        print(f"[PASS] 3. Timestamp-only change separated from content change: {s3}")

        # 4. Content revision -> content_changes=1 placed BEFORE new items
        out4 = tmp_dir / "run4_rev.md"
        r4 = run_fetch(["--fixture", str(V2_REV), "--state-db", str(db), "--out", str(out4)])
        assert r4.returncode == 0, f"Run 4 failed: {r4.stderr}"
        s4 = json.loads(r4.stdout)
        assert s4["content_changes"] == 1 and s4["timestamp_changes"] == 0 and s4["new_items"] == 0 and s4["unchanged"] == 2, s4
        md4 = out4.read_text(encoding="utf-8")
        assert "## 🔴 内容变更待核实（优先置顶）" in md4
        assert md4.index("## 🔴 内容变更待核实（优先置顶）") < md4.index("## 🆕 新增条目")
        assert "来源链接" in md4
        print(f"[PASS] 4. Content change placed first: {s4}")

        # 4b. Change past character 400 must still be detected by full-summary hash
        long_prefix = "A" * 450
        long_v1 = tmp_dir / "long_v1.xml"
        long_v2 = tmp_dir / "long_v2.xml"
        long_v1.write_text(
            f'<rss version="2.0"><channel><title>T</title><item><guid>g1</guid><title>Same</title>'
            f'<link>https://example.com/long</link><description>{long_prefix} tail-one</description></item></channel></rss>',
            encoding="utf-8",
        )
        long_v2.write_text(
            f'<rss version="2.0"><channel><title>T</title><item><guid>g1</guid><title>Same</title>'
            f'<link>https://example.com/long</link><description>{long_prefix} tail-two</description></item></channel></rss>',
            encoding="utf-8",
        )
        db_long = tmp_dir / "long.sqlite3"
        assert run_fetch(["--fixture", str(long_v1), "--state-db", str(db_long), "--out", str(tmp_dir / "l1.md")]).returncode == 0
        rl2 = run_fetch(["--fixture", str(long_v2), "--state-db", str(db_long), "--out", str(tmp_dir / "l2.md")])
        assert rl2.returncode == 0
        sl2 = json.loads(rl2.stdout)
        assert sl2["content_changes"] == 1, f"Change past 400 chars was missed: {sl2}"
        print(f"[PASS] 4b. Full-summary hash detects edit past 400 chars: {sl2}")

        # 5. Single HTML error page -> MUST exit 2 (refuse false success)
        r5 = run_fetch(["--fixture", str(HTML_ERR), "--state-db", str(tmp_dir / "err.sqlite3"), "--out", str(tmp_dir / "r5.md")])
        assert r5.returncode == 2, f"Expected exit code 2 for HTML error page, got {r5.returncode}: {r5.stdout}"
        print(f"[PASS] 5. Single HTML error page rejected with exit code {r5.returncode}")

        # 6. Valid empty RSS feed -> exit 0 and explicitly recorded as empty_sources=1
        out6 = tmp_dir / "r6_empty.md"
        r6 = run_fetch(["--fixture", str(EMPTY_RSS), "--state-db", str(tmp_dir / "empty.sqlite3"), "--out", str(out6)])
        assert r6.returncode == 0, f"Valid empty RSS should exit 0, got {r6.returncode}: {r6.stderr}"
        s6 = json.loads(r6.stdout)
        assert s6["ok_sources"] == 1 and s6["empty_sources"] == 1 and s6["failed_sources"] == 0 and s6["new_items"] == 0, s6
        md6 = out6.read_text(encoding="utf-8")
        assert "## ℹ️ 合法但当前无条目的信源" in md6
        print(f"[PASS] 6. Valid empty RSS listed separately: {s6}")

        # 7. Partial failure (1 valid + 1 HTML error page) -> exit 0, marked "覆盖不全"
        out7 = tmp_dir / "r7_partial.md"
        r7 = run_fetch(
            ["--fixture", str(V1), "--fixture", str(HTML_ERR), "--state-db", str(tmp_dir / "part.sqlite3"), "--out", str(out7)]
        )
        assert r7.returncode == 0, f"Partial coverage should exit 0, got {r7.returncode}: {r7.stderr}"
        s7 = json.loads(r7.stdout)
        assert s7["ok_sources"] == 1 and s7["failed_sources"] == 1 and s7["partial_coverage"] is True, s7
        md7 = out7.read_text(encoding="utf-8")
        assert "覆盖不全" in md7
        print(f"[PASS] 7. Partial failure explicitly marked incomplete: {s7}")

        # 8. CLI input validation: invalid limit & unknown source ID
        r8a = run_fetch(["--only", "techmeme", "--limit-per-source", "0"])
        r8b = run_fetch(["--only", "techmeme", "--limit-per-source", "99"])
        r8c = run_fetch(["--only", "nonexistent_source_id", "--limit-per-source", "5"])
        assert r8a.returncode == 2 and r8b.returncode == 2 and r8c.returncode == 2, (r8a.returncode, r8b.returncode, r8c.returncode)
        print("[PASS] 8. Invalid --limit-per-source and unknown --only rejected with exit code 2")

    xml = V1.read_bytes()
    for body, encoding in [(xml, "identity"), (gzip.compress(xml), "gzip"), (gzip.compress(xml), "")]:
        response = io.BytesIO(body)
        response.headers = {"Content-Encoding": encoding}
        with patch("urllib.request.urlopen", return_value=response):
            assert fetch_raw_bytes("https://example.com/news.xml", "test") == xml
    print("[PASS] 9. Plain and gzip HTTP feeds return the same XML")

    print("\nALL OFFLINE ACCEPTANCE & REGRESSION CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
