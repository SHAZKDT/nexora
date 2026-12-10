"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { useAuth } from "@/components/auth";
import type { PermissionName } from "@/lib/api";

const TABS: { href: string; label: string; permission?: PermissionName }[] = [
  { href: "/settings/organization", label: "Company profile" },
  { href: "/settings/products", label: "Products and services" },
  { href: "/settings/icp", label: "ICP" },
  { href: "/settings/ai", label: "AI model" },
  { href: "/settings/crawler", label: "Crawler" },
  { href: "/settings/users", label: "Users", permission: "manage_users" },
];

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { can } = useAuth();
  return (
    <>
      <nav className="mb-6 flex flex-wrap gap-1 border-b border-slate-200" aria-label="Settings">
        {TABS.filter((t) => !t.permission || can(t.permission)).map((t) => {
          const active = pathname.startsWith(t.href);
          return (
            <Link
              key={t.href}
              href={t.href}
              aria-current={active ? "page" : undefined}
              className={
                "-mb-px border-b-2 px-3 py-2 text-sm font-medium " +
                (active ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")
              }
            >
              {t.label}
            </Link>
          );
        })}
      </nav>
      {children}
    </>
  );
}
