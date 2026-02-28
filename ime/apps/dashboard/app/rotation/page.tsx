"use client";

import useSWR from "swr";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { Nav } from "@/components/Nav";
import { withAuth } from "@/components/withAuth";
import { api } from "@/lib/api";

type RotationData = {
  series?: Array<{ date: string; [key: string]: string | number }>;
  chart_positions?: Array<{ track_id: string; platform: string; position: number }>;
};

function RotationInner() {
  const { data } = useSWR("/api/v1/rotation/top", () => api<RotationData>("/api/v1/rotation/top"), { refreshInterval: 60000 });
  const series = data?.series ?? [];
  const chartPositions = data?.chart_positions ?? [];

  const keys = series.length ? Object.keys(series[0]).filter((k) => k !== "date") : [];

  return (
    <div>
      <Nav />
      <main className="p-4 max-w-6xl mx-auto">
        <h1 className="text-2xl font-semibold mb-4">Rotation</h1>
        <section className="mb-6">
          <h2 className="text-sm font-medium text-zinc-400 mb-2">RS Top 10 — 30 days</h2>
          <div className="h-64">
            {series.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series}>
                  <XAxis dataKey="date" stroke="#71717a" fontSize={12} />
                  <YAxis stroke="#71717a" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: "#27272a", border: "1px solid #3f3f46" }} />
                  {keys.slice(0, 10).map((k, i) => (
                    <Line key={k} type="monotone" dataKey={k} stroke={["#3b82f6", "#22c55e", "#eab308", "#ef4444", "#a855f7", "#06b6d4", "#f97316", "#ec4899", "#84cc16", "#6366f1"][i % 10]} strokeWidth={2} dot={false} />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex items-center justify-center h-full text-zinc-500 text-sm">No data</div>
            )}
          </div>
        </section>
        <section>
          <h2 className="text-sm font-medium text-zinc-400 mb-2">Chart positions by platform</h2>
          <table className="w-full text-sm border border-zinc-800 rounded-lg overflow-hidden">
            <thead>
              <tr className="text-left bg-zinc-800/50">
                <th className="p-2">Track</th>
                <th className="p-2">Platform</th>
                <th className="p-2">Position</th>
              </tr>
            </thead>
            <tbody>
              {chartPositions.map((r, i) => (
                <tr key={i} className="border-t border-zinc-800">
                  <td className="p-2 font-mono">{r.track_id}</td>
                  <td className="p-2">{r.platform}</td>
                  <td className="p-2">{r.position}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}

export default withAuth(RotationInner);
