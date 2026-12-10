"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth";
import { useConfirm } from "@/components/dialog";
import { QualificationBadge, STATUS_LABEL, ScoreBar } from "@/components/qualification";
import { Alert, Button, Card, Input, PageHeader, Select } from "@/components/ui";
import { qualificationApi, type QualificationSort, type QualificationStatus, type QualificationTable } from "@/lib/api";

const PAGE = 50;
const STATUSES: QualificationStatus[] = ["strong_fit", "potential_fit", "weak_fit", "needs_review", "disqualified"];

export default function QualificationPage() {
  const { can } = useAuth();
  const [confirm, dialog] = useConfirm();
  const [data, setData] = useState<QualificationTable | null>(null);
  const [status, setStatus] = useState<QualificationStatus | "">("");
  const [search, setSearch] = useState("");
  const [minScore, setMinScore] = useState("");
  const [sort, setSort] = useState<QualificationSort>("best_fit");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(
        await qualificationApi.table({
          status: status || undefined,
          search: search.trim() || undefined,
          min_score: minScore ? Number(minScore) : undefined,
          sort,
          limit: PAGE,
          offset,
        }),
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load qualifications");
    }
  }, [status, search, minScore, sort, offset]);

  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);

  async function recalculate() {
    if (
      !(await confirm({
        title: "Re-score every company?",
        body: "Uses the active ICP version. Companies whose inputs did not change keep their result.",
        confirmLabel: "Recalculate",
      }))
    )
      return;
    await qualificationApi.recalculate();
    setNotice("Recalculation started. Unchanged companies keep their result; refresh in a moment.");
    setTimeout(() => void load(), 3000);
  }

  const reset =
    <T,>(setter: (v: T) => void) =>
    (v: T) => {
      setter(v);
      setOffset(0);
    };

  const topReason = (row: QualificationTable["items"][number]) =>
    row.disqualification_reasons?.[0]?.reason ??
    (row.qualification_status === "needs_review"
      ? row.missing_information?.[0]
      : (row.positive_signals?.[0] ?? row.negative_signals?.[0])) ??
    "";

  return (
    <>
      {dialog}
      <PageHeader
        title="Lead qualification"
        description={
          data?.icp
            ? `Companies scored against ICP "${data.icp.name}" version ${data.icp.version}.`
            : "Companies scored against your Ideal Customer Profile."
        }
        action={
          data?.icp &&
          can("manage_icp") && (
            <Button variant="secondary" onClick={() => void recalculate()}>
              Recalculate all
            </Button>
          )
        }
      />
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {notice && (
        <div className="mb-4">
          <Alert tone="amber">{notice}</Alert>
        </div>
      )}
      {data && !data.icp && (
        <Alert tone="amber">
          No Ideal Customer Profile is active yet.{" "}
          <Link href="/settings/icp" className="font-medium underline">
            Configure the ICP
          </Link>{" "}
          and every company will be scored.
        </Alert>
      )}

      {data?.icp && (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            <button
              onClick={() => reset(setStatus)("")}
              className={
                "rounded-full border px-3 py-1 text-sm " +
                (status === "" ? "border-brand-600 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600")
              }
            >
              All
            </button>
            {STATUSES.map((s) => (
              <button
                key={s}
                onClick={() => reset(setStatus)(s)}
                className={
                  "rounded-full border px-3 py-1 text-sm " +
                  (status === s ? "border-brand-600 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600")
                }
              >
                {STATUS_LABEL[s]} <span className="tabular-nums text-slate-400">{data.status_counts[s] ?? 0}</span>
              </button>
            ))}
          </div>
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <div className="w-64">
              <Input
                id="q-search"
                type="search"
                placeholder="Search company or domain"
                value={search}
                onChange={(e) => reset(setSearch)(e.target.value)}
              />
            </div>
            <div className="w-36">
              <Input
                id="q-min"
                type="number"
                min={0}
                max={100}
                placeholder="Min score"
                value={minScore}
                onChange={(e) => reset(setMinScore)(e.target.value)}
              />
            </div>
            <div className="w-48">
              <Select id="q-sort" aria-label="Sort" value={sort} onChange={(e) => reset(setSort)(e.target.value as QualificationSort)}>
                <option value="best_fit">Best fit first</option>
                <option value="-icp_score">Highest score</option>
                <option value="icp_score">Lowest score</option>
                <option value="-coverage">Most known</option>
                <option value="company_name">Company A–Z</option>
                <option value="-created_at">Recently scored</option>
              </Select>
            </div>
          </div>
          <Card>
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3 font-medium">Company</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                  <th className="px-5 py-3 font-medium">Score</th>
                  <th className="px-5 py-3 font-medium">Known</th>
                  <th className="px-5 py-3 font-medium">Main reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((row) => (
                  <tr key={row.id} className="align-top hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <Link href={`/companies/${row.company.id}`} className="font-medium text-brand-700 hover:underline">
                        {row.company.company_name}
                      </Link>
                      <p className="text-xs text-slate-500">
                        {[row.company.primary_domain, row.company.country].filter(Boolean).join(" · ")}
                      </p>
                    </td>
                    <td className="px-5 py-3">
                      <QualificationBadge status={row.qualification_status} />
                    </td>
                    <td className="px-5 py-3">
                      <ScoreBar value={row.icp_score} />
                    </td>
                    <td className="px-5 py-3 tabular-nums text-slate-600">{Math.round((row.coverage ?? 0) * 100)}%</td>
                    <td className="max-w-md px-5 py-3 text-slate-600">{topReason(row)}</td>
                  </tr>
                ))}
                {data.items.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-5 py-10 text-center text-slate-500">
                      No companies match these filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {data.total > PAGE && (
              <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
                <span>
                  {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
                </span>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
                    Previous
                  </Button>
                  <Button variant="secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
                    Next
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </>
      )}
    </>
  );
}
