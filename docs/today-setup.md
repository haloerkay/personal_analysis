# 今日跑通操作步骤（最小闭环 · 约 30 分钟）

目标：**今天就能收到定时简报、验证手机锁屏通知，并用一条命令完成离线与真实 RSS 验收。**  
全程 **0 元额外费用、0 服务器、0 API Key**。

---

## Step 1｜打开配置页，配置 3 个原生定时任务（约 10 分钟）

打开本仓库的 `docs/setup.html`（直接用浏览器打开即可一键复制），按顺序创建：

1. **ChatGPT（网页端或 App）→ 定时任务**
   - 复制 **`01 · 每日 07:30 ChatGPT 隔夜早报`**（北京时间 `07:30`）。
   - 复制 **`02 · 每日 20:00 ChatGPT 晚报与美股日历`**（北京时间 `20:00`）。
   - 核对：两个任务是否出现在 ChatGPT 的 **Scheduled / 定时任务** 列表中，且时区正确。
   - *先不要急着开启 `04 · 每 2 小时重大变化监测`*——先跑 3–7 天观察套餐消耗与噪音比例。

2. **Gemini（网页端或 App）→ 定时操作 / Tasks**
   - 复制 **`03 · 每周日 16:00 Gemini 独立周复盘`**（每周日北京时间 `16:00`）。
   - 说明：聊天内定时操作上限 **10** 个（[官方说明](https://support.google.com/gemini/answer/16316416?hl=en)）；独立 Tasks 日程 Pro/Ultra 上限 **50**、其他 **10**（[官方说明](https://support.google.com/gemini/answer/17094710?hl=en-6)）。第一阶段只需这 **1 个**任务。
   - 若账户暂无 Gemini 定时入口，先改用 ChatGPT 的第 3 个任务槽位承担周报。

---

## Step 2｜锁屏通知验收（约 2 分钟，必做！）

1. 在 ChatGPT（及 Gemini，如有入口）里**临时建一个 10 分钟后的单次测试任务**，内容只需“发送一条包含当前北京时间的测试提醒”。
2. 开启 App 通知权限、**锁定手机屏幕等待 10 分钟**，确认锁屏能真正收到推送。
3. 验收通过后删除该测试任务。

---

## Step 3｜配好原生行情与账户提醒（约 5 分钟）

新闻助手不负责秒级盯盘。请在对应 App 原生设置：

- **加密资产**：在 OKX 为 `BTC`、`ETH`、`SOL` 设价格预警；若你有实际跟单或持仓，核对其成交、失败、保证金/风险提醒及系统通知权限（**个人账户风险永远以交易所原生 App 为准**）。
- **美股 / 指数 / 杠杆 ETF**：在券商或行情软件自选提醒覆盖 `NVDA`、`MU`、`ANT`、`IXIC/NDX(QQQ)`、`SPX(SPY)`、`SOXL`。**注意核对报价是否延迟及盘前/盘后范围**；价格提醒不替代止损。

---

## Step 4｜本地一条命令完成脚本验收（约 5 分钟）

在仓库根目录执行（纯 Python 标准库，无需 `pip install`）：

```bash
# 1) 校验目录、JSON 配置与公开仓库隐私红线
python scripts/validate_repo.py

# 2) 离线固定样例全流程验收：
#    首采 3 条 → 第二跑新增 0 → 修订样例触发 1 条置顶更正 → 全源失败返回退出码 2
python scripts/test_acceptance.py

# 3) 实测至少 1 个真实公开 RSS 源（结果写入被忽略的 reports/live/）
python scripts/fetch_digest.py --only techmeme,sec_ant --limit-per-source 5
```

打开生成的 `reports/live/latest-digest.md`，人工逐项核对：
- 标题是否与网页一致
- 时间是否已正确标明（`CST` / 原始时间）
- 原文直链能否直接点开

---

## Step 5｜可选：探测全部公开源与 OKX 公开入口（约 3 分钟）

```bash
python scripts/check_sources.py
# 若想同时测试本地网络到 OKX 公开带单列表接口的可达性（不涉及任何个人账户/Key）：
python scripts/check_sources.py --check-okx-public
```

> 若未来要研究某个公开带单员，请把核实后的 `uniqueCode` **只保存在被 `.gitignore` 忽略的 `local/` 文件里**，不要写入本公开仓库；且不要把社区主页 ID 当作 `uniqueCode`。

---

## 第 1～7 天试运行记录

每天花 1 分钟在本地私有副本记录（仓库提供空白模板 `knowledge/reviews/trial-7day.md`）：
- 有无漏掉重大官方事件？
- 有无重复推送或旧闻混入？
- 推送中真正有价值的比例是否达到 **80%**？
- 是否存在未证实消息被当成事实？

> 如果你希望把**个人复盘记录、私有交易员档案**长期提交到 Git，建议在 GitHub **另建一个 Private 仓库**（或将本仓库改为 Private）。
