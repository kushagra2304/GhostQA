"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useBug, useSession } from "@/components/providers";
import { sendJson } from "@/lib/useFetch";
import { safeNext } from "@/lib/nav";

export default function SignupPage() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const { refresh } = useSession();
  // BUG-15: with the bug on, the email field is plain text and the server does
  // not validate it, so an address like "abc" creates an account.
  const acceptsAnyEmail = useBug("signup_invalid_email");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (form.password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setBusy(true);
    const res = await sendJson("/api/auth/signup", "POST", form);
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
      <h1 className="text-2xl font-bold">Create an account</h1>
      <form onSubmit={submit} className="space-y-4">
        <div className="space-y-1">
          <label htmlFor="name" className="block text-sm">
            Full name
          </label>
          <input id="name" required autoComplete="name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        <div className="space-y-1">
          <label htmlFor="email" className="block text-sm">
            Email
          </label>
          <input
            id="email"
            type={acceptsAnyEmail ? "text" : "email"}
            required
            autoComplete="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            className="w-full rounded border border-stone-300 px-3 py-2"
          />
        </div>
        <div className="space-y-1">
          <label htmlFor="password" className="block text-sm">
            Password (at least 8 characters)
          </label>
          <input id="password" type="password" required autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded bg-emerald-600 px-4 py-2 text-white hover:bg-emerald-700 disabled:opacity-60">
          {busy ? "Creating account…" : "Sign up"}
        </button>
      </form>
      <p className="text-sm text-stone-600">
        Already have an account? <Link href={`/login?next=${encodeURIComponent(next)}`} className="underline">Log in</Link>
      </p>
    </div>
  );
}
