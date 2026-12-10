"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth";
import { useConfirm } from "@/components/dialog";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, ErrorState, LoadingState } from "@/components/ui";
import {
  crawlApi,
  opportunityApi,
  request,
  researchApi,
  type ActivityItem,
  type CrawlJob,
  type FailedJob,
  type QueueStatus,
  type ResearchJob,
} from "@/lib/api";

export const KIND_LABEL: Record<FailedJob["kind"], string> = {
  crawl: "Website research",
  ai_research: "AI research",
  discovery: "Opportunity discovery",
};
// For use inside sentences ("Retry AI research for …").
const KIND_IN_SENTENCE: Record<FailedJob["kind"], string> = {
  crawl: "website research",
  ai_research: "AI research",
  discovery: "opportunity discovery",
};

/** Start the same step again for the company (a new job; the failed one stays in the history). */
export function retryJob(kind: FailedJob["kind"], companyId: string) {
  if (kind === "crawl") return crawlApi.start(companyId);
  if (kind === "ai_research") return researchApi.start(companyId);
  return opportunityApi.discover(companyId);
}

export function QueueStatusCard({ queue }: { queue: QueueStatus | null }) {
  const rows: { key: keyof QueueStatus; label: string; hint: string }[] = [
    { key: "crawl", label: "Website research", hint: "Reading company websites" },
    { key: "ai_research", label: "AI research", hint: "One at a time on the local model" },
    { key: "discovery", label: "Opportunity discovery", hint: "Shares the local model's queue" },
  ];
  return (
    <Card>
      <CardHeader title="Job queue" />
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => {
          const q = queue?.[r.key];
          return (
            <li key={r.key} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
              <div>
                <p className="font-medium text-slate-800">{r.label}</p>
                <p className="text-xs text-slate-500">{r.hint}</p>
              </div>
              <div className="flex gap-2 text-xs">
                {q ? (
                  <>
                    <Badge tone={q.running ? "blue" : "slate"}>{q.running} running</Badge>
                    <Badge tone={q.pending ? "amber" : "slate"}>{q.pending} waiting</Badge>
                  </>
                ) : (
                  "–"
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

export function FailedJobsCard({
  items,
  windowDays,
  onRetried,
  limit,
}: {
  items: FailedJob[] | null;
  windowDays: number;
  onRetried: () => void;
  limit?: number;
}) {
  const { can } = useAuth();
  const [confirm, dialog] = useConfirm();
  const [message, setMessage] = useState<{ tone: "red" | "amber"; text: string } | null>(null);
  const shown = limit ? items?.slice(0, limit) : items;

  async function retry(job: FailedJob) {
    const ok = await confirm({
      title: `Retry ${KIND_IN_SENTENCE[job.kind]} for ${job.company_name}?`,
      body: job.kind === "crawl" ? "The website is read again." : "The local model runs again; this can take several minutes.",
      confirmLabel: "Retry",
    });
    if (!ok) return;
    try {
      await retryJob(job.kind, job.company_id);
      setMessage({ tone: "amber", text: `${KIND_LABEL[job.kind]} started again for ${job.company_name}.` });
      onRetried();
    } catch (e) {
      setMessage({ tone: "red", text: e instanceof Error ? e.message : "Could not retry" });
    }
  }

  return (
    <Card>
      {dialog}
      <CardHeader title={`Failed jobs (last ${windowDays} days, not yet resolved)`} />
      {message && (
        <div className="px-5 pt-3">
          <Alert tone={message.tone}>{message.text}</Alert>
        </div>
      )}
      {items && items.length === 0 && (
        <EmptyState title="No failed jobs">Jobs that fail and have not succeeded since are listed here.</EmptyState>
      )}
      <ul className="divide-y divide-slate-100">
        {shown?.map((job) => (
          <li key={job.job_id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm">
            <div className="min-w-0">
              <Link href={`/companies/${job.company_id}`} className="font-medium text-brand-700 hover:underline">
                {job.company_name}
              </Link>
              <span className="ml-2 text-xs text-slate-500">{KIND_LABEL[job.kind]}</span>
              <p className="text-xs text-red-700">{job.error ?? "Failed"}</p>
              {job.finished_at && <p className="text-xs text-slate-400">{new Date(job.finished_at).toLocaleString()}</p>}
            </div>
            {can("research") && (
              <Button variant="secondary" onClick={() => void retry(job)}>
                Retry
              </Button>
            )}
          </li>
        ))}
      </ul>
      {limit && items && items.length > limit && (
        <p className="border-t border-slate-100 px-5 py-2 text-xs">
          <Link href="/research" className="text-brand-700 hover:underline">
            All {items.length} failed jobs
          </Link>
        </p>
      )}
    </Card>
  );
}

const ACTION_LABEL: Record<string, string> = {
  "company.created": "added a company",
  "company.updated": "updated a company",
  "company.deleted": "deleted a company",
  "company.website_added": "added a website",
  "company.website_updated": "updated a website",
  "company.website_removed": "removed a website",
  "company.website_discovery": "checked a company's website",
  "import.uploaded": "uploaded a file",
  "import.confirmed": "started an import",
  "import.completed": "finished an import",
  "import.completed_with_errors": "finished an import with errors",
  "import.failed": "an import failed",
  "crawl.requested": "started website research",
  "crawl.cancel_requested": "cancelled website research",
  "research.requested": "started AI research",
  "research.completed": "finished AI research",
  "research.failed": "AI research failed",
  "opportunities.discovery_requested": "started opportunity discovery",
  "opportunities.discovery_completed": "finished opportunity discovery",
  "opportunities.discovery_failed": "opportunity discovery failed",
  "opportunity.accepted": "accepted an opportunity",
  "opportunity.rejected": "rejected an opportunity",
  "opportunity.needs_more_info": "asked for more information on an opportunity",
  "opportunity.edited": "edited an opportunity",
  "icp.version_created": "saved an ICP version",
  "icp.activated": "activated an ICP version",
  "product.saved": "saved a product",
  "product.deleted": "deleted a product",
  "settings.organization_saved": "updated the company profile",
};

function activityLink(a: ActivityItem): string | null {
  if (!a.entity_id) return null;
  if (a.entity_type === "company") return `/companies/${a.entity_id}`;
  if (a.entity_type === "opportunity") return `/opportunities/${a.entity_id}`;
  if (a.entity_type === "import_job" || a.entity_type === "import") return `/imports/${a.entity_id}`;
  return null;
}

export function ActivityList({ items }: { items: ActivityItem[] }) {
  if (items.length === 0) return <EmptyState title="No activity yet">Imports, research and reviews appear here.</EmptyState>;
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((a, i) => {
        const href = activityLink(a);
        const label = ACTION_LABEL[a.action] ?? a.action.replace(/[._]/g, " ");
        return (
          <li key={i} className="flex items-start justify-between gap-3 px-5 py-2.5 text-sm">
            <p className="text-slate-700">
              <span className="font-medium">{a.actor === "system" ? "Nexora" : a.actor}</span>{" "}
              {href ? (
                <Link href={href} className="text-brand-700 hover:underline">
                  {label}
                </Link>
              ) : (
                label
              )}
            </p>
            <time className="shrink-0 text-xs text-slate-400" dateTime={a.occurred_at}>
              {new Date(a.occurred_at).toLocaleString()}
            </time>
          </li>
        );
      })}
    </ul>
  );
}

// ---- a unified view of crawl and AI jobs ------------------------------------------------------

export interface JobRow {
  id: string;
  kind: FailedJob["kind"];
  companyId: string;
  companyName: string;
  status: string;
  createdAt: string;
  startedAt: string | null;
  finishedAt: string | null;
  detail: string | null;
  error: string | null;
  progress: number | null; // 0-100 for crawls
}

export function crawlRow(j: CrawlJob): JobRow {
  return {
    id: j.id,
    kind: "crawl",
    companyId: j.company.id,
    companyName: j.company.company_name,
    status: j.status,
    createdAt: j.created_at,
    startedAt: j.started_at,
    finishedAt: j.finished_at,
    detail:
      `${j.pages_fetched} of ${j.pages_discovered} pages read` +
      (j.pages_blocked ? ` · ${j.pages_blocked} blocked` : "") +
      (j.pages_failed ? ` · ${j.pages_failed} failed` : ""),
    error: j.error_message,
    progress: j.status === "running" || j.status === "pending" ? j.progress_percent : null,
  };
}

export function aiRow(j: ResearchJob): JobRow {
  const created = j.warnings?.find((w) => w.type === "opportunities_created")?.count;
  const parts = [
    j.model_name,
    j.reused_result ? "earlier result reused" : null,
    j.kind === "opportunity_discovery" && created != null ? `${created} opportunit${created === 1 ? "y" : "ies"}` : null,
    j.prompt_tokens ? `${j.prompt_tokens + (j.completion_tokens ?? 0)} tokens` : null,
  ];
  return {
    id: j.id,
    kind: j.kind === "opportunity_discovery" ? "discovery" : "ai_research",
    companyId: j.company.id,
    companyName: j.company.company_name,
    status: j.status,
    createdAt: j.created_at,
    startedAt: j.started_at,
    finishedAt: j.finished_at,
    detail: parts.filter(Boolean).join(" · ") || null,
    error: j.error_message,
    progress: null,
  };
}

const STATUS_TONE: Record<string, "green" | "blue" | "amber" | "red" | "slate"> = {
  completed: "green",
  partial: "amber",
  running: "blue",
  pending: "slate",
  failed: "red",
  cancelled: "slate",
};
const STATUS_TEXT: Record<string, string> = {
  completed: "Completed",
  partial: "Partly done",
  running: "Running",
  pending: "Waiting",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function duration(job: JobRow): string {
  if (!job.startedAt) return "—";
  const end = job.finishedAt ? new Date(job.finishedAt).getTime() : Date.now();
  const s = Math.max(0, Math.round((end - new Date(job.startedAt).getTime()) / 1000));
  const text = s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
  return job.finishedAt ? text : `${text} so far`;
}

export function JobTable({ rows, showCompany = true, onRetried }: { rows: JobRow[]; showCompany?: boolean; onRetried?: () => void }) {
  const { can } = useAuth();
  const [confirm, dialog] = useConfirm();
  const [message, setMessage] = useState<{ tone: "red" | "amber"; text: string } | null>(null);

  async function retry(job: JobRow) {
    if (
      !(await confirm({ title: `Start ${KIND_IN_SENTENCE[job.kind]} again for ${job.companyName}?`, confirmLabel: "Start again" }))
    )
      return;
    try {
      await retryJob(job.kind, job.companyId);
      setMessage({ tone: "amber", text: `${KIND_LABEL[job.kind]} started again for ${job.companyName}.` });
      onRetried?.();
    } catch (e) {
      setMessage({ tone: "red", text: e instanceof Error ? e.message : "Could not start it again" });
    }
  }

  if (rows.length === 0) return <EmptyState title="No jobs yet" />;
  return (
    <div className="overflow-x-auto">
      {dialog}
      {message && (
        <div className="px-5 pt-3">
          <Alert tone={message.tone}>{message.text}</Alert>
        </div>
      )}
      <table className="w-full min-w-[680px] text-left text-sm">
        <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            {showCompany && <th className="px-5 py-3 font-medium">Company</th>}
            <th className="px-5 py-3 font-medium">Step</th>
            <th className="px-5 py-3 font-medium">Status</th>
            <th className="px-5 py-3 font-medium">Duration</th>
            <th className="px-5 py-3 font-medium">Started</th>
            <th className="px-5 py-3 font-medium" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((j) => (
            <tr key={`${j.kind}-${j.id}`} className="align-top">
              {showCompany && (
                <td className="px-5 py-3">
                  <Link href={`/companies/${j.companyId}`} className="font-medium text-brand-700 hover:underline">
                    {j.companyName}
                  </Link>
                </td>
              )}
              <td className="px-5 py-3 text-slate-700">
                {KIND_LABEL[j.kind]}
                {j.detail && <p className="text-xs text-slate-500">{j.detail}</p>}
                {j.error && <p className="text-xs text-red-700">{j.error}</p>}
              </td>
              <td className="px-5 py-3">
                <Badge tone={STATUS_TONE[j.status] ?? "slate"}>{STATUS_TEXT[j.status] ?? j.status}</Badge>
                {j.progress != null && (
                  <div
                    className="mt-1.5 h-1.5 w-24 rounded bg-slate-100"
                    role="progressbar"
                    aria-valuenow={j.progress}
                    aria-valuemin={0}
                    aria-valuemax={100}
                  >
                    <div className="h-1.5 rounded bg-brand-600" style={{ width: `${j.progress}%` }} />
                  </div>
                )}
              </td>
              <td className="whitespace-nowrap px-5 py-3 tabular-nums text-slate-600">{duration(j)}</td>
              <td className="whitespace-nowrap px-5 py-3 text-slate-500">{new Date(j.createdAt).toLocaleString()}</td>
              <td className="px-5 py-3 text-right">
                {can("research") && (j.status === "failed" || j.status === "cancelled") && (
                  <Button variant="secondary" onClick={() => void retry(j)}>
                    Retry
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Every crawl, AI research and discovery run for one company, newest first. */
export function ResearchHistory({ companyId, refreshKey }: { companyId: string; refreshKey: number }) {
  const [rows, setRows] = useState<JobRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const [crawls, ai] = await Promise.all([
        crawlApi.list({ company_id: companyId, limit: 50 }),
        request<{ items: ResearchJob[] }>(`/research-jobs?company_id=${encodeURIComponent(companyId)}&limit=50`),
      ]);
      setRows([...crawls.items.map(crawlRow), ...ai.items.map(aiRow)].sort((a, b) => b.createdAt.localeCompare(a.createdAt)));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the history");
    }
  }, [companyId]);
  useEffect(() => {
    void load();
  }, [load, refreshKey]);
  return (
    <Card>
      <CardHeader title="Research history" />
      {error && (
        <div className="px-5 py-3">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
      )}
      {!rows && !error && <LoadingState />}
      {rows && <JobTable rows={rows} showCompany={false} onRetried={() => void load()} />}
    </Card>
  );
}
