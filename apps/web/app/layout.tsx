import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "FinAgent — Personal Finance Q&A",
  description:
    "Ask natural-language questions about synthetic spending data backed by verified database tools.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900">{children}</body>
    </html>
  );
}
