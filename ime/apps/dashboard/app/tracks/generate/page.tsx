"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

const GENRES = ["rock", "pop", "electronic"];

function GenerateInner() {
  const router = useRouter();
  const [genre, setGenre] = useState("rock");
  const [priority, setPriority] = useState(0);
  const [bpm, setBpm] = useState("");
  const [key, setKey] = useState("");
  const [energy, setEnergy] = useState("");
  const [theme, setTheme] = useState("");
  const [autoPublish, setAutoPublish] = useState(false);
  const [releaseDate, setReleaseDate] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api<{ track_id: string }>("/api/v1/tracks/generate", {
        method: "POST",
        body: JSON.stringify({
          genre_key: genre,
          priority,
          params_override: { ...(bpm && { bpm: Number(bpm) }), ...(key && { key }), ...(energy && { energy: Number(energy) }), ...(theme && { theme }) },
          auto_publish: autoPublish,
          release_date: releaseDate || undefined,
          webhook_url: webhookUrl || undefined,
        }),
      });
      const trackId = res?.track_id ?? `gen-${Date.now()}`;
      router.push(`/tracks/${trackId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-2xl mx-auto">
        <Link href="/tracks" className="text-sm text-zinc-400 hover:text-zinc-200 mb-4 inline-block">← Tracks</Link>
        <h1 className="text-2xl font-semibold mb-4">Generate Track</h1>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <p className="text-sm text-zinc-400 mb-2">Genre</p>
            <div className="flex gap-2">
              {GENRES.map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setGenre(g)}
                  className={`rounded px-4 py-2 text-sm ${genre === g ? "bg-zinc-600" : "border border-zinc-700"}`}
                >
                  {g}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="block text-sm text-zinc-400 mb-1">Priority</label>
            <input type="number" value={priority} onChange={(e) => setPriority(Number(e.target.value))} className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm text-zinc-400 mb-1">BPM</label>
              <input value={bpm} onChange={(e) => setBpm(e.target.value)} placeholder="120" className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-sm text-zinc-400 mb-1">Key</label>
              <input value={key} onChange={(e) => setKey(e.target.value)} placeholder="C" className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
            </div>
          </div>
          <div>
            <label className="block text-sm text-zinc-400 mb-1">Energy</label>
            <input value={energy} onChange={(e) => setEnergy(e.target.value)} placeholder="0.5" className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-sm text-zinc-400 mb-1">Theme / lyrics topic</label>
            <input value={theme} onChange={(e) => setTheme(e.target.value)} className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
          </div>
          <div className="flex items-center gap-2">
            <input type="checkbox" id="ap" checked={autoPublish} onChange={(e) => setAutoPublish(e.target.checked)} />
            <label htmlFor="ap" className="text-sm">Auto-publish</label>
          </div>
          <div>
            <label className="block text-sm text-zinc-400 mb-1">Release date</label>
            <input type="date" value={releaseDate} onChange={(e) => setReleaseDate(e.target.value)} className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-sm text-zinc-400 mb-1">Webhook URL</label>
            <input value={webhookUrl} onChange={(e) => setWebhookUrl(e.target.value)} placeholder="https://..." className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm" />
          </div>
          {error && <p className="text-sm text-red-400">{error}</p>}
          <button type="submit" disabled={loading} className="w-full rounded bg-zinc-700 py-2 text-sm font-medium hover:bg-zinc-600 disabled:opacity-50">
            {loading ? "Creating…" : "Create Track"}
          </button>
        </form>
      </main>
    </div>
  );
}

export default withAuth(GenerateInner);
