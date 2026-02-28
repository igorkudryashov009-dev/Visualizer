"use client";

import { useState } from "react";
import useSWR from "swr";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

type PoolStats = Record<string, { available: number; total: number }>;
type PoolHistory = Array<{ genre: string; change: string; at: string }>;

function PoolInner() {
  const { data: stats, mutate } = useSWR("/api/v1/pool", () => api<PoolStats>("/api/v1/pool"), { refreshInterval: 30000 });
  const { data: history } = useSWR("/api/v1/pool/history", () => api<PoolHistory>("/api/v1/pool/history").catch(() => []), { refreshInterval: 30000 });
  const [loading, setLoading] = useState(false);

  const replenish = async () => {
    setLoading(true);
    try {
      await api("/api/v1/pool/replenish", { method: "POST" });
      mutate();
    } finally {
      setLoading(false);
    }
  };

  const genres = stats ? Object.entries(stats) : [["rock", { available: 0, total: 0 }], ["pop", { available: 0, total: 0 }], ["electronic", { available: 0, total: 0 }]];

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-2xl mx-auto">
        <h1 className="text-2xl font-semibold mb-4">Pool</h1>
        <div className="space-y-4 mb-6">
          {genres.map(([genre, s]) => {
            const available = "available" in s ? s.available : 0;
            const total = "total" in s ? s.total || 1 : 1;
            const pct = total ? (available / total) * 100 : 0;
            return (
              <div key={genre}>
                <div className="flex justify-between text-sm mb-1">
                  <span className="capitalize">{genre}</span>
                  <span className="text-zinc-400">{available} / {total}</span>
                </div>
                <div className="h-6 rounded-full bg-zinc-800 overflow-hidden">
                  <div className="h-full bg-blue-500/70 rounded-full transition-all" style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })}
        </div>
        <button onClick={replenish} disabled={loading} className="rounded bg-zinc-700 px-4 py-2 text-sm font-medium hover:bg-zinc-600 disabled:opacity-50">
          Replenish
        </button>
        <section className="mt-6">
          <h2 className="text-sm font-medium text-zinc-400 mb-2">History</h2>
          <ul className="text-sm text-zinc-500 space-y-1">
            {Array.isArray(history) && history.length > 0 ? history.map((h, i) => <li key={i}>{h.genre} — {h.change} — {h.at}</li>) : "No history"}
          </ul>
        </section>
      </main>
    </div>
  );
}

export default withAuth(PoolInner);
