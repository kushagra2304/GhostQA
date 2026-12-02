"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ProductCard } from "@/components/ProductCard";
import type { ProductDTO } from "@/lib/serialize";
import { useFetch } from "@/lib/useFetch";

export default function SearchPage() {
  const params = useSearchParams();
  const router = useRouter();
  const q = params.get("q") ?? "";
  const [input, setInput] = useState(q);
  const { data, loading } = useFetch<{ results: ProductDTO[] }>(q ? `/api/search?q=${encodeURIComponent(q)}` : null);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    router.push(`/search?q=${encodeURIComponent(input.trim())}`);
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Search</h1>
      <form onSubmit={submit} role="search" className="flex max-w-lg gap-2">
        <input
          type="search"
          aria-label="Search products"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Try “sweater” or “bag”"
          className="min-w-0 flex-1 rounded border border-stone-300 px-3 py-2"
        />
        <button type="submit" className="rounded bg-stone-900 px-4 py-2 text-white hover:bg-stone-700">
          Search
        </button>
      </form>
      {q && loading && <p className="text-stone-500">Searching…</p>}
      {q && !loading && data && (
        <>
          <p className="text-sm text-stone-600">
            {data.results.length} result{data.results.length === 1 ? "" : "s"} for “{q}”
          </p>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            {data.results.map((p) => (
              <ProductCard key={p.id} product={p} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
