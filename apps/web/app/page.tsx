import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Play } from "lucide-react";
import { HeroScan } from "@/components/hero-scan";
import { Reveal } from "@/components/reveal";
import { ScrollStory } from "@/components/scroll-story";
import { SeverityBadge } from "@/components/shell";
import { buttonVariants } from "@/components/ui/button";
import { aiBenchmark } from "@/lib/ai-benchmark";
import { cn } from "@/lib/utils";
import shop from "@/public/home/bugshop.webp";

// The public home page. It is static and never calls the API, so it still works when the server is down.
const GITHUB_URL = process.env.NEXT_PUBLIC_GITHUB_URL ?? "https://github.com/kushagra2304/GhostQA";

const BUG_CHECKS = [
  ["Broken links", "Links that lead to an error page"],
  ["Broken images", "Pictures that never load"],
  ["Dead buttons", "Clicks that do nothing at all"],
  ["Form problems", "Bad input accepted, good input rejected"],
  ["JavaScript errors", "Code that crashes behind the page"],
  ["Failed requests", "The server answers with an error"],
  ["Crashes", "Blank, frozen or error pages"],
  ["Phone layout", "Pages wider than the phone"],
  ["Slow pages", "Anything over five seconds"],
];

const SECURITY_CHECKS = [
  ["Access control", "Can user B open user A's data?"],
  ["Leaked keys", "Secret keys in public files"],
  ["Exposed files", "Backups, .env and .git left open"],
  ["Login protection", "Endless password guessing"],
  ["Session cookies", "Missing protection flags"],
  ["Security headers", "Missing browser protections"],
  ["Cross-site access", "Other sites reading user data"],
  ["Old libraries", "Versions with known holes"],
  ["Plain HTTP", "Data sent without encryption"],
];

// Keep in step with docs/benchmarks.md.
const RESULTS = [
  { value: "20 of 20", test: "planted bugs found in BugShop, our test store" },
  { value: "11 of 11", test: "planted security holes found in BugShop" },
  { value: "0", test: "false alarms on a clean copy of the store" },
  { value: "5 of 16", test: "vulnerability categories with correct findings in OWASP Juice Shop, a target we did not write" },
];

if (aiBenchmark) {
  const { planted, foundMean, foundMin, foundMax, bugRuns, maxSteps } = aiBenchmark;
  RESULTS.push({
    value: `${foundMean} of ${planted}`,
    test: `planted bugs found on average by the AI alone (${foundMin} to ${foundMax}, ${bugRuns} runs of up to ${maxSteps} steps)`,
  });
}

const WIDE = "mx-auto w-full max-w-6xl px-4 sm:px-6";
const H2 = "font-heading text-3xl font-semibold tracking-tight text-balance sm:text-4xl";

export default function HomePage() {
  return (
    <div data-full-width>
      <section className={cn(WIDE, "grid items-center gap-x-14 gap-y-12 pt-12 pb-20 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:pt-14 lg:pb-24")}>
        <div>
          <h1 className="font-heading text-[2.75rem] leading-[1.04] font-bold tracking-[-0.03em] text-balance sm:text-6xl">
            Find the bugs before your customers do
          </h1>
          <p className="mt-6 max-w-md text-lg text-pretty text-muted-foreground">
            GhostQA is an AI agent that opens your web app in a real browser and uses it like a customer would. Then it
            shows you what is broken and how to fix it.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/demo" className={buttonVariants({ size: "lg" })}>
              <Play /> Run the live demo
            </Link>
            <a href="#video" className={buttonVariants({ variant: "outline", size: "lg" })}>
              Watch the video
            </a>
          </div>
          <p className="mt-4 text-sm text-muted-foreground">Free, and you do not need an account.</p>
        </div>
        <HeroScan />
      </section>

      <section aria-labelledby="story" className="border-y bg-panel">
        <div className={cn(WIDE, "pt-20 pb-20 lg:pt-28 lg:pb-10")}>
          <Reveal className="max-w-2xl">
            <h2 id="story" className={H2}>
              Nobody tells it where to click
            </h2>
            <p className="mt-4 text-lg text-muted-foreground">
              At every step the AI gets a picture of the page and chooses one action. This is a real recorded run.
            </p>
          </Reveal>
          <div className="mt-12">
            <ScrollStory />
          </div>
          <Link href="/replay" className={cn(buttonVariants({ variant: "outline", size: "lg" }), "mt-12 lg:mt-10 lg:mb-10")}>
            See all 40 steps
          </Link>
        </div>
      </section>

      <section aria-labelledby="checks" className={cn(WIDE, "py-20 lg:py-28")}>
        <Reveal className="max-w-2xl">
          <h2 id="checks" className={H2}>
            The AI explores. Plain code decides what is a bug.
          </h2>
          <p className="mt-4 text-lg text-muted-foreground">
            These checks run on what happens in the browser. Nearly all of them are ordinary code, so the same problem
            gets the same answer every time.
          </p>
        </Reveal>
        <div className="mt-14 grid gap-x-16 gap-y-14 lg:grid-cols-2">
          <CheckList title="Bugs" items={BUG_CHECKS} />
          <CheckList
            title="Security"
            items={SECURITY_CHECKS}
            note="Security checks only run on sites you have proven you own. They never send attacks or change data."
          />
        </div>
      </section>

      <section aria-labelledby="proof" className="border-y bg-panel">
        <div className={cn(WIDE, "grid items-center gap-x-16 gap-y-12 py-20 lg:grid-cols-[minmax(0,4fr)_minmax(0,7fr)] lg:py-28")}>
          <Reveal>
            <h2 id="proof" className={H2}>
              Every bug comes with proof
            </h2>
            <p className="mt-4 text-lg text-muted-foreground">
              A screenshot, a video clip, the steps to see it yourself and a suggested fix. Send it to GitHub as an issue,
              or download the whole report.
            </p>
            <p className="mt-4 text-muted-foreground">
              Claude and other AI assistants can read the findings too, through the built-in MCP server.
            </p>
          </Reveal>
          <ExampleFinding />
        </div>
      </section>

      <section aria-labelledby="video" className={cn(WIDE, "py-20 lg:py-28")}>
        <Reveal className="mx-auto max-w-2xl text-center">
          <h2 id="video" className={H2}>
            Watch a scan from start to finish
          </h2>
          <p className="mt-4 text-lg text-muted-foreground">84 seconds, with captions and no sound.</p>
        </Reveal>
        <Reveal effect="grow" className="mx-auto mt-10 max-w-5xl">
          {/* No sound track; everything is said in on-screen captions. */}
          <video
            controls
            playsInline
            preload="none"
            poster="/home/demo-poster.webp"
            width={1280}
            height={800}
            aria-label="Screen recording of a GhostQA scan, from start to report"
            className="h-auto w-full rounded-lg border bg-muted shadow-[0_24px_60px_-28px_oklch(0.25_0.06_262/0.45)]"
          >
            <source src="/home/demo.mp4" type="video/mp4" />
          </video>
        </Reveal>
      </section>

      <section aria-labelledby="results" className="border-t">
        <div className={cn(WIDE, "py-20 lg:py-28")}>
          <Reveal className="max-w-2xl">
            <h2 id="results" className={H2}>
              Tested on apps with known bugs
            </h2>
            <p className="mt-4 text-lg text-muted-foreground">
              {aiBenchmark
                ? "The first four tests follow a fixed route or simple links, so they measure the checks. The last one lets the AI find its own way."
                : "These tests follow a fixed route or simple links, so they measure the checks. How much the AI finds on its own has not been measured yet."}
            </p>
          </Reveal>
          <dl className="mt-12">
            {RESULTS.map((r) => (
              <Reveal
                key={r.test}
                effect="wipe"
                className="grid items-baseline gap-x-10 gap-y-1 border-t py-5 last:border-b sm:grid-cols-[14rem_1fr]"
              >
                <dd className="font-heading text-3xl font-semibold tracking-tight tabular-nums sm:text-4xl">{r.value}</dd>
                <dt className="text-muted-foreground sm:order-last sm:text-lg">{r.test}</dt>
              </Reveal>
            ))}
          </dl>
          <a
            href={`${GITHUB_URL}/blob/main/docs/benchmarks.md`}
            className="mt-6 inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4"
          >
            How we tested <ArrowUpRight className="size-4" aria-hidden />
          </a>
        </div>
      </section>

      {/* Dark in both themes: the page ends like the lights going out. */}
      <section aria-labelledby="own-site" className="bg-[oklch(0.21_0.05_264)] text-[oklch(0.96_0.01_258)]">
        <Reveal className={cn(WIDE, "flex flex-wrap items-center justify-between gap-x-10 gap-y-8 py-20")}>
          <div className="max-w-xl">
            <h2 id="own-site" className={H2}>
              Let it loose on your own site
            </h2>
            <p className="mt-4 text-lg text-[oklch(0.8_0.025_258)]">
              Create a free account and add your site. The quick crawl needs no AI key. AI scans can run on free models
              with your own OpenRouter key.
            </p>
          </div>
          <Link
            href="/register"
            className={cn(buttonVariants({ size: "lg" }), "bg-white text-[oklch(0.21_0.05_264)] hover:bg-[oklch(0.9_0.02_258)]")}
          >
            Create an account
          </Link>
        </Reveal>
        <footer className="border-t border-white/15">
          <div className={cn(WIDE, "flex flex-wrap justify-between gap-x-6 gap-y-2 py-6 text-sm text-[oklch(0.8_0.025_258)]")}>
            <span>
              Built by{" "}
              <a href="https://github.com/kushagra2304" className="text-white underline underline-offset-4">
                Kushagra Sharma
              </a>{" "}
              with Next.js, FastAPI, Playwright, Postgres and Redis.
            </span>
            <a href={GITHUB_URL} className="text-white underline underline-offset-4">
              Read the code on GitHub
            </a>
          </div>
        </footer>
      </section>
    </div>
  );
}

function CheckList({ title, items, note }: { title: string; items: string[][]; note?: string }) {
  return (
    <div>
      <h3 className="font-heading text-xl font-semibold">{title}</h3>
      <ul className="mt-4">
        {items.map(([name, text], i) => (
          <Reveal
            as="li"
            effect="wipe"
            delay={i * 60}
            key={name}
            className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-4 border-t py-3 last:border-b"
          >
            <span className="font-medium">{name}</span>
            <span className="text-muted-foreground">{text}</span>
          </Reveal>
        ))}
      </ul>
      {note && <p className="mt-4 text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}

/** One real problem from BugShop (BUG-08 in its answer key), shown the way a report shows it. */
function ExampleFinding() {
  return (
    <Reveal effect="grow" className="overflow-hidden rounded-lg border bg-card shadow-[0_24px_60px_-28px_oklch(0.25_0.06_262/0.45)]">
      <div className="border-b p-5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <SeverityBadge severity="medium" />
          <p className="font-heading text-lg font-semibold">Broken link “View all deals”</p>
        </div>
        <p className="mt-2 text-muted-foreground">
          The link on the home page points to <span className="font-mono text-sm">/deals</span>, which returns HTTP 404.
        </p>
      </div>
      <div className="relative aspect-video overflow-hidden border-b bg-white" aria-hidden>
        {/* The part of the page around the link, twice the normal size. */}
        <Image src={shop} alt="" sizes="(min-width: 1024px) 1300px, 200vw" className="absolute top-[-172%] left-[-100%] h-auto w-[200%] max-w-none" />
        <Reveal
          effect="wipe"
          delay={700}
          className="absolute top-[15.5%] left-[67%] h-[13%] w-[27%] rounded-sm border-2 border-bug bg-bug/10"
        />
      </div>
      <div className="grid gap-px bg-border sm:grid-cols-2">
        <div className="bg-card p-5">
          <h3 className="font-semibold">Steps to reproduce</h3>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>Open the home page</li>
            <li>Click “View all deals”</li>
            <li>The page does not exist</li>
          </ol>
        </div>
        <div className="bg-success-soft p-5 text-success-ink">
          <h3 className="font-semibold">How to fix it</h3>
          <p className="mt-2">Create the missing page, or point the link to one that exists.</p>
        </div>
      </div>
    </Reveal>
  );
}
