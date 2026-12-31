"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import replay from "@/lib/replay.json";
import { cn } from "@/lib/utils";

const STEP_MS = 1800;
const steps = replay.steps as { index: number; page: string; action: string; reason: string; result: string; found: string[] }[];
const picture = (i: number) => `/replay/step-${String(steps[i].index).padStart(3, "0")}.webp`;

export function ReplayPlayer() {
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  const last = steps.length - 1;
  const step = steps[at];

  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => {
      if (at >= last) setPlaying(false);
      else setAt(at + 1);
    }, STEP_MS);
    return () => clearTimeout(t);
  }, [playing, at, last]);

  // Load the next pictures early, so playback does not flicker.
  useEffect(() => {
    for (let i = at + 1; i <= Math.min(at + 3, last); i++) new Image().src = picture(i);
  }, [at, last]);

  // Keep the current step in view inside the list, without moving the page.
  useEffect(() => {
    const box = list.current;
    const row = box?.children[at] as HTMLElement | undefined;
    if (box && row) box.scrollTop = row.offsetTop - box.clientHeight / 2 + row.clientHeight / 2;
  }, [at]);

  function go(i: number) {
    setPlaying(false);
    setAt(Math.max(0, Math.min(last, i)));
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)]">
      <div className="overflow-hidden rounded-md border bg-background">
        <div className="border-b bg-muted/50 px-3 py-2 font-mono text-xs text-muted-foreground">bugshop{step.page}</div>
        {/* eslint-disable-next-line @next/next/no-img-element -- small static pictures, swapped every step */}
        <img
          src={picture(at)}
          alt={`What the AI saw at step ${step.index}: the shop's page ${step.page}`}
          width={replay.width}
          height={replay.height}
          className="h-auto w-full"
        />
        <div className="flex items-center gap-2 border-t p-3">
          <Button size="icon" variant="ghost" aria-label="Previous step" disabled={at === 0} onClick={() => go(at - 1)}>
            <ChevronLeft />
          </Button>
          <Button
            className="w-28"
            onClick={() => {
              if (at === last) setAt(0);
              setPlaying(!playing);
            }}
          >
            {playing ? <Pause /> : at === last ? <RotateCcw /> : <Play />}
            {playing ? "Pause" : at === last ? "Play again" : "Play"}
          </Button>
          <Button size="icon" variant="ghost" aria-label="Next step" disabled={at === last} onClick={() => go(at + 1)}>
            <ChevronRight />
          </Button>
          <input
            type="range"
            min={0}
            max={last}
            value={at}
            onChange={(e) => go(Number(e.target.value))}
            aria-label="Step"
            aria-valuetext={`Step ${at + 1} of ${steps.length}: ${step.action}`}
            className="min-w-0 flex-1 accent-foreground"
          />
          <span className="text-xs text-muted-foreground tabular-nums">
            {at + 1} / {steps.length}
          </span>
        </div>
      </div>

      <div>
        <div className="min-h-32 border-t-2 border-foreground pt-4">
          <p className="text-lg leading-snug font-semibold text-balance">{step.action}</p>
          <p className="mt-2 text-muted-foreground">{step.reason}</p>
          {step.found.map((f) => (
            <p key={f} className="mt-2 flex gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-950">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden /> {f}
            </p>
          ))}
        </div>
        <h2 className="mt-6 text-sm font-semibold">All steps</h2>
        <ol ref={list} className="relative mt-2 max-h-80 overflow-y-auto rounded-md border bg-background">
          {steps.map((s, i) => (
            <li key={s.index} className="border-b last:border-b-0">
              <button
                type="button"
                aria-current={i === at ? "step" : undefined}
                onClick={() => go(i)}
                className={cn(
                  "flex w-full gap-3 px-3 py-2 text-left text-sm outline-none focus-visible:bg-muted",
                  i === at ? "bg-muted font-medium" : "text-muted-foreground hover:text-foreground",
                )}
              >
                <span className="w-5 shrink-0 text-right tabular-nums">{i + 1}</span>
                <span className="min-w-0 truncate">{s.action}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
