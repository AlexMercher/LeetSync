/**
 * @fileoverview Runtime message definitions and sender/payload validation.
 * Enforces strict separation between untrusted content scripts and trusted
 * extension pages/service worker.
 */

export const MESSAGE_TYPES = Object.freeze({
  // Trusted extension page -> Background
  GET_STATUS: "LEETSYNC_GET_STATUS",
  START_GITHUB_DEVICE_FLOW: "LEETSYNC_START_GITHUB_DEVICE_FLOW",
  POLL_GITHUB_DEVICE_FLOW: "LEETSYNC_POLL_GITHUB_DEVICE_FLOW",
  CANCEL_GITHUB_DEVICE_FLOW: "LEETSYNC_CANCEL_GITHUB_DEVICE_FLOW",
  VALIDATE_GITHUB_TOKEN: "LEETSYNC_VALIDATE_GITHUB_TOKEN",
  SIGN_OUT_GITHUB: "LEETSYNC_SIGN_OUT_GITHUB",
  LIST_GITHUB_REPOS: "LEETSYNC_LIST_GITHUB_REPOS",
  CREATE_GITHUB_REPO: "LEETSYNC_CREATE_GITHUB_REPO",
  SELECT_GITHUB_REPO: "LEETSYNC_SELECT_GITHUB_REPO",
  CHECK_LEETSYNC_REPO: "LEETSYNC_CHECK_LEETSYNC_REPO",
  EXTRACT_ACTIVE_PROBLEM: "LEETSYNC_EXTRACT_ACTIVE_PROBLEM",
  SAVE_PREFERENCES: "LEETSYNC_SAVE_PREFERENCES",
  SAVE_AI_CREDENTIALS: "LEETSYNC_SAVE_AI_CREDENTIALS",
  CLEAR_AI_CREDENTIALS: "LEETSYNC_CLEAR_AI_CREDENTIALS",
  COMPLETE_ONBOARDING: "LEETSYNC_COMPLETE_ONBOARDING",
  OPEN_OPTIONS: "LEETSYNC_OPEN_OPTIONS",
  OPEN_ONBOARDING: "LEETSYNC_OPEN_ONBOARDING",
  OPEN_EDITOR: "LEETSYNC_OPEN_EDITOR",

  // Phase 19 Synchronization & Explanation lifecycle
  START_SYNC: "LEETSYNC_START_SYNC",
  CONFIRM_REPO_INIT: "LEETSYNC_CONFIRM_REPO_INIT",
  CONFIRM_STATE_INIT: "LEETSYNC_CONFIRM_STATE_INIT",
  ANALYZE_LEGACY_RECOVERY: "LEETSYNC_ANALYZE_LEGACY_RECOVERY",
  CONFIRM_LEGACY_RECOVERY: "LEETSYNC_CONFIRM_LEGACY_RECOVERY",
  CONFIRM_OVERWRITE: "LEETSYNC_CONFIRM_OVERWRITE",
  SUBMIT_EXPLANATION: "LEETSYNC_SUBMIT_EXPLANATION",
  RETRY_AI_EXPLANATION: "LEETSYNC_RETRY_AI_EXPLANATION",
  USE_MANUAL_EXPLANATION: "LEETSYNC_USE_MANUAL_EXPLANATION",
  CANCEL_SYNC_JOB: "LEETSYNC_CANCEL_SYNC_JOB",
  GET_SYNC_JOB: "LEETSYNC_GET_SYNC_JOB",
  SAVE_EXPLANATION_DRAFT: "LEETSYNC_SAVE_EXPLANATION_DRAFT",
  GET_EXPLANATION_DRAFT: "LEETSYNC_GET_EXPLANATION_DRAFT",

  // Background -> Content script
  CONTENT_EXTRACT_PROBLEM: "LEETSYNC_CONTENT_EXTRACT_PROBLEM",
  CONTENT_PING: "LEETSYNC_CONTENT_PING",
});

const CONTENT_ALLOWED_ORIGINS = new Set([
  "https://leetcode.com",
  "https://www.leetcode.com",
]);

const TRUSTED_EXTENSION_PAGE_PATHS = new Set([
  "/popup/popup.html",
  "/options/options.html",
  "/onboarding/onboarding.html",
  "/editor/editor.html",
]);

const CONTENT_ALLOWED_TYPES = new Set([
  // Content script currently only responds to background requests;
  // reserve explicit whitelist for any future content-initiated events.
]);

function isTrustedExtensionPageSender(sender, extensionId) {
  const rawUrl = typeof sender.url === "string" ? sender.url : "";
  if (!rawUrl) {
    // Allow internal extension contexts without a tab or URL (e.g. offscreen/worker),
    // but never if sender.tab is present without a trusted extension URL.
    if (sender.tab) return false;
    if (sender.origin && sender.origin !== `chrome-extension://${extensionId}`) {
      return false;
    }
    return true;
  }

  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return false;
  }

  // Explicitly validate scheme, host (extension ID), and trusted page path
  // rather than relying on URL.origin (which can vary across environments for custom schemes).
  if (parsed.protocol !== "chrome-extension:" || parsed.hostname !== extensionId) {
    return false;
  }

  if (!TRUSTED_EXTENSION_PAGE_PATHS.has(parsed.pathname)) {
    return false;
  }

  // If opened in a browser tab (onboarding.html, options.html, editor.html),
  // ensure it is a top-level extension tab, not an iframe inside a third-party site.
  if (sender.tab) {
    if (typeof sender.frameId === "number" && sender.frameId !== 0) {
      return false;
    }
    if (sender.tab.url && !sender.tab.url.startsWith(`chrome-extension://${extensionId}/`)) {
      return false;
    }
  }

  return true;
}

/**
 * Validates that a message came from this extension and classifies whether the
 * sender is a trusted extension context (popup, onboarding, options, editor)
 * or an untrusted page-adjacent content script.
 *
 * @param {unknown} message
 * @param {chrome.runtime.MessageSender} sender
 * @param {string} extensionId
 * @returns {{ valid: boolean, trustedContext: boolean, senderKind?: string, reason?: string }}
 */
export function validateRuntimeMessage(message, sender, extensionId) {
  if (!message || typeof message !== "object" || typeof message.type !== "string") {
    return { valid: false, trustedContext: false, reason: "Malformed message envelope." };
  }

  if (!Object.values(MESSAGE_TYPES).includes(message.type)) {
    return { valid: false, trustedContext: false, reason: `Unknown message type: ${message.type}` };
  }

  if (!sender || sender.id !== extensionId) {
    return { valid: false, trustedContext: false, reason: "Untrusted sender extension ID." };
  }

  if (isTrustedExtensionPageSender(sender, extensionId)) {
    return { valid: true, trustedContext: true, senderKind: "extension_page" };
  }

  // Non-extension-page senders with a tab are content scripts (untrusted page-adjacent context).
  if (sender.tab) {
    const tabUrl = sender.url || sender.tab.url || "";
    let parsedTab;
    try {
      parsedTab = new URL(tabUrl);
    } catch {
      parsedTab = null;
    }
    const tabOrigin = parsedTab && parsedTab.protocol === "https:" ? `https://${parsedTab.hostname}` : "";
    if (!CONTENT_ALLOWED_ORIGINS.has(tabOrigin)) {
      return { valid: false, trustedContext: false, reason: "Untrusted content script origin." };
    }
    if (!CONTENT_ALLOWED_TYPES.has(message.type)) {
      return {
        valid: false,
        trustedContext: false,
        reason: `Content scripts may not invoke privileged action: ${message.type}`,
      };
    }
    return { valid: true, trustedContext: false, senderKind: "content_script" };
  }

  return { valid: false, trustedContext: false, reason: "Untrusted sender URL." };
}
