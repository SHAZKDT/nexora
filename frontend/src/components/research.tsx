"use client";

import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, CardHeader } from "@/components/ui";
import { researchApi, type CompanyResearch, type EvidenceRecord, type ResearchJob } from "@/lib/api";

const SECTIONS: { key: keyof CompanyResearch; label: string; hint?: string }[] = [
  { key: "products_and_services", label: "Products and services" },
  { key: "industries_served", label: "Industries served" },
  { key: "customer_segments", label: "Customer segments" },
  { key: "locations", label: "Geographic presence" },
  { key: "technologies", label: "Technologies mentioned" },
  { key: "operational_signals", label: "Operational activities" },
  { key: "growth_signals", label: "Growth signals" },
  { key: "expansion_signals", label: "Expansion signals" },
  { key: "hiring_signals", label: "Hiring signals" },
  { key: "digital_transformation_signals", label: "Digital transformation signals" },
  { key: "potential_challenges", label: "Potential challenges", hint: "Hypotheses, not facts" },
];

export const VERIFICATION: Record<string, { tone: "green" | "amber" | "red" | "slate"; label: string; title: string }> = {
  verified: { tone: "green", label: "Verified", title: "The excerpt was found in the cited page" },
  partial: { tone: "amber", label: "Partly found", title: "Most of the excerpt's words are in the cited page" },
  not_found: { tone: "red", label: "Not found", title: "The excerpt is not in the cited page: treat the claim as unconfirmed" },
  unknown_source: { tone: "red", label: "Unknown source", title: "The model cited a page that was not provided" },
};

const CONFIDENCE_TONE = { high: "green", medium: "blue", low: "amber", unknown: "slate" } as const;

export function seconds(ms: number | null) {
  if (ms == null) return "—";
  const s = Math.round(ms / 1000);
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
}

export function Elapsed({ since }: { since: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return <>{seconds(now - new Date(since).getTime())}</>;
}

function EvidenceTable({ evidence }: { evidence: EvidenceRecord[] }) {
  return (
    <div className="overflow-x-auto rounded-md border border-slate-100">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2 font-medium">Claim</th>
            <th className="px-3 py-2 font-medium">Excerpt from the website</th>
            <th className="px-3 py-2 font-medium">Type</th>
            <th className="px-3 py-2 font-medium">Check</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {evidence.map((e, i) => {
            const check = VERIFICATION[e.verification ?? ""] ?? { tone: "slate" as const, label: "—", title: "" };
            return (
              <tr key={i} className="align-top">
                <td className="px-3 py-2 text-slate-800">{e.claim}</td>
                <td className="px-3 py-2 text-slate-600">
                  {e.supporting_excerpt && <q className="italic">{e.supporting_excerpt}</q>}
                  {e.source_url && (
                    <a
                      href={e.source_url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="mt-1 block break-all text-xs text-brand-700 hover:underline"
                    >
                      {e.source_url}
                    </a>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-slate-600">
                  {e.evidence_type === "direct_fact" ? "Stated" : e.evidence_type === "inference" ? "Inferred" : "—"}
                  {e.confidence != null && <span className="block text-xs text-slate-400">{Math.round(e.confidence * 100)}%</span>}
                </td>
                <td className="px-3 py-2">
                  <span title={check.title}>
                    <Badge tone={check.tone}>{check.label}</Badge>
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** AI research results for a company, with the status of the latest research run. */
export function ResearchFindings({ companyId, refreshKey }: { companyId: string; refreshKey: number }) {
  const [job, setJob] = useState<ResearchJob | null>(null);
  const [research, setResearch] = useState<CompanyResearch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [jobs, results] = await Promise.all([researchApi.jobs(companyId), researchApi.results(companyId)]);
      setJob(jobs.items[0] ?? null);
      setResearch(results.items[0] ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load research");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const active = job?.status === "pending" || job?.status === "running";
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [active, load]);

  async function analyse() {
    setBusy(true);
    setError(null);
    try {
      setJob(await researchApi.start(companyId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the analysis");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Research findings"
        action={
          <Button variant="secondary" disabled={busy || active} onClick={() => void analyse()}>
            {active ? "Analysing…" : "Analyze with AI"}
          </Button>
        }
      />
      <div className="space-y-5 px-5 py-4">
        {error && <Alert>{error}</Alert>}

        {job && active && (
          <Alert tone="amber">
            {job.status === "pending" ? "Waiting for the AI worker…" : "The local AI model is reading the website pages…"}{" "}
            {job.started_at && (
              <>
                Running for <Elapsed since={job.started_at} />.
              </>
            )}{" "}
            On a computer without a GPU this takes several minutes.
          </Alert>
        )}
        {job?.status === "failed" && <Alert>AI research failed: {job.error_message}</Alert>}
        {job?.warnings?.some((w) => w.type === "possible_prompt_injection") && (
          <Alert tone="amber">
            Some website text addressed AI systems directly (for example &quot;ignore previous instructions&quot;). It was removed
            before analysis.
          </Alert>
        )}

        {!research && !active && !job && (
          <p className="text-sm text-slate-500">
            No findings yet. They are produced by the local AI model from the stored website pages, automatically after website
            research, or with Analyze with AI.
          </p>
        )}

        {research && (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Badge tone={CONFIDENCE_TONE[research.research_confidence]}>Confidence: {research.research_confidence}</Badge>
              <span>
                {research.model_name} · {seconds(research.duration_ms)}
                {research.prompt_tokens != null && ` · ${research.prompt_tokens} + ${research.completion_tokens} tokens`} ·{" "}
                {new Date(research.created_at).toLocaleString()}
              </span>
              {job?.reused_result && <Badge>Website unchanged: previous analysis reused</Badge>}
            </div>
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Company overview</h3>
              <p className="mt-1 text-sm text-slate-800">{research.company_summary || "Unknown"}</p>
            </div>
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Business model</h3>
              <p className="mt-1 text-sm text-slate-800">{research.business_model || "Unknown"}</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {SECTIONS.map(({ key, label, hint }) => {
                const items = (research[key] as string[] | null) ?? [];
                return (
                  <div key={key}>
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      {label} {hint && <span className="font-normal normal-case text-amber-700">· {hint}</span>}
                    </h3>
                    {items.length ? (
                      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-slate-800">
                        {items.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-sm text-slate-400">None found in the website pages</p>
                    )}
                  </div>
                );
              })}
            </div>
            {!!research.unknown_information?.length && (
              <div className="rounded-md bg-slate-50 px-4 py-3">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Unknown (not on the website)</h3>
                <p className="mt-1 text-sm text-slate-700">{research.unknown_information.join(" · ")}</p>
              </div>
            )}
            {!!research.evidence_references?.length && (
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Evidence</h3>
                <EvidenceTable evidence={research.evidence_references} />
              </div>
            )}
            <p className="text-xs text-slate-400">
              AI-generated from the company&apos;s website. Claims marked &quot;Not found&quot; could not be matched to the website text
              and should be treated as unconfirmed.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}
