"""Public economic calendar and complete US ETF flow rows. Times are Beijing time."""
import re
import html
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from common import CST, fetch_raw_bytes

UA = "Mozilla/5.0 (compatible; Pulse; +https://github.com/haloerkay/personal_analysis)"
BEA = "https://www.bea.gov/news/schedule"
FED = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BLS = "https://www.bls.gov/schedule/news_release/bls.ics"
NYSE = "https://www.nyse.com/trade/hours-calendars"
HKEX = "https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/HKSCC/2026/ce_HKSCC_CLR_047_2026.pdf"
FLOW_URLS = {"BTC": "https://farside.co.uk/bitcoin-etf-flow-all-data/",
             "ETH": "https://farside.co.uk/ethereum-etf-flow-all-data/"}


def page(url):
    return fetch_raw_bytes(url, UA, 12).decode("utf8", "replace")


def plain(text):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", text)).split())


def eastern(dt):
    # US release times occur on weekdays. Use the post-2007 US DST rule, including on Windows.
    def sunday(month, base):
        start = datetime(dt.year, month, base, 2)
        return start + timedelta(days=(6-start.weekday()) % 7)
    hours = -4 if sunday(3, 8) <= dt < sunday(11, 1) else -5
    return dt.replace(tzinfo=timezone(timedelta(hours=hours))).astimezone(CST)


def parse_bea(text):
    year = re.search(r"Year\s+(20\d\d)", text)
    if not year:
        raise ValueError("BEA calendar unavailable")
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', text, re.S | re.I):
        match = re.search(r'class="release-date">([^<]+).*?<small[^>]*>([^<]+)', row, re.S)
        if not match:
            continue
        title = plain(row)
        for pat, label in [(r"Personal Income and Outlays", "美国个人收入与支出（含 PCE 物价指数）"),
                           (r"\bGDP\b|Gross Domestic Product", "美国国内生产总值（GDP）"),
                           ("International Trade in Goods", "美国国际贸易数据")]:
            if re.search(pat, title, re.I):
                when = datetime.strptime(" ".join([year[1], *match.groups()]), "%Y %B %d %I:%M %p")
                yield eastern(when), label
                break


def parse_fed(text):
    years = re.split(r'(\d{4}) FOMC Meetings', text)
    if len(years) < 3:
        raise ValueError("FOMC calendar unavailable")
    for year, content in zip(years[1::2], years[2::2]):
        for month, span in re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)', content, re.S):
            days = re.findall(r'\d+', span)
            if days:
                try:
                    dt = datetime.strptime(year+month.split('/')[-1].strip()[:3]+days[-1], "%Y%b%d")
                except ValueError:
                    continue
                yield eastern(dt.replace(hour=14)), "美联储议息会议结束（声明时间暂估）"


def parse_bls(text):
    if 'BEGIN:VCALENDAR' not in text:
        raise ValueError("BLS calendar unavailable")
    for entry in text.split('BEGIN:VEVENT')[1:]:
        stamp = re.search(r'DTSTART(?:;[^:\n]+)?:(\d{8}T\d{6})(Z?)', entry)
        if not stamp:
            continue
        for name, label in [('Employment Situation', '美国非农就业报告'), ('Consumer Price Index', '美国消费者物价指数（CPI）'),
                            ('Producer Price Index', '美国生产者物价指数（PPI）'), ('Job Openings', '美国职位空缺报告')]:
            if re.search('SUMMARY:.*'+name, entry, re.I):
                dt = datetime.strptime(stamp[1], '%Y%m%dT%H%M%S')
                yield (dt.replace(tzinfo=timezone.utc).astimezone(CST) if stamp[2] else eastern(dt)), label
                break


def calendar(now):
    sources = [(BEA, "美国经济分析局", parse_bea), (FED, "美联储", parse_fed), (BLS, "美国劳工统计局", parse_bls)]
    if now.month == 12:
        sources.append((BEA+"/next-year", "美国经济分析局次年日历", parse_bea))
    # Confirmed exchange notices. Closed sessions use the usual opening time as a marker.
    rows = [
        ("2026-12-24T12:00", "港股平安夜半日市，下午休市", HKEX, "港交所"),
        ("2026-12-25T02:00", "美股提前收盘（美国 24 日交易时段）", NYSE, "纽约证券交易所"),
        ("2026-12-25T09:30", "港股圣诞节休市", HKEX, "港交所"),
        ("2026-12-25T22:30", "美股圣诞节休市", NYSE, "纽约证券交易所"),
        ("2027-01-01T22:30", "美股元旦休市", NYSE, "纽约证券交易所"),
    ]
    missing = []
    def get(src):
        url, name, parser = src
        try:
            return [(dt.strftime("%Y-%m-%dT%H:%M"), title, url, name) for dt, title in parser(page(url))]
        except Exception:
            return []
    with ThreadPoolExecutor(4) as pool:
        for src, batch in zip(sources, pool.map(get, sources)):
            if not batch:
                missing.append(src[1])
            rows.extend(batch)
    events = []
    for stamp, title, url, name in sorted(set(rows)):
        dt = datetime.fromisoformat(stamp).replace(tzinfo=CST)
        if now <= dt < now+timedelta(days=7):
            events.append(dict(time=dt.isoformat(timespec="minutes"), title=title, url=url, source=name))
    return {"events": events, "missing": missing, "asof": now.isoformat(timespec="minutes")}


def flow_row(text, coin):
    if not re.search(r'>\s*Total\s*<', text):
        return None
    complete = {}
    for row in reversed(re.findall(r'<tr\b[^>]*>(.*?)</tr>', text, re.I | re.S)):
        cells = [plain(x) for x in re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.I | re.S)]
        if len(cells) < 5 or not re.fullmatch(r'\d{1,2} [A-Z][a-z]{2} 20\d\d', cells[0]):
            continue
        try:
            day = datetime.strptime(cells[0], '%d %b %Y').date()
            nums = [float(x.replace(',', '').replace('(', '-').replace(')', '')) for x in cells[1:]]
            if abs(sum(nums[:-1])-nums[-1]) > 1 or (datetime.now(CST).date()-day).days not in range(21):
                continue
            complete[day] = nums[-1]
            if len(complete) >= 7:
                break
        except ValueError:
            continue

    if complete:
        latest = max(complete)
        if (datetime.now(CST).date()-latest).days < 8:
            return dict(coin=coin, day=str(latest), usd_m=complete[latest], url=FLOW_URLS[coin],
                        history=[dict(day=str(day),usd_m=complete[day]) for day in sorted(complete)])


def etf_flows():
    def fetch(coin):
        try:
            return flow_row(page(FLOW_URLS[coin]), coin)
        except Exception:
            return None
    with ThreadPoolExecutor(2) as pool:
        return [f for f in pool.map(fetch, FLOW_URLS) if f]
