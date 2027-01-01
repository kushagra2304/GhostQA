"use client";

import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { Ghost, RotateCcw } from "lucide-react";
import { cn } from "@/lib/utils";
import shop from "@/public/home/bugshop.webp";

type Problem = {
  title: string;
  detail: string;
  /** Where it is on the picture, in percent: left, top, width, height. None = nothing to see. */
  box?: [number, number, number, number];
};

// What GhostQA reports for BugShop's home page with every planted bug on (benchmarks/bugshop/answer_key.yaml:
// BUG-10, SEC-07, BUG-08, BUG-09, BUG-06, BUG-16, BUG-01), from the top of the page to the bottom.
const PROBLEMS: Problem[] = [
  { title: "The banner image never loads", detail: "The file does not exist, so visitors get an empty box.", box: [4.9, 7.6, 90.2, 30.6] },
  { title: "This form leaks email addresses", detail: "It sends them to a partner site without encryption.", box: [4.9, 41.6, 90.2, 4.9] },
  { title: "“View all deals” goes nowhere", detail: "The link opens a page that does not exist.", box: [84.3, 49.9, 11.8, 2.8] },
  { title: "A product photo is missing", detail: "The Canvas Weekender Bag has no picture.", box: [27.9, 53.7, 21.3, 19.9] },
  { title: "The newsletter rejects every email", detail: "Even valid addresses get an error.", box: [51.5, 90.8, 43.6, 6.5] },
  { title: "“Shipping policy” goes nowhere", detail: "Another link to a missing page.", box: [3.9, 95, 11.2, 2.9] },
  { title: "A script crashes on load", detail: "You cannot see it. Only the browser's error log shows it." },
];

const START_MS = 1500; // the first sweep over the page
const STEP_MS = 1700;
const TOTAL = PROBLEMS.length;

/** A short, looping-free show: the ghost moves over a real broken page and marks each problem it finds. */
export function HeroScan() {
  const [found, setFound] = useState(0);
  const [round, setRound] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const [visible, setVisible] = useState(false);
  const frame = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { threshold: 0.25 });
    if (frame.current) io.observe(frame.current);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!visible || found === TOTAL) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const t = setTimeout(() => setFound(still ? TOTAL : found + 1), still ? 0 : found === 0 ? START_MS + STEP_MS : STEP_MS);
    return () => clearTimeout(t);
  }, [visible, found]);

  const done = found === TOTAL;
  const shown = picked ?? found - 1;
  const target = PROBLEMS[found]?.box;
  const spot = target ? { left: target[0] + target[2] / 2, top: target[1] + target[3] / 2 } : { left: 50, top: 80 };

  return (
    <div ref={frame} className="overflow-hidden rounded-lg border bg-card shadow-[0_24px_60px_-28px_oklch(0.25_0.06_262/0.45)]">
      <div className="flex h-10 items-center justify-between gap-3 border-b bg-muted px-4 text-sm">
        <span className="truncate font-mono text-xs text-muted-foreground">bugshop, our test store</span>
        <span className="shrink-0 tabular-nums">
          <span className={cn("font-semibold", found > 0 && "text-bug-ink")}>{found}</span>
          <span className="text-muted-foreground"> of {TOTAL} problems</span>
        </span>
      </div>

      <div className="relative overflow-hidden">
        <Image
          src={shop}
          priority
          sizes="(min-width: 1024px) 620px, 100vw"
          alt="The home page of BugShop, a small online store: a winter banner, an email form, four products and a footer."
          className="h-auto w-full"
        />
        {PROBLEMS.slice(0, found).map(
          (p, i) =>
            p.box && (
              <button
                key={`${round}-${p.title}`}
                type="button"
                aria-label={`Problem ${i + 1}: ${p.title}. ${p.detail}`}
                onMouseEnter={() => setPicked(i)}
                onMouseLeave={() => setPicked(null)}
                onFocus={() => setPicked(i)}
                onBlur={() => setPicked(null)}
                onClick={() => setPicked(i)}
                className={cn(
                  "marker-in absolute rounded-sm border-2 border-bug bg-bug/5 transition-[background-color,opacity] duration-300 ease-glide outline-none focus-visible:ring-3 focus-visible:ring-bug/40",
                  picked === i && "bg-bug/20",
                  picked !== null && picked !== i && "opacity-35",
                )}
                style={{ left: `${p.box[0]}%`, top: `${p.box[1]}%`, width: `${p.box[2]}%`, height: `${p.box[3]}%` }}
              >
                <span className="absolute -top-2.5 -left-2.5 flex size-5 items-center justify-center rounded-full bg-bug text-xs font-semibold text-white tabular-nums">
                  {i + 1}
                </span>
              </button>
            ),
        )}
        {visible && found === 0 && (
          <div
            key={`sweep-${round}`}
            aria-hidden
            className="sweep pointer-events-none absolute inset-x-0 h-1/4 border-b-2 border-[oklch(0.55_0.21_264)] bg-linear-to-b from-transparent to-[oklch(0.55_0.21_264/0.22)]"
          />
        )}
        <div
          aria-hidden
          className={cn(
            "pointer-events-none absolute -mt-6 -ml-6 transition-[left,top,opacity] delay-200 duration-1000 ease-glide motion-reduce:hidden",
            done && "opacity-0",
          )}
          style={{ left: `${spot.left}%`, top: `${spot.top}%` }}
        >
          <div className="ghost-float flex size-12 items-center justify-center rounded-full bg-[oklch(0.47_0.21_264)] text-white shadow-[0_8px_24px_-6px_oklch(0.3_0.15_264/0.7)]">
            <Ghost className="size-6" />
          </div>
        </div>
      </div>

      <div className="flex min-h-18 items-center gap-3 border-t px-4 py-3">
        {shown >= 0 ? (
          <div key={`${round}-${shown}`} className="caption-in min-w-0 flex-1 text-sm" aria-hidden>
            <p className="font-semibold">{PROBLEMS[shown].title}</p>
            <p className="text-muted-foreground">{PROBLEMS[shown].detail}</p>
          </div>
        ) : (
          <p className="flex-1 text-sm text-muted-foreground">Opening the page and looking around…</p>
        )}
        {done && (
          <button
            type="button"
            onClick={() => {
              setFound(0);
              setPicked(null);
              setRound(round + 1);
            }}
            className="flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <RotateCcw className="size-4" aria-hidden /> Again
          </button>
        )}
      </div>
      <ol className="sr-only">
        {PROBLEMS.map((p) => (
          <li key={p.title}>
            {p.title}. {p.detail}
          </li>
        ))}
      </ol>
    </div>
  );
}
