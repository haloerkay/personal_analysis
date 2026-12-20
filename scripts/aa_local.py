"""Private export for the browser's model comparison tab. Never run in public CI."""
import getpass
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


if __name__ == "__main__":
    if os.getenv("CI"):
        raise SystemExit("仅限本机运行。")
    token = os.getenv("AA_API_KEY") or getpass.getpass("输入 Artificial Analysis API 密钥（不回显） ")
    if not token.strip():
        raise SystemExit("缺少密钥。")
    request = Request("https://artificialanalysis.ai/api/v2/language/models",
                      headers={"x-api-key":token.strip(),"Accept":"application/json"})
    try:
        with build_opener(DirectOnly()).open(request,timeout=40) as stream:
            data=json.load(stream)
        if not isinstance(data.get("data"),list) or not data["data"]:
            raise ValueError()
    except Exception:
        raise SystemExit("无法获取模型数据，请检查授权、配额或网络。") from None
    dest = Path(__file__).resolve().parents[1]/"local"/"aa-models.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({"data":data["data"],"intelligence_index_version":data.get("intelligence_index_version"),
                               "exported":datetime.now(timezone.utc).isoformat()}),encoding="utf8")
    print("在模型评测页选择本地文件",dest)
