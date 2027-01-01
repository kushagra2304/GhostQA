"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Globe, Plus } from "lucide-react";
import { RequireAuth } from "@/components/auth";
import { ErrorNote, PageTitle, StatusBadge } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { API_URL, api, type Project, type Run } from "@/lib/api";
import { timeAgo } from "@/lib/labels";

// http://bugshop:3000 only exists inside a self-hosted stack. A public server refuses it, so point to the demo there.
const SELF_HOSTED = ["localhost", "127.0.0.1"].includes(new URL(API_URL).hostname);

type ProjectWithRun = Project & { lastRun?: Run };

export default function ProjectsPage() {
  return (
    <RequireAuth>
      <Projects />
    </RequireAuth>
  );
}

function Projects() {
  const [projects, setProjects] = useState<ProjectWithRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  const load = useCallback(async () => {
    try {
      const list = await api<Project[]>("/projects");
      const withRuns = await Promise.all(
        list.map(async (p) => ({ ...p, lastRun: (await api<Run[]>(`/projects/${p.id}/runs`))[0] })),
      );
      setProjects(withRuns);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load
    load();
  }, [load]);

  return (
    <>
      <PageTitle title="Your projects" subtitle="Each project is one web app (or one environment, like staging) to test.">
        <Button onClick={() => setAdding(true)}>
          <Plus /> New project
        </Button>
      </PageTitle>
      <ErrorNote error={error} />
      {(adding || projects?.length === 0) && (
        <NewProject
          onCreated={(p) => {
            setAdding(false);
            setProjects((ps) => [p, ...(ps ?? [])]);
          }}
          onCancel={projects?.length ? () => setAdding(false) : undefined}
        />
      )}
      {projects === null && !error && <p className="text-sm text-muted-foreground">Loading projects…</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {projects?.map((p) => (
          <Link key={p.id} href={`/projects/${p.id}`} className="group">
            <Card className="h-full transition-[box-shadow,translate] duration-300 ease-glide group-hover:-translate-y-0.5 group-hover:shadow-lg group-hover:ring-primary/40 motion-reduce:translate-none">
              <CardHeader>
                <CardTitle>{p.name}</CardTitle>
                <CardDescription className="flex items-center gap-1.5 truncate">
                  <Globe className="size-3.5 shrink-0" aria-hidden />
                  {p.base_url}
                </CardDescription>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">
                {p.lastRun ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={p.lastRun.status} />
                    <span>
                      {p.lastRun.findings_count} finding{p.lastRun.findings_count === 1 ? "" : "s"} ·{" "}
                      {timeAgo(p.lastRun.created_at)}
                    </span>
                  </div>
                ) : (
                  "Not scanned yet"
                )}
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}

function NewProject({ onCreated, onCancel }: { onCreated: (p: Project) => void; onCancel?: () => void }) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(await api<Project>("/projects", { method: "POST", json: { name, base_url: url } }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>Add a web app to test</CardTitle>
        <CardDescription>
          Only add apps you own or have permission to test.{" "}
          {SELF_HOSTED ? (
            <>
              To try GhostQA, use the demo shop:{" "}
              <button type="button" className="font-mono underline" onClick={() => (setName("BugShop demo"), setUrl("http://bugshop:3000"))}>
                http://bugshop:3000
              </button>
            </>
          ) : (
            <>
              Only looking around?{" "}
              <Link href="/demo" className="underline">
                Run the demo scan
              </Link>
              .
            </>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-[1fr_2fr_auto] sm:items-end">
          <div className="space-y-1.5">
            <Label htmlFor="project-name">Name</Label>
            <Input id="project-name" required placeholder="My shop (staging)" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="project-url">Address (URL)</Label>
            <Input id="project-url" required placeholder="https://staging.example.com" value={url} onChange={(e) => setUrl(e.target.value)} />
          </div>
          <div className="flex gap-2">
            <Button type="submit" disabled={busy}>
              {busy ? "Adding…" : "Add project"}
            </Button>
            {onCancel && (
              <Button type="button" variant="ghost" onClick={onCancel}>
                Cancel
              </Button>
            )}
          </div>
        </form>
        <div className="mt-3">
          <ErrorNote error={error} />
        </div>
      </CardContent>
    </Card>
  );
}
