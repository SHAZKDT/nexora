"use client";

import { useCallback, useEffect, useState } from "react";

import { ROLE_LABEL, useAuth } from "@/components/auth";
import { useConfirm } from "@/components/dialog";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, ErrorState, Input, LoadingState, PageHeader, Select } from "@/components/ui";
import { usersApi, type Role, type UserAccount } from "@/lib/api";

const ROLES: Role[] = ["sales", "manager", "admin"];
const ROLE_HELP: Record<Role, string> = {
  sales: "Research companies and review opportunities",
  manager: "Also the ICP, products, company profile and deleting companies",
  admin: "Also user management",
};

export default function UsersPage() {
  const { user: me, can } = useAuth();
  const [users, setUsers] = useState<UserAccount[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [draft, setDraft] = useState({ email: "", full_name: "", role: "sales" as Role, password: "" });
  const [resetFor, setResetFor] = useState<UserAccount | null>(null);
  const [resetPassword, setResetPassword] = useState("");
  const [confirm, dialog] = useConfirm();

  const load = useCallback(async () => {
    try {
      setUsers(await usersApi.list());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load users");
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  if (!can("manage_users")) return <Alert tone="amber">Only administrators can manage users.</Alert>;

  async function act(fn: () => Promise<unknown>, message: string) {
    setError(null);
    try {
      await fn();
      setNotice(message);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The change was not saved");
    }
  }

  async function create() {
    await act(
      () => usersApi.create(draft),
      `Created ${draft.email}. Give them the temporary password; they choose their own at first sign-in.`,
    );
    setDraft({ email: "", full_name: "", role: "sales", password: "" });
  }

  async function toggleActive(u: UserAccount) {
    const ok = await confirm({
      title: u.is_active ? `Deactivate ${u.full_name}?` : `Reactivate ${u.full_name}?`,
      body: u.is_active ? "They are signed out everywhere and cannot sign in. Their work and history are kept." : "They can sign in again.",
      confirmLabel: u.is_active ? "Deactivate" : "Reactivate",
      danger: u.is_active,
    });
    if (ok)
      await act(() => usersApi.update(u.id, { is_active: !u.is_active }), `${u.email} ${u.is_active ? "deactivated" : "reactivated"}.`);
  }

  async function changeRole(u: UserAccount, role: Role) {
    const ok = await confirm({
      title: `Make ${u.full_name} a ${ROLE_LABEL[role].toLowerCase()}?`,
      body: ROLE_HELP[role],
      confirmLabel: "Change role",
    });
    if (ok) await act(() => usersApi.update(u.id, { role }), `${u.email} is now ${ROLE_LABEL[role].toLowerCase()}.`);
    else await load();
  }

  return (
    <>
      {dialog}
      <PageHeader
        title="Users"
        description="Everyone who can sign in. Roles decide what each person may change; every change is in the audit log."
      />
      {error && (
        <div className="mb-4">
          <ErrorState message={error} />
        </div>
      )}
      {notice && (
        <div className="mb-4">
          <Alert tone="amber">{notice}</Alert>
        </div>
      )}
      <Card className="mb-4 overflow-x-auto">
        {!users && !error && <LoadingState />}
        {users && users.length === 0 && <EmptyState title="No users yet" />}
        {users && users.length > 0 && (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3 font-medium">User</th>
                <th className="px-5 py-3 font-medium">Role</th>
                <th className="px-5 py-3 font-medium">Status</th>
                <th className="px-5 py-3 font-medium">Last sign-in</th>
                <th className="px-5 py-3 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className="align-top">
                  <td className="px-5 py-3">
                    <p className="font-medium text-slate-800">
                      {u.full_name}
                      {u.id === me?.id && <span className="ml-1 text-xs text-slate-400">(you)</span>}
                    </p>
                    <p className="text-xs text-slate-500">{u.email}</p>
                  </td>
                  <td className="px-5 py-3">
                    <Select
                      id={`role-${u.id}`}
                      aria-label="Role"
                      value={u.role}
                      onChange={(e) => void changeRole(u, e.target.value as Role)}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {ROLE_LABEL[r]}
                        </option>
                      ))}
                    </Select>
                  </td>
                  <td className="px-5 py-3">
                    {u.is_active ? <Badge tone="green">Active</Badge> : <Badge>Deactivated</Badge>}
                    {u.must_change_password && <p className="mt-1 text-xs text-amber-700">Temporary password</p>}
                    {u.locked_until && new Date(u.locked_until) > new Date() && (
                      <p className="mt-1 text-xs text-red-700">Locked after failed sign-ins</p>
                    )}
                  </td>
                  <td className="px-5 py-3 text-slate-600">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}</td>
                  <td className="px-5 py-3">
                    <div className="flex flex-wrap justify-end gap-2">
                      <Button variant="secondary" onClick={() => setResetFor(u)}>
                        Set password
                      </Button>
                      {u.id !== me?.id && (
                        <Button variant={u.is_active ? "danger" : "secondary"} onClick={() => void toggleActive(u)}>
                          {u.is_active ? "Deactivate" : "Reactivate"}
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {resetFor && (
        <Card className="mb-4 max-w-xl">
          <CardHeader title={`Set a temporary password for ${resetFor.full_name}`} />
          <div className="space-y-3 px-5 py-4">
            <p className="text-sm text-slate-600">They are signed out everywhere and must choose their own password at next sign-in.</p>
            <Input
              id="reset-pw"
              label="Temporary password (at least 12 characters)"
              type="password"
              autoComplete="new-password"
              value={resetPassword}
              onChange={(e) => setResetPassword(e.target.value)}
            />
            <div className="flex gap-2">
              <Button
                disabled={resetPassword.length < 12}
                onClick={() =>
                  void act(() => usersApi.resetPassword(resetFor.id, resetPassword), `Temporary password set for ${resetFor.email}.`).then(
                    () => {
                      setResetFor(null);
                      setResetPassword("");
                    },
                  )
                }
              >
                Set password
              </Button>
              <Button variant="secondary" onClick={() => setResetFor(null)}>
                Cancel
              </Button>
            </div>
          </div>
        </Card>
      )}

      <Card className="max-w-3xl">
        <CardHeader title="Add a user" />
        <div className="grid gap-3 px-5 py-4 sm:grid-cols-2">
          <Input
            id="new-name"
            label="Full name"
            value={draft.full_name}
            onChange={(e) => setDraft({ ...draft, full_name: e.target.value })}
          />
          <Input
            id="new-email"
            label="Email"
            type="email"
            value={draft.email}
            onChange={(e) => setDraft({ ...draft, email: e.target.value })}
          />
          <div>
            <Select id="new-role" label="Role" value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value as Role })}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
            <p className="mt-1 text-xs text-slate-400">{ROLE_HELP[draft.role]}</p>
          </div>
          <Input
            id="new-password"
            label="Temporary password (at least 12 characters)"
            type="password"
            autoComplete="new-password"
            value={draft.password}
            onChange={(e) => setDraft({ ...draft, password: e.target.value })}
          />
          <div className="sm:col-span-2">
            <Button disabled={!draft.email || !draft.full_name || draft.password.length < 12} onClick={() => void create()}>
              Add user
            </Button>
          </div>
        </div>
      </Card>
    </>
  );
}
