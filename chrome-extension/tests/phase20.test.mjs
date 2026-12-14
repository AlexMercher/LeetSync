import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager } from "../storage/storage-manager.js";
import { RepositoryManager, encodeUtf8Base64 } from "../core/repository-manager.js";
import { SyncManager, JOB_STATES, shouldAutoStartSync, isJobTargetValid } from "../core/sync-manager.js";
import { emptyState, serializeState } from "../core/state-manager.js";
import { generateProblemReadme } from "../core/readme-manager.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

function makeExtraction() {
  return {
    metadata: {
      problemNumber: 1,
      problemSlug: "two-sum",
      problemTitle: "Two Sum",
      difficulty: "Easy",
      url: "https://leetcode.com/problems/two-sum/",
      isPaidOnly: false,
      problemStatement: "Find two numbers.",
      examples: [],
      constraints: [],
    },
    codeSource: "accepted_submission",
    submissionStatus: "Accepted",
    language: "python",
    languageDisplay: "Python",
    desktopSupportedLanguage: true,
    repositoryCompatible: true,
    rawLanguage: "python3",
    sourceCode: "class Solution:\n    pass\n",
  };
}

test("shouldAutoStartSync & isJobTargetValid enforce one-click rules and stale target protection", () => {
  const auth = {
    isConnected: true,
    user: { login: "octocat" },
    selectedRepo: { fullName: "octocat/leetsync", selectedBranch: "main" },
  };
  const prefs = { codeSource: "accepted_submission" };

  assert.deepEqual(
    shouldAutoStartSync({ auth, preferences: prefs, currentJob: null, problemSlug: "two-sum" }),
    { autoStart: true, reason: "configured_one_click" }
  );

  assert.deepEqual(
    shouldAutoStartSync({ auth, preferences: { codeSource: "ask" }, currentJob: null, problemSlug: "two-sum" }),
    { autoStart: false, reason: "awaiting_code_source" }
  );

  const activeJob = {
    status: JOB_STATES.AWAITING_MANUAL_EXPLANATION,
    problemSlug: "two-sum",
    accountLogin: "octocat",
    repoFullName: "octocat/leetsync",
    branch: "main",
  };
  assert.deepEqual(
    shouldAutoStartSync({ auth, preferences: prefs, currentJob: activeJob, problemSlug: "two-sum" }),
    { autoStart: false, reason: "resume_existing_job" }
  );

  // Switching repo or account invalidates job target
  assert.equal(
    isJobTargetValid(activeJob, {
      ...auth,
      selectedRepo: { fullName: "octocat/other-repo", selectedBranch: "main" },
    }),
    false
  );
  assert.equal(
    isJobTargetValid(activeJob, {
      ...auth,
      user: { login: "otheruser" },
    }),
    false
  );
});

test("Ambiguous commit recovery verifies ancestor via Compare API and distinguishes unpublished commits", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({ accessToken: "gho_valid" });

  // Case 1: Intended commit is an ancestor of newer branch HEAD ("ahead")
  const ancestorMock = async (url, init = {}) => {
    const u = new URL(url);
    const m = (init.method || "GET").toUpperCase();
    if (m === "POST" && u.pathname.endsWith("/git/blobs")) return { ok: true, status: 201, json: async () => ({ sha: "b1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/trees")) return { ok: true, status: 201, json: async () => ({ sha: "t1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/commits")) return { ok: true, status: 201, json: async () => ({ sha: "our_commit" }) };
    if (m === "PATCH" && u.pathname.includes("/git/refs/heads/")) throw new Error("Socket hangup");
    if (m === "GET" && u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "newer_head" } }) };
    if (m === "GET" && u.pathname.includes("/compare/our_commit...newer_head")) {
      return { ok: true, status: 200, json: async () => ({ status: "ahead" }) };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const repoMgr1 = new RepositoryManager(storage, ancestorMock);
  const res1 = await repoMgr1.publishAtomicCommit({
    owner: "octocat",
    name: "leetsync",
    branch: "main",
    expectedHeadSha: "h0",
    baseTreeSha: "t0",
    files: [{ path: "a.py", content: "pass" }],
    commitMessage: "LeetCode 1: Two Sum",
  });
  assert.equal(res1.success, true);
  assert.equal(res1.recoveredFromAmbiguousUpdate, true);
  assert.equal(res1.ancestorOfHead, "newer_head");

  // Case 2: Intended commit was NOT published ("behind")
  const notPublishedMock = async (url, init = {}) => {
    const u = new URL(url);
    const m = (init.method || "GET").toUpperCase();
    if (m === "POST" && u.pathname.endsWith("/git/blobs")) return { ok: true, status: 201, json: async () => ({ sha: "b1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/trees")) return { ok: true, status: 201, json: async () => ({ sha: "t1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/commits")) return { ok: true, status: 201, json: async () => ({ sha: "our_commit" }) };
    if (m === "PATCH" && u.pathname.includes("/git/refs/heads/")) throw new Error("Socket hangup");
    if (m === "GET" && u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "other_head" } }) };
    if (m === "GET" && u.pathname.includes("/compare/our_commit...other_head")) {
      return { ok: true, status: 200, json: async () => ({ status: "behind" }) };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };
  const res2 = await new RepositoryManager(storage, notPublishedMock).publishAtomicCommit({
    owner: "octocat",
    name: "leetsync",
    branch: "main",
    expectedHeadSha: "h0",
    baseTreeSha: "t0",
    files: [{ path: "a.py", content: "pass" }],
    commitMessage: "LeetCode 1: Two Sum",
  });
  assert.equal(res2.success, false);
  assert.equal(res2.errorCode, "COMMIT_NOT_PUBLISHED");
});

test("SyncManager invalidates stale overwrite approval if remote README SHA changed and prunes drafts", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_valid",
    user: { login: "octocat" },
    selectedRepo: { fullName: "octocat/leetsync", owner: "octocat", name: "leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

  // Test draft pruning (>30 entries)
  for (let i = 1; i <= 35; i += 1) {
    await storage.saveExplanationDraft(`${i}:python`, { approach: `Approach ${i}` });
  }
  assert.equal(await storage.getExplanationDraft("1:python"), null);
  assert.ok(await storage.getExplanationDraft("35:python"));

  // Test stale README SHA invalidation on BRANCH_CONFLICT
  let readmeSha = "readme_sha_1";
  let patchCount = 0;
  const stateWithTwoSum = {
    ...emptyState(),
    total_solved: 1,
    easy_count: 1,
    language_counts: { python: 1 },
    problems: {
      "1": {
        problem_number: 1,
        problem_slug: "two-sum",
        problem_title: "Two Sum",
        difficulty: "Easy",
        languages: ["python"],
        folder_name: "0001-two-sum",
        last_synced: "2026-08-03T11:00:00Z",
        notes: "",
      },
    },
  };

  const mockFetch = async (url, init = {}) => {
    const u = new URL(url);
    const m = (init.method || "GET").toUpperCase();
    if (m === "GET" && u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (m === "GET" && u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"version":1,"created_by":"LeetSync"}\n'), sha: "id1" }) };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync-state.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64(serializeState(stateWithTwoSum)), sha: "st1" }) };
    if (m === "GET" && u.pathname.includes("/contents/README.md")) return { ok: false, status: 404 };
    if (m === "GET" && u.pathname.includes("/contents/0001-two-sum/solution.py")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64("old code"), sha: "sol_same" }) };
    if (m === "GET" && u.pathname.includes("/contents/0001-two-sum/README.md")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64("old readme"), sha: readmeSha }) };
    if (m === "POST" && u.pathname.endsWith("/git/blobs")) return { ok: true, status: 201, json: async () => ({ sha: "b1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/trees")) return { ok: true, status: 201, json: async () => ({ sha: "t2" }) };
    if (m === "POST" && u.pathname.endsWith("/git/commits")) return { ok: true, status: 201, json: async () => ({ sha: "c2" }) };
    if (m === "PATCH" && u.pathname.includes("/git/refs/heads/")) {
      patchCount += 1;
      if (patchCount === 1) {
        readmeSha = "readme_sha_2_changed_remotely";
        return { ok: false, status: 422, json: async () => ({ message: "Update is not a fast forward" }) };
      }
      return { ok: true, status: 200, json: async () => ({ object: { sha: "c2" } }) };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const sync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, mockFetch) });
  const j = await sync.startSync({ extraction: makeExtraction() });
  assert.equal(j.job.status, JOB_STATES.AWAITING_OVERWRITE);
  const approved = await sync.confirmOverwrite(j.job.jobId, true);
  assert.equal(approved.job.status, JOB_STATES.AWAITING_MANUAL_EXPLANATION);

  const sub = await sync.submitExplanation(j.job.jobId, { approach: "New approach", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(sub.job.status, JOB_STATES.AWAITING_OVERWRITE, "Must invalidate stale approval when remote README changed");
});

test("generateProblemReadme preserves unmanaged LEETSYNC:USER block", () => {
  const existing = "# 1. Two Sum\n\n<!-- LEETSYNC:USER:START -->\nMy custom benchmarks\n<!-- LEETSYNC:USER:END -->";
  const out = generateProblemReadme({
    metadata: makeExtraction().metadata,
    language: "python",
    codeSource: "accepted_submission",
    submissionStatus: "Accepted",
    explanation: { approach: "Dict", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" },
    existingReadme: existing,
  });
  assert.match(out, /My custom benchmarks/);
});
