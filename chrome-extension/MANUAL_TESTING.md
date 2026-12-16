# LeetSync Chrome Extension — Manual Verification Guide

Because live Chrome, GitHub, LeetCode, and AI provider integrations cannot run inside an offline sandbox, perform the following checks in a real Chrome browser before release:

1. **Unpacked Load & Startup**:
   - Open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, select `LeetSync/chrome-extension/`.
   - Confirm no manifest errors, service worker starts cleanly, and Onboarding opens on fresh install.
2. **GitHub App Device Flow & Installation**:
   - Register a Dev GitHub App (`Contents: Read & write`, `Metadata: Read-only`, Device Flow & Expiring Tokens enabled), enter its **Client ID** and **Install URL**, and complete Device Flow at `https://github.com/login/device`.
   - Click **Install / Configure GitHub App**, grant access to a dedicated test repository only, click **Refresh Authorized Repositories**, and select it.
   - Verify unauthorized repositories do not appear and revoking repository access on GitHub blocks commits with a clear error.
   - Test token refresh (`expiresAt` expiry) and creating a new repository via `https://github.com/new` + refreshing.
3. **One-Click Sync (Mode A — Accepted Submission)**:
   - Open a solved LeetCode problem (e.g. `https://leetcode.com/problems/two-sum/`).
   - Click the **LeetSync** toolbar icon. Confirm synchronization starts automatically, extracts your accepted submission, opens the manual/AI explanation flow, and publishes a single atomic commit (`solution.<ext>`, `README.md`, `.leetsync-state.json`, root `README.md`).
4. **Current Editor Code (Mode B)**:
   - Switch code source to `Current Editor Code`, make unsaved edits in Monaco, and verify full buffer extraction and `Unverified Editor Code` labeling.
5. **Duplicate Overwrite & Cancellation**:
   - Re-sync the same problem/language with changed code; confirm overwrite prompt shows existing vs incoming code and cancelling makes zero GitHub writes.
6. **Multi-Language & Desktop Interoperability**:
   - Sync a second supported language (e.g. `cpp` after `python`), clone/pull with LeetSync Desktop, and verify `HealthManager` and `RepoReadmeManager` load the repository cleanly.
7. **Recovery & Sign-Out**:
   - Close popup during manual explanation entry, reopen popup, and confirm draft and job state recover; test **Sign Out** and **Remove Saved API Key** in Settings.
