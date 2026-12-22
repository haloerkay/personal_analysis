"""Loopback-only preview. Never included in the GitHub Pages artifact."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from datetime import datetime
from threading import Lock
from common import CST
from urllib.request import urlopen
import ssl

from jin10 import Jin10, ToolError

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PUBLIC = "https://haloerkay.github.io/personal_analysis/feed.json"
PRODUCTS_URL = "https://haloerkay.github.io/personal_analysis/products.json"


def _fetch_public_text(url: str, fallback: Path) -> str:
    context = ssl.create_default_context()
    if not ssl.get_default_verify_paths().cafile and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    try:
        with urlopen(url, timeout=10, context=context) as reply:
            return reply.read().decode("utf8")
    except (OSError, ValueError):
        return fallback.read_text(encoding="utf8")


def load_feed():
    return json.loads(_fetch_public_text(PUBLIC, ROOT / "reports/live/pages/feed.json"))


TOOLS = {
    "list_calendar": (), "list_news": ("cursor",), "list_flash": ("cursor",),
    "search_flash": ("keyword",), "search_news": ("keyword","cursor"),
    "get_news": ("id",), "get_quote": ("code",), "get_kline": ("code",),
}
lock = Lock()
counts = {}


def private_call(name, query):
    params = parse_qs(query, strict_parsing=True, max_num_fields=2)
    if any(k not in TOOLS[name] or len(v)!=1 or len(v[0])>2048 for k,v in params.items()):
        raise ValueError("Invalid request")
    args = {key:values[0] for key,values in params.items()}
    if name == "get_kline":
        args["count"] = 30
    with lock:
        key = (datetime.now(CST).date(), name)
        if counts.get(key,0) >= 1500:
            raise ToolError("今日该工具调用次数已达上限，请明日再试")
        client = Jin10()
        counts[key] = counts.get(key,0) + 1
        try:
            return client.call(name,**args), counts[key]
        except ToolError as exc:
            if "上限" in str(exc):
                counts[key] = 1500
            raise


class Preview(BaseHTTPRequestHandler):
    def reply(self, mime, data, status=200):
        body = data.encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; script-src 'self'; object-src 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            html = (WEB / "index.html").read_text().replace(
                "</head>", '<script defer src="private.js"></script></head>')
            return self.reply("text/html", html)
        if path in ("/pulse.js", "/pulse.css"):
            return self.reply("text/css" if path.endswith(".css") else "text/javascript", (WEB / path[1:]).read_text())
        if path == "/private.js":
            return self.reply("text/javascript", Path(__file__).with_name("private.js").read_text())
        if path == "/feed.js":
            return self.reply("text/javascript", "window.PULSE=" + self.server.feed + ";")
        if path == "/feed.json":
            return self.reply("application/json", self.server.feed)
        if path == "/products.json":
            if self.server.products is None:
                try:
                    self.server.products = _fetch_public_text(PRODUCTS_URL, ROOT / "reports/live/pages/products.json")
                except OSError:
                    return self.send_error(404)
            return self.reply("application/json", self.server.products)
        if path[1:] in TOOLS:
            if self.headers.get("X-Pulse") != "private" or self.headers.get("Sec-Fetch-Site") != "same-origin":
                return self.send_error(403)
            try:
                data, calls = private_call(path[1:], urlsplit(self.path).query)
            except ToolError as exc:
                return self.reply("application/json", json.dumps({"error": str(exc)}), 422)
            except (OSError, ValueError, KeyError, RuntimeError):
                return self.reply("application/json", '{"error":"金十连接失败，请检查配置或稍后再试"}', 503)
            return self.reply("application/json", json.dumps({"data": data, "calls": calls}))
        self.send_error(404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Preview) as server:
        server.feed = json.dumps(load_feed())
        server.products = None
        print(f"Pulse private preview http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
