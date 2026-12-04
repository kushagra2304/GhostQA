// Bug-flag registry for BugShop.
//
// Every planted bug has a stable id (BUG-01..BUG-20, SEC-01..SEC-11) and a key. Bugs are
// switched on with the BUGS environment variable, read at request time:
//
//   BUGS=none                      -> clean app (default)
//   BUGS=all                       -> every planted bug on
//   BUGS=BUG-03,search_slow        -> a list of ids and/or keys
//
// The answer key (benchmarks/bugshop/answer_key.yaml) must list exactly the
// bugs below; tests/test_answer_key.py checks that they stay in sync.
//
// This file has no imports so Node's test runner can load it directly.

export const BUGS = [
  { id: "BUG-01", key: "home_console_error" },
  { id: "BUG-02", key: "product_console_error" },
  { id: "BUG-03", key: "profile_save_500" },
  { id: "BUG-04", key: "recommendations_404" },
  { id: "BUG-05", key: "reviews_api_500" },
  { id: "BUG-06", key: "footer_shipping_link" },
  { id: "BUG-07", key: "size_guide_link" },
  { id: "BUG-08", key: "deals_link" },
  { id: "BUG-09", key: "product_image_broken" },
  { id: "BUG-10", key: "home_banner_broken" },
  { id: "BUG-11", key: "coupon_button_dead" },
  { id: "BUG-12", key: "wishlist_button_dead" },
  { id: "BUG-13", key: "order_detail_crash" },
  { id: "BUG-14", key: "help_page_hang" },
  { id: "BUG-15", key: "signup_invalid_email" },
  { id: "BUG-16", key: "newsletter_rejects_valid" },
  { id: "BUG-17", key: "cart_negative_quantity" },
  { id: "BUG-18", key: "checkout_mobile_overflow" },
  { id: "BUG-19", key: "products_mobile_overflow" },
  { id: "BUG-20", key: "search_slow" },
  // Planted security issues (Phase 6, found by GhostQA's security mode).
  { id: "SEC-01", key: "missing_csp" },
  { id: "SEC-02", key: "missing_frame_protection" },
  { id: "SEC-03", key: "missing_nosniff" },
  { id: "SEC-04", key: "session_cookie_js_readable" },
  { id: "SEC-05", key: "leaked_secret_js" },
  { id: "SEC-06", key: "vulnerable_jquery" },
  { id: "SEC-07", key: "insecure_form" },
  // Planted for the active checks (Phase 7).
  { id: "SEC-08", key: "idor_orders" },
  { id: "SEC-09", key: "exposed_env_file" },
  { id: "SEC-10", key: "login_no_rate_limit" },
  { id: "SEC-11", key: "cors_reflect_origin" },
] as const;

export type BugKey = (typeof BUGS)[number]["key"];
export type BugFlags = Record<BugKey, boolean>;

/** Parse a BUGS value into a flag map. Unknown entries are ignored. */
export function parseBugs(raw: string | undefined | null): BugFlags {
  const value = (raw ?? "").trim().toLowerCase();
  const all = value === "all";
  const wanted = new Set(
    value
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
  );
  const flags = {} as BugFlags;
  for (const bug of BUGS) {
    flags[bug.key] =
      all || wanted.has(bug.id.toLowerCase()) || wanted.has(bug.key);
  }
  return flags;
}

/** Server-side: is this bug switched on right now? */
export function isBugOn(key: BugKey): boolean {
  return parseBugs(process.env.BUGS)[key];
}
