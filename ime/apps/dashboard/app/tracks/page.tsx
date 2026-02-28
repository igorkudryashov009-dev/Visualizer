"use client";

import { useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

const PAGE_SIZE = 20;

function TracksInner() {
  const [page, setPage] = useState(0);
  const [genre, setGenre] = useState("");
  const [status, setStatus] = useState("");
  const [minRs, setMinRs] = useState("");
  const [drawer, setDrawer] = useState(false);

  const params = new URLSearchParams();
  if (genre) params.set("genre", genre);
  if (status) params.set("status", status);
  if (minRs) params.set("min_rs", minRs);
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(page * PAGE_SIZE));
  const q = params.toString();
  const { data, mutate } = useSWR(
    `/api/v1/tracks?${q}`,
    () => api<{ tracks: Array<{ id: string; status?: string; genre_key?: string }>; total: number }>(`/api/v1/tracks?${q}`),
    { refreshInterval: 30000 }
  );
  const tracks = data?.tracks ?? [];
  const total = data?.total ?? 0;

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-4">
          <h1 className="text-2xl font-semibold">Tracks</h1>
          <button
            onClick={() => setDrawer(true)}
            className="rounded bg-zinc-700 px-4 py-2 text-sm font-medium hover:bg-zinc-600"
          >
            Generate New Track
          </button>
        </div>

        <div className="flex gap-2 mb-4 flex-wrap">
          <input
            placeholder="Genre"
            value={genre}
            onChange={(e) => setGenre(e.target.value)}
            className="rounded border border-zinc-700 bg-zinc-900 px-2 py-1 text-sm w-28"
          />
          <input
            placeholder="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded border border-zinc-700 bg-zinc-900 px-2 py-1 text-sm w-28"
          />
          <input
            placeholder="Min RS"
            value={minRs}
            onChange={(e) => setMinRs(e.target.value)}
            className="rounded border border-zinc-700 bg-zinc-900 px-2 py-1 text-sm w-24"
          />
        </div>

        <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-zinc-400 border-b border-zinc-800">
                <th className="p-2">ID</th>
                <th className="p-2">Status</th>
                <th className="p-2">Genre</th>
              </tr>
            </thead>
            <tbody>
              {tracks.map((t) => (
                <tr key={t.id} className="border-b border-zinc-800/50 hover:bg-zinc-800/30">
                  <td className="p-2">
                    <Link href={`/tracks/${t.id}`} className="font-mono text-blue-400 hover:underline">
                      {t.id}
                    </Link>
                  </td>
                  <td className="p-2">{t.status ?? "—"}</td>
                  <td className="p-2">{t.genre_key ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mt-2 flex items-center gap-2">
          <button
            disabled={page === 0}
            onClick={() => setPage((p) => p - 1)}
            className="rounded border border-zinc-700 px-3 py-1 text-sm disabled:opacity-50"
          >
            Prev
          </button>
          <span className="text-sm text-zinc-400">Page {page + 1}</span>
          <button
            onClick={() => setPage((p) => p + 1)}
            className="rounded border border-zinc-700 px-3 py-1 text-sm"
          >
            Next
          </button>
        </div>

        {drawer && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={() => setDrawer(false)}>
            <div className="rounded-lg border border-zinc-800 bg-zinc-900 p-6 max-w-md w-full" onClick={(e) => e.stopPropagation()}>
              <h2 className="text-lg font-semibold mb-4">Generate New Track</h2>
              <p className="text-sm text-zinc-400 mb-4">Use the form at /tracks/generate for full options.</p>
              <Link href="/tracks/generate" className="text-blue-400 hover:underline">Go to Generate →</Link>
              <button onClick={() => setDrawer(false)} className="mt-4 block rounded border border-zinc-700 px-3 py-1 text-sm">Close</button>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default withAuth(TracksInner);
