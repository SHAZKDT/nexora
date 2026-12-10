"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ROLE_LABEL, useAuth } from "@/components/auth";
import { Alert, Button, Card, CardHeader, Input, PageHeader } from "@/components/ui";
import { authApi } from "@/lib/api";

export default function AccountPage() {
  const router = useRouter();
  const { user, refresh } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  if (!user) return null;
  const forced = user.must_change_password;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (next !== repeat) return setError("The new passwords do not match.");
    setBusy(true);
    try {
      await authApi.changePassword(current, next);
      setDone(true);
      setCurrent("");
      setNext("");
      setRepeat("");
      const me = await refresh();
      if (forced && me) router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change the password");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Your account" description={`${user.full_name} · ${user.email} · ${ROLE_LABEL[user.role]}`} />
      {forced && (
        <div className="mb-4">
          <Alert tone="amber">An administrator set a temporary password for you. Choose your own password to continue.</Alert>
        </div>
      )}
      <Card className="max-w-md">
        <CardHeader title="Change password" />
        <form onSubmit={(e) => void submit(e)} className="space-y-3 px-5 py-4">
          {error && <Alert>{error}</Alert>}
          {done && !forced && <p className="text-sm text-emerald-700">Password changed. Your other sessions were signed out.</p>}
          <Input
            id="current"
            label={forced ? "Temporary password" : "Current password"}
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
          <Input
            id="new"
            label="New password (at least 12 characters)"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
          <Input
            id="repeat"
            label="Repeat the new password"
            type="password"
            autoComplete="new-password"
            required
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
          />
          <Button type="submit" disabled={busy || !current || !next}>
            {busy ? "Saving…" : "Change password"}
          </Button>
        </form>
      </Card>
    </>
  );
}
