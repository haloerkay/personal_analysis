"""Generate a clean, portable docs/setup.html from prompts/*.md (zero local paths or private data)."""

from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"
OUT_PATH = ROOT / "docs" / "setup.html"


def extract_prompt_block(md_text: str) -> tuple[str, str]:
    title_match = re.search(r"^#\s+(.+)$", md_text, flags=re.MULTILINE)
    title = title_match.group(1).strip() if title_match else "Prompt"
    block_match = re.search(r"```text\s*\n(.*?)\n```", md_text, flags=re.DOTALL)
    body = block_match.group(1).strip() if block_match else md_text.strip()
    return title, body


def main() -> int:
    cards: list[str] = []
    for idx, md_file in enumerate(sorted(PROMPTS_DIR.glob("*.md")), start=1):
        title, body = extract_prompt_block(md_file.read_text(encoding="utf-8"))
        esc_title = html.escape(title)
        esc_file = html.escape(md_file.name)
        esc_body = html.escape(body)
        cards.append(
            f"""
    <section class="card">
      <div class="card-head">
        <div>
          <h2>{esc_title}</h2>
          <p class="meta">来源文件：<code>prompts/{esc_file}</code></p>
        </div>
        <button class="copy-btn" data-target="p-{idx}">一键复制</button>
      </div>
      <pre id="p-{idx}">{esc_body}</pre>
    </section>"""
        )

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>个人 AI 情报系统 · 提示词配置手册</title>
  <style>
    :root {{ --bg:#0f172a; --card:#111827; --border:#334155; --text:#e5e7eb; --muted:#94a3b8; --accent:#38bdf8; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; padding:24px; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--text); line-height:1.6; }}
    .wrap {{ max-width:980px; margin:0 auto; }}
    header {{ margin-bottom:24px; padding-bottom:16px; border-bottom:1px solid var(--border); }}
    h1 {{ margin:0 0 8px; font-size:24px; }}
    .note {{ background:#1e293b; border:1px solid var(--border); border-radius:10px; padding:12px 16px; color:#cbd5e1; font-size:14px; }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; margin-bottom:18px; }}
    .card-head {{ display:flex; gap:12px; align-items:center; justify-content:space-between; margin-bottom:12px; }}
    h2 {{ margin:0; font-size:18px; }}
    .meta {{ margin:4px 0 0; font-size:12px; color:var(--muted); }}
    .copy-btn {{ background:var(--accent); color:#082f49; border:none; border-radius:8px; padding:8px 14px; font-weight:600; cursor:pointer; white-space:nowrap; }}
    .copy-btn:hover {{ opacity:0.9; }}
    pre {{ margin:0; padding:14px; background:#020617; border:1px solid var(--border); border-radius:8px; white-space:pre-wrap; word-break:break-word; font-size:13px; color:#e2e8f0; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>个人 AI 科技与财经情报系统 · 提示词配置手册</h1>
      <div class="note">
        <strong>隐私与使用提示：</strong>本页面仅含通用公开研究提示词，不含任何个人账户、实盘持仓、API Key 或本机路径。
        第一阶段仅需 <strong>ChatGPT 早晚报（2 个定时任务） + Gemini 周复盘（1 个定时任务）</strong>，
        并务必临时设置一个 10 分钟后的测试通知确认手机锁屏可收到提醒。
      </div>
    </header>
    {''.join(cards)}
  </div>
  <script>
    document.querySelectorAll('.copy-btn').forEach(btn => {{
      btn.addEventListener('click', async () => {{
        const target = document.getElementById(btn.dataset.target);
        try {{
          await navigator.clipboard.writeText(target.innerText);
          const old = btn.innerText;
          btn.innerText = '已复制';
          setTimeout(() => btn.innerText = old, 1600);
        }} catch (err) {{
          btn.innerText = '请手动选中复制';
        }}
      }});
    }});
  </script>
</body>
</html>
"""
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(page, encoding="utf-8")
    print(f"Generated {OUT_PATH.relative_to(ROOT)} ({len(cards)} prompt cards).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
