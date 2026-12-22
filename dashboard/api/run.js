// POST /api/run: start a live run (Vercel serverless function).
// Checks the access code, validates the input, enforces limits, then asks GitHub Actions to run the analysis.
// Secrets (set in Vercel → Settings → Environment Variables): DEMO_CODE, GITHUB_TOKEN.

const REPO = "syed-harisshah/sponsor-scout";
const WORKFLOW = "live-run.yml";
const DAILY_LIMIT = 6;          // keeps within the free YouTube search allowance and caps AI cost

const gh = (path, init = {}) => fetch(`https://api.github.com/repos/${REPO}${path}`, {
  ...init,
  headers: { Authorization: `Bearer ${process.env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
             "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "sponsor-scout", ...(init.headers || {}) },
});

const clean = (s, max) => String(s ?? "").replace(/[^\p{L}\p{N} .&'+\-]/gu, "").trim().slice(0, max);

module.exports = async function handler(req, res) {
  if (req.method !== "POST") return res.status(405).json({ error: "Use POST" });
  const body = typeof req.body === "string" ? JSON.parse(req.body || "{}") : (req.body || {});

  if (!process.env.DEMO_CODE || body.code !== process.env.DEMO_CODE)
    return res.status(401).json({ error: "Wrong access code." });

  const brand = clean(body.brand, 40);
  const description = clean(body.description, 120);
  const competitors = String(body.competitors ?? "").split(",").map(c => clean(c, 40)).filter(Boolean).slice(0, 5);
  if (!brand) return res.status(400).json({ error: "Enter a brand name." });
  // No competitors? The run finds them from the description, so it needs one
  if (competitors.length === 0 && description.length < 8)
    return res.status(400).json({ error: "Name at least one competitor, or say what the product does so we can find them." });

  // Limits: one run at a time, and a daily cap
  const runs = await (await gh(`/actions/workflows/${WORKFLOW}/runs?per_page=30`)).json();
  const list = runs.workflow_runs || [];
  if (list.some(r => ["queued", "in_progress", "waiting", "pending"].includes(r.status)))
    return res.status(429).json({ error: "Another live run is in progress. Please try again in a few minutes." });
  const today = new Date().toISOString().slice(0, 10);
  if (list.filter(r => r.created_at.startsWith(today)).length >= DAILY_LIMIT)
    return res.status(429).json({ error: "Today's live-run limit is reached. Try the example run, or come back tomorrow." });

  const runId = `${new Date().toISOString().slice(0, 10)}-${brand.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 20)}-${Math.random().toString(36).slice(2, 7)}`;
  const r = await gh(`/actions/workflows/${WORKFLOW}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: "main", inputs: { run_id: runId, brand, description, competitors: competitors.join(", ") } }),
  });
  if (r.status !== 204) return res.status(502).json({ error: "Could not start the run (GitHub said " + r.status + ")." });
  return res.status(200).json({ runId, brand, competitors });
}
