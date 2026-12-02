"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { BugFlags, BugKey } from "@/lib/bugs";

export type SessionUser = { id: number; email: string; name: string; phone: string };

type SessionState = {
  user: SessionUser | null;
  loaded: boolean;
  cartCount: number;
  refresh: () => Promise<void>;
};

const BugsContext = createContext<BugFlags | null>(null);
const SessionContext = createContext<SessionState | null>(null);

export function Providers({ flags, children }: { flags: BugFlags; children: React.ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [cartCount, setCartCount] = useState(0);

  const refresh = useCallback(async () => {
    const me = await fetch("/api/auth/me").then((r) => r.json());
    setUser(me.user);
    if (me.user) {
      const cart = await fetch("/api/cart").then((r) => r.json());
      setCartCount(
        (cart.items ?? []).reduce((n: number, i: { quantity: number }) => n + i.quantity, 0),
      );
    } else {
      setCartCount(0);
    }
    setLoaded(true);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial session fetch
    refresh();
  }, [refresh]);

  return (
    <BugsContext.Provider value={flags}>
      <SessionContext.Provider value={{ user, loaded, cartCount, refresh }}>
        {children}
      </SessionContext.Provider>
    </BugsContext.Provider>
  );
}

/** Is a planted bug switched on? (flags come from the server's BUGS env var) */
export function useBug(key: BugKey): boolean {
  const flags = useContext(BugsContext);
  if (!flags) throw new Error("useBug must be used inside <Providers>");
  return flags[key];
}

export function useSession(): SessionState {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside <Providers>");
  return session;
}
