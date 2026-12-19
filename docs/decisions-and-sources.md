# 决策记录、官方来源与验证状态

最后更新：`2026-12-19`（北京时间）。

## 一、关键已核实事实与官方依据

| 主题 | 核实结论 | 官方来源 |
| :--- | :--- | :--- |
| **Anthropic 上市** | A 类普通股已于 2026-11-19 在纳斯达克开始交易，股票代码 **`ANT`**，SEC CIK **`0002130357`** | [Anthropic IPO 公告](https://www.anthropic.com/news/ipo-close) / [SEC EDGAR](https://www.sec.gov/edgar/search/) |
| **SOXL 基准** | 追踪 **NYSE Semiconductor Index 单日 300%** 目标（非长期 3 倍、非单股×3） | [Direxion SOXL 官方说明](https://www.direxion.com/product/daily-semiconductor-bull-bear-3x-etfs) |
| **ChatGPT 定时任务** | Plus 上限 **5** 个活跃定时任务；ChatGPT Plus 与 OpenAI API 独立计费 | [ChatGPT Scheduled Tasks](https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt) / [ChatGPT Plus](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus) |
| **Gemini 定时能力（区分两种）** | 聊天内定时操作上限 **10**；独立 **Tasks** 日程 Pro/Ultra **50**、其他 **10**；学生促销是否附带 API 赠金不纳入预算 | [Scheduled actions (10)](https://support.google.com/gemini/answer/16316416?hl=en) / [Gemini Tasks (10/50)](https://support.google.com/gemini/answer/17094710?hl=en-6) |
| **GitHub Actions** | **公开仓库**标准托管 Runner 免费（不写“无限量”）；**私有仓库** GitHub Free 共享每月 **2,000 分钟**；临时 Runner 不持久化本地去重库 | [GitHub Actions 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions) / [Runner 文档](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job) |
| **Cloudflare Workers + D1** | Workers 免费层 10 万次请求/天、CPU `10ms`、Cron 最小 1 分钟；D1 单库 `500MB`、账户总 `5GB`、读 500 万行/天、写 10 万行/天 | [Workers Limits](https://developers.cloudflare.com/workers/platform/limits/) / [D1 Pricing](https://developers.cloudflare.com/d1/platform/pricing/) |
| **OKX 公开带单接口** | 存在公开只读接口，但部分数据存在延迟、策略保护可能隐藏字段、历史有限；社区 ID ≠ `uniqueCode`；空数据/延迟/缺页均不能证明平仓 | [OKX API v5 文档](https://www.okx.com/docs-v5/en/) / [策略保护说明](https://www.okx.com/zh-hans-ae/help/whats-strategy-protection-and-hidden-personal-trades-features) / [跟单管理](https://www.okx.com/zh-hans/help/copy-traders-how-to-manage-copied-trades) |

## 二、两轮方案对齐与取舍记录

| 议题 | 最终定稿 |
| :--- | :--- |
| 起步顺序 | 优先 Phase 1 原生订阅试运行 7 天 + 本仓库今日验证，不同步部署 Cloudflare Workers |
| 配置格式 | 改为 `config/*.json`（零依赖 Python 标准库无 YAML 解析器） |
| 公开仓库安全 | 因仓库为 **PUBLIC**，完全剔除个人跟单关系、本机路径、私人偏好及历史产物；新增 `validate_repo.py` 自动扫描 |
| OKX 预期 | 放弃“1–2 分钟必达告警”表述；未核实身份就跳过，Phase 2 轮询周期设为 **5 分钟** + 空值保护 |
| 跨天去重 | 明确无共享历史时不承诺跨天去重；GitHub 临时 Runner 不持久化本地去重库 |
| 通知与验收 | 强制加入“10 分钟锁屏通知测试”、离线四步验收（首采 / 重复 0 新增 / 修订置顶更正 / 全源失败非零退出）及真实 RSS 抽查 |
| 早报增补 | 按需增加 1 条「值得亲测的 AI 更新及验证步骤」 |

## 三、三态验证清单

- **已实测**：见 README「已实测」及 `config/sources.json`（含被排除的 4 个 401/403/404 链接）。
- [云端 RSS 手动采集](https://github.com/haloerkay/personal_analysis/actions/workflows/rss-digest.yml) 已验证报告上传与下载。工作流成功只代表至少一个来源可用，请查看报告中的信源覆盖。HTTP 采集支持 gzip，传输及解压后的单源上限均为 16 MiB。
- **待验证 / 未实测**：**手机锁屏通知**、**ChatGPT/Gemini 定时任务实际触发**、AI Studio Billing 实际额度、行情 App 盘前盘后范围、本地私有核实的交易员身份（如有）。
- **尚未部署**：`workers/` 骨架、飞书/Telegram/Bark 自动推送、自动调用 Gemini API、Obsidian Private 仓库同步。
