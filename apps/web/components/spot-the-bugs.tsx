"use client";

import Image from "next/image";
import { useState } from "react";
import { Eye } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import shop from "@/public/home/bugshop.webp";

type Problem = {
  title: string;
  detail: string;
  /** Where it is on the picture, in percent: left, top, width, height. None = nothing to see. */
  box?: [number, number, number, number];
};

// What GhostQA reports for BugShop's home page with every planted bug on (benchmarks/bugshop/answer_key.yaml:
// BUG-10, SEC-07, BUG-08, BUG-09, BUG-06, BUG-16, BUG-01).
const PROBLEMS: Problem[] = [
  { title: "The banner image never loads", detail: "The file does not exist. Visitors get an empty box.", box: [4.9, 7.6, 90.2, 30.6] },
  { title: "This form leaks email addresses", detail: "It sends them to a partner site without encryption.", box: [4.9, 41.6, 90.2, 4.9] },
  { title: "“View all deals” goes nowhere", detail: "The link opens a page that does not exist (404).", box: [84.3, 49.9, 11.8, 2.8] },
  { title: "A product photo is missing", detail: "The Canvas Weekender Bag has no picture.", box: [27.9, 53.7, 21.3, 19.9] },
  { title: "“Shipping policy” goes nowhere", detail: "Another link to a missing page.", box: [3.9, 95, 11.2, 2.9] },
  { title: "The newsletter rejects every email", detail: "Even valid addresses get an error, so nobody can subscribe.", box: [51.5, 90.8, 43.6, 6.5] },
  { title: "A script crashes when the page opens", detail: "Nothing shows on the page. Only the browser's error log has it." },
];

export function SpotTheBugs({ intro }: { intro: React.ReactNode }) {
  const [shown, setShown] = useState(false);
  const [active, setActive] = useState<number | null>(null);

  return (
    <div className="grid gap-x-12 gap-y-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:grid-rows-[auto_1fr]">
      <div>{intro}</div>

      <figure className="relative self-start overflow-hidden lg:sticky lg:top-6 lg:col-start-2 lg:row-span-2 lg:row-start-1 rounded-md border bg-background shadow-[0_1px_0_0_var(--border)]">
        <Image
          src={shop}
          priority
          sizes="(min-width: 1024px) 600px, 100vw"
          alt="The home page of BugShop, a small online store: a winter banner, an email form, four products and a footer."
          className="h-auto w-full"
        />
        {shown &&
          PROBLEMS.map(
            (p, i) =>
              p.box && (
                <span
                  key={p.title}
                  aria-hidden
                  className={cn(
                    "absolute rounded-sm border-2 border-red-600 transition-[background-color,opacity]",
                    active === i && "bg-red-600/15",
                    active !== null && active !== i && "opacity-30",
                  )}
                  style={{ left: `${p.box[0]}%`, top: `${p.box[1]}%`, width: `${p.box[2]}%`, height: `${p.box[3]}%` }}
                >
                  <Marker n={i + 1} className="absolute -top-2.5 -left-2.5" />
                </span>
              ),
          )}
      </figure>

      <div className="border-t pt-6">
        {shown ? (
          <>
            <h2 className="font-semibold">What GhostQA found on this page</h2>
            <ol className="mt-3">
              {PROBLEMS.map((p, i) => (
                <li key={p.title}>
                  <button
                    type="button"
                    aria-pressed={active === i}
                    onClick={() => setActive(active === i ? null : i)}
                    onMouseEnter={() => setActive(i)}
                    onMouseLeave={() => setActive(null)}
                    className={cn(
                      "flex w-full gap-3 rounded-md px-2 py-1.5 text-left text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                      active === i && "bg-red-50",
                    )}
                  >
                    <Marker n={i + 1} />
                    <span>
                      <span className="block font-medium">{p.title}</span>
                      <span className="block text-muted-foreground">{p.detail}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <>
            <p className="max-w-md text-sm text-muted-foreground">
              Take a look at the shop first. It is a real page from our test store, and all seven problems are on it.
            </p>
            <Button variant="outline" size="lg" className="mt-3" onClick={() => setShown(true)}>
              <Eye /> Show what GhostQA found
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function Marker({ n, className }: { n: number; className?: string }) {
  return (
    <span
      className={cn(
        "flex size-5 shrink-0 items-center justify-center rounded-full bg-red-600 text-xs font-semibold text-white tabular-nums",
        className,
      )}
    >
      {n}
    </span>
  );
}
