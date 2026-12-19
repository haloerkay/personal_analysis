import assert from "node:assert/strict";
import {
  getCstParts,
  parseMarketAgeMinutes,
  resolveExpectedBriefSlot,
  runWatchdog,
  shouldBackoffFromRuns,
} from "./src/index.js";

const env = {
  GITHUB_REPO: "haloerkay/personal_analysis",
  GITHUB_REF: "main",
  GH_DISPATCH_TOKEN: "ghp_test_token_not_real",
};

// 1. CST slot windows
assert.equal(getCstParts(Date.parse("2026-12-19T23:20:00Z")).date, "2026-12-20");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-19T23:19:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-19T23:20:00Z")), "2026-12-20-am");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T03:29:00Z")), "2026-12-20-am");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T03:30:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T11:49:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T11:50:00Z")), "2026-12-20-pm");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T15:29:00Z")), "2026-12-20-pm");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T15:30:00Z")), null);

// 2. Market age parsing
const nowMs = Date.parse("2026-12-20T11:50:00Z"); // 19:50 CST
assert.equal(parseMarketAgeMinutes("2026-12-20 19:00", nowMs), 50);
assert.equal(parseMarketAgeMinutes("2026-12-20 19:20", nowMs), 30);

// 3. Backoff logic
assert.equal(shouldBackoffFromRuns([{ id: 1, status: "in_progress" }], 30, nowMs).skip, true);
assert.equal(
  shouldBackoffFromRuns([{ id: 2, status: "completed", conclusion: "failure", created_at: "2026-12-20T11:30:00Z" }], 30, nowMs).skip,
  true
);
assert.equal(
  shouldBackoffFromRuns([{ id: 3, status: "completed", conclusion: "failure", created_at: "2026-12-20T11:00:00Z" }], 30, nowMs).skip,
  false
);

// 4. End-to-end watchdog: dispatches both stale market + missing evening slot
{
  const dispatched = [];
  const fakeFetch = async (url, init = {}) => {
    if (url.includes("/contents/market.json")) {
      return new Response(JSON.stringify({ updated: "2026-12-20 18:55" }), { status: 200 });
    }
    if (url.includes("/contents/last-feishu-slot.txt")) {
      return new Response("2026-12-20-am\n", { status: 200 });
    }
    if (url.includes("/runs?")) {
      return new Response(JSON.stringify({ workflow_runs: [] }), { status: 200 });
    }
    if (url.includes("/dispatches")) {
      dispatched.push({ url, body: JSON.parse(init.body) });
      return new Response(null, { status: 204 });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };
  const res = await runWatchdog(env, { nowMs, fetchImpl: fakeFetch });
  assert.equal(res.ok, true);
  assert.equal(dispatched.length, 2);
  assert.ok(dispatched[0].url.includes("market-hourly.yml/dispatches"));
  assert.ok(dispatched[1].url.includes("public-brief.yml/dispatches"));
  assert.equal(dispatched[1].body.inputs.send_feishu, "true");
  assert.equal(dispatched[1].body.inputs.skip_if_pushed_recently, "true");
}

// 5. End-to-end watchdog: skips both when market is fresh and slot is already done
{
  const dispatched = [];
  const fakeFetch = async (url) => {
    if (url.includes("/contents/market.json")) {
      return new Response(JSON.stringify({ updated: "2026-12-20 19:20" }), { status: 200 });
    }
    if (url.includes("/contents/last-feishu-slot.txt")) {
      return new Response("2026-12-20-pm\n", { status: 200 });
    }
    if (url.includes("/dispatches")) {
      dispatched.push(url);
      return new Response(null, { status: 204 });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };
  const res = await runWatchdog(env, { nowMs, fetchImpl: fakeFetch });
  assert.equal(res.ok, true);
  assert.equal(dispatched.length, 0);
}

// 6. Auth error sends optional Feishu alert without throwing uncaught
{
  const alerts = [];
  const fakeFetch = async (url, init = {}) => {
    if (url.includes("open.feishu.cn")) {
      alerts.push(JSON.parse(init.body).content.text);
      return new Response(JSON.stringify({ code: 0 }), { status: 200 });
    }
    return new Response("Bad credentials", { status: 401 });
  };
  const res = await runWatchdog(
    { ...env, FEISHU_WEBHOOK: "https://open.feishu.cn/open-apis/bot/v2/hook/test-mock-123" },
    { nowMs, fetchImpl: fakeFetch }
  );
  assert.equal(res.ok, false);
  assert.equal(alerts.length, 1);
  assert.ok(alerts[0].includes("科技简报"));
  assert.ok(alerts[0].includes("GH_DISPATCH_TOKEN"));
}

console.log("Cron watchdog tests passed.");
