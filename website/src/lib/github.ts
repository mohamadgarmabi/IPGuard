import { useEffect, useState } from "react";

export const REPO = "mohamadgarmabi/IPGuard";
export const REPO_URL = `https://github.com/${REPO}`;

export interface RepoStats {
  stars: number;
  forks: number;
  version: string | null;
}

const KEY = "ipguard-gh-v1";
const TTL = 60 * 60 * 1000; // stay well under GitHub's 60 anonymous requests an hour

async function getJSON(url: string) {
  try {
    const r = await fetch(url, { headers: { Accept: "application/vnd.github+json" } });
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  }
}

/** Live stars, forks and latest release, fetched in the browser and cached for an hour. null until known. */
export function useRepoStats() {
  const [stats, setStats] = useState<RepoStats | null>(null);

  useEffect(() => {
    let cached: { at: number; d: RepoStats } | null = null;
    try {
      cached = JSON.parse(localStorage.getItem(KEY) ?? "null");
    } catch {}
    if (cached) setStats(cached.d);
    if (cached && Date.now() - cached.at < TTL) return;

    let alive = true;
    const api = `https://api.github.com/repos/${REPO}`;
    Promise.all([getJSON(api), getJSON(`${api}/releases/latest`)]).then(([repo, rel]) => {
      if (!alive || !repo) return;
      const d: RepoStats = { stars: repo.stargazers_count, forks: repo.forks_count, version: rel?.tag_name ?? null };
      try {
        localStorage.setItem(KEY, JSON.stringify({ at: Date.now(), d }));
      } catch {}
      setStats(d);
    });
    return () => {
      alive = false;
    };
  }, []);

  return stats;
}

export function compact(n: number) {
  return n >= 1000 ? (n / 1000).toFixed(n >= 10_000 ? 0 : 1).replace(/\.0$/, "") + "k" : String(n);
}
