"use client";

import { useState } from "react";
import { KeyRound } from "lucide-react";
import { RequireAuth, useAuth } from "@/components/auth";
import { ErrorNote, PageTitle } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type User } from "@/lib/api";

export default function SettingsPage() {
  return (
    <RequireAuth>
      <Settings />
    </RequireAuth>
  );
}

function Settings() {
  const { user, demo } = useAuth();
  if (!user) return null;
  return (
    <div className="max-w-3xl">
      <PageTitle title="Settings" subtitle={user.email} />
      {demo ? (
        <Card>
          <CardContent className="py-6 text-sm text-muted-foreground">
            The public demo is read-only. Sign up to scan your own site with your own OpenRouter key.
          </CardContent>
        </Card>
      ) : (
        <OpenRouterKey user={user} />
      )}
    </div>
  );
}

function OpenRouterKey({ user }: { user: User }) {
  const { updateUser } = useAuth();
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      updateUser(await api<User>("/auth/me/openrouter-key", { method: "PUT", json: { key } }));
      setKey("");
      setSaved(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setError(null);
    setSaved(false);
    try {
      updateUser(await api<User>("/auth/me/openrouter-key", { method: "DELETE" }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" aria-hidden /> OpenRouter key
        </CardTitle>
        <CardDescription>
          AI scans call a model on OpenRouter with your key, so usage goes to your OpenRouter account. The quick
          crawl needs no key.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="flex items-center gap-2 rounded-lg border px-3 py-2">
          {user.openrouter_key_hint ? (
            <>
              <span>
                Your key: <span className="font-mono">{user.openrouter_key_hint}</span>
              </span>
              <Button variant="ghost" size="sm" className="ml-auto" onClick={remove}>
                Remove
              </Button>
            </>
          ) : (
            <span className="text-muted-foreground">
              {user.server_key_available
                ? "No key of your own yet. AI scans use this server's shared key."
                : "No key yet. Add one to run AI scans."}
            </span>
          )}
        </div>
        <form onSubmit={save} className="space-y-2">
          <Label htmlFor="openrouter-key">{user.openrouter_key_hint ? "Replace with a new key" : "Your key"}</Label>
          <Input
            id="openrouter-key"
            type="password"
            autoComplete="off"
            required
            placeholder="sk-or-v1-…"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            Create one at{" "}
            <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer" className="underline">
              openrouter.ai/keys
            </a>
            . Free models cost nothing (about 50 requests a day; one scan step is one request). Set a credit limit on
            the key in OpenRouter to cap what paid models can spend. GhostQA checks the key with OpenRouter, stores it
            encrypted, and never shows it again.
          </p>
          <ErrorNote error={error} />
          {saved && <p className="text-sm text-emerald-700">Key saved. Your AI scans now use it.</p>}
          <Button type="submit" disabled={busy}>
            {busy ? "Checking…" : "Save key"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
