import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager } from "../storage/storage-manager.js";
import { RepositoryManager, encodeUtf8Base64 } from "../core/repository-manager.js";
import { SyncManager, JOB_STATES } from "../core/sync-manager.js";
import { emptyState, serializeState } from "../core/state-manager.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

function makeExtraction(overrides = {}) {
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
    ...overrides,
  };
}

function createGitHubMock({
  emptyRepo = false,
  existingState = emptyState(),
  existingSolutionCode = null,
  patchMode = "ok",
  hasIdentity = true,
} = {}) {
  let headSha = emptyRepo ? null : "head_sha_1";
  let commitsCreated = [];
  let refPatches = [];
  let blobCount = 0;

  const fetchImpl = async (url, init = {}) => {
    const method = (init.method || "GET").toUpperCase();
    const u = new URL(url);

    if (method === "PUT" && u.pathname.endsWith("/contents/.leetsync.json")) {
      headSha = "boot_head_1";
      hasIdentity = true;
      return { ok: true, status: 201, json: async () => ({ commit: { sha: headSha } }) };
    }

    if (method === "GET" && u.pathname.includes("/git/ref/heads/")) {
      if (!headSha) return { ok: false, status: 404, json: async () => ({ message: "Git Repository is empty." }) };
      return { ok: true, status: 200, json: async () => ({ object: { sha: headSha } }) };
    }

    if (method === "GET" && u.pathname.includes("/git/commits/")) {
      return { ok: true, status: 200, json: async () => ({ sha: headSha, tree: { sha: "tree_sha_1" } }) };
    }

    if (method === "GET" && u.pathname.includes("/contents/.leetsync.json")) {
      return hasIdentity
        ? { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"version":1,"created_by":"LeetSync"}\n'), sha: "id_sha" }) }
        : { ok: false, status: 404 };
    }

    if (method === "GET" && u.pathname.includes("/contents/.leetsync-state.json")) {
      return existingState
        ? { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64(serializeState(existingState)), sha: "state_sha" }) }
        : { ok: false, status: 404 };
    }

    if (method === "GET" && u.pathname.includes("/contents/README.md")) {
      return { ok: false, status: 404 };
    }

    if (method === "GET" && u.pathname.includes("/contents/0001-two-sum/solution.py")) {
      return existingSolutionCode !== null
        ? { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64(existingSolutionCode), sha: "sol_sha_1" }) }
        : { ok: false, status: 404 };
    }

    if (method === "GET" && u.pathname.includes("/contents/0001-two-sum/README.md")) {
      return { ok: false, status: 404 };
    }

    if (method === "POST" && u.pathname.endsWith("/git/blobs")) {
      blobCount += 1;
      return { ok: true, status: 201, json: async () => ({ sha: `blob_${blobCount}` }) };
    }

    if (method === "POST" && u.pathname.endsWith("/git/trees")) {
      return { ok: true, status: 201, json: async () => ({ sha: "new_tree_1" }) };
    }

    if (method === "POST" && u.pathname.endsWith("/git/commits")) {
      const sha = `new_commit_${commitsCreated.length + 1}`;
      commitsCreated.push({ sha, body: JSON.parse(init.body) });
      return { ok: true, status: 201, json: async () => ({ sha }) };
    }

    if (method === "PATCH" && u.pathname.includes("/git/refs/heads/")) {
      const body = JSON.parse(init.body);
      refPatches.push(body);
      assert.equal(body.force, false, "Must never force-push");

      if (patchMode === "protected") {
        return { ok: false, status: 403, json: async () => ({ message: "Protected branch update failed" }) };
      }
      if (patchMode === "conflict_once") {
        patchMode = "ok";
        headSha = "remote_moved_sha";
        return { ok: false, status: 422, json: async () => ({ message: "Update is not a fast forward" }) };
      }
      if (patchMode === "ambiguous_landed") {
        headSha = body.sha;
        throw new Error("Connection reset after ref update");
      }
      headSha = body.sha;
      return { ok: true, status: 200, json: async () => ({ object: { sha: headSha } }) };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  };

  return { fetchImpl, commitsCreated, refPatches };
}

test("SyncManager publishes atomic commit for new problem on empty repo and blocks unsupported languages", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_secret_never_commit",
    selectedRepo: { fullName: "octocat/leetsync", owner: "octocat", name: "leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

  const mock = createGitHubMock({ emptyRepo: true, hasIdentity: false });
  const repoMgr = new RepositoryManager(storage, mock.fetchImpl);
  const sync = new SyncManager({ storage, repositoryManager: repoMgr });

  const blocked = await sync.startSync({ extraction: makeExtraction({ language: "typescript", desktopSupportedLanguage: false, repositoryCompatible: false }) });
  assert.equal(blocked.success, false);
  assert.equal(blocked.errorCode, "UNSUPPORTED_SYNC_LANGUAGE");

  const startRes = await sync.startSync({ extraction: makeExtraction() });
  assert.equal(startRes.success, true);
  assert.equal(startRes.job.status, JOB_STATES.AWAITING_MANUAL_EXPLANATION);

  // Repeated toolbar click reuses active job rather than creating duplicate
  const dupClick = await sync.startSync({ extraction: makeExtraction() });
  assert.equal(dupClick.reusedExisting, true);
  assert.equal(dupClick.job.jobId, startRes.job.jobId);

  const pubRes = await sync.submitExplanation(startRes.job.jobId, {
    approach: "Use dictionary",
    timeComplexity: "O(n)",
    spaceComplexity: "O(n)",
    notes: "",
  });
  assert.equal(pubRes.success, true);
  assert.equal(pubRes.job.status, JOB_STATES.COMPLETED);
  assert.equal(mock.commitsCreated.length, 1);
  assert.equal(mock.commitsCreated[0].body.message, "LeetCode 1: Two Sum");
});

test("SyncManager handles duplicate overwrite approval, cancellation, and identical content no-op", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_valid",
    selectedRepo: { fullName: "octocat/leetsync", owner: "octocat", name: "leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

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

  // 1. Identical content -> no-op
  const noopMock = createGitHubMock({ existingState: stateWithTwoSum, existingSolutionCode: "class Solution:\n    pass\n" });
  const noopSync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, noopMock.fetchImpl) });
  const noopRes = await noopSync.startSync({ extraction: makeExtraction() });
  assert.equal(noopRes.job.status, JOB_STATES.COMPLETED);
  assert.equal(noopRes.job.result.skippedNoop, true);
  assert.equal(noopMock.commitsCreated.length, 0);

  // 2. Changed content -> requires overwrite approval; decline cancels without commit
  const diffMock = createGitHubMock({ existingState: stateWithTwoSum, existingSolutionCode: "old code" });
  const diffSync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, diffMock.fetchImpl) });
  const overwriteJob = await diffSync.startSync({ extraction: makeExtraction() });
  assert.equal(overwriteJob.job.status, JOB_STATES.AWAITING_OVERWRITE);

  const cancelled = await diffSync.confirmOverwrite(overwriteJob.job.jobId, false);
  assert.equal(cancelled.job.status, JOB_STATES.CANCELLED);
  assert.equal(diffMock.commitsCreated.length, 0);
});

test("SyncManager handles branch conflict retry, protected branch, and ambiguous ref update recovery", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_valid",
    selectedRepo: { fullName: "octocat/leetsync", owner: "octocat", name: "leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

  // Branch conflict retry succeeds on second attempt
  const conflictMock = createGitHubMock({ patchMode: "conflict_once" });
  const conflictSync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, conflictMock.fetchImpl) });
  const j1 = await conflictSync.startSync({ extraction: makeExtraction() });
  const p1 = await conflictSync.submitExplanation(j1.job.jobId, { approach: "Hash map", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(p1.success, true);
  assert.equal(conflictMock.commitsCreated.length, 2);

  // Protected branch fails cleanly
  const protMock = createGitHubMock({ patchMode: "protected" });
  const protSync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, protMock.fetchImpl) });
  const j2 = await protSync.startSync({ extraction: makeExtraction() });
  const p2 = await protSync.submitExplanation(j2.job.jobId, { approach: "Hash map", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(p2.success, false);
  assert.equal(p2.job.error.code, "PROTECTED_BRANCH");

  // Ambiguous network error after ref update verifies commit landed instead of failing/duplicating
  const ambMock = createGitHubMock({ patchMode: "ambiguous_landed" });
  const ambSync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, ambMock.fetchImpl) });
  const j3 = await ambSync.startSync({ extraction: makeExtraction() });
  const p3 = await ambSync.submitExplanation(j3.job.jobId, { approach: "Hash map", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(p3.success, true);
  assert.equal(p3.job.result.recoveredFromAmbiguousUpdate, true);
});
