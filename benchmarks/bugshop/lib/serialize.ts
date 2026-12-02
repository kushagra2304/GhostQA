import { isBugOn } from "./bugs";
import type { Product } from "./store";

export function serializeProduct(p: Product) {
  // BUG-09: with the bug on, product 2 points at an image file that does not exist.
  const image = p.id === 2 && isBugOn("product_image_broken") ? "/products/p2-large.jpg" : p.image;
  return { ...p, image };
}

export type ProductDTO = ReturnType<typeof serializeProduct>;
