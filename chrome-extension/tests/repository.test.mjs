import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager } from "../storage/storage-manager.js";
import { RepositoryManager } from "../core/repository-manager.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

test("RepositoryManager lists paginated installation repos, detects LeetSync markers, and persists selection", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({ authKind: "github_app", accessToken: "ghu_valid" });

  const mockFetch = async (url) => {
    const parsedUrl = new URL(url);
    if (parsedUrl.pathname.endsWith("/user/installations")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => "" },
        json: async () => ({
          installations: [
            { id: 99, account: { login: "octocat", type: "User" }, repository_selection: "selected", permissions: { contents: "write", metadata: "read" } },
          ],
        }),
      };
    }
    if (parsedUrl.pathname.endsWith("/user/installations/99/repositories") && parsedUrl.searchParams.get("page") === "1") {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '<https://api.github.com/user/installations/99/repositories?page=2>; rel="next"' },
        json: async () => ({
          repositories: [
            { id: 1, full_name: "octocat/repo-1", owner: { login: "octocat" }, name: "repo-1", private: true, default_branch: "main" },
          ],
        }),
      };
    }
    if (parsedUrl.pathname.endsWith("/user/installations/99/repositories") && parsedUrl.searchParams.get("page") === "2") {
      return {
        ok: true,
        status: 200,
        headers: { get: () => "" },
        json: async () => ({
          repositories: [
            { id: 2, full_name: "octocat/leetsync", owner: { login: "octocat" }, name: "leetsync", private: false, default_branch: "main" },
          ],
        }),
      };
    }
    if (parsedUrl.pathname.endsWith("/repos/octocat/leetsync")) {
      return { ok: true, status: 200, json: async () => ({ default_branch: "main" }) };
    }
    if (url.includes("contents/.leetsync.json")) {
      return { ok: true, status: 200 };
    }
    if (url.includes("contents/.leetsync-state.json")) {
      return { ok: false, status: 404 };
    }
    return { ok: false, status: 404 };
  };

  const repoMgr = new RepositoryManager(storage, mockFetch);
  const listRes = await repoMgr.listRepositories({ perPage: 1 });
  assert.equal(listRes.success, true);
  assert.equal(listRes.repos.length, 2);
  assert.equal(listRes.repos[0].installationId, 99);

  const detectRes = await repoMgr.detectLeetSyncRepository("octocat", "leetsync");
  assert.equal(detectRes.success, true);
  assert.equal(detectRes.isLeetSyncRepo, true);

  const selRes = await repoMgr.selectRepository({
    installationId: 99,
    owner: "octocat",
    name: "leetsync",
    defaultBranch: "main",
    isLeetSyncRepo: true,
  });
  assert.equal(selRes.success, true);
  assert.equal((await storage.getAuth()).selectedRepo.fullName, "octocat/leetsync");
  assert.equal((await storage.getAuth()).selectedRepo.installationId, 99);

  // Read-only repo (canPush: false) is rejected
  const readOnly = await repoMgr.selectRepository({
    owner: "octocat",
    name: "readonly",
    canPush: false,
  });
  assert.equal(readOnly.success, false);
  assert.equal(readOnly.errorCode, "INSUFFICIENT_REPO_PERMISSIONS");

  // Unauthenticated repo listing and selection are rejected
  await storage.clearAuth();
  const unauthList = await repoMgr.listRepositories();
  assert.equal(unauthList.success, false);
  const unauthSel = await repoMgr.selectRepository({ owner: "octocat", name: "leetsync" });
  assert.equal(unauthSel.success, false);
  assert.equal(unauthSel.errorCode, "UNAUTHENTICATED");
});
