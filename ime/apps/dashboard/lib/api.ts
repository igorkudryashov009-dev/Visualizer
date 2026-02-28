import { getApiKey } from "./auth";

function getBaseUrl(): string {
  if (typeof window !== "undefined") return ""; // browser: use relative so rewrites apply
  return process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
}

export async function api<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const base = getBaseUrl();
  const url = path.startsWith("http") ? path : `${base}${path}`;
  const key = typeof window !== "undefined" ? getApiKey() : null;
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (key) (headers as Record<string, string>)["X-API-Key"] = key;
  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function apiUrl(path: string): string {
  const base = getBaseUrl();
  return path.startsWith("http") ? path : `${base}${path}`;
}
