# LeetSync Chrome Extension — Privacy Policy

**Effective Date**: December 14, 2026

LeetSync is a client-side Chrome extension that helps users extract their LeetCode solutions and synchronize them to their own GitHub repository. LeetSync operates without a developer-hosted backend server and does not collect telemetry.

## 1. Data Accessed & Processed

- **LeetCode Problem & Solution Data**: When you click the LeetSync toolbar icon on a `leetcode.com/problems/*` page, LeetSync reads the problem's public metadata (number, title, slug, difficulty, canonical URL, and permitted description) and either your latest accepted submission (via your active LeetCode browser session) or the code currently in your LeetCode editor. LeetSync never collects LeetCode passwords or exports session cookies.
- **GitHub Account & Repository Data**: When you sign in via GitHub App Device Flow, LeetSync stores your expiring GitHub user access token, rotating refresh token, and user profile locally to list your authorized GitHub App installations/repositories, inspect/recover `.leetsync.json` and `.leetsync-state.json`, and publish atomic commits to the repository and branch you explicitly select. LeetSync requests only **Contents: Read and write** and **Metadata: Read-only** on repositories you grant access to.
- **Optional AI Provider Transmission (BYOK)**: AI explanation generation is disabled by default. Only if you explicitly enable AI and enter your own API key will LeetSync send the problem title, permitted description (omitted for premium questions), programming language, verification status, and your solution code directly to your chosen provider (`api.openai.com`, `api.anthropic.com`, or `generativelanguage.googleapis.com`). GitHub tokens, cookies, and API keys are never included in AI prompts.
- **Draft & Job State**: Explanation drafts and active synchronization job state are stored locally in `chrome.storage.local` to support recovery if the popup closes or the service worker suspends.

## 2. Local Storage & Security Limitations

All preferences, credentials, and drafts are stored locally in your browser's `chrome.storage.local` (never `chrome.storage.sync`). Note that `chrome.storage.local` is profile-scoped local storage and is **not** an encrypted hardware credential vault. Credentials are isolated to trusted extension contexts (`background.js`, `popup`, `editor`, `options`, `onboarding`) and are never exposed to LeetCode page scripts or committed to GitHub.

## 3. Data Deletion & Sign-Out

- Click **Sign Out** in Settings to remove your stored GitHub OAuth token and user profile.
- Click **Remove Saved API Key** in Settings to delete your stored AI API key.
- Uninstalling the extension removes all `chrome.storage.local` data from Chrome.

## 4. Telemetry & Third-Party Sharing

LeetSync includes **zero** analytics, tracking pixels, or telemetry. Data is transmitted only to `leetcode.com`, `github.com` / `api.github.com`, and (when explicitly enabled by you) your selected BYOK AI provider.
