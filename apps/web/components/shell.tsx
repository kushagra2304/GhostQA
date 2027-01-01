"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Ghost } from "lucide-react";
import { useAuth } from "./auth";
import { ThemeToggle } from "./theme-toggle";
import { Button, buttonVariants } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { SEVERITY, STATUS } from "@/lib/labels";
import type { RunStatus, Severity } from "@/lib/api";
import { cn } from "@/lib/utils";

function NavLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  const here = usePathname();
  const active = here === href || here.startsWith(`${href}/`);
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap text-muted-foreground transition-colors duration-200 ease-glide hover:text-foreground",
        active && "bg-secondary font-medium text-foreground",
        className,
      )}
    >
      {children}
    </Link>
  );
}

export function AppHeader() {
  const { user, ready, demo, signOut } = useAuth();
  const router = useRouter();
  return (
    <header className="sticky top-0 z-40 border-b bg-background/85 backdrop-blur-md print:hidden">
      <div className="mx-auto flex h-(--header) max-w-6xl items-center gap-1 px-4 sm:px-6">
        <Link href="/" className="group mr-1 flex items-center gap-2 font-heading sm:mr-3 text-lg font-bold tracking-tight">
          <Ghost
            className="size-6 text-primary transition-transform duration-300 ease-glide group-hover:-translate-y-0.5 group-hover:-rotate-6 motion-reduce:transform-none"
            aria-hidden
          />
          <span className={cn(user && "sr-only sm:not-sr-only")}>GhostQA</span>
        </Link>
        {user && (
          <nav aria-label="Main" className="flex items-center gap-0.5">
            <NavLink href="/projects">Projects</NavLink>
            {demo ? <NavLink href="/demo">Demo</NavLink> : <NavLink href="/settings">Settings</NavLink>}
          </nav>
        )}
        {ready && !user && (
          <nav aria-label="Main" className="hidden items-center gap-0.5 sm:flex">
            <NavLink href="/demo">Live demo</NavLink>
            <NavLink href="/replay">AI replay</NavLink>
          </nav>
        )}

        <div className="ml-auto flex items-center gap-1.5">
          {user && demo && (
            <Badge variant="secondary" className="hidden md:inline-flex">
              Public demo, read-only
            </Badge>
          )}
          {user && !demo && <span className="mr-1 hidden text-sm text-muted-foreground sm:inline">{user.name}</span>}
          <ThemeToggle />
          {user && (
            <Button
              variant={demo ? "default" : "ghost"}
              onClick={() => {
                signOut();
                router.push(demo ? "/register" : "/login");
              }}
            >
              {demo ? "Sign up" : "Log out"}
            </Button>
          )}
          {ready && !user && (
            <>
              <Link href="/login" className={buttonVariants({ variant: "ghost" })}>
                Sign in
              </Link>
              <Link href="/register" className={cn(buttonVariants(), "hidden sm:inline-flex")}>
                Create account
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

export function PageTitle({ title, subtitle, children }: { title: string; subtitle?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-heading text-3xl font-semibold tracking-tight text-balance">{title}</h1>
        {subtitle && <div className="mt-2 max-w-3xl text-muted-foreground">{subtitle}</div>}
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
    <p role="alert" className="rounded-md bg-bug-soft px-3 py-2 text-sm text-bug-ink">
      {error}
    </p>
  );
}

export function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="bg-card p-5">
      <div className="text-sm text-muted-foreground">{label}</div>
      <div className="mt-1 font-heading text-2xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="mt-0.5 text-sm text-muted-foreground">{hint}</div>}
    </div>
  );
}
