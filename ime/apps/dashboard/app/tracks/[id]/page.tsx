"use client";

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { useParams } from "next/navigation";
import WaveSurfer from "wavesurfer.js";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

type Track = {
  id: string;
  status?: string;
  genre_key?: string;
  rotation_score?: number;
  files?: Array<{ type: string; url?: string; name?: string }>;
  qg_results?: Array<{ name: string; passed?: boolean; score?: number }>;
  status_history?: Array<{ status: string; at: string }>;
  shap?: Array<{ feature: string; value: number }>;
};

function Waveform({ url }: { url: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [ws, setWs] = useState<WaveSurfer | null>(null);

  useEffect(() => {
    if (!containerRef.current || !url) return;
    const w = WaveSurfer.create({ container: containerRef.current, waveColor: "#71717a", progressColor: "#3b82f6" });
    w.load(url);
    setWs(w);
    return () => w.destroy();
  }, [url]);

  return (
    <div>
      <div ref={containerRef} className="h-16 rounded bg-zinc-800/50" />
      {ws && (
        <button type="button" onClick={() => ws.playPause()} className="mt-1 text-sm text-zinc-400 hover:text-zinc-200">
          Play / Pause
        </button>
      )}
    </div>
  );
}

function TrackDetailInner() {
  const params = useParams();
  const id = params?.id as string;
  const { data: track, mutate } = useSWR(id ? `/api/v1/tracks/${id}` : null, () => api<Track>(`/api/v1/tracks/${id}`), { refreshInterval: 5000 });
  const wavUrl = track?.files?.find((f) => f.type === "wav" || f.name?.endsWith(".wav"))?.url;

  if (!id) return null;
  if (!track) return <div className="p-4">Loading…</div>;

  const rs = track.rotation_score ?? 0;
  const rsPct = Math.min(100, (rs / 1000) * 100);

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-5xl mx-auto">
        <Link href="/tracks" className="text-sm text-zinc-400 hover:text-zinc-200 mb-4 inline-block">← Tracks</Link>
        <h1 className="text-2xl font-semibold mb-2 font-mono">{track.id}</h1>
        <p className="text-zinc-400 text-sm mb-6">Status: {track.status ?? "—"} · Genre: {track.genre_key ?? "—"}</p>

        <section className="mb-6">
          <h2 className="text-sm font-medium text-zinc-400 mb-2">Rotation Score (0–1000)</h2>
          <div className="h-6 rounded-full bg-zinc-800 overflow-hidden">
            <div className="h-full bg-green-500/80 rounded-full transition-all" style={{ width: `${rsPct}%` }} />
          </div>
          <span className="text-lg font-semibold">{rs}</span>
        </section>

        {wavUrl && (
          <section className="mb-6">
            <h2 className="text-sm font-medium text-zinc-400 mb-2">Audio</h2>
            <Waveform url={wavUrl} />
          </section>
        )}

        {track.qg_results && track.qg_results.length > 0 && (
          <section className="mb-6">
            <h2 className="text-sm font-medium text-zinc-400 mb-2">QG Results</h2>
            <table className="w-full text-sm border border-zinc-800 rounded-lg overflow-hidden">
              <thead>
                <tr className="text-left bg-zinc-800/50">
                  <th className="p-2">Check</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Score</th>
                </tr>
              </thead>
              <tbody>
                {track.qg_results.map((q, i) => (
                  <tr key={i} className={`border-t border-zinc-800 ${q.passed === true ? "bg-green-500/10" : q.passed === false ? "bg-red-500/10" : "bg-yellow-500/10"}`}>
                    <td className="p-2">{q.name}</td>
                    <td className="p-2">{q.passed === true ? "Pass" : q.passed === false ? "Fail" : "—"}</td>
                    <td className="p-2">{q.score ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {track.files && track.files.length > 0 && (
          <section className="mb-6">
            <h2 className="text-sm font-medium text-zinc-400 mb-2">Files</h2>
            <ul className="space-y-1">
              {track.files.map((f, i) => (
                <li key={i}>
                  {f.url ? (
                    <a href={f.url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline">
                      {f.name ?? f.type ?? "File"}
                    </a>
                  ) : (
                    <span className="text-zinc-500">{f.name ?? f.type}</span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}

        {track.status_history && track.status_history.length > 0 && (
          <section className="mb-6">
            <h2 className="text-sm font-medium text-zinc-400 mb-2">Status history</h2>
            <ul className="text-sm space-y-1">
              {track.status_history.map((h, i) => (
                <li key={i}>{h.status} — {h.at}</li>
              ))}
            </ul>
          </section>
        )}

        {track.shap && track.shap.length > 0 && (
          <section className="mb-6">
            <h2 className="text-sm font-medium text-zinc-400 mb-2">SHAP feature importance</h2>
            <div className="space-y-2">
              {track.shap.slice(0, 15).map((s, i) => (
                <div key={i} className="flex items-center gap-2">
                  <span className="w-32 truncate text-sm">{s.feature}</span>
                  <div className="flex-1 h-4 rounded bg-zinc-800 overflow-hidden">
                    <div className="h-full bg-blue-500/70 rounded" style={{ width: `${Math.min(100, Math.abs(s.value) * 100)}%` }} />
                  </div>
                  <span className="text-xs text-zinc-500">{s.value.toFixed(3)}</span>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default withAuth(TrackDetailInner);
