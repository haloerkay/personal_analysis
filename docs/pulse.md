# 脉动情报 · 公开版说明

[打开全中文网页](https://haloerkay.github.io/personal_analysis/) · [运行或检查工作流](https://github.com/haloerkay/personal_analysis/actions/workflows/public-brief.yml) · [配置 GitHub 密钥](https://github.com/haloerkay/personal_analysis/settings/secrets/actions/new)

全部时间为北京时间。GitHub Actions 负责构建与发布。Google Apps Script 云端巡检需要在账号内单独安装，详见[配置说明](cron-setup.md)。

| 时间 | 任务 | 飞书 |
| --- | --- | --- |
| 07:23、08:17、10:37 | 早报及补跑，07:20 至 11:30 前有效 | 当期一次 |
| 19:53、20:47、22:27 | 晚报及补跑，19:50 至 23:30 前有效 | 当期一次 |
| 每小时 31 分 | 全天检查网页，距最近成功发布的内容生成时间满 55 分钟才更新 | 不发送 |
| 每小时 07、37 分 | 行情快照，独立核对补跑需求 | 仅在早晚报缺失时请求对应工作流 |

行情任务读取 pulse-data 的发布时间和飞书确认记录。自动任务只补当前有效时段，优先早晚报。手动运行行情仅检查、更新行情。同一轮网页补更会再次核对发布记录。启用新版 Apps Script 后每 5 分钟巡检一次，网页满 55 分钟、行情满 30 分钟时尝试补跑。手动发布默认不发飞书，不占用早晚报名额。

工作流在开始前再次检查日期、时段和完成标记。飞书仅在接口确认后记录当期送达，网页仅在 Pages 部署成功后记录构建时间。两类触发均可能受 GitHub 排队或丢失事件影响。定时发送前先把占用状态写入 delivery.json。遇到回执不明或发送中断，自动补发暂停，须先核对群消息与运行日志。明确拒绝后至少等待 15 分钟才允许自动重试。手动勾选发送可独立推送一次，请避免重复操作。

## 七栏导航与历史数据

- 简报展示当期要点、精选、AI 简析与即将发生的日程。历史下拉框按期次读取 `pulse-data/editions`，从改版后的首次成功定时发布开始积累。手动测试和每小时网页刷新不产生新期次。新入选和更新根据上期已发布的精选 ID 和新闻版本计算。
- 动态按日期读取完整归档。近七日为今天及之前六个北京时间自然日，近 24 小时为滚动窗口。跨日按新闻 ID 去重。默认搜索选定范围。点击“筛选”中的“搜索全部归档”后按月读取历史中文记录，可搜标题、摘要、标签、信源和标的。支持最新、最热、多源、未读、官方与监管、首次报道、合并同题、关注和 AI 简析筛选。首次报道仅指系统关联到的最早记录，同题聚类可能误判。当天全部已读需确认，状态仅保存在当前浏览器。未能加载完整归档时提示重试。
- [热点](https://haloerkay.github.io/personal_analysis/#hot)汇总小红书、抖音、B 站和 X 的公开榜单，支持[按关注领域筛选](#平台热点)。
- [AI 工具与产品](https://haloerkay.github.io/personal_analysis/#tools)从近 30 个北京时间自然日的中文归档中筛选模型发布、API 价格、编程工具、Agent 和 MCP 更新。另跟踪七个 GitHub 官方仓库的最新稳定版，从接入起滚动保存成功采集的版本。官方版本说明随原有翻译批次处理，翻译不可用时保留原文。可按产品、模型或厂商搜索。
  - 公开构建设置 `PRODUCTS_LIVE=true`。随网页更新拉取 [OpenRouter 模型目录](https://openrouter.ai/docs/guides/overview/models)，仅展示有明确输入和输出价格的标准文本模型，单位为美元 / 百万 Token。速览选取部分厂商最近上架的模型，完整表格可排序。实际费用以所选渠道、缓存和上下文等计费条件为准。
  - 最新有效快照存放于 `archive/products.json`。报价获取失败会显示上次成功时间，仓库刷新失败会提示缺失。网页搜索和排序均在本机完成。
- [发现](https://haloerkay.github.io/personal_analysis/#github)包含推荐、开源榜、社区讨论和研究论文。已收录的新闻附讨论链接。
- [市场](https://haloerkay.github.io/personal_analysis/#market)提供精简后的核心指数与指标：标普 500、纳指 100、道琼斯、上证指数、沪深 300、恒生指数、恒生科技、BTC/ETH/SOL、黄金、美债 10 年收益率、美元/人民币及恐慌贪婪指数。已移除个股行情、DefiLlama 稳定币/TVL、OKX 资金费率/持仓量、Farside ETF 净流量、CoinGecko 热搜及独立的「加密」筛选页。点击行情卡片查看近期数据点、关注该标的或查询关联报道。行情和新闻的同时出现不代表因果关系。
- [日历](https://haloerkay.github.io/personal_analysis/#future)按北京时间分日显示未来七天的官方日程，可按时间和公告来源筛选。按时间和星级查看金十经济指标的前值、预期、公布和修正值。

## 平台热点

| 页面 | 内容 |
| --- | --- |
| [综合](https://haloerkay.github.io/personal_analysis/#hot) | 小红书、抖音热搜和 B 站。升降与前一北京时间自然日的末次样本对比。「新」表示昨日榜单未收录，缺少昨日样本时省略变化。 |
| [抖音趋势](https://haloerkay.github.io/personal_analysis/#hot/douyin) | [飙升热点](https://okdata.online/zh/tools/hot-search/douyin/index-rising/)看讨论热度的变化，[热门挑战](https://okdata.online/zh/tools/hot-search/douyin/challenges/)看流行玩法和跟拍话题。 |
| [爆款视频](https://haloerkay.github.io/personal_analysis/#hot/videos) | 合并[低粉爆款](https://okdata.online/zh/tools/hot-search/douyin/videos-low-fan/)和[高点赞率](https://okdata.online/zh/tools/hot-search/douyin/videos-high-like/)。同一视频保留两个名次，按最佳名次排序，也可单看一榜。播放量取自采样时刻。 |
| [X 趋势](https://haloerkay.github.io/personal_analysis/#hot/x) | [全球](https://okdata.online/zh/tools/hot-search/x/)与[美国](https://okdata.online/zh/tools/hot-search/x/us/)各有一段 AI 总结。热词中文在前、原词在后，点击按原词搜索 X。 |
| [关注领域](https://haloerkay.github.io/personal_analysis/#hot/focus) | 从以上榜单和 B 站综合热门中筛选科技、财经话题，优先显示多平台共同热点。同一平台多榜只计一次。按标题、模型名及事件特征匹配站内报道。 |

X 的 AI 总结只根据各自榜单的热词和排名归纳主题。构建时合并处理有更新的榜单，词条和排名相同时复用已有译名和总结。模型不可用时保留原词，榜单变动后不沿用旧总结。

热词榜默认显示前 10 名，可展开至 50 名。页面时间为北京时间。每次构建刷新样本，单榜获取失败时沿用最近的有效记录。X 榜单超过 8 小时标记「延迟」，退出关注领域和新闻匹配，满 7 天停止展示。其他榜单满 48 小时停止展示。

[采集脚本](../scripts/social_hot.py)读取 [okdata](https://okdata.online/zh/tools/hot-search/) 的 CSV、[JSON](https://okdata.online/data/trends/latest.json) 和榜单页 JSON-LD，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 筛选、归类、合并、对比、翻译和总结。获取榜单无需密钥。只保存榜单信息，视频链接指向原平台。最新样本保存在 `archive/social.json`，不参与简报选稿、新闻归档和飞书推送。

## 归档恢复和质量监控

每日文件按日期和 ID 合并，保存替换前的中文修订至 archive/versions。分月检索数据存放于 archive/months。首页“内容质量与 AI 用量”汇总近期成功构建，信源状态显示失败的 HTTP 响应码。付费预算以预留计数为准，失败构建也可能已消耗额度。

早报、普通手动发布和归档推送失败时保存 30 天的 Actions 归档副本。在简报工作流输入受信任的 main 分支运行号 recover_run，会先核对来源、日期、数量、摘要及 ID，仅补齐缺少的中文记录。若现有索引指向损坏或丢失的文件，自动合并将停止。此时先用 pulse-data 版本历史找回匹配摘要的日期文件。可在副本运行 `python3 scripts/recover_archive.py archive` 校验。回滚网页时保留归档、期次、预算与飞书回执。

## 简报和日历

简报将本期第一篇精选放在头条，其余按 AI 科技、芯片与美股、宏观与 A 港股（及极少数重大加密事件）展示摘要、AI 简析与同主题消息。加密新闻采用严格闸门，仅保留国家级监管立法/执法、重大制度或安全事件，屏蔽巨鲸/增持/资金费率/喊单等常规噪音，且不再为加密分配精选保底名额。简报和动态保留当前视图分布、焦点话题、内容质量与 AI 用量、信源状态。行情集中在市场栏目。点击标题查看报道，底部可展开全部精选。优先选择八篇有分析的报道，证据不足时减少篇数。

- 精选只收录有中文事实摘要、AI 简析和来源链接的记录。动态允许只有中文标题或原始中文摘要。未翻译内容暂缓展示。
- 按关注清单、证据类型、时效性及题材排序。聚合页只用于发现线索，同题报道不代表独立核实。
- 模型基于公开材料分批生成，按原文片段、标题和内容版本缓存。首轮优先处理 24 条，后续按 8 条一组补充摘要，默认简析请求总上限 14 次。开源简介和标题翻译另计。模型用连续原文片段支持摘要，程序检查原文匹配和数字出处，不替代对原报道真实性的独立核验。遇到限额优先复用匹配的历史分析。data/brief-editions.json 保存带原始版本指纹的 AI 编审稿。
- GitHub Secrets 中配置 GEMINI_API_KEY。可用变量包括 GEMINI_MODEL、GEMINI_FALLBACK_MODEL、GEMINI_THINKING_LEVEL、GEMINI_MAX_LIVE_CALLS 和 GEMINI_REQUEST_INTERVAL_SEC。禁止传入个人账户、私人策略和持仓。
- SEC 时间取 acceptanceDateTime。季度营收按申报编号匹配 Company Facts 的美元季度数据。没有相同口径就省略对比。
- 日历取美国经济分析局、美联储和美国劳工统计局日程，辅以交易所已确认的特殊交易安排。休市以常规开盘时刻标记，年份变化需要维护交易所通知。日历不包含未确认的财报预测。

## 公开内容的备用模型

在 [Actions Secrets](https://github.com/haloerkay/personal_analysis/settings/secrets/actions/new) 中添加 `DEEPSEEK_API_KEY`。密钥仅传入构建步骤。不要粘贴到配置文件、网页或聊天中。

同一次构建中，已配置的 Gemini 主备模型都返回 HTTP 429 后，当前批次和后续请求才会使用 [DeepSeek V4.1 Flash](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)（官方调用名 `deepseek-flash`）。下一次构建从 Gemini 开始。超时、鉴权失败和未配置 Gemini 均不单独触发付费切换。

简报分析、标题翻译、开源简介、热议翻译和 X 趋势解读共享备用额度。默认每次构建最多请求 10 次，按实际用量计费。仓库 Actions 变量 `DEEPSEEK_MAX_CALLS` 设为 `0` 即可关闭。备用模型请求异常后，本次构建不再重试。工作流日志记录调用次数，未通过事实校验的结果不进入精选。

每天默认预留最多 30 次付费备用请求，可用 `DEEPSEEK_DAILY_CALLS` 调整，设为 0 可关闭。按北京时间自然日计数，失败调用也占用次数。Actions 在请求前将次数提交至 pulse-data 的 paid-calls.json，状态不可用则暂停付费请求。本机运行使用独立 SQLite 计数，不能与云端额度合并。次数上限不等于金额上限。

## 飞书群卡片推送

1. 创建自定义机器人，安全设置建议启用「自定义关键词：`科技简报`」和/或「签名校验」。
2. 在 GitHub Repository Secrets 新建 `FEISHU_WEBHOOK`（完整 Webhook 地址）；启用签名时另建 `FEISHU_SECRET`。**严禁将 Webhook 写入代码、公开文档或 Issue。**
3. 推送采用**全中文飞书交互卡片**（`msg_type: interactive`），包含：
   - 标题（含 `科技简报` 关键词）
   - 最多五条中文精选，每条包含核心事实、AI 简析、证据范围与原文链接。另列近期重要日程和资金快照。
   - 底部一键打开完整中文网页版按钮
4. 在工作流页手动点击 `Run workflow` 并勾选 `send_feishu` 即可测试发送；停发时设置 `FEISHU_ENABLED=false`，并同步[外部巡检器](cron-setup.md)。

## 本地预览与校验

```sh
python scripts/build_public.py
python scripts/test_public.py
python scripts/feishu_digest.py
```

## 信源覆盖与证据要求

`config/sources.json` 的 mode 控制公开站点的采集和发布。

- 未标注的核心来源和 focused 主题来源参与日常筛选。常规 Form 4 不进入新闻流。
- lead 仅匹配已有事件，weekly 仅在北京时间周日每源最多提供一条候选。paused 已禁用。
- trial 仅记录匹配数，微软研究院和美团技术团队暂不进入推送。reading 仅在开源榜的本周视图提供周刊和月刊原文入口。

| 方向 | 直接接入 | 仍需注意 |
| --- | --- | --- |
| 大模型 | OpenAI、Google、DeepMind、Meta Llama 仓库 | Anthropic 使用镜像发现和官网链接。Llama 只覆盖模型仓库。 |
| 国产模型 | Hugging Face 上的 DeepSeek、Qwen、智谱、MiniMax、Moonshot AI | 只监测公开仓库创建，不等同于官方定价或权重可用时间。 |
| 编程工具 | Codex、Claude Code 的 GitHub Releases，Cursor 日志、Antigravity 更新页 | 版本号可能先于实际可用时间。 |
| 研究 | arXiv 人工智能分类、Hugging Face 每日论文及博客 | 预印本和社区热度都不能证明结果已复现。 |
| 技术讨论 | Hacker News、Lobsters、Techmeme、开发者博客 | Reddit、X 没有接入。聚合与同题报道不独立计为证据。 |

[开源](https://haloerkay.github.io/personal_analysis/#github) 的数据来自 [GitHub Trending](https://github.com/trending)，按今日或本周入榜项目排序，排除部分敏感主题。星标是热度信号。项目简介来自 AI 编审稿或模型对仓库描述的概括，按仓库名和描述版本匹配。


本地检验可运行 python scripts/test_public.py。历史归档保留当时的信息，不把未获得原始证据的标题强行扩展为分析。


## 金十公开信源

站点运营者已确认公开展示及归档授权。发布工作流在独立步骤用 Actions Secret `JIN10_TOKEN` 获取结构化数据，仅保留与研究主题相关的快讯和资讯，不转存整篇文章。每次构建最多取三页快讯、一页资讯及一次日历，快讯入流上限为 10 条（优先央行/利率/通胀/非农/主要股指与芯片），避免短快讯淹没深度和一手信源。按北京时间筛选最近 36 小时记录，分板块速读只选最近 24 小时内的金十补充报道。更新频率跟随网页，无法保证捕获全部快讯。点击日期可选近 24 小时和近 7 日。动态的筛选菜单可以单独选择金十快讯或金十资讯。

金十条目在新闻模型分析后加入公开新闻池和归档，日历指标独立于飞书使用的官方事件列表。缺少配置、额度耗尽或连接失败时继续发布其他信源。令牌与原始接口响应不进入 Pages、Git 和 AI 缓存。

## 金十数据本机模式

使用 Python 3.11+。令牌通过 `JIN10_TOKEN` 或用户私有配置 `~/.config/pulse/jin10.json` 提供，文件权限设为 0600。配置采用 `mcpServers.jin10.serverUrl` 和 `mcpServers.jin10.headers.Authorization`，后者使用 Bearer 认证。仅连接金十官方 HTTPS MCP 服务。不要把密钥放入代码、浏览器、生成目录、命令行参数或版本库。

```sh
python3 scripts/jin10.py check
python3 scripts/jin10.py get_quote '{"code":"XAUUSD"}'
python3 scripts/jin10.py list_flash --pages 2
python3 scripts/jin10.py search_news '{"keyword":"美联储"}'
python3 scripts/jin10.py list_calendar
python3 scripts/preview_private.py
```

打开 http://127.0.0.1:8765/#feed 后可从筛选菜单内的本机查询读取金十快讯和资讯，支持关键字搜索、分页和资讯详情。快讯可筛选宏观与科技要点，市场提供报价与分钟 K 线，日历可按日期、地区、最低星级筛选前值、预期、公布值和修正值。无地区字段时根据标题识别，无法判断的归入其他。请求次数仅统计当前预览服务启动后的当日调用。预览启动时读取线上公开新闻池，连接失败时尝试上次本机构建。重启预览可刷新新闻池。关闭终端服务后本机入口不可用。服务只监听回环地址，不要通过端口转发或反向代理公开。

本机客户端依次完成初始化、通知、工具和资源发现，读取结构化结果。列表按 cursor 翻页，默认只请求一页，单次命令最多十页。报价和 K 线会先核对代码表。业务错误、协议错误或额度耗尽时不自动重试。按接入方提供的限制，每用户每工具每天 1500 次，以服务端为准。

本机报价、分钟 K 线、全文查询和用户自定义搜索结果仅用于本机浏览。
