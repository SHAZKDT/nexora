"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { authApi, SIGNED_OUT_EVENT, type Me, type PermissionName } from "@/lib/api";

interface AuthState {
  user: Me | null;
  loading: boolean;
  refresh: () => Promise<Me | null>;
  signOut: () => Promise<void>;
  can: (permission: PermissionName) => boolean;
}

const AuthContext = createContext<AuthState>({
  user: null,
  loading: true,
  refresh: async () => null,
  signOut: async () => undefined,
  can: () => false,
});

export const PUBLIC_PATHS = ["/login"];

/** Loads the signed-in user once; sends signed-out visitors to /login and users with a temporary
 * password to /account. The server enforces every permission; the UI only hides what a role cannot do. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  const refresh = useCallback(async () => {
    try {
      const me = await authApi.me();
      setUser(me);
      return me;
    } catch {
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const onSignedOut = () => {
      setUser(null);
      if (!PUBLIC_PATHS.includes(window.location.pathname)) {
        router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
      }
    };
    window.addEventListener(SIGNED_OUT_EVENT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, onSignedOut);
  }, [router]);

  useEffect(() => {
    if (loading) return;
    if (!user && !PUBLIC_PATHS.includes(pathname)) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    } else if (user?.must_change_password && pathname !== "/account") {
      router.replace("/account");
    }
  }, [loading, user, pathname, router]);

  const signOut = useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      setUser(null);
      router.replace("/login");
    }
  }, [router]);

  const can = useCallback((permission: PermissionName) => !!user?.permissions.includes(permission), [user]);

  return <AuthContext.Provider value={{ user, loading, refresh, signOut, can }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}

/** Renders children only for roles holding the permission (otherwise the fallback, if any). */
export function Can({ permission, children, fallback = null }: { permission: PermissionName; children: ReactNode; fallback?: ReactNode }) {
  return <>{useAuth().can(permission) ? children : fallback}</>;
}

export const ROLE_LABEL: Record<Me["role"], string> = { admin: "Administrator", manager: "Manager", sales: "Salesperson" };
