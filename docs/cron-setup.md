# 定时更新与补跑

2026 年 12 月 20 日核查发现，晚报任务延迟至次日 00:04 执行，按启动时间写入了次日早报标记。当天 10:01 的真正早报因此跳过，运行状态仍显示成功。核对问题时请同时看构建步骤、发布步骤、飞书发送步骤以及线上生成时间。

## 当前调度

GitHub Actions 提供基础调度。外部巡检须在 Google 账号中另行授权和安装。具体时段见[公开版说明](pulse.md)。早报补发截至 11:30 前，晚报截至 23:30 前，均为北京时间。网页独立更新不发常规群消息。

1. [简报工作流](../.github/workflows/public-brief.yml) 根据北京时间和原始触发计划判断，过期任务不跨期发送。每小时第 31 分核对网页记录，距成功上线的内容生成时间满 55 分钟才安排网页更新。
2. [行情工作流](../.github/workflows/market-hourly.yml) 的检查任务与行情抓取并行。它在每小时第 07、37 分的计划运行中使用仓库内置令牌检查发布状态。仅当缺少有效记录且没有正在运行的简报时才请求补跑。手动运行行情可以查看判断结果，不触发补跑。
3. 查看 pulse-data 分支的 last-pages-build.txt 确认最近成功发布的内容时间。last-feishu-slot.txt 和 last-feishu-push.txt 分别记录已确认的早晚报期次和时间。delivery.json 中 sending 或 unknown 会阻止同一期次自动重发，rejected 表示明确拒绝，至少退避 15 分钟。
4. 排查时检查任务摘要里的 skip_run、deliver 和 due。没有确认记录时，先对照飞书群和网页再手动重试。网页发布成功与手机收到通知是两个独立结果。
5. 修改定时表达式时同步检查 scripts/slots.py，并运行 python scripts/test_slots.py。GitHub 可能延迟或遗漏定时事件，同一平台上的补跑无法覆盖整个平台的中断。

## 独立云端巡检

新版 Apps Script 每 5 分钟检查一次。全天候检查网页和行情，分别在数据达到 55、30 分钟时尝试请求更新。早晚报优先。自动网页请求使用 expected_issue=hourly，运行前再检查一次，始终禁止发送飞书简报。

无需电脑常开。两轮巡检间隔、GitHub 排队、模型和 Pages 部署耗时均可能延长更新间隔。若部署超时，成功标记保留上期值，下一次巡检在退避期结束后重新检查。Cloudflare 旧方案的运行窗口与此不同，无需同时启用。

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

### 方案 A · Google Apps Script

1. 打开 [Apps Script](https://script.google.com/home)，进入已有的 pulse-cron-watchdog 项目。首次使用时创建该项目。
2. 将 [最新脚本](../scripts/gas_cron_dispatcher.gs) 复制到代码.gs 并保存。保留原来的脚本属性。密钥只填写到脚本属性，切勿写入源码。
3. 首次使用时设置 GH_DISPATCH_TOKEN。仓库名和分支默认使用 haloerkay/personal_analysis 和 main。脚本端不需要模型密钥。FEISHU_WEBHOOK 可省略。
4. 运行 status 检查 GitHub 读取权限。运行 installTriggers 一次并完成 Google 授权。若浏览器拦截授权窗口，点击地址栏右侧的拦截提示打开本次 Google 授权链接。
5. 在触发器页面确认仅有一个 checkAndDispatch 的时间触发器，间隔每 5 分钟。也可直接在页面选择该函数、时间驱动、分钟定时器、每 5 分钟并保存，两种安装方式选一种。
6. 可手动运行 verifyDispatch 测试 GitHub Actions 写权限。它只发起一次连接检查，运行日志会显示 Google Apps Script dispatch verified，跳过模型、发布和推送。
7. 在脚本执行页面检查时间驱动记录。web_fresh 表示网页仍新鲜，web_dispatched 表示提交了更新请求，最终以 GitHub 的 Publish website 和 last-pages-build.txt 为准。HTTP 403 时检查 Actions 读写权限及令牌有效期。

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
- **早晚简报（`07:20` / `19:50 Asia/Shanghai`）**：`POST https://api.github.com/repos/haloerkay/personal_analysis/actions/workflows/public-brief.yml/dispatches`，Body：`{"ref":"main","inputs":{"expected_issue":"YYYY-MM-DD-am","send_feishu":"true","skip_if_pushed_recently":"true"}}`
- **Headers**：`Authorization: Bearer <PAT>`、`Accept: application/vnd.github+json`、`X-GitHub-Api-Version: 2022-11-28`、`Content-Type: application/json`

外部定时器按原计划的北京时间生成实际日期，早报以 `-am` 结尾，晚报以 `-pm` 结尾。不能生成日期的定时器仅用于行情或网页，网页请求使用 `expected_issue=hourly` 和 `send_feishu=false`。手动直接发送绕过定时占用检查，请先核实群内送达情况。

## 暂停飞书与恢复

仓库 Actions 变量、Apps Script 脚本属性及已启用的 Worker 变量统一设为 `FEISHU_ENABLED=false`。停发时早晚版仍按计划上线，巡检以对应的网页期次快照判断是否需补更。外部巡检器各自的异常告警 Webhook 单独管理。恢复时设为 `true` 并确认密钥可用，仍在窗口内的未发送期次可能补发。

未设置开关时按是否配置 Webhook 判断。缺少密钥时 GitHub 工作流提示警告，仅发布网页，不会记录虚假发送标记。外部巡检器无法读取 GitHub Secret，停发时须同步设置开关，避免空跑。修改仓库文件不会自动更新 Apps Script 或 Worker 的部署。
