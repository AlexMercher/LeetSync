/**
 * @fileoverview GitHub OAuth Device Flow configuration supporting:
 *   1. Production mode: maintainer-configured public OAuth App Client ID.
 *   2. Development mode: optional user/developer-supplied Client ID override.
 *
 * SECURITY: Never embed a confidential client_secret here. GitHub Device Flow
 * for public clients uses only the public client_id.
 */

export const PRODUCTION_GITHUB_CLIENT_ID = "YOUR_ACTUAL_CLIENT_ID";

/**
 * Resolves the effective GitHub OAuth Client ID and active configuration mode.
 * @param {string} [customOverride]
 * @returns {{ clientId: string, mode: "production" | "development_override" | "unconfigured" }}
 */
export function resolveGitHubClientId(customOverride = "") {
  const override = typeof customOverride === "string" ? customOverride.trim() : "";
  if (override) {
    return { clientId: override, mode: "development_override" };
  }

  const prod = typeof PRODUCTION_GITHUB_CLIENT_ID === "string" ? PRODUCTION_GITHUB_CLIENT_ID.trim() : "";
  if (prod && !prod.startsWith("YOUR_")) {
    return { clientId: prod, mode: "production" };
  }

  return { clientId: "", mode: "unconfigured" };
}
