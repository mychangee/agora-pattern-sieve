import test from "node:test";
import assert from "node:assert/strict";
import { esc } from "../../src/pattern_sieve/static/dom.js";
import { artifactUrl } from "../../src/pattern_sieve/static/artifacts.js";
import { formatProgress } from "../../src/pattern_sieve/static/jobs.js";
import { parseHash } from "../../src/pattern_sieve/static/router.js";

test("esc encodes html and quote characters", () => {
  assert.equal(esc(`<img src=x onerror="alert('x')">&`), "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt;&amp;");
  assert.equal(esc(null), "");
});

test("artifactUrl encodes id and name", () => {
  assert.equal(artifactUrl({ id: "abc", name: "prompts/01/a b.txt" }), "/api/artifacts/abc/prompts%2F01%2Fa%20b.txt");
});

test("formatProgress handles bytes and images", () => {
  assert.equal(formatProgress({ progress_unit: "bytes", done: 1_500_000, total: 3_000_000 }), "1.5MB / 3.0MB");
  assert.equal(formatProgress({ done: 2, total: 5 }), "2/5");
});

test("parseHash reads route and query", () => {
  globalThis.location = { hash: "#/scan?filter=unlabeled&query=a%20b" };
  const parsed = parseHash();
  assert.equal(parsed.name, "scan");
  assert.equal(parsed.params.filter, "unlabeled");
  assert.equal(parsed.params.query, "a b");
});
