/**
 * Google Apps Script 自愈定时监控器（无需服务器、无需新注册账号，直接用现有 Google 账号免费运行）。
 *
 * 调度策略（每 5 分钟巡检一次）：
 *   1) 行情与链上快照（market-hourly.yml）：全天 24/7，满 30 分钟未更新自动补跑（0 AI Token，不重部署网页）
 *   2) 早报 / 晚报 + 飞书推送（public-brief.yml，send_feishu=true）：
 *        北京时间 07:20–11:29 -> YYYY-MM-DD-am（含凌晨误标防御，与 scripts/slots.py 一致）
 *        北京时间 19:50–23:29 -> YYYY-MM-DD-pm
 *   3) 网页每小时更新（public-brief.yml，send_feishu=false）：
 *        全天，若 last-pages-build.txt 满 55 分钟未更新则自动刷新网页（绝不发飞书、不改推送锁）
 *
 * 安装步骤（约 3 分钟）：
 * 1. 打开 https://script.google.com/ -> 新建项目（命名：pulse-cron-watchdog）
 * 2. 完整粘贴本文件内容并保存
 * 3. 左侧「项目设置」->「脚本属性」添加：
 *      - GITHUB_REPO       = haloerkay/personal_analysis
 *      - GITHUB_REF        = main
 *      - GH_DISPATCH_TOKEN = 你的 GitHub Fine-grained PAT（仅授予 personal_analysis 的 Actions: Read and write）
 *      - FEISHU_WEBHOOK    = （可选）仅在 token 过期或行情滞后超过 3 小时时发异常提醒
 * 4. 在顶部函数下拉框选 installTriggers -> 点「运行」并按提示授权一次（允许脚本访问外部 URL 与管理触发器）
 * 5. 可选：选 status -> 点「运行」查看当前北京时间和判定结果
 */

const MARKET_WORKFLOW = "market-hourly.yml";
const BRIEF_WORKFLOW = "public-brief.yml";
const MARKET_STALE_MINUTES = 30;
const MARKET_ALERT_MINUTES = 180;
const WEB_STALE_MINUTES = 55;
const MARKET_RETRY_BACKOFF_MINUTES = 15;
const BRIEF_RETRY_BACKOFF_MINUTES = 15;
const CST_OFFSET_MS = 8 * 60 * 60 * 1000;

function getConfig_() {
  const props = PropertiesService.getScriptProperties();
  return {
    pushEnabled: (props.getProperty("FEISHU_ENABLED") || "true").toLowerCase() !== "false",
    repo: (props.getProperty("GITHUB_REPO") || "haloerkay/personal_analysis").trim(),
    ref: (props.getProperty("GITHUB_REF") || "main").trim(),
    token: (props.getProperty("GH_DISPATCH_TOKEN") || "").trim(),
    webhook: (props.getProperty("FEISHU_WEBHOOK") || "").trim(),
  };
}

function getCstParts_(nowMs) {
  const cst = new Date(nowMs + CST_OFFSET_MS);
  const year = cst.getUTCFullYear();
  const month = String(cst.getUTCMonth() + 1).padStart(2, "0");
  const day = String(cst.getUTCDate()).padStart(2, "0");
  const hour = cst.getUTCHours();
  const minute = cst.getUTCMinutes();
  return {
    date: `${year}-${month}-${day}`,
    hour: hour,
    minute: minute,
    totalMinutes: hour * 60 + minute,
    display: `${year}-${month}-${day} ${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")} CST`,
  };
}

function resolveExpectedSlot_(nowMs) {
  const cst = getCstParts_(nowMs);
  if (cst.totalMinutes >= 7 * 60 + 20 && cst.totalMinutes < 11 * 60 + 30) {
    return cst.date + "-am";
  }
  if (cst.totalMinutes >= 19 * 60 + 50 && cst.totalMinutes < 23 * 60 + 30) {
    return cst.date + "-pm";
  }
  return null;
}

function isBriefSlotDelivered_(expectedSlot, lastSlotRaw, lastPushRaw) {
  const lastSlot = (lastSlotRaw || "").trim();
  if (!expectedSlot || lastSlot !== expectedSlot) return false;
  const stamp = (lastPushRaw || "").trim();
  if (expectedSlot.endsWith("-am") && /^\d{1,11}$/.test(stamp)) {
    const sentParts = getCstParts_(Number(stamp) * 1000);
    if (sentParts.hour < 7) return false;
  }
  return true;
}

function parseMarketAgeMinutes_(updatedStr, nowMs) {
  if (!updatedStr || typeof updatedStr !== "string") return null;
  const trimmed = updatedStr.trim();
  const iso = /^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}/.test(trimmed)
    ? trimmed.slice(0, 16).replace(" ", "T") + ":00+08:00"
    : trimmed;
  const ms = Date.parse(iso);
  if (isNaN(ms)) return null;
  return Math.max(0, Math.floor((nowMs - ms) / 60000));
}

function parseUnixStampAgeMinutes_(rawStamp, nowMs) {
  const trimmed = (rawStamp || "").trim();
  if (!/^\d{1,12}$/.test(trimmed)) return null;
  const ms = Number(trimmed) * 1000;
  if (!isFinite(ms)) return null;
  return Math.max(0, Math.floor((nowMs - ms) / 60000));
}

function ghHeaders_(token, accept) {
  const headers = {
    Accept: accept || "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "personal-analysis-gas-watchdog/1.1",
  };
  if (token) headers.Authorization = "Bearer " + token;
  return headers;
}

function readPulseDataFile_(cfg, path) {
  const url = "https://api.github.com/repos/" + cfg.repo + "/contents/" + path + "?ref=pulse-data";
  const resp = UrlFetchApp.fetch(url, {
    method: "get",
    headers: ghHeaders_(cfg.token, "application/vnd.github.raw+json"),
    muteHttpExceptions: true,
  });
  const code = resp.getResponseCode();
  if (code === 404) return null;
  if (code !== 200) throw new Error("Read pulse-data/" + path + " HTTP " + code);
  return resp.getContentText("UTF-8");
}

function getRecentRuns_(cfg, workflow) {
  const url = "https://api.github.com/repos/" + cfg.repo + "/actions/workflows/" + workflow + "/runs?per_page=3";
  const resp = UrlFetchApp.fetch(url, {
    method: "get",
    headers: ghHeaders_(cfg.token),
    muteHttpExceptions: true,
  });
  const code = resp.getResponseCode();
  if (code !== 200) throw new Error("List runs " + workflow + " HTTP " + code);
  const data = JSON.parse(resp.getContentText("UTF-8"));
  return Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
}

function shouldBackoff_(runs, backoffMinutes, nowMs) {
  for (let i = 0; i < runs.length; i++) {
    const r = runs[i];
    if (r.status === "queued" || r.status === "in_progress" || r.status === "waiting") {
      return "active_run:" + r.id + ":" + r.status;
    }
  }
  if (runs.length > 0 && runs[0].created_at) {
    const ms = Date.parse(runs[0].created_at);
    if (!isNaN(ms) && nowMs - ms < backoffMinutes * 60000) {
      return "recent_run:" + runs[0].id;
    }
  }
  return "";
}

function dispatchWorkflow_(cfg, workflow, inputs) {
  const url = "https://api.github.com/repos/" + cfg.repo + "/actions/workflows/" + workflow + "/dispatches";
  const payload = inputs ? { ref: cfg.ref, inputs: inputs } : { ref: cfg.ref };
  let lastCode = 0;
  let lastBody = "";
  for (let attempt = 0; attempt < 2; attempt++) {
    const resp = UrlFetchApp.fetch(url, {
      method: "post",
      contentType: "application/json",
      headers: ghHeaders_(cfg.token),
      payload: JSON.stringify(payload),
      muteHttpExceptions: true,
    });
    lastCode = resp.getResponseCode();
    if (lastCode === 204 || lastCode === 200) return;
    lastBody = resp.getContentText("UTF-8").slice(0, 200);
    if (lastCode < 500) break;
    Utilities.sleep(1500);
  }
  throw new Error("Dispatch " + workflow + " HTTP " + lastCode + " " + lastBody);
}

function sendAlert_(cfg, msg) {
  if (!cfg.webhook || !/^https:\/\/open\.feishu\.cn\/open-apis\/bot\/v2\/hook\/[a-zA-Z0-9-]+$/.test(cfg.webhook)) {
    return;
  }
  UrlFetchApp.fetch(cfg.webhook, {
    method: "post",
    contentType: "application/json; charset=utf-8",
    payload: JSON.stringify({
      msg_type: "text",
      content: { text: "科技简报 · 脉动情报外部定时器告警\n" + msg },
    }),
    muteHttpExceptions: true,
  });
}

function checkAndDispatch() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return "already checking";
  try {
    return runChecks_();
  } finally {
    lock.releaseLock();
  }
}

function runChecks_() {
  const cfg = getConfig_();
  if (!cfg.repo || !cfg.token) {
    throw new Error("请在「脚本属性」中设置 GITHUB_REPO 和 GH_DISPATCH_TOKEN。");
  }
  const nowMs = Date.now();
  const cst = getCstParts_(nowMs);
  const actions = [];
  const errors = [];

  // 1) 行情快照（24/7，满 30 分钟自动补跑）
  try {
    const rawMarket = readPulseDataFile_(cfg, "market.json");
    let marketAge = null;
    if (rawMarket) {
      const parsed = JSON.parse(rawMarket);
      marketAge = parseMarketAgeMinutes_(parsed.updated, nowMs);
    }
    if (marketAge === null || marketAge >= MARKET_STALE_MINUTES) {
      const reason = shouldBackoff_(getRecentRuns_(cfg, MARKET_WORKFLOW), MARKET_RETRY_BACKOFF_MINUTES, nowMs);
      if (reason) {
        actions.push(MARKET_WORKFLOW + ":skip(" + reason + ")");
      } else {
        dispatchWorkflow_(cfg, MARKET_WORKFLOW, null);
        actions.push(MARKET_WORKFLOW + ":dispatched(age=" + marketAge + "m)");
      }
      if (marketAge !== null && marketAge >= MARKET_ALERT_MINUTES && cst.minute < 15) {
        sendAlert_(cfg, "行情快照已滞后约 " + Math.round(marketAge / 60) + " 小时，已尝试补跑 " + MARKET_WORKFLOW + "。");
      }
    } else {
      actions.push(MARKET_WORKFLOW + ":fresh(" + marketAge + "m)");
    }
  } catch (err) {
    errors.push(MARKET_WORKFLOW + ": " + err.message);
  }

  // 2) 早晚报 + 飞书推送（优先）
  let briefHandled = false;
  let cachedBriefRuns = null;
  function loadBriefRuns_() {
    if (cachedBriefRuns === null) {
      cachedBriefRuns = getRecentRuns_(cfg, BRIEF_WORKFLOW);
    }
    return cachedBriefRuns;
  }

  const slot = cfg.pushEnabled ? resolveExpectedSlot_(nowMs) : null;
  if (slot) {
    try {
      const rawSlot = readPulseDataFile_(cfg, "last-feishu-slot.txt");
      const rawPush = slot.endsWith("-am") ? readPulseDataFile_(cfg, "last-feishu-push.txt") : null;
      if (isBriefSlotDelivered_(slot, rawSlot, rawPush)) {
        actions.push(BRIEF_WORKFLOW + ":slot_done(" + slot + ")");
      } else {
        briefHandled = true;
        const reason = shouldBackoff_(loadBriefRuns_(), 5, nowMs);
        if (reason) {
          actions.push(BRIEF_WORKFLOW + ":feishu_skip(" + reason + ")");
        } else {
          dispatchWorkflow_(cfg, BRIEF_WORKFLOW, {
            expected_issue: slot,
            send_feishu: "true",
            skip_if_pushed_recently: "true",
          });
          actions.push(BRIEF_WORKFLOW + ":feishu_dispatched(" + slot + ")");
        }
      }
    } catch (err) {
      errors.push(BRIEF_WORKFLOW + "(feishu): " + err.message);
      briefHandled = true;
    }
  } else {
    actions.push(BRIEF_WORKFLOW + ":feishu_outside_window");
  }

  // 3) 网页每小时更新（全天，绝不推送飞书）
  if (!briefHandled) {
    try {
      const rawPages = readPulseDataFile_(cfg, "last-pages-build.txt");
      const pagesAge = parseUnixStampAgeMinutes_(rawPages, nowMs);
      if (pagesAge === null || pagesAge >= WEB_STALE_MINUTES) {
        const reason = shouldBackoff_(loadBriefRuns_(), BRIEF_RETRY_BACKOFF_MINUTES, nowMs);
        if (reason) {
          actions.push(BRIEF_WORKFLOW + ":web_skip(" + reason + ",age=" + pagesAge + "m)");
        } else {
          dispatchWorkflow_(cfg, BRIEF_WORKFLOW, {
            expected_issue: "hourly",
            send_feishu: "false",
            skip_if_pushed_recently: "false",
          });
          actions.push(BRIEF_WORKFLOW + ":web_dispatched(age=" + pagesAge + "m)");
        }
      } else {
        actions.push(BRIEF_WORKFLOW + ":web_fresh(" + pagesAge + "m)");
      }
    } catch (err) {
      errors.push(BRIEF_WORKFLOW + "(web_hourly): " + err.message);
    }
  }

  if (errors.length > 0) {
    const authIssue = errors.some(function (e) { return /HTTP 401|HTTP 403/.test(e); });
    if (authIssue || cst.minute < 15) {
      sendAlert_(cfg, errors.join("\n") + (authIssue ? "\n可能原因：GH_DISPATCH_TOKEN 已过期或缺少 Actions 写权限。" : ""));
    }
  }

  const summary = cst.display + " | " + actions.join(", ") + (errors.length ? " | ERRORS: " + errors.join("; ") : "");
  Logger.log(summary);
  if (errors.length) throw new Error("检查失败，请查看执行日志");
  return summary;
}

function status() {
  const cfg = getConfig_();
  const nowMs = Date.now();
  const rawMarket = readPulseDataFile_(cfg, "market.json");
  const marketUpdated = rawMarket ? JSON.parse(rawMarket).updated : "missing";
  const lastSlot = (readPulseDataFile_(cfg, "last-feishu-slot.txt") || "").trim() || "none";
  const rawPages = readPulseDataFile_(cfg, "last-pages-build.txt");
  const info = {
    cstNow: getCstParts_(nowMs).display,
    expectedSlot: resolveExpectedSlot_(nowMs),
    webRefreshActive: true,
    marketUpdated: marketUpdated,
    marketAgeMin: parseMarketAgeMinutes_(marketUpdated, nowMs),
    lastPagesBuildAgeMin: parseUnixStampAgeMinutes_(rawPages, nowMs),
    lastFeishuSlot: lastSlot,
  };
  Logger.log(JSON.stringify(info, null, 2));
  return info;
}

function installTriggers() {
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const old = ScriptApp.getProjectTriggers().filter(function (t) {
      return t.getHandlerFunction() === "checkAndDispatch" &&
             t.getEventType() === ScriptApp.EventType.CLOCK;
    });
    ScriptApp.newTrigger("checkAndDispatch").timeBased().everyMinutes(5).create();
    old.forEach(function (t) { ScriptApp.deleteTrigger(t); });
    Logger.log("已安装每 5 分钟巡检，全天检查网页与行情。");
  } finally {
    lock.releaseLock();
  }
}

// Run manually to verify workflow write access without a report, AI or group message.
function verifyDispatch() {
  const cfg = getConfig_();
  if (!cfg.token) throw new Error("缺少 GH_DISPATCH_TOKEN");
  const reason = shouldBackoff_(getRecentRuns_(cfg, BRIEF_WORKFLOW), 0, Date.now());
  if (reason) throw new Error("已有简报任务运行，请稍后验证。");
  dispatchWorkflow_(cfg, BRIEF_WORKFLOW, {
    expected_issue: "probe-web-check",
    send_feishu: "false",
    skip_if_pushed_recently: "false"
  });
  Logger.log("GitHub 已接受调度验证请求。此任务只检查连接，不发布、不发飞书。");
}
