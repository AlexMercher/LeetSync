# LeetSync Chrome Extension (Phases 18–20)

A standalone, zero-build Manifest V3 Chrome extension for LeetSync. Clicking the LeetSync toolbar icon on any supported LeetCode problem page automatically initiates synchronization (or prompts when user input is needed), generates manual or optional BYOK AI explanations, and publishes atomic multi-file commits to GitHub with full desktop repository compatibility.

> **Status**: **Implementation-complete, integration-unverified** (33/33 extension unit tests and 64/64 desktop compatibility tests pass with mocked external APIs; live Chrome, GitHub, LeetCode, and AI provider integration remains pending, and `PRODUCTION_GITHUB_CLIENT_ID` must be configured before public release).

See also: [PRIVACY_POLICY.md](PRIVACY_POLICY.md) · [SECURITY.md](SECURITY.md) · [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) · [MANUAL_TESTING.md](MANUAL_TESTING.md) · [COMPATIBILITY.md](COMPATIBILITY.md)

---

## Installation (Unpacked)

1. Clone or download this repository.
2. Open Chrome and navigate to `chrome://extensions/`.
3. Enable **Developer mode** (top-right toggle).
4. Click **Load unpacked** and select the `chrome-extension/` directory.
5. The onboarding wizard will open automatically on first install (or click the toolbar icon → **Setup**).

---

## GitHub Application Configuration (Production vs Development)

LeetSync uses **GitHub OAuth 2.0 Device Authorization Flow** (public client — no `client_secret` is embedded or required). It supports two configuration modes in [`core/oauth-config.js`](core/oauth-config.js):

1. **Production Mode**: Set `PRODUCTION_GITHUB_CLIENT_ID` in `core/oauth-config.js` before packaging/distributing so end users can sign in with one click without registering their own GitHub OAuth App. (Currently unset `""` in source until the maintainer registers the production OAuth App.)
2. **Development Mode (Custom Override)**: Developers/testers can enter a custom public **Client ID** in Onboarding or Settings to override the production Client ID.

To register a GitHub OAuth App:
1. Go to GitHub **Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Set **Application name** (e.g., `LeetSync Extension`), **Homepage URL**, and **Authorization callback URL** (e.g., `https://github.com`).
3. Register the application, then check **Enable Device Flow** on the OAuth App settings page and save.
4. Copy the public **Client ID** (e.g., `Ov23li...`) into `PRODUCTION_GITHUB_CLIENT_ID` (for distribution) or the Development Override field in Settings/Onboarding.

---

## Authentication & Repository Selection

1. Open **Onboarding** or **Settings** (`options/options.html`).
2. Paste your GitHub OAuth App **Client ID** and click **Sign in with GitHub (Device Flow)**.
3. Open `https://github.com/login/device`, enter the displayed 8-character code, and authorize access (`repo` scope).
4. Return to LeetSync and click **Check Authorization** (or **I Authorized — Verify**).
5. Click **Change Repository** / **Load My GitHub Repositories** to select an existing repository (LeetSync automatically detects `.leetsync.json` and `.leetsync-state.json`) or create a new private/public repository.

---

## Supported Code Sources

- **Mode A — Latest Accepted Submission** *(Recommended)*: Queries LeetCode GraphQL for your most recent `Accepted` submission for the active problem, verifies problem slug, `Accepted` status, language, and non-empty code. Never silently falls back to unverified editor code if retrieval fails.
- **Mode B — Current Editor Code**: Uses a `MAIN`-world editor bridge (`content/editor-bridge.js`) to read the complete Monaco / CodeMirror model buffer (including unsaved edits), clearly labeled as `Unverified Editor Code`.

Synchronization/extraction is **never** triggered automatically on submission; it only runs when you click the LeetSync toolbar icon and initiate extraction.

---

## Optional AI & Manual Explanations (Phase 19)

- AI explanation generation is **disabled by default**.
- Uses a **Bring Your Own Key (BYOK)** model exclusively (`OpenAI`, `Anthropic`, `Google Gemini`).
- No API key is required; users without AI credentials use the built-in **Manual Explanation Editor** (`popup` or full-page `editor/editor.html`) with live Markdown preview and draft persistence.
- When AI is enabled, LeetSync sends only the problem title, permitted description (omitted for premium questions), programming language, verification status, and your solution code. GitHub tokens, cookies, and API keys are never included in prompts or commits.
- If AI fails (rate limit, timeout, invalid key, outage), your extracted code is preserved and you can retry or immediately write your explanation manually.

## Synchronization, Duplicate Handling & Concurrency

- **Atomic Multi-File Commits**: Uses GitHub's Git Data API (`blobs` → `tree` → `commit` → non-force `PATCH /git/refs/heads/<branch>`) to publish the solution file, problem `README.md`, `.leetsync-state.json`, and root `README.md` together in a single commit (`LeetCode <number>: <title>`).
- **Repository Initialization**: Empty repositories are bootstrapped with `.leetsync.json` before atomic tree commits; non-empty repositories without LeetSync markers require explicit user approval and preserve unrelated files.
- **Duplicate & No-Op Handling**: Identical Case B updates skip redundant commits; changed Case B solutions require explicit overwrite approval bound to the inspected commit/blob SHA.
- **Optimistic Concurrency & Job Recovery**: Branch conflicts reload remote HEAD and re-check for stale overwrites before retrying (bounded to 2 retries); ambiguous network failures after ref updates verify whether the commit landed before reporting failure. Job state and explanation drafts persist in `chrome.storage.local` across service worker suspension.

---

## Storage & Security Limitations

- `chrome.storage.local` is profile-scoped local storage and is **not** an encrypted credential vault.
- Credentials (`leetsync_auth`, `leetsync_ai_credentials`) are isolated to trusted extension contexts (`background.js`, `popup`, `options`, `onboarding`) and are never exposed to LeetCode page scripts, content scripts, git repositories, or logs.

---

## Known Limitations & Troubleshooting

- **LeetCode Signed-Out / No Accepted Submissions**: Mode A requires an active LeetCode session in the same Chrome profile and at least one `Accepted` submission for that problem. If unavailable, sign in to LeetCode or switch to Mode B (`Current Editor Code`).
- **Premium Questions**: LeetSync respects access controls and does not bypass paywalls or redistribute restricted problem statements.
- **Extended Languages**: The desktop app (`core/solution_manager.py`) validates 5 canonical languages (`cpp`, `python`, `java`, `javascript`, `csharp`). Other LeetCode languages (e.g., `typescript`, `golang`, `rust`) are recognized and flagged as `(Extended)`.
- **Developer Tests** (optional, not required for users):
  ```bash
  cd chrome-extension
  node --test tests/*.test.mjs
  ```
