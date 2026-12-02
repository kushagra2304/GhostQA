"use client";

import Link from "next/link";
import { useState } from "react";
import { useBug } from "./providers";

export function Footer() {
  // BUG-06: with the bug on, "Shipping policy" points at a page that does not exist.
  const shippingHref = useBug("footer_shipping_link") ? "/shipping-policy" : "/shipping";
  const newsletterBroken = useBug("newsletter_rejects_valid");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function subscribe(e: React.FormEvent) {
    e.preventDefault();
    // BUG-16: with the bug on, every address is rejected before it is even sent.
    if (newsletterBroken) {
      setMessage({ ok: false, text: "Please enter a valid email address." });
      return;
    }
    const res = await fetch("/api/newsletter", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    const data = await res.json();
    setMessage(res.ok ? { ok: true, text: "Thanks for subscribing!" } : { ok: false, text: data.error });
    if (res.ok) setEmail("");
  }

  return (
    <footer className="mt-16 border-t border-stone-200 bg-stone-50">
      <div className="mx-auto grid max-w-5xl gap-8 px-4 py-8 text-sm sm:grid-cols-2">
        <div className="space-y-2">
          <p className="font-semibold">BugShop</p>
          <p className="text-stone-500">A small demo store used as a test target for GhostQA.</p>
          <div className="flex gap-4">
            <Link href={shippingHref} className="hover:underline">
              Shipping policy
            </Link>
            <Link href="/help" className="hover:underline">
              Help &amp; FAQ
            </Link>
          </div>
        </div>
        <form onSubmit={subscribe} className="space-y-2" aria-label="Newsletter signup">
          <label htmlFor="newsletter-email" className="font-semibold">
            Get our newsletter
          </label>
          <div className="flex gap-2">
            <input
              id="newsletter-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="min-w-0 flex-1 rounded border border-stone-300 px-3 py-2"
            />
            <button type="submit" className="rounded bg-stone-900 px-3 py-2 text-white hover:bg-stone-700">
              Subscribe
            </button>
          </div>
          {message && (
            <p role="status" className={message.ok ? "text-emerald-700" : "text-red-600"}>
              {message.text}
            </p>
          )}
        </form>
      </div>
    </footer>
  );
}
