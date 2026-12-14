import test from "node:test";
import assert from "node:assert/strict";
import { StorageManager, STORAGE_KEYS } from "../storage/storage-manager.js";

function createMockStorage() {
  const store = new Map();
  return {
    async get(key) {
      if (typeof key === "string") {
        return store.has(key) ? { [key]: structuredClone(store.get(key)) } : {};
      }
      return {};
    },
    async set(obj) {
      for (const [k, v] of Object.entries(obj)) {
        store.set(k, structuredClone(v));
      }
    },
    async remove(key) {
      store.delete(key);
    },
    _raw: store,
  };
}

test("StorageManager separates preferences, auth, AI credentials, cache, and onboarding", async () => {
  const mock = createMockStorage();
  const storage = new StorageManager(mock);

  const defaultPrefs = await storage.getPreferences();
  assert.equal(defaultPrefs.aiEnabled, false);
  assert.equal(defaultPrefs.codeSource, "accepted_submission");

  await storage.saveAuth({ accessToken: "gho_secret_token", user: { login: "octocat" } });
  await storage.saveAiCredentials("openai", "sk-secret-key");
  await storage.saveExtractionCache({ problemNumber: 1 });
  await storage.saveOnboarding({ completed: true, currentStep: 5 });

  assert.ok(mock._raw.has(STORAGE_KEYS.AUTH));
  assert.ok(mock._raw.has(STORAGE_KEYS.AI_CREDENTIALS));
  assert.ok(mock._raw.has(STORAGE_KEYS.EXTRACTION_CACHE));
  assert.ok(mock._raw.has(STORAGE_KEYS.ONBOARDING));

  // Redacted status must never expose raw tokens or AI keys
  const status = await storage.getRedactedStatus();
  const serialized = JSON.stringify(status);
  assert.doesNotMatch(serialized, /gho_secret_token/);
  assert.doesNotMatch(serialized, /sk-secret-key/);
  assert.equal(status.auth.isConnected, true);
  assert.equal(status.ai.hasApiKey, true);

  await storage.clearAiCredentials();
  const afterClear = await storage.getRedactedStatus();
  assert.equal(afterClear.ai.hasApiKey, false);
});
