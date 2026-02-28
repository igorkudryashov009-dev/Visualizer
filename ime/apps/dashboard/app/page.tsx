"use client";

import useSWR from "swr";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

const REFRESH = 30000;

function useHealth() {
  return useSWR("/health/detailed", () => api<{ status: string; dependencies: Record<string, { status: string }> }>("/health/detailed"), { refreshInterval: REFRESH });
}

function useDashboard() {
  const health = useHealth();
  const analytics = useSWR("/api/v1/analytics/dashboard", () => api<{ tracks_total: number; by_status?: Record<string, number>; tracks_published?: number }>("/api/v1/analytics/dashboard"), { refreshInterval: REFRESH });
  const tracks = useSWR("/api/v1/tracks?limit=10", () => api<{ tracks: Array<{ id: string; status?: string; genre_key?: string }>; total: number }>("/api/v1/tracks?limit=10"), { refreshInterval: REFRESH });
  return { health, analytics, tracks };
}

function DashboardInner() {
  const { health, analytics, tracks } = useDashboard();
  const deps = health.data?.dependencies ?? {};
  const lastTracks = tracks.data?.tracks?.slice(0, 10) ?? [];
  const alerts: Array<{ id: string; message: string; level: string }> = []; // placeholder: could come from /api/v1/alerts

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-7xl mx-auto">
        <h1 className="text-2xl font-semibold mb-4">Dashboard</h1>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
            <p className="text-sm text-zinc-400">Tracks today</p>
            <p className="text-2xl font-semibold">{analytics.data?.tracks_total ?? "—"}</p>
          </div>
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
            <p className="text-sm text-zinc-400">Avg RS</p>
            <p className="text-2xl font-semibold">—</p>
          </div>
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
            <p className="text-sm text-zinc-400">QG pass rate</p>
            <p className="text-2xl font-semibold">—</p>
          </div>
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
            <p className="text-sm text-zinc-400">Active stream sessions</p>
            <p className="text-2xl font-semibold">—</p>
          </div>
        </div>

        <div className="grid md:grid-cols-2 gap-6 mb-6">
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 overflow-hidden">
            <h2 className="p-3 border-b border-zinc-800 text-sm font-medium">Last 10 tracks</h2>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-zinc-400 border-b border-zinc-800">
                  <th className="p-2">ID</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Genre</th>
                </tr>
              </thead>
              <tbody>
                {lastTracks.map((t) => (
                  <tr key={t.id} className="border-b border-zinc-800/50">
                    <td className="p-2 font-mono truncate max-w-[120px]">{t.id}</td>
                    <td className="p-2">{t.status ?? "—"}</td>
                    <td className="p-2">{t.genre_key ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 overflow-hidden">
            <h2 className="p-3 border-b border-zinc-800 text-sm font-medium">System health</h2>
            <div className="p-3 space-y-2">
              {Object.entries(deps).map(([name, d]) => (
                <div key={name} className="flex items-center gap-2">
                  <span className={`w-2 h-2 rounded-full ${d.status === "ok" ? "bg-green-500" : d.status === "disabled" ? "bg-zinc-500" : "bg-red-500"}`} />
                  <span className="text-sm capitalize">{name}</span>
                  <span className="text-zinc-500 text-xs">{d.status}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 overflow-hidden">
          <h2 className="p-3 border-b border-zinc-800 text-sm font-medium">Last 5 alerts</h2>
          <div className="p-3 text-sm text-zinc-500">
            {alerts.length === 0 ? "No recent alerts" : alerts.map((a) => <div key={a.id}>{a.message}</div>)}
          </div>
        </div>
      </main>
    </div>
  );
}

export default withAuth(DashboardInner);
