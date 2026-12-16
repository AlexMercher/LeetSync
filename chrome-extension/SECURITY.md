# LeetSync Chrome Extension — Security Architecture & Audit

## Trust Boundaries

1. **Untrusted / Page-Adjacent Contexts**:
   - `content/extractor.js` (isolated world on `https://leetcode.com/problems/*`)
   - `content/editor-bridge.js` (`MAIN` world, injected on demand via `chrome.scripting.executeScript`)
   - These scripts have **no access** to `chrome.storage.local`, GitHub tokens, or AI API keys.
2. **Trusted Extension Contexts**:
   - `background.js` (MV3 service worker), `popup/`, `editor/`, `options/`, `onboarding/`.
   - All runtime messages are validated by `validateRuntimeMessage()` (`utils/messaging.js`), which verifies `sender.id === chrome.runtime.id`, rejects privileged actions from content scripts, and restricts content script origins to `leetcode.com`.

## Manifest V3 & CSP Controls

- `content_security_policy.extension_pages`: `script-src 'self'; object-src 'self';`
- Zero remotely hosted executable scripts, zero `eval` / `unsafe-eval`, zero inline `<script>` tags or inline event handlers.
- Minimum permissions: `storage`, `activeTab`, `scripting`.
- Optional host permissions for AI providers (`api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`), requested only upon user action.

## Credential & Data Handling

- GitHub App Device Flow uses a public `client_id` with **no embedded `client_secret`**, **no private key**, and **no broad OAuth `scope=repo`**.
- Permissions are scoped to **Contents: Read and write** and **Metadata: Read-only** on user-selected repositories via `/user/installations` and `/user/installations/{id}/repositories`.
- Expiring `ghu_` user access tokens (8h) and rotating `ghr_` refresh tokens are renewed safely with an in-flight concurrency lock.
- Legacy broad-scope `gho_` tokens are rejected and require re-authentication via the GitHub App.
- **Residual Risk**: Any public `client_id` can be extracted from a distributed Chrome extension `.crx`; Device Flow impersonation/phishing risks remain possible, and release-time injection is repository hygiene rather than a cryptographic boundary.
- AI uses Bring Your Own Key (BYOK) exclusively and is disabled by default.
- `chrome.storage.local` is not an encrypted credential vault; this limitation is disclosed in Settings and `PRIVACY_POLICY.md`.
- DOM rendering uses `textContent` (no `innerHTML` with untrusted LeetCode or AI text).
- Repository paths are validated (`isSafeRepoPath`, `isValidSlug`, `isValidProblemNumber`) to prevent path traversal.
- GitHub branch updates use `force: false` and never force-push.
