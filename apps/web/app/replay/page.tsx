import type { Metadata } from "next";
import Link from "next/link";
import { ReplayPlayer } from "@/components/replay-player";
import { PageTitle } from "@/components/shell";
import { buttonVariants } from "@/components/ui/button";
import replay from "@/lib/replay.json";

// Static: lib/replay.json and public/replay/ come from benchmarks/publish_replay.py.
export const metadata: Metadata = {
  title: "Watch the AI explore a shop | GhostQA",
  description: "A real recorded run: what the AI saw at each step, what it did, and why.",
};

export default function ReplayPage() {
  const part = replay.lastStep - replay.firstStep + 1 < replay.totalSteps;
  const date = new Date(`${replay.recorded}T00:00:00Z`).toLocaleDateString("en-GB", { dateStyle: "long", timeZone: "UTC" });
  return (
    <>
      <PageTitle
        title="Watch the AI explore a shop"
        subtitle="Nobody told it where to click. At each step it got a picture of the page and chose one action. The reasons are its own words."
      />
      <ReplayPlayer />
      <div className="mt-8 grid gap-6 border-t pt-6 text-sm text-muted-foreground md:grid-cols-[1fr_auto] md:items-start">
        <p className="max-w-2xl">
          Recorded on {date} with the free model <span className="font-mono text-xs">{replay.model.replace(/:free$/, "")}</span> on
          BugShop, our test store.
          {part && ` This shows steps ${replay.firstStep} to ${replay.lastStep} of ${replay.totalSteps}.`}
          {!replay.checkedForBugs && " It was made before the bug checks were added, so it shows the exploring only."} Playback is
          faster than the real run.
        </p>
        <Link href="/demo" className={buttonVariants({ variant: "outline" })}>
          See it find bugs in the live demo
        </Link>
      </div>
    </>
  );
}
