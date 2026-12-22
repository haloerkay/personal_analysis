"""Shared zero-dependency helpers for RSS/Atom parsing, hashing, and SQLite state."""

from __future__ import annotations

import gzip
import hashlib
import html
import io
import json
import re
import sqlite3
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterable

CST = timezone(timedelta(hours=8))
MAX_FEED_BYTES = 16 * 1024 * 1024
ATOM_NS = "{http://www.w3.org/2005/Atom}"
RDF_NS = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
RSS1_NS = "{http://purl.org/rss/1.0/}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"


@dataclass(frozen=True)
class FeedItem:
    source_id: str
    source_name: str
    tier: int
    category: str
    is_aggregator: bool
    item_key: str
    title: str
    link: str
    published_raw: str
    published_cst: str
    summary_display: str
    summary_full: str
    content_hash: str


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    query_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in {"ref", "fbclid", "gclid"}
    ]
    clean_query = urllib.parse.urlencode(sorted(query_pairs))
    return urllib.parse.urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, clean_query, "")
    )


def format_timestamp_cst(raw: str) -> str:
    if not raw:
        return "unknown"
    raw = raw.strip()
    dt: datetime | None = None
    try:
        iso = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
    except ValueError:
        pass
    if dt is None:
        try:
            dt = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError):
            return raw
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(CST).strftime("%Y-%m-%d %H:%M CST")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_bounded(stream) -> bytes:
    data = stream.read(MAX_FEED_BYTES + 1)
    if len(data) > MAX_FEED_BYTES:
        raise ValueError("HTTP feed exceeds 16 MiB size limit")
    return data


def fetch_raw_bytes(target: str, user_agent: str, timeout: int = 12) -> bytes:
    parsed = urllib.parse.urlsplit(target)
    if parsed.scheme in {"http", "https"}:
        req = urllib.request.Request(target, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            encoding = resp.headers.get("Content-Encoding", "").strip().lower()
            raw = _read_bounded(resp)
        # urllib leaves HTTP gzip decoding to the caller. Some feeds omit the header.
        if encoding in {"gzip", "x-gzip"} or raw.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as stream:
                return _read_bounded(stream)
        if encoding not in {"", "identity"}:
            raise ValueError(f"Unsupported HTTP content encoding: {encoding}")
        return raw
    if parsed.scheme == "file":
        return Path(urllib.request.url2pathname(parsed.path)).read_bytes()
    return Path(target).read_bytes()


def _text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return "".join(elem.itertext()).strip()


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _extract_rss_items(
    nodes: list[ET.Element],
    source_id: str,
    source_name: str,
    tier: int,
    category: str,
    is_aggregator: bool,
    limit: int,
) -> list[FeedItem]:
    items: list[FeedItem] = []
    for node in nodes[:limit]:
        title = strip_html(_text(node.find("title")) or _text(node.find(f"{RSS1_NS}title")))
        link = normalize_url(_text(node.find("link")) or _text(node.find(f"{RSS1_NS}link")))
        guid = _text(node.find("guid"))
        pub_raw = _text(node.find("pubDate")) or _text(node.find(f"{DC_NS}date"))
        desc_full = strip_html(
            _text(node.find("description"))
            or _text(node.find(f"{RSS1_NS}description"))
            or _text(node.find(f"{CONTENT_NS}encoded"))
        )
        desc_display = desc_full[:400]
        key_basis = guid or link or f"{source_id}:{title}"
        item_key = f"{source_id}::{key_basis}"
        # Hash full title + full summary only (exclude published timestamp to avoid false content-change alerts).
        content_hash = sha256_text(f"{title}\n{desc_full}")
        items.append(
            FeedItem(
                source_id=source_id,
                source_name=source_name,
                tier=tier,
                category=category,
                is_aggregator=is_aggregator,
                item_key=item_key,
                title=title or "(no title)",
                link=link,
                published_raw=pub_raw,
                published_cst=format_timestamp_cst(pub_raw),
                summary_display=desc_display,
                summary_full=desc_full,
                content_hash=content_hash,
            )
        )
    return items


def parse_feed_xml(
    raw_bytes: bytes,
    source_id: str,
    source_name: str,
    tier: int,
    category: str,
    limit: int = 20,
    is_aggregator: bool = False,
) -> list[FeedItem]:
    """Parse strictly validated RSS 2.0, RSS 1.0 (RDF), or Atom 1.0 feeds.

    Raises ValueError for HTML error pages or unsupported XML root structures.
    Returns [] only for a structurally valid feed that currently contains zero entries.
    """
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML feed: {exc}") from exc

    root_local = _local_tag(root.tag)

    # RSS 2.0: <rss><channel>...</channel></rss>
    if root_local == "rss":
        channel = root.find("channel")
        if channel is None:
            raise ValueError("Invalid RSS 2.0 feed: missing <channel> element")
        rss_items = channel.findall("item")
        return _extract_rss_items(rss_items, source_id, source_name, tier, category, is_aggregator, limit)

    # RSS 1.0 (RDF): <rdf:RDF><channel>...</channel><item>...</item></rdf:RDF>
    if root.tag == f"{RDF_NS}RDF" or root_local == "rdf":
        channel = root.find(f"{RSS1_NS}channel")
        if channel is None:
            channel = root.find("channel")
        if channel is None:
            raise ValueError("Invalid RSS 1.0 (RDF) feed: missing <channel> element")
        rdf_items = root.findall(f"{RSS1_NS}item") or root.findall("item")
        return _extract_rss_items(rdf_items, source_id, source_name, tier, category, is_aggregator, limit)

    # Atom 1.0: <feed xmlns="http://www.w3.org/2005/Atom">...</feed>
    if root.tag == f"{ATOM_NS}feed" or root_local == "feed":
        if root.tag not in {f"{ATOM_NS}feed", "feed"}:
            raise ValueError(f"Unsupported feed namespace for <feed>: {root.tag}")
        atom_entries = root.findall(f"{ATOM_NS}entry") or root.findall("entry")
        items: list[FeedItem] = []
        for node in atom_entries[:limit]:
            title = strip_html(_text(node.find(f"{ATOM_NS}title")) or _text(node.find("title")))
            entry_id = _text(node.find(f"{ATOM_NS}id")) or _text(node.find("id"))
            pub_raw = (
                _text(node.find(f"{ATOM_NS}updated"))
                or _text(node.find(f"{ATOM_NS}published"))
                or _text(node.find("updated"))
                or _text(node.find("published"))
            )
            summary_full = strip_html(
                _text(node.find(f"{ATOM_NS}summary"))
                or _text(node.find(f"{ATOM_NS}content"))
                or _text(node.find("summary"))
                or _text(node.find("content"))
            )
            summary_display = summary_full[:400]
            link = ""
            for link_el in node.findall(f"{ATOM_NS}link") + node.findall("link"):
                rel = link_el.attrib.get("rel", "alternate")
                href = link_el.attrib.get("href", "").strip()
                if href and rel == "alternate":
                    link = normalize_url(href)
                    break
                if href and not link:
                    link = normalize_url(href)
            key_basis = entry_id or link or f"{source_id}:{title}"
            item_key = f"{source_id}::{key_basis}"
            # Hash full title + full summary only (exclude updated/published timestamp).
            content_hash = sha256_text(f"{title}\n{summary_full}")
            items.append(
                FeedItem(
                    source_id=source_id,
                    source_name=source_name,
                    tier=tier,
                    category=category,
                    is_aggregator=is_aggregator,
                    item_key=item_key,
                    title=title or "(no title)",
                    link=link,
                    published_raw=pub_raw,
                    published_cst=format_timestamp_cst(pub_raw),
                    summary_display=summary_display,
                    summary_full=summary_full,
                    content_hash=content_hash,
                )
            )
        return items

    raise ValueError(f"Unsupported feed root element <{root.tag}>; expected RSS <rss>/<channel>, RDF, or Atom <feed>")


def init_state_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_items (
            item_key TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            published_raw TEXT NOT NULL,
            summary TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            revision_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()
    return conn


def classify_and_upsert(
    conn: sqlite3.Connection, items: Iterable[FeedItem], now_iso: str
) -> tuple[list[dict], list[dict], list[dict], int]:
    """Return (content_changes, timestamp_changes, new_items, unchanged_count)."""
    content_changes: list[dict] = []
    timestamp_changes: list[dict] = []
    new_items: list[dict] = []
    unchanged = 0

    for item in items:
        row = conn.execute(
            "SELECT title, summary, published_raw, content_hash, revision_count FROM seen_items WHERE item_key = ?",
            (item.item_key,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO seen_items (
                    item_key, source_id, title, link, published_raw, summary,
                    content_hash, first_seen_at, last_seen_at, revision_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    item.item_key,
                    item.source_id,
                    item.title,
                    item.link,
                    item.published_raw,
                    item.summary_display,
                    item.content_hash,
                    now_iso,
                    now_iso,
                ),
            )
            new_items.append({"status": "NEW", "item": item})
            continue

        prev_title, prev_summary, prev_pub, prev_hash, rev_count = row
        if prev_hash != item.content_hash:
            conn.execute(
                """
                UPDATE seen_items
                SET title = ?, link = ?, published_raw = ?, summary = ?,
                    content_hash = ?, last_seen_at = ?, revision_count = ?
                WHERE item_key = ?
                """,
                (
                    item.title,
                    item.link,
                    item.published_raw,
                    item.summary_display,
                    item.content_hash,
                    now_iso,
                    rev_count + 1,
                    item.item_key,
                ),
            )
            content_changes.append(
                {
                    "status": "CONTENT_CHANGED",
                    "item": item,
                    "previous_title": prev_title,
                    "previous_published": prev_pub,
                    "previous_summary": prev_summary,
                    "revision_number": rev_count + 1,
                }
            )
        elif prev_pub != item.published_raw:
            conn.execute(
                "UPDATE seen_items SET published_raw = ?, last_seen_at = ? WHERE item_key = ?",
                (item.published_raw, now_iso, item.item_key),
            )
            timestamp_changes.append(
                {
                    "status": "TIMESTAMP_CHANGED",
                    "item": item,
                    "previous_published": prev_pub,
                }
            )
        else:
            conn.execute(
                "UPDATE seen_items SET last_seen_at = ? WHERE item_key = ?",
                (now_iso, item.item_key),
            )
            unchanged += 1

    conn.commit()
    return content_changes, timestamp_changes, new_items, unchanged


CRYPTO_NOISE = re.compile(
    r"巨鲸|鲸鱼|大户|早期地址|休眠地址|巨资转入|巨资转出|链上转账|地址转移|钱包转移|钱包私钥|助记词|"
    r"(?:增持|购入|买入).{0,24}(?:比特币|以太坊|以太币|BTC|ETH|SOL|供应量)|另购\s*\d+\s*枚|"
    r"持仓量|多单|空单|爆仓|清算线|不会被清算|资金费率|周报|日报|月报|盘点|"
    r"跌至\s*\$?\d|涨至\s*\$?\d|目标价|看涨|看跌|喊单|牛市|熊市|空投|meme|铭文|NFT|"
    r"\bwhale\b|early (?:address|wallet|holder)|dormant (?:wallet|address)|"
    r"moves?\s+\$?\d+(?:\.\d+)?\s*(?:million|billion|[mb])\b.{0,24}(?:eth|btc|sol|bitcoin|ethereum)|"
    r"(?:buys?|adds?|acquires?|purchases?)\s+[\d,.]+\s+(?:btc|eth|sol|bitcoin|ethereum|ether)|"
    r"\b(?:strategy|microstrategy|strive|bitmine)\b.{0,30}\b(?:btc|eth|bitcoin|ethereum)\b|"
    r"funding rate|open interest|longs?\s+liquidat|shorts?\s+liquidat|weekly report|"
    r"price (?:prediction|target|outlook)|won.?t be liquidated|airdrop|supply target|accumulat",
    re.I,
)

CRYPTO_MAJOR = re.compile(
    r"\b(?:SEC|CFTC|DOJ|Treasury|Federal Reserve|Fed|Congress|Senate|House|ECB|MiCA|PBOC)\b|"
    r"证监会|司法部|财政部|美联储|央行|国会|议会|参议院|众议院|法案|法典|立法|监管|禁令|制裁|起诉|罚款|和解|牌照|合规|"
    r"\b(?:spot|bitcoin|ethereum|crypto)\s+ETF\b.{0,30}(?:approv|reject|launch|halt|record)|"
    r"ETF.{0,20}(?:获批|批准|驳回|通过|终止)|"
    r"\b(?:exploit|hack(?:ed)?|stolen|drain(?:ed)?|breach|bankrupt(?:cy)?|insolven\w*|chapter 11|halt(?:s|ed)?|outage|depeg|freeze|major incident)\b|"
    r"被黑|盗走|被盗|漏洞|遭攻击|破产|停摆|停机|宕机|暂停提币|冻结|脱锚|挤兑|系统性风险|"
    r"稳定币法案|CBDC|数字美元|数字人民币|国家战略储备|战略比特币储备|strategic bitcoin reserve|"
    r"央行.{0,12}(?:数字货币|稳定币)|主网故障|重大升级",
    re.I,
)


def is_major_crypto_news(title: str) -> bool:
    """Allow only high-impact regulatory, sovereign, or systemic security crypto events."""
    return bool(CRYPTO_MAJOR.search(title) and not CRYPTO_NOISE.search(title))
