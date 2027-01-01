"use client";

import { useEffect, useRef } from "react";

type Props = React.ComponentProps<"div"> & {
  as?: "div" | "section" | "li" | "figure";
  /** rise: comes up into place. wipe: uncovered from left to right. grow: scales up to full size. */
  effect?: "rise" | "wipe" | "grow";
  /** Milliseconds to wait, for items that follow each other. */
  delay?: number;
};

/** Animates its content once, when it scrolls into view. The motion itself is in globals.css. */
export function Reveal({ as: Tag = "div", effect = "rise", delay = 0, style, ...props }: Props) {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        el.dataset.in = "";
        io.disconnect();
      },
      { rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const Box = Tag as "div";
  return (
    <Box
      ref={ref as React.Ref<HTMLDivElement>}
      data-reveal={effect}
      style={{ ...style, "--delay": `${delay}ms` } as React.CSSProperties}
      {...props}
    />
  );
}
