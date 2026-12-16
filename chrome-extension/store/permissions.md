# Chrome Web Store Permission Justifications

| Permission | Justification |
| :--- | :--- |
| `storage` | Stores user preferences, GitHub OAuth token, optional BYOK AI key, active sync job state, and explanation drafts locally in `chrome.storage.local`. |
| `activeTab` | Reads the active tab's URL when the user clicks the LeetSync toolbar icon to verify it is a LeetCode problem page. |
| `scripting` | Injects `content/editor-bridge.js` on demand in the `MAIN` world when the user selects Current Editor Code mode, reading Monaco/CodeMirror buffers without exposing credentials. |
| Host: `https://leetcode.com/*`, `https://www.leetcode.com/*` | Queries LeetCode GraphQL for problem metadata and the user's own accepted submissions. |
| Host: `https://github.com/*`, `https://api.github.com/*` | Executes GitHub App Device Flow (expiring user tokens + refresh rotation), discovers authorized GitHub App installations (`/user/installations`), and publishes Git Data API atomic commits (`Contents: Read & write`, `Metadata: Read-only`) to the user's selected repository. |
| Optional Host: `https://api.openai.com/*`, `https://api.anthropic.com/*`, `https://generativelanguage.googleapis.com/*` | Requested only when the user explicitly enables optional BYOK AI explanation generation. |
