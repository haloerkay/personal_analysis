/**
 * Phase 2 minimal Cloudflare Worker skeleton (NOT deployed by default).
 * Constraints:
 * - Free tier CPU limit is 10ms per invocation; keep work strictly lightweight.
 * - Validate OKX payload.code === "0" AND Array.isArray(payload.data) before recording health success.
 * - Never treat empty OKX responses, hidden fields, or errors as "position closed".
 * - Skip OKX polling entirely unless a verified OKX_UNIQUE_CODE secret is supplied.
 */

export function evaluateOkxPayload(payload) {
  if (!payload || typeof payload !== "object") {
    return { ok: false, status: "invalid_payload", detail: "payload_not_object", rows: null };
  }
  if (payload.code !== "0") {
    const code = payload.code === undefined ? "missing" : String(payload.code);
    const msg = typeof payload.msg === "string" ? payload.msg : "";
    return { ok: false, status: "api_error", detail: `okx_code=${code}${msg ? ` msg=${msg}` : ""}`, rows: null };
  }
  if (!Array.isArray(payload.data)) {
    return { ok: false, status: "invalid_data", detail: "payload_data_not_array", rows: null };
  }
  if (payload.data.length === 0) {
    // CRITICAL: empty rows MUST be treated as uncertain, NEVER as "all closed".
    return { ok: true, status: "empty_uncertain", detail: "empty_rows_status_uncertain", rows: payload.data };
  }
  return { ok: true, status: "ok", detail: `rows=${payload.data.length}`, rows: payload.data };
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runCycle(env));
  },

  async fetch(request, env) {
    return new Response(
      JSON.stringify({
        ok: true,
        status: "skeleton_only",
        dry_run: env.DRY_RUN !== "false",
        note: "Phase 2 monitor skeleton; not deployed for production.",
      }),
      { headers: { "content-type": "application/json; charset=utf-8" } }
    );
  },
};

async function runCycle(env) {
  const now = new Date().toISOString();
  const dryRun = env.DRY_RUN !== "false";

  // 1) Optional OKX public copy-trading snapshot check (only when verified uniqueCode is configured).
  if (env.OKX_UNIQUE_CODE) {
    const instType = env.OKX_INST_TYPE || "SWAP";
    const url =
      `https://www.okx.com/api/v5/copytrading/public-current-subpositions` +
      `?instType=${encodeURIComponent(instType)}&uniqueCode=${encodeURIComponent(env.OKX_UNIQUE_CODE)}`;

    try {
      const resp = await fetch(url, { headers: { Accept: "application/json" } });
      if (!resp.ok) {
        await recordHealth(env, "okx_public_subpositions", false, `HTTP ${resp.status}`, now);
        return;
      }
      const payload = await resp.json();
      const verdict = evaluateOkxPayload(payload);
      await recordHealth(env, "okx_public_subpositions", verdict.ok, verdict.detail, now);

      if (verdict.ok && verdict.status === "ok" && !dryRun && env.NOTIFY_WEBHOOK_URL) {
        // Implement diff comparison against previous D1 snapshot before notifying.
      }
    } catch (err) {
      await recordHealth(env, "okx_public_subpositions", false, String(err), now);
    }
  } else {
    await recordHealth(env, "okx_public_subpositions", true, "skipped_unverified_unique_code", now);
  }
}

async function recordHealth(env, checkName, ok, detail, checkedAt) {
  if (!env.DB) return;
  await env.DB.prepare(
    "INSERT INTO health_logs (check_name, ok, detail, checked_at) VALUES (?, ?, ?, ?)"
  )
    .bind(checkName, ok ? 1 : 0, detail, checkedAt)
    .run();
}
