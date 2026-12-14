# LeetSync Project File Context

This document provides a comprehensive overview of every file in the LeetSync workspace, detailing its single-line intention along with its classes, functions, parameters, and purpose.

---

## Workspace Root Files

### `app.py`
- **Intention**: Serves as the entry point script for initializing and running the LeetSync Qt GUI application.
- **Functions**:
  - `main()`: Instantiates `QApplication`, initializes `MainWindow`, displays the window, and starts the event loop.

### `main.py`
- **Intention**: Defines the main application window, constructs all core manager instances using Dependency Injection, and manages UI navigation.
- **Classes & Methods**:
  - `MainWindow(QMainWindow)`: Primary application window organizing sidebar navigation and stacked view pages.
    - `__init__()`: Constructs all managers (SettingsManager → WorkspaceManager → DatabaseManager → RepositoryManager → SolutionManager → MetadataManager → ReadmeManager → TemplateManager → **StateManager → HealthManager → RepoReadmeManager** *(Phase 16)*), sets up window, builds sidebar and stacked widget, applies theme.
    - `switch_page(index: int)`: Switches the active page on the stacked widget by index and updates sidebar button active properties.
    - `closeEvent(event)`: Propagates close to NewSolutionView for unsaved-changes guard.

### `requirements.txt`
- **Intention**: Declares third-party Python package dependencies required by LeetSync (PySide6, GitPython, requests, beautifulsoup4, lxml, Markdown, python-dotenv, SQLAlchemy, platformdirs).
- **Functions / Classes**: None (declarative dependency specification).

### `README.md`
- **Intention**: Provides documentation for the LeetSync project, architecture, features, and setup instructions.
- **Functions / Classes**: None (Markdown documentation).

---

## Core Subsystem (`core/`)

### `core/__init__.py`
- **Intention**: Marks the `core` folder as a Python package.
- **Functions / Classes**: None.

### `core/domain.py`
- **Intention**: Shared domain objects (frozen dataclasses) that sit at the bottom of the dependency graph with no cross-module imports.
- **Classes**:
  - `DatabaseTransactionResult`: Immutable dataclass (`success`, `message`, `error`) returned by every DatabaseManager write method.
  - `SyncRecord`: Immutable dataclass (`problem_number`, `problem_title`, `difficulty`, `language`, `commit_hash`, `branch`, `commit_message`, `submission_time`) constructed ONLY after Git push succeeds.
  - `HistoryEntry`: Immutable dataclass (same fields as SyncRecord) returned by `DatabaseManager.recent_history()`.
  - `LanguageStatistics`: Immutable dataclass (`language`, `count`) representing per-language submission count.
  - `StatisticsSnapshot`: Immutable dataclass (`total_submissions`, `easy`, `medium`, `hard`, `languages: tuple[LanguageStatistics, ...]`, `last_submission`) returned by `DatabaseManager.statistics_snapshot()`.
  - `ProblemStateEntry` *(Phase 16)*: Immutable dataclass (`problem_number`, `problem_slug`, `problem_title`, `difficulty`, `languages: tuple[str,...]`, `folder_name`, `last_synced`, `notes`) representing one problem's record in `.leetsync-state.json`.
  - `RepositoryState` *(Phase 16)*: Immutable dataclass (`schema_version`, `total_solved`, `easy_count`, `medium_count`, `hard_count`, `language_counts: tuple`, `problems: tuple[ProblemStateEntry,...]`, `last_synced`, `pending_push`, `pending_commit_hash`, `pending_since`) representing the full in-memory state file.
  - `StateWriteResult` *(Phase 16)*: Immutable dataclass (`success`, `message`, `error`) returned by `StateManager.save_state()`.
  - `DeletionResult` *(Phase 16)*: Immutable dataclass (`success`, `message`, `decremented_total`, `decremented_difficulty`, `decremented_languages`, `new_state`, `error`) returned by `StateManager.apply_deletion()`.

### `core/git_manager.py`
- **Intention**: Placeholder stub module reserved for future Git helper utilities.
- **Classes**:
  - `GitManager`: Stub class for legacy/future Git operations.

### `core/settings_manager.py`
- **Intention**: Serves as the single source of truth for loading, updating, and saving application settings in JSON format.
- **Classes & Methods**:
  - `SettingsManager`: Manages persistent user configuration settings stored in `config/settings.json`.
    - `__init__()`: Initializes file paths, internal settings dictionary, and loads configuration on startup.
    - `_get_default_settings() -> Dict[str, Any]`: Returns the baseline default dictionary for workspace, git, ui, and leetcode settings.
    - `load_settings()`: Reads settings from `config/settings.json` or writes default values if the file is missing or corrupted.
    - `_merge_defaults(defaults: Dict[str, Any], loaded: Dict[str, Any]) -> Dict[str, Any]`: Recursively merges loaded JSON values over default settings dictionary.
    - `save_settings()`: Persists the in-memory settings dictionary to `config/settings.json`.
    - `get(section: str, key: str) -> Any`: Retrieves a specific configuration value by section and key.
    - `set(section: str, key: str, value: Any)`: Sets a specific configuration value in memory under section and key.
    - `get_all() -> Dict[str, Any]`: Returns a deep copy of all current settings.
    - `reset_to_defaults()`: Resets in-memory settings dictionary back to default values without saving to disk.

### `core/workspace_manager.py`
- **Intention**: Serves as canonical path authority preventing directory traversal and ensuring workspace layout structure.
- **Classes & Methods**:
  - `WorkspaceManager`: Controls initialization, directory layout, path validation, and security of the workspace folder.
    - `__init__(settings_manager: SettingsManager)`: Initializes workspace manager with injected settings manager dependency and loads root path.
    - `load_workspace()`: Resolves workspace root path from settings and validates directory structure existence.
    - `_check_nested_git(path: Path)`: Warns if the workspace root is nested within an existing external Git repository.
    - `initialize_workspace(root_path: str) -> bool`: Creates workspace folder layout (`config`, `database`, `logs`, `cache`, `temp`, `repository`) and updates settings.
    - `_ensure_structure()`: Creates missing workspace subdirectories securely inside workspace root.
    - `get_workspace_root() -> Optional[Path]`: Returns resolved absolute path to the workspace root directory.
    - `get_safe_path(sub_path: str) -> Optional[Path]`: Resolves a sub-path securely ensuring it remains strictly inside workspace root (prevents `..` traversal).
    - `get_database_path() -> Optional[Path]`: Returns safe path to `database/leetsync.db`.
    - `get_repository_path() -> Optional[Path]`: Returns safe path to `repository/` directory.
    - `is_valid() -> bool`: Returns `True` if workspace root exists and is an accessible directory.

### `core/database_manager.py`
- **Intention**: Manages SQLite connection life cycles, schema creation, schema migration, transaction execution, and database error logging; returns structured result objects (DatabaseTransactionResult).
- **Classes & Methods**:
  - `DatabaseManager`: Authoritative database interface using short-lived connections and explicit foreign keys.
    - `__init__(workspace_manager: WorkspaceManager)`: Stores workspace manager reference, resolves database path, and initializes tables.
    - `database_exists() -> bool`: Checks whether the SQLite database file exists on disk.
    - `_get_connection()`: Opens short-lived SQLite connection with `PRAGMA foreign_keys = ON`.
    - `initialize_database()`: Executes DDL transaction creating database tables and seeds metadata row.
    - `create_tables()`: Creates `metadata` and `recent_submissions` tables if absent.
    - `_initialize_metadata()`: Inserts the default metadata row (id=1, all counters=0) if missing.
    - `_migrate_schema()`: Applies additive `ALTER TABLE ADD COLUMN` migrations for Phase 13 columns.
    - `record_successful_sync(record: SyncRecord) -> DatabaseTransactionResult`: Atomically inserts into `recent_submissions`, enforces 10-row cap, and increments durable difficulty + total counters in `metadata`.
    - `record_submission(record: SyncRecord) -> DatabaseTransactionResult`: Alias for `record_successful_sync()`.
    - `recent_history() -> List[HistoryEntry]`: Returns last 10 submissions as `HistoryEntry` objects newest first.
    - `statistics_snapshot() -> StatisticsSnapshot`: Builds aggregate statistics from `metadata` (durable counters) and `recent_submissions` (language distribution, last submission).
    - `clear_history() -> DatabaseTransactionResult`: Clears rolling window and resets all counters to 0 in a single transaction.
    - `get_total_submission_count() -> int`: Legacy accessor for total submission count.
    - `get_recent_submissions() -> List[Dict[str, Any]]`: Legacy raw-dict accessor for recent submissions.
    - `clear_recent_history()`: Legacy clear method (rolling window only, no counter reset).

### `core/repository_manager.py`
- **Intention**: Handles Git repository status inspection, pre-commit validation, cloning, staging, committing, and pushing solutions.
- **Classes & Methods**:
  - `RepositoryStatus`: Immutable dataclass (`branch`, `ahead`, `behind`, `modified_files`, `untracked_files`, `clean`) snapshotting Git state.
  - `CommitRequest`: Immutable dataclass (`message`, `author_name`, `author_email`) carrying commit details.
  - `CommitResult`: Immutable dataclass (`success`, `message`, `commit_hash`, `branch`, `error`) returned by commit operations.
  - `PushResult`: Immutable dataclass (`success`, `message`, `remote`, `branch`, `commit_hash`, `error`) returned by push/sync operations.
  - `ValidationResult`: Immutable dataclass (`success`, `message`, `failed_checks`, `error`) returned by pre-commit validation.
  - `ProvisionResult`: Dataclass (`success`, `message`, `repository_path`, `remote_url`, `branch`, `error`) returned by repository clone provisioning.
  - `SyncRequest`: Immutable dataclass (`folder_path`, `solution_file`, `readme_file`, `folder_name`, `commit_request`, `remote_name`) collapsing sync parameters.
  - `FetchResult` *(Phase 16)*: Immutable dataclass (`success`, `message`, `error`) returned by `fetch_remote()`.
  - `DivergenceStatus` *(Phase 16)*: Immutable dataclass (`ahead`, `behind`, `can_fast_forward`, `diverged`) snapshotting local vs remote branch divergence.
  - `PullResult` *(Phase 16)*: Immutable dataclass (`success`, `message`, `error`) returned by `fast_forward_pull()`.
  - `RepositoryManager`: Core manager for Git operations, repository provisioning, and pre-commit validation checks. Does NOT depend on DatabaseManager.
    - `__init__(workspace_manager, settings_manager)`: Injects manager dependencies and reloads repository reference.
    - `refresh_repository()`: Updates cached repository path reference from workspace manager.
    - `validate_repository_path() -> bool`: Returns `True` if repository path exists and is a directory.
    - `repository_exists() -> bool`: Alias for `validate_repository_path()`.
    - `is_git_repository() -> bool`: Returns `True` if `.git` folder exists inside repository directory.
    - `get_repository_name() -> str`: Returns repository directory name string or `"Not Set"`.
    - `get_default_branch() -> str`: Determines default branch by reading `.git/HEAD` or settings fallback.
    - `get_repository_status() -> str`: Returns human-readable status string.
    - `list_top_level_directories() -> List[str]`: Returns list of subdirectories in repository root.
    - `list_top_level_files() -> List[str]`: Returns list of files in repository root.
    - `rollback_partial_clone() -> bool`: Releases Git file handles (`gc.collect()`), sets write permissions on read-only objects, and retries deletion with exponential backoff to handle Windows `WinError 32` file locks.
    - `validate_remote_url(url: str) -> bool`: Validates remote Git repository accessibility via `git ls-remote`.
    - `provision_repository(url, branch, progress_callback) -> ProvisionResult`: Executes pre-clone diagnostics, pre-clone cleanup, git clone (with fallback without `--branch` for empty repos where remote branch does not exist yet), post-clone validation (accepts empty repos with `.git/`), structured stage logging, and handle release.
    - `build_commit_message(problem_number, problem_title) -> str`: Static method returning standard commit message format.
    - `validate_solution(folder_path, solution_file, readme_file, folder_name) -> ValidationResult`: Runs 8 pre-commit verification checks.
    - `stage_solution(folder_path, progress_callback) -> CommitResult`: Stages files within solution folder.
    - `commit_solution(request: CommitRequest, progress_callback) -> CommitResult`: Creates Git commit for staged changes.
    - `push_solution(remote_name, progress_callback) -> PushResult`: Pushes active branch to remote.
    - `repository_status() -> Optional[RepositoryStatus]`: Inspects Git repository and returns a snapshot.
    - `sync_solution(request: SyncRequest, progress_callback) -> PushResult`: 4-step composite pipeline (Validate → Stage → Commit → Push).
    - `check_remote_reachability(remote_name) -> bool` *(Phase 16)*: Returns True if remote is reachable; False means offline mode.
    - `fetch_remote(remote_name, progress_callback) -> FetchResult` *(Phase 16)*: Safe git fetch — never modifies working tree.
    - `get_diverge_status(remote_name) -> Optional[DivergenceStatus]` *(Phase 16)*: Compares local HEAD to tracking branch.
    - `fast_forward_pull(remote_name, progress_callback) -> PullResult` *(Phase 16)*: Fast-forward-only pull; refuses to merge.
    - `pending_push_exists() -> bool` *(Phase 16)*: Returns True if local branch is ahead of remote.
    - `detect_tracked_deletions(folder_path) -> List[str]` *(Phase 16)*: Returns tracked files in folder that would be deleted.

### `core/state_manager.py` *(Phase 16 — NEW)*
- **Intention**: Single owner of `.leetsync-state.json` — reads, writes, deduplication (A/B/C), deletion accounting, pending push management, no-op detection.
- **Classes & Functions**:
  - `StateManager`: Manages `.leetsync-state.json` with atomic writes and deterministic JSON serialization.
    - `__init__(workspace_manager: WorkspaceManager)`: Injects workspace manager for secure path resolution.
    - `load_state() -> Optional[RepositoryState]`: Reads and parses state file; returns None on missing or parse error.
    - `empty_state() -> RepositoryState`: Returns a valid empty RepositoryState (schema_version=1, all zeros).
    - `validate_schema(data: dict) -> bool`: Returns True if raw JSON has recognized schema version.
    - `save_state(state: RepositoryState) -> StateWriteResult`: Atomically writes state (UTF-8, LF, indent=2, sort_keys).
    - `detect_sync_case(problem_number, language, state) -> "A"|"B"|"C"`: Returns deduplication case.
    - `apply_sync_case_a(entry, state, synced_at) -> RepositoryState`: New problem — increments all counters.
    - `apply_sync_case_b(problem_number, language, notes, state, synced_at) -> RepositoryState`: Same problem/lang — updates last_synced and notes only.
    - `apply_sync_case_c(problem_number, new_language, state, synced_at) -> RepositoryState`: Same problem, new lang — increments language count only.
    - `apply_deletion(problem_number, state, language_to_remove) -> DeletionResult`: Full or partial deletion accounting.
    - `mark_pending_push(state, commit_hash) -> RepositoryState`: Sets pending_push=True for offline commit tracking.
    - `clear_pending_push(state) -> RepositoryState`: Clears pending push fields after successful online push.
    - `recent_problems(state, n) -> List[ProblemStateEntry]`: Returns N most-recently-synced problems (computed, never stored).
    - `is_noop(problem_number, language, editor_content, notes, state, solution_file_path) -> bool`: Returns True if intended write is identical to disk — caller must abort sync without touching files.
    - `serialize(state) -> str`: Converts RepositoryState to deterministic JSON string.

### `core/health_manager.py` *(Phase 16 & 16.2)*
- **Intention**: Repository health checks, mode determination (not_configured/initializing/online/offline/protected), and silent restoration via git checkout HEAD. Determines state only — never orchestrates or creates files.
- **Classes & Functions**:
  - `HealthReport`: Immutable dataclass (`healthy`, `mode`, `failed_checks`, `message`, `restored_files`, `needs_user_action`) carrying repository health state.
    - `can_create_solution`: Property returning True when `mode in ("online", "offline", "initializing")`.
  - `RestoreResult`: Immutable dataclass (`success`, `message`, `filename`, `error`) returned by silent restoration.
  - `HealthManager`: Checks repository health according to the Phase 16.2 state machine (not_configured → initializing → healthy; protected is terminal until manual intervention).
    - `__init__(repository_manager, state_manager)`: Injects dependencies.
    - `check_repository_health() -> HealthReport`: Evaluates repository state decision tree.
    - `attempt_silent_restore(filename, repo_path) -> RestoreResult`: Runs `git checkout HEAD -- <filename>`.

### `core/repo_readme_manager.py` *(Phase 16 — NEW)*
- **Intention**: Generates repository-level README.md from RepositoryState; no timestamps; no parsing of existing README; atomic write.
- **Classes & Methods**:
  - `RepoReadmeManager`: Stateless generator for repository-level README.md.
    - `generate(state: RepositoryState) -> str`: Produces complete Markdown string from state (no timestamps).
    - `write(path: Path, content: str) -> bool`: Atomically writes content to path via tempfile→os.replace.

### `core/solution_manager.py`
- **Intention**: Acts as single authority over solution folder/file naming conventions, solution file creation, and atomic disk writes.
- **Classes & Methods**:
  - `ProblemInfo`: Dataclass (`problem_number`, `problem_slug`, `problem_title`, `language`, `difficulty`) identifying a problem solution.
    - `extension`: Property returning language extension string (e.g. `.py`, `.cpp`).
  - `SolutionCreationResult`: Dataclass (`success`, `message`, `folder_path`, `solution_file`, `readme_file`, `error`) returned by folder creation.
  - `WriteReadmeResult`: Dataclass (`success`, `message`, `readme_file`, `error`) returned by README writes.
  - `WriteSolutionResult`: Dataclass (`success`, `message`, `solution_file`, `error`) returned by solution source writes.
  - `SolutionNotes`: Immutable dataclass (`content`, `created_at`) holding user-authored solution notes.
  - `SolutionManager`: Owns solution folder naming rules, filesystem validation, folder creation, atomic file writing, and folder rollback.
    - `__init__(workspace_manager: WorkspaceManager)`: Stores workspace manager dependency for secure path resolution.
    - `generate_folder_name(problem_info: ProblemInfo) -> str`: Returns canonical solution folder name (`NNNN-slug`).
    - `generate_solution_filename(problem_info: ProblemInfo) -> str`: Returns canonical solution file name (`solution.ext`).
    - `generate_readme_filename() -> str`: Returns `"README.md"`.
    - `get_solution_path(problem_info: ProblemInfo) -> Optional[Path]`: Resolves absolute path to solution folder via workspace manager safe path.
    - `get_solution_file_path(problem_info: ProblemInfo) -> Optional[Path]`: Resolves absolute path to solution source file.
    - `get_readme_path(problem_info: ProblemInfo) -> Optional[Path]`: Resolves absolute path to README file inside solution folder.
    - `validate_problem_number(number: int) -> bool`: Validates that problem number is positive integer.
    - `validate_language(language: str) -> bool`: Validates that language key exists in supported mapping.
    - `validate_slug(slug: str) -> bool`: Validates slug string format against alphanumeric and hyphen regular expression.
    - `solution_folder_exists(problem_info: ProblemInfo) -> bool`: Returns `True` if solution folder exists on disk.
    - `solution_file_exists(problem_info: ProblemInfo) -> bool`: Returns `True` if solution file exists on disk.
    - `create_solution(problem_info: ProblemInfo) -> SolutionCreationResult`: Creates canonical solution folder and empty stub files atomically.
    - `_rollback_folder(folder_path: Path)`: Deletes created solution folder completely if initialization fails.
    - `write_readme(problem_info: ProblemInfo, document: ReadmeDocument) -> WriteReadmeResult`: Writes README document content atomically using temporary file rename.
    - `write_solution_file(problem_info: ProblemInfo, content: str) -> WriteSolutionResult`: Writes starter source code content atomically using temporary file rename.

### `core/metadata_manager.py`
- **Intention**: Fetches and parses LeetCode problem metadata via GraphQL and converts it into immutable domain objects; also validates manually entered metadata.
- **Classes & Methods**:
  - `ProblemMetadata`: Dataclass (`problem_number`, `problem_slug`, `problem_title`, `difficulty`, `url`) containing fetched or manual problem metadata.
  - `MetadataResult`: Dataclass (`success`, `message`, `metadata`, `error`) returned by metadata queries and manual validation.
  - `ManualMetadataEntry` *(Phase 16)*: Frozen dataclass (`problem_number`, `problem_title`, `problem_slug`, `difficulty`, `url`) for user-entered metadata. Input type for `validate_manual_entry()`.
  - `MetadataManager`: Encapsulates web requests, URL parsing, and GraphQL queries for LeetCode metadata.
    - `fetch_by_number(number: int) -> MetadataResult`: Queries LeetCode API using problem number.
    - `fetch_by_url(url: str) -> MetadataResult`: Extracts slug from URL and fetches metadata.
    - `detect_and_fetch(input_text: str) -> MetadataResult`: Auto-detects URL vs number and fetches.
    - `build_problem_url(slug: str) -> str`: Returns canonical LeetCode URL for a slug.
  - `validate_manual_entry(entry: ManualMetadataEntry) -> MetadataResult` *(Phase 16)*: Validates and converts a ManualMetadataEntry into a ProblemMetadata identical to GraphQL output — zero downstream branching.

### `core/readme_manager.py`
- **Intention**: Responsible solely for Markdown README generation, template section building, difficulty/language badges, and Markdown structural validation.
- **Classes & Methods**:
  - `ReadmeDocument`: Immutable dataclass (`title`, `markdown`, `generated_at`, `version`) carrying generated Markdown document.
  - `ReadmeGenerationResult`: Immutable dataclass (`success`, `message`, `document`, `error`) returned by README generation.
  - `_difficulty_badge(difficulty: str) -> str`: Helper function returning shields.io Markdown badge for difficulty.
  - `_language_badge(language_key: str) -> str`: Helper function returning shields.io Markdown badge for language.
  - `ReadmeManager`: Generates validated Markdown README documents from `ProblemMetadata`, `ProblemInfo`, and `SolutionNotes`.
    - `generate(metadata: ProblemMetadata, info: ProblemInfo, notes: Optional[SolutionNotes] = None) -> ReadmeGenerationResult`: Transforms domain objects into validated `ReadmeDocument`.
    - `_validate_inputs(metadata: ProblemMetadata, info: ProblemInfo) -> Optional[str]`: Validates input objects before generating Markdown.
    - `_validate_markdown(markdown: str) -> Optional[str]`: Performs structural checks on generated Markdown string.
    - `_build_title(metadata: ProblemMetadata) -> str`: Formats H1 title header string.
    - `_build_markdown(metadata: ProblemMetadata, info: ProblemInfo, notes: Optional[SolutionNotes] = None) -> str`: Assembles document sections in order.
    - `_section_header(metadata: ProblemMetadata) -> str`: Builds header section.
    - `_section_badges(metadata: ProblemMetadata, info: ProblemInfo) -> str`: Builds badge row section.
    - `_section_problem(metadata: ProblemMetadata) -> str`: Builds problem URL section.
    - `_section_language(info: ProblemInfo) -> str`: Builds language section.
    - `_section_solution() -> str`: Builds solution description placeholder section.
    - `_section_notes(notes: Optional[SolutionNotes]) -> str`: Builds user notes section (omitted if notes are empty).
    - `_section_footer() -> str`: Builds LeetSync version and generation timestamp footer.

### `core/template_manager.py`
- **Intention**: Centralized registry for language-specific solution starter code templates and template validation.
- **Classes & Methods**:
  - `SolutionTemplate`: Immutable dataclass (`language_key`, `content`, `display_name`) containing template code text.
  - `TemplateResult`: Immutable dataclass (`success`, `message`, `template`, `error`) returned by template queries.
  - `TemplateManager`: Manages starter code templates for supported languages (Python, C++, Java, JavaScript, C#).
    - `get_template(language_key: str) -> TemplateResult`: Retrieves `SolutionTemplate` for a canonical language key.
    - `get_template_for_problem(problem_info: ProblemInfo) -> TemplateResult`: Resolves language key from `ProblemInfo` and retrieves template.
    - `supported_languages() -> Dict[str, str]`: Static method returning mapping of supported language keys to display names.
    - `is_language_supported(language_key: str) -> bool`: Checks if template exists for given language key.
    - `validate_template_content(content: str) -> bool`: Performs basic structural validation of template content string.

---

## UI & Views Subsystem (`views/`, `config/`, `database/`, `models/`, `ui/`)

### `views/__init__.py`
- **Intention**: Marks `views` folder as a Python package.
- **Functions / Classes**: None.

### `views/dashboard_view.py`
- **Intention**: Displays workspace status, repository details, default branch, and repository setup action trigger.
- **Classes & Methods**:
  - `DashboardView(QWidget)`: Dashboard page displaying repository metadata and setup button.
    - `__init__(database_manager: DatabaseManager, repository_manager: RepositoryManager, settings_manager: SettingsManager)`: Initializes layout, labels, and setup button.
    - `setup_repository()`: Opens `RepositorySetupDialog` modal to clone or provision repository.
    - `refresh_ui()`: Queries managers to refresh displayed repository path, status, branch, and Git existence.
    - `showEvent(event)`: Qt event handler refreshing UI automatically when page becomes visib### `views/new_solution_view.py`
- **Intention**: Provides complete user interface for fetching LeetCode problem metadata, selecting language, writing notes, generating solution files, and syncing to GitHub.
- **Classes & Methods**:
  - `FetchWorker(QThread)`: Background worker thread running `MetadataManager.detect_and_fetch()` without blocking UI.
    - `__init__(metadata_manager: MetadataManager, raw_input: str)`: Stores metadata manager reference and user input string.
    - `run()`: Executes metadata fetch on background thread and emits `result_ready` signal.
  - `SyncWorker(QThread)`: Background worker thread executing the 4-step Git sync pipeline via a single `SyncRequest` object.
    - `__init__(repository_manager: RepositoryManager, request: SyncRequest)`: Stores repository manager and sync request.
    - `run()`: Calls `RepositoryManager.sync_solution(request)` and emits `progress` and `result_ready` signals.
  - `PersistWorker(QThread)`: Background worker thread writing a successful sync record to SQLite after Git push succeeds.
    - `__init__(database_manager: DatabaseManager, record: SyncRecord)`: Receives DatabaseManager via DI (never instantiates internally) and the SyncRecord to persist.
    - `run()`: Calls `DatabaseManager.record_successful_sync(record)` and emits `result_ready` (DatabaseTransactionResult).
  - `NewSolutionView(QWidget)`: Main view widget for problem lookup, solution creation, and GitHub synchronisation.
    - `__init__(solution_manager, metadata_manager, readme_manager, template_manager, repository_manager, database_manager)`: Injects all six dependencies.
    - `_setup_ui()`: Constructs visual cards, input fields, language pill buttons, notes text area, action buttons, success banner, and sync panel.
    - `_make_card() -> QWidget`: Helper factory function creating card container widgets.
    - `_select_language(key: str)`: Updates active language selection and button styling.
    - `_on_fetch()`: Triggered by "Fetch Metadata" button; launches background `FetchWorker`.
    - `_on_fetch_result(result)`: Receives `MetadataResult` from `FetchWorker` and populates preview card.
    - `_populate_preview(meta: ProblemMetadata)`: Fills preview card labels with fetched problem details.
    - `_refresh_preview_folder()`: Updates preview folder path label based on current problem info.
    - `_on_create()`: Orchestrates solution folder & problem file creation, calls `_finalize_state_and_readme()` to finalize state & root README on disk before staging, runs validation, and displays success banner.
    - `_finalize_state_and_readme(info, notes) -> Optional[RepositoryState]` *(Phase 17A)*: Updates `.leetsync-state.json` and root `README.md` on disk BEFORE Git staging begins. Guarantees atomic snapshot in single commit.
    - `_show_success(creation_result, info: ProblemInfo)`: Displays success notification banner and opens Sync panel.
    - `_on_sync()`: Re-verifies state finalization on disk, builds `SyncRequest`, launches `SyncWorker` background thread.
    - `_on_sync_progress(msg: str)`: Updates sync progress label text.
    - `_on_sync_result(result)`: Processes `PushResult` (NO repository file modifications post-push); rebuilds SQLite cache from state, dispatches `PersistWorker`, refreshes UI views.
    - `_on_persist_result(result)`: Receives `DatabaseTransactionResult` from `PersistWorker`; logs and toasts on failure (Git unaffected).
    - `_build_solution_notes() -> Optional[SolutionNotes]`: Extracts notes from editor.
    - `_build_problem_info() -> ProblemInfo`: Constructs `ProblemInfo` from active metadata.
    - `_set_status(text: str, color: str)`: Displays status feedback message.
    - `_reset()`: Resets all input fields and panel state.

### `views/repository_setup_dialog.py`
- **Intention**: Provides modal user interface for entering remote GitHub repository URL and branch, then cloning the repository into workspace.
- **Classes & Methods**:
  - `CloneWorker(QThread)`: Background worker thread executing `RepositoryManager.provision_repository()`.
    - `__init__(repository_manager: RepositoryManager, url: str, branch: str)`: Stores repository manager reference and clone parameters.
    - `run()`: Executes repository clone operation and emits progress and finished signals.
  - `RepositorySetupDialog(QDialog)`: Modal dialog widget for capturing repository URL/branch and displaying progress bar.
    - `__init__(repository_manager: RepositoryManager, settings_manager: SettingsManager, parent=None)`: Initializes dialog dependencies and layout.
    - `setup_ui()`: Builds input fields, progress bar, status label, and action buttons.
    - `start_cloning()`: Validates input fields and launches `CloneWorker` background thread.
    - `on_progress(status: str, current: int, total: int)`: Updates status label and progress bar value.
    - `on_result(result)`: Handles clone completion, updates persistent workspace settings, and closes dialog on success.

### `views/settings_view.py`
- **Intention**: Allows users to configure workspace directory, Git auto-commit/push flags, theme, font size, and default programming language.
- **Classes & Methods**:
  - `SettingsView(QWidget)`: Settings configuration page view.
    - `__init__(settings_manager: SettingsManager, workspace_manager: WorkspaceManager)`: Stores injected managers and initializes UI fields.
    - `setup_ui()`: Builds form layouts for workspace, Git, UI, and LeetCode configuration settings.
    - `load_from_manager()`: Populates UI input fields from current settings manager values.
    - `browse_workspace()`: Displays folder picker dialog to select workspace root directory.
    - `save_settings()`: Persists modified UI form values back to settings manager and prompts for workspace initialization if uninitialized.
    - `reset_settings()`: Resets UI form fields to default configuration values without saving to disk.
    - `cancel_settings()`: Discards unsaved changes by reloading settings from disk.

### `views/history_view.py`
- **Intention**: Production History page displaying the last 10 successful GitHub synchronisations as styled cards.
- **Classes & Methods**:
  - `HistoryView(QWidget)`: View widget displaying submission history cards.
    - `__init__(database_manager: DatabaseManager)`: Stores injected database manager and builds UI layout.
    - `refresh()`: Fetches `List[HistoryEntry]` from `database_manager.recent_history()` and rebuilds card list; safe to call any time.
    - `showEvent(event)`: Qt event handler calling `refresh()` when page becomes visible.
    - `_setup_ui()`: Constructs scrollable container, header row, count label, and card container widget.
    - `_rebuild_cards(entries: List[HistoryEntry])`: Clears and rebuilds the submission card list from domain objects.
    - `_make_card(entry: HistoryEntry) -> QWidget`: Builds a single styled card showing problem number, title, difficulty badge, language, commit hash, branch, commit message, and timestamp.
    - `_format_time(iso_str: str) -> str`: Static method converting ISO-8601 UTC timestamp to local readable format.

### `views/statistics_view.py`
- **Intention**: Production Statistics page displaying aggregate submission metrics from SQLite.
- **Classes & Methods**:
  - `StatisticsView(QWidget)`: View widget displaying stat cards for total, easy, medium, hard, language distribution, and last submission.
    - `__init__(database_manager: DatabaseManager)`: Stores injected database manager and builds UI layout.
    - `refresh()`: Fetches `StatisticsSnapshot` from `database_manager.statistics_snapshot()` and updates all labels; safe to call any time.
    - `showEvent(event)`: Qt event handler calling `refresh()` when page becomes visible.
    - `_setup_ui()`: Constructs scrollable container, header, four stat cards, language section, and last-submission section.
    - `_apply_snapshot(snap: StatisticsSnapshot)`: Pushes snapshot data into pre-built label widgets.
    - `_make_stat_card(label: str, value: str, accent: str) -> QWidget`: Creates a large numeric stat card with colored accent.
    - `_set_card_value(card: QWidget, value: str)`: Updates the value label on a stat card.
    - `_make_section_card(title: str) -> QWidget`: Creates a section container card with a title.
    - `_make_lang_row(lang_stat: LanguageStatistics) -> QWidget`: Builds a language-count row in the distribution section.
    - `_format_time(iso_str: str) -> str`: Static method converting ISO-8601 UTC timestamp to readable format.

### `config/settings.json`
- **Intention**: Persistent JSON file storing user configuration for workspace paths, Git flags, UI preferences, and LeetCode default language.
- **Functions / Classes**: None (JSON configuration data).

### `config/settings.py`
- **Intention**: Legacy placeholder stub for configuration settings.
- **Classes**:
  - `Settings`: Stub class.

### `config/__init__.py`
- **Intention**: Marks `config` directory as a Python package.
- **Functions / Classes**: None.

### `database/sqlite_manager.py`
- **Intention**: Legacy placeholder stub for SQLite operations.
- **Classes**:
  - `SQLiteManager`: Stub class.

### `database/__init__.py`
- **Intention**: Marks `database` directory as a Python package.
- **Functions / Classes**: None.

### `models/leetcode_problem.py`
- **Intention**: Legacy placeholder stub for LeetCode problem domain model.
- **Classes**:
  - `LeetCodeProblem`: Stub class.

### `models/__init__.py`
- **Intention**: Marks `models` directory as a Python package.
- **Functions / Classes**: None.

### `ui/__init__.py`
- **Intention**: Marks `ui` directory as a Python package.
- **Functions / Classes**: None.

---

## Test Suite Files (`test_*.py`)

### `test_metadata_manager.py`
- **Intention**: Test suite validating `MetadataManager` URL parsing, slug extraction, network fetching, and `ProblemMetadata` domain object creation.
- **Functions**:
  - `_section(title: str)`: Helper function printing formatted section header dividers in console test output.

### `test_readme_manager.py`
- **Intention**: Test suite validating `ReadmeManager` Markdown generation, badge helpers, frozen domain object immutability, validation checks, and atomic README disk writes.
- **Functions**:
  - `_section(title: str)`: Helper function printing formatted section header dividers in console test output.

### `test_solution_manager.py`
- **Intention**: Test suite validating `SolutionManager` canonical folder naming, folder creation, duplicate detection, and path safety.
- **Functions**:
  - `_make_stack(root: Path)`: Helper function building test workspace and solution manager stack.
  - `run_tests()`: Executes solution manager creation and path safety tests.

### `test_phase11.py`
- **Intention**: Comprehensive test suite validating Phase 11 features including `TemplateManager`, `SolutionNotes`, notes in README, atomic solution file writing, and folder rollback.
- **Functions**:
  - `_make_workspace() -> SolutionManager`: Helper function setting up a temporary test workspace environment.
  - `_make_meta(difficulty: str) -> ProblemMetadata`: Helper factory function creating sample `ProblemMetadata` instances.
  - `_make_info(language: str) -> ProblemInfo`: Helper factory function creating sample `ProblemInfo` instances.
  - `_section(title: str)`: Helper function printing formatted section header dividers in console test output.

### `test_phase13.py`
- **Intention**: Comprehensive test suite validating Phase 13 features: domain objects, DatabaseManager persistence API, RepositoryManager DI refactoring, SyncRequest, PushResult.commit_hash, PersistWorker DI, architectural invariants, and Phase 12 regression.
- **Functions**:
  - `_section(title: str)`: Helper printing formatted section header.
  - `_pass(msg: str)`: Helper printing pass result.
  - `_fail(msg: str, exc)`: Helper printing failure and exiting.
  - `_make_db(tmp_dir: Path) -> DatabaseManager`: Builds a test DatabaseManager backed by a temporary workspace.
  - `_make_sync_record(...) -> SyncRecord`: Factory for test SyncRecord instances.
  - 25 test functions covering all Phase 13 requirements.

---

## Chrome Extension Subsystem (`chrome-extension/`) *(Phase 18 — NEW)*

- `chrome-extension/manifest.json`: Manifest V3 configuration (minimal permissions, strict LeetCode/GitHub host permissions, optional AI host permissions, CSP `script-src 'self'`).
- `chrome-extension/background.js`: MV3 service worker routing validated runtime messages and orchestrating extraction, auth, and repo selection.
- `chrome-extension/storage/storage-manager.js`: Centralized `chrome.storage.local` manager separating preferences, auth, BYOK AI credentials, extraction cache, and onboarding state.
- `chrome-extension/core/contracts.js`: Desktop-compatible constants and path/commit helpers (`0001-two-sum/solution.py`, `LeetCode 1: Two Sum`).
- `chrome-extension/core/language-normalizer.js`: Normalizes LeetCode languages into canonical keys and flags desktop-supported vs extended languages.
- `chrome-extension/core/auth-manager.js`: GitHub OAuth 2.0 Device Flow sign-in, token validation, revocation handling, and sign-out.
- `chrome-extension/core/repository-manager.js`: Paginated GitHub repo listing, repo creation, branch detection, and `.leetsync.json` / `.leetsync-state.json` detection.
- `chrome-extension/core/metadata-manager.js`: LeetCode GraphQL metadata fetching, HTML-to-text section parsing, and paid-only handling.
- `chrome-extension/content/extractor.js`: Isolated-world content script on LeetCode problem pages providing DOM hints and page state.
- `chrome-extension/content/editor-bridge.js`: `MAIN`-world editor bridge reading full Monaco/CodeMirror buffers without DOM line scraping.
- `chrome-extension/content/submission.js`: Mode A accepted submission retrieval and verification (no silent fallback to editor code).
- `chrome-extension/ai/provider.js` & `ai/providers/*`: Extensible BYOK AI provider registry (disabled by default; configuration only in Phase 18).
- `chrome-extension/popup/`, `options/`, `onboarding/`: Vanilla HTML/CSS/ES module UI pages.
- `chrome-extension/utils/url-parser.js` & `utils/messaging.js`: Strict LeetCode URL parser and runtime sender/origin validator.
- `chrome-extension/COMPATIBILITY.md` & `README.md`: Desktop contract specification and extension documentation.
- `chrome-extension/core/solution-manager.js`, `state-manager.js`, `readme-manager.js`, `repo-readme-manager.js`: Phase 19 desktop-compatible solution paths, `.leetsync-state.json` Case A/B/C transitions, multi-language problem README preservation, and root `README.md` generation.
- `chrome-extension/core/sync-manager.js`: Phase 19 persistable synchronization state machine, duplicate overwrite approval, and optimistic concurrency retries.
- `chrome-extension/editor/`: Dedicated full-page manual/AI explanation editor with Markdown preview and draft persistence.
- `chrome-extension/styles/theme.css`: Shared Catppuccin Mocha/Latte dark & light themes, `:focus-visible`, and `prefers-reduced-motion` accessibility styles.
- `chrome-extension/PRIVACY_POLICY.md`, `SECURITY.md`, `RELEASE_CHECKLIST.md`, `MANUAL_TESTING.md`, `store/*`: Phase 20 Chrome Web Store release preparation and security/privacy documentation.
- `test_phase20_interop.py`: Phase 20 Python-extension README and state deletion round-trip regression tests.
- `chrome-extension/tests/*.test.mjs`: Node.js test suite covering Phases 18–20 (33 deterministic tests).

