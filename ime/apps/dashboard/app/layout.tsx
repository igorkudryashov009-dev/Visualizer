import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IME Admin Dashboard",
  description: "UAIP Visualizer Admin",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen font-sans antialiased">{children}</body>
    </html>
  );
}
