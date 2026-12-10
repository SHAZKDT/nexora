"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth";
import { ActivityList, FailedJobsCard, QueueStatusCard } from "@/components/jobs";
import { Button, Card, CardHeader, ErrorState, LoadingState, PageHeader, StatusBadge } from "@/components/ui";
import { api, dashboardApi, type DashboardSummary, type SystemStatus, type TaskState } from "@/lib/api";
import { STATUS_REFRESH_MS } from "@/lib/config";

const COMPONENT_LABELS: Record<string, string> = {
  database: "PostgreSQL",
  redis: "Redis",
  storage: "File storage",
  workers: "Background workers",
  ai: "Local AI model",
};

function Tile({
  label,
  value,
  href,
  linkLabel,
  tone,
}: {
  label: string;
  value: number | undefined;
  href: string;
  linkLabel: string;
  tone?: "red" | "green";
}) {
  return (
    <Card className="px-5 py-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p
        className={
          "mt-1 text-2xl font-semibold tabular-nums " +
          (tone === "red" && value ? "text-red-700" : tone === "green" ? "text-emerald-700" : "text-slate-900")
        }
      >
        {value ?? "–"}
      </p>
      <Link href={href} className="mt-1 inline-block text-xs text-brand-700 hover:underline">
        {linkLabel}
      </Link>
    </Card>
  );
}

export default function DashboardPage() {
  const { user, can } = useAuth();
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ping, setPing] = useState<TaskState | null>(null);
  const [pinging, setPinging] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [summary, system] = await Promise.all([dashboardApi.summary(), api.systemStatus()]);
      setData(summary);
      setStatus(system);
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

  const c = data?.companies;
  const q = data?.qualification;
  const o = data?.opportunities;

  return (
    <>
      <PageHeader
        title={`Welcome${user ? `, ${user.full_name.split(" ")[0]}` : ""}`}
        description="Your research pipeline at a glance. Every number is counted from the database."
        action={
          <Button variant="secondary" onClick={() => void refresh()}>
            Refresh
          </Button>
        }
      />
      {error && (
        <div className="mb-4">
          <ErrorState message={error} onRetry={() => void refresh()} />
        </div>
      )}
      {!data && !error && <LoadingState label="Loading the dashboard…" />}

      {data && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Tile label="Companies imported" value={c?.total} href="/companies" linkLabel="All companies" />
            <Tile
              label="Companies researched"
              value={c?.researched}
              href="/companies?research_status=researched"
              linkLabel="View researched"
            />
            <Tile
              label="Awaiting research"
              value={c?.awaiting_research}
              href="/companies?research_status=not_started"
              linkLabel="Start research"
            />
            <Tile label="Failed research jobs" value={data.failed_jobs.count} href="/research" linkLabel="Review and retry" tone="red" />
            <Tile
              label="Strong-fit companies"
              value={q?.strong_fit}
              href="/companies?qualification_status=strong_fit"
              linkLabel="View strong fits"
              tone="green"
            />
            <Tile
              label="Potential-fit companies"
              value={q?.potential_fit}
              href="/companies?qualification_status=potential_fit"
              linkLabel="View potential fits"
            />
            <Tile label="Opportunities discovered" value={o?.total} href="/opportunities" linkLabel={`${o?.to_review ?? 0} to review`} />
            <Tile label="Research in progress" value={c?.in_progress} href="/research" linkLabel="Job progress" />
          </div>

          {!q?.icp && (
            <Card className="mb-6 px-5 py-4 text-sm text-slate-600">
              No Ideal Customer Profile is active, so companies are not scored yet.{" "}
              <Link href="/settings/icp" className="font-medium text-brand-700 hover:underline">
                Configure the ICP
              </Link>
            </Card>
          )}

          <div className="mb-6 grid gap-6 lg:grid-cols-2">
            <QueueStatusCard queue={data.queue} />
            <FailedJobsCard
              items={data.failed_jobs.items}
              windowDays={data.failed_jobs.window_days}
              onRetried={() => void refresh()}
              limit={5}
            />
          </div>

          <Card className="mb-6">
            <CardHeader title="Recent activity" />
            <ActivityList items={data.recent_activity} />
          </Card>
        </>
      )}

      <Card>
        <CardHeader title="System status" action={status && <StatusBadge status={status.status} />} />
        <ul className="divide-y divide-slate-100">
          {status ? (
            Object.entries(status.components).map(([key, comp]) => (
              <li key={key} className="flex items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-slate-800">{COMPONENT_LABELS[key] ?? key}</p>
                  {comp.detail && <p className="truncate text-xs text-slate-500">{comp.detail}</p>}
                </div>
                <StatusBadge status={comp.status} />
              </li>
            ))
          ) : (
            <li className="px-5 py-4 text-sm text-slate-500">{error ? "Unavailable" : "Checking…"}</li>
          )}
        </ul>
        {can("manage_settings") && (
          <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
            <Button variant="secondary" onClick={() => void runWorkerPing()} disabled={pinging}>
              {pinging ? "Running…" : "Test background workers"}
            </Button>
            {ping && (
              <span>
                Task <code className="text-xs">{ping.task_id.slice(0, 8)}</code>: <strong>{ping.state}</strong>
                {ping.result?.worker ? ` on ${String(ping.result.worker)}` : ""}
              </span>
            )}
          </div>
        )}
        {status && (
          <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-400">
            v{status.version} · {status.environment}
          </p>
        )}
      </Card>
    </>
  );
}
