"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { PUBLIC_PATHS, ROLE_LABEL, useAuth } from "@/components/auth";
import { LoadingState } from "@/components/ui";
import type { PermissionName } from "@/lib/api";

const NAV: { href: string; label: string; permission?: PermissionName }[] = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/companies", label: "Companies" },
  { href: "/opportunities", label: "Opportunities" },
  { href: "/qualification", label: "Qualification" },
  { href: "/imports", label: "Imports" },
  { href: "/research", label: "Jobs" },
  { href: "/settings", label: "Settings" },
];

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user, can, signOut } = useAuth();
  return (
    <div className="flex h-full flex-col">
      <div className="px-5 py-5">
        <Link href="/dashboard" className="text-lg font-semibold tracking-tight text-slate-900" onClick={onNavigate}>
          Nexora
        </Link>
        <p className="text-xs text-slate-500">Sales intelligence</p>
      </div>
      <nav className="flex flex-col gap-0.5 px-3">
        {NAV.filter((item) => !item.permission || can(item.permission)).map((item) => {
          const active = pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={
                "rounded-md px-3 py-2 text-sm font-medium " +
                (active ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-50 hover:text-slate-900")
              }
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
      {user && (
        <div className="mt-auto border-t border-slate-100 px-5 py-4 text-sm">
          <p className="truncate font-medium text-slate-800" title={user.email}>
            {user.full_name}
          </p>
          <p className="text-xs text-slate-500">{ROLE_LABEL[user.role]}</p>
          <div className="mt-2 flex gap-3 text-xs">
            <Link href="/account" className="text-brand-700 hover:underline" onClick={onNavigate}>
              Account
            </Link>
            <button onClick={() => void signOut()} className="text-brand-700 hover:underline">
              Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The app frame: a sidebar on wide screens, a top bar with a menu on small ones. */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading } = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname]);

  if (PUBLIC_PATHS.includes(pathname)) return <main className="flex min-h-screen flex-1 items-center justify-center p-4">{children}</main>;
  if (loading || !user) {
    return (
      <main className="flex flex-1 items-center justify-center">
        <LoadingState label="Checking your session…" />
      </main>
    );
  }
  return (
    <div className="flex min-h-screen w-full min-w-0 flex-1 flex-col md:flex-row">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
        <span className="font-semibold text-slate-900">Nexora</span>
        <button
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-label="Menu"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700"
        >
          {open ? "Close" : "Menu"}
        </button>
      </header>
      {open && (
        <div className="border-b border-slate-200 bg-white md:hidden">
          <Nav onNavigate={() => setOpen(false)} />
        </div>
      )}
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 border-r border-slate-200 bg-white md:block">
        <Nav />
      </aside>
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 md:px-8 md:py-8">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
