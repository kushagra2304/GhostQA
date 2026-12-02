"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/providers";
import { sendJson } from "@/lib/useFetch";

export default function ProfilePage() {
  const { user, loaded, refresh } = useSession();

  if (!loaded) return <p className="text-stone-500">Loading…</p>;
  if (!user) {
    return (
      <p>
        Please <Link href="/login?next=/profile" className="underline">log in</Link> to edit your profile.
      </p>
    );
  }
  return <ProfileForm key={user.id} initialName={user.name} initialPhone={user.phone} email={user.email} onSaved={refresh} />;
}

function ProfileForm(props: { initialName: string; initialPhone: string; email: string; onSaved: () => Promise<void> }) {
  const [name, setName] = useState(props.initialName);
  const [phone, setPhone] = useState(props.initialPhone);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    const res = await sendJson("/api/profile", "PUT", { name, phone });
    setSaving(false);
    if (res.ok) {
      setMessage({ ok: true, text: "Profile saved." });
      await props.onSaved();
    } else {
      setMessage({ ok: false, text: "Something went wrong while saving. Please try again." });
    }
  }

  return (
    <div className="max-w-md space-y-6">
      <h1 className="text-2xl font-bold">Your profile</h1>
      <p className="text-sm text-stone-600">Signed in as {props.email}</p>
      <form onSubmit={save} className="space-y-4">
        <div className="space-y-1">
          <label htmlFor="name" className="block text-sm">
            Name
          </label>
          <input id="name" required value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        <div className="space-y-1">
          <label htmlFor="phone" className="block text-sm">
            Phone (optional)
          </label>
          <input id="phone" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} className="w-full rounded border border-stone-300 px-3 py-2" />
        </div>
        <button type="submit" disabled={saving} className="rounded bg-stone-900 px-4 py-2 text-white hover:bg-stone-700 disabled:opacity-60">
          {saving ? "Saving…" : "Save changes"}
        </button>
        {message && (
          <p role="status" className={message.ok ? "text-sm text-emerald-700" : "text-sm text-red-600"}>
            {message.text}
          </p>
        )}
      </form>
    </div>
  );
}
