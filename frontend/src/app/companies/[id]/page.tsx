"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { CrawlPanel, SourcesPanel } from "@/components/crawl";
import { Alert, Badge, Button, Card, CardHeader, PageHeader } from "@/components/ui";
import { api, type Company, type CompanyResearch, type CompanyUpdate, type Page } from "@/lib/api";

function Field({ label, value, href }: { label: string; value: string | null; href?: string }) {
  return (
    <div>
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-slate-800">
        {!value ? (
          <span className="text-slate-400">Unknown</span>
        ) : href ? (
          <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-brand-700 hover:underline">
            {value}
          </a>
        ) : (
          value
        )}
      </dd>
    </div>
  );
}

export default function CompanyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [company, setCompany] = useState<Company | null>(null);
  const [research, setResearch] = useState<Page<CompanyResearch> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sourcesVersion, setSourcesVersion] = useState(0);
  const refreshSources = useCallback(() => setSourcesVersion((v) => v + 1), []);

  const load = useCallback(async () => {
    try {
      const [c, r] = await Promise.all([api.getCompany(id), api.companyResearch(id)]);
      setCompany(c);
      setResearch(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load company");
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  async function update(data: CompanyUpdate) {
    setBusy(true);
    try {
      setCompany(await api.updateCompany(id, data));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!company || !window.confirm(`Delete ${company.company_name}? It will be hidden from all lists.`)) return;
    setBusy(true);
    try {
      await api.deleteCompany(id);
      router.push("/companies");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed");
      setBusy(false);
    }
  }

  return (
    <>
      <Link href="/companies" className="mb-3 inline-block text-sm text-slate-500 hover:text-slate-800">
        ← Companies
      </Link>
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {company && (
        <>
          <PageHeader
            title={company.company_name}
            description={company.primary_domain ?? "No website on file"}
            action={
              <div className="flex gap-2">
                <Button
                  variant="secondary"
                  disabled={busy}
                  onClick={() =>
                    void update({ company_status: company.company_status === "active" ? "archived" : "active" })
                  }
                >
                  {company.company_status === "active" ? "Archive" : "Restore"}
                </Button>
                <Button variant="danger" disabled={busy} onClick={() => void remove()}>
                  Delete
                </Button>
              </div>
            }
          />

          {company.duplicate_status === "possible_duplicate" && company.possible_duplicate_of && (
            <div className="mb-6">
              <Alert tone="amber">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span>
                    This may be the same company as{" "}
                    <Link href={`/companies/${company.possible_duplicate_of.id}`} className="font-medium underline">
                      {company.possible_duplicate_of.company_name}
                    </Link>{" "}
                    (same name). Records are never merged automatically.
                  </span>
                  <Button
                    variant="secondary"
                    disabled={busy}
                    onClick={() => void update({ duplicate_status: "reviewed_distinct" })}
                  >
                    Not a duplicate
                  </Button>
                </div>
              </Alert>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader
                title="Company details"
                action={
                  <div className="flex gap-1.5">
                    {company.company_status === "archived" && <Badge>Archived</Badge>}
                    {company.duplicate_status === "reviewed_distinct" && <Badge tone="green">Reviewed: not a duplicate</Badge>}
                  </div>
                }
              />
              <dl className="grid gap-4 px-5 py-4 sm:grid-cols-2">
                <Field label="Industry" value={company.industry} />
                <Field label="Location" value={[company.city, company.country].filter(Boolean).join(", ") || null} />
                <Field label="Employees" value={company.employee_range} />
                <Field label="Revenue" value={company.revenue_range} />
                <Field label="LinkedIn" value={company.linkedin_url} href={company.linkedin_url ?? undefined} />
                <Field label="Added" value={new Date(company.created_at).toLocaleString()} />
                <div className="sm:col-span-2">
                  <Field label="Description" value={company.company_description} />
                </div>
                {company.notes && (
                  <div className="sm:col-span-2">
                    <Field label="Notes" value={company.notes} />
                  </div>
                )}
              </dl>
              <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-400">
                Values as supplied by your team. Website research below never changes them.
              </p>
            </Card>

            <Card>
              <CardHeader title="Websites" />
              <ul className="divide-y divide-slate-100">
                {company.websites.map((w) => (
                  <li key={w.id} className="px-5 py-3">
                    <a
                      href={w.website_url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="break-all text-sm text-brand-700 hover:underline"
                    >
                      {w.website_url}
                    </a>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <Badge tone={w.website_type === "primary" ? "blue" : "slate"}>{w.website_type}</Badge>
                      <Badge>{w.source}</Badge>
                      <Badge tone={w.verification_status === "verified" ? "green" : w.verification_status === "rejected" ? "red" : "amber"}>
                        {w.verification_status}
                      </Badge>
                    </div>
                  </li>
                ))}
                {company.websites.length === 0 && <li className="px-5 py-4 text-sm text-slate-500">No website yet.</li>}
              </ul>
            </Card>
          </div>

          <div className="mt-6 space-y-6">
            <CrawlPanel company={company} onFinished={refreshSources} />
            <SourcesPanel companyId={company.id} refreshKey={sourcesVersion} />
          </div>

          <Card className="mt-6">
            <CardHeader title="Research findings" />
            {research && research.total > 0 ? (
              <ul className="divide-y divide-slate-100">
                {research.items.map((r) => (
                  <li key={r.id} className="px-5 py-4">
                    <div className="flex items-center gap-2 text-xs text-slate-500">
                      <span>{new Date(r.created_at).toLocaleString()}</span>
                      <Badge>Confidence: {r.research_confidence}</Badge>
                      {r.model_name && <span>{r.model_name}</span>}
                    </div>
                    {r.research_summary && <p className="mt-2 text-sm text-slate-800">{r.research_summary}</p>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-5 py-4 text-sm text-slate-500">
                No findings yet. AI analysis of the stored pages arrives in a later phase.
              </p>
            )}
          </Card>
        </>
      )}
    </>
  );
}
