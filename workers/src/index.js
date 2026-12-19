/**
 * Phase 2 minimal Cloudflare Worker skeleton (NOT deployed by default).
 * Constraints:
 * - Free tier CPU limit is 10ms per invocation; keep work strictly lightweight.
 * - Never treat empty OKX responses, hidden fields, or errors as "position closed".
 * - Skip OKX polling entirely unless a verified OKX_UNIQUE_CODE secret is supplied.
 */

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
      const rows = Array.isArray(payload?.data) ? payload.data : null;

      if (!rows || rows.length === 0) {
        // CRITICAL: empty or missing rows MUST be treated as uncertain, NEVER as "all closed".
        await recordHealth(
          env,
          "okx_public_subpositions",
          true,
          "empty_or_missing_rows_status_uncertain",
          now
        );
      } else {
        await recordHealth(env, "okx_public_subpositions", true, `rows=${rows.length}`, now);
        if (!dryRun && env.NOTIFY_WEBHOOK_URL) {
          // Implement diff comparison against previous D1 snapshot before notifying.
        }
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
