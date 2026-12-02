import Link from "next/link";
import { formatPrice } from "@/lib/format";
import type { ProductDTO } from "@/lib/serialize";

export function ProductCard({ product }: { product: ProductDTO }) {
  return (
    <Link
      href={`/products/${product.id}`}
      className="group block overflow-hidden rounded-lg border border-stone-200 bg-white hover:shadow-md"
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- plain <img> so broken images stay detectable */}
      <img src={product.image} alt={product.name} className="aspect-square w-full bg-stone-100 object-cover" />
      <div className="space-y-1 p-3">
        <p className="font-medium group-hover:underline">{product.name}</p>
        <p className="text-sm text-stone-600">
          {formatPrice(product.price)}
          {product.onSale && <span className="ml-2 rounded bg-amber-100 px-1.5 text-xs text-amber-800">Sale</span>}
        </p>
      </div>
    </Link>
  );
}
