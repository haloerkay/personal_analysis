# 彻底根治定时更新与推送漏跑指南

## 为什么原生 GitHub Actions `schedule` 会漏跑

GitHub 官方明确规定 `on.schedule` 属于 **best-effort（尽力执行）**：
- 新建 workflow 在默认分支注册后常有数小时“冷启动”延迟；
- `:00`、`:15`、`:30`、`:45` 是全球最拥堵分钟，可能大幅延迟甚至**静默丢单**（无 failure 记录）。

本仓库现已做好两层保障：
1. **仓库内已生效的改进**：
   - 两个 workflow 已改到冷门分钟：`market-hourly.yml` → `cron: '7 * * * *'`，`public-brief.yml` → `cron: '23 23 * * *'` / `'53 11 * * *'`（北京时间 `07:23` / `19:53`，提前 7 分钟避开整点，让 AI 分析后飞书卡片更接近 `07:30` / `20:00` 送达）；
   - `public-brief.yml` 已内置 **3 小时飞书防重锁**（`pulse-data/last-feishu-push.txt`）：无论外部定时器还是 GitHub 备份 cron 谁先触发，同一时段只会推送 **1 次**，不会双推；
   - 前端页面可见时每 **10 分钟** 自动静默检测最新 `market.json`，切回标签页也会自动刷新；如果快照滞后超过 **95 分钟**，会显示黄色滞后提示。
2. **准点零漏跑的终极方案（推荐启用以下任一外部定时器）**：
   用免费外部定时器按时调用 GitHub `workflow_dispatch` API，绕开 GitHub cron 排队丢单。

---

## 第一步：创建最小权限 Fine-grained PAT（仅 1 分钟）

1. 打开 GitHub → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
2. **Repository access**：选 `Only select repositories` → 仅勾选 `personal_analysis`
3. **Permissions → Repository permissions**：
   - **Actions**：设为 `Read and write`
   - 其余权限保持 `No access`
4. 设置有效期（例如 90 天或 1 年），生成后仅填入下面外部定时器，**切勿提交到仓库或发在群聊**。

---

## 方案 A（推荐首选，最稳免费）：Cloudflare Workers Cron Trigger

> 注：若 `cron-job.org` 注册报错，优先直接用 **Cloudflare Workers**（免费额度充裕、全球边缘稳定触发、无需第三方小站账号），或备选 **Upstash QStash** / **Val Town**。

本仓库已内置现成的零依赖脚本 [workers/cron-dispatcher/src/index.js](../workers/cron-dispatcher/src/index.js)：

### 方式 1：命令行一键部署（推荐）
```bash
cd workers/cron-dispatcher
cp wrangler.toml.example wrangler.toml
npx wrangler login
npx wrangler secret put GH_DISPATCH_TOKEN
npx wrangler deploy
```

### 方式 2：纯网页粘贴（免本地 Node/CLI）
1. 登录 https://dash.cloudflare.com → **Workers & Pages → Create → Create Worker**（起名 `pulse-cron-dispatcher`）。
2. 点 **Edit code**，完整粘贴 [workers/cron-dispatcher/src/index.js](../workers/cron-dispatcher/src/index.js) 并部署。
3. 进入 Worker **Settings → Variables and Secrets**：
   - 添加纯文本变量：`GITHUB_REPO` = `haloerkay/personal_analysis`、`GITHUB_REF` = `main`
   - 添加 **Secret**：`GH_DISPATCH_TOKEN` = 你的 Fine-grained PAT
4. 进入 **Settings → Trigger Events → Cron Triggers**，依次添加 3 条（UTC）：
   - `0 * * * *`（每小时行情快照）
   - `20 23 * * *`（北京时间 `07:20` 早报 + 飞书推送）
   - `50 11 * * *`（北京时间 `19:50` 晚报 + 飞书推送）

---

## 方案 B（备选）：`cron-job.org` 或其他支持 HTTP POST 的免费定时器

若后续 `cron-job.org` 恢复可注册，或改用 **Upstash QStash** / **EasyCron** / **Val Town**，统一按以下请求参数配置即可：

### 任务 1：每小时行情快照（0 Token）
- **URL**：`https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/market-hourly.yml/dispatches`
- **Schedule**：每小时的第 `02` 分钟（例如 `Every hour at :02`）
- **Request Method**：`POST`
- **Headers**：
  - `Authorization`: `Bearer <你的 Fine-grained PAT>`
  - `Accept`: `application/vnd.github+json`
  - `X-GitHub-Api-Version`: `2022-11-28`
  - `Content-Type`: `application/json`
- **Request Body**：
```json
{"ref":"main"}
```
- 期望返回：`HTTP 204 No Content`（点击 **TEST RUN** 可立即实测）。

### 任务 2：早晚简报 + 飞书推送（带 3h 防重）
- **URL**：`https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/public-brief.yml/dispatches`
- **Schedule**：每天 `07:20` 与 `19:50`（`Asia/Shanghai`）
- **Request Method**：`POST`
- **Headers**：同任务 1
- **Request Body**：
```json
{"ref":"main","inputs":{"send_feishu":"true","skip_if_pushed_recently":"true"}}
```
- 期望返回：`HTTP 204 No Content`。

---

> 启用方案 A 或 B 后，GitHub workflow 内的错峰 `schedule` 可直接保留作为双保险兜底；由于已开启 `last-feishu-push.txt` 3 小时防重，同一时段不会重复推送飞书。手动点 `Run workflow`（默认 `skip_if_pushed_recently=false`）仍可随时强推测试。
