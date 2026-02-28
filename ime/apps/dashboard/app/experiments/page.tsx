"use client";

import { useState } from "react";
import useSWR from "swr";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

type Experiment = {
  id: string;
  name?: string;
  status?: string;
  variant_a?: string;
  variant_b?: string;
  winner?: string;
  results?: Record<string, number>;
};

function ExperimentsInner() {
  const { data: list, mutate } = useSWR("/api/v1/experiments", () => api<{ experiments: Experiment[] }>("/api/v1/experiments").catch(() => ({ experiments: [] })));
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [loading, setLoading] = useState(false);
  const [applyId, setApplyId] = useState<string | null>(null);

  const experiments = list?.experiments ?? [];

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await api("/api/v1/experiments", { method: "POST", body: JSON.stringify({ name: name || "New experiment" }) });
      mutate();
      setCreateOpen(false);
      setName("");
    } finally {
      setLoading(false);
    }
  };

  const applyWinner = async (id: string) => {
    setApplyId(id);
    try {
      await api(`/api/v1/experiments/${id}/apply`, { method: "POST" });
      mutate();
    } finally {
      setApplyId(null);
    }
  };

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-4xl mx-auto">
        <div className="flex items-center justify-between mb-4">
          <h1 className="text-2xl font-semibold">Experiments</h1>
          <button onClick={() => setCreateOpen(true)} className="rounded bg-zinc-700 px-4 py-2 text-sm font-medium hover:bg-zinc-600">
            New experiment
          </button>
        </div>
        <ul className="space-y-2">
          {experiments.map((e) => (
            <li key={e.id} className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
              <div className="flex justify-between items-start">
                <div>
                  <span className="font-mono">{e.id}</span>
                  {e.name && <span className="ml-2 text-zinc-400">{e.name}</span>}
                  <p className="text-sm text-zinc-500 mt-1">Status: {e.status ?? "—"} · A: {e.variant_a ?? "—"} · B: {e.variant_b ?? "—"}</p>
                  {e.results && Object.keys(e.results).length > 0 && (
                    <pre className="text-xs text-zinc-400 mt-2">{JSON.stringify(e.results)}</pre>
                  )}
                </div>
                {e.status === "completed" && e.winner && (
                  <button onClick={() => applyWinner(e.id)} disabled={applyId === e.id} className="rounded border border-zinc-700 px-3 py-1 text-sm hover:bg-zinc-800 disabled:opacity-50">
                    Apply Winner
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {createOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={() => setCreateOpen(false)}>
            <div className="rounded-lg border border-zinc-800 bg-zinc-900 p-6 max-w-md w-full" onClick={(e) => e.stopPropagation()}>
              <h2 className="text-lg font-semibold mb-4">Create experiment</h2>
              <form onSubmit={create}>
                <label className="block text-sm text-zinc-400 mb-1">Name</label>
                <input value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm mb-4" />
                <div className="flex gap-2">
                  <button type="submit" disabled={loading} className="rounded bg-zinc-700 px-4 py-2 text-sm hover:bg-zinc-600 disabled:opacity-50">Create</button>
                  <button type="button" onClick={() => setCreateOpen(false)} className="rounded border border-zinc-700 px-4 py-2 text-sm">Cancel</button>
                </div>
              </form>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default withAuth(ExperimentsInner);
