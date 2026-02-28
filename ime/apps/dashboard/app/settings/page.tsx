"use client";

import { useState } from "react";
import useSWR from "swr";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";
import { getApiKey } from "@/lib/auth";

function SettingsInner() {
  const { data: keys, mutate } = useSWR("/api/v1/auth/api-keys", () => api<{ keys: Array<{ id: string; name?: string; created?: string }> }>("/api/v1/auth/api-keys").catch(() => ({ keys: [] })));
  const { data: config } = useSWR("/api/v1/config", () => api<Record<string, unknown>>("/api/v1/config").catch(() => ({})));
  const { data: health } = useSWR("/health", () => fetch("/health", { headers: { "X-API-Key": getApiKey() ?? "" } }).then((r) => r.json()).catch(() => ({})));
  const [newKeyName, setNewKeyName] = useState("");
  const [loading, setLoading] = useState(false);

  const createKey = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await api("/api/v1/auth/api-keys", { method: "POST", body: JSON.stringify({ name: newKeyName || "Dashboard" }) });
      mutate();
      setNewKeyName("");
    } finally {
      setLoading(false);
    }
  };

  const safeConfig = config ? Object.fromEntries(Object.entries(config).filter(([k]) => !/secret|key|password|token/i.test(k))) : {};

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-2xl mx-auto">
        <h1 className="text-2xl font-semibold mb-4">Settings</h1>

        <section className="mb-6">
          <h2 className="text-sm font-medium text-zinc-400 mb-2">API keys</h2>
          <ul className="text-sm space-y-1 mb-4">
            {(keys?.keys ?? []).map((k) => (
              <li key={k.id} className="flex items-center gap-2">
                <span className="font-mono">{k.id}</span>
                {k.name && <span className="text-zinc-500">{k.name}</span>}
                {k.created && <span className="text-zinc-600">{k.created}</span>}
              </li>
            ))}
          </ul>
          <form onSubmit={createKey} className="flex gap-2">
            <input value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} placeholder="Key name" className="rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm flex-1" />
            <button type="submit" disabled={loading} className="rounded bg-zinc-700 px-4 py-2 text-sm hover:bg-zinc-600 disabled:opacity-50">Create</button>
          </form>
        </section>

        <section className="mb-6">
          <h2 className="text-sm font-medium text-zinc-400 mb-2">Config (no secrets)</h2>
          <pre className="text-xs text-zinc-500 bg-zinc-900 rounded p-3 overflow-auto max-h-40">{JSON.stringify(safeConfig, null, 2)}</pre>
        </section>

        <section>
          <h2 className="text-sm font-medium text-zinc-400 mb-2">Version & health</h2>
          <pre className="text-xs text-zinc-500 bg-zinc-900 rounded p-3">{JSON.stringify(health ?? {}, null, 2)}</pre>
        </section>
      </main>
    </div>
  );
}

export default withAuth(SettingsInner);
