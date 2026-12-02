import { test } from "node:test";
import assert from "node:assert/strict";
import { BUGS, parseBugs } from "./bugs.ts";

test("there are exactly 20 bugs with unique ids and keys", () => {
  assert.equal(BUGS.length, 20);
  assert.equal(new Set(BUGS.map((b) => b.id)).size, 20);
  assert.equal(new Set(BUGS.map((b) => b.key)).size, 20);
});

test("unset or 'none' turns every bug off", () => {
  for (const raw of [undefined, "", "none", "  NONE "]) {
    assert.ok(Object.values(parseBugs(raw)).every((on) => !on), String(raw));
  }
});

test("'all' turns every bug on", () => {
  assert.ok(Object.values(parseBugs("all")).every(Boolean));
  assert.ok(Object.values(parseBugs(" ALL ")).every(Boolean));
});

test("a list accepts ids and keys, case-insensitively", () => {
  const flags = parseBugs("BUG-03, search_slow,bug-11,unknown");
  const on = Object.entries(flags)
    .filter(([, v]) => v)
    .map(([k]) => k)
    .sort();
  assert.deepEqual(on, ["coupon_button_dead", "profile_save_500", "search_slow"]);
});
