# Pulse · 脉动情报

中文科技与市场早晚报，关注 AI、芯片与美股、宏观经济与极少数重大加密事件。

[**在线阅读**](https://haloerkay.github.io/personal_analysis/)　·　[本地预览](#本地预览)　·　[构建与发布](#构建与发布)　·　[使用手册](docs/pulse.md)　·　[反馈问题](https://github.com/haloerkay/personal_analysis/issues)　·　[MITNC-1.0](LICENSE)

[![脉动情报首页，头条摘要与 AI 简析并排显示，下方为今日要闻和焦点话题](docs/images/pulse-brief.png)](https://haloerkay.github.io/personal_analysis/)

## 栏目

| 栏目 | 内容 |
| --- | --- |
| [简报](https://haloerkay.github.io/personal_analysis/) | 每期最多 8 篇精选，附摘要、AI 简析和原文链接。往期早晚报保留发布时的内容。 |
| [动态](https://haloerkay.github.io/personal_analysis/#feed) | 按时间排列的新闻流，包含未入选简报的报道。可按日期、信源和已读状态筛选，合并同题报道。 |
| [热点](https://haloerkay.github.io/personal_analysis/#hot) | 小红书、抖音和 B 站热搜，抖音飙升话题、热门挑战和爆款视频，[X 全球与美国趋势](https://haloerkay.github.io/personal_analysis/#hot/x)附中文译名和分榜 AI 总结。可按关注领域查看相关报道。 |
| [AI 工具与产品](https://haloerkay.github.io/personal_analysis/#tools) | 近 30 天的模型发布、编程工具、Agent 和 MCP 更新，以及按输入价或输出价排序的 API 报价。 |
| [发现](https://haloerkay.github.io/personal_analysis/#github) | GitHub 榜单、开发者讨论和研究论文。 |
| [市场](https://haloerkay.github.io/personal_analysis/#market) | 中美主要股指、BTC/ETH/SOL、全球宏观指标与恐慌贪婪指数。点击标的查看走势与相关报道。 |
| [日历](https://haloerkay.github.io/personal_analysis/#future) | 未来七天的财经日程，按北京时间排列。经济指标列出前值、预期、公布值和修正值。 |

在「动态」按 `/` 搜索当前日期范围内的报道。跨月查找时，选择 **筛选 → 搜索全部归档**。

收藏、已读记录、关注标的和主题偏好保存在当前浏览器。

## 本地预览

需要 Git 和 Python 3.11+。预览使用线上数据，无需 API 密钥或第三方 Python 包。

```bash
git clone https://github.com/haloerkay/personal_analysis.git
cd personal_analysis
python3 scripts/preview_private.py
```

打开 [127.0.0.1:8765](http://127.0.0.1:8765/)。修改 [web/](web/) 后刷新页面即可。要获取最新简报，重启预览服务。

## 数据来源与归档

[采集脚本](scripts/build_public.py)根据[信源清单](config/sources.json)抓取官方博客、监管公告、社区讨论和媒体报道，按链接去重，再关联同一事件的不同报道。

[简报脚本](scripts/brief.py)按主题、来源和时效选稿。生成中文摘要后，脚本会比对原文片段，检查数字、单位和涨跌方向。早晚报只收录通过校验的稿件。

[金十数据](scripts/jin10_source.py)通过 MCP 接入。快讯和资讯在简报选稿后并入新闻流，经济指标进入日历。[AI 工具与产品](scripts/products.py)从 GitHub Releases 读取稳定版，从 OpenRouter 获取模型报价，单位为美元／百万 Token。

新闻按日期和 ID 归档，修订时保留旧版。跨月搜索时，网站按月加载报道的标题、摘要、标签、信源和相关标的。

## 构建与发布

### 本地构建

在当前终端设置 `GEMINI_API_KEY` 后运行以下命令。`PRODUCTS_LIVE=true` 会同时更新工具版本和 API 报价。

```bash
PRODUCTS_LIVE=true python3 scripts/build_public.py &&
  python3 scripts/test_public.py &&
  python3 -m http.server 8000 --bind 127.0.0.1 --directory reports/live/pages
```

校验通过后访问 [127.0.0.1:8000](http://127.0.0.1:8000/)。静态文件在 `reports/live/pages/`，新闻归档在 `reports/live/archive/`。

### 外部服务

本地使用环境变量。在 GitHub Actions 中，密钥和 Webhook 存入 Secrets，模型名称和调用上限填入 Variables。

| 密钥 | 用途 |
| --- | --- |
| `GEMINI_API_KEY` | 翻译标题，生成摘要与简析。主备模型分别由 `GEMINI_MODEL` 和 `GEMINI_FALLBACK_MODEL` 指定。 |
| `DEEPSEEK_API_KEY` | 可选。Gemini 主备模型均返回 HTTP 429 时启用。[备用模型与用量上限](docs/pulse.md#公开内容的备用模型) |
| `JIN10_TOKEN` | 可选。采集金十快讯、资讯和财经日历。[本机查询与 MCP 配置](docs/pulse.md#金十数据本机模式) |
| `FEISHU_WEBHOOK` | 可选。向飞书群推送早晚报。启用签名校验时另配 `FEISHU_SECRET`。[飞书配置](docs/pulse.md#飞书群卡片推送) |

### 发布到 GitHub Pages

[发布工作流](.github/workflows/public-brief.yml)从 `main` 构建网站。[`pulse-data`](https://github.com/haloerkay/personal_analysis/tree/pulse-data) 分支保存新闻归档、早晚报、行情、模型用量和推送回执。

1. 在远端创建独立的 `pulse-data` 分支，用一次空提交初始化。已有该分支可跳过。
2. 将[网页](web/pulse.js)、[本地预览](scripts/preview_private.py)和[飞书卡片](scripts/feishu_digest.py)中的仓库与站点地址换成自己的地址。
3. 在 **Settings → Pages** 选择 **GitHub Actions**，在 **Settings → Secrets and variables → Actions** 填入上表所需密钥。
4. 打开 **Actions → Pulse public brief → Run workflow**，选择 `main` 运行。默认只更新网页和新闻归档，不新增早晚报期次，也不推送飞书。

| 北京时间 | 定时任务 |
| --- | --- |
| 每天 07:23、19:53 | 分别启动早报和晚报。发布成功后保存当期简报，按配置推送飞书。 |
| 每小时第 31 分钟 | 若线上简报已生成至少 55 分钟，更新网页。 |
| 每小时第 07、37 分钟 | [刷新行情](.github/workflows/market-hourly.yml)，检查简报是否漏发、网页是否需要更新。 |

[发布记录](https://github.com/haloerkay/personal_analysis/actions/workflows/public-brief.yml) · [定时更新与补跑](docs/cron-setup.md) · [归档恢复](docs/pulse.md#归档恢复和质量监控)

## 开发与验证

[![仓库校验与离线测试](https://github.com/haloerkay/personal_analysis/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/haloerkay/personal_analysis/actions/workflows/validate.yml)

离线测试需要 Python、Git 和 Node.js。在仓库根目录运行以下命令。

```bash
python3 scripts/validate_repo.py
python3 scripts/test_acceptance.py
python3 scripts/test_slots.py
python3 scripts/test_pulse.py
python3 scripts/test_products.py
python3 scripts/test_social.py
node --check web/pulse.js
node scripts/test_archive.mjs
```

完整测试清单见 [validate.yml](.github/workflows/validate.yml)。

- 添加信源时，在 [config/sources.json](config/sources.json) 中设置[收录模式](docs/pulse.md#信源覆盖与证据要求)，用 [check_sources.py](scripts/check_sources.py) 检查连通性。
- 行情标的见[关注清单](config/watchlist.json)和[行情脚本](scripts/market_snapshot.py)。工具栏目跟踪的仓库列在 [products.py](scripts/products.py) 的 `REPOS` 中。
- [提示词](prompts/)和[复盘模板](knowledge/)可单独使用。

## 许可

项目代码和原创文档采用 [MITNC-1.0（MIT + No Claude）](LICENSE)，允许商用。授权范围不包括 Anthropic 及第 2 条列明的其他主体。[热点榜单](docs/pulse.md#平台热点)来自 okdata，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 筛选、归类、对比、翻译和总结。第三方新闻和行情数据沿用各自的授权条款。

© 2026 [haloerkay](https://github.com/haloerkay)
