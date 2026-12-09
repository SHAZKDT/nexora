"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, CardHeader, Input, PageHeader } from "@/components/ui";
import { ApiError, api, type CompanyCreate, type CompanyPage } from "@/lib/api";

const PAGE_SIZE = 25;
const EMPTY_FORM: CompanyCreate = { name: "", website: "", country: "", city: "", industry: "" };

export default function CompaniesPage() {
  const [page, setPage] = useState<CompanyPage | null>(null);
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<CompanyCreate>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setPage(await api.listCompanies({ search: search.trim() || undefined, limit: PAGE_SIZE, offset }));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load companies");
    }
  }, [search, offset]);

  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setFormError(null);
    try {
      await api.createCompany(form);
      setForm(EMPTY_FORM);
      setShowForm(false);
      setOffset(0);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not save the company");
    } finally {
      setSaving(false);
    }
  }

  const field = (key: keyof CompanyCreate) => ({
    id: `company-${key}`,
    value: form[key] ?? "",
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  return (
    <>
      <PageHeader
        title="Companies"
        description="Every company the platform knows about. File import arrives in the next phase."
        action={<Button onClick={() => setShowForm((v) => !v)}>{showForm ? "Cancel" : "Add company"}</Button>}
      />

      {showForm && (
        <Card className="mb-6">
          <CardHeader title="Add a company" />
          <form onSubmit={submit} className="grid gap-4 px-5 py-4 sm:grid-cols-2">
            <Input label="Company name *" required maxLength={255} {...field("name")} />
            <Input label="Website" placeholder="example.com" maxLength={2048} {...field("website")} />
            <Input label="Country" maxLength={100} {...field("country")} />
            <Input label="City" maxLength={100} {...field("city")} />
            <Input label="Industry" maxLength={255} {...field("industry")} />
            <div className="flex items-end justify-end gap-3 sm:col-span-2">
              {formError && <p className="mr-auto text-sm text-rose-700">{formError}</p>}
              <Button type="submit" disabled={saving || !form.name.trim()}>
                {saving ? "Saving…" : "Save"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <div className="mb-4 max-w-sm">
        <Input
          id="company-search"
          type="search"
          placeholder="Search by name or domain"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
        />
      </div>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      <Card>
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3 font-medium">Company</th>
              <th className="px-5 py-3 font-medium">Website</th>
              <th className="px-5 py-3 font-medium">Location</th>
              <th className="px-5 py-3 font-medium">Industry (supplied)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {page?.items.map((c) => (
              <tr key={c.id} className="hover:bg-slate-50">
                <td className="px-5 py-3 font-medium">
                  <Link href={`/companies/${c.id}`} className="text-brand-700 hover:underline">
                    {c.name}
                  </Link>
                </td>
                <td className="px-5 py-3 text-slate-600">{c.primary_domain ?? <Badge>No website</Badge>}</td>
                <td className="px-5 py-3 text-slate-600">{[c.city, c.country].filter(Boolean).join(", ") || "—"}</td>
                <td className="px-5 py-3 text-slate-600">{c.industry_input ?? "—"}</td>
              </tr>
            ))}
            {page && page.items.length === 0 && (
              <tr>
                <td colSpan={4} className="px-5 py-10 text-center text-slate-500">
                  {search ? "No companies match your search." : "No companies yet. Add one to get started."}
                </td>
              </tr>
            )}
            {!page && !error && (
              <tr>
                <td colSpan={4} className="px-5 py-10 text-center text-slate-400">Loading…</td>
              </tr>
            )}
          </tbody>
        </table>
        {page && page.total > PAGE_SIZE && (
          <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
            <span>
              {offset + 1}–{Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
            </span>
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
          </div>
        )}
      </Card>
    </>
  );
}
