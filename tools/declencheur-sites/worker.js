// Cloudflare Worker "sillapps-declencheur" (account sillapps.pro).
// GitHub runs only a fraction of the `schedule` triggers of the data sites
// (1 to 3 runs a day instead of 24 in December 2026), while `workflow_dispatch`
// starts at once. This Worker dispatches build.yml of each site on time.
// Cron trigger: "5,35 * * * *" (UTC). Secret GH_TOKEN: fine-grained token,
// owner Sillapps, the 3 repositories only, Actions: read and write.

const OWNER = "Sillapps";

export function targets(date) {
  const h = date.getUTCHours();
  const m = date.getUTCMinutes();
  const repos = [];
  if (m < 30) {
    // Strikes list: every hour.
    repos.push("sillapps-web-scioperi");
    // Fuel prices: every two hours, 6 h to 22 h in Paris in winter.
    if (h >= 5 && h <= 21 && h % 2 === 1) repos.push("sillapps-web-carburants");
    // Day-ahead prices: new day at midnight in Brussels, tomorrow's prices around 13 h.
    if (h === 22 || h === 23 || (h >= 12 && h <= 15)) repos.push("sillapps-web-energie");
  } else if (h >= 11 && h <= 14) {
    repos.push("sillapps-web-energie");
  }
  return repos;
}

async function dispatch(repo, token) {
  const r = await fetch(
    `https://api.github.com/repos/${OWNER}/${repo}/actions/workflows/build.yml/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "sillapps-declencheur",
      },
      body: JSON.stringify({ ref: "main" }),
    },
  );
  return `${repo} ${r.status}`;
}

export default {
  async scheduled(event, env) {
    const repos = targets(new Date(event.scheduledTime));
    const results = await Promise.all(repos.map((repo) => dispatch(repo, env.GH_TOKEN)));
    console.log(results.join(", "));
    if (results.some((s) => !s.endsWith(" 204"))) throw new Error(results.join(", "));
  },
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
};
