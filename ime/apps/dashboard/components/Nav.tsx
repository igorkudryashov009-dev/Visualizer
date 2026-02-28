"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { clearApiKey } from "@/lib/auth";

const nav = [
  { href: "/", label: "Dashboard" },
  { href: "/tracks", label: "Tracks" },
  { href: "/pool", label: "Pool" },
  { href: "/rotation", label: "Rotation" },
  { href: "/experiments", label: "Experiments" },
  { href: "/settings", label: "Settings" },
];

export function Nav() {
  const pathname = usePathname();
  return (
    <nav className="border-b border-zinc-800 bg-zinc-900/50">
      <div className="flex items-center gap-6 px-4 py-3">
        <Link href="/" className="font-semibold text-zinc-100">IME</Link>
        {nav.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            className={`text-sm ${pathname === href ? "text-white" : "text-zinc-400 hover:text-zinc-200"}`}
          >
            {label}
          </Link>
        ))}
        <button
          onClick={() => { clearApiKey(); window.location.href = "/login"; }}
          className="ml-auto text-sm text-zinc-500 hover:text-zinc-300"
        >
          Logout
        </button>
      </div>
    </nav>
  );
}
