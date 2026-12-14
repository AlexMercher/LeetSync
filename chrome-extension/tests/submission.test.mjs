import test from "node:test";
import assert from "node:assert/strict";
import {
  selectLatestAcceptedSubmission,
  validateSubmissionDetails,
  fetchLatestAcceptedSubmission,
} from "../content/submission.js";

test("selectLatestAcceptedSubmission picks newest Accepted matching problem", () => {
  const subs = [
    { id: "101", titleSlug: "two-sum", statusDisplay: "Wrong Answer", timestamp: 200 },
    { id: "102", titleSlug: "two-sum", statusDisplay: "Accepted", timestamp: 150 },
    { id: "103", titleSlug: "two-sum", statusDisplay: "Accepted", timestamp: 180 },
    { id: "104", titleSlug: "other-problem", statusDisplay: "Accepted", timestamp: 300 },
  ];
  const chosen = selectLatestAcceptedSubmission(subs, "two-sum");
  assert.equal(chosen.id, "103");
});

test("validateSubmissionDetails rejects problem mismatch, unaccepted status, and empty code", () => {
  const mismatch = validateSubmissionDetails(
    { code: "pass", statusCode: 10, lang: { name: "python3" }, question: { titleSlug: "three-sum" } },
    "two-sum"
  );
  assert.equal(mismatch.success, false);
  assert.equal(mismatch.errorCode, "PROBLEM_MISMATCH");

  const unaccepted = validateSubmissionDetails(
    { code: "pass", statusCode: 11, lang: { name: "python3" }, question: { titleSlug: "two-sum" } },
    "two-sum"
  );
  assert.equal(unaccepted.success, false);
  assert.equal(unaccepted.errorCode, "NOT_ACCEPTED");

  const empty = validateSubmissionDetails(
    { code: "   ", statusCode: 10, lang: { name: "python3" }, question: { titleSlug: "two-sum" } },
    "two-sum"
  );
  assert.equal(empty.success, false);
  assert.equal(empty.errorCode, "EMPTY_CODE");
});

test("fetchLatestAcceptedSubmission handles logged-out users without substituting editor code", async () => {
  const mockFetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({ data: { questionSubmissionList: null } }),
  });

  const res = await fetchLatestAcceptedSubmission("two-sum", mockFetch);
  assert.equal(res.success, false);
  assert.equal(res.errorCode, "LEETCODE_UNAUTHENTICATED");
});
