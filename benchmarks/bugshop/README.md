# BugShop

A small Next.js store with **20 planted bugs** that can be switched on and off.
It is the test target GhostQA is measured against: because we know exactly
which bugs exist, we can compute recall, precision and false alarms.

Pages: home, product list (with filters), product page, search, cart, checkout
(fake: no payment), order history, order detail, profile, log in, sign up,
shipping policy, size guide, help.

## Run it

```bash
npm install
npm run build
BUGS=none npm start          # clean app
BUGS=all  npm start          # every bug on
BUGS=BUG-03,search_slow npm start   # a chosen list (ids or keys)
```

Or with Docker, from the repo root: `BUGS=all docker compose -f infra/docker-compose.yml up -d bugshop`.

The flag is read **per request at runtime**, so one build (or one Docker image)
serves every setting. Data is kept in memory and resets on restart.

Test accounts: `alice@bugshop.test` / `password123` and
`bob@bugshop.test` / `password123` (each has one past order).
Valid coupon codes: `SAVE10`, `WELCOME15`.

## The planted bugs

Full details (trigger, signal, scoring hints) are in [`answer_key.yaml`](answer_key.yaml).

| ID | Detector | Where | Bug |
|----|----------|-------|-----|
| BUG-01 | console_error | `/` | Uncaught TypeError from a missing analytics object |
| BUG-02 | console_error | `/products/3` | `console.error` when product specs fail to parse |
| BUG-03 | failed_request | `/profile` | Saving the profile returns 500 |
| BUG-04 | failed_request | `/cart` | Recommendations fetched from a misspelled URL (404) |
| BUG-05 | failed_request | `/products/[id]` | Reviews API returns 500 |
| BUG-06 | broken_link | footer | "Shipping policy" goes to a 404 |
| BUG-07 | broken_link | apparel product pages | "Size guide" goes to a 404 |
| BUG-08 | broken_link | `/` | "View all deals" goes to a 404 |
| BUG-09 | broken_image | `/products/2` | Product image file missing |
| BUG-10 | broken_image | `/` | Hero banner image missing |
| BUG-11 | dead_button | `/checkout` | Coupon "Apply" does nothing |
| BUG-12 | dead_button | `/products/[id]` | "Add to wishlist" does nothing |
| BUG-13 | page_crash | `/orders/[id]` | Order page crashes while rendering |
| BUG-14 | page_crash | `/help` | Help page hangs for 45s |
| BUG-15 | form_problem | `/signup` | Accepts `abc` as an email |
| BUG-16 | form_problem | footer | Newsletter rejects valid emails |
| BUG-17 | form_problem | `/cart` | Negative quantity accepted, total goes negative |
| BUG-18 | mobile_layout | `/checkout` | Order summary overflows at 375px |
| BUG-19 | mobile_layout | `/products` | Product grid overflows at 375px |
| BUG-20 | slow_page | `/search` | Every search takes ~6s |

Every bug is written next to a `// BUG-xx` comment in the code, so it is easy to find.

## Verify the answer key

`verify_bugs.py` follows each bug's trigger in a real browser (Playwright) and
checks for its signal. It also sweeps all 22 pages of the clean app at 375px
for console errors, 4xx/5xx responses, broken images and sideways scroll.

```bash
# from the repo root, with BugShop running twice
python benchmarks/bugshop/verify_bugs.py --base-url http://localhost:3000 --expect all
python benchmarks/bugshop/verify_bugs.py --base-url http://localhost:3001 --expect none
```

CI runs both on every push.
