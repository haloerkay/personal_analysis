# 脉动情报 · 公开版说明

[打开全中文网页](https://haloerkay.github.io/personal_analysis/) · [运行或检查工作流](https://github.com/haloerkay/personal_analysis/actions/workflows/public-brief.yml) · [配置 GitHub 密钥](https://github.com/haloerkay/personal_analysis/settings/secrets/actions/new)

北京时间 07:23、19:53 计划启动，实际送达受运行时间和排队影响。行情另按小时更新。

## 3 分钟速读和日历

今日一页纸总览汇总 AI 科技、芯片与美股、加密资金、宏观与 A 港股四条主线，摘要复用精选卡片的事实及同期行情。优先选择八篇有分析的报道，证据不足时减少篇数。[未来](https://haloerkay.github.io/personal_analysis/#future) 是独立的第四个标签，按北京时间分日显示七天日历；[市场](https://haloerkay.github.io/personal_analysis/#market) 是独立的第五个标签，集中展示行情、恐慌贪婪、ETF 净流量、稳定币市值、TVL 与资金费率。

- 精选只收录有中文事实摘要、AI 简析和来源链接的记录。动态允许只有中文标题或原始中文摘要。未翻译内容暂缓展示。
- 按关注清单、证据类型、时效性及题材排序。聚合页只用于发现线索，同题报道不代表独立核实。
- Gemini 使用公开材料分批生成，按原文片段、标题和内容版本缓存。每次最多选 24 条候选，默认最多发起 8 次简析请求，标题翻译另计。遇到限额优先复用匹配的历史分析。data/brief-editions.json 保存带原始版本指纹的 AI 编审稿。
- GitHub Secrets 中配置 GEMINI_API_KEY。可用变量包括 GEMINI_MODEL、GEMINI_FALLBACK_MODEL、GEMINI_THINKING_LEVEL、GEMINI_MAX_LIVE_CALLS 和 GEMINI_REQUEST_INTERVAL_SEC。禁止传入个人账户、私人策略和持仓。
- SEC 时间取 acceptanceDateTime。季度营收按申报编号匹配 Company Facts 的美元季度数据。没有相同口径就省略对比。
- 日历取美国经济分析局、美联储和美国劳工统计局日程，辅以交易所已确认的特殊交易安排。休市以常规开盘时刻标记，年份变化需要维护交易所通知。日历不包含未确认的财报预测。
- ETF 净流量来自 Farside，按美国交易日和百万美元展示，排除不完整行。读取失败时隐藏该数据。

## 飞书群卡片推送

1. 创建自定义机器人，安全设置建议启用「自定义关键词：`科技简报`」和/或「签名校验」。
2. 在 GitHub Repository Secrets 新建 `FEISHU_WEBHOOK`（完整 Webhook 地址）；启用签名时另建 `FEISHU_SECRET`。**严禁将 Webhook 写入代码、公开文档或 Issue。**
3. 推送采用**全中文飞书交互卡片**（`msg_type: interactive`），包含：
   - 标题（含 `科技简报` 关键词）
   - 最多五条中文精选，每条包含核心事实、AI 简析、证据范围与原文链接。另列近期重要日程和资金快照。
   - 底部一键打开完整中文网页版按钮
4. 在工作流页手动点击 `Run workflow` 并勾选 `send_feishu` 即可测试发送；移除 `FEISHU_WEBHOOK` 即可停发。

## 本地预览与校验

```sh
python scripts/build_public.py
python scripts/test_public.py
python scripts/feishu_digest.py
```
