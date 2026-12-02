"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useBug, useSession } from "@/components/providers";
import { formatPrice } from "@/lib/format";
import type { ProductDTO } from "@/lib/serialize";
import type { Review } from "@/lib/store";
import { sendJson, useFetch } from "@/lib/useFetch";

export default function ProductPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { user, refresh } = useSession();
  const specsBug = useBug("product_console_error");
  const sizeGuideBroken = useBug("size_guide_link");
  const wishlistDead = useBug("wishlist_button_dead");

  const product = useFetch<{ product: ProductDTO }>(`/api/products/${id}`);
  const reviews = useFetch<{ reviews: Review[] }>(`/api/products/${id}/reviews`);
  const [quantity, setQuantity] = useState(1);
  const [inWishlist, setInWishlist] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [specs, setSpecs] = useState<Record<string, string | number>>({});

  const p = product.data?.product;

  useEffect(() => {
    if (!p) return;
    // BUG-02: with the bug on, product 3's specs arrive truncated; parsing them
    // fails and the page logs an error to the console.
    const raw = specsBug && p.id === 3 ? p.specs.slice(0, -2) : p.specs;
    try {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- derived from fetched data
      setSpecs(JSON.parse(raw));
    } catch (err) {
      console.error("[product] Failed to parse product specs:", err);
    }
  }, [p, specsBug]);

  async function addToCart() {
    if (!user) {
      router.push(`/login?next=/products/${id}`);
      return;
    }
    const res = await sendJson("/api/cart", "POST", { productId: Number(id), quantity });
    setMessage(res.ok ? "Added to cart." : res.data.error);
    if (res.ok) await refresh();
  }

  function toggleWishlist() {
    // BUG-12: with the bug on, the wishlist button does nothing at all.
    if (wishlistDead) return;
    setInWishlist((v) => !v);
  }

  if (product.loading) return <p className="text-stone-500">Loading product…</p>;
  if (!p) return <p>Sorry, we could not find that product. <Link href="/products" className="underline">Back to products</Link></p>;

  return (
    <div className="space-y-10">
      <div className="grid gap-8 md:grid-cols-2">
        {/* eslint-disable-next-line @next/next/no-img-element -- plain <img> so broken images stay detectable */}
        <img src={p.image} alt={p.name} className="aspect-square w-full rounded-lg bg-stone-100 object-cover" />
        <div className="space-y-4">
          <h1 className="text-2xl font-bold">{p.name}</h1>
          <p className="text-xl">{formatPrice(p.price)}</p>
          <p className="text-stone-600">{p.description}</p>
          {Object.keys(specs).length > 0 && (
            <ul className="text-sm text-stone-600">
              {Object.entries(specs).map(([k, v]) => (
                <li key={k}>
                  <span className="capitalize">{k}</span>: {v}
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="qty" className="text-sm">
              Quantity
            </label>
            <select
              id="qty"
              value={quantity}
              onChange={(e) => setQuantity(Number(e.target.value))}
              className="rounded border border-stone-300 px-2 py-2"
            >
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
            <button onClick={addToCart} className="rounded bg-emerald-600 px-4 py-2 text-white hover:bg-emerald-700">
              Add to cart
            </button>
            <button onClick={toggleWishlist} className="rounded border border-stone-300 px-4 py-2 hover:border-stone-500">
              {inWishlist ? "♥ In wishlist" : "♡ Add to wishlist"}
            </button>
          </div>
          {message && <p role="status" className="text-sm text-emerald-700">{message}</p>}
          {p.category === "apparel" && (
            // BUG-07: with the bug on, the size guide link points at a missing page.
            <Link href={sizeGuideBroken ? "/size-guide.html" : "/size-guide"} className="block text-sm text-emerald-700 hover:underline">
              Size guide
            </Link>
          )}
        </div>
      </div>

      <section className="space-y-3">
        <h2 className="text-xl font-semibold">Reviews</h2>
        {reviews.loading && <p className="text-stone-500">Loading reviews…</p>}
        {reviews.error && <p className="text-stone-500">Could not load reviews right now.</p>}
        {reviews.data?.reviews.length === 0 && <p className="text-stone-500">No reviews yet.</p>}
        {reviews.data?.reviews.map((r, i) => (
          <div key={i} className="rounded border border-stone-200 bg-white p-3">
            <p className="text-sm font-medium">
              {r.author} · {"★".repeat(r.rating)}
              {"☆".repeat(5 - r.rating)}
            </p>
            <p className="text-sm text-stone-600">{r.text}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
