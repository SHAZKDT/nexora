"use client";

import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth";
import { useConfirm } from "@/components/dialog";
import { TermsField } from "@/components/terms";
import { Alert, Badge, Button, Card, CardHeader, Input } from "@/components/ui";
import { qualificationApi, type Product, type ProductInput } from "@/lib/api";

const BLANK_PRODUCT: ProductInput = {
  name: "",
  category: null,
  description: null,
  keywords: [],
  problems_solved: [],
  target_industries: [],
  target_company_types: [],
  business_outcomes: [],
  operational_challenges: [],
  disqualifying_conditions: [],
  is_active: true,
};

function list(label: string, values: string[]) {
  return values.length ? (
    <span>
      <span className="text-slate-400">{label}:</span> {values.join(", ")}
    </span>
  ) : null;
}

/** What we sell. Used for ICP product relevance and for opportunity discovery. */
export function ProductsCard() {
  const canEdit = useAuth().can("manage_icp");
  const [confirm, dialog] = useConfirm();
  const [products, setProducts] = useState<Product[]>([]);
  const [draft, setDraft] = useState<ProductInput>(BLANK_PRODUCT);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => setProducts(await qualificationApi.products()), []);
  useEffect(() => {
    void load();
  }, [load]);

  async function save() {
    setError(null);
    try {
      if (editing) await qualificationApi.updateProduct(editing, draft);
      else await qualificationApi.createProduct(draft);
      setDraft(BLANK_PRODUCT);
      setEditing(null);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the product");
    }
  }

  async function remove(p: Product) {
    const ok = await confirm({
      title: `Delete "${p.name}"?`,
      body: "It is no longer used for scoring or opportunity discovery, and every company is re-scored. Existing opportunities keep its name.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (ok) await qualificationApi.deleteProduct(p.id).then(load);
  }

  const set = (key: keyof ProductInput) => (v: string[]) => setDraft({ ...draft, [key]: v });

  return (
    <Card>
      {dialog}
      <CardHeader title="Our products and services" />
      <div className="space-y-4 px-5 py-4">
        {error && <Alert>{error}</Alert>}
        <ul className="divide-y divide-slate-100 rounded-md border border-slate-100">
          {products.map((p) => (
            <li key={p.id} className="flex items-start justify-between gap-4 px-4 py-3 text-sm">
              <div className="min-w-0">
                <span className="font-medium text-slate-800">{p.name}</span> {!p.is_active && <Badge>Inactive</Badge>}
                {p.description && <p className="text-slate-600">{p.description}</p>}
                <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-slate-500">
                  {list("Problems", p.problems_solved)}
                  {list("Challenges", p.operational_challenges)}
                  {list("Outcomes", p.business_outcomes)}
                  {list("Industries", p.target_industries)}
                  {list("Company types", p.target_company_types)}
                  {list("Keywords", p.keywords)}
                  {list("Not for", p.disqualifying_conditions)}
                </p>
              </div>
              {canEdit && (
                <div className="flex shrink-0 gap-2">
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setEditing(p.id);
                      setDraft({ ...BLANK_PRODUCT, ...p });
                    }}
                  >
                    Edit
                  </Button>
                  <Button variant="danger" onClick={() => void remove(p)}>
                    Delete
                  </Button>
                </div>
              )}
            </li>
          ))}
          {products.length === 0 && <li className="px-4 py-3 text-sm text-slate-400">No products yet.</li>}
        </ul>

        {!canEdit && <p className="text-sm text-slate-500">Only managers and administrators can change products and services.</p>}
        {canEdit && (
          <div className="rounded-md border border-slate-100 p-4">
            <p className="mb-3 text-sm font-medium text-slate-700">{editing ? "Edit product or service" : "Add a product or service"}</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Input id="p-name" label="Name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-600">Status</span>
                <span className="flex h-9 items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={draft.is_active} onChange={(e) => setDraft({ ...draft, is_active: e.target.checked })} />
                  Active (suggested and scored)
                </span>
              </label>
              <label className="block sm:col-span-2">
                <span className="mb-1 block text-xs font-medium text-slate-600">Description</span>
                <textarea
                  rows={2}
                  value={draft.description ?? ""}
                  onChange={(e) => setDraft({ ...draft, description: e.target.value || null })}
                  className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                />
              </label>
              <TermsField label="Problems solved" value={draft.problems_solved} onChange={set("problems_solved")} />
              <TermsField label="Business outcomes" value={draft.business_outcomes} onChange={set("business_outcomes")} />
              <TermsField
                label="Relevant operational challenges"
                value={draft.operational_challenges}
                onChange={set("operational_challenges")}
              />
              <TermsField label="Keywords" value={draft.keywords} onChange={set("keywords")} />
              <TermsField label="Target industries" value={draft.target_industries} onChange={set("target_industries")} />
              <TermsField
                label="Target company types"
                hint="E.g. manufacturer, 3PL, school"
                value={draft.target_company_types}
                onChange={set("target_company_types")}
              />
              <TermsField
                label="Disqualifying conditions"
                hint="If any of these is found for a company, this product is not suggested to it"
                value={draft.disqualifying_conditions}
                onChange={set("disqualifying_conditions")}
              />
            </div>
            <div className="mt-3 flex gap-2">
              <Button disabled={!draft.name.trim()} onClick={() => void save()}>
                {editing ? "Save product" : "Add product"}
              </Button>
              {editing && (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setEditing(null);
                    setDraft(BLANK_PRODUCT);
                  }}
                >
                  Cancel
                </Button>
              )}
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}
