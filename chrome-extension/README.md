# LeetSync Chrome Extension (Phase 18)

A standalone, zero-build Manifest V3 Chrome extension for LeetSync. It extracts LeetCode problem metadata and solutions, manages GitHub OAuth authentication and repository selection, and prepares desktop-compatible repository metadata without requiring Python, Node.js, or any build step.

> **Phase 18 Scope**: Includes extension architecture, GitHub OAuth Device Flow, repository selection/creation, LeetCode metadata & code extraction (Mode A: Latest Accepted Submission, Mode B: Current Editor Code), onboarding, and optional BYOK AI settings. Actual GitHub committing/pushing and AI explanation generation belong to Phase 19.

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

## Optional AI Configuration (BYOK)

- AI explanation generation is **disabled by default**.
- Uses a **Bring Your Own Key (BYOK)** model exclusively (`OpenAI`, `Anthropic`, `Google Gemini`).
- No API key is required during onboarding, and Phase 18 never sends your code or problem data to any AI provider.
- You can remove saved API credentials at any time via **Settings → Remove Saved API Key**.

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
