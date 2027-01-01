"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { BadgeCheck, GitBranch, KeyRound, Play, ShieldCheck, Trash2 } from "lucide-react";
import { RequireAuth, useAuth } from "@/components/auth";
import { ErrorNote, PageTitle, StatusBadge } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type Credential, type Project, type Run, type Verification } from "@/lib/api";
import { cn } from "@/lib/utils";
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
  const { demo } = useAuth();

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
      {demo ? (
        <Card>
          <CardHeader>
            <CardTitle>This is the public demo</CardTitle>
            <CardDescription>
              Visitors can watch scans and read reports, but not change anything.{" "}
              <Link href="/demo" className="underline">
                Start another demo scan
              </Link>{" "}
              or{" "}
              <Link href="/register" className="underline">
                sign up
              </Link>{" "}
              to scan your own site.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[2fr_1fr]">
          <NewScan project={project} />
          <div className="space-y-6">
            <SecurityAccess project={project} onChange={load} />
            <TestAccounts projectId={project.id} />
            <GitHubSettings project={project} onChange={setProject} />
          </div>
        </div>
      )}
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

const CUSTOM_MODEL = {
  value: "custom",
  label: "Other OpenRouter model…",
  explain: "Any OpenRouter model id that accepts images. It runs on your key, so paid models are billed to you.",
};

function NewScan({ project }: { project: Project }) {
  const projectId = project.id;
  const router = useRouter();
  const [mode, setMode] = useState<"qa" | "security">("qa");
  const [terms, setTerms] = useState(false);
  const { user } = useAuth();
  const [model, setModel] = useState(MODELS[0].value);
  const [customModel, setCustomModel] = useState("");
  const [maxSteps, setMaxSteps] = useState(100);
  const [maxCost, setMaxCost] = useState(0.5);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = MODELS.find((m) => m.value === model) ?? CUSTOM_MODEL;
  const needsKey = model !== "crawler" && !user?.openrouter_key_hint && !user?.server_key_available;

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const run = await api<Run>(`/projects/${projectId}/runs`, {
        method: "POST",
        json: {
          mode,
          accept_terms: terms,
          model: model === CUSTOM_MODEL.value ? customModel.trim() : model,
          max_steps: maxSteps,
          max_cost_usd: maxCost,
        },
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
            <label className="flex items-start gap-3 rounded-lg border p-3 transition-colors duration-200 ease-glide has-checked:border-primary has-checked:bg-info-soft/50">
              <input type="radio" name="mode" checked={mode === "qa"} onChange={() => setMode("qa")} className="mt-1" />
              <span>
                <span className="block text-sm font-medium">Bugs (QA mode)</span>
                <span className="text-sm text-muted-foreground">Broken pages, links, buttons, forms, phone layout, slow pages.</span>
              </span>
            </label>
            <label className={cn("flex items-start gap-3 rounded-lg border p-3 transition-colors duration-200 ease-glide has-checked:border-primary has-checked:bg-info-soft/50", !project.security_allowed && "opacity-60")}>
              <input
                type="radio"
                name="mode"
                disabled={!project.security_allowed}
                checked={mode === "security"}
                onChange={() => setMode("security")}
                className="mt-1"
              />
              <span>
                <span className="block text-sm font-medium">Bugs + security checks</span>
                <span className="text-sm text-muted-foreground">
                  {project.security_allowed
                    ? "Also checks security headers, cookies, exposed secret keys and files, outdated libraries, unencrypted forms and CORS. With two test accounts it also checks that one user cannot read another's data, and that wrong passwords are rate-limited. It never sends attacks or changes data."
                    : "Verify that you own this site first (see Security checks)."}
                </span>
              </span>
            </label>
            {mode === "security" && (
              <label className="flex items-start gap-2 rounded-lg bg-warning-soft p-3 text-sm text-warning-ink">
                <input type="checkbox" required checked={terms} onChange={(e) => setTerms(e.target.checked)} className="mt-0.5" />
                <span>I own this site or have written permission from its owner to test it.</span>
              </label>
            )}
            {mode === "security" && (
              <p className="text-xs text-muted-foreground">
                Access-control and login checks use the first two test accounts (user A, then user B). The login
                check sends 15 wrong passwords for user A, so use a test account, never a real one.
              </p>
            )}
          </fieldset>
          <div className="space-y-1.5">
            <Label htmlFor="model">Explorer</Label>
            <select
              id="model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="h-9 w-full rounded-lg border border-input bg-card px-3 text-sm"
            >
              {[...MODELS, CUSTOM_MODEL].map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            {model === CUSTOM_MODEL.value && (
              <Input
                required
                aria-label="OpenRouter model id"
                placeholder="e.g. anthropic/claude-sonnet-5.5 (must accept images)"
                value={customModel}
                onChange={(e) => setCustomModel(e.target.value)}
              />
            )}
            <p className="text-sm text-muted-foreground">{chosen.explain}</p>
            {model !== "crawler" && user?.openrouter_key_hint && (
              <p className="text-xs text-muted-foreground">
                Uses your OpenRouter key <span className="font-mono">{user.openrouter_key_hint}</span>.
              </p>
            )}
            {needsKey && (
              <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-warning-ink">
                AI scans need your OpenRouter key.{" "}
                <Link href="/settings" className="font-medium underline">
                  Add it in Settings
                </Link>{" "}
                (free), or choose Quick crawl.
              </p>
            )}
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
          <Button type="submit" size="lg" disabled={busy || needsKey}>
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
        <CardDescription>Optional. Logins GhostQA may use; security scans need two (user A and user B). Never use a real customer&apos;s account.</CardDescription>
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

function SecurityAccess({ project, onChange }: { project: Project; onChange: () => void }) {
  const [info, setInfo] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api<Verification>(`/projects/${project.id}/verification`).then(setInfo, (err) => setError(err.message));
  }, [project.id, project.base_url]);

  async function verify(method: "dns" | "file") {
    setBusy(method);
    setError(null);
    try {
      setInfo(await api<Verification>(`/projects/${project.id}/verify`, { method: "POST", json: { method } }));
      onChange();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ShieldCheck className="size-4" aria-hidden /> Security checks
        </CardTitle>
        <CardDescription>GhostQA only runs security checks on sites you have proven you own.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {!info ? (
          <p className="text-muted-foreground">Loading…</p>
        ) : info.local_target ? (
          <p className="flex items-start gap-2">
            <BadgeCheck className="mt-0.5 size-4 shrink-0 text-success-ink" aria-hidden />
            This is a local or private-network address (your own machine), so no verification is needed.
          </p>
        ) : info.verified ? (
          <p className="flex items-start gap-2">
            <BadgeCheck className="mt-0.5 size-4 shrink-0 text-success-ink" aria-hidden />
            Ownership verified{info.verified_at ? ` on ${new Date(info.verified_at).toLocaleDateString()}` : ""}.
          </p>
        ) : (
          <>
            <p>Prove you own this site in one of two ways, then press Verify:</p>
            <div className="space-y-1">
              <p className="font-medium">Option A: DNS record</p>
              <p className="text-muted-foreground">
                Add a <span className="font-mono">TXT</span> record on <span className="font-mono">{info.dns_name}</span> with value:
              </p>
              <code className="block break-all rounded bg-muted px-2 py-1 text-xs">{info.dns_value}</code>
              <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => verify("dns")}>
                {busy === "dns" ? "Checking…" : "Verify DNS record"}
              </Button>
            </div>
            <div className="space-y-1">
              <p className="font-medium">Option B: a file on your site</p>
              <p className="text-muted-foreground">Publish this file, containing only the text below:</p>
              <code className="block break-all rounded bg-muted px-2 py-1 text-xs">{info.file_url}</code>
              <code className="block break-all rounded bg-muted px-2 py-1 text-xs">{info.file_content}</code>
              <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => verify("file")}>
                {busy === "file" ? "Checking…" : "Verify file"}
              </Button>
            </div>
          </>
        )}
        <ErrorNote error={error} />
      </CardContent>
    </Card>
  );
}

function GitHubSettings({ project, onChange }: { project: Project; onChange: (p: Project) => void }) {
  const [repo, setRepo] = useState(project.github_repo ?? "");
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onChange(await api<Project>(`/projects/${project.id}/github`, { method: "PUT", json: { repo, token: token || null } }));
      setToken("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function disconnect() {
    onChange(await api<Project>(`/projects/${project.id}/github`, { method: "DELETE" }));
    setRepo("");
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <GitBranch className="size-4" aria-hidden /> GitHub issues
        </CardTitle>
        <CardDescription>
          Optional. Turn any finding into a GitHub issue with the steps, screenshot and fix.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {project.github_repo && (
          <div className="flex items-center gap-2 rounded-lg border px-3 py-2">
            <span className="font-mono">{project.github_repo}</span>
            <span className="text-muted-foreground">
              {project.github_connected
                ? `· creates issues directly${project.github_repo_private ? " (private repo)" : ""}`
                : "· opens a prefilled issue"}
            </span>
            <Button variant="ghost" size="sm" className="ml-auto" onClick={disconnect}>
              Remove
            </Button>
          </div>
        )}
        <form onSubmit={save} className="space-y-2">
          <Input required placeholder="owner/repository" value={repo} onChange={(e) => setRepo(e.target.value)} aria-label="Repository" />
          <Input
            type="password"
            placeholder="Token (optional, stored encrypted)"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            aria-label="GitHub token"
          />
          <p className="text-xs text-muted-foreground">
            Without a token, each finding opens GitHub&apos;s new-issue page already filled in, and you click Submit.
            With a fine-grained token (&quot;Issues: read and write&quot; on this repository only), GhostQA creates the
            issue for you. Security findings are never filed in a public repository.
          </p>
          <ErrorNote error={error} />
          <Button type="submit" variant="outline" className="w-full" disabled={busy}>
            {busy ? "Checking…" : project.github_repo ? "Update" : "Link repository"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
