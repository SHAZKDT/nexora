"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type ChangeEvent, type FormEvent, Suspense, useCallback, useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/auth";
import { OPPORTUNITY_LABEL, RESEARCH_LABEL, ResearchStatusBadge } from "@/components/companyStatus";
import { useConfirm } from "@/components/dialog";
import { QualificationBadge, STATUS_LABEL } from "@/components/qualification";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, ErrorState, Input, LoadingState, PageHeader, Select } from "@/components/ui";
import {
  ApiError,
  api,
  companyListApi,
  type BulkAction,
  type BulkOutcome,
  type Company,
  type CompanyCreate,
  type CompanyFacets,
  type CompanyQuery,
  type CompanySort,
  type OpportunityStatus,
  type Page,
  type QualificationStatus,
  type ResearchStatus,
} from "@/lib/api";

const PAGE_SIZES = [25, 50, 100];
const EMPTY_FORM: CompanyCreate = {
  company_name: "",
  website: "",
  country: "",
  city: "",
  industry: "",
  employee_range: "",
  linkedin_url: "",
};
const RESEARCH: ResearchStatus[] = ["not_started", "crawled", "in_progress", "researched", "failed"];
const OPPORTUNITY: OpportunityStatus[] = ["to_review", "accepted", "rejected", "none"];
const QUALIFICATION: (QualificationStatus | "not_scored")[] = [
  "strong_fit",
  "potential_fit",
  "weak_fit",
  "needs_review",
  "disqualified",
  "not_scored",
];

const companies = (n: number) => `${n} ${n === 1 ? "company" : "companies"}`;

const BULK: { action: BulkAction; label: string; title: (n: number) => string; body: string; danger?: boolean }[] = [
  {
    action: "crawl",
    label: "Research websites",
    title: (n) => `Research the websites of ${companies(n)}?`,
    body: "Each company's own website is read (robots.txt respected). Companies without a website are skipped.",
  },
  {
    action: "research",
    label: "Run AI research",
    title: (n) => `Run AI research for ${companies(n)}?`,
    body: "The local model analyses each company's stored pages, one at a time. This can take 10 minutes or more per company on a CPU.",
  },
  {
    action: "discover",
    label: "Find opportunities",
    title: (n) => `Look for opportunities at ${companies(n)}?`,
    body: "Uses each company's AI research and our products. Companies without research are skipped.",
  },
  {
    action: "qualify",
    label: "Score against ICP",
    title: (n) => `Score ${companies(n)} against the active ICP?`,
    body: "Scoring uses fixed rules and is immediate.",
  },
  {
    action: "delete",
    label: "Delete",
    title: (n) => `Delete ${companies(n)}?`,
    body: "They disappear from lists and duplicate checks. Their history is kept in the audit log.",
    danger: true,
  },
];

function CompaniesView() {
  const params = useSearchParams();
  const { can } = useAuth();
  const [confirm, dialog] = useConfirm();
  const [page, setPage] = useState<Page<Company> | null>(null);
  const [facets, setFacets] = useState<CompanyFacets | null>(null);
  const [filters, setFilters] = useState({
    search: params.get("search") ?? "",
    industry: params.get("industry") ?? "",
    country: params.get("country") ?? "",
    city: params.get("city") ?? "",
    research_status: (params.get("research_status") ?? "") as ResearchStatus | "",
    opportunity_status: (params.get("opportunity_status") ?? "") as OpportunityStatus | "",
    qualification_status: (params.get("qualification_status") ?? "") as QualificationStatus | "not_scored" | "",
    min_icp_score: params.get("min_icp_score") ?? "",
  });
  const [sort, setSort] = useState<CompanySort>((params.get("sort") as CompanySort) ?? "-created_at");
  const [pageSize, setPageSize] = useState(25);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<{ label: string; items: BulkOutcome[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<CompanyCreate>(EMPTY_FORM);
  const [notice, setNotice] = useState<{ tone: "amber" | "red"; text: string; link?: { href: string; label: string } } | null>(null);
  const [saving, setSaving] = useState(false);

  const query = useMemo<CompanyQuery>(
    () => ({
      search: filters.search.trim() || undefined,
      industry: filters.industry || undefined,
      country: filters.country || undefined,
      city: filters.city || undefined,
      research_status: filters.research_status || undefined,
      opportunity_status: filters.opportunity_status || undefined,
      qualification_status: filters.qualification_status || undefined,
      min_icp_score: filters.min_icp_score ? Number(filters.min_icp_score) : undefined,
      sort,
      limit: pageSize,
      offset,
    }),
    [filters, sort, pageSize, offset],
  );

  const load = useCallback(async () => {
    try {
      setPage(await api.listCompanies(query));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load companies");
    }
  }, [query]);

  const loadFacets = useCallback(
    () =>
      companyListApi
        .facets()
        .then(setFacets)
        .catch(() => setFacets(null)),
    [],
  );

  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);
  useEffect(() => {
    void loadFacets();
  }, [loadFacets]);

  const setFilter = (key: keyof typeof filters) => (value: string) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setOffset(0);
    setSelected(new Set());
  };
  const active = Object.values(filters).some(Boolean);

  const pageIds = page?.items.map((c) => c.id) ?? [];
  const allOnPage = pageIds.length > 0 && pageIds.every((id) => selected.has(id));
  const toggle = (id: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const toggleAll = () => setSelected(allOnPage ? new Set() : new Set(pageIds));

  async function runBulk(action: (typeof BULK)[number]) {
    const ids = [...selected];
    if (!(await confirm({ title: action.title(ids.length), body: action.body, confirmLabel: action.label, danger: action.danger }))) return;
    setBusy(true);
    try {
      const { results: items } = await companyListApi.bulk(action.action, ids);
      setResults({ label: action.label, items });
      setSelected(new Set());
      await Promise.all([load(), loadFacets()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The action could not be started");
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    try {
      const created = await api.createCompany(form);
      setForm(EMPTY_FORM);
      setShowForm(false);
      setOffset(0);
      if (created.duplicate_status === "possible_duplicate" && created.possible_duplicate_of) {
        setNotice({
          tone: "amber",
          text: `${created.company_name} was added, but it may be the same company as ${created.possible_duplicate_of.company_name}. Nothing was merged; please review it.`,
          link: { href: `/companies/${created.id}`, label: "Review" },
        });
      }
      await Promise.all([load(), loadFacets()]);
    } catch (err) {
      const detail = err instanceof ApiError ? (err.body as { detail?: { existing_company_id?: string } })?.detail : undefined;
      setNotice({
        tone: "red",
        text: err instanceof Error ? err.message : "Could not save the company",
        link: detail?.existing_company_id
          ? { href: `/companies/${detail.existing_company_id}`, label: "Open existing company" }
          : undefined,
      });
    } finally {
      setSaving(false);
    }
  }

  const field = (key: keyof CompanyCreate) => ({
    id: `company-${key}`,
    value: form[key] ?? "",
    onChange: (e: ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  const counts = facets?.research_status_counts ?? {};
  const started = results?.items.filter((r) => r.outcome === "started").length ?? 0;

  return (
    <>
      {dialog}
      <PageHeader
        title="Companies"
        description="Every company, with its research, ICP fit and opportunities. Select several to act on them together."
        action={can("research") && <Button onClick={() => setShowForm((v) => !v)}>{showForm ? "Cancel" : "Add company"}</Button>}
      />

      {notice && (
        <div className="mb-4">
          <Alert tone={notice.tone}>
            {notice.text}{" "}
            {notice.link && (
              <Link href={notice.link.href} className="font-medium underline">
                {notice.link.label}
              </Link>
            )}
          </Alert>
        </div>
      )}

      {showForm && (
        <Card className="mb-6">
          <CardHeader title="Add a company" />
          <form onSubmit={submit} className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-3">
            <Input label="Company name *" required maxLength={255} {...field("company_name")} />
            <Input label="Website" placeholder="example.com" maxLength={2048} {...field("website")} />
            <Input label="LinkedIn" placeholder="linkedin.com/company/…" maxLength={2048} {...field("linkedin_url")} />
            <Input label="Country" maxLength={100} {...field("country")} />
            <Input label="City" maxLength={100} {...field("city")} />
            <Input label="Industry" maxLength={255} {...field("industry")} />
            <Input label="Employees" placeholder="51-200" maxLength={50} {...field("employee_range")} />
            <div className="flex items-end justify-end sm:col-span-2 lg:col-span-2">
              <Button type="submit" disabled={saving || !form.company_name.trim()}>
                {saving ? "Saving…" : "Save"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <div className="mb-3 flex flex-wrap gap-2">
        <button
          onClick={() => setFilter("research_status")("")}
          className={
            "rounded-full border px-3 py-1 text-sm " +
            (!filters.research_status ? "border-brand-600 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600")
          }
        >
          All research
        </button>
        {RESEARCH.map((s) => (
          <button
            key={s}
            onClick={() => setFilter("research_status")(s)}
            className={
              "rounded-full border px-3 py-1 text-sm " +
              (filters.research_status === s ? "border-brand-600 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600")
            }
          >
            {RESEARCH_LABEL[s]} <span className="tabular-nums text-slate-400">{counts[s] ?? 0}</span>
          </button>
        ))}
      </div>

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="col-span-2">
          <Input
            id="f-search"
            type="search"
            placeholder="Search name or domain"
            value={filters.search}
            onChange={(e) => setFilter("search")(e.target.value)}
          />
        </div>
        <Select id="f-industry" aria-label="Industry" value={filters.industry} onChange={(e) => setFilter("industry")(e.target.value)}>
          <option value="">Any industry</option>
          {facets?.industries.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </Select>
        <Select id="f-country" aria-label="Country" value={filters.country} onChange={(e) => setFilter("country")(e.target.value)}>
          <option value="">Any country</option>
          {facets?.countries.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </Select>
        <Select id="f-city" aria-label="Location" value={filters.city} onChange={(e) => setFilter("city")(e.target.value)}>
          <option value="">Any location</option>
          {facets?.cities.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </Select>
        <Select
          id="f-icp"
          aria-label="ICP fit"
          value={filters.qualification_status}
          onChange={(e) => setFilter("qualification_status")(e.target.value)}
        >
          <option value="">Any ICP fit</option>
          {QUALIFICATION.map((s) => (
            <option key={s} value={s}>
              {s === "not_scored" ? "Not scored" : STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
        <Input
          id="f-min"
          type="number"
          min={0}
          max={100}
          placeholder="Min ICP score"
          value={filters.min_icp_score}
          onChange={(e) => setFilter("min_icp_score")(e.target.value)}
        />
        <Select
          id="f-opp"
          aria-label="Opportunities"
          value={filters.opportunity_status}
          onChange={(e) => setFilter("opportunity_status")(e.target.value)}
        >
          <option value="">Any opportunities</option>
          {OPPORTUNITY.map((s) => (
            <option key={s} value={s}>
              {OPPORTUNITY_LABEL[s]}
            </option>
          ))}
        </Select>
        <Select
          id="f-sort"
          aria-label="Sort"
          value={sort}
          onChange={(e) => {
            setSort(e.target.value as CompanySort);
            setOffset(0);
          }}
        >
          <option value="-created_at">Newest first</option>
          <option value="-icp_score">Highest ICP score</option>
          <option value="icp_score">Lowest ICP score</option>
          <option value="company_name">Name A–Z</option>
          <option value="-company_name">Name Z–A</option>
          <option value="-updated_at">Recently updated</option>
        </Select>
        {active && (
          <Button
            variant="secondary"
            onClick={() => {
              setFilters({
                search: "",
                industry: "",
                country: "",
                city: "",
                research_status: "",
                opportunity_status: "",
                qualification_status: "",
                min_icp_score: "",
              });
              setOffset(0);
            }}
          >
            Clear filters
          </Button>
        )}
      </div>

      {results && (
        <div className="mb-4">
          <Card>
            <CardHeader
              title={`${results.label}: ${started} started, ${results.items.length - started} not started`}
              action={
                <Button variant="secondary" onClick={() => setResults(null)}>
                  Dismiss
                </Button>
              }
            />
            <ul className="max-h-60 divide-y divide-slate-100 overflow-y-auto text-sm">
              {results.items.map((r) => (
                <li key={r.company_id} className="flex justify-between gap-3 px-5 py-2">
                  <span className="font-medium text-slate-700">{r.company_name ?? r.company_id}</span>
                  <span
                    className={r.outcome === "started" ? "text-emerald-700" : r.outcome === "failed" ? "text-red-700" : "text-slate-500"}
                  >
                    {r.message}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}

      {selected.size > 0 && can("research") && (
        <div className="sticky top-0 z-10 mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-brand-200 bg-brand-50 px-4 py-2 text-sm">
          <span className="font-medium text-brand-700">{selected.size} selected</span>
          {BULK.filter((b) => b.action !== "delete" || can("delete_companies")).map((b) => (
            <Button key={b.action} variant={b.danger ? "danger" : "secondary"} disabled={busy} onClick={() => void runBulk(b)}>
              {b.label}
            </Button>
          ))}
          <button className="ml-auto text-brand-700 hover:underline" onClick={() => setSelected(new Set())}>
            Clear selection
          </button>
        </div>
      )}

      {error && (
        <div className="mb-4">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
      )}

      <Card className="overflow-x-auto">
        {!page && !error && <LoadingState label="Loading companies…" />}
        {page && page.items.length === 0 && (
          <EmptyState title={active ? "No companies match these filters" : "No companies yet"}>
            {active ? (
              "Clear a filter to see more."
            ) : (
              <>
                Add one above or{" "}
                <Link href="/imports" className="text-brand-700 hover:underline">
                  import a spreadsheet
                </Link>
                .
              </>
            )}
          </EmptyState>
        )}
        {page && page.items.length > 0 && (
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="w-10 px-4 py-3">
                  <input type="checkbox" aria-label="Select all on this page" checked={allOnPage} onChange={toggleAll} />
                </th>
                <th className="px-3 py-3 font-medium">Company</th>
                <th className="px-3 py-3 font-medium">Location</th>
                <th className="px-3 py-3 font-medium">Research</th>
                <th className="px-3 py-3 font-medium">ICP fit</th>
                <th className="px-3 py-3 font-medium">Opportunities</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {page.items.map((c) => (
                <tr key={c.id} className={"align-top hover:bg-slate-50 " + (selected.has(c.id) ? "bg-brand-50/40" : "")}>
                  <td className="px-4 py-3">
                    <input
                      type="checkbox"
                      aria-label={`Select ${c.company_name}`}
                      checked={selected.has(c.id)}
                      onChange={() => toggle(c.id)}
                    />
                  </td>
                  <td className="px-3 py-3">
                    <Link href={`/companies/${c.id}`} className="font-medium text-brand-700 hover:underline">
                      {c.company_name}
                    </Link>
                    <p className="text-xs text-slate-500">{[c.primary_domain ?? "No website", c.industry].filter(Boolean).join(" · ")}</p>
                    <div className="mt-1 flex gap-1.5">
                      {c.duplicate_status === "possible_duplicate" && <Badge tone="amber">Possible duplicate</Badge>}
                      {c.company_status === "archived" && <Badge>Archived</Badge>}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-slate-600">{[c.city, c.country].filter(Boolean).join(", ") || "—"}</td>
                  <td className="px-3 py-3">{c.research_status && <ResearchStatusBadge status={c.research_status} />}</td>
                  <td className="px-3 py-3">
                    {c.qualification_status ? (
                      <span className="flex items-center gap-2">
                        <QualificationBadge status={c.qualification_status} />
                        {c.icp_score != null && <span className="tabular-nums text-slate-600">{Math.round(c.icp_score)}</span>}
                      </span>
                    ) : (
                      <span className="text-xs text-slate-400">Not scored</span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-slate-600">
                    {c.opportunities_total ? (
                      <Link href={`/companies/${c.id}#opportunities`} className="hover:underline">
                        {c.opportunities_total}
                        {c.opportunities_to_review ? (
                          <span className="ml-1 text-xs text-brand-700">({c.opportunities_to_review} to review)</span>
                        ) : null}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {page && page.total > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
            <span>
              {offset + 1}–{Math.min(offset + pageSize, page.total)} of {page.total}
            </span>
            <div className="flex items-center gap-2">
              <Select
                id="page-size"
                aria-label="Rows per page"
                value={String(pageSize)}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setOffset(0);
                }}
              >
                {PAGE_SIZES.map((n) => (
                  <option key={n} value={n}>
                    {n} per page
                  </option>
                ))}
              </Select>
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>
                Previous
              </Button>
              <Button variant="secondary" disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}

export default function CompaniesPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <CompaniesView />
    </Suspense>
  );
}
