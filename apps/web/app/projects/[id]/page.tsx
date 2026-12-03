"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { KeyRound, Play, Trash2 } from "lucide-react";
import { RequireAuth } from "@/components/auth";
import { ErrorNote, PageTitle, StatusBadge } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type Credential, type Project, type Run } from "@/lib/api";
import { duration, money, MODELS, timeAgo } from "@/lib/labels";

export default function ProjectPage() {
  return (
    <RequireAuth>
      <ProjectView />
    </RequireAuth>
  );
}

function ProjectView() {
  const { id } = useParams<{ id: string }>();
  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, r] = await Promise.all([api<Project>(`/projects/${id}`), api<Run[]>(`/projects/${id}/runs`)]);
      setProject(p);
      setRuns(r);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load
    load();
  }, [load]);

  if (error) return <ErrorNote error={error} />;
  if (!project) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <>
      <PageTitle
        title={project.name}
        subtitle={
          <a href={project.base_url} target="_blank" rel="noreferrer" className="font-mono underline">
            {project.base_url}
          </a>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <NewScan projectId={project.id} />
        <TestAccounts projectId={project.id} />
      </div>
      <Card className="mt-6">
        <CardHeader>
          <CardTitle>Scan history</CardTitle>
          <CardDescription>Open a scan to watch it live or read its report.</CardDescription>
        </CardHeader>
        <CardContent>
          {runs.length === 0 ? (
            <p className="text-sm text-muted-foreground">No scans yet. Start your first one above.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Started</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Explorer</TableHead>
                  <TableHead className="text-right">Steps</TableHead>
                  <TableHead className="text-right">Problems found</TableHead>
                  <TableHead className="text-right">Time</TableHead>
                  <TableHead className="text-right">Cost</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell>
                      <Link href={`/runs/${r.id}`} className="font-medium underline">
                        {timeAgo(r.created_at)}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={r.status} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {MODELS.find((m) => m.value === r.model)?.label ?? r.model}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{r.steps_taken}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.findings_count}</TableCell>
                    <TableCell className="text-right tabular-nums">{duration(r.started_at, r.finished_at)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(r.llm_cost_usd)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  );
}

function NewScan({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [model, setModel] = useState(MODELS[0].value);
  const [maxSteps, setMaxSteps] = useState(100);
  const [maxCost, setMaxCost] = useState(0.5);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = MODELS.find((m) => m.value === model)!;

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const run = await api<Run>(`/projects/${projectId}/runs`, {
        method: "POST",
        json: { mode: "qa", model, max_steps: maxSteps, max_cost_usd: maxCost },
      });
      router.push(`/runs/${run.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Start a scan</CardTitle>
        <CardDescription>GhostQA opens a real browser, uses your app like a visitor would, and reports what breaks.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={start} className="space-y-5">
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">What to check</legend>
            <label className="flex items-start gap-3 rounded-lg border p-3">
              <input type="radio" name="mode" defaultChecked className="mt-1" />
              <span>
                <span className="block text-sm font-medium">Bugs (QA mode)</span>
                <span className="text-sm text-muted-foreground">Broken pages, links, buttons, forms, phone layout, slow pages.</span>
              </span>
            </label>
            <label className="flex items-start gap-3 rounded-lg border p-3 opacity-60">
              <input type="radio" name="mode" disabled className="mt-1" />
              <span>
                <span className="block text-sm font-medium">Security (coming soon)</span>
                <span className="text-sm text-muted-foreground">Needs proof that you own the site first.</span>
              </span>
            </label>
          </fieldset>
          <div className="space-y-1.5">
            <Label htmlFor="model">Explorer</Label>
            <select
              id="model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="h-9 w-full rounded-lg border bg-background px-3 text-sm"
            >
              {MODELS.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            <p className="text-sm text-muted-foreground">{chosen.explain}</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="steps">Stop after this many actions</Label>
              <Input id="steps" type="number" min={1} max={500} value={maxSteps} onChange={(e) => setMaxSteps(Number(e.target.value))} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cost">Spending limit (USD)</Label>
              <Input id="cost" type="number" min={0} max={20} step={0.05} value={maxCost} onChange={(e) => setMaxCost(Number(e.target.value))} />
            </div>
          </div>
          <ErrorNote error={error} />
          <Button type="submit" size="lg" disabled={busy}>
            <Play /> {busy ? "Starting…" : "Start scan"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function TestAccounts({ projectId }: { projectId: string }) {
  const [accounts, setAccounts] = useState<Credential[]>([]);
  const [form, setForm] = useState({ label: "", username: "", password: "" });
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setAccounts(await api<Credential[]>(`/projects/${projectId}/credentials`));
  }, [projectId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load
    load().catch((err) => setError(err.message));
  }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api(`/projects/${projectId}/credentials`, { method: "POST", json: form });
      setForm({ label: "", username: "", password: "" });
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function remove(id: string) {
    await api(`/projects/${projectId}/credentials/${id}`, { method: "DELETE" });
    await load();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" aria-hidden /> Test accounts
        </CardTitle>
        <CardDescription>Optional. Logins GhostQA may use. Never use a real customer&apos;s account.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {accounts.length > 0 && (
          <ul className="divide-y rounded-lg border text-sm">
            {accounts.map((a) => (
              <li key={a.id} className="flex items-center gap-2 px-3 py-2">
                <span className="font-medium">{a.label}</span>
                <span className="truncate text-muted-foreground">{a.username}</span>
                <Button variant="ghost" size="icon-sm" className="ml-auto" aria-label={`Remove ${a.label}`} onClick={() => remove(a.id)}>
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={add} className="space-y-2">
          <Input required placeholder='Label, e.g. "user A"' value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
          <Input required placeholder="Username or email" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <Input required type="password" placeholder="Password (stored encrypted)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <ErrorNote error={error} />
          <Button type="submit" variant="outline" className="w-full">
            Add test account
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
