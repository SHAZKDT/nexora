"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { FIELD_LABEL, formatBytes, ISSUE_LABEL, ImportStatusBadge, isActive } from "@/components/imports";
import { Alert, Badge, Button, Card, CardHeader, PageHeader, ProgressBar, Select } from "@/components/ui";
import { importsApi, type ImportDetail, type ImportIssue, type ImportIssueType, type Page } from "@/lib/api";

const ISSUE_PAGE = 50;

export default function ImportDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [job, setJob] = useState<ImportDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setJob(await importsApi.get(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the import");
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!job || !isActive(job.status)) return;
    const timer = setInterval(() => void load(), 1500);
    return () => clearInterval(timer);
  }, [job, load]);

  return (
    <>
      <Link href="/imports" className="mb-3 inline-block text-sm text-slate-500 hover:text-slate-800">
        ← Imports
      </Link>
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {job && (
        <>
          <PageHeader
            title={job.uploaded_file.original_filename}
            description={`${job.total_rows.toLocaleString()} rows · ${formatBytes(job.uploaded_file.size_bytes)}${
              job.sheet_name ? ` · sheet "${job.sheet_name}"` : ""
            }`}
            action={<ImportStatusBadge status={job.status} />}
          />
          {job.status === "awaiting_confirmation" ? (
            <MappingStep job={job} onStarted={load} />
          ) : (
            <Results job={job} />
          )}
        </>
      )}
    </>
  );
}

// ---- Step 1: preview and column mapping ----------------------------------------------------

function MappingStep({ job, onStarted }: { job: ImportDetail; onStarted: () => Promise<void> }) {
  const columns = job.detected_columns ?? [];
  const [mapping, setMapping] = useState<Record<string, string>>(job.column_mapping ?? {});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const used = new Map(Object.entries(mapping).map(([field, column]) => [column, field]));

  function choose(field: string, column: string) {
    const next = { ...mapping };
    // A column feeds one field only: picking it here removes it from the other field.
    for (const [f, c] of Object.entries(next)) if (c === column && f !== field) delete next[f];
    if (column) next[field] = column;
    else delete next[field];
    setMapping(next);
  }

  async function confirm() {
    setSaving(true);
    setError(null);
    try {
      await importsApi.confirm(job.id, mapping);
      await onStarted();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the import");
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="1. Match your columns" />
        <div className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
          {job.target_fields.map(({ field, required }) => (
            <Select
              key={field}
              id={`map-${field}`}
              label={`${FIELD_LABEL[field] ?? field}${required ? " *" : ""}`}
              value={mapping[field] ?? ""}
              onChange={(e) => choose(field, e.target.value)}
            >
              <option value="">{required ? "Choose a column…" : "Don't import"}</option>
              {columns.map((column) => (
                <option key={column} value={column}>
                  {column}
                </option>
              ))}
            </Select>
          ))}
        </div>
        <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">
          Columns not matched to a field are ignored. Suggestions are based on the column headers.
        </p>
      </Card>

      <Card>
        <CardHeader title={`2. Check the first ${job.preview_rows?.length ?? 0} rows`} />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
              <tr>
                {columns.map((column) => (
                  <th key={column} className="whitespace-nowrap px-4 py-2 font-medium">
                    <span className="block text-slate-700">{column}</span>
                    {used.has(column) ? (
                      <span className="text-brand-700">→ {FIELD_LABEL[used.get(column)!]}</span>
                    ) : (
                      <span className="text-slate-400">not imported</span>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {job.preview_rows?.map((row, i) => (
                <tr key={i}>
                  {columns.map((column) => (
                    <td
                      key={column}
                      className={"max-w-xs truncate px-4 py-2 " + (used.has(column) ? "text-slate-800" : "text-slate-400")}
                      title={row[column]}
                    >
                      {row[column] || "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader title="3. Import" />
        <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
          <p className="max-w-2xl text-sm text-slate-600">
            Valid rows are imported even if some rows have problems. Rows whose website already belongs to a company are
            skipped; rows with the same name as an existing company are imported and marked for review. Imported
            companies are not researched automatically.
          </p>
          <Button onClick={() => void confirm()} disabled={saving || !mapping.company_name}>
            {saving ? "Starting…" : `Import ${job.total_rows.toLocaleString()} rows`}
          </Button>
        </div>
        {error && (
          <div className="px-5 pb-4">
            <Alert>{error}</Alert>
          </div>
        )}
      </Card>
    </div>
  );
}

// ---- Step 2: progress and results ----------------------------------------------------------

function Stat({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <Card className="px-5 py-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={"mt-1 text-2xl font-semibold tabular-nums " + (tone ?? "text-slate-900")}>{value.toLocaleString()}</p>
    </Card>
  );
}

function Results({ job }: { job: ImportDetail }) {
  const active = isActive(job.status);
  return (
    <div className="space-y-6">
      {active && (
        <Card className="px-5 py-4">
          <div className="mb-2 flex justify-between text-sm text-slate-600">
            <span>{job.status === "queued" ? "Waiting for a worker…" : "Importing…"}</span>
            <span className="tabular-nums">
              {job.processed_rows.toLocaleString()} / {job.total_rows.toLocaleString()} rows ({job.progress_percent}%)
            </span>
          </div>
          <ProgressBar percent={job.progress_percent} label="Import progress" />
        </Card>
      )}
      {job.status === "failed" && <Alert>{job.error_message ?? "The import failed."}</Alert>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Imported" value={job.created_rows} tone="text-emerald-700" />
        <Stat label="Possible duplicates (imported, to review)" value={job.possible_duplicate_rows} tone="text-amber-700" />
        <Stat label="Duplicates (skipped)" value={job.duplicate_rows} />
        <Stat label="Invalid rows (skipped)" value={job.error_rows} tone={job.error_rows ? "text-rose-700" : undefined} />
      </div>

      <IssuesTable job={job} />
    </div>
  );
}

const TABS: { key: ImportIssueType | ""; label: string }[] = [
  { key: "", label: "All" },
  { key: "invalid_row", label: "Invalid rows" },
  { key: "duplicate", label: "Duplicates" },
  { key: "possible_duplicate", label: "Possible duplicates" },
];

function IssuesTable({ job }: { job: ImportDetail }) {
  const [tab, setTab] = useState<ImportIssueType | "">("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page<ImportIssue> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const issueCount = job.error_rows + job.duplicate_rows + job.possible_duplicate_rows;

  useEffect(() => {
    importsApi
      .issues(job.id, { issue_type: tab || undefined, limit: ISSUE_PAGE, offset })
      .then((p) => {
        setPage(p);
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not load the issues"));
    // Reload as counts change while the import runs.
  }, [job.id, tab, offset, issueCount]);

  const fields = job.target_fields.map((t) => t.field).filter((f) => job.column_mapping?.[f]);

  return (
    <Card>
      <CardHeader
        title="Rows needing attention"
        action={
          issueCount > 0 && (
            <a
              href={importsApi.reportUrl(job.id, tab || undefined)}
              download
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Download error report (CSV)
            </a>
          )
        }
      />
      <div className="flex gap-1 border-b border-slate-100 px-3 pt-2">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => {
              setTab(t.key);
              setOffset(0);
            }}
            className={
              "rounded-t-md px-3 py-2 text-sm font-medium " +
              (tab === t.key ? "border-b-2 border-brand-600 text-brand-700" : "text-slate-500 hover:text-slate-800")
            }
          >
            {t.label}
          </button>
        ))}
      </div>
      {error && (
        <div className="p-4">
          <Alert>{error}</Alert>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-2 font-medium">Row</th>
              <th className="px-4 py-2 font-medium">Issue</th>
              <th className="px-4 py-2 font-medium">Details</th>
              {fields.map((f) => (
                <th key={f} className="whitespace-nowrap px-4 py-2 font-medium">
                  {FIELD_LABEL[f] ?? f}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {page?.items.map((issue) => (
              <tr key={issue.id} className="align-top">
                <td className="px-4 py-2 tabular-nums text-slate-600">{issue.row_number}</td>
                <td className="whitespace-nowrap px-4 py-2">
                  <Badge tone={issue.issue_type === "invalid_row" ? "red" : issue.issue_type === "duplicate" ? "slate" : "amber"}>
                    {ISSUE_LABEL[issue.issue_type]}
                  </Badge>
                </td>
                <td className="min-w-64 px-4 py-2 text-slate-700">
                  {issue.field && <span className="font-medium">{FIELD_LABEL[issue.field] ?? issue.field}: </span>}
                  {issue.message}
                  {issue.company_id && (
                    <Link href={`/companies/${issue.company_id}`} className="ml-2 text-brand-700 hover:underline">
                      {issue.issue_type === "duplicate" ? "Existing company" : "Imported company"}
                    </Link>
                  )}
                </td>
                {fields.map((f) => (
                  <td key={f} className="max-w-48 truncate px-4 py-2 text-slate-600" title={issue.row_data?.[f] ?? ""}>
                    {issue.row_data?.[f] || "—"}
                  </td>
                ))}
              </tr>
            ))}
            {page && page.items.length === 0 && (
              <tr>
                <td colSpan={3 + fields.length} className="px-4 py-8 text-center text-slate-500">
                  {isActive(job.status) ? "No problems so far." : "No rows in this category."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {page && page.total > ISSUE_PAGE && (
        <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
          <span>
            {offset + 1}–{Math.min(offset + ISSUE_PAGE, page.total)} of {page.total}
          </span>
          <div className="flex gap-2">
            <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(offset - ISSUE_PAGE)}>
              Previous
            </Button>
            <Button
              variant="secondary"
              disabled={offset + ISSUE_PAGE >= page.total}
              onClick={() => setOffset(offset + ISSUE_PAGE)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
