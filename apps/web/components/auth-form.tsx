"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "./auth";
import { ErrorNote } from "./shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type DemoInfo } from "@/lib/api";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { user, demo, signIn } = useAuth();
  const [demoOn, setDemoOn] = useState(false);
  const router = useRouter();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const register = mode === "register";

  useEffect(() => {
    if (user && !demo) router.replace("/projects");
  }, [user, demo, router]);

  useEffect(() => {
    api<DemoInfo>("/demo").then((d) => setDemoOn(d.enabled), () => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = register ? form : { email: form.email, password: form.password };
      const { access_token } = await api<{ access_token: string }>(`/auth/${mode}`, { method: "POST", json: body });
      await signIn(access_token);
      router.replace("/projects");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const field = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  return (
    <Card className="mx-auto mt-6 w-full max-w-md sm:mt-12 [--card-spacing:--spacing(7)]">
      <CardHeader>
        <CardTitle className="text-2xl">{register ? "Create your account" : "Sign in to GhostQA"}</CardTitle>
        <CardDescription>
          {register
            ? "GhostQA explores your web app like a real user and tells you what is broken."
            : "Welcome back. Your scans and reports are waiting."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-4">
          {register && (
            <div className="space-y-1.5">
              <Label htmlFor="name">Your name</Label>
              <Input id="name" required autoComplete="name" {...field("name")} />
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" required autoComplete="email" {...field("email")} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="password">Password{register && " (at least 8 characters)"}</Label>
            <Input
              id="password"
              type="password"
              required
              minLength={register ? 8 : undefined}
              autoComplete={register ? "new-password" : "current-password"}
              {...field("password")}
            />
          </div>
          <ErrorNote error={error} />
          <Button type="submit" size="lg" className="w-full" disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Sign in"}
          </Button>
        </form>
        <p className="mt-4 text-center text-sm text-muted-foreground">
          {register ? "Already have an account? " : "New to GhostQA? "}
          <Link href={register ? "/login" : "/register"} className="font-medium text-foreground underline">
            {register ? "Sign in" : "Create an account"}
          </Link>
        </p>
        {demoOn && (
          <p className="mt-2 text-center text-sm text-muted-foreground">
            Just looking?{" "}
            <Link href="/demo" className="font-medium text-foreground underline">
              Watch a demo scan
            </Link>{" "}
            without an account.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
