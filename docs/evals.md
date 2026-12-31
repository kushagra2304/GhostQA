# GhostQA evals

How we measure GhostQA, what changed because of it, and what is still unmeasured.
All numbers are on BugShop (`benchmarks/bugshop`, 20 planted bugs). Raw results:
`benchmarks/results/*.jsonl`.

## Methods

| Eval | Question | LLM calls | Command |
|---|---|---|---|
| Scripted tour | Do the detectors catch every planted bug if exploration is perfect? | 0 | `python benchmarks/score.py --tour --bugs all` |
| Crawler baseline | Does the agent loop + detectors still work, with no LLM at all? | 0 | `python benchmarks/score.py --explore --model crawler --bugs all` |
| Fixed-input eval | For the *same* screens, how do configs differ in tokens, latency and decisions? | screens × configs | `python benchmarks/fixed_eval.py run` |
| Full agent run | End-to-end recall, precision and cost of the AI explorer | ~1 per step | `python benchmarks/score.py --explore --bugs all --repeat 5` |
| Agent Doctor | Where does a recorded run waste steps or tokens? | 0 | `agent-doctor analyze <run>` |

**Why the fixed-input eval.** Two full runs of an exploring agent differ for many
reasons (it clicks different things). To isolate the effect of a config change,
we capture real BugShop screens once (`fixed_eval.py capture`, no LLM: the
screenshot, element list, page summary and the agent's memory at that point), then
send the *identical* input to the model under each config. Token counts come from
the provider's usage report, not from estimates.

A decision is **useful** if it is valid JSON, targets an element that is on the
screen, is not an action the memory says was already tried there, and is not
"done". **Same choice** = same action on the same element as the baseline.

## Results

### 1. Fewer tokens per step, same decisions (fixed-input eval, 2026-12-03)

Model `nvidia/nemotron-3.5-super-vl:free` via OpenRouter, 8 BugShop screens (home,
signup, product pages, product list, cart, checkout, crashed order page), every
config on the same 8.

| Config | What changes | Input tokens / step | vs baseline | Latency | Useful | Same choice as baseline |
|---|---|---|---|---|---|---|
| baseline | Phases 1-4 agent: 1280×800 screenshot, up to 80 elements, 12 recent steps | 2,475 ± 174 | — | 2.8 s | 8/8 | — |
| small_screenshot | screenshot 640×400 | 1,735 ± 174 | **−30%** | 2.5 s | 8/8 | 8/8 |
| no_screenshot | no image, text only | 1,473 ± 174 | −40% | 3.3 s | 8/8 | 6/8 |
| compact_text | ≤40 elements (on-screen first), 6 recent steps, short page text | 2,330 ± 114 | −6% | 3.1 s | 8/8 | 8/8 |
| **lean** | small_screenshot + compact_text | **1,590 ± 114** | **−36%** | **2.3 s** | 8/8 | **8/8** |

**Decision: `lean` is now the default** (`worker/agent/config.py`). It cuts input
tokens by about a third with no change in what the agent chose on any of the 8
screens, and it is the fastest. The full screenshot alone was ~1,000 tokens per
step; at half width it is ~260. `no_screenshot` saves more but changed the choice on
2 of 8 screens, so the image stays. Trimming the text helped less than expected
(−6%) because the fixed system prompt (~3,000 characters) dominates the text part.

At the Phase 1 run's length (73 LLM calls), that is roughly 180k → 116k input
tokens per scan. On a paid model the saving is the same fraction of the input cost.

### 2. Higher precision: one problem reported once (crawler baseline)

The crawler run reported the `/help` hang twice: as "never finished loading" and
again as "slow page load (8.1 s)". The reconcile step now folds a hung page's slow
load into the hang finding (`worker/detectors/__init__.py`).

| Run (no LLM) | Recall | Precision | False alarms on clean app | Spread over 2 runs |
|---|---|---|---|---|
| Crawler, before | 10/20 (50%) | 91% (10 of 11) | 0 | 0 (deterministic) |
| Crawler, after | 10/20 (50%) | **100%** (10 of 10) | 0 | — |
| Scripted tour, after | 20/20 (100%) | 100% | 0 | — |

The crawler cannot log in or fill forms, so it can never reach 10 of the bugs
(profile, cart, checkout, forms, order page); that is the gap the AI explorer is for.

### 3. Agent Doctor on the Phase 1 live run

`agent-doctor analyze run_df048233794a` (73 LLM calls, 172,111 input tokens):

- **~2,360 input tokens per step**, growing from 1,744 to 2,280 over the first ten
  steps as the memory filled up. This is what result 1 cuts.
- "Loop with no progress" and "duplicate tool calls" (e.g. `click(element_id=9)` 5×)
  were mostly **false signals caused by GhostQA's traces**: element ids are
  renumbered on every page, so `click(9)` on the cart and on a product page are
  different actions. Traced browser actions now carry a `target` (page + element
  label, e.g. `/cart "Proceed to checkout"`), so future analyses compare real actions.
- "Prompt prefix never cached": the free NVIDIA route reported 0 cached tokens. The
  static system prompt is first in every request, so providers that cache will hit
  it; we did not measure caching on this free route.

## Regression guards in CI

On every push (`.github/workflows/ci.yml`), with no API key needed:

- Scripted tour: recall ≥ 95%, 0 false alarms on the clean app.
- Crawler baseline: recall ≥ 50%, 0 false alarms on the clean app.
- `tests/test_agent_config.py`: on the captured BugShop screens, `lean` must stay
  ≥25% smaller than baseline and keep every on-screen element.

## The AI explorer on its own

The end-to-end question: with nobody steering, how many of the 20 planted bugs does the AI run into?

```bash
python benchmarks/ai_benchmark.py            # as many runs as today's quota allows; run it again to carry on
python benchmarks/ai_benchmark.py --status   # progress
```

The plan is 5 runs with every bug on and 2 on the clean shop, each on a freshly started BugShop. On OpenRouter's
free tier (50 requests a day) a run is 40 steps, so the series takes a week; with a paid model, or after buying
$10 of credits, a run is 100 steps. Runs that break off are not counted. All finished runs are, good or bad.

<!-- ai-benchmark:start -->
No results yet: at least 3 runs with bugs and 1 clean run are needed.
<!-- ai-benchmark:end -->

## Not measured yet (honest gaps)

- **Full AI-agent recall with 5 runs per config.** The account is on OpenRouter's
  free tier (~50 model requests per day); one 100-step run needs ~100. The
  fixed-input eval was designed to fit that budget. To run the full protocol:
  `python benchmarks/ai_benchmark.py --config lean`, then the same with `--config baseline`.
- **Cheaper model for navigation.** The default model is already free; the paid
  alternative (`google/gemini-3.1-flash-lite`) was not compared.
- Fixed-input eval sample: 8 screens, 1 model, 1 call per config per screen. The
  agreement result (8/8) is strong evidence, not proof, that decisions are unchanged.
