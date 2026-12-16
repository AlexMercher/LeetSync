# LeetSync Desktop Compatibility Specification (Phase 18 → Phase 19)

This document records the exact contracts implemented by the LeetSync Python desktop application (Phases 1–17) so that the Chrome extension (Phase 18 extraction/auth/config and Phase 19 syncing) remains 100% compatible with existing LeetSync GitHub repositories.

> **Source of Truth**: Verified directly against `core/domain.py`, `core/state_manager.py`, `core/solution_manager.py`, `core/metadata_manager.py`, `core/readme_manager.py`, `core/repo_readme_manager.py`, `core/repository_manager.py`, `core/health_manager.py`, `core/settings_manager.py`, `core/template_manager.py`, and `views/new_solution_view.py`.

---

## 1. Repository Identity & Configuration Files

### `.leetsync.json` (Repository Identity Marker)
Created at the repository root during initial bootstrapping (`views/new_solution_view.py:871-874`):
```json
{
  "version": 1,
  "created_by": "LeetSync"
}
```
- Checked by `HealthManager` (`core/health_manager.py:63, 193`) as a mandatory marker for non-empty repositories.

### Desktop `config/settings.json` (Local Desktop Preferences — Not Committed)
Defined in `core/settings_manager.py` and `config/settings.json.example`:
- Sections: `workspace` (`root`, `repository_path`, `remote_url`, `branch`, `root_path`), `git` (`auto_commit`, `auto_push`), `ui` (`theme`: `"dark"` | `"light"`, `font_size`), `leetcode` (`default_language`), `repository` (`path`, `name`, `default_branch`).
- The Chrome extension stores its own preferences in `chrome.storage.local` independently of `config/settings.json`.

---

## 2. Repository State Schema (`.leetsync-state.json`)

Owned exclusively by `core/state_manager.py`:
- **Filename**: `.leetsync-state.json` at repository root.
- **Schema Version**: `1` (`_SCHEMA_VERSION = 1`).
- **Serialization Rules**:
  - UTF-8 encoding, LF (`\n`) line endings, trailing newline (`\n`).
  - `indent=2`, `sort_keys=True`, `ensure_ascii=False`.
- **Top-level JSON Structure**:
  ```json
  {
    "easy_count": 1,
    "hard_count": 0,
    "language_counts": {
      "python": 1
    },
    "last_synced": "2026-08-03T11:00:00Z",
    "medium_count": 0,
    "pending_commit_hash": "",
    "pending_push": false,
    "pending_since": "",
    "problems": {
      "1": {
        "difficulty": "Easy",
        "folder_name": "0001-two-sum",
        "languages": [
          "python"
        ],
        "last_synced": "2026-08-03T11:00:00Z",
        "notes": "",
        "problem_number": 1,
        "problem_slug": "two-sum",
        "problem_title": "Two Sum"
      }
    },
    "schema_version": 1,
    "total_solved": 1
  }
  ```
- **Timestamps**: ISO-8601 UTC format `%Y-%m-%dT%H:%M:%SZ` (e.g., `2026-08-03T11:00:00Z`).
- **`problems` map**: Keyed by `str(problem_number)`, sorted ascending by `problem_number` in memory.
- **`languages` array**: Sorted array of canonical language keys.

---

## 3. Problem Metadata

Owned by `core/metadata_manager.py`:
- `problem_number`: positive integer (`questionFrontendId`).
- `problem_slug`: lowercase alphanumeric + hyphens (`^[a-z0-9][a-z0-9\-]*$`).
- `problem_title`: non-empty string (`title`).
- `difficulty`: strictly `"Easy"` | `"Medium"` | `"Hard"`.
- `url`: canonical URL `https://leetcode.com/problems/<slug>/`.
- Accepted URL hostnames: `leetcode.com`, `www.leetcode.com` (strict equality, not substring match).

---

## 4. Problem Directory & Solution Filenames

Owned by `core/solution_manager.py`:
- **Folder Name**: `NNNN-problem-slug` where `NNNN` is `problem_number` zero-padded to at least 4 digits (`f"{problem_number:04d}"`) and `slug` is lowercased/trimmed. Example: `0001-two-sum`.
- **Solution Filename**: `solution<ext>` inside the problem folder. Example: `solution.py`, `solution.cpp`.
- **Problem README Filename**: `README.md` inside the problem folder.

---

## 5. Canonical Language Identifiers

Owned by `core/solution_manager.py` (`LANGUAGE_EXTENSIONS` & `LANGUAGE_DISPLAY_NAMES`):

| Canonical Key | File Extension | Display Name |
| :--- | :--- | :--- |
| `cpp` | `.cpp` | `C++` |
| `python` | `.py` | `Python` |
| `java` | `.java` | `Java` |
| `javascript` | `.js` | `JavaScript` |
| `csharp` | `.cs` | `C#` |

- Note: LeetCode's API often returns `python3` or display names like `Python3`, `C++`, `C#`. The extension normalizes `python3` → `python`, `c++` → `cpp`, `c#` → `csharp`, etc.
- **Phase 19 Restriction**: Only the 5 canonical keys (`cpp`, `python`, `java`, `javascript`, `csharp`) are repository-compatible for initial synchronization. Additional languages may be recognized and displayed in the UI (`repositoryCompatible: false`), but MUST NOT be written to `.leetsync-state.json` or synced until desktop `HealthManager` and `SolutionManager` compatibility for those extensions is verified.

---

## 6. README Structure

### Problem README (`<folder_name>/README.md`)
Owned by `core/readme_manager.py` (desktop) and `chrome-extension/core/readme-manager.js` (extension):
- Per-language explanation sections are delimited by `<!-- LEETSYNC:LANG:<lang>:START --> ... <!-- LEETSYNC:LANG:<lang>:END -->` so updating one language preserves other languages' explanations across both desktop and extension updates.
- Optional unmanaged user content delimited by `<!-- LEETSYNC:USER:START --> ... <!-- LEETSYNC:USER:END -->` is preserved by both clients.
- Sections joined by `\n\n---\n\n`:
  1. `# {problem_number}. {problem_title}`
  2. Badges: `![Difficulty](https://img.shields.io/badge/Difficulty-{label}-{color})  ![Language](https://img.shields.io/badge/Language-{encoded}-blue)`
     - Difficulty colors: `Easy` → `brightgreen`, `Medium` → `yellow`, `Hard` → `red`.
     - Language URL encoding: `+` → `%2B`, `#` → `%23`, ` ` → `%20`.
  3. `## Problem\n\n{metadata.url}`
  4. `## Language\n\n{display_name}`
  5. `## Explanation\n\n{explanation}` (if non-empty) OR `## Solution\n\n*(Add your solution explanation here.)*`
  6. `## My Notes\n\n{notes}` (omitted completely if `notes` is empty/whitespace)
  7. `---\n\n*Generated by LeetSync v1.0.0 — YYYY-MM-DD HH:MM UTC*`

### Repository Root README (`README.md`)
Owned by `core/repo_readme_manager.py`:
- Generated deterministically from `RepositoryState` (never parsed as input, **no timestamps**).
- Sections joined by `\n\n` + trailing `\n`:
  1. `# LeetSync — LeetCode Solutions Repository` + intro line
  2. `## Progress` table (`Total Solved`, `Easy`, `Medium`, `Hard`)
  3. `## Difficulty Distribution` with `🟢 Easy`, `🟡 Medium`, `🔴 Hard` counts and rounded percentages
  4. `## Language Distribution` table sorted descending by count (omitted if `language_counts` is empty)
  5. `## Recent Activity` table (top 5 most-recently-synced problems, computed by sorting `problems` by `last_synced` descending; links `./{folder_name}/README.md`)

---

## 7. Deduplication, Statistics & Recent Activity

Owned by `core/state_manager.py`:
- **Case A** (`problem_number` not in `problems`): `total_solved += 1`, difficulty count `+= 1`, `language_counts[lang] += 1`.
- **Case B** (`problem_number` in `problems` and `lang` in `languages`): `last_synced` and `notes` updated; **no counters incremented**.
- **Case C** (`problem_number` in `problems` and `lang` not in `languages`): `languages` gains `lang` (sorted), `language_counts[lang] += 1`; `total_solved` and difficulty counts **unchanged**.
- **Recent Activity**: Always computed dynamically by sorting `problems` by `last_synced` descending and taking `N` (5 for `RepoReadmeManager`). Never stored as a separate list in `.leetsync-state.json`.
- **No-op Detection**: If Case B and normalized file content (`\r\n` → `\n`, `.rstrip()`) and stripped `notes` match disk, sync aborts without writing or committing.

---

## 8. Commit Message & Repository Validation

Owned by `core/repository_manager.py` and `core/health_manager.py`:
- **Commit Message**: `LeetCode {problem_number}: {problem_title}` (e.g., `LeetCode 1: Two Sum`).
- **Health Checks** (for non-empty repos): `.git` exists, no merge/rebase/cherry-pick in progress, `.leetsync.json` exists, `.leetsync-state.json` exists and parses with `schema_version == 1`, and every problem folder and `solution.<ext>` listed in state exists on disk.
- **Authentication Boundary**: Extension uses GitHub App user access tokens (`Contents: Read & write`, `Metadata: Read-only`) scoped to authorized repositories via `/user/installations/{id}/repositories`. Repository files and `.leetsync-state.json` remain 100% compatible with LeetSync Desktop.

---

## 9. Documentation Discrepancies Found in Existing Repo

1. `README.md` lists a `database/` top-level directory, which does not exist; `core/database_manager.py` lives in `core/`.
2. `file_context.md` (lines 232–241) documents `ReadmeManager.generate(metadata, info, notes)` and `_section_solution()`, whereas `core/readme_manager.py` actually accepts `(metadata, info, explanation=None, notes=None)` and uses `_section_explanation(explanation)` (falling back to `## Solution` when `explanation` is empty).
