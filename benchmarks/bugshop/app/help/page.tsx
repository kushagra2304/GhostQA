import { connection } from "next/server";
import { isBugOn } from "@/lib/bugs";
import { sleep } from "@/lib/session";

const FAQ = [
  { q: "How long does shipping take?", a: "Standard shipping takes 3 to 5 business days." },
  { q: "Can I return an item?", a: "Yes, within 30 days of delivery, unworn and with tags." },
  { q: "Do you have coupon codes?", a: "New customers can use WELCOME15 at checkout." },
];

export default async function HelpPage() {
  await connection();
  // BUG-14: with the bug on, the help page waits on a backend call that never
  // answers in time. The page stays on "Loading help articles…" for 45 seconds.
  if (isBugOn("help_page_hang")) await sleep(45_000);
  return (
    <article className="max-w-2xl space-y-6">
      <h1 className="text-2xl font-bold">Help &amp; FAQ</h1>
      {FAQ.map((item) => (
        <section key={item.q} className="space-y-1">
          <h2 className="font-semibold">{item.q}</h2>
          <p className="text-stone-600">{item.a}</p>
        </section>
      ))}
    </article>
  );
}
