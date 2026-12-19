"""Shared zero-dependency helpers for RSS/Atom parsing, hashing, and SQLite state."""

from __future__ import annotations

import hashlib
import html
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
ATOM_NS = "{http://www.w3.org/2005/Atom}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"


@dataclass(frozen=True)
class FeedItem:
    source_id: str
    source_name: str
    tier: int
    category: str
    item_key: str
    title: str
    link: str
    published_raw: str
    published_cst: str
    summary: str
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


def fetch_raw_bytes(target: str, user_agent: str, timeout: int = 12) -> bytes:
    parsed = urllib.parse.urlsplit(target)
    if parsed.scheme in {"http", "https"}:
        req = urllib.request.Request(target, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    if parsed.scheme == "file":
        return Path(urllib.request.url2pathname(parsed.path)).read_bytes()
    return Path(target).read_bytes()


def _text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return "".join(elem.itertext()).strip()


def parse_feed_xml(
    raw_bytes: bytes,
    source_id: str,
    source_name: str,
    tier: int,
    category: str,
    limit: int = 20,
) -> list[FeedItem]:
    root = ET.fromstring(raw_bytes)
    items: list[FeedItem] = []

    # RSS 2.0 / RSS 1.0 channel items
    rss_items = root.findall(".//item")
    if rss_items:
        for node in rss_items[:limit]:
            title = strip_html(_text(node.find("title")))
            link = normalize_url(_text(node.find("link")))
            guid = _text(node.find("guid"))
            pub_raw = _text(node.find("pubDate")) or _text(node.find(f"{DC_NS}date"))
            desc = strip_html(
                _text(node.find("description")) or _text(node.find(f"{CONTENT_NS}encoded"))
            )[:400]
            key_basis = guid or link or f"{source_id}:{title}"
            item_key = f"{source_id}::{key_basis}"
            content_hash = sha256_text(f"{title}\n{pub_raw}\n{desc}")
            items.append(
                FeedItem(
                    source_id=source_id,
                    source_name=source_name,
                    tier=tier,
                    category=category,
                    item_key=item_key,
                    title=title or "(no title)",
                    link=link,
                    published_raw=pub_raw,
                    published_cst=format_timestamp_cst(pub_raw),
                    summary=desc,
                    content_hash=content_hash,
                )
            )
        return items

    # Atom 1.0 entries
    atom_entries = root.findall(f"{ATOM_NS}entry") or root.findall(".//entry")
    for node in atom_entries[:limit]:
        title = strip_html(_text(node.find(f"{ATOM_NS}title")) or _text(node.find("title")))
        entry_id = _text(node.find(f"{ATOM_NS}id")) or _text(node.find("id"))
        pub_raw = (
            _text(node.find(f"{ATOM_NS}updated"))
            or _text(node.find(f"{ATOM_NS}published"))
            or _text(node.find("updated"))
        )
        summary = strip_html(
            _text(node.find(f"{ATOM_NS}summary"))
            or _text(node.find(f"{ATOM_NS}content"))
            or _text(node.find("summary"))
        )[:400]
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
        content_hash = sha256_text(f"{title}\n{pub_raw}\n{summary}")
        items.append(
            FeedItem(
                source_id=source_id,
                source_name=source_name,
                tier=tier,
                category=category,
                item_key=item_key,
                title=title or "(no title)",
                link=link,
                published_raw=pub_raw,
                published_cst=format_timestamp_cst(pub_raw),
                summary=summary,
                content_hash=content_hash,
            )
        )
    return items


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
) -> tuple[list[dict], list[dict], int]:
    """Return (corrections, new_items, unchanged_count)."""
    corrections: list[dict] = []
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
                    item.summary,
                    item.content_hash,
                    now_iso,
                    now_iso,
                ),
            )
            new_items.append({"status": "NEW", "item": item})
        else:
            prev_title, prev_summary, prev_pub, prev_hash, rev_count = row
            if prev_hash == item.content_hash:
                conn.execute(
                    "UPDATE seen_items SET last_seen_at = ? WHERE item_key = ?",
                    (now_iso, item.item_key),
                )
                unchanged += 1
            else:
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
                        item.summary,
                        item.content_hash,
                        now_iso,
                        rev_count + 1,
                        item.item_key,
                    ),
                )
                corrections.append(
                    {
                        "status": "CORRECTION",
                        "item": item,
                        "previous_title": prev_title,
                        "previous_published": prev_pub,
                        "previous_summary": prev_summary,
                        "revision_number": rev_count + 1,
                    }
                )
    conn.commit()
    return corrections, new_items, unchanged
