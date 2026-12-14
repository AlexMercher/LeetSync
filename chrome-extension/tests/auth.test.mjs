import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager } from "../storage/storage-manager.js";
import { AuthManager } from "../core/auth-manager.js";
import { resolveGitHubClientId } from "../core/oauth-config.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

test("resolveGitHubClientId handles unconfigured and development override modes", () => {
  assert.equal(resolveGitHubClientId("").mode, "unconfigured");
  const dev = resolveGitHubClientId("Ov23liDevOverride");
  assert.equal(dev.mode, "development_override");
  assert.equal(dev.clientId, "Ov23liDevOverride");
});

test("AuthManager handles pending, slow_down, service-worker suspension, denial, expiration, and revocation", async () => {
  const rawStorage = createMemoryStorage();
  const storage = new StorageManager(rawStorage);
  const missing = await new AuthManager(storage, async () => ({})).startDeviceFlow("");
  assert.equal(missing.success, false);
  assert.equal(missing.errorCode, "MISSING_CLIENT_ID");

  let tokenPollCount = 0;
  const mockFetch = async (url) => {
    if (url.includes("/login/device/code")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          device_code: "dev_123",
          user_code: "ABCD-1234",
          verification_uri: "https://github.com/login/device",
          expires_in: 900,
          interval: 5,
        }),
      };
    }
    if (url.includes("/login/oauth/access_token")) {
      tokenPollCount += 1;
      if (tokenPollCount === 1) {
        return { ok: true, status: 200, json: async () => ({ error: "authorization_pending" }) };
      }
      if (tokenPollCount === 2) {
        return { ok: true, status: 200, json: async () => ({ error: "slow_down" }) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ access_token: "gho_test_token", token_type: "bearer", scope: "repo" }),
      };
    }
    if (url.endsWith("/user")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => "repo" },
        json: async () => ({ login: "octocat", id: 1, name: "Octo" }),
      };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const auth = new AuthManager(storage, mockFetch);
  const start = await auth.startDeviceFlow("Ov23liTestClient");
  assert.equal(start.success, true);
  assert.equal(start.userCode, "ABCD-1234");
  assert.equal(start.mode, "development_override");

  // 1st poll: authorization_pending
  const pending = await auth.pollDeviceFlow();
  assert.equal(pending.success, false);
  assert.equal(pending.status, "authorization_pending");

  // 2nd poll: slow_down increases interval by +5s
  const slowDown = await auth.pollDeviceFlow();
  assert.equal(slowDown.success, false);
  assert.equal(slowDown.status, "slow_down");
  assert.equal(slowDown.interval, 10);

  // Simulate service worker suspension: brand new StorageManager + AuthManager instance
  const resumedAuth = new AuthManager(new StorageManager(rawStorage), mockFetch);
  const poll = await resumedAuth.pollDeviceFlow();
  assert.equal(poll.success, true);
  assert.equal(poll.user.login, "octocat");

  // Simulate token revocation (401)
  const revokedAuth = new AuthManager(storage, async () => ({ ok: false, status: 401, json: async () => ({}) }));
  const validation = await revokedAuth.validateStoredToken();
  assert.equal(validation.success, false);
  assert.equal(validation.status, "revoked_or_expired");
  assert.equal((await storage.getAuth()).accessToken, "");

  // Denied authorization clears deviceFlow
  await storage.saveAuth({
    deviceFlow: { clientId: "Ov23liTestClient", deviceCode: "d2", userCode: "WXYZ", expiresAt: Date.now() + 60000, interval: 5 },
  });
  const deniedAuth = new AuthManager(storage, async () => ({
    ok: true,
    status: 200,
    json: async () => ({ error: "access_denied" }),
  }));
  const denied = await deniedAuth.pollDeviceFlow();
  assert.equal(denied.success, false);
  assert.equal(denied.status, "access_denied");
  assert.equal((await storage.getAuth()).deviceFlow, null);

  // Expired token clears deviceFlow
  await storage.saveAuth({
    deviceFlow: { clientId: "Ov23liTestClient", deviceCode: "d3", userCode: "EXPD", expiresAt: Date.now() - 1000, interval: 5 },
  });
  const expired = await deniedAuth.pollDeviceFlow();
  assert.equal(expired.success, false);
  assert.equal(expired.status, "expired_token");
  assert.equal((await storage.getAuth()).deviceFlow, null);
});

test("AuthManager refreshes expiring OAuth access token and clears auth when refresh fails", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.savePreferences({ githubClientId: "Ov23liRefreshClient" });
  await storage.saveAuth({
    accessToken: "ghu_old_expiring",
    refreshToken: "ghr_valid_refresh",
    expiresAt: Date.now() - 5000, // already expired
    refreshTokenExpiresAt: Date.now() + 3600000,
    user: { login: "octocat" },
  });

  const refreshFetch = async (url, init = {}) => {
    if (url.includes("/login/oauth/access_token")) {
      assert.match(String(init.body), /grant_type=refresh_token/);
      assert.match(String(init.body), /refresh_token=ghr_valid_refresh/);
      return {
        ok: true,
        status: 200,
        json: async () => ({
          access_token: "ghu_new_refreshed",
          refresh_token: "ghr_new_refresh",
          expires_in: 28800,
          refresh_token_expires_in: 15811200,
          token_type: "bearer",
        }),
      };
    }
    if (url.endsWith("/user")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => "repo" },
        json: async () => ({ login: "octocat", id: 1, name: "Octo" }),
      };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const auth = new AuthManager(storage, refreshFetch);
  const res = await auth.validateStoredToken();
  assert.equal(res.success, true);
  assert.equal((await storage.getAuth()).accessToken, "ghu_new_refreshed");

  // If refresh fails, clears auth and signals reauthentication_required
  await storage.saveAuth({ expiresAt: Date.now() - 1000 });
  const failingRefresh = new AuthManager(storage, async () => ({
    ok: true,
    status: 200,
    json: async () => ({ error: "bad_refresh_token" }),
  }));
  const failRes = await failingRefresh.validateStoredToken();
  assert.equal(failRes.success, false);
  assert.equal(failRes.status, "reauthentication_required");
  assert.equal((await storage.getAuth()).accessToken, "");
});
