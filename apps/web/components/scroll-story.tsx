"use client";

import { useEffect, useRef, useState } from "react";
import replay from "@/lib/replay.json";
import { cn } from "@/lib/utils";

// Four moments from the recorded run on /replay. `step` is the run's own step number; the quotes come from the file.
const MOMENTS = [
  { step: 5, title: "It signs up", text: "Nobody gave it a script. It saw a sign-up form and filled it in with made-up test details." },
  { step: 8, title: "It picks a product", text: "It opens a product page, reads it, and puts a canvas bag in the cart." },
  { step: 14, title: "It fills in the checkout", text: "Name, street, city, postal code: one field at a time, the way a customer would." },
  { step: 16, title: "It places the order", text: "The order goes through. Then it carries on with the order history, the profile and the search." },
].map((m) => ({ ...m, ...replay.steps.find((s) => s.index === m.step)! }));

const picture = (i: number) => `/replay/step-${String(i).padStart(3, "0")}.webp`;

/** The browser stays in view while the reader scrolls through the moments beside it. */
export function ScrollStory() {
  const [at, setAt] = useState(0);
  const items = useRef<(HTMLLIElement | null)[]>([]);

  useEffect(() => {
    // The moment that crosses the middle of the screen is the current one.
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) if (e.isIntersecting) setAt(items.current.indexOf(e.target as HTMLLIElement));
      },
      { rootMargin: "-50% 0px -50% 0px" },
    );
    items.current.forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <div className="grid gap-x-16 lg:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]">
      <div className="hidden lg:block">
        <div className="sticky top-[calc(50vh-15rem)] overflow-hidden rounded-lg border bg-card shadow-[0_24px_60px_-28px_oklch(0.25_0.06_262/0.45)]">
          <div className="flex h-10 items-center border-b bg-muted px-4 font-mono text-xs text-muted-foreground">
            bugshop{MOMENTS[at].page}
          </div>
          <div className="relative" style={{ aspectRatio: `${replay.width} / ${replay.height}` }}>
            {MOMENTS.map((m, i) => (
              <Shot
                key={m.step}
                moment={m}
                className={cn(
                  "absolute inset-0 size-full transition-[opacity,transform] duration-700 ease-glide motion-reduce:transition-none",
                  i === at ? "opacity-100" : "opacity-0",
                  i > at && "translate-y-6",
                  i < at && "-translate-y-6",
                )}
              />
            ))}
          </div>
          <div className="h-1 bg-muted" aria-hidden>
            <div
              className="h-full origin-left bg-primary transition-transform duration-700 ease-glide motion-reduce:transition-none"
              style={{ transform: `scaleX(${(at + 1) / MOMENTS.length})` }}
            />
          </div>
        </div>
      </div>

      <ol className="space-y-14 lg:space-y-0">
        {MOMENTS.map((m, i) => (
          <li
            key={m.step}
            ref={(el) => {
              items.current[i] = el;
            }}
            className={cn(
              "flex flex-col justify-center transition-opacity duration-500 ease-glide lg:min-h-[68vh]",
              i !== at && "lg:opacity-35",
            )}
          >
            <Shot moment={m} className="mb-5 h-auto w-full rounded-lg border lg:hidden" />
            <h3 className="font-heading text-2xl font-semibold tracking-tight">{m.title}</h3>
            <p className="mt-3 text-muted-foreground">{m.text}</p>
            <figure className="mt-5 border-l-2 border-primary pl-4">
              <blockquote className="text-sm">“{m.reason}”</blockquote>
              <figcaption className="mt-1 text-sm text-muted-foreground">The AI&apos;s own reason at step {m.step}</figcaption>
            </figure>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Shot({ moment, className }: { moment: (typeof MOMENTS)[number]; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- small static pictures, already the right size
    <img
      src={picture(moment.step)}
      alt={`What the AI saw at step ${moment.step}: the shop's page ${moment.page}`}
      width={replay.width}
      height={replay.height}
      loading="lazy"
      className={className}
    />
  );
}
