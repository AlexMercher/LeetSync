# Chrome Web Store Listing Draft

- **Name**: LeetSync — LeetCode to GitHub Sync
- **Short Description** (<= 132 chars):
  Extract LeetCode solutions and sync them atomically to GitHub with manual or BYOK AI explanations.
- **Category**: Developer Tools
- **Single Purpose**:
  Synchronize a user's LeetCode problem metadata, solution code, and explanations to their selected GitHub repository.
- **External APIs Disclosed**:
  - `leetcode.com` (problem metadata & user's own submissions)
  - `github.com` / `api.github.com` (OAuth Device Flow & repository Git Data API)
  - Optional user-enabled BYOK AI APIs: `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`
