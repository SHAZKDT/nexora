"use client";

import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, CardHeader, Input, PageHeader, Select } from "@/components/ui";
import {
  qualificationApi,
  SCORE_CATEGORIES,
  type DisqualificationRule,
  type ICPCriteria,
  type ICPVersion,
  type Product,
  type ProductInput,
  type ScoreCategory,
} from "@/lib/api";

const EMPTY: ICPCriteria = {
  target_industries: [],
  excluded_industries: [],
  target_countries: [],
  target_regions: [],
  preferred_company_sizes: [],
  revenue_ranges: [],
  preferred_business_models: [],
  target_technologies: [],
  operational_characteristics: [],
  business_challenges: [],
  positive_signals: [],
  negative_signals: [],
  disqualification_rules: [],
  weights: {
    industry_fit: 20,
    company_size_fit: 10,
    geographic_fit: 15,
    product_relevance: 20,
    operational_need: 15,
    growth_signals: 5,
    technology_fit: 5,
    evidence_quality: 10,
  },
  thresholds: { strong_fit: 75, potential_fit: 50, min_coverage: 0.5 },
};

const WEIGHT_LABELS: Record<ScoreCategory, string> = {
  industry_fit: "Industry fit",
  company_size_fit: "Company size fit",
  geographic_fit: "Geographic fit",
  product_relevance: "Product relevance",
  operational_need: "Operational need",
  growth_signals: "Growth signals",
  technology_fit: "Technology fit",
  evidence_quality: "Evidence quality",
};

const SIZE_PRESETS = ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001+"];
const REGIONS = "Europe, EU, DACH, Nordics, Benelux, UK and Ireland, Iberia, Baltics, CEE, North America, Latin America, Middle East, GCC, MENA, Africa, APAC, ASEAN, Oceania, EMEA";

type ListKey = Exclude<keyof ICPCriteria, "disqualification_rules" | "weights" | "thresholds">;

const split = (text: string) => text.split(/[,\n]/).map((t) => t.trim()).filter(Boolean);

function TermsField({ label, hint, value, onChange }: { label: string; hint?: string; value: string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => setText(value.join(", ")), [value]);
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      <textarea
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => onChange(split(text))}
        className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
        placeholder="Comma-separated"
      />
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

export default function ICPPage() {
  const [versions, setVersions] = useState<ICPVersion[]>([]);
  const [criteria, setCriteria] = useState<ICPCriteria>(EMPTY);
  const [name, setName] = useState("Default");
  const [note, setNote] = useState("");
  const [activate, setActivate] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ tone: "red" | "amber"; text: string } | null>(null);

  const load = useCallback(async () => {
    const list = await qualificationApi.icps();
    setVersions(list);
    const active = list.find((v) => v.is_active) ?? list[0];
    if (active) {
      setCriteria(active.criteria);
      setName(active.name);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const set = (key: ListKey) => (value: string[]) => setCriteria((c) => ({ ...c, [key]: value }));
  const active = versions.find((v) => v.is_active);
  const totalWeight = SCORE_CATEGORIES.reduce((sum, c) => sum + (criteria.weights[c] || 0), 0);

  function toggleSize(size: string) {
    const has = criteria.preferred_company_sizes.includes(size);
    set("preferred_company_sizes")(has ? criteria.preferred_company_sizes.filter((s) => s !== size) : [...criteria.preferred_company_sizes, size]);
  }

  function setRule(index: number, patch: Partial<DisqualificationRule>) {
    setCriteria((c) => ({ ...c, disqualification_rules: c.disqualification_rules.map((r, i) => (i === index ? { ...r, ...patch } : r)) }));
  }

  async function save() {
    setSaving(true);
    setMessage(null);
    try {
      const saved = await qualificationApi.createIcp({ name, change_note: note || undefined, criteria, activate });
      setNote("");
      setMessage({
        tone: "amber",
        text: `Saved as version ${saved.version}.${saved.is_active ? " It is active: every company is being re-scored." : " Not active yet."}`,
      });
      await load();
    } catch (e) {
      setMessage({ tone: "red", text: e instanceof Error ? e.message : "Could not save" });
    } finally {
      setSaving(false);
    }
  }

  async function activateVersion(id: string) {
    try {
      await qualificationApi.activateIcp(id);
      setMessage({ tone: "amber", text: "Version activated: every company is being re-scored." });
      await load();
    } catch (e) {
      setMessage({ tone: "red", text: e instanceof Error ? e.message : "Could not activate" });
    }
  }

  return (
    <>
      <PageHeader
        title="Ideal Customer Profile"
        description="Who we sell to. Companies are scored against the active version with fixed rules; every change creates a new version."
        action={active && <Badge tone="green">Active: {active.name} v{active.version}</Badge>}
      />
      <div className="mb-4">
        <Alert tone="amber">
          Sign-in arrives in a later phase: until then anyone using the app can change the ICP. Every change is recorded in the audit log.
        </Alert>
      </div>
      {message && <div className="mb-4"><Alert tone={message.tone}>{message.text}</Alert></div>}

      <div className="space-y-6">
        <Card>
          <CardHeader title="Industries, location and size" />
          <div className="grid gap-4 px-5 py-4 sm:grid-cols-2">
            <TermsField label="Target industries" value={criteria.target_industries} onChange={set("target_industries")} />
            <TermsField label="Excluded industries (disqualify)" value={criteria.excluded_industries} onChange={set("excluded_industries")} />
            <TermsField label="Target countries" hint="Names or codes, e.g. Germany, UK, US" value={criteria.target_countries} onChange={set("target_countries")} />
            <TermsField label="Target regions" hint={REGIONS} value={criteria.target_regions} onChange={set("target_regions")} />
            <div>
              <span className="mb-1 block text-xs font-medium text-slate-600">Preferred company sizes (employees)</span>
              <div className="flex flex-wrap gap-2">
                {SIZE_PRESETS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => toggleSize(s)}
                    className={"rounded-full border px-3 py-1 text-sm " + (criteria.preferred_company_sizes.includes(s) ? "border-brand-600 bg-brand-50 text-brand-700" : "border-slate-200 text-slate-600")}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <span className="mt-1 block text-xs text-slate-400">Only the sizes your team supplies are used; size is never estimated.</span>
            </div>
            <TermsField label="Revenue ranges (where known)" hint="e.g. $10M-$50M, 100M+" value={criteria.revenue_ranges} onChange={set("revenue_ranges")} />
          </div>
        </Card>

        <Card>
          <CardHeader title="What makes a good customer" />
          <div className="grid gap-4 px-5 py-4 sm:grid-cols-2">
            <TermsField label="Preferred business models" hint="e.g. B2B, manufacturer, subscription" value={criteria.preferred_business_models} onChange={set("preferred_business_models")} />
            <TermsField label="Target technologies" value={criteria.target_technologies} onChange={set("target_technologies")} />
            <TermsField label="Operational characteristics" hint="e.g. warehouse, fleet, field service" value={criteria.operational_characteristics} onChange={set("operational_characteristics")} />
            <TermsField label="Business challenges we solve" value={criteria.business_challenges} onChange={set("business_challenges")} />
            <TermsField label="Positive signals (+3 points each, up to +9)" value={criteria.positive_signals} onChange={set("positive_signals")} />
            <TermsField label="Negative signals (−5 points each, up to −15)" value={criteria.negative_signals} onChange={set("negative_signals")} />
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Disqualification rules"
            action={
              <Button
                variant="secondary"
                onClick={() => setCriteria((c) => ({ ...c, disqualification_rules: [...c.disqualification_rules, { field: "industry", values: [], reason: "" }] }))}
              >
                Add rule
              </Button>
            }
          />
          <div className="space-y-3 px-5 py-4">
            <p className="text-xs text-slate-500">
              A matching rule disqualifies the company whatever its score. Rules never fire on missing data.
            </p>
            {criteria.disqualification_rules.map((rule, i) => (
              <div key={i} className="grid items-end gap-3 sm:grid-cols-[10rem_1fr_1fr_auto]">
                <Select id={`rule-field-${i}`} label="When" value={rule.field} onChange={(e) => setRule(i, { field: e.target.value as DisqualificationRule["field"] })}>
                  <option value="industry">Industry is</option>
                  <option value="country">Country is</option>
                  <option value="region">Region is</option>
                  <option value="employee_range">Employees in</option>
                  <option value="revenue_range">Revenue in</option>
                  <option value="any_text">Any text mentions</option>
                </Select>
                <Input id={`rule-values-${i}`} label="Values" defaultValue={rule.values.join(", ")} onBlur={(e) => setRule(i, { values: split(e.target.value) })} />
                <Input id={`rule-reason-${i}`} label="Reason shown" value={rule.reason} onChange={(e) => setRule(i, { reason: e.target.value })} />
                <Button variant="danger" onClick={() => setCriteria((c) => ({ ...c, disqualification_rules: c.disqualification_rules.filter((_, j) => j !== i) }))}>
                  Remove
                </Button>
              </div>
            ))}
            {criteria.disqualification_rules.length === 0 && <p className="text-sm text-slate-400">No rules.</p>}
          </div>
        </Card>

        <Card>
          <CardHeader title="Scoring weights and thresholds" />
          <div className="grid gap-4 px-5 py-4 sm:grid-cols-4">
            {SCORE_CATEGORIES.map((c) => (
              <label key={c} className="block">
                <span className="mb-1 block text-xs font-medium text-slate-600">
                  {WEIGHT_LABELS[c]} <span className="text-slate-400">({totalWeight ? Math.round(((criteria.weights[c] || 0) / totalWeight) * 100) : 0}%)</span>
                </span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={criteria.weights[c]}
                  onChange={(e) => setCriteria((x) => ({ ...x, weights: { ...x.weights, [c]: Number(e.target.value) } }))}
                  className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
            ))}
            <Input id="t-strong" type="number" label="Strong fit from (score)" value={criteria.thresholds.strong_fit}
              onChange={(e) => setCriteria((x) => ({ ...x, thresholds: { ...x.thresholds, strong_fit: Number(e.target.value) } }))} />
            <Input id="t-potential" type="number" label="Potential fit from (score)" value={criteria.thresholds.potential_fit}
              onChange={(e) => setCriteria((x) => ({ ...x, thresholds: { ...x.thresholds, potential_fit: Number(e.target.value) } }))} />
            <Input id="t-coverage" type="number" label="Needs review below (% known)" value={Math.round(criteria.thresholds.min_coverage * 100)}
              onChange={(e) => setCriteria((x) => ({ ...x, thresholds: { ...x.thresholds, min_coverage: Number(e.target.value) / 100 } }))} />
          </div>
          <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">
            Unknown categories are left out of the score, never counted as zero. When less than the given share of the weight is known, the
            company is marked Needs review.
          </p>
        </Card>

        <Card>
          <CardHeader title="Save" />
          <div className="flex flex-wrap items-end gap-4 px-5 py-4">
            <div className="w-56"><Input id="icp-name" label="Profile name" value={name} onChange={(e) => setName(e.target.value)} /></div>
            <div className="min-w-64 flex-1"><Input id="icp-note" label="What changed (kept with the version)" value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <label className="flex items-center gap-2 pb-2 text-sm text-slate-600">
              <input type="checkbox" checked={activate} onChange={(e) => setActivate(e.target.checked)} /> Activate and re-score all companies
            </label>
            <Button disabled={saving || totalWeight <= 0} onClick={() => void save()}>{saving ? "Saving…" : "Save as new version"}</Button>
          </div>
        </Card>

        <ProductsCard />

        <Card>
          <CardHeader title="Version history" />
          <ul className="divide-y divide-slate-100">
            {versions.map((v) => (
              <li key={v.id} className="flex items-center justify-between gap-4 px-5 py-3 text-sm">
                <div>
                  <span className="font-medium text-slate-800">{v.name} v{v.version}</span>{" "}
                  <span className="text-slate-500">· {new Date(v.created_at).toLocaleString()} · {v.created_by}</span>
                  {v.change_note && <p className="text-slate-600">{v.change_note}</p>}
                </div>
                {v.is_active ? <Badge tone="green">Active</Badge> : <Button variant="secondary" onClick={() => void activateVersion(v.id)}>Activate</Button>}
              </li>
            ))}
            {versions.length === 0 && <li className="px-5 py-4 text-sm text-slate-500">No ICP saved yet.</li>}
          </ul>
        </Card>
      </div>
    </>
  );
}

const BLANK_PRODUCT: ProductInput = { name: "", category: null, description: null, keywords: [], problems_solved: [], target_industries: [], is_active: true };

function ProductsCard() {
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

  return (
    <Card>
      <CardHeader title="Our products and services" />
      <div className="space-y-4 px-5 py-4">
        <p className="text-xs text-slate-500">
          Product relevance is scored by finding these keywords, problems and industries in each company&apos;s research. Changes re-score
          every company.
        </p>
        {error && <Alert>{error}</Alert>}
        <ul className="divide-y divide-slate-100 rounded-md border border-slate-100">
          {products.map((p) => (
            <li key={p.id} className="flex items-start justify-between gap-4 px-4 py-3 text-sm">
              <div>
                <span className="font-medium text-slate-800">{p.name}</span> {!p.is_active && <Badge>Inactive</Badge>}
                <p className="text-xs text-slate-500">
                  Keywords: {p.keywords.join(", ") || "—"} · Problems: {p.problems_solved.join(", ") || "—"} · Industries:{" "}
                  {p.target_industries.join(", ") || "—"}
                </p>
              </div>
              <div className="flex gap-2">
                <Button variant="secondary" onClick={() => { setEditing(p.id); setDraft({ ...p }); }}>Edit</Button>
                <Button variant="danger" onClick={() => void qualificationApi.deleteProduct(p.id).then(load)}>Delete</Button>
              </div>
            </li>
          ))}
          {products.length === 0 && <li className="px-4 py-3 text-sm text-slate-400">No products yet.</li>}
        </ul>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input id="p-name" label="Name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          <TermsField label="Keywords" value={draft.keywords} onChange={(v) => setDraft({ ...draft, keywords: v })} />
          <TermsField label="Problems solved" value={draft.problems_solved} onChange={(v) => setDraft({ ...draft, problems_solved: v })} />
          <TermsField label="Target industries" value={draft.target_industries} onChange={(v) => setDraft({ ...draft, target_industries: v })} />
        </div>
        <div className="flex gap-2">
          <Button disabled={!draft.name.trim()} onClick={() => void save()}>{editing ? "Save product" : "Add product"}</Button>
          {editing && <Button variant="secondary" onClick={() => { setEditing(null); setDraft(BLANK_PRODUCT); }}>Cancel</Button>}
        </div>
      </div>
    </Card>
  );
}
