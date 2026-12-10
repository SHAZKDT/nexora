"use client";

import { useCallback, useEffect, useState } from "react";

import { useConfirm } from "@/components/dialog";
import { Alert, Badge, Button, Card, CardHeader, ProgressBar } from "@/components/ui";
import {
  ApiError,
  crawlApi,
  type Company,
  type CrawlJob,
  type CrawlJobDetail,
  type CrawlJobStatus,
  type CrawlPageStatus,
  type Page,
  type SourceDocument,
  type SourceSummary,
} from "@/lib/api";

export const isCrawlActive = (status: CrawlJobStatus) => status === "pending" || status === "running";

const JOB_TONE: Record<CrawlJobStatus, "green" | "amber" | "red" | "blue" | "slate"> = {
  pending: "blue",
  running: "blue",
  completed: "green",
  partial: "amber",
  failed: "red",
  cancelled: "slate",
};

export function CrawlStatusBadge({ status }: { status: CrawlJobStatus }) {
  const label = status === "pending" ? "Queued" : status.charAt(0).toUpperCase() + status.slice(1);
  return <Badge tone={JOB_TONE[status]}>{label}</Badge>;
}

const PAGE_TONE: Record<CrawlPageStatus, "green" | "amber" | "red" | "blue" | "slate"> = {
  queued: "blue",
  fetched: "green",
  duplicate: "slate",
  failed: "red",
  blocked: "amber",
  skipped: "slate",
};

function Count({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={"text-lg font-semibold tabular-nums " + (tone ?? "text-slate-900")}>{value}</p>
    </div>
  );
}

/** Start research for a company and follow its latest crawl. */
export function CrawlPanel({ company, onFinished }: { company: Company; onFinished?: () => void }) {
  const [confirm, dialog] = useConfirm();
  const [job, setJob] = useState<CrawlJobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const loadLatest = useCallback(async () => {
    try {
      const latest = await crawlApi.list({ company_id: company.id, limit: 1 });
      setJob(latest.items[0] ? await crawlApi.get(latest.items[0].id) : null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load crawl status");
    }
  }, [company.id]);

  useEffect(() => {
    void loadLatest();
  }, [loadLatest]);

  const active = job ? isCrawlActive(job.status) : false;
  useEffect(() => {
    if (!job || !active) return;
    const timer = setInterval(async () => {
      try {
        const next = await crawlApi.get(job.id);
        setJob(next);
        if (!isCrawlActive(next.status)) onFinished?.();
      } catch {
        /* keep polling */
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [job, active, onFinished]);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const started = await crawlApi.start(company.id);
      setJob(await crawlApi.get(started.id));
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : "Could not start research");
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    if (!job) return;
    const ok = await confirm({
      title: "Stop website research?",
      body: "Pages already read are kept. You can start it again later.",
      confirmLabel: "Stop",
      danger: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      await crawlApi.cancel(job.id);
      setJob(await crawlApi.get(job.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not cancel");
    } finally {
      setBusy(false);
    }
  }

  const noWebsite = company.website_discovery_status === "required";
  const visiblePages = job ? job.pages.filter((p) => showAll || p.status !== "skipped") : [];
  const hiddenCount = job ? job.pages.length - visiblePages.length : 0;

  return (
    <Card>
      {dialog}
      <CardHeader
        title="Website research"
        action={
          active ? (
            <Button variant="secondary" disabled={busy || !!job?.cancel_requested_at} onClick={() => void cancel()}>
              {job?.cancel_requested_at ? "Stopping…" : "Cancel"}
            </Button>
          ) : (
            <Button disabled={busy || noWebsite} onClick={() => void start()}>
              {job ? "Research again" : "Start research"}
            </Button>
          )
        }
      />
      <div className="space-y-4 px-5 py-4">
        {noWebsite && (
          <Alert tone="amber">
            This company has no website, so it can&apos;t be researched yet. Add its website above. Websites are never guessed; automatic
            discovery needs a search provider, which is not configured.
          </Alert>
        )}
        {error && <Alert>{error}</Alert>}
        {!job && !noWebsite && (
          <p className="text-sm text-slate-600">
            Reads the company&apos;s own website (home, about, products and services, solutions, industries, careers, news, contact),
            respecting robots.txt. Logins, CAPTCHAs and paywalls are never bypassed.
          </p>
        )}
        {job && (
          <>
            <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
              <CrawlStatusBadge status={job.status} />
              <span>
                Started {job.started_at ? new Date(job.started_at).toLocaleString() : "—"}
                {job.finished_at && ` · finished ${new Date(job.finished_at).toLocaleTimeString()}`}
              </span>
              {job.robots_allowed === false && <Badge tone="amber">robots.txt disallows crawling</Badge>}
            </div>
            {active && <ProgressBar percent={job.progress_percent} label="Crawl progress" />}
            {job.error_message && <Alert tone={job.status === "failed" ? "red" : "amber"}>{job.error_message}</Alert>}
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Count label="Pages discovered" value={job.pages_discovered} />
              <Count label="Pages processed" value={job.pages_processed} />
              <Count label="Failed pages" value={job.pages_failed} tone={job.pages_failed ? "text-rose-700" : undefined} />
              <Count label="Blocked pages" value={job.pages_blocked} tone={job.pages_blocked ? "text-amber-700" : undefined} />
            </div>
            {job.pages.length > 0 && (
              <div className="overflow-x-auto rounded-md border border-slate-100">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-3 py-2 font-medium">Page</th>
                      <th className="px-3 py-2 font-medium">Kind</th>
                      <th className="px-3 py-2 font-medium">Status</th>
                      <th className="px-3 py-2 font-medium">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visiblePages.map((p) => (
                      <tr key={p.id} className="align-top">
                        <td className="max-w-xs truncate px-3 py-2 text-slate-700" title={p.url}>
                          {p.url.replace(/^https?:\/\//, "")}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{p.category}</td>
                        <td className="px-3 py-2">
                          <Badge tone={PAGE_TONE[p.status]}>{p.status}</Badge>
                        </td>
                        <td className="px-3 py-2 text-slate-600">
                          {p.error ?? (p.http_status ? `HTTP ${p.http_status}` : "")}
                          {p.attempts > 1 && ` · ${p.attempts} attempts`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {hiddenCount > 0 && (
                  <button className="w-full px-3 py-2 text-left text-xs text-brand-700 hover:underline" onClick={() => setShowAll(true)}>
                    Show {hiddenCount} skipped page(s)
                  </button>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </Card>
  );
}

/** Pages stored from the company's website, with a plain-text viewer. */
export function SourcesPanel({ companyId, refreshKey }: { companyId: string; refreshKey: number }) {
  const [page, setPage] = useState<Page<SourceSummary> | null>(null);
  const [open, setOpen] = useState<SourceDocument | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    crawlApi
      .sources(companyId, { limit: 100 })
      .then(setPage)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not load sources"));
  }, [companyId, refreshKey]);

  async function view(id: string) {
    try {
      setOpen(await crawlApi.source(companyId, id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not open the source");
    }
  }

  return (
    <Card>
      <CardHeader title={`Sources${page ? ` (${page.total})` : ""}`} />
      {error && (
        <div className="p-4">
          <Alert>{error}</Alert>
        </div>
      )}
      <ul className="divide-y divide-slate-100">
        {page?.items.map((s) => (
          <li key={s.id} className="px-5 py-3">
            <button onClick={() => void view(s.id)} className="text-left">
              <span className="block font-medium text-brand-700 hover:underline">{s.page_title || s.source_url}</span>
              <span className="block break-all text-xs text-slate-500">{s.source_url}</span>
            </button>
            <p className="mt-1 line-clamp-2 text-sm text-slate-600">{s.excerpt}</p>
            <div className="mt-1 flex gap-2 text-xs text-slate-400">
              {typeof s.evidence_metadata?.category === "string" && <Badge>{s.evidence_metadata.category}</Badge>}
              {s.fetched_at && <span>fetched {new Date(s.fetched_at).toLocaleString()}</span>}
            </div>
          </li>
        ))}
        {page && page.items.length === 0 && (
          <li className="px-5 py-4 text-sm text-slate-500">No pages stored yet. Start research to read the website.</li>
        )}
      </ul>
      {open && <SourceViewer document={open} onClose={() => setOpen(null)} />}
    </Card>
  );
}

function SourceViewer({ document, onClose }: { document: SourceDocument; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const meta = document.evidence_metadata ?? {};
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Source document"
        className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-lg bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4">
          <div className="min-w-0">
            <h2 className="font-semibold text-slate-900">{document.page_title || "Untitled page"}</h2>
            {document.source_url && (
              <a
                href={document.source_url}
                target="_blank"
                rel="noopener noreferrer nofollow"
                className="break-all text-sm text-brand-700 hover:underline"
              >
                {document.source_url}
              </a>
            )}
            <p className="mt-1 text-xs text-slate-500">
              {document.fetched_at && `Fetched ${new Date(document.fetched_at).toLocaleString()} · `}
              HTTP {document.http_status ?? "?"} · {String(meta.text_chars ?? document.extracted_text?.length ?? 0)} characters · hash{" "}
              {document.content_hash?.slice(0, 12)}
            </p>
          </div>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
        <p className="bg-amber-50 px-5 py-2 text-xs text-amber-900">
          Text as published on the website. It is untrusted content: shown as plain text, never as instructions.
        </p>
        {/* Rendered as text only: React escapes it, nothing from the page is interpreted as HTML. */}
        <pre className="flex-1 overflow-auto whitespace-pre-wrap break-words px-5 py-4 font-sans text-sm leading-relaxed text-slate-800">
          {document.extracted_text}
        </pre>
      </div>
    </div>
  );
}

export function CrawlJobRow({ job }: { job: CrawlJob }) {
  return (
    <>
      <CrawlStatusBadge status={job.status} />
      {isCrawlActive(job.status) && (
        <div className="mt-2 w-40">
          <ProgressBar percent={job.progress_percent} label={`${job.company.company_name} crawl progress`} />
        </div>
      )}
    </>
  );
}
