"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Only features that exist are listed; later phases add Imports, Research, Opportunities, ICP.
const NAV = [
  { href: "/", label: "Home" },
  { href: "/dashboard", label: "Dashboard" },
  { href: "/companies", label: "Companies" },
  { href: "/imports", label: "Imports" },
  { href: "/research", label: "Research" },
  { href: "/qualification", label: "Qualification" },
  { href: "/opportunities", label: "Opportunities" },
  { href: "/icp", label: "ICP settings" },
  { href: "/products", label: "Products" },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
      <div className="px-5 py-5">
        <span className="text-lg font-semibold tracking-tight text-slate-900">Nexora</span>
        <p className="text-xs text-slate-500">Sales intelligence</p>
      </div>
      <nav className="flex flex-col gap-0.5 px-3">
        {NAV.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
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
    </aside>
  );
}
