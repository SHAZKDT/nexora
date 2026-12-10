"use client";

import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth";
import { Alert, Button, Card, CardHeader, ErrorState, Input, LoadingState, PageHeader } from "@/components/ui";
import { settingsApi, type OrganizationProfile } from "@/lib/api";

const EMPTY: OrganizationProfile = { company_name: "", website: "", description: "", value_proposition: "", target_markets: "" };

function Area({
  label,
  hint,
  value,
  onChange,
  disabled,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (v: string) => void;
  disabled: boolean;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      <textarea
        rows={3}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600 disabled:bg-slate-50"
      />
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

export default function OrganizationPage() {
  const { can } = useAuth();
  const editable = can("manage_settings");
  const [profile, setProfile] = useState<OrganizationProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    settingsApi
      .organization()
      .then((p) => setProfile(p ?? EMPTY))
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the profile"));
  useEffect(() => {
    void load();
  }, []);

  async function save() {
    if (!profile) return;
    setBusy(true);
    setError(null);
    try {
      const result = await settingsApi.saveOrganization(profile);
      setProfile(result);
      setSaved(`Saved by ${result.updated_by ?? "you"}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  const set = (key: keyof OrganizationProfile) => (v: string) => setProfile({ ...(profile ?? EMPTY), [key]: v });

  return (
    <>
      <PageHeader
        title="Company profile"
        description="Who we are. The description and value proposition are given to the local AI model when it looks for opportunities, so it can judge fit."
      />
      {error && !profile && <ErrorState message={error} onRetry={() => void load()} />}
      {!profile && !error && <LoadingState />}
      {profile && (
        <Card className="max-w-3xl">
          <CardHeader title="Our company" />
          <div className="space-y-3 px-5 py-4">
            {!editable && <Alert tone="amber">Only managers and administrators can change the company profile.</Alert>}
            {error && <Alert>{error}</Alert>}
            <div className="grid gap-3 sm:grid-cols-2">
              <Input
                id="org-name"
                label="Company name"
                value={profile.company_name}
                disabled={!editable}
                onChange={(e) => set("company_name")(e.target.value)}
              />
              <Input
                id="org-website"
                label="Website"
                value={profile.website ?? ""}
                disabled={!editable}
                onChange={(e) => set("website")(e.target.value)}
              />
            </div>
            <Area label="What we do" value={profile.description ?? ""} onChange={set("description")} disabled={!editable} />
            <Area
              label="Value proposition"
              hint="Why customers choose us"
              value={profile.value_proposition ?? ""}
              onChange={set("value_proposition")}
              disabled={!editable}
            />
            <Area label="Markets we serve" value={profile.target_markets ?? ""} onChange={set("target_markets")} disabled={!editable} />
            {editable && (
              <div className="flex items-center gap-3">
                <Button disabled={busy || !profile.company_name.trim()} onClick={() => void save()}>
                  {busy ? "Saving…" : "Save profile"}
                </Button>
                {saved && <span className="text-sm text-emerald-700">{saved}</span>}
              </div>
            )}
          </div>
        </Card>
      )}
    </>
  );
}
