"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { CrawlJobRow, isCrawlActive } from "@/components/crawl";
import { Alert, Card, PageHeader, Select } from "@/components/ui";
import { crawlApi, type CrawlJob, type CrawlJobStatus, type Page } from "@/lib/api";

export default function ResearchPage() {
  const [jobs, setJobs] = useState<Page<CrawlJob> | null>(null);
  const [status, setStatus] = useState<CrawlJobStatus | "">("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setJobs(await crawlApi.list({ status: status || undefined, limit: 100 }));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load crawl jobs");
    }
  }, [status]);

  useEffect(() => {
    void load();
  }, [load]);

  const anyActive = jobs?.items.some((j) => isCrawlActive(j.status)) ?? false;
  useEffect(() => {
    if (!anyActive) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [anyActive, load]);

  return (
    <>
      <PageHeader
        title="Research"
        description="Website crawls across all companies. Start research from a company's page."
        action={
          <div className="w-44">
            <Select id="crawl-status" aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as CrawlJobStatus | "")}>
              <option value="">All statuses</option>
              {(["pending", "running", "completed", "partial", "failed", "cancelled"] as const).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </Select>
          </div>
        }
      />
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      <Card>
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3 font-medium">Company</th>
              <th className="px-5 py-3 font-medium">Status</th>
              <th className="px-5 py-3 text-right font-medium">Discovered</th>
              <th className="px-5 py-3 text-right font-medium">Processed</th>
              <th className="px-5 py-3 text-right font-medium">Failed</th>
              <th className="px-5 py-3 text-right font-medium">Blocked</th>
              <th className="px-5 py-3 font-medium">Started</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {jobs?.items.map((job) => (
              <tr key={job.id} className="align-top hover:bg-slate-50">
                <td className="px-5 py-3">
                  <Link href={`/companies/${job.company.id}`} className="font-medium text-brand-700 hover:underline">
                    {job.company.company_name}
                  </Link>
                  <p className="text-xs text-slate-500">{job.start_url.replace(/^https?:\/\//, "")}</p>
                  {job.error_message && <p className="mt-1 max-w-md text-xs text-slate-600">{job.error_message}</p>}
                </td>
                <td className="px-5 py-3">
                  <CrawlJobRow job={job} />
                </td>
                <td className="px-5 py-3 text-right tabular-nums">{job.pages_discovered}</td>
                <td className="px-5 py-3 text-right tabular-nums">{job.pages_processed}</td>
                <td className="px-5 py-3 text-right tabular-nums">{job.pages_failed}</td>
                <td className="px-5 py-3 text-right tabular-nums">{job.pages_blocked}</td>
                <td className="px-5 py-3 text-slate-600">{job.started_at ? new Date(job.started_at).toLocaleString() : "Queued"}</td>
              </tr>
            ))}
            {jobs && jobs.items.length === 0 && (
              <tr>
                <td colSpan={7} className="px-5 py-10 text-center text-slate-500">
                  No research yet. Open a company and choose Start research.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </>
  );
}
