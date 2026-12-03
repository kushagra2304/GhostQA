"use client";

import Link from "next/link";
import { useEffect } from "react";
import { ProductCard } from "@/components/ProductCard";
import { useBug } from "@/components/providers";
import type { ProductDTO } from "@/lib/serialize";
import { useFetch } from "@/lib/useFetch";

export default function HomePage() {
  const analyticsBug = useBug("home_console_error");
  const bannerBroken = useBug("home_banner_broken");
  const dealsBroken = useBug("deals_link");
  const insecureForm = useBug("insecure_form");
  const { data } = useFetch<{ products: ProductDTO[] }>("/api/products");

  useEffect(() => {
    // BUG-01: with the bug on, the page calls an analytics object that was never
    // loaded, throwing an uncaught TypeError on every visit to the home page.
    if (!analyticsBug) return;
    setTimeout(() => {
      const w = window as unknown as { shopAnalytics: { track: (e: string) => void } };
      w.shopAnalytics.track("home_view");
    }, 0);
  }, [analyticsBug]);

  return (
    <div className="space-y-10">
      <section className="overflow-hidden rounded-xl bg-emerald-50">
        {/* eslint-disable-next-line @next/next/no-img-element -- plain <img> so broken images stay detectable */}
        <img
          // BUG-10: with the bug on, the banner points at an image that does not exist.
          src={bannerBroken ? "/images/banner-winter.png" : "/images/banner.svg"}
          alt="Winter collection: warm layers for cold days"
          className="h-48 w-full object-cover sm:h-64"
        />
        <div className="flex flex-wrap items-center justify-between gap-4 p-6">
          <div>
            <h1 className="text-2xl font-bold">The winter collection is here</h1>
            <p className="text-stone-600">Soft layers, useful bags and cozy things for home.</p>
          </div>
          <Link href="/products" className="rounded bg-stone-900 px-4 py-2 text-white hover:bg-stone-700">
            Shop all products
          </Link>
        </div>
      </section>

      {insecureForm && (
        // SEC-07: with the bug on, this form sends visitors' emails to a partner over plain HTTP.
        <form
          action="http://partners.bugshop-mail.example/early-access"
          method="post"
          aria-label="Early access"
          className="flex flex-wrap items-center gap-2 rounded-lg border border-emerald-200 bg-white p-3 text-sm"
        >
          <label htmlFor="early-email">Get early access to new drops:</label>
          <input id="early-email" name="email" type="email" required placeholder="you@example.com"
            className="min-w-0 flex-1 rounded border border-stone-300 px-2 py-1" />
          <button type="submit" className="rounded bg-emerald-600 px-3 py-1 text-white">Notify me</button>
        </form>
      )}

      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-xl font-semibold">Featured</h2>
          {/* BUG-08: with the bug on, "View all deals" goes to a page that does not exist. */}
          <Link href={dealsBroken ? "/deals" : "/products?sale=1"} className="text-sm text-emerald-700 hover:underline">
            View all deals →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          {data?.products.slice(0, 4).map((p) => <ProductCard key={p.id} product={p} />)}
        </div>
      </section>
    </div>
  );
}
