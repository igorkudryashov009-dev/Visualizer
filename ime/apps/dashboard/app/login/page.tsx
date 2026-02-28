"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { setApiKey } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [key, setKey] = useState("");
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const base = typeof window !== "undefined" ? "" : process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const url = `${base}/health`;
      const res = await fetch(url, { headers: { "X-API-Key": key } });
      if (!res.ok) throw new Error("Invalid key");
      setApiKey(key);
      router.replace("/");
    } catch {
      setError("Invalid API key or backend unreachable");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-lg border border-zinc-800 bg-zinc-900/50 p-6">
        <h1 className="text-xl font-semibold mb-4">IME Admin</h1>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="block text-sm text-zinc-400 mb-1">API Key</label>
            <input
              type="password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              className="w-full rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
              placeholder="dev-admin-key"
            />
          </div>
          {error && <p className="text-sm text-red-400">{error}</p>}
          <button
            type="submit"
            className="w-full rounded bg-zinc-700 py-2 text-sm font-medium hover:bg-zinc-600"
          >
            Sign in
          </button>
        </form>
      </div>
    </div>
  );
}
