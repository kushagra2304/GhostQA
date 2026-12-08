"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, isDemoSession, setToken, type User } from "@/lib/api";

type AuthState = {
  user: User | null;
  ready: boolean;
  demo: boolean; // the public demo's read-only session
  signIn: (token: string) => Promise<void>;
  signOut: () => void;
  updateUser: (user: User) => void;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const load = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setReady(true);
      return;
    }
    try {
      setUser(await api<User>("/auth/me"));
    } catch {
      setUser(null);
    }
    setReady(true);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load the session once on mount
    load();
    const onLogout = () => setUser(null);
    window.addEventListener("ghostqa:logout", onLogout);
    return () => window.removeEventListener("ghostqa:logout", onLogout);
  }, [load]);

  const signIn = useCallback(
    async (token: string) => {
      setToken(token);
      await load();
    },
    [load],
  );

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const demo = Boolean(user) && isDemoSession();
  return (
    <AuthContext.Provider value={{ user, ready, demo, signIn, signOut, updateUser: setUser }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/** Wrap pages that need a signed-in user; sends visitors to /login. */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (ready && !user) router.replace("/login");
  }, [ready, user, router]);
  if (!ready || !user) return <p className="p-8 text-sm text-muted-foreground">Loading…</p>;
  return <>{children}</>;
}
