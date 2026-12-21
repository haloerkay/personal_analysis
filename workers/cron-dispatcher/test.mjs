import assert from "node:assert/strict";
import {
  getCstParts,
  isBriefSlotDelivered,
  isWebRefreshWindow,
  parseMarketAgeMinutes,
  parseUnixStampAgeMinutes,
  resolveExpectedBriefSlot,
  runWatchdog,
  shouldBackoffFromRuns,
} from "./src/index.js";

const env = {
  GITHUB_REPO: "haloerkay/personal_analysis",
  GITHUB_REF: "main",
  GH_DISPATCH_TOKEN: "ghp_test_token_not_real",
};

// 1. CST slot windows & active web refresh window (07:20 - 23:30 CST)
assert.equal(getCstParts(Date.parse("2026-12-19T23:20:00Z")).date, "2026-12-20");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-19T23:19:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-19T23:20:00Z")), "2026-12-20-am");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T03:29:00Z")), "2026-12-20-am");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T03:30:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T11:49:00Z")), null);
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T11:50:00Z")), "2026-12-20-pm");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T15:29:00Z")), "2026-12-20-pm");
assert.equal(resolveExpectedBriefSlot(Date.parse("2026-12-20T15:30:00Z")), null);

assert.equal(isWebRefreshWindow(Date.parse("2026-12-19T23:19:00Z")), false); // 07:19 CST
assert.equal(isWebRefreshWindow(Date.parse("2026-12-19T23:20:00Z")), true);  // 07:20 CST
assert.equal(isWebRefreshWindow(Date.parse("2026-12-20T08:00:00Z")), true);  // 16:00 CST
assert.equal(isWebRefreshWindow(Date.parse("2026-12-20T15:30:00Z")), true);  // 23:30 CST
assert.equal(isWebRefreshWindow(Date.parse("2026-12-20T15:31:00Z")), false); // 23:31 CST

// 2. Pre-dawn misfire check matches scripts/slots.py
const preDawn0006 = String(Math.floor(Date.parse("2026-12-19T16:06:18Z") / 1000)); // 2026-12-20 00:06 CST
const normalAm0725 = String(Math.floor(Date.parse("2026-12-19T23:25:00Z") / 1000)); // 2026-12-20 07:25 CST
assert.equal(isBriefSlotDelivered("2026-12-20-am", "2026-12-20-am", preDawn0006), false);
assert.equal(isBriefSlotDelivered("2026-12-20-am", "2026-12-20-am", normalAm0725), true);
assert.equal(isBriefSlotDelivered("2026-12-20-pm", "2026-12-20-pm", null), true);

// 3. Age parsing
const nowMs = Date.parse("2026-12-20T11:50:00Z"); // 19:50 CST
assert.equal(parseMarketAgeMinutes("2026-12-20 19:00", nowMs), 50);
assert.equal(parseMarketAgeMinutes("2026-12-20 19:20", nowMs), 30);
assert.equal(parseUnixStampAgeMinutes(String(Math.floor((nowMs - 55 * 60000) / 1000)), nowMs), 55);
assert.equal(parseUnixStampAgeMinutes(String(Math.floor((nowMs - 30 * 60000) / 1000)), nowMs), 30);

// 4. Backoff logic
assert.equal(shouldBackoffFromRuns([{ id: 1, status: "in_progress" }], 25, nowMs).skip, true);
assert.equal(
  shouldBackoffFromRuns([{ id: 2, status: "completed", conclusion: "failure", created_at: "2026-12-20T11:35:00Z" }], 25, nowMs).skip,
  true
);
assert.equal(
  shouldBackoffFromRuns([{ id: 3, status: "completed", conclusion: "failure", created_at: "2026-12-20T11:20:00Z" }], 25, nowMs).skip,
  false
);

// 5. Missing evening brief dispatches Feishu push (and does NOT double-dispatch web_hourly on the same tick)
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
  assert.equal(dispatched[1].body.inputs.expected_issue, "2026-12-20-pm");
  assert.equal(dispatched[1].body.inputs.send_feishu, "true");
  assert.equal(dispatched[1].body.inputs.skip_if_pushed_recently, "true");
}

// 6. Afternoon (16:20 CST, outside brief push window) with stale last-pages-build.txt triggers web-only refresh (NO Feishu)
{
  const afternoonMs = Date.parse("2026-12-20T08:20:00Z"); // 16:20 CST
  const stalePages = String(Math.floor((afternoonMs - 65 * 60000) / 1000));
  const dispatched = [];
  const fakeFetch = async (url, init = {}) => {
    if (url.includes("/contents/market.json")) {
      return new Response(JSON.stringify({ updated: "2026-12-20 16:00" }), { status: 200 });
    }
    if (url.includes("/contents/last-pages-build.txt")) {
      return new Response(stalePages + "\n", { status: 200 });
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
  const res = await runWatchdog(env, { nowMs: afternoonMs, fetchImpl: fakeFetch });
  assert.equal(res.ok, true);
  assert.equal(dispatched.length, 1);
  assert.ok(dispatched[0].url.includes("public-brief.yml/dispatches"));
  assert.equal(dispatched[0].body.inputs.expected_issue, "hourly");
  assert.equal(dispatched[0].body.inputs.send_feishu, "false");
  assert.equal(dispatched[0].body.inputs.skip_if_pushed_recently, "false");
}

// 7. Overnight (03:20 CST) skips web-only refresh even when last-pages-build.txt is stale
{
  const nightMs = Date.parse("2026-12-20T19:20:00Z"); // 03:20 CST
  const dispatched = [];
  const fakeFetch = async (url) => {
    if (url.includes("/contents/market.json")) {
      return new Response(JSON.stringify({ updated: "2026-12-21 03:00" }), { status: 200 });
    }
    if (url.includes("/dispatches")) {
      dispatched.push(url);
      return new Response(null, { status: 204 });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };
  const res = await runWatchdog(env, { nowMs: nightMs, fetchImpl: fakeFetch });
  assert.equal(res.ok, true);
  assert.equal(dispatched.length, 0);
}

// 8. Fresh market + delivered slot + fresh pages skips all dispatches
{
  const freshPages = String(Math.floor((nowMs - 20 * 60000) / 1000));
  const dispatched = [];
  const fakeFetch = async (url) => {
    if (url.includes("/contents/market.json")) {
      return new Response(JSON.stringify({ updated: "2026-12-20 19:20" }), { status: 200 });
    }
    if (url.includes("/contents/last-feishu-slot.txt")) {
      return new Response("2026-12-20-pm\n", { status: 200 });
    }
    if (url.includes("/contents/last-pages-build.txt")) {
      return new Response(freshPages + "\n", { status: 200 });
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

// 9. Auth error sends optional Feishu alert without throwing uncaught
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
