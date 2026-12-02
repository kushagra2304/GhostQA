"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/providers";
import { safeNext } from "@/lib/nav";
import { sendJson } from "@/lib/useFetch";

export default function LoginPage() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const { refresh } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const res = await sendJson("/api/auth/login", "POST", { email, password });
    setBusy(false);
    if (!res.ok) {
      setError(res.data.error);
      return;
    }
    await refresh();
    router.push(next);
  }

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-bold">Log in</h1>
      <form onSubmit={submit} className="space-y-4">
        <div className="space-y-1">
          <label htmlFor="email" className="block text-sm">
            Email
          </label>
          <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        <div className="space-y-1">
          <label htmlFor="password" className="block text-sm">
            Password
          </label>
          <input id="password" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded bg-stone-900 px-4 py-2 text-white hover:bg-stone-700 disabled:opacity-60">
          {busy ? "Logging in…" : "Log in"}
        </button>
      </form>
      <p className="text-sm text-stone-600">
        New here? <Link href={`/signup?next=${encodeURIComponent(next)}`} className="underline">Create an account</Link>
      </p>
    </div>
  );
}
