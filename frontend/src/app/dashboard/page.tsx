"use client";

import { useCallback, useEffect, useState } from "react";

import Link from "next/link";

import { Alert, Button, Card, CardHeader, PageHeader, StatusBadge } from "@/components/ui";
import { api, crawlApi, importsApi, request, type SystemStatus, type TaskState } from "@/lib/api";
import { STATUS_REFRESH_MS } from "@/lib/config";

const COMPONENT_LABELS: Record<string, string> = {
  database: "PostgreSQL",
  redis: "Redis",
  storage: "File storage",
  workers: "Background workers",
  ai: "Local AI model",
};


export default function DashboardPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [companyCount, setCompanyCount] = useState<number | null>(null);
  const [importCount, setImportCount] = useState<number | null>(null);
  const [crawlCount, setCrawlCount] = useState<number | null>(null);
  const [researchCount, setResearchCount] = useState<number | null>(null);
  const [strongFits, setStrongFits] = useState<number | null>(null);
  const [toReview, setToReview] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ping, setPing] = useState<TaskState | null>(null);
  const [pinging, setPinging] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [system, companies, imports, crawls, research, qualifications, opportunities] = await Promise.all([
        api.systemStatus(),
        api.listCompanies({ limit: 1 }),
        importsApi.list({ limit: 1 }),
        crawlApi.list({ limit: 1 }),
        request<{ total: number }>("/research-jobs?status=completed&limit=1"),
        request<{ status_counts: Record<string, number> }>("/qualifications?limit=1"),
        request<{ status_counts: Record<string, number> }>("/opportunities?limit=1"),
      ]);
      setStatus(system);
      setCompanyCount(companies.total);
      setImportCount(imports.total);
      setCrawlCount(crawls.total);
      setResearchCount(research.total);
      setStrongFits(qualifications.status_counts.strong_fit ?? 0);
      setToReview(opportunities.status_counts.pending_review ?? 0);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not reach the backend");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(refresh, STATUS_REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  async function runWorkerPing() {
    setPinging(true);
    setPing(null);
    try {
      const { task_id } = await api.submitWorkerPing();
      for (let i = 0; i < 20; i++) {
        const state = await api.taskState(task_id);
        setPing(state);
        if (state.state === "SUCCESS" || state.state === "FAILURE") break;
        await new Promise((r) => setTimeout(r, 500));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Worker ping failed");
    } finally {
      setPinging(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Platform health and research activity. Research features are added phase by phase."
        action={
          <Button variant="secondary" onClick={() => void refresh()}>
            Refresh
          </Button>
        }
      />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">Companies</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{companyCount ?? "–"}</p>
          <Link href="/companies" className="mt-1 inline-block text-xs text-brand-700 hover:underline">
            View all
          </Link>
        </Card>
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">Imports</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{importCount ?? "–"}</p>
          <Link href="/imports" className="mt-1 inline-block text-xs text-brand-700 hover:underline">
            Upload a spreadsheet
          </Link>
        </Card>
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">Website crawls</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{crawlCount ?? "–"}</p>
          <Link href="/research" className="mt-1 inline-block text-xs text-brand-700 hover:underline">
            View research
          </Link>
        </Card>
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">AI research completed</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{researchCount ?? "–"}</p>
        </Card>
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">Strong ICP fits</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{strongFits ?? "–"}</p>
          <Link href="/qualification" className="mt-1 inline-block text-xs text-brand-700 hover:underline">
            View qualification
          </Link>
        </Card>
        <Card className="px-5 py-4">
          <p className="text-xs font-medium text-slate-500">Opportunities to review</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{toReview ?? "–"}</p>
          <Link href="/opportunities" className="mt-1 inline-block text-xs text-brand-700 hover:underline">
            Review opportunities
          </Link>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="System status"
          action={status && <StatusBadge status={status.status} />}
        />
        <ul className="divide-y divide-slate-100">
          {status ? (
            Object.entries(status.components).map(([key, c]) => (
              <li key={key} className="flex items-center justify-between px-5 py-3">
                <div>
                  <p className="text-sm font-medium text-slate-800">{COMPONENT_LABELS[key] ?? key}</p>
                  {c.detail && <p className="text-xs text-slate-500">{c.detail}</p>}
                </div>
                <StatusBadge status={c.status} />
              </li>
            ))
          ) : (
            <li className="px-5 py-4 text-sm text-slate-500">{error ? "Unavailable" : "Checking…"}</li>
          )}
        </ul>
        {status && (
          <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-400">
            v{status.version} · {status.environment}
          </p>
        )}
      </Card>

      <Card className="mt-6">
        <CardHeader
          title="Background job check"
          action={
            <Button onClick={() => void runWorkerPing()} disabled={pinging}>
              {pinging ? "Running…" : "Run worker ping"}
            </Button>
          }
        />
        <div className="px-5 py-4 text-sm text-slate-600">
          {ping ? (
            <p>
              Task <code className="text-xs">{ping.task_id.slice(0, 8)}</code>: <strong>{ping.state}</strong>
              {ping.result?.worker ? ` on ${String(ping.result.worker)}` : ""}
            </p>
          ) : (
            <p>Queues a no-op task through Redis to a Celery worker and waits for the result.</p>
          )}
        </div>
      </Card>
    </>
  );
}
