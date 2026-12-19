"""Probe connectivity and latency of configured public sources (stdlib only)."""

from __future__ import annotations

import argparse
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import load_json  # noqa: E402


def probe(name: str, url: str, user_agent: str, timeout: int) -> bool:
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sample = resp.read(256)
            ms = int((time.monotonic() - t0) * 1000)
            ctype = resp.headers.get("Content-Type", "")
            print(f"OK   {name:28s} status={resp.status} {ms:4d}ms bytes>={len(sample):3d} {ctype[:36]}")
            return True
    except Exception as exc:  # noqa: BLE001
        ms = int((time.monotonic() - t0) * 1000)
        print(f"FAIL {name:28s} {ms:4d}ms err={type(exc).__name__}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe configured public RSS/Atom/API endpoints.")
    parser.add_argument("--sources", type=Path, default=ROOT / "config" / "sources.json")
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--check-okx-public", action="store_true", help="Also probe OKX public lead-trader endpoint.")
    args = parser.parse_args()

    cfg = load_json(args.sources)
    ua = cfg.get("user_agent", "personal-analysis-probe/0.1")

    ok = 0
    total = 0
    for src in cfg.get("sources", []):
        if not src.get("enabled", True):
            continue
        total += 1
        if probe(src["id"], src["url"], ua, args.timeout):
            ok += 1

    if args.check_okx_public:
        opt = cfg.get("optional_probes", {}).get("okx_public_lead_traders")
        if opt:
            total += 1
            if probe("okx_public_lead_traders", opt["url"], ua, args.timeout):
                ok += 1

    print(f"\nSummary: {ok}/{total} reachable.")
    return 2 if ok == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
