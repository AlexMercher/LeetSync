# Phase 17A.1 — Behavioural Audit & Architecture Reconciliation

> **NOTICE**: This document is an empirical behavioral audit of the LeetSync application as it exists today. No code was modified to create this report.

---

## Part 1 — Complete Application Lifecycle

Starting from terminal execution `python app.py`:

```
app.py:main()
  ↓
main.py:MainWindow.__init__()
  ↓
1. Core Managers Instantiated
  ↓
2. Startup Health Check & SQLite Cache Rebuild
  ↓
3. Central Widget & Sidebar Navigation Layout
  ↓
4. View Pages Instantiated
  ↓
5. QStackedWidget Assembly & Default Page Switch (switch_page(0))
  ↓
6. Theme Application & Window Display
```

### Exact Call Graph & Execution Order

1. **Entry Point (`app.py` line 5-13)**:
   - `app.py:main()` creates `QApplication(sys.argv)` and instantiates `MainWindow()`.

2. **Core Manager Instantiation (`main.py` lines 34-44)**:
   - `self.settings_manager = SettingsManager()` ([`core/settings_manager.py`](file:///d:/projects/Leetcode-Sync/core/settings_manager.py#L35)) — Loads `config/settings.json`.
   - `self.workspace_manager = WorkspaceManager(self.settings_manager)` ([`core/workspace_manager.py`](file:///d:/projects/Leetcode-Sync/core/workspace_manager.py#L40)) — Validates active workspace directory structure.
   - `self.database_manager = DatabaseManager(self.workspace_manager)` ([`core/database_manager.py`](file:///d:/projects/Leetcode-Sync/core/database_manager.py#L45)) — Initializes SQLite schema & migrations.
   - `self.repository_manager = RepositoryManager(self.workspace_manager, self.settings_manager)` ([`core/repository_manager.py`](file:///d:/projects/Leetcode-Sync/core/repository_manager.py#L45)) — Resolves `<workspace>/repository` path.
   - `self.solution_manager = SolutionManager(self.workspace_manager)` ([`core/solution_manager.py`](file:///d:/projects/Leetcode-Sync/core/solution_manager.py#L115)) — Owns folder & solution naming conventions.
   - `self.metadata_manager = MetadataManager()` ([`core/metadata_manager.py`](file:///d:/projects/Leetcode-Sync/core/metadata_manager.py#L40)) — Encapsulates GraphQL API & manual validation.
   - `self.readme_manager = ReadmeManager()` ([`core/readme_manager.py`](file:///d:/projects/Leetcode-Sync/core/readme_manager.py#L40)) — Generates problem README documents.
   - `self.template_manager = TemplateManager()` ([`core/template_manager.py`](file:///d:/projects/Leetcode-Sync/core/template_manager.py#L25)) — Loads starter code templates.
   - `self.state_manager = StateManager(self.workspace_manager)` ([`core/state_manager.py`](file:///d:/projects/Leetcode-Sync/core/state_manager.py#L89)) — Owns `.leetsync-state.json`.
   - `self.health_manager = HealthManager(self.repository_manager, self.state_manager)` ([`core/health_manager.py`](file:///d:/projects/Leetcode-Sync/core/health_manager.py#L128)) — Determines repository health mode.
   - `self.repo_readme_manager = RepoReadmeManager()` ([`core/repo_readme_manager.py`](file:///d:/projects/Leetcode-Sync/core/repo_readme_manager.py#L20)) — Generates repository root `README.md`.

3. **Startup Health Check & SQLite Cache Rebuild (`main.py` lines 50-54)**:
   - `health_report = self.health_manager.check_repository_health()` ([`core/health_manager.py` line 138](file:///d:/projects/Leetcode-Sync/core/health_manager.py#L138)).
   - If `health_report.healthy` or `mode in ("online", "offline")`:
     - `startup_state = self.state_manager.load_state()` ([`core/state_manager.py` line 103](file:///d:/projects/Leetcode-Sync/core/state_manager.py#L103)).
     - If `startup_state`: `self.database_manager.rebuild_cache_from_state(startup_state)` ([`core/database_manager.py` line 259](file:///d:/projects/Leetcode-Sync/core/database_manager.py#L259)) clears disposable SQLite tables and re-populates them from `.leetsync-state.json`.

4. **View Creation (`main.py` lines 79-99)**:
   - `self.dashboard_view = DashboardView(...)` ([`views/dashboard_view.py`](file:///d:/projects/Leetcode-Sync/views/dashboard_view.py#L60)).
   - `self.new_solution_view = NewSolutionView(...)` ([`views/new_solution_view.py`](file:///d:/projects/Leetcode-Sync/views/new_solution_view.py#L188)).
   - `self.history_view = HistoryView(...)` ([`views/history_view.py`](file:///d:/projects/Leetcode-Sync/views/history_view.py#L55)).
   - `self.statistics_view = StatisticsView(...)` ([`views/statistics_view.py`](file:///d:/projects/Leetcode-Sync/views/statistics_view.py#L60)).
   - `self.settings_view = SettingsView(...)` ([`views/settings_view.py`](file:///d:/projects/Leetcode-Sync/views/settings_view.py#L40)).

5. **Navigation & Initial Page Switch (`main.py` lines 135-155)**:
   - Calls `self.switch_page(0)`:
     - Sets `self.stacked_widget.setCurrentIndex(0)` (DashboardView).
     - Calls `dashboard_view.refresh_ui()` to display statistics cards and repository status.
     - Updates sidebar navigation button active states.
   - Calls `apply_saved_theme(self.settings_manager, self)` ([`ui/bootstrap.py`](file:///d:/projects/Leetcode-Sync/ui/bootstrap.py#L30)).
   - Application enters Qt event loop `app.exec()`.

---

## Part 2 — New Solution Pipeline

Full step-by-step execution flow when creating and syncing a solution:

```
[UI Action: Click "Fetch Metadata"]
  ↓ NewSolutionView._on_fetch()
  ↓ FetchWorker.run() -> MetadataManager.detect_and_fetch()
  ↓ NewSolutionView._on_fetch_result() -> _populate_preview()

[UI Action: Click "Create Solution"]
  ↓ NewSolutionView._on_create()
  ├─ Step 0: Check noop via StateManager.is_noop()
  ├─ Step 0b: Check solution_folder_exists() -> Prompt if folder exists
  ├─ Step 1: Read editor contents (source of truth)
  ├─ Step 1b: If initializing mode -> Write repo_path / .leetsync.json
  ├─ Step 2: SolutionManager.create_solution(info) -> Create 0001-two-sum/ folder
  ├─ Step 3: SolutionManager.write_solution_file(info, content) -> Write solution.py
  ├─ Step 4: ReadmeManager.generate() -> Generate problem README
  ├─ Step 5: SolutionManager.write_readme() -> Write 0001-two-sum/README.md
  ├─ Step 5b: NewSolutionView._finalize_state_and_readme()
  │     ├─ StateManager.load_state() -> Get current state
  │     ├─ StateManager.detect_sync_case() -> Case A / B / C
  │     ├─ StateManager.apply_sync_case_a/b/c() -> Produce new_state
  │     ├─ StateManager.save_state(new_state) -> Write .leetsync-state.json
  │     └─ RepoReadmeManager.generate() & write() -> Write repository root README.md
  ├─ Step 6: RepositoryManager.validate_solution() -> Pre-commit validation gate
  └─ NewSolutionView._show_success() -> Mark editor clean, display Sync panel

[UI Action: Click "Sync to GitHub"]
  ↓ NewSolutionView._on_sync()
  ├─ Re-run _finalize_state_and_readme() -> Verify disk state updated
  ├─ Build SyncRequest(folder_path, solution_file, readme_file, commit_request)
  └─ Launch SyncWorker(repository_manager, sync_request)

[SyncWorker Thread Execution]
  ↓ RepositoryManager.sync_solution(sync_request)
  ├─ RepositoryManager.stage_solution() -> git add solution folder + .leetsync-state.json + README.md + .leetsync.json
  ├─ RepositoryManager.commit_solution() -> git commit -m "..."
  └─ RepositoryManager.push_solution() -> git push

[SyncWorker Result]
  ↓ NewSolutionView._on_sync_result(PushResult(success=True))
  ├─ DatabaseManager.rebuild_cache_from_state(latest_state) -> Atomically update SQLite
  └─ Clear form pointers (_last_creation_result = None, _last_problem_info = None)

[Tab Switch Navigation]
  ↓ MainWindow.switch_page(index) -> Calls .refresh() / .refresh_ui() on active view
```

### Table of Pipeline Operations

| Step | Responsible Class | Responsible Function | Files Modified | Returned Object |
| :--- | :--- | :--- | :--- | :--- |
| **1. Metadata Fetch** | `MetadataManager` | `detect_and_fetch()` | None | `MetadataResult` |
| **2. Manual Fallback** | `MetadataManager` | `validate_manual_entry()` | None | `MetadataResult` |
| **3. Folder Creation** | `SolutionManager` | `create_solution()` | `repository/0001-two-sum/` | `SolutionCreationResult` |
| **4. Solution Write** | `SolutionManager` | `write_solution_file()` | `.../0001-two-sum/solution.py` | `WriteSolutionResult` |
| **5. Problem README** | `SolutionManager` | `write_readme()` | `.../0001-two-sum/README.md` | `WriteReadmeResult` |
| **6. State Finalization** | `StateManager` | `save_state()` | `repository/.leetsync-state.json` | `StateWriteResult` |
| **7. Repo README** | `RepoReadmeManager` | `write()` | `repository/README.md` | `None` |
| **8. Pre-commit Check** | `RepositoryManager` | `validate_solution()` | None | `ValidationResult` |
| **9. Git Staging** | `RepositoryManager` | `stage_solution()` | Git Index | `StageResult` |
| **10. Git Commit** | `RepositoryManager` | `commit_solution()` | `.git` HEAD | `CommitResult` |
| **11. Git Push** | `RepositoryManager` | `push_solution()` | Remote GitHub | `PushResult` |
| **12. Cache Rebuild** | `DatabaseManager` | `rebuild_cache_from_state()` | `database/leetsync.db` | `DatabaseTransactionResult` |
| **13. Dashboard Refresh** | `DashboardView` | `refresh_ui()` | None | `None` |
| **14. History Refresh** | `HistoryView` | `refresh()` | None | `None` |
| **15. Statistics Refresh** | `StatisticsView` | `refresh()` | None | `None` |

---

## Part 3 — Multi-language Behaviour

### Scenario: Problem #1 ("Two Sum") already exists in C++ (`solution.cpp`), user submits Python (`solution.py`).

1. **Folder Lookup**:
   - `SolutionManager.generate_folder_name(info)` returns `"0001-two-sum"`.
   - `SolutionManager.solution_folder_exists(info)` checks if `repository/0001-two-sum` exists on disk.
   - Returns `True`.

2. **Folder Prompt**:
   - `NewSolutionView._on_create()` detects folder exists and shows `QMessageBox`:
     `"A solution folder for #1 already exists. Continuing will overwrite all files in that folder. Proceed?"`
   - If user selects "Yes": Execution continues.
   - `SolutionManager.create_solution(info)` runs `folder_path.mkdir(parents=True, exist_ok=True)`. The existing folder and `solution.cpp` are preserved.

3. **File Creation**:
   - `SolutionManager.write_solution_file(info, editor_content)` creates `repository/0001-two-sum/solution.py`.
   - `SolutionManager.write_readme()` overwrites `repository/0001-two-sum/README.md` with updated problem details.

4. **Case A/B/C Detection**:
   - `NewSolutionView._finalize_state_and_readme()` calls `StateManager.detect_sync_case(1, "python", current_state)`.
   - `detect_sync_case` inspects `current_state.problems`:
     - Problem #1 exists in `current_state.problems`.
     - `languages` tuple contains `("cpp",)`.
     - `"python"` is NOT in `("cpp",)`.
   - Returns **Case C** ("same problem, new language").

5. **State Mutation**:
   - `StateManager.apply_sync_case_c(problem_number=1, new_language="python", state=current_state)`:
     - `total_solved` remains unchanged.
     - `easy_count`, `medium_count`, `hard_count` remain unchanged.
     - `language_counts["python"]` is incremented by 1 (`language_counts` updated).
     - Problem #1 entry's `languages` tuple is updated from `("cpp",)` to `("cpp", "python")`.
     - `last_synced` is updated to current UTC timestamp.
   - `StateManager.save_state(new_state)` writes updated JSON to `repository/.leetsync-state.json`.

6. **README & Git Sync**:
   - `RepoReadmeManager.generate(new_state)` updates root `README.md` language breakdown statistics table.
   - `RepositoryManager.stage_solution()` stages `0001-two-sum/solution.py`, `0001-two-sum/README.md`, `.leetsync-state.json`, and root `README.md`.
   - `RepositoryManager.commit_solution()` creates a single atomic commit.
   - `RepositoryManager.push_solution()` pushes commit to GitHub remote.

### Explicit Answers to Part 3 Questions

1. **Which function decides Case A/B/C?**
   - `StateManager.detect_sync_case(problem_number, language, state)` ([`core/state_manager.py` line 196](file:///d:/projects/Leetcode-Sync/core/state_manager.py#L196)).
2. **What happens if folder already exists?**
   - `NewSolutionView._on_create()` opens a `QMessageBox` confirmation modal asking whether to proceed. If accepted, `mkdir(exist_ok=True)` is called; existing files remain in the folder unless explicitly overwritten by name.
3. **What happens if `cpp` exists?**
   - `solution.cpp` remains in the solution folder untouched. `solution.py` is written alongside it.
4. **What happens if `py` exists?**
   - If user submits Python again, `detect_sync_case` returns **Case B** ("same problem, same language"). `solution.py` is overwritten with the new editor content. State counters remain unchanged; only `last_synced` and `notes` are updated.
5. **What happens if both exist?**
   - Both `solution.cpp` and `solution.py` sit side-by-side in `0001-two-sum/`. State entry has `languages=("cpp", "python")`.
6. **What happens if same language already exists?**
   - Case B applies. Counters remain unchanged. Solution file and problem `README.md` are overwritten.
7. **What happens if a different language exists?**
   - Case C applies. `languages` tuple is expanded. `language_counts` for new language increments. `total_solved` and difficulty counters are NOT changed.

---

## Part 4 — Existing Folder Behaviour

Suppose repository contains:
```
repository/
  0001-two-sum/
    solution.cpp
    README.md
```
User submits `solution.py` for Problem #1.

### Step-by-Step Code Execution Path

1. **`NewSolutionView._on_create()` (Step 0)**:
   - Calls `self.solution_manager.solution_folder_exists(info)`.
   - Evaluates to `True`.
   - Opens `QMessageBox.question("Solution Already Exists", "Continuing will overwrite all files in that folder. Proceed?")`.
   - If user clicks "No": Execution aborts cleanly (returns `None`).
   - If user clicks "Yes": Execution proceeds to Step 2.

2. **`SolutionManager.create_solution()` (Step 2)**:
   - Calls `folder_path.mkdir(parents=True, exist_ok=True)`.
   - `mkdir(exist_ok=True)` succeeds silently without touching existing files.
   - `solution.cpp` **remains intact** in `repository/0001-two-sum/`.

3. **`SolutionManager.write_solution_file()` (Step 3)**:
   - Writes `repository/0001-two-sum/solution.py` via atomic temporary file rename (`os.replace`).
   - `solution.cpp` is **NOT deleted or modified**.

4. **`SolutionManager.write_readme()` (Step 5)**:
   - Overwrites `repository/0001-two-sum/README.md` with new problem README generated for `solution.py`.

### Definitive Answers

- **Does it overwrite?** It overwrites `README.md` and `solution.py` (if `solution.py` existed). It does **NOT** overwrite `solution.cpp`.
- **Does it abort?** Only if the user clicks "No" on the `QMessageBox` prompt.
- **Does it throw exception?** No.
- **Does it treat as duplicate?** It triggers Case C in `StateManager` ("same problem, new language").
- **Does it create second folder?** No. It reuses `0001-two-sum/`.
- **Does it reject because folder exists?** No. It prompts the user for confirmation and proceeds if accepted.

---

## Part 5 — Repository State

### Complete Timeline of `.leetsync-state.json`

```
[Application Startup]
  ↓ StateManager.load_state() reads repository/.leetsync-state.json
  ↓ DatabaseManager.rebuild_cache_from_state() populates SQLite UI cache

[User Clicks "Create Solution"]
  ↓ NewSolutionView._finalize_state_and_readme() runs
  ├─ 1. LOAD: StateManager.load_state() reads current disk state
  ├─ 2. DETECT: StateManager.detect_sync_case() determines Case A / B / C
  ├─ 3. MUTATE: StateManager.apply_sync_case_a/b/c() constructs new RepositoryState
  └─ 4. SAVE: StateManager.save_state(new_state) writes .leetsync-state.json via atomic tempfile rename

[User Clicks "Sync to GitHub"]
  ↓ NewSolutionView._on_sync() verifies disk state
  ↓ RepositoryManager.stage_solution()
  ├─ 5. STAGE: git add repository/.leetsync-state.json into Git index
  ↓ RepositoryManager.commit_solution()
  ├─ 6. COMMIT: git commit captures .leetsync-state.json in HEAD commit
  ↓ RepositoryManager.push_solution()
  └─ 7. PUSH: git push transmits commit to remote GitHub repository

[Post-Push Execution]
  ↓ NewSolutionView._on_sync_result()
  ├─ 8. RELOAD: StateManager.load_state() reads finalized state from disk
  └─ 9. REBUILD: DatabaseManager.rebuild_cache_from_state() updates SQLite
```

---

## Part 6 — README Behaviour

### 1. Problem README (`repository/<folder_name>/README.md`)
- **When Created**: Generated during Step 4/5 of solution creation by `ReadmeManager.generate()` and written by `SolutionManager.write_readme()`.
- **When Regenerated**: Regenerated whenever a solution is created or re-submitted for that problem.
- **When Overwritten**: Overwritten atomically on disk via `write_readme()` during every solution creation/update in that folder.
- **When Skipped**: Never skipped during solution creation.
- **Case B Behaviour**: Regenerated and overwritten with latest notes/metadata.
- **Case C Behaviour**: Regenerated and overwritten to reflect updated problem state.

### 2. Repository Root README (`repository/README.md`)
- **When Created**: Generated during initial repository bootstrapping or during Step 5b of `_finalize_state_and_readme()`.
- **When Regenerated**: Regenerated whenever `_finalize_state_and_readme()` runs before Git staging.
- **When Overwritten**: Overwritten via `RepoReadmeManager.write()` before `RepositoryManager.stage_solution()` executes.
- **When Skipped**: Skipped if `RepoReadmeManager` or `repo_path` is not initialized.
- **Case B Behaviour**: Regenerated from updated `RepositoryState` (reflecting updated `last_synced` timestamp).
- **Case C Behaviour**: Regenerated from updated `RepositoryState` (reflecting updated language breakdown table).

---

## Part 7 — SQLite Behaviour

### Execution Timeline

1. **Written / Rebuilt**:
   - On application startup (`main.py` lines 50-54) if repository health is `online` or `offline`.
   - Post-push in `NewSolutionView._on_sync_result()` after `PushResult(success=True)`.
   - Executed via `DatabaseManager.rebuild_cache_from_state(state)` ([`core/database_manager.py` line 259](file:///d:/projects/Leetcode-Sync/core/database_manager.py#L259)).

2. **Cleared**:
   - `rebuild_cache_from_state()` executes `DELETE FROM recent_submissions` inside an atomic SQL transaction before re-populating rows.

3. **Queried**:
   - `DashboardView.refresh_ui()` queries `statistics_snapshot()` and `recent_history()`.
   - `HistoryView.refresh()` queries `recent_history()`.
   - `StatisticsView.refresh()` queries `statistics_snapshot()`.
   - Queries are triggered on tab navigation (`MainWindow.switch_page()`) or page show events.

### Authoritative Status

> **SQLite is purely a disposable UI cache. Git and `.leetsync-state.json` are 100% authoritative.**

**Code Evidence**:
- `DatabaseManager` docstring ([`core/database_manager.py` lines 14-16](file:///d:/projects/Leetcode-Sync/core/database_manager.py#L14)):
  > *"Architectural invariants: SQLite is a UI cache. Git is authoritative."*
- `main.py` lines 49-54 ([`main.py` lines 49-54](file:///d:/projects/Leetcode-Sync/main.py#L49)):
  > *"SQLite is a disposable cache — .leetsync-state.json is authoritative."*
- `DatabaseManager.rebuild_cache_from_state()` clears SQLite tables and completely rebuilds them from `RepositoryState` on demand.

---

## Part 8 — Repository Health State Machine

`HealthManager.check_repository_health()` ([`core/health_manager.py` line 138](file:///d:/projects/Leetcode-Sync/core/health_manager.py#L138)) determines operational mode via 6 ordered health checks.

```
                  [Check repo_path]
                     │         │
             Missing │         │ Exists
                     ▼         ▼
             not_configured  [Check .git & Operations]
                                │         │
                        Missing │         │ Exists
                                ▼         ▼
                            protected   [Check Items Outside .git]
                                           │         │
                                   0 Items │         │ >0 Items
                                           ▼         ▼
                                     initializing  [Validate Identity & State Markers]
                                                      │         │
                                               Failed │         │ Passed
                                                      ▼         ▼
                                                  protected   [Check Remote Connectivity]
                                                                 │         │
                                                       Unreachable │         │ Reachable
                                                                   ▼         ▼
                                                                offline   online
```

### Health Mode Breakdown

| Health Mode | Entry Condition | Detected By | Disabled UI Elements | Allowed Operations |
| :--- | :--- | :--- | :--- | :--- |
| `not_configured` | Workspace root or `repository/` directory missing. | `HealthManager.check_repository_health()` (Step 0) | Create Solution, Sync, Push | Workspace Setup, Settings, Theme Change |
| `initializing` | `.git` exists AND zero files/folders exist outside `.git/`. | `HealthManager.check_repository_health()` (Step 3) | None | Create Solution, Solution Sync, Bootstrap markers, Workspace Change |
| `online` | `.git` exists, markers valid, state valid, remote GitHub reachable. | `HealthManager.check_repository_health()` (Step 6) | None | All operations permitted |
| `offline` | `.git` exists, markers valid, state valid, remote GitHub unreachable. | `HealthManager.check_repository_health()` (Step 6) | Push to Remote | Create Solution, Local Commit, History, Stats, Settings |
| `protected` | Missing `.git`, operation in progress, corrupted state JSON, or foreign unmanaged files exist outside `.git/`. | `HealthManager.check_repository_health()` (Steps 1, 2, 4, 5) | Create Solution, Sync, Push | Settings, History, Stats, Workspace Change, Silent Restore |

---

## Part 9 — Workspace Behaviour

1. **User Changes Workspace**:
   - `SettingsView` calls `WorkspaceManager.set_workspace_path(new_path)`.
   - `config/settings.json` is updated.
   - Core managers update internal `repo_path` pointers to `<new_workspace>/repository`.
   - `HealthManager.check_repository_health()` re-evaluates health for the new directory.

2. **User Changes Repository / Git Remote URL**:
   - `RepositorySetupDialog` prompts for Git repository URL and branch.
   - `RepositoryManager.provision_repository(url, branch)`:
     - Verifies destination `<workspace>/repository`.
     - Refuses to overwrite foreign repositories if unmanaged files exist.
     - Clones repository via Git CLI `git clone <url>`.
     - Validates `.git` creation.

3. **User Reopens Application**:
   - `MainWindow.__init__()` loads saved workspace from `config/settings.json`.
   - Runs startup health check.
   - Rebuilds SQLite cache from `.leetsync-state.json` if health is `online` or `offline`.

---

## Part 10 — Reconciliation (Intended vs. Actual Mismatches)

| Area | Intended Architecture | Actual Implementation | Status / Correct? |
| :--- | :--- | :--- | :--- |
| **Transaction Boundary** | State file and root README must be written to disk BEFORE staging so single commit captures all files. | `_finalize_state_and_readme()` writes state and root README to disk before `stage_solution()`. | **CORRECT** (Phase 17A verified) |
| **Working Tree Cleanliness** | `git status --porcelain` must be empty immediately after push. | `git status --porcelain` returns `""` post-sync. No post-push file modifications occur. | **CORRECT** (Phase 17A verified) |
| **Tab Navigation Refresh** | Switching tabs must immediately refresh History, Statistics, and Dashboard views. | `MainWindow.switch_page(index)` explicitly calls `widget.refresh()` / `widget.refresh_ui()`. | **CORRECT** (Phase 17A.1 fix) |
| **SQLite Single Authority** | SQLite is purely a cache populated from `.leetsync-state.json`. `PersistWorker` must not duplicate state entries. | `_on_sync_result` calls `rebuild_cache_from_state(latest_state)` directly without running duplicate DB inserts. | **CORRECT** (Phase 17A.1 fix) |
| **Workspace Ownership** | Workspace owns `<workspace>/repository`. Repository path is immutable in UI. | `WorkspaceManager` strictly enforces `<workspace>/repository`. | **CORRECT** (Phase 16.2 verified) |
| **Foreign Repo Protection** | Provisioning stops if foreign files exist without markers. Never deletes foreign repo. | `HealthManager` reports `protected`. Provisioning halts with user diagnostic warning. | **CORRECT** (Phase 16.2 verified) |

---

## Part 11 — Dead States Analysis

| Dead State | How User Enters It | Can User Recover? | Recovery Method or Reason |
| :--- | :--- | :--- | :--- |
| **Folder Already Exists** | User creates solution for a problem number whose folder (`NNNN-slug/`) already exists on disk. | **YES** | User is prompted with `QMessageBox`. Clicking "Yes" overwrites/updates files; clicking "No" cancels. |
| **Same Language Resubmission** | User syncs a problem with the same language as an existing submission. | **YES** | Handled seamlessly as **Case B**. Overwrites solution file and updates `last_synced`/`notes`. |
| **Different Language Addition** | User syncs a problem with a new language. | **YES** | Handled seamlessly as **Case C**. Appends language to folder and state without incrementing problem count. |
| **Protected Mode (Corrupted State JSON)** | Manual edit or disk corruption corrupts `.leetsync-state.json`. | **YES** | HealthManager attempts `git checkout HEAD -- .leetsync-state.json`. User can also run Git restore or clear repo. |
| **Protected Mode (Foreign Files)** | User copies non-LeetSync files into `<workspace>/repository` before initializing. | **YES** | User clears foreign files manually or selects a clean workspace directory in Settings. |
| **Protected Mode (Missing `.git`)** | User deletes `.git` folder inside repository. | **YES** | User opens `RepositorySetupDialog` to re-clone or re-initialize Git repository. |
| **Offline Mode** | Internet connection drops or GitHub remote is unreachable. | **YES** | Local solution creation and local Git commits remain fully functional. Pushes resume when online. |
| **Pending Push** | Git commit succeeds locally but network push fails or is offline. | **YES** | User clicks "Sync to GitHub" when connection is restored to push local commit. |

---

## Part 12 — Phase 18 Chrome Extension Foundation (Independent Runtime)

- **Runtime Independence**: `chrome-extension/` runs as a standalone Manifest V3 extension with zero build step and zero runtime dependency on Python/Qt.
- **No Auto-Sync**: Extraction and synchronization are never triggered automatically on LeetCode submission; extraction runs only on explicit user action from the extension popup.
- **Strict Code Source Separation**: Mode A (`accepted_submission`) verifies problem slug, `Accepted` status, language, and non-empty code, and never silently substitutes Mode B (`editor`) code on failure.
- **Phase 19–20 Atomic Sync, One-Click & Interoperability**: Opening the popup on a supported LeetCode problem auto-initiates synchronization when configured (pausing only for `Ask every time`, manual/AI review, repo init, or duplicate overwrite). `SyncManager` binds jobs to `(account, repo, branch, problem, language, codeSource)` and overwrite approvals to both solution and README SHAs, uses GitHub Compare API ancestry checks for ambiguous ref updates, and preserves per-language `LEETSYNC:LANG` and `LEETSYNC:USER` README blocks across desktop and extension round-trips.

