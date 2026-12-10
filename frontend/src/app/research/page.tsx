"use client";

import { useCallback, useEffect, useState } from "react";

import { aiRow, crawlRow, FailedJobsCard, JobTable, QueueStatusCard, type JobRow } from "@/components/jobs";
import { Card, CardHeader, ErrorState, LoadingState, PageHeader, Select } from "@/components/ui";
import { crawlApi, dashboardApi, request, type FailedJob, type QueueStatus, type ResearchJob } from "@/lib/api";

type Kind = "" | "crawl" | "company_research" | "opportunity_discovery";

export default function JobsPage() {
  const [queue, setQueue] = useState<QueueStatus | null>(null);
  const [failed, setFailed] = useState<{ items: FailedJob[]; window_days: number } | null>(null);
  const [rows, setRows] = useState<JobRow[] | null>(null);
  const [kind, setKind] = useState<Kind>("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const wantCrawl = kind === "" || kind === "crawl";
      const wantAi = kind !== "crawl";
      const aiStatus = status === "partial" ? "completed" : status;
      const [q, f, crawls, ai] = await Promise.all([
        dashboardApi.queue(),
        dashboardApi.failedJobs(),
        wantCrawl ? crawlApi.list({ status: (status || undefined) as never, limit: 50 }) : Promise.resolve({ items: [] }),
        wantAi
          ? request<{ items: ResearchJob[] }>(
              `/research-jobs?limit=50${kind ? `&kind=${kind}` : ""}${aiStatus ? `&status=${aiStatus}` : ""}`,
            )
          : Promise.resolve({ items: [] as ResearchJob[] }),
      ]);
      setQueue(q);
      setFailed(f);
      setRows([...crawls.items.map(crawlRow), ...ai.items.map(aiRow)].sort((a, b) => b.createdAt.localeCompare(a.createdAt)).slice(0, 100));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load jobs");
    }
  }, [kind, status]);

  const busy = !!queue && Object.values(queue).some((q) => q.pending + q.running > 0);

  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => void load(), 5000); // live progress while anything runs
    return () => clearInterval(t);
  }, [busy, load]);

  return (
    <>
      <PageHeader
        title="Jobs"
        description="Website research, AI research and opportunity discovery runs: what is queued, running, finished or failed."
      />
      {error && (
        <div className="mb-4">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
      )}
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <QueueStatusCard queue={queue} />
        {failed ? (
          <FailedJobsCard items={failed.items} windowDays={failed.window_days} onRetried={() => void load()} limit={6} />
        ) : (
          <Card>
            <LoadingState />
          </Card>
        )}
      </div>
      <Card>
        <CardHeader
          title={busy ? "Recent jobs (updating every 5 seconds)" : "Recent jobs"}
          action={
            <div className="flex gap-2">
              <Select id="job-kind" aria-label="Step" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                <option value="">All steps</option>
                <option value="crawl">Website research</option>
                <option value="company_research">AI research</option>
                <option value="opportunity_discovery">Opportunity discovery</option>
              </Select>
              <Select id="job-status" aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">Any status</option>
                <option value="pending">Waiting</option>
                <option value="running">Running</option>
                <option value="completed">Completed</option>
                <option value="failed">Failed</option>
                <option value="cancelled">Cancelled</option>
              </Select>
            </div>
          }
        />
        {!rows && !error && <LoadingState />}
        {rows && <JobTable rows={rows} onRetried={() => void load()} />}
      </Card>
    </>
  );
}
