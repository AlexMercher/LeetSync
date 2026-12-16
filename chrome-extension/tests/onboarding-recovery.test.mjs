import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager, evaluateSetupHealth } from "../storage/storage-manager.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? { [k]: structuredClone(map.get(k)) } : {}; },
    async set(obj) { for (const [k, v] of Object.entries(obj)) map.set(k, structuredClone(v)); },
    async remove(k) { map.delete(k); },
  };
}

test("evaluateSetupHealth detects invalid completed onboarding and preserves existing settings", async () => {
  const storage = new StorageManager(createMemoryStorage());
  await storage.savePreferences({ codeSource: "editor", aiEnabled: false });
  await storage.saveOnboarding({ completed: true, currentStep: 5 });

  const status = await storage.getRedactedStatus();
  assert.equal(status.setupHealth.isConfigured, false);
  assert.equal(status.setupHealth.onboardingNeedsRepair, true);
  assert.equal(status.setupHealth.recommendedStep, 1);
  assert.deepEqual(status.setupHealth.missingItems, ["GitHub App authentication", "Authorized GitHub App repository"]);
  assert.equal(status.preferences.codeSource, "editor");

  // After GitHub App auth, recommendedStep advances to 2 (Repository)
  await storage.saveAuth({ authKind: "github_app", accessToken: "ghu_valid", user: { login: "octocat" } });
  const status2 = await storage.getRedactedStatus();
  assert.equal(status2.setupHealth.recommendedStep, 2);
  assert.equal(status2.setupHealth.onboardingNeedsRepair, true);

  // After repository selection with installationId, setupHealth becomes configured (AI still optional/disabled)
  await storage.saveAuth({
    selectedRepo: { installationId: 1, owner: "octocat", name: "leetsync", fullName: "octocat/leetsync" },
  });
  const status3 = await storage.getRedactedStatus();
  assert.equal(status3.setupHealth.isConfigured, true);
  assert.equal(status3.setupHealth.onboardingNeedsRepair, false);
  assert.equal(status3.ai.enabled, false);
});
