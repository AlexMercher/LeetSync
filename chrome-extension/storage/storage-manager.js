/**
 * @fileoverview Centralized local storage manager for LeetSync Chrome Extension.
 *
 * SECURITY NOTICE:
 * chrome.storage.local is NOT an encrypted credential vault. Values are stored
 * on disk inside the user's Chrome profile directory. Access is restricted to
 * trusted extension contexts (service worker, popup, options, onboarding) and
 * MUST NEVER be exposed to content scripts, page scripts, git repositories,
 * diagnostic exports, or logs.
 */

export const STORAGE_KEYS = Object.freeze({
  PREFERENCES: "leetsync_preferences",
  AUTH: "leetsync_auth",
  AI_CREDENTIALS: "leetsync_ai_credentials",
  EXTRACTION_CACHE: "leetsync_extraction_cache",
  ONBOARDING: "leetsync_onboarding",
  SYNC_JOB: "leetsync_sync_job",
  EXPLANATION_DRAFTS: "leetsync_explanation_drafts",
});

export const DEFAULT_PREFERENCES = Object.freeze({
  codeSource: "accepted_submission", // "accepted_submission" | "editor" | "ask"
  explanationMode: "manual", // "manual" | "ai_optional"
  reviewAiBeforePush: true,
  aiEnabled: false, // Disabled by default
  aiProvider: "",
  aiModel: "",
  githubClientId: "",
  githubInstallUrl: "",
  theme: "dark", // "dark" | "light"
});

export const DEFAULT_AUTH = Object.freeze({
  authKind: "", // "github_app" | "legacy_oauth" | ""
  accessToken: "",
  refreshToken: "",
  expiresAt: 0,
  refreshTokenExpiresAt: 0,
  tokenType: "bearer",
  scope: "",
  user: null,
  selectedRepo: null,
  deviceFlow: null,
  validatedAt: "",
});

export const DEFAULT_AI_CREDENTIALS = Object.freeze({
  apiKey: "",
  provider: "",
  updatedAt: "",
});

export const DEFAULT_ONBOARDING = Object.freeze({
  completed: false,
  currentStep: 1,
  completedAt: "",
});

function defaultLocalArea() {
  if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
    return chrome.storage.local;
  }
  throw new Error("chrome.storage.local is unavailable in this environment.");
}

export class StorageManager {
  /**
   * @param {{ get: Function, set: Function, remove: Function }} [storageArea]
   */
  constructor(storageArea = null) {
    this._storage = storageArea;
  }

  _area() {
    return this._storage || defaultLocalArea();
  }

  async _getKey(key, fallback) {
    const result = await this._area().get(key);
    const value = result ? result[key] : undefined;
    if (!value || typeof value !== "object") {
      return structuredClone(fallback);
    }
    return { ...structuredClone(fallback), ...value };
  }

  async _setKey(key, value) {
    await this._area().set({ [key]: value });
  }

  // ── Non-sensitive Preferences ───────────────────────────────────────────────

  async getPreferences() {
    return this._getKey(STORAGE_KEYS.PREFERENCES, DEFAULT_PREFERENCES);
  }

  async savePreferences(partial) {
    const current = await this.getPreferences();
    const next = {
      ...current,
      ...(partial && typeof partial === "object" ? partial : {}),
    };
    // Enforce valid enums
    if (!["accepted_submission", "editor", "ask"].includes(next.codeSource)) {
      next.codeSource = DEFAULT_PREFERENCES.codeSource;
    }
    if (!["manual", "ai_optional"].includes(next.explanationMode)) {
      next.explanationMode = DEFAULT_PREFERENCES.explanationMode;
    }
    next.aiEnabled = Boolean(next.aiEnabled);
    next.reviewAiBeforePush = Boolean(next.reviewAiBeforePush);
    await this._setKey(STORAGE_KEYS.PREFERENCES, next);
    return next;
  }

  // ── Authentication Credentials ──────────────────────────────────────────────

  async getAuth() {
    return this._getKey(STORAGE_KEYS.AUTH, DEFAULT_AUTH);
  }

  async saveAuth(partial) {
    const current = await this.getAuth();
    const next = {
      ...current,
      ...(partial && typeof partial === "object" ? partial : {}),
    };
    await this._setKey(STORAGE_KEYS.AUTH, next);
    return next;
  }

  async clearAuth() {
    await this._area().remove(STORAGE_KEYS.AUTH);
    return structuredClone(DEFAULT_AUTH);
  }

  // ── AI Credentials (BYOK, local-only, never synced) ─────────────────────────

  async getAiCredentials() {
    return this._getKey(STORAGE_KEYS.AI_CREDENTIALS, DEFAULT_AI_CREDENTIALS);
  }

  async saveAiCredentials(provider, apiKey) {
    const trimmedKey = typeof apiKey === "string" ? apiKey.trim() : "";
    const cleanProvider = typeof provider === "string" ? provider.trim().toLowerCase() : "";
    const next = {
      provider: cleanProvider,
      apiKey: trimmedKey,
      updatedAt: new Date().toISOString(),
    };
    await this._setKey(STORAGE_KEYS.AI_CREDENTIALS, next);
    return { hasApiKey: Boolean(trimmedKey), provider: cleanProvider };
  }

  async clearAiCredentials() {
    await this._area().remove(STORAGE_KEYS.AI_CREDENTIALS);
    return { hasApiKey: false, provider: "" };
  }

  // ── Temporary Extraction Cache ──────────────────────────────────────────────

  async getExtractionCache() {
    const result = await this._area().get(STORAGE_KEYS.EXTRACTION_CACHE);
    return result ? result[STORAGE_KEYS.EXTRACTION_CACHE] || null : null;
  }

  async saveExtractionCache(extraction) {
    const payload = {
      extraction,
      cachedAt: new Date().toISOString(),
    };
    await this._setKey(STORAGE_KEYS.EXTRACTION_CACHE, payload);
    return payload;
  }

  async clearExtractionCache() {
    await this._area().remove(STORAGE_KEYS.EXTRACTION_CACHE);
  }

  // ── Onboarding State ────────────────────────────────────────────────────────

  async getOnboarding() {
    return this._getKey(STORAGE_KEYS.ONBOARDING, DEFAULT_ONBOARDING);
  }

  async saveOnboarding(partial) {
    const current = await this.getOnboarding();
    const next = {
      ...current,
      ...(partial && typeof partial === "object" ? partial : {}),
    };
    await this._setKey(STORAGE_KEYS.ONBOARDING, next);
    return next;
  }

  // ── Sync Job & Explanation Drafts (MV3 Suspension Recovery) ─────────────────

  async getSyncJob() {
    const result = await this._area().get(STORAGE_KEYS.SYNC_JOB);
    return result ? result[STORAGE_KEYS.SYNC_JOB] || null : null;
  }

  async saveSyncJob(job) {
    await this._setKey(STORAGE_KEYS.SYNC_JOB, job);
    return job;
  }

  async clearSyncJob() {
    await this._area().remove(STORAGE_KEYS.SYNC_JOB);
  }

  async getExplanationDraft(draftKey) {
    const result = await this._area().get(STORAGE_KEYS.EXPLANATION_DRAFTS);
    const map = result ? result[STORAGE_KEYS.EXPLANATION_DRAFTS] || {} : {};
    return map[draftKey] || null;
  }

  async saveExplanationDraft(draftKey, draft) {
    const result = await this._area().get(STORAGE_KEYS.EXPLANATION_DRAFTS);
    const map = result ? { ...(result[STORAGE_KEYS.EXPLANATION_DRAFTS] || {}) } : {};
    map[draftKey] = {
      approach: String(draft?.approach || ""),
      timeComplexity: String(draft?.timeComplexity || ""),
      spaceComplexity: String(draft?.spaceComplexity || ""),
      notes: String(draft?.notes || ""),
      updatedAt: new Date().toISOString(),
    };
    // Prune stale drafts (> 30 days or > 30 entries) to prevent unbounded growth
    const cutoff = Date.now() - 30 * 24 * 60 * 60 * 1000;
    const entries = Object.entries(map)
      .filter(([, v]) => !v?.updatedAt || Date.parse(v.updatedAt) >= cutoff)
      .sort((a, b) => String(b[1]?.updatedAt || "").localeCompare(String(a[1]?.updatedAt || "")))
      .slice(0, 30);
    await this._setKey(STORAGE_KEYS.EXPLANATION_DRAFTS, Object.fromEntries(entries));
    return map[draftKey];
  }

  async clearExplanationDraft(draftKey) {
    const result = await this._area().get(STORAGE_KEYS.EXPLANATION_DRAFTS);
    const map = result ? { ...(result[STORAGE_KEYS.EXPLANATION_DRAFTS] || {}) } : {};
    delete map[draftKey];
    await this._setKey(STORAGE_KEYS.EXPLANATION_DRAFTS, map);
  }

  // ── Redacted Status Snapshot (safe for UI rendering) ────────────────────────

  async getRedactedStatus() {
    const [prefs, auth, aiCreds, onboarding, extractionCache, syncJob] = await Promise.all([
      this.getPreferences(),
      this.getAuth(),
      this.getAiCredentials(),
      this.getOnboarding(),
      this.getExtractionCache(),
      this.getSyncJob(),
    ]);

    return {
      preferences: prefs,
      auth: {
        isConnected: Boolean(auth.accessToken),
        user: auth.user,
        scope: auth.scope,
        selectedRepo: auth.selectedRepo,
        deviceFlow: auth.deviceFlow
          ? {
              userCode: auth.deviceFlow.userCode,
              verificationUri: auth.deviceFlow.verificationUri,
              expiresAt: auth.deviceFlow.expiresAt,
              interval: auth.deviceFlow.interval,
            }
          : null,
        validatedAt: auth.validatedAt,
      },
      ai: {
        enabled: prefs.aiEnabled,
        provider: prefs.aiProvider,
        model: prefs.aiModel,
        hasApiKey: Boolean(aiCreds.apiKey),
        keyProvider: aiCreds.provider,
      },
      onboarding,
      extractionCache,
      syncJob,
      setupHealth: evaluateSetupHealth({ preferences: prefs, auth, onboarding }),
    };
  }
}

export function isLegacyOAuthToken(auth) {
  if (!auth || !auth.accessToken) return false;
  if (auth.authKind === "github_app") return false;
  if (auth.authKind === "legacy_oauth") return true;
  if (String(auth.accessToken).startsWith("gho_")) return true;
  if (Boolean(auth.scope) && !auth.refreshToken) return true;
  return false;
}

/**
 * Evaluates whether mandatory configuration (GitHub App auth, selected repository
 * with installationId, and valid code source) is complete, and detects legacy OAuth
 * or invalid persisted onboarding state.
 */
export function evaluateSetupHealth({ preferences, auth, onboarding }) {
  const legacyMigrationRequired = isLegacyOAuthToken(auth);
  const hasGitHubAuth = Boolean(auth?.accessToken && auth?.user?.login) && !legacyMigrationRequired;
  const hasSelectedRepo = Boolean(
    auth?.selectedRepo?.owner &&
      auth?.selectedRepo?.name &&
      (auth?.selectedRepo?.installationId || auth?.selectedRepo?.installationId === 0)
  ) && !legacyMigrationRequired;
  const hasCodeSource = ["accepted_submission", "editor", "ask"].includes(preferences?.codeSource);

  const missingItems = [];
  if (legacyMigrationRequired) {
    missingItems.push("GitHub App migration (re-authenticate with repository-scoped GitHub App)");
  } else if (!hasGitHubAuth) {
    missingItems.push("GitHub App authentication");
  }
  if (!hasSelectedRepo) missingItems.push("Authorized GitHub App repository");
  if (!hasCodeSource) missingItems.push("Default code source");

  const isConfigured = missingItems.length === 0;
  const onboardingNeedsRepair = (Boolean(onboarding?.completed) && !isConfigured) || legacyMigrationRequired;
  const recommendedStep = !hasGitHubAuth ? 1 : !hasSelectedRepo ? 2 : !hasCodeSource ? 3 : 5;

  return {
    isConfigured,
    legacyMigrationRequired,
    hasGitHubAuth,
    hasSelectedRepo,
    hasCodeSource,
    onboardingNeedsRepair,
    recommendedStep,
    missingItems,
  };
}
