# 彻底根治定时更新与定时推送漏跑指南

## 实测根因（已确认）

2026-12-19 实测 GitHub API `actions/runs?event=schedule` 返回 **`total_count: 0`**：
- `market-hourly.yml`（冷门分钟 `7 * * * *`）与 `public-brief.yml`（`23 23 * * *` / `53 11 * * *`）**从未被 GitHub Actions 原生 `on.schedule` 自动触发**，历史上全部运行均为手动 `workflow_dispatch`。
- 原生 `on.schedule` 在免费公共仓库上属于 **best-effort（尽力调度）**，新工作流与整点高峰可能延迟数小时甚至静默丢单（无 failure 记录）。
- 此外旧版防重锁会把**手动测试推送**也写入 `last-feishu-push.txt`，若在早/晚报前 3 小时内手动测过，可能导致后续定时推送被跳过。

## 仓库侧已完成根治

1. **按时段防重锁（`pulse-data/last-feishu-slot.txt`）**：
   - 北京时间上午 `YYYY-MM-DD-am`、下午/晚间 `YYYY-MM-DD-pm` 各自独立加锁；
   - **手动测试推送（`skip_if_pushed_recently=false`）绝不会占用时段锁**，不会再误拦早/晚报；
   - 外部定时补跑或 GitHub 备份 `schedule` 遇到同一时段已完成时会在 **5 秒内提前退出**，不重复推飞书、不浪费 Gemini 额度。
2. **失败不再静默**：
   - `public-brief.yml` 新增失败告警步：定时/监控触发的构建、校验或发布失败时，会发送飞书短文本异常提醒（含 Actions 日志链接），外部监控器随后自动重试；
   - `market-hourly.yml` 拉取行情遇到瞬时网络错误自动重试 1 次。
3. **自愈补跑监控器（24/7 云端，无需服务器）**：
   - 每 **15 分钟**巡检一次 `pulse-data/market.json`（超过 **50 分钟**未更新且无运行中任务 → 自动补跑 `market-hourly.yml`）；
   - 在北京时间 **07:20–11:29** 与 **19:50–23:29** 窗口内巡检 `pulse-data/last-feishu-slot.txt`（未发送当前时段 → 自动补跑 `public-brief.yml` 并推送飞书）；
   - 自带失败退避（行情 15 分钟、简报 30 分钟），并在 **PAT 过期（401/403）或行情滞后超 3 小时**时可选发飞书告警。

---

## 最后一步（只需 3 分钟，任选方案 A 或 B 启用 24/7 云端触发）

> 由于仓库内无法替你创建个人 GitHub PAT 或登录你的 Google/Cloudflare 账号，需由你本人一次性完成以下授权。启用后**无需开电脑、无需服务器、零费用**。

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
