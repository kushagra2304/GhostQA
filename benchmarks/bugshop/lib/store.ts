// In-memory data store. BugShop is a test target, not a real shop: data lives
// in process memory and resets on restart. Kept on globalThis so dev-mode hot
// reloads and separate route bundles share one copy.
import { randomBytes, scryptSync, timingSafeEqual } from "node:crypto";

export type Product = {
  id: number;
  name: string;
  price: number; // in cents
  category: "apparel" | "accessories" | "home";
  onSale: boolean;
  description: string;
  image: string;
  specs: string; // JSON string
};

export type User = {
  id: number;
  email: string;
  name: string;
  phone: string;
  passwordHash: string;
};

export type CartItem = { productId: number; quantity: number };

export type ShippingAddress = {
  fullName: string;
  address: string;
  city: string;
  postalCode: string;
};

export type Order = {
  id: number;
  userId: number;
  items: { productId: number; name: string; price: number; quantity: number }[];
  total: number;
  shipping: ShippingAddress;
  status: "processing" | "shipped" | "delivered";
  createdAt: string;
};

export type Review = { author: string; rating: number; text: string };

type Store = {
  products: Product[];
  users: User[];
  sessions: Map<string, number>; // token -> userId
  carts: Map<number, CartItem[]>; // userId -> items
  orders: Order[];
  newsletter: Set<string>;
  nextUserId: number;
  nextOrderId: number;
};

export function hashPassword(password: string): string {
  const salt = randomBytes(16).toString("hex");
  const hash = scryptSync(password, salt, 32).toString("hex");
  return `${salt}:${hash}`;
}

export function verifyPassword(password: string, stored: string): boolean {
  const [salt, hash] = stored.split(":");
  const candidate = scryptSync(password, salt, 32);
  return timingSafeEqual(candidate, Buffer.from(hash, "hex"));
}

const PRODUCTS: Product[] = [
  {
    id: 1,
    name: "Classic Cotton Tee",
    price: 1900,
    category: "apparel",
    onSale: false,
    description: "A soft, everyday t-shirt made from 100% organic cotton.",
    image: "/products/p1.svg",
    specs: '{"material":"Organic cotton","fit":"Regular"}',
  },
  {
    id: 2,
    name: "Canvas Weekender Bag",
    price: 6400,
    category: "accessories",
    onSale: true,
    description: "Roomy canvas bag with leather handles. Fits a weekend's worth of clothes.",
    image: "/products/p2.svg",
    specs: '{"material":"Waxed canvas","capacity":"35L"}',
  },
  {
    id: 3,
    name: "Merino Wool Sweater",
    price: 8900,
    category: "apparel",
    onSale: false,
    description: "Lightweight merino sweater that keeps you warm without the bulk.",
    image: "/products/p3.svg",
    specs: '{"material":"Merino wool","fit":"Slim"}',
  },
  {
    id: 4,
    name: "Ceramic Pour-Over Set",
    price: 3500,
    category: "home",
    onSale: true,
    description: "Hand-glazed ceramic dripper with a matching mug.",
    image: "/products/p4.svg",
    specs: '{"material":"Stoneware","pieces":2}',
  },
  {
    id: 5,
    name: "Leather Card Wallet",
    price: 2900,
    category: "accessories",
    onSale: false,
    description: "Slim wallet with four card slots and a center pocket.",
    image: "/products/p5.svg",
    specs: '{"material":"Full-grain leather","slots":4}',
  },
  {
    id: 6,
    name: "Linen Throw Blanket",
    price: 5200,
    category: "home",
    onSale: false,
    description: "Stonewashed linen throw for the couch or the end of the bed.",
    image: "/products/p6.svg",
    specs: '{"material":"Linen","size":"130x170cm"}',
  },
  {
    id: 7,
    name: "Everyday Running Shorts",
    price: 2400,
    category: "apparel",
    onSale: true,
    description: "Quick-dry shorts with a zip pocket for your keys.",
    image: "/products/p7.svg",
    specs: '{"material":"Recycled polyester","inseam":"5in"}',
  },
  {
    id: 8,
    name: "Scented Soy Candle",
    price: 1600,
    category: "home",
    onSale: false,
    description: "Cedar and sage scented candle with a 40-hour burn time.",
    image: "/products/p8.svg",
    specs: '{"wax":"Soy","burnTime":"40h"}',
  },
];

export const REVIEWS: Record<number, Review[]> = {
  1: [
    { author: "Priya", rating: 5, text: "Super soft, washed well." },
    { author: "Sam", rating: 4, text: "Runs a little large." },
  ],
  2: [{ author: "Leo", rating: 5, text: "Took it on three trips already." }],
  3: [{ author: "Mia", rating: 4, text: "Warm and not itchy at all." }],
  4: [{ author: "Arjun", rating: 5, text: "Makes great coffee." }],
  5: [],
  6: [{ author: "Nora", rating: 5, text: "Gets softer with every wash." }],
  7: [{ author: "Tom", rating: 3, text: "Pocket is a bit small." }],
  8: [{ author: "Isha", rating: 4, text: "Lovely smell, burns evenly." }],
};

function seed(): Store {
  // Two seeded test accounts (also used later for the access-control checks).
  const users: User[] = [
    {
      id: 1,
      email: "alice@bugshop.test",
      name: "Alice Tester",
      phone: "+1 555 0100",
      passwordHash: hashPassword("password123"),
    },
    {
      id: 2,
      email: "bob@bugshop.test",
      name: "Bob Tester",
      phone: "+1 555 0101",
      passwordHash: hashPassword("password123"),
    },
  ];
  const orders: Order[] = [
    {
      id: 1001,
      userId: 1,
      items: [{ productId: 1, name: "Classic Cotton Tee", price: 1900, quantity: 2 }],
      total: 3800,
      shipping: { fullName: "Alice Tester", address: "12 Elm Street", city: "Springfield", postalCode: "12345" },
      status: "delivered",
      createdAt: "2026-11-02T10:15:00.000Z",
    },
    {
      id: 1002,
      userId: 2,
      items: [{ productId: 4, name: "Ceramic Pour-Over Set", price: 3500, quantity: 1 }],
      total: 3500,
      shipping: { fullName: "Bob Tester", address: "48 Oak Avenue", city: "Shelbyville", postalCode: "54321" },
      status: "shipped",
      createdAt: "2026-11-20T16:40:00.000Z",
    },
  ];
  return {
    products: PRODUCTS,
    users,
    sessions: new Map(),
    carts: new Map(),
    orders,
    newsletter: new Set(),
    nextUserId: 3,
    nextOrderId: 1003,
  };
}

const g = globalThis as unknown as { __bugshopStore?: Store };
export const store: Store = (g.__bugshopStore ??= seed());

export function publicUser(user: User) {
  return { id: user.id, email: user.email, name: user.name, phone: user.phone };
}
