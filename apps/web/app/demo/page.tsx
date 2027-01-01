"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Bug, Play, ShieldAlert } from "lucide-react";
import { useAuth } from "@/components/auth";
import { ErrorNote, PageTitle } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type DemoInfo } from "@/lib/api";

type Mode = "qa" | "security";

const MODES: { mode: Mode; icon: typeof Bug; title: string; text: string; watch: string[] }[] = [
  {
    mode: "qa",
    icon: Bug,
    title: "Find bugs",
    text: "GhostQA opens the shop in a real browser, visits every page it can reach and checks each one as it goes.",
    watch: [
      "the live screen and every action it takes",
      "problems appearing as they are found: broken links, JavaScript errors, failing requests, pages too wide for phones",
      "the report: screenshot, video clip, steps to reproduce and a fix for each problem",
    ],
  },
  {
    mode: "security",
    icon: ShieldAlert,
    title: "Find security holes",
    text: "Security mode, with two test users. It is allowed here because the demo shop belongs to GhostQA; on your own site you first prove you own it.",
    watch: [
      "broken access control: it logs in as alice, then asks for alice's order as bob, and bob gets it",
      "an exposed .env file, no login rate limit, unsafe CORS, a leaked API key, missing security headers",
      "fixes for Next.js, Express, Django/FastAPI and Nginx",
    ],
  },
];

export default function DemoPage() {
  const { user, demo, signIn } = useAuth();
  const router = useRouter();
  const [info, setInfo] = useState<DemoInfo | null>(null);
  const [busy, setBusy] = useState<Mode | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<DemoInfo>("/demo").then(setInfo, (err) => setError(err.message));
  }, []);

  async function start(mode: Mode) {
    setBusy(mode);
    setError(null);
    try {
      const out = await api<{ run_id: string; token: string }>("/demo/scan", { method: "POST", json: { mode } });
      await signIn(out.token);
      router.push(`/runs/${out.run_id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  }

  if (info && !info.enabled) {
    return (
      <Card className="mx-auto mt-8 max-w-lg">
        <CardHeader>
          <CardTitle>No public demo on this server</CardTitle>
          <CardDescription>
            <Link href="/register" className="underline">
              Create an account
            </Link>{" "}
            and add a project to scan your own site.
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <>
      <PageTitle
        title="Watch GhostQA test a web shop"
        subtitle={
          <>
            The demo target is BugShop, a small store with 20 planted bugs and 11 planted security holes. No sign-up
            needed. If someone else just started a scan, you watch the same one.
          </>
        }
      />
      {user && !demo && (
        <p className="mb-4 rounded-md bg-warning-soft p-3 text-sm text-warning-ink">
          You are signed in as {user.name}. Starting the demo signs you out; sign in again afterwards.
        </p>
      )}
      <ErrorNote error={error} />
      <div className="grid gap-6 md:grid-cols-2">
        {MODES.map(({ mode, icon: Icon, title, text, watch }) => (
          <Card key={mode} className="flex flex-col">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Icon className="size-5" aria-hidden /> {title}
              </CardTitle>
              <CardDescription>{text}</CardDescription>
            </CardHeader>
            <CardContent className="flex-1 text-sm">
              <div className="mb-1 font-medium">What to watch for</div>
              <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
                {watch.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </CardContent>
            <CardFooter>
              <Button className="w-full" size="lg" disabled={busy !== null || !info} onClick={() => start(mode)}>
                <Play /> {busy === mode ? "Starting…" : `Run demo scan${mode === "security" ? " (security)" : ""}`}
              </Button>
            </CardFooter>
          </Card>
        ))}
      </div>
      <p className="mt-6 text-sm text-muted-foreground">
        The demo uses the free no-AI explorer
        {info?.max_steps ? ` with up to ${info.max_steps} steps` : ""}, so it is fast and costs nothing. Your own
        scans can use the AI explorer, which also logs in, fills in forms and tries real user flows:{" "}
        <Link href="/replay" className="font-medium text-foreground underline">
          watch a recorded AI run
        </Link>
        .{" "}
        <Link href="/register" className="font-medium text-foreground underline">
          Scan your own site
        </Link>
      </p>
    </>
  );
}
