"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, CardHeader } from "@/components/ui";
import { ApiError, qualificationApi, type CategoryScore, type Qualification, type QualificationStatus } from "@/lib/api";

export const STATUS_LABEL: Record<QualificationStatus, string> = {
  strong_fit: "Strong fit",
  potential_fit: "Potential fit",
  weak_fit: "Weak fit",
  disqualified: "Disqualified",
  needs_review: "Needs review",
};

const STATUS_TONE: Record<QualificationStatus, "green" | "blue" | "slate" | "red" | "amber"> = {
  strong_fit: "green",
  potential_fit: "blue",
  weak_fit: "slate",
  disqualified: "red",
  needs_review: "amber",
};

export function QualificationBadge({ status }: { status: QualificationStatus }) {
  return <Badge tone={STATUS_TONE[status]}>{STATUS_LABEL[status]}</Badge>;
}

export function ScoreBar({ value, max = 100 }: { value: number | null; max?: number }) {
  if (value == null) return <span className="text-xs text-slate-400">—</span>;
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const tone = pct >= 75 ? "bg-emerald-500" : pct >= 50 ? "bg-brand-600" : pct >= 25 ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100">
        <div className={`h-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular-nums text-xs text-slate-600">{max === 100 ? value.toFixed(0) : `${Math.round(pct)}%`}</span>
    </div>
  );
}

export function Breakdown({ categories }: { categories: CategoryScore[] }) {
  return (
    <div className="overflow-x-auto rounded-md border border-slate-100">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2 font-medium">Category</th>
            <th className="px-3 py-2 font-medium">Weight</th>
            <th className="px-3 py-2 font-medium">Score</th>
            <th className="px-3 py-2 font-medium">Why</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {categories.map((c) => (
            <tr key={c.category} className={"align-top " + (c.status === "not_configured" ? "text-slate-400" : "")}>
              <td className="whitespace-nowrap px-3 py-2 font-medium text-slate-700">{c.label}</td>
              <td className="px-3 py-2 tabular-nums">{c.weight}</td>
              <td className="px-3 py-2">
                {c.status === "scored" ? (
                  <ScoreBar value={c.score} max={1} />
                ) : (
                  <Badge tone={c.status === "unknown" ? "amber" : "slate"}>{c.status === "unknown" ? "Unknown" : "Not configured"}</Badge>
                )}
              </td>
              <td className="px-3 py-2 text-slate-600">
                {c.explanation}
                {c.evidence.length > 0 && (
                  <ul className="mt-1 space-y-0.5 text-xs text-slate-500">
                    {c.evidence.slice(0, 3).map((e, i) => (
                      <li key={i}>
                        “{e.term}” in {e.source}: <span className="italic">{e.text.slice(0, 120)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Company page: the current qualification against the active ICP. */
export function QualificationCard({ companyId, refreshKey }: { companyId: string; refreshKey: number }) {
  const [current, setCurrent] = useState<Qualification | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showText, setShowText] = useState(false);

  const load = useCallback(async () => {
    try {
      setCurrent((await qualificationApi.company(companyId)).current);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the qualification");
    } finally {
      setLoaded(true);
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  async function recalculate() {
    setBusy(true);
    setError(null);
    try {
      setCurrent(await qualificationApi.qualify(companyId));
    } catch (e) {
      const noIcp = e instanceof ApiError && (e.body as { detail?: { reason?: string } })?.detail?.reason === "no_active_icp";
      setError(noIcp ? "no_icp" : e instanceof Error ? e.message : "Could not score the company");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="ICP qualification"
        action={
          <Button variant="secondary" disabled={busy} onClick={() => void recalculate()}>
            {busy ? "Scoring…" : current ? "Recalculate" : "Score now"}
          </Button>
        }
      />
      <div className="space-y-4 px-5 py-4">
        {error === "no_icp" ? (
          <Alert tone="amber">
            No Ideal Customer Profile is active yet. <Link href="/settings/icp" className="font-medium underline">Configure the ICP</Link> to score companies.
          </Alert>
        ) : (
          error && <Alert>{error}</Alert>
        )}
        {loaded && !current && !error && (
          <p className="text-sm text-slate-500">
            Not scored yet. Companies are scored automatically against the active ICP; use Score now to do it immediately.
          </p>
        )}
        {current && (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <QualificationBadge status={current.qualification_status} />
              <span className="text-2xl font-semibold tabular-nums text-slate-900">
                {current.icp_score != null ? current.icp_score.toFixed(0) : "—"}
                <span className="text-sm font-normal text-slate-400">/100</span>
              </span>
              <span className="text-xs text-slate-500">
                {Math.round((current.coverage ?? 0) * 100)}% of the scoring weight known · ICP version {current.icp_version} ·{" "}
                {new Date(current.created_at).toLocaleString()}
              </span>
            </div>
            {current.disqualification_reasons && (
              <Alert>
                <p className="font-medium">Disqualified (hard rule, independent of the score):</p>
                <ul className="mt-1 list-disc pl-5">
                  {current.disqualification_reasons.map((d, i) => (
                    <li key={i}>
                      {d.reason} — found in {d.source}: “{d.matched.slice(0, 100)}”
                    </li>
                  ))}
                </ul>
              </Alert>
            )}
            {current.qualification_status === "needs_review" && (
              <Alert tone="amber">
                Too little is known to score this company reliably. Missing information is never counted against it; research its website
                or complete its details.
              </Alert>
            )}
            {current.score_breakdown && <Breakdown categories={current.score_breakdown} />}
            {!!current.signal_adjustments?.length && (
              <div className="flex flex-wrap gap-2 text-xs">
                {current.signal_adjustments.map((a, i) => (
                  <Badge key={i} tone={a.points > 0 ? "green" : "red"}>
                    {a.points > 0 ? "+" : ""}
                    {a.points} “{a.term}”
                  </Badge>
                ))}
              </div>
            )}
            {!!current.missing_information?.length && (
              <div className="rounded-md bg-slate-50 px-4 py-3 text-sm text-slate-700">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Unknown (not scored)</p>
                <ul className="mt-1 list-disc pl-5">
                  {current.missing_information.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
            <button className="text-xs text-brand-700 hover:underline" onClick={() => setShowText((v) => !v)}>
              {showText ? "Hide" : "Show"} full explanation
            </button>
            {showText && (
              <pre className="whitespace-pre-wrap rounded-md bg-slate-50 p-3 font-sans text-xs text-slate-700">{current.explanation}</pre>
            )}
            <p className="text-xs text-slate-400">
              Scored by fixed rules ({current.engine_version}); the same inputs and ICP version always give the same result. Input hash{" "}
              {current.input_hash?.slice(0, 12)}.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}
