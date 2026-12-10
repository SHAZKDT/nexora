"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import {
  BASIS_LABEL,
  BasisBadge,
  ConfidenceIndicator,
  EvidenceViewer,
  PriorityIndicator,
  REJECTION_LABEL,
  ReviewActions,
  ReviewBadge,
} from "@/components/opportunities";
import { LinesField } from "@/components/terms";
import { Alert, Button, Card, CardHeader, Input, PageHeader, Select } from "@/components/ui";
import { opportunityApi, type Opportunity, type OpportunityEdit, type ProblemBasis } from "@/lib/api";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">{title}</h3>
      {children}
    </div>
  );
}

function Bullets({ items, empty }: { items: string[]; empty: string }) {
  if (items.length === 0) return <p className="text-sm text-slate-400">{empty}</p>;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
      {items.map((i, n) => (
        <li key={n}>{i}</li>
      ))}
    </ul>
  );
}

function TextArea({ label, value, onChange, rows = 3 }: { label: string; value: string; onChange: (v: string) => void; rows?: number }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      <textarea
        rows={rows}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
      />
    </label>
  );
}

const DETAIL_LABEL: Record<string, string> = {
  evidence_strength: "Evidence strength",
  problem_basis: "Problem basis",
  product_match: "Product keyword match",
  product_terms_matched: "Product terms found",
  model_confidence: "Model's own confidence",
  icp_fit: "ICP fit factor",
  icp_status: "ICP status",
  icp_score: "ICP score",
};

export default function OpportunityPage() {
  const { id } = useParams<{ id: string }>();
  const [item, setItem] = useState<Opportunity | null>(null);
  const [draft, setDraft] = useState<OpportunityEdit | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showOriginal, setShowOriginal] = useState(false);

  useEffect(() => {
    opportunityApi.get(id).then(setItem).catch((e) => setError(e instanceof Error ? e.message : "Could not load the opportunity"));
  }, [id]);

  if (error && !item) return <Alert>{error}</Alert>;
  if (!item) return <p className="text-sm text-slate-500">Loading…</p>;

  function startEdit(o: Opportunity) {
    setDraft({
      opportunity_title: o.opportunity_title,
      business_problem: o.business_problem ?? "",
      problem_basis: o.problem_basis,
      proposed_solution: o.proposed_solution ?? "",
      expected_business_outcome: o.expected_business_outcome ?? "",
      assumptions: o.assumptions,
      missing_information: o.missing_information,
      suggested_sales_questions: o.suggested_sales_questions,
    });
  }

  async function saveEdit() {
    if (!draft || !item) return;
    setError(null);
    try {
      const body = Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== "")) as OpportunityEdit;
      setItem(await opportunityApi.edit(item.id, body));
      setDraft(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the changes");
    }
  }

  const original = item.ai_original?._before_first_edit as Record<string, unknown> | undefined;

  return (
    <>
      <div className="mb-2 text-sm">
        <Link href="/opportunities" className="text-brand-700 hover:underline">
          ← Opportunities
        </Link>
      </div>
      <PageHeader
        title={item.opportunity_title}
        description={`${item.company.company_name} · ${item.matched_product_or_service ?? "no product"}`}
        action={
          !draft && (
            <Button variant="secondary" onClick={() => startEdit(item)}>
              Edit
            </Button>
          )
        }
      />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      <div className="mb-4 flex flex-wrap items-center gap-4 text-sm">
        <ReviewBadge status={item.review_status} />
        <span className="flex items-center gap-2">
          <span className="text-slate-500">Priority</span> <PriorityIndicator score={item.priority_score} level={item.priority} />
        </span>
        <span className="flex items-center gap-2">
          <span className="text-slate-500">Confidence</span> <ConfidenceIndicator score={item.confidence_score} level={item.confidence} />
        </span>
        <BasisBadge basis={item.problem_basis} />
        <Link href={`/companies/${item.company.id}`} className="text-brand-700 hover:underline">
          Company page
        </Link>
      </div>
      {item.problem_basis !== "verified_fact" && (
        <div className="mb-4">
          <Alert tone="amber">
            This is {item.problem_basis === "inference" ? "an inference" : "a hypothesis"}: the website does not state the problem directly.
            Confirm it with the company before relying on it.
          </Alert>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {draft ? (
            <Card>
              <CardHeader title="Edit opportunity" />
              <div className="space-y-3 px-5 py-4">
                <Input id="e-title" label="Title" value={draft.opportunity_title ?? ""} onChange={(e) => setDraft({ ...draft, opportunity_title: e.target.value })} />
                <TextArea label="Business problem" value={draft.business_problem ?? ""} onChange={(v) => setDraft({ ...draft, business_problem: v })} />
                <div className="w-64">
                  <Select id="e-basis" label="How well is the problem supported?" value={draft.problem_basis} onChange={(e) => setDraft({ ...draft, problem_basis: e.target.value as ProblemBasis })}>
                    {Object.entries(BASIS_LABEL).map(([value, b]) => (
                      <option key={value} value={value}>
                        {b.label}
                      </option>
                    ))}
                  </Select>
                </div>
                <TextArea label="Proposed solution" value={draft.proposed_solution ?? ""} onChange={(v) => setDraft({ ...draft, proposed_solution: v })} />
                <TextArea label="Expected business outcome" rows={2} value={draft.expected_business_outcome ?? ""} onChange={(v) => setDraft({ ...draft, expected_business_outcome: v })} />
                <LinesField label="Assumptions" value={draft.assumptions ?? []} onChange={(v) => setDraft({ ...draft, assumptions: v })} />
                <LinesField label="Missing information" value={draft.missing_information ?? []} onChange={(v) => setDraft({ ...draft, missing_information: v })} />
                <LinesField label="Sales discovery questions" value={draft.suggested_sales_questions ?? []} onChange={(v) => setDraft({ ...draft, suggested_sales_questions: v })} />
                <p className="text-xs text-slate-500">The AI&apos;s original wording is kept. Evidence and scores cannot be edited.</p>
                <div className="flex gap-2">
                  <Button onClick={() => void saveEdit()}>Save changes</Button>
                  <Button variant="secondary" onClick={() => setDraft(null)}>
                    Cancel
                  </Button>
                </div>
              </div>
            </Card>
          ) : (
            <Card>
              <div className="space-y-4 px-5 py-4">
                <Section title="Business problem">
                  <p className="text-sm text-slate-800">{item.business_problem}</p>
                </Section>
                <Section title={`Proposed solution · ${item.matched_product_or_service ?? ""}`}>
                  <p className="text-sm text-slate-800">{item.proposed_solution || "—"}</p>
                </Section>
                <Section title="Expected business outcome">
                  <p className="text-sm text-slate-800">{item.expected_business_outcome || "—"}</p>
                </Section>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Section title="Assumptions">
                    <Bullets items={item.assumptions} empty="None stated" />
                  </Section>
                  <Section title="Missing information">
                    <Bullets items={item.missing_information} empty="None stated" />
                  </Section>
                </div>
                {item.edited_at && (
                  <p className="text-xs text-slate-500">
                    Edited by {item.edited_by} on {new Date(item.edited_at).toLocaleString()}.{" "}
                    {original && (
                      <button className="text-brand-700 hover:underline" onClick={() => setShowOriginal(!showOriginal)}>
                        {showOriginal ? "Hide" : "Show"} the AI&apos;s original
                      </button>
                    )}
                  </p>
                )}
                {showOriginal && original && (
                  <pre className="overflow-x-auto rounded bg-slate-50 p-3 text-xs text-slate-600">{JSON.stringify(original, null, 2)}</pre>
                )}
              </div>
            </Card>
          )}

          <Card>
            <CardHeader title="Evidence from the company's website" />
            <div className="px-5 py-4">
              <EvidenceViewer evidence={item.evidence_of_problem} />
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Review" />
            <div className="space-y-3 px-5 py-4 text-sm">
              {item.reviewed_at && (
                <p className="text-slate-600">
                  {item.review_status === "rejected" && item.rejection_reason && (
                    <span className="block font-medium text-red-700">{REJECTION_LABEL[item.rejection_reason]}</span>
                  )}
                  By {item.reviewed_by} on {new Date(item.reviewed_at).toLocaleString()}
                  {item.review_notes && <span className="block italic">&ldquo;{item.review_notes}&rdquo;</span>}
                </p>
              )}
              <ReviewActions key={item.review_status} item={item} onChange={setItem} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Sales discovery questions" />
            <div className="px-5 py-4">
              <Bullets items={item.suggested_sales_questions} empty="No questions suggested" />
            </div>
          </Card>

          <Card>
            <CardHeader title="How it was scored" />
            <div className="space-y-2 px-5 py-4 text-sm">
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1">
                {Object.entries(item.score_details ?? {})
                  .filter(([k]) => k in DETAIL_LABEL)
                  .map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-slate-500">{DETAIL_LABEL[k]}</dt>
                      <dd className="tabular-nums text-slate-800">{v == null ? "—" : String(v).replace(/_/g, " ")}</dd>
                    </div>
                  ))}
              </dl>
              {item.score_details?.formula && <p className="text-xs text-slate-500">{String(item.score_details.formula)}</p>}
              <p className="text-xs text-slate-500">
                Scores are computed by fixed rules, not by the AI. Sources:{" "}
                {item.supporting_source_urls.map((u) => (
                  <a key={u} href={u} target="_blank" rel="noopener noreferrer nofollow" className="block break-all text-brand-700 hover:underline">
                    {u}
                  </a>
                ))}
              </p>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
