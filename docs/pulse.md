# 脉动情报 · 公开版说明

[打开全中文网页](https://haloerkay.github.io/personal_analysis/) · [运行或检查工作流](https://github.com/haloerkay/personal_analysis/actions/workflows/public-brief.yml) · [配置 GitHub 密钥](https://github.com/haloerkay/personal_analysis/settings/secrets/actions/new)

北京时间 `07:30` 与 `20:00` 计划自动触发 GitHub Actions（调度可能略有延迟）。页面按采集时间展示近七日公开科技与市场报道，自动过滤促销信息并对同源/同标题去重。

## 全中文展示与 AI 深度分析

- **静态页面全中文**：界面、分类、信源名称、弹窗与飞书卡片均为简体中文；外文条目在弹窗底部折叠保留「原始外文标题」，方便溯源核对。
- **高质量弹窗分析**：点击任意新闻标题或「查看 AI 深度分析」，可查看：
  - **核心总结**（忠实来源事实与数字）
  - **核心看点** / **直接影响与潜在传导** / **反方视角与风险局限** / **后续可验证观察指标**
  - **核验说明与证据范围**（严格区分 `已核验正文`、`仅基于摘要` 与 `聚合线索`）
- **后续自动分析配置（全量中英文必分析 + 缓存持久化）**：
  - 当前仓库已内置 `data/ai-analysis-cache.json`（初始基线缓存）；GitHub Actions 通过 **`actions/cache`** 持久化 `.cache/ai-analysis-cache.json`（每篇只分析一次，不重复消耗额度，45 天滚动清理）。
  - **不再跳过中文，也不设单轮 12 篇上限**：只要命中未缓存条目（不论中英文），按焦点优先、最新优先顺序逐篇分析；默认间隔 `6.5` 秒礼貌限速。遇到 **HTTP 429**（瞬时限流重试 1 次，日配额耗尽则立即暂停并保存已完成结果，留到下轮自动续跑）。
  - 环境变量/GitHub 配置：
    - Secret `GEMINI_API_KEY`：从 [Google AI Studio](https://aistudio.google.com/) 纯净免费项目（**不绑卡**）获取；*注意：免费层请求可能被用于产品改进，严禁传入任何私人数据。*
    - Variable `GEMINI_MODEL`：默认 **`gemini-helium`**。
    - Variable `GEMINI_FALLBACK_MODEL`：默认 **`gemini-3.8-flash`**（仅在主模型遇 `502/503/504` 或 `75s` 超时重试仍失败时临时兜底，并在弹窗中如实标注兜底模型名）。
    - Variable `GEMINI_THINKING_LEVEL`：支持 `minimal` / `low` / **`medium`（默认）** / `high` / `xhigh`。
    - 可选 Variable `GEMINI_REQUEST_INTERVAL_SEC`（默认 `6.5`）、`GEMINI_MAX_LIVE_CALLS`（默认 `0`，即不限制）。
    - 或改用任意 OpenAI 兼容接口：Secret `OPENAI_API_KEY`（可选 Variables：`OPENAI_BASE_URL`、`OPENAI_MODEL`）。
  - 未配置密钥、缓存未命中或本轮触发 `429` 暂停时，程序**绝不编造假分析**，仅诚实标注“暂未生成 AI 深度分析”。

## 飞书群卡片推送

1. 创建自定义机器人，安全设置建议启用「自定义关键词：`科技简报`」和/或「签名校验」。
2. 在 GitHub Repository Secrets 新建 `FEISHU_WEBHOOK`（完整 Webhook 地址）；启用签名时另建 `FEISHU_SECRET`。**严禁将 Webhook 写入代码、公开文档或 Issue。**
3. 推送采用**全中文飞书交互卡片**（`msg_type: interactive`），包含：
   - 标题（含 `科技简报` 关键词）
   - 每条精选的中文标题、可信度与证据等级、核心总结、AI 深度分析（影响/风险/后续观察）、直接可点击的原文地址及完整 URL
   - 底部一键打开完整中文网页版按钮
4. 在工作流页手动点击 `Run workflow` 并勾选 `send_feishu` 即可测试发送；移除 `FEISHU_WEBHOOK` 即可停发。

## 本地预览与校验

```sh
python scripts/build_public.py
python scripts/test_public.py
python scripts/feishu_digest.py
```
