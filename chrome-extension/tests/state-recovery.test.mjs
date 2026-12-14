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

function makeExtraction(problemNumber = 1, slug = "two-sum", title = "Two Sum", language = "python") {
  return {
    metadata: {
      problemNumber,
      problemSlug: slug,
      problemTitle: title,
      difficulty: "Easy",
      url: `https://leetcode.com/problems/${slug}/`,
      isPaidOnly: false,
      problemStatement: "Solve problem.",
      examples: [],
      constraints: [],
    },
    codeSource: "accepted_submission",
    submissionStatus: "Accepted",
    language,
    languageDisplay: "Python",
    desktopSupportedLanguage: true,
    repositoryCompatible: true,
    rawLanguage: "python3",
    sourceCode: "class Solution:\n    pass\n",
  };
}

test("Interrupted bootstrap (marker exists, no state, no solutions) recovers cleanly and resumes sync", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_valid",
    user: { login: "DarkWarrior411" },
    selectedRepo: { fullName: "DarkWarrior411/Leetcode", owner: "DarkWarrior411", name: "Leetcode", defaultBranch: "main", selectedBranch: "main" },
  });

  const blobs = [];
  const commits = [];
  const mockFetch = async (url, init = {}) => {
    const u = new URL(url);
    const m = (init.method || "GET").toUpperCase();
    if (m === "GET" && u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (m === "GET" && u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (m === "GET" && u.pathname.includes("/git/trees/")) return { ok: true, status: 200, json: async () => ({ tree: [{ path: ".leetsync.json", type: "blob", sha: "id1" }], truncated: false }) };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"version":1,"created_by":"LeetSync"}\n'), sha: "id1" }) };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync-state.json")) return { ok: false, status: 404 };
    if (m === "GET" && u.pathname.includes("/contents/README.md")) return { ok: false, status: 404 };
    if (m === "GET" && u.pathname.includes("/contents/0001-two-sum/")) return { ok: false, status: 404 };
    if (m === "POST" && u.pathname.endsWith("/git/blobs")) { blobs.push(JSON.parse(init.body)); return { ok: true, status: 201, json: async () => ({ sha: `b_${blobs.length}` }) }; }
    if (m === "POST" && u.pathname.endsWith("/git/trees")) return { ok: true, status: 201, json: async () => ({ sha: "t2" }) };
    if (m === "POST" && u.pathname.endsWith("/git/commits")) { commits.push(JSON.parse(init.body)); return { ok: true, status: 201, json: async () => ({ sha: "c2" }) }; }
    if (m === "PATCH" && u.pathname.includes("/git/refs/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "c2" } }) };
    return { ok: false, status: 404 };
  };

  const sync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, mockFetch) });
  const start = await sync.startSync({ extraction: makeExtraction() });
  assert.equal(start.success, true);
  assert.equal(start.job.status, JOB_STATES.AWAITING_STATE_INIT_APPROVAL);

  const approved = await sync.confirmStateInit(start.job.jobId, true);
  assert.equal(approved.job.status, JOB_STATES.AWAITING_MANUAL_EXPLANATION);

  const pub = await sync.submitExplanation(start.job.jobId, {
    approach: "Hash map",
    timeComplexity: "O(n)",
    spaceComplexity: "O(n)",
    notes: "",
  });
  assert.equal(pub.success, true);
  assert.equal(pub.job.status, JOB_STATES.COMPLETED);
  assert.equal(commits.length, 1);
  // 4 files: solution.py, 0001-two-sum/README.md, .leetsync-state.json, README.md (no duplicate .leetsync.json)
  assert.equal(blobs.length, 4);
});

test("Legacy repository with existing solutions and missing state reconstructs state safely and preserves counts", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    accessToken: "gho_valid",
    user: { login: "octocat" },
    selectedRepo: { fullName: "octocat/leetsync", owner: "octocat", name: "leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

  const existingReadmeMd = "# 2. Add Two Numbers\n\n![Difficulty](https://img.shields.io/badge/Difficulty-Medium-yellow)\n";
  let commitsCreated = 0;

  const mockFetch = async (url, init = {}) => {
    const u = new URL(url);
    const m = (init.method || "GET").toUpperCase();
    if (m === "GET" && u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (m === "GET" && u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (m === "GET" && u.pathname.includes("/git/trees/")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          tree: [
            { path: ".leetsync.json", type: "blob", sha: "id1" },
            { path: "0002-add-two-numbers/solution.cpp", type: "blob", sha: "s2" },
            { path: "0002-add-two-numbers/README.md", type: "blob", sha: "r2" },
          ],
          truncated: false,
        }),
      };
    }
    if (m === "GET" && u.pathname.endsWith("/commits")) return { ok: true, status: 200, json: async () => [] };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"version":1,"created_by":"LeetSync"}\n'), sha: "id1" }) };
    if (m === "GET" && u.pathname.includes("/contents/.leetsync-state.json")) return { ok: false, status: 404 };
    if (m === "GET" && u.pathname.includes("/contents/0002-add-two-numbers/README.md")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64(existingReadmeMd), sha: "r2" }) };
    if (m === "GET" && u.pathname.includes("/contents/")) return { ok: false, status: 404 };
    if (m === "POST" && u.pathname.endsWith("/git/blobs")) return { ok: true, status: 201, json: async () => ({ sha: "b1" }) };
    if (m === "POST" && u.pathname.endsWith("/git/trees")) return { ok: true, status: 201, json: async () => ({ sha: "t2" }) };
    if (m === "POST" && u.pathname.endsWith("/git/commits")) { commitsCreated += 1; return { ok: true, status: 201, json: async () => ({ sha: "c2" }) }; }
    if (m === "PATCH" && u.pathname.includes("/git/refs/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "c2" } }) };
    return { ok: false, status: 404 };
  };

  const sync = new SyncManager({ storage, repositoryManager: new RepositoryManager(storage, mockFetch) });
  const start = await sync.startSync({ extraction: makeExtraction(1, "two-sum", "Two Sum", "python") });
  assert.equal(start.job.status, JOB_STATES.AWAITING_LEGACY_RECOVERY);

  const analyzed = await sync.analyzeLegacyRecovery(start.job.jobId);
  assert.equal(analyzed.success, true);
  assert.equal(analyzed.job.recoveryPreview.safeToRecover, true);
  assert.equal(analyzed.job.recoveryPreview.proposedState.total_solved, 1);
  assert.equal(analyzed.job.recoveryPreview.proposedState.medium_count, 1);

  const confirmed = await sync.confirmLegacyRecovery(start.job.jobId, true);
  assert.equal(confirmed.job.status, JOB_STATES.AWAITING_MANUAL_EXPLANATION);

  const pub = await sync.submitExplanation(start.job.jobId, { approach: "Dict", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(pub.success, true);
  assert.equal(commitsCreated, 1);

  // Cancellation of recovery makes zero commits
  const start2 = await sync.startSync({ extraction: makeExtraction(1, "two-sum", "Two Sum", "python") });
  const cancelled = await sync.confirmLegacyRecovery(start2.job.jobId, false);
  assert.equal(cancelled.job.status, JOB_STATES.CANCELLED);
  assert.equal(commitsCreated, 1);
});

test("Network and permission errors are never misclassified as missing state files", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({ accessToken: "gho_valid" });

  const permMock = async (url) => {
    const u = new URL(url);
    if (u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (u.pathname.includes("/contents/.leetsync-state.json")) return { ok: false, status: 403 };
    return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"version":1,"created_by":"LeetSync"}\n') }) };
  };

  const res = await new RepositoryManager(storage, permMock).inspectRepositoryAtRevision({
    owner: "octocat",
    name: "leetsync",
    branch: "main",
  });
  assert.equal(res.success, false);
  assert.equal(res.repoStatus, "network_or_permission_error");
  assert.equal(res.errorCode, "PERMISSION_ERROR");
});

test("Malformed state and unsupported schema version are rejected without overwriting", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({ accessToken: "gho_valid" });

  const badJsonMock = async (url) => {
    const u = new URL(url);
    if (u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (u.pathname.includes("/contents/.leetsync-state.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64("{broken") }) };
    return { ok: false, status: 404 };
  };
  const r1 = await new RepositoryManager(storage, badJsonMock).inspectRepositoryAtRevision({ owner: "o", name: "r", branch: "main" });
  assert.equal(r1.success, false);
  assert.equal(r1.repoStatus, "malformed_state");

  const futureSchemaMock = async (url) => {
    const u = new URL(url);
    if (u.pathname.includes("/git/ref/heads/")) return { ok: true, status: 200, json: async () => ({ object: { sha: "h1" } }) };
    if (u.pathname.includes("/git/commits/")) return { ok: true, status: 200, json: async () => ({ sha: "h1", tree: { sha: "t1" } }) };
    if (u.pathname.includes("/contents/.leetsync-state.json")) return { ok: true, status: 200, json: async () => ({ encoding: "base64", content: encodeUtf8Base64('{"schema_version":99}') }) };
    return { ok: false, status: 404 };
  };
  const r2 = await new RepositoryManager(storage, futureSchemaMock).inspectRepositoryAtRevision({ owner: "o", name: "r", branch: "main" });
  assert.equal(r2.success, false);
  assert.equal(r2.repoStatus, "unsupported_schema");
});
