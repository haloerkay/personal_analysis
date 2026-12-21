"""Private Jin10 Streamable HTTP client. Never imported by the Pages builder."""
import argparse
import json
import os
import ssl
from pathlib import Path
import urllib.request
from urllib.error import HTTPError, URLError

URL = "https://mcp.jin10.com/mcp"
VERSION = "2025-11-25"
CONFIG = Path.home() / ".config/pulse/jin10.json"


class ProtocolError(RuntimeError):
    pass


class ToolError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ProtocolError("Unexpected MCP redirect")


def authorization():
    token = os.getenv("JIN10_TOKEN", "").strip()
    if token:
        return "Bearer " + token
    if not CONFIG.is_file() or CONFIG.stat().st_mode & 0o077:
        raise ProtocolError("Missing private Jin10 config or unsafe permissions (require 0600)")
    server = json.loads(CONFIG.read_text())["mcpServers"]["jin10"]
    header = server["headers"]["Authorization"]
    if server["serverUrl"] != URL or not header.startswith("Bearer "):
        raise ProtocolError("Invalid private configuration")
    return header


def messages(response):
    if response.headers.get_content_type() != "text/event-stream":
        yield json.loads(response.read(8_000_000))
        return
    lines = []
    for raw in response:
        line = raw.decode().rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].lstrip())
        if not line and lines:
            yield json.loads("\n".join(lines))
            lines.clear()
    if lines:
        yield json.loads("\n".join(lines))


class Jin10:
    def __init__(self):
        self.headers = {"Authorization": authorization(), "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream"}
        context = ssl.create_default_context()
        if not ssl.get_default_verify_paths().cafile and Path("/etc/ssl/cert.pem").is_file():
            context.load_verify_locations("/etc/ssl/cert.pem")
        self.transport = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=context))
        self.seq = 0
        info = self.rpc("initialize", {"protocolVersion": VERSION, "capabilities": {},
                                       "clientInfo": {"name": "pulse-private", "version": "1.0"}})
        if info.get("protocolVersion") != VERSION:
            raise ProtocolError("Unexpected MCP protocol version")
        self.headers["MCP-Protocol-Version"] = VERSION
        self.rpc("notifications/initialized", {}, notify=True)
        self.tools = {item["name"]: item["inputSchema"] for item in self.catalog("tools")}
        self.resources = {item["uri"] for item in self.catalog("resources")}

    def rpc(self, method, params, notify=False):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            self.seq += 1
            body["id"] = self.seq
        request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=self.headers)
        with self.transport.open(request, timeout=20) as response:
            if method == "initialize" and response.headers.get("Mcp-Session-Id"):
                self.headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
            if notify:
                return
            for message in messages(response):
                if message.get("id") != self.seq:
                    continue
                if "error" in message:
                    raise ProtocolError(f"{method} RPC error {message['error'].get('code')}")
                return message["result"]
        raise ProtocolError("Missing RPC reply")

    def catalog(self, name):
        params = {}
        while True:
            result = self.rpc(name + "/list", params)
            yield from result[name]
            if not result.get("nextCursor"):
                break
            params = {"cursor": result["nextCursor"]}

    def codes(self):
        if "quote://codes" not in self.resources:
            raise ProtocolError("Missing quote://codes")
        return self.rpc("resources/read", {"uri": "quote://codes"})["contents"]

    def call(self, name, **args):
        schema = self.tools.get(name)
        if schema is None or set(args) - set(schema.get("properties", {})) or set(schema.get("required", [])) - set(args):
            raise ProtocolError("Unknown tool or invalid parameters")
        if name in ("get_quote", "get_kline"):
            import re
            codes = "\n".join(x.get("text", "") for x in self.codes())
            if not re.search(r"(?<!\w)" + re.escape(args["code"]) + r"(?!\w)", codes):
                raise ProtocolError("Unknown quote code")
        result = self.rpc("tools/call", {"name": name, "arguments": args})
        if result.get("isError"):
            quota = any("今日该工具调用次数已达上限" in x.get("text", "") for x in result.get("content", []))
            raise ToolError("今日该工具调用次数已达上限，请明日再试" if quota else name + " failed")
        obj = result.get("structuredContent")
        if not isinstance(obj, dict) or "data" not in obj:
            raise ProtocolError("Missing structuredContent.data")
        return obj["data"]

    def pages(self, name, args, count):
        params = dict(args)
        seen = set()
        for _ in range(count):
            data = self.call(name, **params)
            yield data
            if not isinstance(data, dict) or not data.get("has_more"):
                return
            cursor = data.get("next_cursor")
            if not cursor or cursor in seen or "cursor" not in self.tools[name].get("properties", {}):
                return
            seen.add(cursor)
            params["cursor"] = cursor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", nargs="?", default="check")
    parser.add_argument("args", nargs="?", default="{}")
    parser.add_argument("--pages", type=int, choices=range(1, 11), default=1)
    opts = parser.parse_args()
    client = Jin10()
    if opts.tool == "check":
        print(VERSION, sorted(client.tools), "quote://codes" in client.resources)
        print("calendar rows", len(client.call("list_calendar")))
    elif opts.tool == "codes":
        print(json.dumps(client.codes(), ensure_ascii=False))
    else:
        for page in client.pages(opts.tool, json.loads(opts.args), opts.pages):
            print(json.dumps(page, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        raise SystemExit(f"Jin10 HTTP {exc.code}") from None
    except (URLError, TimeoutError, ValueError, KeyError) as exc:
        raise SystemExit(f"Jin10 connection or format error: {type(exc).__name__}") from None
    except (ToolError, ProtocolError) as exc:
        raise SystemExit(str(exc)) from None
