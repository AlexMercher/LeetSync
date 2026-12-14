import test from "node:test";
import assert from "node:assert/strict";
import { MetadataManager, normalizeProblemMetadata } from "../core/metadata-manager.js";

test("normalizeProblemMetadata normalizes GraphQL question payload and handles paid-only questions", () => {
  const ok = normalizeProblemMetadata({
    questionFrontendId: "1",
    title: "Two Sum",
    titleSlug: "two-sum",
    difficulty: "Easy",
    isPaidOnly: false,
    content: "<p>Given an array of integers.</p><p><strong>Example 1:</strong></p><pre>Input: nums = [2,7,11,15]</pre><p><strong>Constraints:</strong></p><ul><li>2 &lt;= nums.length</li></ul>",
  });

  assert.equal(ok.success, true);
  assert.equal(ok.metadata.problemNumber, 1);
  assert.equal(ok.metadata.url, "https://leetcode.com/problems/two-sum/");
  assert.match(ok.metadata.problemStatement, /Given an array/);
  assert.equal(ok.metadata.examples.length, 1);
  assert.equal(ok.metadata.constraints.length, 1);

  const paid = normalizeProblemMetadata({
    questionFrontendId: "157",
    title: "Read N Characters Given Read4",
    titleSlug: "read-n-characters-given-read4",
    difficulty: "Easy",
    isPaidOnly: true,
    content: "<p>Should not be redistributed</p>",
  });
  assert.equal(paid.success, true);
  assert.equal(paid.metadata.isPaidOnly, true);
  assert.equal(paid.metadata.problemStatement, "");
});

test("MetadataManager handles GraphQL errors gracefully", async () => {
  const mockFetch = async () => ({
    ok: true,
    json: async () => ({ errors: [{ message: "Rate limited" }] }),
  });
  const mgr = new MetadataManager(mockFetch);
  const res = await mgr.fetchByUrlOrSlug("two-sum");
  assert.equal(res.success, false);
  assert.equal(res.errorCode, "GRAPHQL_ERROR");
});
