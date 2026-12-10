"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Elapsed, VERIFICATION, seconds } from "@/components/research";
import { Alert, Badge, Button, Card, CardHeader, Select } from "@/components/ui";
import {
  opportunityApi,
  type Opportunity,
  type OpportunityEvidence,
  type ProblemBasis,
  type RejectionReason,
  type ResearchJob,
  type ReviewStatus,
} from "@/lib/api";

export const REVIEW_LABEL: Record<ReviewStatus, string> = {
  pending_review: "To review",
  accepted: "Accepted",
  rejected: "Rejected",
  needs_more_info: "Needs more info",
};
const REVIEW_TONE = { pending_review: "blue", accepted: "green", rejected: "red", needs_more_info: "amber" } as const;

export const BASIS_LABEL: Record<ProblemBasis, { label: string; title: string; tone: "green" | "blue" | "amber" }> = {
  verified_fact: { label: "Verified fact", title: "A verified excerpt from the website states the problem directly", tone: "green" },
  inference: { label: "Inference", title: "Reasoned from cited facts; not stated directly", tone: "blue" },
  hypothesis: { label: "Hypothesis", title: "Plausible but unconfirmed: confirm it with the company", tone: "amber" },
};

export const REJECTION_LABEL: Record<RejectionReason, string> = {
  not_relevant: "Not relevant to this company",
  wrong_product: "Wrong product or service",
  insufficient_evidence: "Evidence is too weak",
  incorrect_facts: "The facts are wrong",
  already_customer: "Already a customer",
  bad_timing: "Bad timing",
  other: "Other (explain in notes)",
};

export function ReviewBadge({ status }: { status: ReviewStatus }) {
  return <Badge tone={REVIEW_TONE[status]}>{REVIEW_LABEL[status]}</Badge>;
}

export function BasisBadge({ basis }: { basis: ProblemBasis }) {
  const b = BASIS_LABEL[basis];
  return (
    <span title={b.title}>
      <Badge tone={b.tone}>{b.label}</Badge>
    </span>
  );
}

const LEVEL_COLOR = { high: "bg-emerald-500", medium: "bg-brand-600", low: "bg-amber-500", unknown: "bg-slate-300" } as const;

/** Confidence (0-1) as five dots plus the level, so it reads at a glance. */
export function ConfidenceIndicator({ score, level }: { score: number | null; level: Opportunity["confidence"] }) {
  const filled = score == null ? 0 : Math.max(1, Math.round(score * 5));
  return (
    <span className="inline-flex items-center gap-1.5" title={`Confidence ${score == null ? "unknown" : Math.round(score * 100) + "%"}: how well the evidence supports the problem and the product fit`}>
      <span className="flex gap-0.5">
        {[1, 2, 3, 4, 5].map((i) => (
          <span key={i} className={"h-2 w-2 rounded-full " + (i <= filled ? LEVEL_COLOR[level] : "bg-slate-200")} />
        ))}
      </span>
      <span className="text-xs capitalize text-slate-600">{level}</span>
    </span>
  );
}

const PRIORITY_STYLE = {
  high: "bg-red-50 text-red-700 ring-red-200",
  medium: "bg-amber-50 text-amber-700 ring-amber-200",
  low: "bg-slate-50 text-slate-600 ring-slate-200",
} as const;

export function PriorityIndicator({ score, level }: { score: number | null; level: Opportunity["priority"] }) {
  return (
    <span
      className={"inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ring-1 " + PRIORITY_STYLE[level]}
      title="Priority 0-100: confidence and ICP fit, computed by fixed rules"
    >
      <span className="capitalize">{level}</span>
      {score != null && <span className="tabular-nums opacity-75">{Math.round(score)}</span>}
    </span>
  );
}

/** The website excerpts an opportunity rests on, each with its verification check. */
export function EvidenceViewer({ evidence }: { evidence: OpportunityEvidence[] }) {
  if (evidence.length === 0) return <p className="text-sm text-slate-400">No evidence.</p>;
  return (
    <ol className="space-y-3">
      {evidence.map((e, i) => {
        const check = VERIFICATION[e.verification] ?? { tone: "slate" as const, label: e.verification, title: "" };
        return (
          <li key={i} className="rounded-md border border-slate-100 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              {e.evidence_id && <span className="font-mono text-xs text-slate-400">{e.evidence_id}</span>}
              <span className="font-medium text-slate-800">{e.claim}</span>
              <span title={check.title}>
                <Badge tone={check.tone}>{check.label}</Badge>
              </span>
              <span className="text-xs text-slate-500">{e.evidence_type === "direct_fact" ? "Stated on the page" : "Inferred from the page"}</span>
            </div>
            <blockquote className="mt-2 border-l-2 border-slate-200 pl-3 italic text-slate-600">{e.supporting_excerpt}</blockquote>
            {e.source_url && (
              <a href={e.source_url} target="_blank" rel="noopener noreferrer nofollow" className="mt-1 block break-all text-xs text-brand-700 hover:underline">
                {e.source_url}
              </a>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** Accept, ask for more information, or reject with a reason. */
export function ReviewActions({ item, onChange }: { item: Opportunity; onChange: (o: Opportunity) => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState<RejectionReason | "">("");
  const [notes, setNotes] = useState(item.review_notes ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function review(status: ReviewStatus, rejection_reason?: RejectionReason) {
    setBusy(true);
    setError(null);
    try {
      onChange(await opportunityApi.review(item.id, { status, rejection_reason, notes: notes.trim() || undefined }));
      setRejecting(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the review");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      {error && <Alert>{error}</Alert>}
      <label className="block">
        <span className="mb-1 block text-xs font-medium text-slate-600">Notes</span>
        <textarea
          rows={2}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
          placeholder="Optional: what you know, next step"
        />
      </label>
      {rejecting ? (
        <div className="flex flex-wrap items-end gap-2">
          <div className="w-64">
            <Select id="reject-reason" label="Why reject it?" value={reason} onChange={(e) => setReason(e.target.value as RejectionReason)}>
              <option value="">Choose a reason</option>
              {Object.entries(REJECTION_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </div>
          <Button variant="danger" disabled={!reason || busy || (reason === "other" && !notes.trim())} onClick={() => void review("rejected", reason as RejectionReason)}>
            Reject
          </Button>
          <Button variant="secondary" onClick={() => setRejecting(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy} onClick={() => void review("accepted")}>
            Accept
          </Button>
          <Button variant="secondary" disabled={busy} onClick={() => void review("needs_more_info")}>
            Needs more info
          </Button>
          <Button variant="danger" disabled={busy} onClick={() => setRejecting(true)}>
            Reject…
          </Button>
          {item.review_status !== "pending_review" && (
            <Button variant="secondary" disabled={busy} onClick={() => void review("pending_review")}>
              Back to review
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

const JOB_LABEL: Record<ResearchJob["status"], string> = {
  pending: "Waiting for the AI worker",
  running: "Looking for opportunities",
  completed: "Finished",
  failed: "Failed",
  cancelled: "Cancelled",
};

function jobSummary(job: ResearchJob): string {
  const created = job.warnings?.find((w) => w.type === "opportunities_created")?.count;
  const noFit = job.warnings?.find((w) => w.type === "no_fit")?.detail;
  if (job.status !== "completed") return job.error_message ?? JOB_LABEL[job.status];
  if (job.reused_result) return "Nothing changed since the last run, so the earlier result was kept.";
  if (created) return `${created} new opportunit${created === 1 ? "y" : "ies"} to review.`;
  return noFit ? `No opportunity found: ${noFit}` : "No new opportunity found.";
}

/** Opportunities for one company, on the company page. */
export function CompanyOpportunities({ companyId, refreshKey }: { companyId: string; refreshKey: number }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof opportunityApi.company>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDetails, setShowDetails] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await opportunityApi.company(companyId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load opportunities");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const job = data?.latest_job;
  const active = job && (job.status === "pending" || job.status === "running");
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [active, load]);

  async function discover() {
    setError(null);
    try {
      await opportunityApi.discover(companyId);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start opportunity discovery");
    }
  }

  const dropped = job?.warnings?.filter((w) => w.type === "hypothesis_dropped" || w.type === "claim_removed" || w.type === "product_excluded") ?? [];

  return (
    <Card>
      <CardHeader
        title="Sales opportunities"
        action={
          data && (
            <Button variant="secondary" disabled={!data.can_discover || !!active} onClick={() => void discover()}>
              {data.items.length ? "Look again" : "Find opportunities"}
            </Button>
          )
        }
      />
      <div className="space-y-3 px-5 py-4">
        {error && <Alert>{error}</Alert>}
        {data && !data.can_discover && data.reason && (
          <p className="text-sm text-slate-500">
            {data.reason}{" "}
            {data.reason.includes("products") && (
              <Link href="/settings/products" className="text-brand-700 hover:underline">
                Add products
              </Link>
            )}
          </p>
        )}
        {job && (
          <div className="rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <span className="font-medium">{JOB_LABEL[job.status]}</span>
            {active && job.started_at && (
              <>
                {" "}
                · <Elapsed since={job.started_at} /> (a local model on CPU can take 10 minutes or more)
              </>
            )}
            {!active && (
              <>
                {" "}
                · {jobSummary(job)} {job.duration_ms != null && `· ${seconds(job.duration_ms)}`}
                {job.model_name && ` · ${job.model_name}`}
              </>
            )}
            {dropped.length > 0 && !active && (
              <button className="ml-2 text-brand-700 hover:underline" onClick={() => setShowDetails(!showDetails)}>
                {showDetails ? "Hide" : "Show"} what was filtered out ({dropped.length})
              </button>
            )}
            {showDetails && (
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {dropped.map((w, i) => (
                  <li key={i}>
                    {w.type === "product_excluded" && `${w.product}: ${w.reason}`}
                    {w.type === "hypothesis_dropped" && `"${w.title}" left out: ${w.reason}`}
                    {w.type === "claim_removed" && `Removed from "${w.title}" (${w.kinds?.join(", ")}): "${w.text}"`}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {data?.items.length === 0 && !active && (
          <p className="text-sm text-slate-400">No opportunities yet. Every suggestion must cite evidence from this company&apos;s website.</p>
        )}
        <ul className="divide-y divide-slate-100">
          {data?.items.map((o) => (
            <li key={o.id} className="flex items-start justify-between gap-4 py-3">
              <div className="min-w-0">
                <Link href={`/opportunities/${o.id}`} className="font-medium text-brand-700 hover:underline">
                  {o.opportunity_title}
                </Link>
                <p className="text-sm text-slate-600">{o.business_problem}</p>
                <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <span>{o.matched_product_or_service}</span>
                  <BasisBadge basis={o.problem_basis} />
                  <span>{o.evidence_of_problem.length} evidence</span>
                </p>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1.5">
                <ReviewBadge status={o.review_status} />
                <PriorityIndicator score={o.priority_score} level={o.priority} />
                <ConfidenceIndicator score={o.confidence_score} level={o.confidence} />
              </div>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
