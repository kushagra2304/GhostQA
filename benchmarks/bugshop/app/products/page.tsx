"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ProductCard } from "@/components/ProductCard";
import { useBug } from "@/components/providers";
import type { ProductDTO } from "@/lib/serialize";
import { useFetch } from "@/lib/useFetch";

const FILTERS = [
  { label: "All", query: "" },
  { label: "Apparel", query: "category=apparel" },
  { label: "Accessories", query: "category=accessories" },
  { label: "Home", query: "category=home" },
  { label: "On sale", query: "sale=1" },
];

export default function ProductsPage() {
  const params = useSearchParams();
  const query = params.toString();
  const { data, loading } = useFetch<{ products: ProductDTO[] }>(`/api/products${query ? `?${query}` : ""}`);
  // BUG-19: with the bug on, the grid has a fixed desktop width, so on a phone
  // the page scrolls sideways and most products are off screen.
  const overflow = useBug("products_mobile_overflow");

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">All products</h1>
      <div className="flex flex-wrap gap-2 text-sm">
        {FILTERS.map((f) => (
          <Link
            key={f.label}
            href={f.query ? `/products?${f.query}` : "/products"}
            className={`rounded-full border px-3 py-1 ${query === f.query ? "border-stone-900 bg-stone-900 text-white" : "border-stone-300 hover:border-stone-500"}`}
          >
            {f.label}
          </Link>
        ))}
      </div>
      {loading && <p className="text-stone-500">Loading products…</p>}
      <div
        data-testid="product-grid"
        className={overflow ? "grid w-[1100px] grid-cols-4 gap-4" : "grid grid-cols-2 gap-4 md:grid-cols-4"}
      >
        {data?.products.map((p) => <ProductCard key={p.id} product={p} />)}
      </div>
      {data && data.products.length === 0 && <p className="text-stone-500">No products match this filter.</p>}
    </div>
  );
}
