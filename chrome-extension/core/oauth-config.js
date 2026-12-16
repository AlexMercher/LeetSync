/**
 * @fileoverview GitHub App Device Flow configuration supporting:
 *   1. Production mode: maintainer-configured public GitHub App Client ID & Install URL
 *      (injected only into temporary release packaging copy; kept empty in tracked source).
 *   2. Development mode: optional contributor-supplied Client ID & Install URL override.
 *
 * SECURITY:
 *   - Never embed client_secret, private keys, or tokens here.
 *   - Note that a public Client ID can still be extracted from a distributed extension;
 *     release-time injection is for repository hygiene, not a cryptographic boundary.
 */

export const PRODUCTION_GITHUB_CLIENT_ID = "";
export const PRODUCTION_GITHUB_APP_INSTALL_URL = "";

/**
 * Validates that an installation URL is an HTTPS GitHub App URL.
 * @param {string} rawUrl
 * @returns {string}
 */
export function sanitizeGitHubInstallUrl(rawUrl) {
  const trimmed = typeof rawUrl === "string" ? rawUrl.trim() : "";
  if (!trimmed) return "";
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" && parsed.hostname === "github.com" && parsed.pathname.startsWith("/apps/")) {
      return parsed.toString();
    }
  } catch {
    // ignore malformed URL
  }
  return "";
}

/**
 * Resolves the effective GitHub App Client ID, installation URL, and active mode.
 * @param {{ customClientId?: string, customInstallUrl?: string }} [options]
 * @returns {{
 *   clientId: string,
 *   installUrl: string,
 *   mode: "production" | "development_override" | "unconfigured"
 * }}
 */
export function resolveGitHubAppConfig({ customClientId = "", customInstallUrl = "" } = {}) {
  const overrideId = typeof customClientId === "string" ? customClientId.trim() : "";
  const overrideInstall = sanitizeGitHubInstallUrl(customInstallUrl);

  if (overrideId && !overrideId.startsWith("YOUR_")) {
    return {
      clientId: overrideId,
      installUrl: overrideInstall,
      mode: "development_override",
    };
  }

  const prodId = typeof PRODUCTION_GITHUB_CLIENT_ID === "string" ? PRODUCTION_GITHUB_CLIENT_ID.trim() : "";
  const prodInstall = sanitizeGitHubInstallUrl(PRODUCTION_GITHUB_APP_INSTALL_URL);

  if (prodId && !prodId.startsWith("YOUR_")) {
    return {
      clientId: prodId,
      installUrl: overrideInstall || prodInstall,
      mode: "production",
    };
  }

  return {
    clientId: "",
    installUrl: overrideInstall,
    mode: "unconfigured",
  };
}

/**
 * Backward-compatible wrapper returning Client ID and mode.
 * @param {string} [customOverride]
 */
export function resolveGitHubClientId(customOverride = "") {
  const resolved = resolveGitHubAppConfig({ customClientId: customOverride });
  return { clientId: resolved.clientId, mode: resolved.mode };
}
