# 定时更新与补跑

2026 年 12 月 20 日核查发现，晚报任务延迟至次日 00:04 执行，按启动时间写入了次日早报标记。当天 10:01 的真正早报因此跳过，运行状态仍显示成功。核对问题时请同时看构建步骤、发布步骤、飞书发送步骤以及线上生成时间。

## 当前调度

仅启用 GitHub Actions。具体时段见[公开版说明](pulse.md)。早报补发截至 11:30 前，晚报截至 23:30 前，均为北京时间。网页独立更新不发常规群消息。

1. [简报工作流](../.github/workflows/public-brief.yml) 根据北京时间和原始触发计划判断，过期任务不跨期发送。网页专用的多小时表达式单独处理。
2. [行情工作流](../.github/workflows/market-hourly.yml) 的检查任务与行情抓取并行。它在每小时第 07、37 分的计划运行中使用仓库内置令牌检查发布状态。仅当缺少有效记录且没有正在运行的简报时才请求补跑。手动运行行情可以查看判断结果，不触发补跑。
3. 查看 pulse-data 分支的 last-pages-build.txt 确认最近成功发布的内容时间。last-feishu-slot.txt 和 last-feishu-push.txt 分别记录已确认的早晚报期次和时间。若飞书已接收但状态写入失败，重试可能重复。
4. 排查时检查任务摘要里的 skip_run、deliver 和 due。没有确认记录时，先对照飞书群和网页再手动重试。网页发布成功与手机收到通知是两个独立结果。
5. 修改定时表达式时同步检查 scripts/slots.py，并运行 python scripts/test_slots.py。GitHub 可能延迟或遗漏定时事件，同一平台上的补跑无法覆盖整个平台的中断。

## 独立云端巡检与每小时网页更新（推荐启用）

1. **自愈补跑监控器（24/7 云端，无需服务器）**：
   - **行情与链上快照（全天 24/7）**：每 **15 分钟**巡检 `pulse-data/market.json`，超过 **50 分钟**未更新且无运行中任务 → 自动补跑 `market-hourly.yml`（0 AI Token，不重部署 Pages）；
   - **早/晚报 + 飞书推送**：北京时间 **07:20–11:29** 与 **19:50–23:29** 窗口内巡检 `pulse-data/last-feishu-slot.txt`（含凌晨误标防御，与 `scripts/slots.py` 一致），未发送当前时段 → 自动补跑 `public-brief.yml` 并推送飞书；
   - **网页每小时更新（北京时间 `07:20–23:30`）**：巡检 `pulse-data/last-pages-build.txt`，超过 **55 分钟**未更新且本轮未刚触发简报 → 自动触发 **无飞书** 的 `public-brief.yml`（`send_feishu=false, skip_if_pushed_recently=false`），绝不刷屏飞书也不改动推送锁；凌晨 `23:31–07:19` 自动休眠；
   - 自带失败退避（行情 15 分钟、简报/网页 25 分钟），并在 **PAT 过期（401/403）或行情滞后超 3 小时**时可选发飞书告警。

---

## 配置外部触发器

仅在外部触发器的密钥存储中配置令牌，不能提交到公开仓库。

### 第 1 步：创建最小权限 Fine-grained PAT（1 分钟）

1. 打开 GitHub → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
2. **Repository access**：选 `Only select repositories` → 仅勾选 `personal_analysis`
3. **Permissions → Repository permissions**：
   - **Actions**：`Read and write`
   - 其余权限保持 `No access`（公开库可读 `contents`，无需额外写权限）
4. 生成并复制 Token（**仅填入下方外部定时器，严禁提交到仓库或发在群聊**）。

---

### 方案 A（最省事推荐，无需新注册账号）：Google Apps Script

直接复用你现有的 Google 账号，免费额度远超需求（每天运行约 3 分钟 / 限额 90 分钟，请求约 300 次 / 限额 20,000 次）。

1. 打开 https://script.google.com/ → **新建项目**（命名为 `pulse-cron-watchdog`）。
2. 将 [scripts/gas_cron_dispatcher.gs](../scripts/gas_cron_dispatcher.gs) 的全部代码粘贴覆盖 `Code.gs`，点击保存。
3. 点击左侧 **项目设置（齿轮）→ 脚本属性 → 添加脚本属性**：
   - `GITHUB_REPO` = `haloerkay/personal_analysis`
   - `GITHUB_REF` = `main`
   - `GH_DISPATCH_TOKEN` = 第 1 步生成的 Fine-grained PAT
   - `FEISHU_WEBHOOK` = （可选）你的飞书机器人 Webhook，仅用于 Token 过期或滞后超 3 小时告警
4. 回到编辑器顶部函数下拉框，选择 **`installTriggers`** → 点击 **运行** → 按提示授权一次即可。
5. （可选）选择 **`status`** 点运行，核对输出的北京时间、行情快照时间与 `lastFeishuSlot`。

---

### 方案 B（备选，全球边缘最稳）：Cloudflare Workers Cron

使用单条 Cron 触发器（`5,20,35,50 * * * *`），远低于 Cloudflare 免费版限制。

1. 登录 https://dash.cloudflare.com → **Workers & Pages → Create → Create Worker**（命名 `pulse-cron-dispatcher`）。
2. 点 **Edit code**，完整粘贴 [workers/cron-dispatcher/src/index.js](../workers/cron-dispatcher/src/index.js) 并部署。
3. 在 **Settings → Variables and Secrets** 添加：
   - 纯文本变量：`GITHUB_REPO` = `haloerkay/personal_analysis`、`GITHUB_REF` = `main`
   - Secret：`GH_DISPATCH_TOKEN` = 第 1 步的 PAT（可选 Secret：`FEISHU_WEBHOOK`）
4. 在 **Settings → Trigger Events → Cron Triggers** 添加 **1 条**：`5,20,35,50 * * * *`。
5. 访问 `https://<你的worker域名>/health` 验证 `configured: true`。

*(本地也可用 `workers/cron-dispatcher/wrangler.toml.example` 配合 `npx wrangler deploy`。)*

---

### 方案 C（其他 HTTP 定时器，如 Upstash QStash / EasyCron / 恢复后的 cron-job.org）

若使用普通 HTTP 定时器直接调 GitHub API：
- **每小时行情（`:05`）**：`POST https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/market-hourly.yml/dispatches`，Body：`{"ref":"main"}`
- **早晚简报（`07:20` / `19:50 Asia/Shanghai`）**：`POST https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/public-brief.yml/dispatches`，Body：`{"ref":"main","inputs":{"send_feishu":"true","skip_if_pushed_recently":"true"}}`
- **Headers**：`Authorization: Bearer <PAT>`、`Accept: application/vnd.github+json`、`X-GitHub-Api-Version: 2022-11-28`、`Content-Type: application/json`

> 启用方案 A/B/C 后，保留仓库内备份 `on.schedule` 即可；`last-feishu-slot.txt` 会保证同一早/晚时段最多推送 **1 次**。
