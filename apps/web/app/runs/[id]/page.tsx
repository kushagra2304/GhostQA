"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowLeft, Download, FileText, Info, RotateCcw, Square, Video } from "lucide-react";
import { RequireAuth, useAuth } from "@/components/auth";
import { ErrorNote, PageTitle, SeverityBadge, Stat, StatusBadge } from "@/components/shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  api,
  apiUrl,
  download,
  type Finding,
  type FindingStatus,
  type Project,
  type Run,
  type RunFiles,
  type Severity,
  type Step,
} from "@/lib/api";
import { DETECTOR_LABELS, detectorLabel, duration, money, MODELS, SEVERITY } from "@/lib/labels";
import { describeAction, useLive, type LiveStep } from "@/lib/use-live";
import { cn } from "@/lib/utils";

const ACTIVE = ["queued", "running"];

export default function RunPage() {
  return (
    <RequireAuth>
      <RunView />
    </RequireAuth>
  );
}

function RunView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [run, setRun] = useState<Run | null>(null);
  const { demo } = useAuth();
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const active = run ? ACTIVE.includes(run.status) : false;
  const live = useLive(id, active);

  const load = useCallback(async () => {
    try {
      const r = await api<Run>(`/runs/${id}`);
      setRun(r);
      setProject((p) => p ?? null);
      api<Project>(`/projects/${r.project_id}`).then(setProject, () => {});
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load
    load();
  }, [load]);

  // The live socket says the run moved on: refresh the run (and switch to the report when it ends).
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- sync with live status
    if (live.status && run && live.status !== run.status) load();
  }, [live.status, run, load]);

  // While running, refresh the counters now and then (cost, steps) in case events were missed.
  useEffect(() => {
    if (!active) return;
    const t = setInterval(load, 10_000);
    return () => clearInterval(t);
  }, [active, load]);

  async function stop() {
    setRun(await api<Run>(`/runs/${id}/stop`, { method: "POST" }));
  }

  async function retry() {
    const next = await api<Run>(`/runs/${id}/retry`, { method: "POST" });
    router.push(`/runs/${next.id}`);
  }

  if (error) return <ErrorNote error={error} />;
  if (!run) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const explorer = MODELS.find((m) => m.value === run.model)?.label ?? run.model;

  return (
    <>
      {project && (
        <Link href={`/projects/${project.id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground print:hidden">
          <ArrowLeft className="size-4" aria-hidden /> {project.name}
        </Link>
      )}
      <PageTitle
        title={active ? "Scan in progress" : "Scan report"}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={run.status} />
            <span className="font-mono">{project?.base_url}</span>
            <span>· {explorer}</span>
          </span>
        }
      >
        {active && !demo && (
          <Button variant="destructive" onClick={stop} disabled={run.stop_requested}>
            <Square /> {run.stop_requested ? "Stopping after this step…" : "Stop scan"}
          </Button>
        )}
        {!active && !demo && (run.status === "failed" || run.status === "stopped") && (
          <Button variant="outline" onClick={retry}>
            <RotateCcw /> Run again
          </Button>
        )}
      </PageTitle>
      {active ? <LiveView run={run} live={live} /> : <Report run={run} project={project} />}
    </>
  );
}

// --- live view -----------------------------------------------------------------------------

function LiveView({ run, live }: { run: Run; live: ReturnType<typeof useLive> }) {
  const latest = live.steps.at(-1);
  const shot = [...live.steps].reverse().find((s) => s.screenshot_url)?.screenshot_url;
  const progress = Math.min(100, Math.round(((latest?.index ?? 0) / run.max_steps) * 100));

  return (
    <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
      <Card className="gap-0 overflow-hidden pt-0">
        <div className="flex items-center gap-2 border-b bg-muted/50 px-3 py-2 text-xs">
          <span className="flex gap-1" aria-hidden>
            <span className="size-2.5 rounded-full bg-bug/80" />
            <span className="size-2.5 rounded-full bg-border" />
            <span className="size-2.5 rounded-full bg-border" />
          </span>
          <span className="truncate rounded bg-background px-2 py-0.5 font-mono text-muted-foreground">
            {latest?.url ?? "Opening the browser…"}
          </span>
        </div>
        <div className="aspect-[16/10] bg-muted">
          {shot ? (
            // eslint-disable-next-line @next/next/no-img-element -- signed URL from the API, changes every step
            <img src={apiUrl(shot)} alt="What the GhostQA browser sees right now" className="size-full object-contain object-top" />
          ) : (
            <div className="flex size-full items-center justify-center text-sm text-muted-foreground">
              {run.status === "queued" ? "Waiting for a free scanner…" : "Starting the browser…"}
            </div>
          )}
        </div>
        <CardContent className="space-y-2 pt-4">
          <div className="flex justify-between text-sm">
            <span>
              Step {latest?.index ?? 0} of up to {run.max_steps}
            </span>
            <span className="text-muted-foreground">
              {money(latest?.cost_usd ?? run.llm_cost_usd)} spent · {duration(run.started_at, null)}
            </span>
          </div>
          <Progress value={progress} />
          {!live.connected && run.status === "running" && (
            <p className="text-xs text-muted-foreground">Reconnecting to the live feed…</p>
          )}
        </CardContent>
      </Card>

      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Problems found so far ({live.findings.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {live.findings.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nothing yet. They appear here the moment they happen.</p>
            ) : (
              <ul className="space-y-2">
                {[...live.findings].reverse().map((f) => (
                  <li key={`${f.step}-${f.title}`} className="flex gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning-ink animate-in fade-in slide-in-from-top-2 duration-500 ease-glide">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
                    <span>
                      {f.title} <span className="opacity-70">(step {f.step})</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>What GhostQA is doing</CardTitle>
            <CardDescription>Each action, and why the agent chose it.</CardDescription>
          </CardHeader>
          <CardContent>
            <ActivityLog steps={[...live.steps].reverse()} />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function ActivityLog({ steps }: { steps: Array<Pick<LiveStep, "index" | "action" | "element" | "outcome">> }) {
  if (steps.length === 0) return <p className="text-sm text-muted-foreground">No actions yet.</p>;
  return (
    <ol className="max-h-[28rem] space-y-3 overflow-y-auto pr-1">
      {steps.map((s) => (
        <li key={s.index} className="text-sm">
          <div className="flex gap-2">
            <span className="w-8 shrink-0 text-right tabular-nums text-muted-foreground">{s.index}.</span>
            <div className="min-w-0">
              <div className="font-medium">{describeAction(s)}</div>
              {s.action.reason && <div className="text-muted-foreground">{s.action.reason}</div>}
              <div className={cn("text-xs", s.outcome.startsWith("failed") ? "text-bug-ink" : "text-muted-foreground")}>→ {s.outcome}</div>
            </div>
          </div>
        </li>
      ))}
    </ol>
  );
}

// --- report --------------------------------------------------------------------------------

function Report({ run, project }: { run: Run; project: Project | null }) {
  const { demo } = useAuth();
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const [files, setFiles] = useState<RunFiles | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const [type, setType] = useState<string>("all");
  const [showDismissed, setShowDismissed] = useState(false);

  useEffect(() => {
    api<Finding[]>(`/runs/${run.id}/findings`).then(setFindings);
    api<RunFiles>(`/runs/${run.id}/files`).then(setFiles);
    api<Step[]>(`/runs/${run.id}/steps`).then(setSteps);
  }, [run.id]);

  async function setStatus(f: Finding, status: FindingStatus) {
    const updated = await api<Finding>(`/findings/${f.id}`, { method: "PATCH", json: { status } });
    setFindings((fs) => fs?.map((x) => (x.id === f.id ? updated : x)) ?? null);
  }

  const open = useMemo(() => (findings ?? []).filter((f) => f.status !== "dismissed"), [findings]);
  const counts = useMemo(() => {
    const c: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0 };
    open.forEach((f) => (c[f.severity] += 1));
    return c;
  }, [open]);
  const types = useMemo(() => [...new Set((findings ?? []).map((f) => f.type))], [findings]);
  const shown = (findings ?? [])
    .filter((f) => showDismissed || f.status !== "dismissed")
    .filter((f) => severity === "all" || f.severity === severity)
    .filter((f) => type === "all" || f.type === type)
    .sort((a, b) => SEVERITY[a.severity].order - SEVERITY[b.severity].order || a.ref.localeCompare(b.ref));
  const fileBase = `ghostqa-report-${(project?.name ?? "scan").toLowerCase().replace(/\s+/g, "-")}`;

  return (
    <div className="space-y-6">
      {run.status === "failed" && (
        <Alert variant="destructive">
          <AlertTriangle />
          <AlertTitle>The scan did not finish</AlertTitle>
          <AlertDescription>{run.error ?? "Unknown error."} Results below cover what it reached.</AlertDescription>
        </Alert>
      )}
      {run.notes && run.notes.length > 0 && (
        <Alert>
          <Info />
          <AlertTitle>Some checks were skipped</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-0.5 pl-4">
              {run.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
      {run.files_deleted_at && (
        <Alert className="print:hidden">
          <Info />
          <AlertTitle>The recording and screenshots were deleted</AlertTitle>
          <AlertDescription>GhostQA keeps them for a limited time. The problems and actions below are still complete.</AlertDescription>
        </Alert>
      )}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border *:last:col-span-2 md:grid-cols-5 md:*:last:col-span-1">
        <Stat label="Problems found" value={open.length} hint={summarize(counts)} />
        <Stat label="Pages covered" value={run.pages_visited} />
        <Stat label="Actions taken" value={run.steps_taken} hint={`limit ${run.max_steps}`} />
        <Stat label="Time" value={duration(run.started_at, run.finished_at)} />
        <Stat label="AI cost" value={money(run.llm_cost_usd)} />
      </div>

      <div className="flex flex-wrap gap-2 print:hidden">
        <Button variant="outline" onClick={() => download(`/runs/${run.id}/report.md`, `${fileBase}.md`)}>
          <FileText /> Download report (Markdown)
        </Button>
        <Button variant="outline" onClick={() => window.print()}>
          <Download /> Save as PDF
        </Button>
        {files?.video && (
          <a href="#recording" className={buttonVariants({ variant: "outline" })}>
            <Video /> Watch the recording
          </a>
        )}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Problems</CardTitle>
          <CardDescription>Most serious first. Open one to see the screenshot, the steps to reproduce it, and how to fix it.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-sm print:hidden">
            <FilterChip active={severity === "all"} onClick={() => setSeverity("all")}>
              All
            </FilterChip>
            {(Object.keys(SEVERITY) as Severity[]).map((s) => (
              <FilterChip key={s} active={severity === s} onClick={() => setSeverity(s)}>
                {SEVERITY[s].label} ({counts[s]})
              </FilterChip>
            ))}
            <select
              aria-label="Problem type"
              value={type}
              onChange={(e) => setType(e.target.value)}
              className="h-8 rounded-lg border border-input bg-card px-2"
            >
              <option value="all">All types</option>
              {types.map((t) => (
                <option key={t} value={t}>
                  {detectorLabel(t)}
                </option>
              ))}
            </select>
            <label className="ml-auto flex items-center gap-2 text-muted-foreground">
              <input type="checkbox" checked={showDismissed} onChange={(e) => setShowDismissed(e.target.checked)} />
              Show dismissed
            </label>
          </div>
          {findings === null ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : shown.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              {findings.length === 0 ? "No problems found in the parts of the app GhostQA reached." : "No problems match these filters."}
            </p>
          ) : (
            <ul className="divide-y rounded-lg border">
              {shown.map((f) => (
                <li key={f.id} className={cn("flex flex-wrap items-start gap-3 p-3", f.status === "dismissed" && "opacity-50")}>
                  <SeverityBadge severity={f.severity} />
                  {f.category === "security" && (
                    <Badge variant="outline" className="border-primary/40 text-primary">
                      Security
                    </Badge>
                  )}
                  <div className="order-last min-w-0 basis-full sm:order-none sm:flex-1 sm:basis-0">
                    <Link href={`/runs/${run.id}/findings/${f.id}`} className="font-medium hover:underline">
                      {f.title}
                    </Link>
                    <div className="text-sm text-muted-foreground">
                      {detectorLabel(f.type)} · {DETECTOR_LABELS[f.type]?.explain}
                    </div>
                  </div>
                  <div className={cn("ml-auto flex gap-1 print:hidden", demo && "hidden")}>
                    {f.status === "dismissed" ? (
                      <Button size="sm" variant="ghost" onClick={() => setStatus(f, "open")}>
                        Reopen
                      </Button>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => setStatus(f, "dismissed")} title="Not a real problem, or will not fix">
                        Dismiss
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {files?.video && (
        <Card id="recording" className="print:hidden">
          <CardHeader>
            <CardTitle>Recording of the whole scan</CardTitle>
            <CardDescription>Everything the GhostQA browser saw, start to finish.</CardDescription>
          </CardHeader>
          <CardContent>
            <video src={apiUrl(files.video)} controls preload="metadata" className="w-full rounded-lg border bg-black" />
          </CardContent>
        </Card>
      )}

      <Card className="print:hidden">
        <CardHeader>
          <CardTitle>Everything GhostQA did ({steps.length} actions)</CardTitle>
        </CardHeader>
        <CardContent>
          <ActivityLog
            steps={steps.map((s) => ({
              index: s.index,
              action: { action: s.action, reason: s.llm_reasoning ?? undefined, text: s.target, url: s.target },
              element: s.target,
              outcome: s.outcome ?? "",
            }))}
          />
        </CardContent>
      </Card>
    </div>
  );
}

function summarize(c: Record<Severity, number>): string {
  const parts = (Object.keys(c) as Severity[]).filter((s) => c[s]).map((s) => `${c[s]} ${s}`);
  return parts.join(", ") || "none";
}

function FilterChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn("rounded-full border px-3 py-1 transition-colors duration-200 ease-glide", active ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:border-primary/50")}
    >
      {children}
    </button>
  );
}
