# personal_analysis · 个人 AI 科技与财经情报系统

[Pulse 科技与市场简报](https://haloerkay.github.io/personal_analysis/) · [飞书配置与网页部署](docs/pulse.md)

[五栏导航与历史归档](docs/pulse.md#五栏导航与历史数据) · [金十数据本机模式](docs/pulse.md#金十数据本机模式) · [改进方案](docs/pulse-improvement-plan.md)

公开版通过 GitHub Actions 调度，早晚报计划于北京时间 07:23 和 19:53 启动，发布后按配置发送飞书卡片。精选提供核心事实与 AI 简析，另有未来七天重要日历、科技股行情和加密 ETF 资金流。网页使用公开订阅源，与各应用里的私人 AI 定时报告独立。行情任务同时检查漏发和漏更，详见[定时更新与补跑](docs/cron-setup.md)。

> **公开仓库隐私提示**：本仓库当前为 **PUBLIC**（公开）仓库，仅包含**通用方案、提示词模板、公开信源配置、采集与发布脚本、测试和独立的公开仓位观察器**。请勿在此仓库提交任何个人持仓、实盘成交、API Key、Webhook URL、私有偏好或本机路径；如需保存个人复盘、私有交易员参数或 Obsidian 私人笔记，请另建 **Private** 仓库或放入已被 `.gitignore` 忽略的 `local/` 目录。

---

## 一、定位与融合架构

本方案融合了两轮多模型讨论（Antigravity + GPT Astra）的共识：

- **第 1 阶段（今天跑通，0 服务器 / 0 额外费用 / 0 API）**：直接用现有 **ChatGPT Plus 原生定时任务 + Gemini 定时周报 + 交易所/券商原生提醒**，先用 7 天验证内容质量、通知可达性和个人口味。
- **第 2 阶段（后续升级，默认尚未部署）**：用 **Cloudflare Workers + D1（免费层）** 负责 5 分钟级公开源轮询与跨运行去重持久化，命中重大事件再通过 `workflow_dispatch` 触发 **GitHub Actions**（临时 Runner，不做本地去重库持久化）执行公开数据处理与推送。
- **第 3 阶段（长期积累）**：用 **Private Git 仓库 + Obsidian** 沉淀公司/币种/事件演化与预测复盘知识库。

```mermaid
flowchart TD
    subgraph L1["第一层：今天即可跑通（原生订阅与 App）"]
        A1["ChatGPT Plus 定时任务<br/>07:30 早报 / 20:00 晚报（上限 5）"]
        A2["Gemini 定时任务<br/>周日 16:00 独立周复盘"]
        A3["交易所 / 券商 App<br/>价格提醒与实际账户风控"]
    end

    subgraph L2["第二层：无服务器自动化骨架（尚未部署）"]
        B1["Cloudflare Workers<br/>5 分钟轻量公开源轮询"]
        B2[("Cloudflare D1<br/>跨运行持久化去重 / 修订 / 快照")]
        B3["GitHub Actions（manual / dispatch）<br/>只读、无密钥、公开数据处理"]
        B4["可选：Gemini API 免费层<br/>仅处理公开新闻"]
    end

    subgraph L3["第三层：长期知识库（建议用 Private 仓库）"]
        C1["Markdown 档案 / 事件追踪 / 预测复盘"]
        C2["本地 Obsidian"]
    end

    B1 <--> B2
    B1 -->|"命中重大事件（规划）"| B3
    B3 --> B4
    A1 --> N["手机通知"]
    A2 --> N
    A3 --> N
    B3 --> N
    B4 --> C1
    C1 --> C2
```

---

## 二、今天 30 分钟跑通（最小闭环）

完整图文步骤见 **[docs/today-setup.md](docs/today-setup.md)**。核心只需 5 步：

1. **打开提示词配置页**（无本机路径、一键复制）：本地双击 `docs/setup.html`，或直接打开 `prompts/` 目录。
2. **配置 3 个原生定时任务**：
   - ChatGPT Plus：`prompts/01-morning-brief.md`（每天 `07:30` 北京时间）
   - ChatGPT Plus：`prompts/02-evening-brief.md`（每天 `20:00` 北京时间）
   - Gemini：`prompts/03-weekly-review.md`（每周日 `16:00` 北京时间）
3. **测试锁屏通知**：临时设一个 **10 分钟后** 的测试任务，锁屏确认手机端收到提醒。
4. **配好原生行情/账户提醒**：在 OKX / 券商 App 里配置 BTC/ETH/SOL、NVDA/MU/ANT、指数与 SOXL 的价格提醒及实际账户通知（**新闻系统与个人交易账户彻底隔离**）。
5. **一条命令跑通本地脚本验收**（零依赖 Python 标准库）：
   ```bash
   python scripts/validate_repo.py
   python scripts/test_acceptance.py
   python scripts/fetch_digest.py --only techmeme --limit-per-source 5
   ```
   打开生成的 `reports/live/latest-digest.md`（已被 `.gitignore` 忽略，不会入库），人工核对**标题、时间、原文直链**。

---

## 三、目录结构

```text
personal_analysis/
├── README.md
├── .gitignore
├── config/
│   ├── watchlist.json           # 公开关注清单（P1/P2 + ANT/SOXL 规则）
│   ├── sources.json             # 2026-12-19 实测 HTTP 200 的公开源及已排除失效 URL
│   ├── rules.json               # 三层筛选、去重/更正、SOXL/13F/链上/OKX 安全边界
│   └── schedule.json            # 北京时间调度表
├── docs/
│   ├── architecture.md          # 最终融合架构、订阅与成本边界、隐私红线
│   ├── today-setup.md           # 今日跑通操作步骤与验收清单
│   ├── roadmap.md               # Phase 1 → Phase 2 → Phase 3 演进路线
│   ├── decisions-and-sources.md # 官方文档依据、取舍记录、三态验证表
│   └── setup.html               # 由 scripts/build_setup_html.py 生成的一键复制手册
├── prompts/                     # 01 早报 / 02 晚报 / 03 周复盘 / 04 重大监测 / 05 原文复核
├── fixtures/                    # 离线验收样例（v1 初采 + v2 修订触发更正）
├── scripts/                     # 零依赖 Python 工具（校验、离线验收、RSS/Atom 采集、探活、生成 HTML）
├── workers/                     # Phase 2 Cloudflare Workers + D1 骨架（默认尚未部署）
├── knowledge/                   # 通用公开知识库模板与 7 天试运行记录表
└── .github/workflows/           # 离线校验、RSS 采集、定时简报与行情发布工作流
```

---

## 四、当前状态三态说明

| 状态 | 项目 |
| :--- | :--- |
| **已实测（2026-12-19）** | 仓库结构与隐私扫描（`validate_repo.py`）、离线回归验收（`test_acceptance.py`：首采 / 重复 0 新增 / 仅时间变更不误报正文变更 / >400 字正文修订置顶“内容变更待核实” / 单错误页退出 2 / 合法空 feed 单列 / 部分失败标覆盖不全 / 非法参数退出 2）、Worker 载荷判定单测、15 个公开源与 OKX 公开列表接口的本地连通性 |
| **已实测** | [云端 RSS 手动采集](https://github.com/haloerkay/personal_analysis/actions/workflows/rss-digest.yml) 已验证报告上传与下载。工作流成功只代表至少一个来源可用，请查看报告中的信源覆盖。HTTP 采集支持 gzip，传输及解压后的单源上限均为 16 MiB。 |
| **待验证 / 未实测** | **手机锁屏通知**、**ChatGPT / Gemini 定时任务实际触发与额度消耗**、Gemini 定时功能入口（聊天 10 vs 独立 Tasks 10/50）、学生订阅在 AI Studio Billing 的真实额度、券商/OKX App 行情提醒、真实公开交易员身份与 `uniqueCode` 核实（本地私有进行） |
| **公开版已上线** | GitHub Pages、飞书群卡片、Gemini API 和 DeepSeek 限额备用通道。 |
| **尚未部署** | Cloudflare Workers + D1、Telegram/Bark 推送、Obsidian 私有知识库同步 |

---

## 五、核心红线（速查）

1. **订阅边界**：ChatGPT Plus **不含** OpenAI API 额度；Gemini 学生促销赠金**不纳入预算**（以 AI Studio Billing 实查为准）。当前阶段 **不需要额外购买任何 API 或服务器**。
2. **隐私边界**：免费层 API 数据可能被用于产品改进，**仅可处理公开新闻**；绝不将私人账户、持仓、成交、API Key 上传至 GitHub 公开仓库或免费 API。
3. **领域边界**：
   - `SOXL` 对照 **NYSE Semiconductor Index 单日 300%** 目标，禁止单股涨幅直接乘三。
   - `Anthropic` 已于 2026-11-19 在纳斯达克上市（代码 **`ANT`**，CIK `0002130357`）。
   - OKX 公开带单接口存在延迟、策略保护隐藏字段和 3 个月历史限制；**社区主页 ID ≠ `uniqueCode`**，延迟/空数据/缺页**不能证明平仓**；不承诺 1–2 分钟告警。
   - 跨任务无共享历史时，**不承诺跨天去重**。
   - A/港股（创业板指、科创50、沪深300、恒生科技）保持低打扰，仅在重大政策、显著分化或直接跨市场传导时展开。
