# Pulse 公开版

[打开网页](https://haloerkay.github.io/personal_analysis/) · [运行或检查工作流](https://github.com/haloerkay/personal_analysis/actions/workflows/public-brief.yml) · [添加飞书密钥](https://github.com/haloerkay/personal_analysis/settings/secrets/actions/new)

北京时间 07:30 和 20:00 计划触发 GitHub Actions。调度可能延迟。页面按采集时间展示近七天的公开报道，按链接和同标题去重，每个源最多九条。精选按时效、来源、语言、主题和多样性排序，不代表所有重大新闻。摘要为订阅源提供的节选，使用来源链接核查。页面图形不表示行情。浏览器收藏不上传。

网站只发布工作流在干净环境内生成的 HTML、CSS、脚本与公开数据。没有读写私人 AI 对话、持仓或账户的通道。现有 ChatGPT、Gemini 定时任务独立运行。未接入行情、私人预警或自动交易。若没有可展示的报道，构建失败并保留上一版。

## 飞书群接收

1. 在飞书桌面端打开获准接收的群，进入群设置 → 群机器人 → 添加机器人 → 自定义机器人。设置关键词「科技简报」。可启用签名校验。
2. 进入上方 GitHub 密钥入口，在 Repository secrets 新建 `FEISHU_WEBHOOK`，值为完整机器人地址。启用签名时另建 `FEISHU_SECRET`，值为签名密钥。不要存入代码、日志或公开变量。
3. 从工作流页选择 Run workflow，选择 main，勾选 send_feishu，运行一次。未勾选仅更新网页。定时运行在网页部署成功后自动尝试推送，密钥缺失时跳过。手动重跑会再次发消息。
4. 核对目标群实际收件，开启飞书的消息通知、群提醒与系统通知权限。失败时先核对关键词、签名与 IP 限制，不要在公开 issue 粘贴凭据。移除 Webhook 密钥即可停发。

## 本地预览

在仓库根目录运行以下命令，直接打开 `reports/live/pages/index.html`。最后两条命令使用模拟请求和本地消息预览，不实际发群消息。

```sh
python scripts/build_public.py
python scripts/test_public.py
python scripts/feishu_digest.py
```

[飞书官方自定义机器人指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)
