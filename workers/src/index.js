/**
 * Read-only public position observer (NOT deployed by default).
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
        status: "observer",
        dry_run: env.DRY_RUN !== "false",
        note: "Read-only public data. No account access.",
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
      if (verdict.status !== "ok" || !env.DB || instType !== "SWAP") {
        await recordHealth(env, "okx_public_subpositions", false, verdict.status, now);
        return;
      }
      const snapshot = normalizePositions(verdict.rows, env.OKX_UNIQUE_CODE);
      if (!snapshot) {
        await recordHealth(env, "okx_public_subpositions", false, "partial_or_hidden", now);
        return;
      }
      const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(env.OKX_UNIQUE_CODE));
      const key = Array.from(new Uint8Array(hash), x=>x.toString(16).padStart(2,"0")).join("");
      const prev = await env.DB.prepare("SELECT snapshot_json, fetched_at FROM okx_public_snapshots WHERE unique_code_hash=? AND inst_type=? AND status='ok' ORDER BY fetched_at DESC LIMIT 1")
        .bind(key, instType).first();
      const fresh = prev && Date.parse(now)-Date.parse(prev.fetched_at)<15*60*1000;
      const changes = fresh ? diffPositions(JSON.parse(prev.snapshot_json), snapshot) : [];
      if (!dryRun && changes.length) {
        const endpoint = new URL(env.NOTIFY_WEBHOOK_URL);
        if (endpoint.origin !== "https://open.feishu.cn" || !endpoint.pathname.startsWith("/open-apis/bot/v2/hook/")) {
          throw new Error("invalid notification destination");
        }
        const text = ["科技简报 · 公开合约仓位变化", ...changes.slice(0,12),
          "仅反映两次公开快照的差异，缺失记录不能证明平仓。请在交易所核对。"].join("\n");
        const res = await fetch(endpoint, {method:"POST",redirect:"error",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({msg_type:"text",content:{text}})});
        if (!res.ok || String((await res.json()).code)!=="0") throw new Error("delivery unconfirmed");
      }
      const cutoff = new Date(Date.parse(now)-7*86400000).toISOString();
      await env.DB.batch([
        env.DB.prepare("INSERT INTO okx_public_snapshots (unique_code_hash,inst_type,status,snapshot_json,fetched_at) VALUES (?,?,?,?,?)")
          .bind(key,instType,"ok",JSON.stringify(snapshot),now),
        env.DB.prepare("DELETE FROM okx_public_snapshots WHERE fetched_at < ?").bind(cutoff),
        env.DB.prepare("DELETE FROM health_logs WHERE checked_at < ?").bind(cutoff)
      ]);
      await recordHealth(env, "okx_public_subpositions", true, "changes="+changes.length, now);
    } catch {
      await recordHealth(env, "okx_public_subpositions", false, "fetch_or_delivery_failed", now);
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

export function normalizePositions(rows, code) {
  if (!rows.length || rows.length>=100) return null;
  const positions = {};
  for (const row of rows) {
    if (!row || row.uniqueCode!==code || row.instType!=="SWAP" ||
        !/^[A-Z0-9-]+-SWAP$/.test(row.instId) || !/^\d+$/.test(row.subPosId) ||
        !["long","short","net"].includes(row.posSide) ||
        !Number.isFinite(Number(row.subPos)) || !Number(row.subPos) ||
        !Number.isFinite(Number(row.lever)) || Number(row.lever)<=0 || positions[row.subPosId]) return null;
    const side = row.posSide==="net" ? (Number(row.subPos)>0?"long":"short") : row.posSide;
    positions[row.subPosId] = {market:row.instId,side,qty:Math.abs(Number(row.subPos)),lever:Number(row.lever)};
  }
  return positions;
}

export function diffPositions(before, after) {
  const changes=[];
  for (const [id,p] of Object.entries(after)) {
    const prev=before[id], label=p.market+" "+(p.side==="long"?"多":"空");
    if (!prev) changes.push(label+" · 新见仓位，杠杆 "+p.lever+" 倍");
    else if (prev.market!==p.market || prev.side!==p.side) changes.push(label+" · 方向或标的变化，请核对");
    else {
      if (prev.qty!==p.qty) changes.push(label+" · 数量"+(p.qty>prev.qty?"增加":"减少")+" "+prev.qty+" → "+p.qty);
      if (prev.lever!==p.lever) changes.push(label+" · 杠杆 "+prev.lever+" → "+p.lever+" 倍");
    }
  }
  for (const [id,p] of Object.entries(before)) {
    if (!after[id]) changes.push(p.market+" · 原仓位暂不可见");
  }
  return changes;
}
