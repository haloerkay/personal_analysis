"""Zero-token market snapshot fetcher (Yahoo Finance, Sina A/HK indices, Fear & Greed).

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
    ("us", "^NDX", "纳指100"),
    ("us", "^GSPC", "标普500"),
    ("us", "^ICESEMIT", "纽约半导体总回报"),
    ("us", "^IXIC", "纳斯达克综合"),
    ("us", "SOXL", "SOXL（3x半导体）"),
    ("us", "NVDA", "英伟达 NVDA"),
    ("us", "MU", "美光 MU"),
    ("us", "ANT", "Anthropic ANT"),
    ("crypto", "BTC-USD", "BTC"),
    ("crypto", "ETH-USD", "ETH"),
    ("crypto", "SOL-USD", "SOL"),
]

WATCH = load_json(Path(__file__).resolve().parents[1] / "config/watchlist.json")["priority_1"]
STOCKS = WATCH["us_equities_and_semis"]["core"]
YAHOO_SYMBOLS += [("us", s["ticker"], s["name"]+" "+s["ticker"]) for s in STOCKS
                  if s["ticker"] not in {item[1] for item in YAHOO_SYMBOLS}]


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
    url = "https://hq.sinajs.cn/list=sh000300,sz399006,sh000688,rt_hkHSTECH"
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
        "sh000300": ("000300", "沪深300", 2, 3, 30, 31),
        "sz399006": ("399006", "创业板指", 2, 3, 30, 31),
        "sh000688": ("000688", "科创50", 2, 3, 30, 31),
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
        elif code_key == "rt_hkHSTECH" and len(parts) > 18:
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
                        "symbol": "HSTECH",
                        "label": "恒生科技",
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


def _fetch_defillama_liquidity() -> dict:
    """Fetch total stablecoin supply (USDT/USDC) and ETH/SOL TVL from DefiLlama open API."""
    out: dict = {}
    ua = "Mozilla/5.0 personal-analysis/0.2"
    try:
        req = urllib.request.Request("https://stablecoins.llama.fi/stablecoins?includePrices=false", headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
        assets = data.get("peggedAssets") or []
        total_b = 0.0
        usdt_b = 0.0
        usdc_b = 0.0
        for a in assets:
            circ = float(((a.get("circulating") or {}).get("peggedUSD")) or 0.0)
            total_b += circ / 1e9
            sym = str(a.get("symbol") or "").upper()
            if sym == "USDT":
                usdt_b = circ / 1e9
            elif sym == "USDC":
                usdc_b = circ / 1e9
        if total_b > 0:
            out["stablecoin_total_b"] = round(total_b, 2)
            out["usdt_b"] = round(usdt_b, 2)
            out["usdc_b"] = round(usdc_b, 2)
    except Exception:
        pass
    try:
        req = urllib.request.Request("https://api.llama.fi/v2/chains", headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=10) as resp:
            chains = json.load(resp)
        if isinstance(chains, list):
            by_name = {str(c.get("name") or ""): float(c.get("tvl") or 0.0) for c in chains}
            if by_name.get("Ethereum"):
                out["eth_tvl_b"] = round(by_name["Ethereum"] / 1e9, 2)
            if by_name.get("Solana"):
                out["sol_tvl_b"] = round(by_name["Solana"] / 1e9, 2)
    except Exception:
        pass
    return out


def _fetch_okx_funding_one(pair: tuple[str, str]) -> dict | None:
    inst_id, label = pair
    ua = "Mozilla/5.0 personal-analysis/0.2"
    try:
        req = urllib.request.Request(
            f"https://www.okx.com/api/v5/public/funding-rate?instId={urllib.parse.quote(inst_id)}",
            headers={"User-Agent": ua},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.load(resp)
        if data.get("code") != "0" or not isinstance(data.get("data"), list) or not data["data"]:
            return None
        row = data["data"][0]
        fr = float(row.get("fundingRate", 0.0)) * 100.0
        out: dict = {"symbol": label, "funding_pct": round(fr, 4)}
        try:
            req_oi = urllib.request.Request(
                f"https://www.okx.com/api/v5/public/open-interest?instType=SWAP&instId={urllib.parse.quote(inst_id)}",
                headers={"User-Agent": ua},
            )
            with urllib.request.urlopen(req_oi, timeout=8) as resp_oi:
                oi_data = json.load(resp_oi)
            if oi_data.get("code") == "0" and oi_data.get("data"):
                oi_usd = float(oi_data["data"][0].get("oiUsd") or 0.0)
                if oi_usd > 0:
                    out["oi_usd_b"] = round(oi_usd / 1e9, 2)
        except Exception:
            pass
        return out
    except Exception:
        return None


def fetch_market_snapshot() -> dict:
    with ThreadPoolExecutor(8) as pool:
        yf_futures = list(pool.map(_fetch_yahoo_one, YAHOO_SYMBOLS))
        okx_futures = list(
            pool.map(
                _fetch_okx_funding_one,
                [("BTC-USDT-SWAP", "BTC"), ("ETH-USDT-SWAP", "ETH"), ("SOL-USDT-SWAP", "SOL")],
            )
        )
        sina_rows = _fetch_sina_cn_hk()
        fng = _fetch_fear_greed()
        llama = _fetch_defillama_liquidity()

    items = [r for r in yf_futures if r] + sina_rows
    funding = [r for r in okx_futures if r]
    liquidity: dict = {}
    if llama:
        liquidity.update(llama)
    from events import etf_flows
    liquidity["flows"] = etf_flows()
    if funding:
        liquidity["okx_funding"] = funding
    return {
        "updated": datetime.now(CST).strftime("%Y-%m-%d %H:%M"),
        "items": items,
        "fear_greed": fng,
        "liquidity": liquidity if liquidity else None,
        "note": "每半小时尝试更新 · 公开收盘/延迟快照与链上/资金费率参考，不替代券商或交易所实时行情；SOXL 目标为纽约半导体指数单日表现的三倍。ETF 净流量按美国交易日统计。",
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
