"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert, Badge, Card, CardHeader, PageHeader } from "@/components/ui";
import { api, type Company } from "@/lib/api";

function Field({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-800">{value || <span className="text-slate-400">Unknown</span>}</dd>
    </div>
  );
}

export default function CompanyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [company, setCompany] = useState<Company | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getCompany(id)
      .then(setCompany)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Failed to load company"));
  }, [id]);

  return (
    <>
      <Link href="/companies" className="mb-3 inline-block text-sm text-slate-500 hover:text-slate-800">
        ← Companies
      </Link>
      {error && <Alert>{error}</Alert>}
      {company && (
        <>
          <PageHeader title={company.name} description={company.primary_domain ?? "No website on file"} />
          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Supplied details" />
              <dl className="grid gap-4 px-5 py-4 sm:grid-cols-2">
                <Field label="Country" value={company.country} />
                <Field label="City" value={company.city} />
                <Field label="Industry (as supplied)" value={company.industry_input} />
                <Field label="Added" value={new Date(company.created_at).toLocaleString()} />
                {company.notes && (
                  <div className="sm:col-span-2">
                    <Field label="Notes" value={company.notes} />
                  </div>
                )}
              </dl>
            </Card>
            <Card>
              <CardHeader title="Websites" />
              <ul className="divide-y divide-slate-100">
                {company.websites.map((w) => (
                  <li key={w.id} className="px-5 py-3">
                    <a
                      href={w.url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="break-all text-sm text-brand-700 hover:underline"
                    >
                      {w.url}
                    </a>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {w.is_primary && <Badge tone="blue">Primary</Badge>}
                      <Badge>{w.source}</Badge>
                      <Badge tone={w.verified ? "green" : "amber"}>{w.verified ? "Verified" : "Unverified"}</Badge>
                    </div>
                  </li>
                ))}
                {company.websites.length === 0 && (
                  <li className="px-5 py-4 text-sm text-slate-500">No website yet.</li>
                )}
              </ul>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
