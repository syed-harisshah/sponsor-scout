// GET /api/status?id=<runId>: is the live run finished? (Vercel serverless function)
// Returns the result as soon as the result file exists in the repository; otherwise the GitHub Actions status.

const REPO = "syed-harisshah/sponsor-scout";

module.exports = async function handler(req, res) {
  const id = String(req.query.id || "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40);
  if (!id) return res.status(400).json({ error: "Missing run id" });

  // Finished? The workflow commits dashboard/runs/<id>.json; read it straight from GitHub (no redeploy needed)
  const file = await fetch(`https://raw.githubusercontent.com/${REPO}/main/dashboard/runs/${id}.json?t=${Date.now()}`,
                           { cache: "no-store" });
  if (file.ok) return res.status(200).json({ state: "done", result: await file.json() });

  // Otherwise: find the workflow run by its name ("live-run <id>")
  const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/live-run.yml/runs?per_page=20`, {
    headers: { Authorization: `Bearer ${process.env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "sponsor-scout" },
  });
  const run = ((await r.json()).workflow_runs || []).find(w => (w.display_title || w.name || "").includes(id));
  if (!run) return res.status(200).json({ state: "starting" });
  if (run.status === "completed" && run.conclusion !== "success")
    return res.status(200).json({ state: "failed", detail: run.conclusion });
  return res.status(200).json({ state: run.status === "completed" ? "saving" : run.status });  // queued / in_progress
}
