"""Zero-token market snapshot fetcher (major US/CN/HK indices, BTC/ETH/SOL, global macro, Fear & Greed).

Best-effort helper: if an individual symbol fails, it is skipped gracefully
so market data hiccups never break news brief publication.
"""

from __future__ import annotations

import json
from pathlib import Path
from common import load_json
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from common import CST

YAHOO_SYMBOLS = [
    ("global", "GC=F", "黄金期货"),
    ("global", "SI=F", "白银期货"),
    ("global", "CL=F", "WTI 原油期货"),
    ("global", "DX-Y.NYB", "美元指数"),
    ("global", "^TNX", "美债 10 年收益率 (%)"),
    ("global", "CNY=X", "美元 / 人民币"),
    ("us", "^GSPC", "标普500"),
    ("us", "^NDX", "纳指100"),
    ("us", "^IXIC", "纳斯达克综合"),
    ("us", "^DJI", "道琼斯指数"),
    ("us", "^ICESEMIT", "纽约半导体总回报"),
    ("crypto", "BTC-USD", "BTC"),
    ("crypto", "ETH-USD", "ETH"),
    ("crypto", "SOL-USD", "SOL"),
]

# Exported for SEC filing/news alias matching (individual equities are excluded from market quotes).
WATCH = load_json(Path(__file__).resolve().parents[1] / "config/watchlist.json")["priority_1"]
STOCKS = WATCH["us_equities_and_semis"]["core"]


FNG_ZH = {
    "Extreme Fear": "极度恐慌",
    "Fear": "恐慌",
    "Neutral": "中性",
    "Greed": "贪婪",
    "Extreme Greed": "极度贪婪",
}


def _fetch_yahoo_one(item: tuple[str, str, str]) -> dict | None:
    group, symbol, label = item
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=1mo&interval=1d"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 personal-analysis/0.1"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.load(resp)
        result = (data.get("chart") or {}).get("result") or []
        if not result:
            return None
        meta = result[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        closes = [
            float(c)
            for c in (((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
            if c is not None
        ]
        # Prefer latest completed prior close for 1-day delta (range=5d chartPreviousClose is 5 trading days ago).
        prev_close = None
        if len(closes) >= 2:
            if price is not None and abs(float(price) - closes[-1]) / max(abs(closes[-1]), 1e-9) < 0.0005:
                prev_close = closes[-2]
            else:
                prev_close = closes[-1]
        elif closes:
            prev_close = closes[0]

        if price is None:
            return None
        price_f = float(price)
        pct = ((price_f - prev_close) / prev_close * 100.0) if prev_close and prev_close > 0 else None
        ts = meta.get("regularMarketTime")
        ts_str = datetime.fromtimestamp(ts, tz=CST).strftime("%m-%d %H:%M") if ts else ""
        return {
            "group": group,
            "symbol": symbol,
            "label": label,
            "trend": [round(c,4) for c in closes[-7:]],
            "price": round(price_f, 4 if symbol=="CNY=X" else 2),
            "pct": round(pct, 2) if pct is not None else None,
            "time": ts_str,
            "source": "Yahoo Finance",
        }
    except Exception:
        return None


def _fetch_sina_cn_hk() -> list[dict]:
    url = "https://hq.sinajs.cn/list=sh000001,sz399001,sh000300,sz399006,sh000688,rt_hkHSI,rt_hkHSTECH"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("gbk", errors="replace")
    except Exception:
        return []

    rows: list[dict] = []
    mapping = {
        "sh000001": ("000001", "上证指数", 2, 3, 30, 31),
        "sz399001": ("399001", "深证成指", 2, 3, 30, 31),
        "sh000300": ("000300", "沪深300", 2, 3, 30, 31),
        "sz399006": ("399006", "创业板指", 2, 3, 30, 31),
        "sh000688": ("000688", "科创50", 2, 3, 30, 31),
    }
    hk_mapping = {
        "rt_hkHSI": ("HSI", "恒生指数"),
        "rt_hkHSTECH": ("HSTECH", "恒生科技"),
    }
    for line in raw.strip().splitlines():
        if '="' not in line:
            continue
        lhs, rhs = line.split('="', 1)
        code_key = lhs.replace("var hq_str_", "").strip()
        parts = rhs.rstrip('";').split(",")
        if code_key in mapping and len(parts) > 31:
            sym, label, prev_i, cur_i, d_i, t_i = mapping[code_key]
            try:
                prev_c = float(parts[prev_i])
                cur_p = float(parts[cur_i])
                pct = (cur_p - prev_c) / prev_c * 100.0 if prev_c > 0 else None
                ts_str = f"{parts[d_i][5:]} {parts[t_i][:5]}" if len(parts[d_i]) >= 10 else ""
                rows.append(
                    {
                        "group": "cn_hk",
                        "symbol": sym,
                        "label": label,
                        "price": round(cur_p, 2),
                        "pct": round(pct, 2) if pct is not None else None,
                        "time": ts_str,
                        "source": "新浪行情",
                    }
                )
            except ValueError:
                continue
        elif code_key in hk_mapping and len(parts) > 18:
            sym, label = hk_mapping[code_key]
            try:
                prev_c = float(parts[3])
                cur_p = float(parts[6])
                pct = float(parts[8]) if parts[8] else ((cur_p - prev_c) / prev_c * 100.0 if prev_c > 0 else None)
                d_str = parts[17].replace("/", "-")
                t_str = parts[18][:5]
                ts_str = f"{d_str[5:]} {t_str}" if len(d_str) >= 10 else ""
                rows.append(
                    {
                        "group": "cn_hk",
                        "symbol": sym,
                        "label": label,
                        "price": round(cur_p, 2),
                        "pct": round(pct, 2) if pct is not None else None,
                        "time": ts_str,
                        "source": "新浪行情",
                    }
                )
            except ValueError:
                continue
    return rows


def _fetch_fear_greed() -> dict | None:
    try:
        req = urllib.request.Request(
            "https://api.alternative.me/fng/?limit=1",
            headers={"User-Agent": "personal-analysis/0.1"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.load(resp)
        entry = (data.get("data") or [])[0]
        val = int(entry["value"])
        cls_en = entry.get("value_classification", "")
        ts = int(entry.get("timestamp", 0))
        return {
            "value": val,
            "label": FNG_ZH.get(cls_en, cls_en),
            "time": datetime.fromtimestamp(ts, tz=CST).strftime("%m-%d %H:%M") if ts else "",
            "source": "Alternative.me",
        }
    except Exception:
        return None


def fetch_market_snapshot() -> dict:
    with ThreadPoolExecutor(8) as pool:
        yf_futures = list(pool.map(_fetch_yahoo_one, YAHOO_SYMBOLS))
        sina_rows = _fetch_sina_cn_hk()
        fng = _fetch_fear_greed()

    items = [r for r in yf_futures if r] + sina_rows
    return {
        "updated": datetime.now(CST).strftime("%Y-%m-%d %H:%M"),
        "items": items,
        "fear_greed": fng,
        "note": "每半小时尝试更新 · 公开收盘/延迟快照与恐慌贪婪参考，不替代券商或交易所实时行情。",
    }


def main() -> int:
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Fetch zero-token market snapshot JSON.")
    parser.add_argument("--out", type=Path, default=Path("market.json"))
    args = parser.parse_args()

    snapshot = fetch_market_snapshot()
    if not snapshot["items"] and not snapshot["fear_greed"]:
        raise SystemExit("ERROR: All market snapshot endpoints failed.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(snapshot['items'])} market quotes (updated {snapshot['updated']} CST) -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
