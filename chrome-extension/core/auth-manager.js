/**
 * @fileoverview GitHub OAuth 2.0 Device Authorization Flow & token lifecycle manager.
 *
 * Uses GitHub's public-client Device Flow (RFC 8628):
 *   1. POST https://github.com/login/device/code
 *   2. User authorizes at verification_uri with user_code
 *   3. POST https://github.com/login/oauth/access_token
 *
 * No confidential client_secret is ever embedded or required.
 */

import { resolveGitHubAppConfig } from "./oauth-config.js";
import { isLegacyOAuthToken } from "../storage/storage-manager.js";

const GITHUB_DEVICE_CODE_URL = "https://github.com/login/device/code";
const GITHUB_ACCESS_TOKEN_URL = "https://github.com/login/oauth/access_token";
const GITHUB_API_BASE = "https://api.github.com";
const REQUEST_TIMEOUT_MS = 15000;

async function fetchWithTimeout(fetchImpl, url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetchImpl(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

export class AuthManager {
  /**
   * @param {import('../storage/storage-manager.js').StorageManager} storageManager
   * @param {typeof fetch} [fetchImpl]
   */
  constructor(storageManager, fetchImpl = null) {
    this.storage = storageManager;
    this._fetch = fetchImpl || globalThis.fetch.bind(globalThis);
    this._refreshPromise = null;
  }

  /**
   * Starts GitHub App Device Authorization Flow (no broad OAuth scope=repo, no client_secret).
   * Permissions are governed by the GitHub App's repository-scoped permissions.
   *
   * @param {string} [clientIdOverride]
   * @param {string} [installUrlOverride]
   */
  async startDeviceFlow(clientIdOverride = "", installUrlOverride = "") {
    const prefs = await this.storage.getPreferences();
    const candidateOverride =
      typeof clientIdOverride === "string" && clientIdOverride.trim()
        ? clientIdOverride
        : prefs.githubClientId || "";
    const candidateInstall =
      typeof installUrlOverride === "string" && installUrlOverride.trim()
        ? installUrlOverride
        : prefs.githubInstallUrl || "";
    const resolved = resolveGitHubAppConfig({
      customClientId: candidateOverride,
      customInstallUrl: candidateInstall,
    });

    if (!resolved.clientId) {
      return {
        success: false,
        errorCode: "MISSING_CLIENT_ID",
        mode: resolved.mode,
        message:
          "GitHub App Client ID is required. Production Client ID is not configured in source; enter your GitHub App Client ID with Device Flow enabled (no client secret needed).",
      };
    }

    const cleanClientId = resolved.clientId;

    try {
      // GitHub App Device Flow uses client_id only (permissions come from the GitHub App)
      const body = new URLSearchParams({
        client_id: cleanClientId,
      });

      const response = await fetchWithTimeout(this._fetch, GITHUB_DEVICE_CODE_URL, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: body.toString(),
      });

      const data = await response.json().catch(() => ({}));
      if (!response.ok || data.error || !data.device_code) {
        return {
          success: false,
          errorCode: data.error || "DEVICE_FLOW_INIT_FAILED",
          message:
            data.error_description ||
            `GitHub rejected device code request (HTTP ${response.status}). Verify your Client ID has Device Flow enabled.`,
        };
      }

      const expiresIn = Number(data.expires_in) || 900;
      const interval = Math.max(5, Number(data.interval) || 5);
      const deviceFlow = {
        clientId: cleanClientId,
        deviceCode: data.device_code,
        userCode: data.user_code,
        verificationUri: data.verification_uri || "https://github.com/login/device",
        expiresAt: Date.now() + expiresIn * 1000,
        interval,
      };

      await this.storage.savePreferences({
        githubClientId: resolved.mode === "development_override" ? cleanClientId : "",
        githubInstallUrl: resolved.installUrl || "",
      });
      await this.storage.saveAuth({ deviceFlow });

      return {
        success: true,
        mode: resolved.mode,
        userCode: deviceFlow.userCode,
        verificationUri: deviceFlow.verificationUri,
        expiresAt: deviceFlow.expiresAt,
        interval: deviceFlow.interval,
      };
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Network error starting GitHub sign-in: ${err.message}`,
      };
    }
  }

  /**
   * Polls GitHub once for the access token of the active device flow.
   * Persists token & user details on success.
   */
  async pollDeviceFlow() {
    const auth = await this.storage.getAuth();
    const flow = auth.deviceFlow;
    if (!flow || !flow.deviceCode) {
      return {
        success: false,
        status: "no_active_flow",
        message: "No active GitHub sign-in flow. Start sign-in again.",
      };
    }

    if (Date.now() >= flow.expiresAt) {
      await this.storage.saveAuth({ deviceFlow: null });
      return {
        success: false,
        status: "expired_token",
        message: "Device code expired before authorization completed. Please start again.",
      };
    }

    try {
      const body = new URLSearchParams({
        client_id: flow.clientId,
        device_code: flow.deviceCode,
        grant_type: "urn:ietf:params:oauth:grant-type:device_code",
      });

      const response = await fetchWithTimeout(this._fetch, GITHUB_ACCESS_TOKEN_URL, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: body.toString(),
      });

      const data = await response.json().catch(() => ({}));

      if (data.error === "authorization_pending") {
        return {
          success: false,
          status: "authorization_pending",
          interval: flow.interval,
          message: "Waiting for you to authorize LeetSync on GitHub...",
        };
      }

      if (data.error === "slow_down") {
        const nextInterval = (flow.interval || 5) + 5;
        await this.storage.saveAuth({
          deviceFlow: { ...flow, interval: nextInterval },
        });
        return {
          success: false,
          status: "slow_down",
          interval: nextInterval,
          message: "Polling too fast; backing off.",
        };
      }

      if (data.error === "expired_token" || data.error === "access_denied") {
        await this.storage.saveAuth({ deviceFlow: null });
        return {
          success: false,
          status: data.error,
          message:
            data.error === "access_denied"
              ? "GitHub authorization was cancelled by the user."
              : "Device code expired. Please start sign-in again.",
        };
      }

      if (data.error || !data.access_token) {
        return {
          success: false,
          status: data.error || "TOKEN_ERROR",
          message: data.error_description || "Failed to exchange device code for token.",
        };
      }

      const userResult = await this.fetchAuthenticatedUser(data.access_token);
      if (!userResult.success) {
        return userResult;
      }

      const expiresAt = data.expires_in ? Date.now() + Number(data.expires_in) * 1000 : 0;
      const refreshTokenExpiresAt = data.refresh_token_expires_in
        ? Date.now() + Number(data.refresh_token_expires_in) * 1000
        : 0;

      await this.storage.saveAuth({
        authKind: "github_app",
        accessToken: data.access_token,
        refreshToken: data.refresh_token || "",
        expiresAt,
        refreshTokenExpiresAt,
        tokenType: data.token_type || "bearer",
        scope: data.scope || "",
        user: userResult.user,
        deviceFlow: null,
        validatedAt: new Date().toISOString(),
      });

      return {
        success: true,
        status: "authorized",
        user: userResult.user,
        scope: data.scope || "",
      };
    } catch (err) {
      return {
        success: false,
        status: "network_error",
        message: `Network error polling GitHub authorization: ${err.message}`,
      };
    }
  }

  async cancelDeviceFlow() {
    await this.storage.saveAuth({ deviceFlow: null });
    return { success: true };
  }

  /**
   * Fetches the authenticated GitHub user profile for a given token.
   * @param {string} token
   */
  async fetchAuthenticatedUser(token) {
    if (!token) {
      return { success: false, status: "unauthenticated", message: "No GitHub token saved." };
    }

    try {
      const response = await fetchWithTimeout(this._fetch, `${GITHUB_API_BASE}/user`, {
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${token}`,
          "X-GitHub-Api-Version": "2022-11-28",
        },
      });

      if (response.status === 401) {
        return {
          success: false,
          status: "revoked_or_expired",
          message: "GitHub token is invalid, expired, or revoked. Please sign in again.",
        };
      }

      if (response.status === 403) {
        return {
          success: false,
          status: "forbidden",
          message: "GitHub API access forbidden or rate-limited.",
        };
      }

      if (!response.ok) {
        return {
          success: false,
          status: "api_error",
          message: `GitHub API returned HTTP ${response.status}.`,
        };
      }

      const userData = await response.json();
      const scopesHeader = response.headers?.get?.("x-oauth-scopes") || "";

      return {
        success: true,
        status: "valid",
        scope: scopesHeader,
        user: {
          login: userData.login,
          id: userData.id,
          name: userData.name || userData.login,
          avatarUrl: userData.avatar_url || "",
        },
      };
    } catch (err) {
      return {
        success: false,
        status: "network_error",
        message: `Failed to validate GitHub token: ${err.message}`,
      };
    }
  }

  /**
   * Refreshes an expiring GitHub App user access token using rotating refresh_token
   * (public client flow, no client_secret). Deduplicates concurrent refresh calls
   * so rotating refresh tokens are never consumed twice.
   */
  async refreshAccessToken() {
    if (this._refreshPromise) {
      return this._refreshPromise;
    }
    this._refreshPromise = this._doRefreshAccessToken().finally(() => {
      this._refreshPromise = null;
    });
    return this._refreshPromise;
  }

  async _doRefreshAccessToken() {
    const auth = await this.storage.getAuth();
    const prefs = await this.storage.getPreferences();
    const resolved = resolveGitHubAppConfig({
      customClientId: prefs.githubClientId || "",
      customInstallUrl: prefs.githubInstallUrl || "",
    });

    if (!auth.refreshToken || !resolved.clientId) {
      await this.storage.clearAuth();
      return {
        success: false,
        status: "reauthentication_required",
        message: "GitHub session expired. Please sign in again.",
      };
    }

    if (auth.refreshTokenExpiresAt && Date.now() >= auth.refreshTokenExpiresAt) {
      await this.storage.clearAuth();
      return {
        success: false,
        status: "reauthentication_required",
        message: "GitHub refresh token expired. Please sign in again.",
      };
    }

    try {
      const body = new URLSearchParams({
        client_id: resolved.clientId,
        grant_type: "refresh_token",
        refresh_token: auth.refreshToken,
      });

      const response = await fetchWithTimeout(this._fetch, GITHUB_ACCESS_TOKEN_URL, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: body.toString(),
      });

      const data = await response.json().catch(() => ({}));
      if (!response.ok || data.error || !data.access_token) {
        await this.storage.clearAuth();
        return {
          success: false,
          status: "reauthentication_required",
          message: data.error_description || "Failed to refresh GitHub session. Please sign in again.",
        };
      }

      const expiresAt = data.expires_in ? Date.now() + Number(data.expires_in) * 1000 : 0;
      const refreshTokenExpiresAt = data.refresh_token_expires_in
        ? Date.now() + Number(data.refresh_token_expires_in) * 1000
        : auth.refreshTokenExpiresAt;

      await this.storage.saveAuth({
        authKind: "github_app",
        accessToken: data.access_token,
        refreshToken: data.refresh_token || auth.refreshToken,
        expiresAt,
        refreshTokenExpiresAt,
        tokenType: data.token_type || auth.tokenType || "bearer",
        scope: data.scope || auth.scope || "",
        validatedAt: new Date().toISOString(),
      });

      return { success: true, status: "refreshed", accessToken: data.access_token };
    } catch (err) {
      return {
        success: false,
        status: "network_error",
        message: `Network error refreshing GitHub token: ${err.message}`,
      };
    }
  }

  /**
   * Returns a valid, non-expired GitHub App user access token (refreshing if needed).
   * Rejects legacy broad-scope OAuth tokens so they cannot be silently reused.
   */
  async getValidAccessToken() {
    let auth = await this.storage.getAuth();
    if (!auth.accessToken) {
      return { success: false, status: "unauthenticated", message: "Sign in to GitHub first." };
    }
    if (isLegacyOAuthToken(auth)) {
      return {
        success: false,
        status: "legacy_migration_required",
        message:
          "Your previous session used broad OAuth permissions. Re-authenticate with the repository-scoped LeetSync GitHub App.",
      };
    }
    if (auth.expiresAt && Date.now() >= auth.expiresAt - 60000) {
      const refreshed = await this.refreshAccessToken();
      if (!refreshed.success) return refreshed;
      auth = await this.storage.getAuth();
    }
    return { success: true, accessToken: auth.accessToken };
  }

  /**
   * Validates the currently stored token against GitHub, refreshing automatically
   * if expiring/expired and a refresh token is available.
   */
  async validateStoredToken() {
    const tokenRes = await this.getValidAccessToken();
    if (!tokenRes.success) {
      return tokenRes;
    }

    const auth = await this.storage.getAuth();
    const result = await this.fetchAuthenticatedUser(tokenRes.accessToken);
    if (result.status === "revoked_or_expired") {
      if (auth.refreshToken) {
        const refreshed = await this.refreshAccessToken();
        if (refreshed.success) {
          return this.fetchAuthenticatedUser(refreshed.accessToken);
        }
        return refreshed;
      }
      await this.storage.clearAuth();
      return result;
    }

    if (result.success) {
      await this.storage.saveAuth({
        user: result.user,
        scope: result.scope || auth.scope,
        validatedAt: new Date().toISOString(),
      });
    }
    return result;
  }

  async signOut() {
    await this.storage.clearAuth();
    return { success: true };
  }
}
