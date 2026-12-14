import test from "node:test";
import assert from "node:assert/strict";
import { parseLeetCodeProblemUrl, buildCanonicalProblemUrl } from "../utils/url-parser.js";

test("parseLeetCodeProblemUrl accepts valid LeetCode problem URLs", () => {
  const res1 = parseLeetCodeProblemUrl("https://leetcode.com/problems/two-sum/");
  assert.equal(res1.valid, true);
  assert.equal(res1.slug, "two-sum");
  assert.equal(res1.canonicalUrl, "https://leetcode.com/problems/two-sum/");

  const res2 = parseLeetCodeProblemUrl("https://www.leetcode.com/problems/add-two-numbers/submissions/12345/");
  assert.equal(res2.valid, true);
  assert.equal(res2.slug, "add-two-numbers");
  assert.equal(res2.subpage, "submissions");
});

test("parseLeetCodeProblemUrl rejects spoofed hostnames and non-problem URLs", () => {
  assert.equal(parseLeetCodeProblemUrl("https://not-leetcode.com/problems/two-sum/").valid, false);
  assert.equal(parseLeetCodeProblemUrl("https://leetcode.com/explore/").valid, false);
  assert.equal(parseLeetCodeProblemUrl("javascript:alert(1)").valid, false);
  assert.equal(buildCanonicalProblemUrl("Two-Sum"), "https://leetcode.com/problems/two-sum/");
});
