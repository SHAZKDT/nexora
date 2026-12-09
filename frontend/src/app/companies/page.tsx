"use client";

import Link from "next/link";
import { type ChangeEvent, type FormEvent, useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, CardHeader, Input, PageHeader, Select } from "@/components/ui";
import { ApiError, api, type Company, type CompanyCreate, type CompanyQuery, type CompanySort, type Page } from "@/lib/api";

const PAGE_SIZE = 25;
const EMPTY_FORM: CompanyCreate = {
  company_name: "",
  website: "",
  country: "",
  city: "",
  industry: "",
  employee_range: "",
  linkedin_url: "",
};

type Notice = { tone: "amber" | "red"; text: string; link?: { href: string; label: string } };

export default function CompaniesPage() {
  const [page, setPage] = useState<Page<Company> | null>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<"" | "active" | "archived">("");
  const [duplicatesOnly, setDuplicatesOnly] = useState(false);
  const [sort, setSort] = useState<CompanySort>("-created_at");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<CompanyCreate>(EMPTY_FORM);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    const query: CompanyQuery = { search: search.trim() || undefined, sort, limit: PAGE_SIZE, offset };
    if (status) query.company_status = status;
    if (duplicatesOnly) query.duplicate_status = "possible_duplicate";
    try {
      setPage(await api.listCompanies(query));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load companies");
    }
  }, [search, status, duplicatesOnly, sort, offset]);

  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);

  function resetPaging<T>(setter: (v: T) => void) {
    return (v: T) => {
      setter(v);
      setOffset(0);
    };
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
      await load();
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

  return (
    <>
      <PageHeader
        title="Companies"
        description="Every company the platform knows about. Add them one at a time here, or upload a spreadsheet under Imports."
        action={<Button onClick={() => setShowForm((v) => !v)}>{showForm ? "Cancel" : "Add company"}</Button>}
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

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-72">
          <Input
            id="company-search"
            type="search"
            placeholder="Search by name or domain"
            value={search}
            onChange={(e) => resetPaging(setSearch)(e.target.value)}
          />
        </div>
        <div className="w-40">
          <Select
            id="company-status"
            aria-label="Status"
            value={status}
            onChange={(e) => resetPaging(setStatus)(e.target.value as typeof status)}
          >
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="archived">Archived</option>
          </Select>
        </div>
        <div className="w-44">
          <Select id="company-sort" aria-label="Sort" value={sort} onChange={(e) => resetPaging(setSort)(e.target.value as CompanySort)}>
            <option value="-created_at">Newest first</option>
            <option value="created_at">Oldest first</option>
            <option value="company_name">Name A–Z</option>
            <option value="-company_name">Name Z–A</option>
            <option value="-updated_at">Recently updated</option>
          </Select>
        </div>
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-600">
          <input
            type="checkbox"
            checked={duplicatesOnly}
            onChange={(e) => resetPaging(setDuplicatesOnly)(e.target.checked)}
            className="rounded border-slate-300"
          />
          Possible duplicates only
        </label>
      </div>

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
              <th className="px-5 py-3 font-medium">Website</th>
              <th className="px-5 py-3 font-medium">Location</th>
              <th className="px-5 py-3 font-medium">Industry</th>
              <th className="px-5 py-3 font-medium">Employees</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {page?.items.map((c) => (
              <tr key={c.id} className="hover:bg-slate-50">
                <td className="px-5 py-3">
                  <Link href={`/companies/${c.id}`} className="font-medium text-brand-700 hover:underline">
                    {c.company_name}
                  </Link>
                  <div className="mt-1 flex gap-1.5">
                    {c.duplicate_status === "possible_duplicate" && <Badge tone="amber">Possible duplicate</Badge>}
                    {c.company_status === "archived" && <Badge>Archived</Badge>}
                  </div>
                </td>
                <td className="px-5 py-3 text-slate-600">{c.primary_domain ?? <Badge>No website</Badge>}</td>
                <td className="px-5 py-3 text-slate-600">{[c.city, c.country].filter(Boolean).join(", ") || "—"}</td>
                <td className="px-5 py-3 text-slate-600">{c.industry ?? "—"}</td>
                <td className="px-5 py-3 text-slate-600">{c.employee_range ?? "—"}</td>
              </tr>
            ))}
            {page && page.items.length === 0 && (
              <tr>
                <td colSpan={5} className="px-5 py-10 text-center text-slate-500">
                  {search || status || duplicatesOnly ? "No companies match these filters." : "No companies yet. Add one to get started."}
                </td>
              </tr>
            )}
            {!page && !error && (
              <tr>
                <td colSpan={5} className="px-5 py-10 text-center text-slate-400">
                  Loading…
                </td>
              </tr>
            )}
          </tbody>
        </table>
        {page && page.total > 0 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
            <span>
              {offset + 1}–{Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
            </span>
            {page.total > PAGE_SIZE && (
              <div className="flex gap-2">
                <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>
                  Previous
                </Button>
                <Button
                  variant="secondary"
                  disabled={offset + PAGE_SIZE >= page.total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >
                  Next
                </Button>
              </div>
            )}
          </div>
        )}
      </Card>
    </>
  );
}
