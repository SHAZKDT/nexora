"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { BasisBadge, ConfidenceIndicator, PriorityIndicator, REVIEW_LABEL, ReviewBadge } from "@/components/opportunities";
import { Alert, Button, Card, Input, PageHeader, Select } from "@/components/ui";
import { opportunityApi, qualificationApi, type OpportunitySort, type OpportunityTable, type Product, type ReviewStatus } from "@/lib/api";

const PAGE = 50;
const STATUSES: ReviewStatus[] = ["pending_review", "needs_more_info", "accepted", "rejected"];

export default function OpportunitiesPage() {
  const [data, setData] = useState<OpportunityTable | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [status, setStatus] = useState<ReviewStatus | "">("");
  const [priority, setPriority] = useState<"" | "high" | "medium" | "low">("");
  const [minConfidence, setMinConfidence] = useState("");
  const [productId, setProductId] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<OpportunitySort>("priority");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void qualificationApi.products().then(setProducts).catch(() => setProducts([]));
  }, []);

  const load = useCallback(async () => {
    try {
      setData(
        await opportunityApi.table({
          review_status: status || undefined,
          priority: priority || undefined,
          min_confidence: minConfidence ? Number(minConfidence) / 100 : undefined,
          product_id: productId || undefined,
          search: search.trim() || undefined,
          sort,
          limit: PAGE,
          offset,
        }),
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load opportunities");
    }
  }, [status, priority, minConfidence, productId, search, sort, offset]);

  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);

  const reset = <T,>(setter: (v: T) => void) => (v: T) => {
    setter(v);
    setOffset(0);
  };
  const counts = data?.status_counts ?? {};
  const all = STATUSES.reduce((n, s) => n + (counts[s] ?? 0), 0);

  return (
    <>
      <PageHeader
        title="Sales opportunities"
        description="Hypotheses from the local AI, each tied to one of our products and to evidence from the company's website. Review every one before acting on it."
      />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      <div className="mb-4 grid gap-4 sm:grid-cols-4">
        {STATUSES.map((s) => (
          <button key={s} onClick={() => reset(setStatus)(status === s ? "" : s)} className="text-left">
            <Card className={"px-5 py-4 " + (status === s ? "ring-2 ring-brand-600" : "")}>
              <p className="text-xs font-medium text-slate-500">{REVIEW_LABEL[s]}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{data ? counts[s] ?? 0 : "–"}</p>
            </Card>
          </button>
        ))}
      </div>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-60">
          <Input id="o-search" type="search" placeholder="Search company, title or product" value={search} onChange={(e) => reset(setSearch)(e.target.value)} />
        </div>
        <div className="w-40">
          <Select id="o-priority" aria-label="Priority" value={priority} onChange={(e) => reset(setPriority)(e.target.value as typeof priority)}>
            <option value="">Any priority</option>
            <option value="high">High priority</option>
            <option value="medium">Medium priority</option>
            <option value="low">Low priority</option>
          </Select>
        </div>
        <div className="w-48">
          <Select id="o-product" aria-label="Product" value={productId} onChange={(e) => reset(setProductId)(e.target.value)}>
            <option value="">Any product</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-40">
          <Input id="o-conf" type="number" min={0} max={100} placeholder="Min confidence %" value={minConfidence} onChange={(e) => reset(setMinConfidence)(e.target.value)} />
        </div>
        <div className="w-48">
          <Select id="o-sort" aria-label="Sort" value={sort} onChange={(e) => reset(setSort)(e.target.value as OpportunitySort)}>
            <option value="priority">To review first, by priority</option>
            <option value="-priority_score">Highest priority</option>
            <option value="-confidence_score">Highest confidence</option>
            <option value="-created_at">Newest</option>
            <option value="company_name">Company A–Z</option>
          </Select>
        </div>
        {status && (
          <Button variant="secondary" onClick={() => reset(setStatus)("")}>
            Show all {all}
          </Button>
        )}
      </div>

      <Card>
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3 font-medium">Opportunity</th>
              <th className="px-5 py-3 font-medium">Product</th>
              <th className="px-5 py-3 font-medium">Priority</th>
              <th className="px-5 py-3 font-medium">Confidence</th>
              <th className="px-5 py-3 font-medium">Review</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data?.items.map((o) => (
              <tr key={o.id} className="align-top hover:bg-slate-50">
                <td className="max-w-lg px-5 py-3">
                  <Link href={`/opportunities/${o.id}`} className="font-medium text-brand-700 hover:underline">
                    {o.opportunity_title}
                  </Link>
                  <p className="text-xs text-slate-500">
                    <Link href={`/companies/${o.company.id}`} className="hover:underline">
                      {o.company.company_name}
                    </Link>
                    {o.company.primary_domain && ` · ${o.company.primary_domain}`}
                  </p>
                  <p className="mt-1 line-clamp-2 text-slate-600">{o.business_problem}</p>
                  <p className="mt-1 flex items-center gap-2 text-xs text-slate-500">
                    <BasisBadge basis={o.problem_basis} /> {o.evidence_of_problem.length} evidence ·{" "}
                    {o.supporting_source_urls.length} page{o.supporting_source_urls.length === 1 ? "" : "s"}
                  </p>
                </td>
                <td className="px-5 py-3 text-slate-700">{o.matched_product_or_service ?? "—"}</td>
                <td className="px-5 py-3"><PriorityIndicator score={o.priority_score} level={o.priority} /></td>
                <td className="px-5 py-3"><ConfidenceIndicator score={o.confidence_score} level={o.confidence} /></td>
                <td className="px-5 py-3">
                  <ReviewBadge status={o.review_status} />
                  {o.edited_at && <p className="mt-1 text-xs text-slate-400">Edited</p>}
                </td>
              </tr>
            ))}
            {data && data.items.length === 0 && (
              <tr>
                <td colSpan={5} className="px-5 py-10 text-center text-slate-500">
                  {all === 0 ? (
                    <>
                      No opportunities yet. They are found after AI research, using{" "}
                      <Link href="/settings/products" className="text-brand-700 hover:underline">our products and services</Link>.
                    </>
                  ) : (
                    "No opportunities match these filters."
                  )}
                </td>
              </tr>
            )}
          </tbody>
        </table>
        {data && data.total > PAGE && (
          <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
            <span>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
            <div className="flex gap-2">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</Button>
              <Button variant="secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
