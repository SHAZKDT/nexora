import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthProvider } from "@/components/auth";
import { AppShell } from "@/components/Sidebar";

import "./globals.css";

export const metadata: Metadata = {
  title: "Nexora",
  description: "B2B sales intelligence and opportunity discovery",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen bg-slate-50">
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}
