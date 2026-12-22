"""Offline regression checks for public trend datasets."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from social_hot import CREDIT, CST, PLATFORMS, build, category, collect, daily, focus, page_board, parse, related

NOW = datetime(2026, 12, 22, 13, tzinfo=CST)


def csv_sample(day, titles):
    return ("rank,name,read_at_utc,url\n"+"".join(
        f"{i},{title},2026-12-{day}T02:00:00Z,https://example.com/untrusted\n"
        for i, title in enumerate(titles, 1))).encode()


def fetch(path):
    if path == "latest.json":
        return json.dumps({"boards": [{"id": "douyin-index-rising", "fetched_at": "2026-12-22T02:10:00Z",
                                      "items": [{"rank": 3, "zh": "DeepSeek将首次向普通用户收费"}]}]}).encode()
    if path.endswith("22.csv"):
        if path.startswith("douyin"):
            raise TimeoutError
        return csv_sample(22, ["话题甲", "话题乙", "话题丙", "DeepSeek将向普通用户收费", "话题丁"])
    return csv_sample(21, ["话题乙", "话题甲", "话题丙", "话题戊", "话题丁"])


class SocialTests(unittest.TestCase):
    def setUp(self):
        network = patch("social_hot.fetch_raw_bytes", side_effect=TimeoutError)
        network.start()
        self.addCleanup(network.stop)

    def test_video_links_and_plays(self):
        name = "douyin-videos-low-fan"
        graph = [{"@type": "Dataset", "license": CREDIT["license"],
                  "url": CREDIT["source"]+"douyin/videos-low-fan/"},
                 {"@type": "ItemList", "itemListElement": [
                     {"position": 1, "name": "AI 编程", "url": "https://www.douyin.com/video/7721252120120545786"},
                     {"position": 2, "name": "热门视频", "url": "https://example.org/video/7721252120120545787"}]}]
        html = '读取于 2026-12-22 10:00（北京时间）<script type="application/ld+json">'
        raw = (html+json.dumps({"@graph": graph})+'</script>').encode()
        latest = {"boards": [{"id": name, "fetched_at": "2026-12-22T02:00:59Z", "heat": {"zh": "播放"},
                              "items": [{"rank": 1, "zh": "AI 编程", "heat": 122333},
                                        {"rank": 2, "zh": "不同视频", "heat": 99}]}]}
        with patch("social_hot.fetch_raw_bytes", return_value=raw), patch("social_hot.request", return_value=json.dumps(latest)):
            items = collect(NOW)[name]["items"]
        self.assertEqual(items[0]["video"], "7721252120120545786")
        self.assertEqual(items[0]["plays"], 122333)
        self.assertEqual(items[1], {"title": "热门视频", "rank": 2})
        with patch("social_hot.fetch_raw_bytes", return_value=raw.replace(b"licenses/by", b"unknown")):
            with self.assertRaises(ValueError):
                page_board(name, NOW)

    def test_x_chinese_cache_by_region_and_rank(self):
        def boards():
            return {name: parse([{"rank": 1, "name": title}], NOW.isoformat(), NOW, name)
                    for name, title in [("x", "#Bitcoin"), ("x-us", "Broncos"), ("douyin", "本地热词")]}

        router = Mock()
        router.generate.return_value = {
            "x": {"titles": {"1": "比特币"}, "summary": "加密市场的比特币位居全球榜首。"},
            "x-us": {"titles": {"1": "野马队"}, "summary": "橄榄球话题野马队排在美国榜首。"},
        }
        with tempfile.TemporaryDirectory() as root:
            with patch("social_hot.collect", side_effect=lambda now: boards()):
                first = build(Path(root), NOW, [], router)
                second = build(Path(root), NOW+timedelta(hours=1), [], router)
            router.generate.assert_called_once()
            self.assertNotIn("本地热词", router.generate.call_args.args[0])
            self.assertEqual(first["boards"], second["boards"])
            self.assertEqual(second["focus"][0]["title_zh"], "比特币")
            self.assertEqual(second["boards"]["x"]["items"][0]["title"], "#Bitcoin")
            self.assertIn("野马队", second["boards"]["x-us"]["summary"])
            changed = boards()
            changed["x-us"]["items"][0]["title"] = "Cowboys"
            router.generate.side_effect = TimeoutError
            with patch("social_hot.collect", return_value=changed):
                new = build(Path(root), NOW+timedelta(hours=2), [], router)["boards"]
            self.assertNotIn("#Bitcoin", router.generate.call_args.args[0])
            self.assertNotIn("summary", new["x-us"])
            self.assertNotIn("title_zh", new["x-us"]["items"][0])
            self.assertEqual(first["boards"]["x"], new["x"])

    def test_x_bad_output_and_delayed_summary(self):
        board = parse([{"rank": 1, "name": "ジャンフェス"}, {"rank": 3, "name": "BTC"}],
                      (NOW-timedelta(days=2)).isoformat(), NOW, "x")
        router = Mock()
        router.generate.return_value = {
            "x": {"titles": {"1": "跳跃嘉年华", "2": "不匹配", "3": "比特币<script>"},
                  "summary": "今天的热点讨论以日本动漫为主。"}}
        with tempfile.TemporaryDirectory() as root, patch("social_hot.collect", return_value={"x": board}):
            data = build(Path(root), NOW, [], router)
            self.assertTrue(board["delayed"])
            self.assertEqual(data["focus"], [])
            self.assertNotIn("summary", board)
            self.assertEqual(board["items"][0]["title_zh"], "跳跃嘉年华")
            self.assertNotIn("title_zh", board["items"][1])
            router.generate.return_value = {"x": {"summary": "榜上出现了日本动漫活动和比特币两个话题。"}}
            self.assertIn("summary", build(Path(root), NOW, [], router)["boards"]["x"])

    def test_x_freshness_and_platform_count(self):
        board = parse([{"rank": 1, "name": "#Bitcoin"}, {"rank": 2, "name": "ジャンフェス"}],
                      NOW.isoformat(), NOW, "x")
        self.assertEqual(board["items"][1]["title"], "ジャンフェス")
        with tempfile.TemporaryDirectory() as root:
            with patch("social_hot.collect", return_value={"x": board, "x-us": board}):
                data = build(Path(root), NOW, [])
            self.assertEqual(len(data["focus"][0]["hits"]), 1)
            with patch("social_hot.collect", side_effect=lambda now: {}):
                delayed = build(Path(root), NOW+timedelta(hours=9), [])
                self.assertTrue(delayed["boards"]["x-us"]["delayed"])
                self.assertEqual(delayed["focus"], [])
                self.assertEqual(build(Path(root), NOW+timedelta(days=7), [])["boards"], {})

    @patch("social_hot.request", side_effect=fetch)
    def test_three_platforms(self, _):
        data = collect(NOW)
        self.assertTrue(set(PLATFORMS).issubset(data))
        self.assertEqual(data["douyin"]["at"][:10], "2026-12-21")
        self.assertNotIn("previous", data["douyin"]["items"][0])
        items = data["bilibili"]["items"]
        self.assertEqual([i["previous"] for i in items], [2,1,3,None,5])
        self.assertNotIn("untrusted", str(data))
        result = focus(data, [{"title":"DeepSeek将向普通用户收费", "id":"story"}])
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["hits"]), 3)
        self.assertEqual(result[0]["news"], ["story"])

    def test_filters(self):
        self.assertEqual(category("GitHub Copilot"), "AI 工具")
        self.assertEqual(category("比特币交易"), "加密市场")
        self.assertFalse(category("Thailand 音乐节"))
        self.assertFalse(related("OpenAI 发布 GPT-6.3", "OpenAI 发布 GPT-5.3"))
        self.assertFalse(related("Kimi发布新模型", "Kimi用户大会"))
        with self.assertRaises(ValueError):
            daily(csv_sample(22, ["话题甲"]), "2026-12-22", NOW)

    def test_json_fallback(self):
        def only_json(path):
            if path != "latest.json":
                raise TimeoutError
            return json.dumps({"boards": [{"id": "xiaohongshu", "fetched_at": "2026-12-22T00:12:00Z",
                                          "items": [{"rank": 1, "zh": "芯片技术"}]}]})
        with patch("social_hot.request", side_effect=only_json):
            board = collect(NOW)["xiaohongshu"]
            self.assertEqual(board["items"], [{"rank": 1, "title": "芯片技术"}])

    def test_expiry(self):
        with tempfile.TemporaryDirectory() as root:
            with patch("social_hot.request", side_effect=fetch):
                build(Path(root), NOW, [])
            with patch("social_hot.request", side_effect=TimeoutError):
                data = build(Path(root), NOW+timedelta(hours=3), [])
                self.assertEqual(set(data["boards"]), {*PLATFORMS, "douyin-index-rising"})
                self.assertEqual(build(Path(root), NOW+timedelta(days=2), [])["boards"], {})


if __name__ == "__main__":
    unittest.main()
