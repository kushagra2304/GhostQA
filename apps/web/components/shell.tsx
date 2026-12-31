"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Ghost } from "lucide-react";
import { useAuth } from "./auth";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { SEVERITY, STATUS } from "@/lib/labels";
import type { RunStatus, Severity } from "@/lib/api";
import { cn } from "@/lib/utils";

export function AppHeader() {
  const { user, ready, demo, signOut } = useAuth();
  const router = useRouter();
  return (
    <header className="border-b bg-background print:hidden">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <Ghost className="size-5" aria-hidden />
          GhostQA
        </Link>
        {user && (
          <>
            <Link href="/projects" className="text-sm text-muted-foreground hover:text-foreground">
              Projects
            </Link>
            {demo ? (
              <>
                <Link href="/demo" className="text-sm text-muted-foreground hover:text-foreground">
                  Demo
                </Link>
                <Badge variant="secondary" className="ml-auto">
                  Public demo · read-only
                </Badge>
                <Button
                  size="sm"
                  onClick={() => {
                    signOut();
                    router.push("/register");
                  }}
                >
                  Sign up to scan your site
                </Button>
              </>
            ) : (
              <>
                <Link href="/settings" className="text-sm text-muted-foreground hover:text-foreground">
                  Settings
                </Link>
                <span className="ml-auto text-sm text-muted-foreground">{user.name}</span>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    signOut();
                    router.push("/login");
                  }}
                >
                  Log out
                </Button>
              </>
            )}
          </>
        )}
        {ready && !user && (
          <nav aria-label="Account" className="ml-auto flex items-center gap-4 text-sm">
            <Link href="/demo" className="text-muted-foreground hover:text-foreground">
              Demo
            </Link>
            <Link href="/login" className="text-muted-foreground hover:text-foreground">
              Sign in
            </Link>
          </nav>
        )}
      </div>
    </header>
  );
}

export function PageTitle({ title, subtitle, children }: { title: string; subtitle?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <div className="mt-1 text-sm text-muted-foreground">{subtitle}</div>}
      </div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </div>
  );
}

export function StatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status];
  return (
    <Badge className={cn("gap-1.5", s.className)}>
      {status === "running" && <span className="size-1.5 animate-pulse rounded-full bg-current" aria-hidden />}
      {s.label}
    </Badge>
  );
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEVERITY[severity];
  return (
    <Badge className={s.className} title={s.explain}>
      {s.label}
    </Badge>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {error}
    </p>
  );
}

export function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border bg-card p-4">
      <div className="text-xs uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}
