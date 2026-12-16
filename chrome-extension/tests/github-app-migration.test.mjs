import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { StorageManager, isLegacyOAuthToken } from "../storage/storage-manager.js";
import { AuthManager } from "../core/auth-manager.js";
import { RepositoryManager } from "../core/repository-manager.js";
import { SyncManager, JOB_STATES } from "../core/sync-manager.js";
import { PRODUCTION_GITHUB_CLIENT_ID, PRODUCTION_GITHUB_APP_INSTALL_URL } from "../core/oauth-config.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.resolve(__dirname, "..");

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

test("Tracked production GitHub App config remains empty and GitHub App Device Flow sends no scope=repo", async () => {
  assert.equal(PRODUCTION_GITHUB_CLIENT_ID, "");
  assert.equal(PRODUCTION_GITHUB_APP_INSTALL_URL, "");

  const storage = new StorageManager(createMemoryStorage());
  let capturedDeviceBody = "";
  const mockFetch = async (url, init = {}) => {
    if (url.includes("/login/device/code")) {
      capturedDeviceBody = String(init.body || "");
      return {
        ok: true,
        status: 200,
        json: async () => ({
          device_code: "dev_app_1",
          user_code: "APP-1234",
          verification_uri: "https://github.com/login/device",
          expires_in: 900,
          interval: 5,
        }),
      };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const auth = new AuthManager(storage, mockFetch);
  const start = await auth.startDeviceFlow("Iv23liDevApp", "https://github.com/apps/leetsync-dev/installations/new");
  assert.equal(start.success, true);
  assert.doesNotMatch(capturedDeviceBody, /scope=/, "GitHub App Device Flow must not request broad OAuth scope=repo");
  assert.match(capturedDeviceBody, /client_id=Iv23liDevApp/);
});

test("Concurrent refreshAccessToken calls share one in-flight refresh so rotating refresh_token is never consumed twice", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.savePreferences({ githubClientId: "Iv23liDevApp" });
  await storage.saveAuth({
    authKind: "github_app",
    accessToken: "ghu_expired",
    refreshToken: "ghr_initial",
    expiresAt: Date.now() - 1000,
    refreshTokenExpiresAt: Date.now() + 3600000,
    user: { login: "octocat" },
  });

  let refreshCalls = 0;
  const auth = new AuthManager(storage, async () => {
    refreshCalls += 1;
    await new Promise((r) => setTimeout(r, 15));
    return {
      ok: true,
      status: 200,
      json: async () => ({
        access_token: "ghu_rotated_once",
        refresh_token: "ghr_rotated_once",
        expires_in: 28800,
        refresh_token_expires_in: 15897600,
      }),
    };
  });

  const [r1, r2, r3] = await Promise.all([
    auth.refreshAccessToken(),
    auth.refreshAccessToken(),
    auth.refreshAccessToken(),
  ]);
  assert.equal(refreshCalls, 1);
  assert.equal(r1.accessToken, "ghu_rotated_once");
  assert.equal(r2.accessToken, "ghu_rotated_once");
  assert.equal(r3.accessToken, "ghu_rotated_once");
});

test("Legacy broad-scope OAuth tokens trigger migration without deleting preferences or drafts", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.savePreferences({ codeSource: "editor", aiEnabled: false });
  await storage.saveExplanationDraft("1:python", { approach: "Saved draft" });
  await storage.saveAuth({
    accessToken: "gho_legacy_broad_token",
    scope: "repo",
    user: { login: "octocat" },
    selectedRepo: { owner: "octocat", name: "leetsync", fullName: "octocat/leetsync" },
  });
  await storage.saveOnboarding({ completed: true, currentStep: 5 });

  assert.equal(isLegacyOAuthToken(await storage.getAuth()), true);
  const status = await storage.getRedactedStatus();
  assert.equal(status.setupHealth.legacyMigrationRequired, true);
  assert.equal(status.setupHealth.isConfigured, false);
  assert.equal(status.preferences.codeSource, "editor");
  assert.equal((await storage.getExplanationDraft("1:python")).approach, "Saved draft");

  const authMgr = new AuthManager(storage, async () => ({ ok: true }));
  const tokenCheck = await authMgr.getValidAccessToken();
  assert.equal(tokenCheck.success, false);
  assert.equal(tokenCheck.status, "legacy_migration_required");
});

test("RepositoryManager handles missing installations and SyncManager blocks revoked repo access before commit", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.saveAuth({
    authKind: "github_app",
    accessToken: "ghu_valid",
    user: { login: "octocat" },
    selectedRepo: { installationId: 77, owner: "octocat", name: "leetsync", fullName: "octocat/leetsync", defaultBranch: "main", selectedBranch: "main" },
  });

  // 1. Missing installations
  const noInstRepoMgr = new RepositoryManager(
    storage,
    async (url) => {
      if (url.includes("/user/installations")) {
        return { ok: true, status: 200, headers: { get: () => "" }, json: async () => ({ installations: [] }) };
      }
      return { ok: false, status: 404 };
    }
  );
  const emptyList = await noInstRepoMgr.listRepositories();
  assert.equal(emptyList.success, true);
  assert.equal(emptyList.needsAppInstallation, true);

  // 2. Revoked repository access detected before publishing commit
  const revokedMock = async (url) => {
    const u = new URL(url);
    if (u.pathname.endsWith("/user/installations")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => "" },
        json: async () => ({ installations: [{ id: 77, permissions: { contents: "write" } }] }),
      };
    }
    if (u.pathname.endsWith("/user/installations/77/repositories")) {
      // octocat/leetsync was removed from the installation
      return { ok: true, status: 200, headers: { get: () => "" }, json: async () => ({ repositories: [] }) };
    }
    return { ok: false, status: 404 };
  };

  const repoMgr = new RepositoryManager(storage, revokedMock);
  const access = await repoMgr.verifyInstallationAccess("octocat", "leetsync");
  assert.equal(access.success, false);
  assert.equal(access.errorCode, "REPO_ACCESS_REVOKED");

  // Simulate an active job awaiting manual explanation when access is revoked
  await storage.saveSyncJob({
    jobId: "sync_revoked_test",
    status: JOB_STATES.AWAITING_MANUAL_EXPLANATION,
    accountLogin: "octocat",
    installationId: 77,
    repoFullName: "octocat/leetsync",
    owner: "octocat",
    repoName: "leetsync",
    branch: "main",
    problemNumber: 1,
    problemSlug: "two-sum",
    language: "python",
    codeSource: "accepted_submission",
    paths: { folderName: "0001-two-sum", solutionFilename: "solution.py", solutionPath: "0001-two-sum/solution.py", readmePath: "0001-two-sum/README.md" },
    extraction: { metadata: { problemNumber: 1, problemTitle: "Two Sum", problemSlug: "two-sum", difficulty: "Easy", url: "https://leetcode.com/problems/two-sum/" }, sourceCode: "pass", codeSource: "accepted_submission", submissionStatus: "Accepted" },
    inspection: { headSha: "h1", baseTreeSha: "t1", hasIdentityFile: true, hasStateFile: true, state: null },
  });

  const sync = new SyncManager({ storage, repositoryManager: repoMgr });
  const res = await sync.submitExplanation("sync_revoked_test", { approach: "Dict", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" });
  assert.equal(res.success, false);
  assert.equal(res.job.error.code, "REPO_ACCESS_REVOKED");
});

test("Release packager requires production config by default and injects values into staged ZIP without modifying source", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "leetsync-pkg-test-"));
  const outZip = path.join(tmpDir, "release.zip");
  const scriptPath = path.join(extRoot, "scripts", "package-release.py");

  // Missing production config fails when --allow-unconfigured is not passed
  assert.throws(() => {
    execFileSync("python", [scriptPath, "--out", outZip], { stdio: "pipe" });
  });

  // Valid production injection succeeds and leaves tracked oauth-config.js unchanged
  execFileSync(
    "python",
    [
      scriptPath,
      "--client-id",
      "Iv23liTestProdId",
      "--install-url",
      "https://github.com/apps/leetsync/installations/new",
      "--out",
      outZip,
    ],
    { stdio: "pipe" }
  );

  assert.ok(fs.existsSync(outZip));
  const trackedSource = fs.readFileSync(path.join(extRoot, "core", "oauth-config.js"), "utf8");
  assert.match(trackedSource, /PRODUCTION_GITHUB_CLIENT_ID = ""/);
  fs.rmSync(tmpDir, { recursive: true, force: true });
});
