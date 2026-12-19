# Cloudflare Workers + D1 骨架（Phase 2 · 尚未部署）

> **当前状态**：本目录仅为 Phase 2 预留的最小骨架代码，**默认不部署、不产生任何云费用或自动轮询**。

## 为什么留在这里？
- GitHub Actions 临时 Runner **不保存本地去重库**，且最短间隔 5 分钟、高峰期可能延迟。
- Cloudflare Workers（免费层每日 10 万次请求、单次 CPU `10ms`、Cron 最小 1 分钟）+ D1（免费层单库 `500MB`、账户总 `5GB`、每天 500 万读 / 10 万写）适合承接跨运行持久化去重与轻量轮询。

## 安全与边界约束
1. **默认 `DRY_RUN = "true"`**：不主动发送任何外部通知或触发 `workflow_dispatch`。
2. **OKX 公开接口限制**：
   - 未设置或未核实 `OKX_UNIQUE_CODE`（仅放 Cloudflare Secret，**禁止写入仓库**）时自动跳过。
   - 禁止把社区主页 ID 当作 `uniqueCode`。
   - **返回空数组、字段被隐藏、接口延迟或报错，绝不能视为“已平仓”**，必须标记为 `status_uncertain` 并保留上一次有效快照。
   - 轮询频率建议为 **5 分钟**（`*/5 * * * *`），不承诺 1–2 分钟必达告警。
3. **仅处理公开数据**：绝不接入私人账户/带交易权限的 API Key。
4. **CPU 限制注意**：免费层单次调用 CPU 上限仅 `10ms`，只做轻量 JSON/状态比对；复杂正文解析与 AI 分析交回 GitHub Actions。

## 未来部署前检查（仅进入 Phase 2 时执行）
1. 复制 `wrangler.toml.example` 为本地被忽略的 `wrangler.toml`，填入自己的 `database_id`。
2. 执行 `wrangler d1 execute <db-name> --file=schema.sql`。
3. 通过 `wrangler secret put` 注入可选的推送 Webhook / GitHub Token（细粒度仅 `actions:write`）。
4. 实测目标公开源在 Cloudflare 机房 IP 下是否返回 HTTP 200（无地区拦截）。
