/**
 * Self-healing Cloudflare Workers Cron Watchdog for haloerkay/personal_analysis.
 *
 * Uses a SINGLE Cron Trigger (`5,20,35,50 * * * *`) — well within Cloudflare Free limits —
 * to bypass GitHub Actions' best-effort `on.schedule` delays/drops:
 *   1) Market snapshot (`market-hourly.yml`): 24/7 whenever `market.json` is >= 50 min old (0 AI tokens)
 *   2) Morning / Evening brief + Feishu (`public-brief.yml`, send_feishu=true):
 *        07:20 - 11:29 CST -> YYYY-MM-DD-am
 *        19:50 - 23:29 CST -> YYYY-MM-DD-pm
 *      Mirrors scripts/slots.py's pre-dawn misfire check (sent.hour < 7 for -am slot).
 *   3) Hourly web-only refresh (`public-brief.yml`, send_feishu=false):
 *        07:20 - 23:30 CST whenever `last-pages-build.txt` is >= 55 min old (never touches Feishu)
 *
 * Required Worker Secrets (NEVER commit plaintext tokens or webhooks):
 *   - GH_DISPATCH_TOKEN: Fine-grained PAT scoped ONLY to target repo with Actions: Read and write
 *
 * Optional Worker Secrets:
 *   - FEISHU_WEBHOOK: Only used for critical dispatch failure (e.g. expired PAT) or >3h stale alerts
 *
 * Required Worker Vars:
 *   - GITHUB_REPO: e.g. "haloerkay/personal_analysis"
 *   - GITHUB_REF:  e.g. "main"
 */

const MARKET_WORKFLOW = "market-hourly.yml";
const BRIEF_WORKFLOW = "public-brief.yml";
const MARKET_STALE_MINUTES = 50;
const MARKET_ALERT_MINUTES = 180;
const WEB_STALE_MINUTES = 55;
const MARKET_RETRY_BACKOFF_MINUTES = 15;
const BRIEF_RETRY_BACKOFF_MINUTES = 25;
const CST_OFFSET_MS = 8 * 60 * 60 * 1000;

export function getCstParts(nowMs = Date.now()) {
  const cst = new Date(nowMs + CST_OFFSET_MS);
  const year = cst.getUTCFullYear();
  const month = String(cst.getUTCMonth() + 1).padStart(2, "0");
  const day = String(cst.getUTCDate()).padStart(2, "0");
  const hour = cst.getUTCHours();
  const minute = cst.getUTCMinutes();
  return {
    date: `${year}-${month}-${day}`,
    hour,
    minute,
    totalMinutes: hour * 60 + minute,
    display: `${year}-${month}-${day} ${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")} CST`,
  };
}

/**
 * Brief + Feishu delivery windows (Asia/Shanghai):
 *   - Morning brief: 07:20 - 11:29 CST -> slot YYYY-MM-DD-am
 *   - Evening brief: 19:50 - 23:29 CST -> slot YYYY-MM-DD-pm
 */
export function resolveExpectedBriefSlot(nowMs = Date.now()) {
  const cst = getCstParts(nowMs);
  if (cst.totalMinutes >= 7 * 60 + 20 && cst.totalMinutes < 11 * 60 + 30) {
    return `${cst.date}-am`;
  }
  if (cst.totalMinutes >= 19 * 60 + 50 && cst.totalMinutes < 23 * 60 + 30) {
    return `${cst.date}-pm`;
  }
  return null;
}

/**
 * Hourly web-only refresh active window (Asia/Shanghai): 07:20 - 23:30 CST inclusive.
 */
export function isWebRefreshWindow(nowMs = Date.now()) {
  const cst = getCstParts(nowMs);
  return cst.totalMinutes >= 7 * 60 + 20 && cst.totalMinutes <= 23 * 60 + 30;
}

/**
 * Mirror scripts/slots.py: treat a pre-dawn (hour < 7 CST) push claiming today's -am slot as undelivered.
 */
export function isBriefSlotDelivered(expectedSlot, lastSlotRaw, lastPushRaw) {
  const lastSlot = (lastSlotRaw || "").trim();
  if (!expectedSlot || lastSlot !== expectedSlot) return false;
  const stamp = (lastPushRaw || "").trim();
  if (expectedSlot.endsWith("-am") && /^\d{1,11}$/.test(stamp)) {
    const sentParts = getCstParts(Number(stamp) * 1000);
    if (sentParts.hour < 7) return false;
  }
  return true;
}

export function parseMarketAgeMinutes(updatedStr, nowMs = Date.now()) {
  if (!updatedStr || typeof updatedStr !== "string") return null;
  const trimmed = updatedStr.trim();
  let ms = NaN;
  if (/^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}/.test(trimmed)) {
    ms = Date.parse(trimmed.slice(0, 16).replace(" ", "T") + ":00+08:00");
  } else {
    ms = Date.parse(trimmed);
  }
  if (Number.isNaN(ms)) return null;
  return Math.max(0, Math.floor((nowMs - ms) / 60000));
}

export function parseUnixStampAgeMinutes(rawStamp, nowMs = Date.now()) {
  const trimmed = (rawStamp || "").trim();
  if (!/^\d{1,12}$/.test(trimmed)) return null;
  const ms = Number(trimmed) * 1000;
  if (!Number.isFinite(ms)) return null;
  return Math.max(0, Math.floor((nowMs - ms) / 60000));
}

function ghHeaders(token, accept = "application/vnd.github+json") {
  const headers = {
    Accept: accept,
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "personal-analysis-cron-watchdog/2.1",
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

async function fetchWithRetry(url, init, fetchImpl = fetch, retries = 2) {
  let lastErr = null;
  for (let i = 0; i <= retries; i += 1) {
    try {
      const resp = await fetchImpl(url, init);
      if (resp.status >= 500 && i < retries) {
        await new Promise((r) => setTimeout(r, 1000 * (i + 1)));
        continue;
      }
      return resp;
    } catch (err) {
      lastErr = err;
      if (i < retries) {
        await new Promise((r) => setTimeout(r, 1000 * (i + 1)));
      }
    }
  }
  throw lastErr || new Error(`Request failed: ${url}`);
}

export async function readPulseDataFile(repo, path, token, fetchImpl = fetch) {
  const apiUrl = `https://api.github.com/repos/${repo}/contents/${path}?ref=pulse-data`;
  const resp = await fetchWithRetry(
    apiUrl,
    { headers: ghHeaders(token, "application/vnd.github.raw+json") },
    fetchImpl,
    1
  );
  if (resp.status === 404) return null;
  if (!resp.ok) {
    throw new Error(`Failed reading pulse-data/${path}: HTTP ${resp.status}`);
  }
  return resp.text();
}

export async function getRecentRuns(repo, workflow, token, fetchImpl = fetch) {
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/runs?per_page=3`;
  const resp = await fetchWithRetry(url, { headers: ghHeaders(token) }, fetchImpl, 1);
  if (!resp.ok) {
    throw new Error(`Failed listing runs for ${workflow}: HTTP ${resp.status}`);
  }
  const data = await resp.json();
  return Array.isArray(data?.workflow_runs) ? data.workflow_runs : [];
}

export function shouldBackoffFromRuns(runs, backoffMinutes, nowMs = Date.now()) {
  for (const run of runs) {
    if (run.status === "queued" || run.status === "in_progress" || run.status === "waiting") {
      return { skip: true, reason: `active_run:${run.id}:${run.status}` };
    }
  }
  const latest = runs[0];
  if (latest?.created_at) {
    const createdMs = Date.parse(latest.created_at);
    if (!Number.isNaN(createdMs) && (nowMs - createdMs) < backoffMinutes * 60000) {
      return { skip: true, reason: `recent_run:${latest.id}:${latest.conclusion || latest.status}` };
    }
  }
  return { skip: false, reason: "" };
}

export async function dispatchWorkflow(env, target, fetchImpl = fetch) {
  const repo = (env.GITHUB_REPO || "").trim();
  const ref = (env.GITHUB_REF || "main").trim();
  const token = (env.GH_DISPATCH_TOKEN || "").trim();
  if (!repo || !repo.includes("/") || !token) {
    throw new Error("Missing GITHUB_REPO or GH_DISPATCH_TOKEN configuration.");
  }

  const url = `https://api.github.com/repos/${repo}/actions/workflows/${target.workflow}/dispatches`;
  const payload = target.inputs ? { ref, inputs: target.inputs } : { ref };
  const resp = await fetchWithRetry(
    url,
    {
      method: "POST",
      headers: {
        ...ghHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    },
    fetchImpl,
    2
  );

  if (![200, 204].includes(resp.status)) {
    const body = await resp.text().catch(() => "");
    throw new Error(`GitHub dispatch ${target.workflow} failed: HTTP ${resp.status} ${body.slice(0, 200)}`);
  }
  return { ok: true, workflow: target.workflow, status: resp.status };
}

export async function sendFeishuAlert(env, text, fetchImpl = fetch) {
  const hook = (env.FEISHU_WEBHOOK || "").trim();
  if (!hook || !/^https:\/\/open\.feishu\.cn\/open-apis\/bot\/v2\/hook\/[a-zA-Z0-9-]+$/.test(hook)) {
    return false;
  }
  const resp = await fetchImpl(hook, {
    method: "POST",
    headers: { "Content-Type": "application/json; charset=utf-8" },
    body: JSON.stringify({
      msg_type: "text",
      content: { text: `科技简报 · 脉动情报外部定时器告警\n${text}` },
    }),
  });
  return resp.ok;
}

export async function runWatchdog(env, options = {}) {
  const nowMs = options.nowMs ?? Date.now();
  const fetchImpl = options.fetchImpl ?? fetch;
  const repo = (env.GITHUB_REPO || "").trim();
  const token = (env.GH_DISPATCH_TOKEN || "").trim();
  if (!repo || !repo.includes("/") || !token) {
    throw new Error("Missing GITHUB_REPO or GH_DISPATCH_TOKEN configuration.");
  }

  const actions = [];
  const errors = [];

  // 1) Hourly market snapshot watchdog (24/7, 0 AI tokens, does not redeploy Pages)
  try {
    const rawMarket = await readPulseDataFile(repo, "market.json", token, fetchImpl);
    let marketAge = null;
    if (rawMarket) {
      try {
        const parsed = JSON.parse(rawMarket);
        marketAge = parseMarketAgeMinutes(parsed.updated, nowMs);
      } catch {
        marketAge = null;
      }
    }
    if (marketAge === null || marketAge >= MARKET_STALE_MINUTES) {
      const runs = await getRecentRuns(repo, MARKET_WORKFLOW, token, fetchImpl);
      const guard = shouldBackoffFromRuns(runs, MARKET_RETRY_BACKOFF_MINUTES, nowMs);
      if (guard.skip) {
        actions.push({ workflow: MARKET_WORKFLOW, dispatched: false, reason: guard.reason, marketAge });
      } else {
        await dispatchWorkflow(env, { workflow: MARKET_WORKFLOW }, fetchImpl);
        actions.push({ workflow: MARKET_WORKFLOW, dispatched: true, marketAge });
      }
      if (marketAge !== null && marketAge >= MARKET_ALERT_MINUTES && getCstParts(nowMs).minute < 15) {
        await sendFeishuAlert(
          env,
          `行情快照已滞后约 ${Math.round(marketAge / 60)} 小时，已尝试自动补跑 ${MARKET_WORKFLOW}。请检查 GitHub Actions 状态。`,
          fetchImpl
        ).catch(() => {});
      }
    } else {
      actions.push({ workflow: MARKET_WORKFLOW, dispatched: false, reason: "fresh", marketAge });
    }
  } catch (err) {
    errors.push(`${MARKET_WORKFLOW}: ${err.message}`);
  }

  // 2) Morning / Evening brief + Feishu slot watchdog (highest priority inside brief windows)
  let briefHandled = false;
  let cachedBriefRuns = null;
  const loadBriefRuns = async () => {
    if (cachedBriefRuns === null) {
      cachedBriefRuns = await getRecentRuns(repo, BRIEF_WORKFLOW, token, fetchImpl);
    }
    return cachedBriefRuns;
  };

  const expectedSlot = String(env.FEISHU_ENABLED).toLowerCase() === "false" ? null : resolveExpectedBriefSlot(nowMs);
  if (expectedSlot) {
    try {
      const rawSlot = await readPulseDataFile(repo, "last-feishu-slot.txt", token, fetchImpl);
      const rawPush = expectedSlot.endsWith("-am")
        ? await readPulseDataFile(repo, "last-feishu-push.txt", token, fetchImpl)
        : null;
      if (isBriefSlotDelivered(expectedSlot, rawSlot, rawPush)) {
        actions.push({ workflow: BRIEF_WORKFLOW, mode: "feishu", dispatched: false, reason: `slot_done:${expectedSlot}` });
      } else {
        const runs = await loadBriefRuns();
        const guard = shouldBackoffFromRuns(runs, BRIEF_RETRY_BACKOFF_MINUTES, nowMs);
        briefHandled = true;
        if (guard.skip) {
          actions.push({ workflow: BRIEF_WORKFLOW, mode: "feishu", dispatched: false, reason: guard.reason, expectedSlot });
        } else {
          await dispatchWorkflow(
            env,
            {
              workflow: BRIEF_WORKFLOW,
              inputs: {
                expected_issue: expectedSlot,
                send_feishu: "true",
                skip_if_pushed_recently: "true",
              },
            },
            fetchImpl
          );
          actions.push({ workflow: BRIEF_WORKFLOW, mode: "feishu", dispatched: true, expectedSlot });
        }
      }
    } catch (err) {
      errors.push(`${BRIEF_WORKFLOW}(feishu): ${err.message}`);
      briefHandled = true;
    }
  } else {
    actions.push({ workflow: BRIEF_WORKFLOW, mode: "feishu", dispatched: false, reason: "outside_window" });
  }

  // 3) Hourly web-only refresh (07:20 - 23:30 CST, never sends Feishu or modifies push markers)
  if (!briefHandled) {
    if (isWebRefreshWindow(nowMs)) {
      try {
        const rawPages = await readPulseDataFile(repo, "last-pages-build.txt", token, fetchImpl);
        const pagesAge = parseUnixStampAgeMinutes(rawPages, nowMs);
        if (pagesAge === null || pagesAge >= WEB_STALE_MINUTES) {
          const runs = await loadBriefRuns();
          const guard = shouldBackoffFromRuns(runs, BRIEF_RETRY_BACKOFF_MINUTES, nowMs);
          if (guard.skip) {
            actions.push({ workflow: BRIEF_WORKFLOW, mode: "web_hourly", dispatched: false, reason: guard.reason, pagesAge });
          } else {
            await dispatchWorkflow(
              env,
              {
                workflow: BRIEF_WORKFLOW,
                inputs: {
                  expected_issue: "hourly",
                  send_feishu: "false",
                  skip_if_pushed_recently: "false",
                },
              },
              fetchImpl
            );
            actions.push({ workflow: BRIEF_WORKFLOW, mode: "web_hourly", dispatched: true, pagesAge });
          }
        } else {
          actions.push({ workflow: BRIEF_WORKFLOW, mode: "web_hourly", dispatched: false, reason: "fresh", pagesAge });
        }
      } catch (err) {
        errors.push(`${BRIEF_WORKFLOW}(web_hourly): ${err.message}`);
      }
    } else {
      actions.push({ workflow: BRIEF_WORKFLOW, mode: "web_hourly", dispatched: false, reason: "overnight_sleep" });
    }
  }

  if (errors.length) {
    const authIssue = errors.some((e) => /HTTP 401|HTTP 403/.test(e));
    if (authIssue || getCstParts(nowMs).minute < 15) {
      await sendFeishuAlert(
        env,
        `${errors.join("\n")}${authIssue ? "\n可能原因：GH_DISPATCH_TOKEN 已过期或缺少 Actions: Read and write 权限。" : ""}`,
        fetchImpl
      ).catch(() => {});
    }
  }

  return { ok: errors.length === 0, cst: getCstParts(nowMs).display, actions, errors };
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === "/health") {
      return Response.json({
        ok: true,
        configured: Boolean(env.GITHUB_REPO && env.GH_DISPATCH_TOKEN),
        alertConfigured: Boolean(env.FEISHU_WEBHOOK),
        repo: env.GITHUB_REPO || null,
        cstNow: getCstParts().display,
        expectedSlot: resolveExpectedBriefSlot(),
        webRefreshActive: isWebRefreshWindow(),
        note: "Self-healing cron watchdog (market 24/7, web hourly 07:20-23:30 CST, Feishu AM/PM only).",
      });
    }
    return new Response("Not Found", { status: 404 });
  },

  async scheduled(_controller, env, ctx) {
    const work = runWatchdog(env).then((res) => {
      console.log(JSON.stringify(res));
    });
    ctx.waitUntil(work);
  },
};
