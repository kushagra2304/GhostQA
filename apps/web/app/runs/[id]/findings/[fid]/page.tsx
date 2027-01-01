"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ExternalLink, GitBranch, Lightbulb } from "lucide-react";
import { RequireAuth, useAuth } from "@/components/auth";
import { ErrorNote, PageTitle, SeverityBadge } from "@/components/shell";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ApiError, apiUrl, type Finding, type FindingStatus, type GitHubIssue, type Run, type RunFiles } from "@/lib/api";
import { DETECTOR_LABELS, detectorLabel, SECURITY_SEVERITY, SEVERITY, STACK_LABELS } from "@/lib/labels";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function FindingPage() {
  return (
    <RequireAuth>
      <FindingView />
    </RequireAuth>
  );
}

const DETAIL_LABELS: Record<string, string> = {
  request: "Request",
  status: "HTTP status",
  href: "Link target",
  src: "Image file",
  element: "Element",
  selector: "Element (CSS)",
  message: "Details",
  duration_ms: "Duration (ms)",
  occurrences: "Times seen",
  judged_by: "Confirmed by",
  url: "Page URL",
};

function FindingView() {
  const { id, fid } = useParams<{ id: string; fid: string }>();
  const [finding, setFinding] = useState<Finding | null>(null);
  const [files, setFiles] = useState<RunFiles | null>(null);
  const [error, setError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const { demo } = useAuth();
  const [filing, setFiling] = useState(false);

  useEffect(() => {
    api<Finding[]>(`/runs/${id}/findings`)
      .then((all) => {
        const f = all.find((x) => x.id === fid);
        if (f) setFinding(f);
        else setError("This problem was not found.");
      })
      .catch((err) => setError(err.message));
    api<RunFiles>(`/runs/${id}/files`).then(setFiles, () => {});
  }, [id, fid]);

  async function setStatus(status: FindingStatus) {
    setFinding(await api<Finding>(`/findings/${fid}`, { method: "PATCH", json: { status } }));
  }

  if (error) return <ErrorNote error={error} />;
  if (!finding) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const offset = Number(finding.details.video_offset_s ?? 0);
  const why = typeof finding.details.why === "string" ? finding.details.why : "";
  const fixes = (finding.details.fixes ?? {}) as Record<string, string>;
  const stacks = Object.keys(fixes);
  const start = Math.max(0, offset - 4);
  const details = Object.entries(finding.details).filter(
    ([k, v]) =>
      v !== null &&
      v !== undefined &&
      v !== "" &&
      k in DETAIL_LABELS &&
      !(k === "occurrences" && v === 1) &&
      !(k === "message" && finding.category === "security"),
  );

  return (
    <>
      <Link href={`/runs/${id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground print:hidden">
        <ArrowLeft className="size-4" aria-hidden /> Back to the report
      </Link>
      <PageTitle
        title={finding.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={finding.severity} />
            <span>{detectorLabel(finding.type)}</span>
            <span>·</span>
            <span className="font-mono">{finding.page}</span>
            <span>· {finding.ref}</span>
            {finding.status !== "open" && <span>· {finding.status}</span>}
          </span>
        }
      >
        {finding.github_issue_url && (
          <a href={finding.github_issue_url} target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline" })}>
            <ExternalLink /> GitHub issue
          </a>
        )}
        {!demo && !finding.github_issue_url && finding.status !== "dismissed" && (
          <Button variant="outline" onClick={() => setFiling((v) => !v)}>
            <GitBranch /> File GitHub issue
          </Button>
        )}
        {!demo &&
          (finding.status === "dismissed" ? (
            <Button variant="outline" onClick={() => setStatus("open")}>
              Reopen
            </Button>
          ) : (
            <Button variant="outline" onClick={() => setStatus("dismissed")}>
              Dismiss
            </Button>
          ))}
      </PageTitle>
      {filing && !finding.github_issue_url && (
        <FileIssue runId={id} finding={finding} onFiled={(f) => { setFinding(f); setFiling(false); }} />
      )}

      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>What happened</CardTitle>
              <CardDescription>
                {SEVERITY[finding.severity].label}:{" "}
                {finding.category === "security" ? SECURITY_SEVERITY[finding.severity] : SEVERITY[finding.severity].explain}{" "}
                {DETECTOR_LABELS[finding.type]?.explain}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <p>{finding.description}</p>
              {finding.category === "security" && typeof finding.details.message === "string" && (
                <div>
                  <div className="mb-1 text-sm text-muted-foreground">Evidence</div>
                  <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 font-mono text-xs leading-5">
                    {finding.details.message}
                  </pre>
                </div>
              )}
              {finding.evidence_urls[0] && (
                <figure>
                  {/* eslint-disable-next-line @next/next/no-img-element -- signed URL from the API */}
                  <img src={apiUrl(finding.evidence_urls[0])} alt={`Screenshot when GhostQA found: ${finding.title}`} className="w-full rounded-lg border" />
                  <figcaption className="mt-1 text-xs text-muted-foreground">Screenshot taken at the moment it happened.</figcaption>
                </figure>
              )}
            </CardContent>
          </Card>
          {files?.video && finding.category !== "security" && (  // security checks run on the whole scan, not one moment
            <Card className="print:hidden">
              <CardHeader>
                <CardTitle>Video clip</CardTitle>
                <CardDescription>The recording starts a few seconds before the problem.</CardDescription>
              </CardHeader>
              <CardContent>
                <video
                  ref={video}
                  src={`${apiUrl(files.video)}#t=${start}`}
                  controls
                  preload="metadata"
                  className="w-full rounded-lg border bg-black"
                  onLoadedMetadata={() => {
                    if (video.current) video.current.currentTime = start;
                  }}
                />
              </CardContent>
            </Card>
          )}
        </div>
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Steps to reproduce</CardTitle>
              <CardDescription>Follow these in a browser to see it yourself.</CardDescription>
            </CardHeader>
            <CardContent>
              <ol className="list-decimal space-y-1.5 pl-5 text-sm">
                {finding.repro_steps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
            </CardContent>
          </Card>
          {why && (
            <Card className="bg-warning-soft text-warning-ink ring-0">
              <CardHeader>
                <CardTitle>Why it matters</CardTitle>
              </CardHeader>
              <CardContent className="text-sm">{why}</CardContent>
            </Card>
          )}
          <Card className="bg-success-soft text-success-ink ring-0 [&_[data-slot=card-description]]:text-success-ink/80">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Lightbulb className="size-4" aria-hidden /> How to fix it
              </CardTitle>
              {stacks.length > 0 && <CardDescription>Pick the stack your site runs on.</CardDescription>}
            </CardHeader>
            <CardContent className="text-sm">
              {stacks.length > 0 ? (
                <Tabs defaultValue={stacks[0]}>
                  <TabsList>
                    {stacks.map((st) => (
                      <TabsTrigger key={st} value={st}>
                        {STACK_LABELS[st] ?? st}
                      </TabsTrigger>
                    ))}
                  </TabsList>
                  {stacks.map((st) => (
                    <TabsContent key={st} value={st}>
                      <pre className="overflow-x-auto whitespace-pre-wrap rounded-md bg-background p-3 font-mono text-xs leading-5">
                        {fixes[st]}
                      </pre>
                    </TabsContent>
                  ))}
                </Tabs>
              ) : (
                finding.fix_suggestion
              )}
            </CardContent>
          </Card>
          {details.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Technical details</CardTitle>
                <CardDescription>For the developer who fixes it.</CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                  {details.map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-muted-foreground">{DETAIL_LABELS[k]}</dt>
                      <dd className="break-all font-mono text-xs leading-5">{String(v)}</dd>
                    </div>
                  ))}
                </dl>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function FileIssue({ runId, finding, onFiled }: { runId: string; finding: Finding; onFiled: (f: Finding) => void }) {
  const [plan, setPlan] = useState<GitHubIssue | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [noRepo, setNoRepo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState(false);

  useEffect(() => {
    api<GitHubIssue>(`/findings/${finding.id}/github-issue`).then(setPlan, (err) => {
      if (err instanceof ApiError && err.status === 409) setNoRepo(true);
      else setError(err.message);
    });
    api<Run>(`/runs/${runId}`).then((r) => setProjectId(r.project_id), () => {});
  }, [finding.id, runId]);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      onFiled(await api<Finding>(`/findings/${finding.id}/github-issue`, { method: "POST" }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  async function markFiled() {
    onFiled(await api<Finding>(`/findings/${finding.id}`, { method: "PATCH", json: { status: "filed" } }));
  }

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <GitBranch className="size-4" aria-hidden /> File a GitHub issue
        </CardTitle>
        <CardDescription>
          {plan
            ? `In ${plan.repo}. The issue has the description, steps to reproduce, the screenshot, the fix and a link back here.`
            : noRepo
              ? "Link a repository to this project first."
              : "Preparing the issue…"}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {noRepo && projectId && (
          <Link href={`/projects/${projectId}`} className={buttonVariants({ variant: "outline" })}>
            Open project settings
          </Link>
        )}
        {plan?.warning && <p className="rounded-md bg-warning-soft p-3 text-warning-ink">{plan.warning}</p>}
        {plan && (
          <>
            <div className="font-medium">{plan.title}</div>
            <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 font-mono text-xs leading-5">{plan.body}</pre>
            <div className="flex flex-wrap gap-2">
              {plan.can_create && (
                <Button onClick={create} disabled={busy}>
                  {busy ? "Creating…" : "Create issue"}
                </Button>
              )}
              <a
                href={plan.prefill_url}
                target="_blank"
                rel="noreferrer"
                onClick={() => setOpened(true)}
                className={buttonVariants({ variant: plan.can_create ? "outline" : "default" })}
              >
                <ExternalLink /> Open prefilled issue on GitHub
              </a>
              {opened && (
                <Button variant="outline" onClick={markFiled}>
                  I submitted it: mark as filed
                </Button>
              )}
            </div>
          </>
        )}
        <ErrorNote error={error} />
      </CardContent>
    </Card>
  );
}
