"""Offline checks for AI tools, stable releases, pricing and degraded builds."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from products import CST, build_products, prices, refresh, release, release_notes, topics, write_json

NOW = datetime(2026, 12, 21, 10, tzinfo=CST)
REPO = "modelcontextprotocol/python-sdk"
TAG = {"html_url": f"https://github.com/{REPO}/releases/tag/v2", "tag_name": "v2",
       "published_at": "2026-12-19T20:00:00Z", "body": "## Features\n- Adds support for OAuth authentication. (#1)"}
MODEL = {"id": "lab/example", "name": "Example", "created": 42, "context_length": 8192,
         "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
         "pricing": {"prompt": "0.00000025", "completion": "0.000002"}}


class Products(unittest.TestCase):
    def test_topics(self):
        def classify(title):
            return topics(dict(title=title, source="lab", category=0, translated=True))
        self.assertEqual(classify("Claude Code 支持 MCP 技能"), ["mcp", "coding"])
        self.assertEqual(classify("厂商发布新一代语音模型"), ["models"])
        self.assertEqual(classify("Agent SDK 新增工具调用"), ["agents"])
        self.assertEqual(classify("Claude API 输入价格下调"), ["pricing"])
        for title in ["AI 公司完成融资", "谷歌发布年度回顾与智能体展望", "公司股价走高", "模型评测榜单发布"]:
            self.assertEqual(classify(title), [])

    def test_prices(self):
        invalid = [dict(MODEL, id=f"lab/invalid{i}", pricing={"prompt": v, "completion": "0"})
                   for i, v in enumerate(["-1", None, "NaN", "Infinity"])]
        invalid.extend([dict(MODEL, id="lab/example:batch"), dict(MODEL, id="lab/../other"), {},
                        dict(MODEL, id="lab/image", architecture={"output_modalities": ["image"]})])
        quotes = prices({"data": invalid + [MODEL, MODEL]})
        self.assertEqual([(m["id"], m["input"], m["output"]) for m in quotes], [("lab/example", 0.25, 2)])

    def test_official_release(self):
        for fields in [{"prerelease": True}, {"draft": True}, {"html_url": "https://example.com/"}]:
            with self.assertRaises(ValueError):
                release(REPO, dict(TAG, **fields))
        item = release(REPO, TAG)
        self.assertTrue(item["time"].startswith("2026-12-20T04"))
        self.assertEqual(item["summary"], "Adds support for OAuth authentication.")

    @patch.dict(os.environ, PRODUCTS_LIVE="true")
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            item = release(REPO, TAG)
            with patch("products.fetch_source", side_effect={"rates": prices({"data": [MODEL]}), REPO: item}.get):
                cache = refresh(path, NOW)
            notes = release_notes(cache)
            notes[0]["title_zh"] = "新增 OAuth 身份验证支持。"
            result = build_products(path, NOW, cache, notes)
            self.assertEqual(result["items"][0]["summary"], notes[0]["title_zh"])
            with patch("products.fetch_source", return_value=None):
                old = refresh(path, NOW+timedelta(days=1))
                self.assertEqual(release_notes(old), [])
                self.assertIn("rates", old["unavailable"])
                self.assertEqual(old["prices"], result["prices"])
                self.assertEqual(old["pricedAt"], result["pricedAt"])
                self.assertFalse(refresh(path, NOW+timedelta(days=30))["releases"])
            story = dict(item, title="MCP Python 发布 v2", translated=True)
            write_json(path / "2026-12-20.json", {"stories": [story, story]})
            rows = build_products(path, NOW, old, [])["items"]
            self.assertEqual([s["title"] for s in rows], [story["title"]])


if __name__ == "__main__":
    unittest.main()
