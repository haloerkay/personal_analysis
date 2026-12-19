/**
 * Optional Cloudflare Workers Cron Trigger that reliably dispatches GitHub Actions
 * via workflow_dispatch (bypassing GitHub's best-effort schedule queue delays/drops).
 *
 * Required Worker Secrets (NEVER commit plaintext tokens):
 *   - GH_DISPATCH_TOKEN: Fine-grained PAT scoped ONLY to target repo with Actions: write
 *
 * Required Worker Vars (set in wrangler.toml):
 *   - GITHUB_REPO: e.g. "haloerkay/personal_analysis"
 *   - GITHUB_REF:  e.g. "main"
 */

export function resolveDispatchTarget(cron) {
  if (cron === "0 * * * *") {
    return {
      workflow: "market-hourly.yml",
      inputs: undefined,
    };
  }
  if (cron === "20 23 * * *" || cron === "50 11 * * *") {
    return {
      workflow: "public-brief.yml",
      inputs: {
        send_feishu: "true",
        skip_if_pushed_recently: "true",
      },
    };
  }
  return null;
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
  const resp = await fetchImpl(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "personal-analysis-cron-dispatcher/1.0",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (resp.status !== 204) {
    const body = await resp.text().catch(() => "");
    throw new Error(`GitHub dispatch ${target.workflow} failed: HTTP ${resp.status} ${body.slice(0, 200)}`);
  }
  return { ok: true, workflow: target.workflow, status: resp.status };
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === "/health") {
      return Response.json({
        ok: true,
        configured: Boolean(env.GITHUB_REPO && env.GH_DISPATCH_TOKEN),
        repo: env.GITHUB_REPO || null,
        note: "Cron dispatcher only; no secrets exposed.",
      });
    }
    return new Response("Not Found", { status: 404 });
  },

  async scheduled(controller, env, ctx) {
    const target = resolveDispatchTarget(controller.cron);
    if (!target) {
      console.warn(`Ignoring unmapped cron expression: ${controller.cron}`);
      return;
    }
    const work = dispatchWorkflow(env, target).then((res) => {
      console.log(`Dispatched ${res.workflow} (cron=${controller.cron}, HTTP ${res.status})`);
    });
    ctx.waitUntil(work);
  },
};
