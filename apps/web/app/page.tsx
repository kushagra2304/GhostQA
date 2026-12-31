import Image from "next/image";
import Link from "next/link";
import { Play } from "lucide-react";
import { SpotTheBugs } from "@/components/spot-the-bugs";
import { buttonVariants } from "@/components/ui/button";
import { aiBenchmark } from "@/lib/ai-benchmark";
import { cn } from "@/lib/utils";
import checkout from "@/public/home/ai-checkout.webp";

// The public home page. It is static and never calls the API, so it still works when the server is down.
// Set NEXT_PUBLIC_GITHUB_URL (for example on Vercel) to show the link to the code.
const GITHUB_URL = process.env.NEXT_PUBLIC_GITHUB_URL;

const STEPS = [
  {
    title: "It uses your app",
    text: "GhostQA opens your site in a real browser. The AI explorer looks at each screen and decides what to try next: click, type, log in, check out.",
  },
  {
    title: "It checks every step",
    text: "Plain code, not AI, looks for crashes, failed requests, broken links and images, dead buttons, bad forms, slow pages and layouts that break on phones.",
  },
  {
    title: "It shows you the proof",
    text: "Each problem comes with a screenshot, a video clip, steps to repeat it and a suggested fix. You can file it as a GitHub issue.",
  },
];

// Keep in step with docs/benchmarks.md.
const RESULTS = [
  { test: "Planted bugs in BugShop, our test store", result: "20 of 20 found" },
  { test: "Planted security holes in BugShop", result: "11 of 11 found" },
  { test: "False alarms on a clean copy of the store", result: "0" },
  { test: "OWASP Juice Shop, a practice target we did not write", result: "Correct findings in 5 of 16 categories, 0 false alarms" },
];

if (aiBenchmark) {
  const { planted, foundMean, foundMin, foundMax, bugRuns, maxSteps } = aiBenchmark;
  RESULTS.push({
    test: `AI explorer on its own in BugShop, up to ${maxSteps} steps, ${bugRuns} runs`,
    result: `${foundMean} of ${planted} found on average (${foundMin} to ${foundMax})`,
  });
}

export default function HomePage() {
  return (
    <div className="space-y-24 py-4 sm:py-8">
      <SpotTheBugs
        intro={
          <>
            <h1 className="text-4xl leading-[1.08] font-semibold tracking-tight text-balance sm:text-5xl">
              Seven things are broken on this page. How many can you spot?
            </h1>
            <p className="mt-5 max-w-md text-lg text-pretty text-muted-foreground">
              GhostQA is an AI agent that uses your web app like a customer would, then tells you what is broken and how to
              fix it.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2">
              <Link href="/demo" className={cn(buttonVariants({ size: "lg" }), "h-11 px-5 text-base")}>
                <Play /> Try the live demo
              </Link>
              <span className="text-sm text-muted-foreground">Free, no account needed</span>
            </div>
          </>
        }
      />

      <section aria-labelledby="video" className="grid items-center gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,6fr)]">
        {/* No sound track; everything is said in on-screen captions. */}
        <video
          controls
          playsInline
          preload="none"
          poster="/home/demo-poster.webp"
          width={1280}
          height={800}
          aria-label="Screen recording of a GhostQA scan, from start to report"
          className="h-auto w-full rounded-md border bg-muted"
        >
          <source src="/home/demo.mp4" type="video/mp4" />
        </video>
        <div className="lg:order-first">
          <h2 id="video" className="text-2xl font-semibold tracking-tight">
            Watch a scan from start to finish
          </h2>
          <p className="mt-3 text-muted-foreground">
            84 seconds, no sound. You see the browser as GhostQA works, problems as they turn up, and the finished report.
          </p>
        </div>
      </section>

      <section aria-labelledby="ai" className="grid items-center gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,6fr)_minmax(0,3fr)]">
        <Link href="/replay" className="block overflow-hidden rounded-md border" tabIndex={-1} aria-hidden>
          <Image src={checkout} alt="" sizes="(min-width: 1024px) 720px, 100vw" className="h-auto w-full" />
        </Link>
        <div>
          <h2 id="ai" className="text-2xl font-semibold tracking-tight">
            See the AI think
          </h2>
          <p className="mt-3 text-muted-foreground">
            In this recorded run the AI signs up, puts a bag in the cart, fills in the checkout and places an order. Step
            through what it saw, what it did and why.
          </p>
          <Link href="/replay" className={cn(buttonVariants({ variant: "outline", size: "lg" }), "mt-5 h-11 px-5 text-base")}>
            Replay the AI run
          </Link>
        </div>
      </section>

      <section aria-labelledby="how">
        <h2 id="how" className="text-2xl font-semibold tracking-tight">
          How it works
        </h2>
        <ol className="mt-6 grid gap-x-10 gap-y-8 md:grid-cols-3">
          {STEPS.map((s, i) => (
            <li key={s.title} className="border-t-2 border-foreground pt-4">
              <h3 className="font-semibold">
                {i + 1}. {s.title}
              </h3>
              <p className="mt-2 text-muted-foreground">{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="results" className="grid gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,6fr)]">
        <div>
          <h2 id="results" className="text-2xl font-semibold tracking-tight">
            How well it works
          </h2>
          <p className="mt-3 text-muted-foreground">
            {aiBenchmark
              ? "The first four tests follow a fixed route or simple links, so they measure the checks. The last one lets the AI find its own way."
              : "These tests follow a fixed route or simple links, so they measure the checks. How much the AI explorer finds on its own has not been measured yet."}
          </p>
        </div>
        <table className="w-full self-start text-left">
          <thead className="sr-only">
            <tr>
              <th scope="col">Test</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {RESULTS.map((r) => (
              <tr key={r.test} className="border-b align-top first:border-t">
                <th scope="row" className="w-1/2 py-3.5 pr-6 font-normal text-muted-foreground">
                  {r.test}
                </th>
                <td className="py-3.5 font-medium">{r.result}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section aria-labelledby="own-site" className="flex flex-wrap items-end justify-between gap-6 border-t pt-10">
        <div>
          <h2 id="own-site" className="text-2xl font-semibold tracking-tight">
            Test your own site
          </h2>
          <p className="mt-3 max-w-xl text-muted-foreground">
            Create a free account and prove you own the site. The quick crawl needs no AI key; AI scans run on your own
            OpenRouter key.
          </p>
        </div>
        <Link href="/register" className={cn(buttonVariants({ variant: "outline", size: "lg" }), "h-11 px-5 text-base")}>
          Create an account
        </Link>
      </section>

      <footer className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
        <span>
          Built by{" "}
          <a href="https://github.com/kushagra2304" className="text-foreground underline underline-offset-4">
            Kushagra Sharma
          </a>{" "}
          with Next.js, FastAPI, Playwright, Postgres and Redis.
        </span>
        {GITHUB_URL && (
          <a href={GITHUB_URL} className="text-foreground underline underline-offset-4">
            Read the code
          </a>
        )}
      </footer>
    </div>
  );
}
