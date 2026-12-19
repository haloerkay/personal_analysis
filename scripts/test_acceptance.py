"""Single-command offline acceptance test for fetch_digest.py.

Verifies:
1. First run on sample_feed_v1.xml ingests 3 NEW items and 0 corrections.
2. Second run on identical sample_feed_v1.xml emits 0 NEW items and 0 corrections.
3. Third run on sample_feed_v2_revised.xml emits 0 NEW items and 1 CORRECTION placed FIRST.
4. Run where all sources fail exits non-zero (code 2).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FETCH = ROOT / "scripts" / "fetch_digest.py"
V1 = ROOT / "fixtures" / "sample_feed_v1.xml"
V2 = ROOT / "fixtures" / "sample_feed_v2_revised.xml"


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
        out1 = tmp_dir / "run1.md"
        out2 = tmp_dir / "run2.md"
        out3 = tmp_dir / "run3.md"
        out4 = tmp_dir / "run4.md"

        # 1. Initial ingest
        r1 = run_fetch(["--fixture", str(V1), "--state-db", str(db), "--out", str(out1)])
        assert r1.returncode == 0, f"Run 1 failed: {r1.stderr}"
        s1 = json.loads(r1.stdout)
        assert s1["new_items"] == 3 and s1["corrections"] == 0, f"Unexpected Run 1 summary: {s1}"
        print(f"[PASS] Run 1 (first ingest): {s1}")

        # 2. Same input -> 0 new
        r2 = run_fetch(["--fixture", str(V1), "--state-db", str(db), "--out", str(out2)])
        assert r2.returncode == 0, f"Run 2 failed: {r2.stderr}"
        s2 = json.loads(r2.stdout)
        assert s2["new_items"] == 0 and s2["corrections"] == 0 and s2["unchanged"] == 3, f"Unexpected Run 2 summary: {s2}"
        print(f"[PASS] Run 2 (repeat dedup = 0 new): {s2}")

        # 3. Revised input -> 1 correction placed BEFORE new-items section
        r3 = run_fetch(["--fixture", str(V2), "--state-db", str(db), "--out", str(out3)])
        assert r3.returncode == 0, f"Run 3 failed: {r3.stderr}"
        s3 = json.loads(r3.stdout)
        assert s3["new_items"] == 0 and s3["corrections"] == 1 and s3["unchanged"] == 2, f"Unexpected Run 3 summary: {s3}"
        md3 = out3.read_text(encoding="utf-8")
        assert "## 🔴 更正与修订（优先置顶）" in md3, "Missing correction section header."
        assert md3.index("## 🔴 更正与修订（优先置顶）") < md3.index("## 🆕 新增条目"), "Correction must appear before new items."
        assert "https://example.com/fixtures/ant-8k-001" in md3, "Original link missing from correction report."
        print(f"[PASS] Run 3 (revision -> correction first): {s3}")

        # 4. All sources fail -> non-zero exit (2)
        missing = tmp_dir / "does-not-exist.xml"
        r4 = run_fetch(["--fixture", str(missing), "--state-db", str(db), "--out", str(out4)])
        assert r4.returncode == 2, f"Expected exit code 2 when all sources fail, got {r4.returncode}"
        print(f"[PASS] Run 4 (all sources failed -> exit code {r4.returncode})")

    print("\nALL OFFLINE ACCEPTANCE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
