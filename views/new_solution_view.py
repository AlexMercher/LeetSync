"""
new_solution_view.py
────────────────────────────────────────────────────────────────────────────
Phase 9  – New Solution page introduced.
Phase 14 – UI refactored: ThemeManager + components, zero hardcoded colors.
Phase 15 – Integrated Solution Editor: CodeEditor becomes primary focus.

Workflow (Phase 15)
────────────────────
  1. User types a problem number OR LeetCode URL
  2. Clicks "Fetch Metadata" → FetchWorker retrieves ProblemMetadata
  3. Preview card populates (number, title, difficulty badge, folder)
  4. User picks language via pill buttons
     → TemplateManager loads starter template into CodeEditor automatically
  5. User edits code in CodeEditor (the editor is now source of truth)
  6. User writes optional notes in Markdown notes field
  7. Clicks "Create Solution" → 6-step transactional pipeline:
       Create Folder
         ↓  (reads editor.toPlainText() — NOT TemplateManager)
       Write editor contents to disk
         ↓
       Generate README
         ↓
       Write README
         ↓
       Pre-commit validation
         ↓
       Success banner; editor marked clean; Sync panel shown
  8. SyncWorker pushes to GitHub
  9. PersistWorker writes SyncRecord to SQLite

Safety guarantees
─────────────────
  • Editor is NEVER cleared after successful Create Solution.
    User can review exactly what was written.
  • Duplicate solution: user is warned before any folder is touched.
  • Language switch with dirty editor: confirmation required.
  • Fetch/Clear with dirty editor: confirmation required.
  • Application close with dirty editor: MainWindow.closeEvent() asks via can_close().
  • Theme switch: editor contents are never touched by theme callbacks.

Styling
───────
  All styling via global QSS (object names / button role properties)
  or ThemeManager.color() for dynamic inline styles.
  No hardcoded palette values.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.metadata_manager import MetadataManager, ManualMetadataEntry, ProblemMetadata, validate_manual_entry
from core.solution_manager import ProblemInfo, SolutionManager, SolutionNotes
from core.readme_manager import ReadmeManager
from core.template_manager import TemplateManager
from core.database_manager import DatabaseManager
from core.domain import SyncRecord, ProblemStateEntry
from core.repository_manager import (
    CommitRequest,
    RepositoryManager,
    SyncRequest,
)
from core.state_manager import StateManager
from core.health_manager import HealthManager
from core.repo_readme_manager import RepoReadmeManager
from core.settings_manager import SettingsManager
from ui.code_editor import CodeEditor
from ui.theme import theme
from ui.components import (
    make_card,
    make_card_title,
    make_code_editor,
    make_difficulty_badge,
    make_divider,
    make_editor_toolbar,
    make_ghost_btn,
    make_info_banner,
    make_muted_label,
    make_page_subtitle,
    make_page_title,
    make_pill_btn,
    make_primary_btn,
    make_section_card,
    make_section_header,
    make_status_banner_with_label,
    make_success_btn,
    refresh_banner_label,
    refresh_difficulty_badge,
    set_pill_active,
)


# ─────────────────────────────────────────────────────────────────────────────
# Background workers
# ─────────────────────────────────────────────────────────────────────────────

class FetchWorker(QThread):
    """Background thread: runs MetadataManager.detect_and_fetch() non-blocking."""
    result_ready = Signal(object)   # emits MetadataResult

    def __init__(self, metadata_manager: MetadataManager, raw_input: str) -> None:
        super().__init__()
        self._manager = metadata_manager
        self._input   = raw_input

    def run(self) -> None:
        result = self._manager.detect_and_fetch(self._input)
        self.result_ready.emit(result)


class SyncWorker(QThread):
    """
    Background thread: runs the 4-step Git pipeline
    (Validate → Stage → Commit → Push) via a single SyncRequest.
    """
    progress     = Signal(str)     # per-step status text
    result_ready = Signal(object)  # emits PushResult

    def __init__(
        self,
        repository_manager: RepositoryManager,
        request: SyncRequest,
    ) -> None:
        super().__init__()
        self._rm      = repository_manager
        self._request = request

    def run(self) -> None:
        result = self._rm.sync_solution(
            request           = self._request,
            progress_callback = self.progress.emit,
        )
        self.result_ready.emit(result)


class PersistWorker(QThread):
    """
    Background thread: writes a successful SyncRecord to SQLite.

    Called ONLY after SyncWorker emits PushResult(success=True).
    DatabaseManager is injected; never instantiated internally.
    Emits DatabaseTransactionResult via result_ready.
    """
    result_ready = Signal(object)  # emits DatabaseTransactionResult

    def __init__(
        self,
        database_manager: DatabaseManager,
        record: SyncRecord,
    ) -> None:
        super().__init__()
        self._dm     = database_manager
        self._record = record

    def run(self) -> None:
        result = self._dm.record_successful_sync(self._record)
        self.result_ready.emit(result)


# ─────────────────────────────────────────────────────────────────────────────
# NewSolutionView
# ─────────────────────────────────────────────────────────────────────────────

class NewSolutionView(QWidget):
    """
    New Solution page with integrated Solution Editor (Phase 15).

    All six core managers are injected at construction.
    No manager is instantiated internally.
    """

    def __init__(
        self,
        solution_manager:    SolutionManager,
        metadata_manager:    MetadataManager,
        readme_manager:      ReadmeManager,
        template_manager:    TemplateManager,
        repository_manager:  RepositoryManager,
        database_manager:    DatabaseManager,
        state_manager:       Optional[StateManager] = None,
        health_manager:      Optional[HealthManager] = None,
        repo_readme_manager: Optional[RepoReadmeManager] = None,
        settings_manager:    Optional[SettingsManager] = None,
    ) -> None:
        super().__init__()
        self.solution_manager    = solution_manager
        self.metadata_manager    = metadata_manager
        self.readme_manager      = readme_manager
        self.template_manager    = template_manager
        self.repository_manager  = repository_manager
        self.database_manager    = database_manager
        self.state_manager       = state_manager
        self.health_manager      = health_manager
        self.repo_readme_manager = repo_readme_manager
        self.settings_manager    = settings_manager

        # ── Worker references ──────────────────────────────────────────
        self._fetch_worker:   Optional[FetchWorker]   = None
        self._sync_worker:    Optional[SyncWorker]    = None
        self._persist_worker: Optional[PersistWorker] = None

        # ── Application state ─────────────────────────────────────────
        self._current_metadata:  Optional[ProblemMetadata] = None
        self._last_creation_result = None   # SolutionCreationResult
        self._last_problem_info:   Optional[ProblemInfo] = None
        self._session_language   = self._get_default_language_key()
        self._selected_language  = self._session_language
        self._template_content   = ""      # last template loaded (for undo boundary)
        self._editor_ready       = False   # gate for is_modified() during construction

        # ── Theme-refresh targets ─────────────────────────────────────
        self._diff_badge:       Optional[QLabel] = None
        self._diff_value:       str              = ""
        self._success_label:    Optional[QLabel] = None

        self._setup_ui()
        self._editor_ready = True
        theme.register(self._on_theme_changed)

    def _get_default_language_key(self) -> str:
        """Returns canonical language key corresponding to Settings leetcode.default_language."""
        if not self.settings_manager:
            return "python"
        configured = self.settings_manager.get("leetcode", "default_language")
        if not configured:
            return "python"
        for key, display in SolutionManager.supported_languages().items():
            if configured.lower() in (key.lower(), display.lower()):
                return key
        return "python"

    # ── Public API (called by MainWindow) ─────────────────────────────────────

    def can_close(self) -> bool:
        """
        Called by MainWindow.closeEvent() to ask whether it is safe to quit.
        Returns True if editor is clean or user confirms.
        """
        return self._warn_unsaved("Quit the application?")

    # ── UI construction ───────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        content   = QVBoxLayout(container)
        content.setContentsMargins(32, 32, 32, 32)
        content.setSpacing(20)

        scroll.setWidget(container)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        # ── 1. Header ──────────────────────────────────────────────────────
        content.addWidget(make_page_title("New Solution"))
        content.addWidget(
            make_page_subtitle(
                "Fetch metadata → write your solution → create & sync to GitHub."
            )
        )
        content.addWidget(make_divider())

        # ── 2. Problem lookup card ─────────────────────────────────────────
        input_card   = make_card()
        card_layout  = QVBoxLayout(input_card)
        card_layout.setContentsMargins(22, 20, 22, 20)
        card_layout.setSpacing(14)

        card_layout.addWidget(make_card_title("Problem Lookup"))

        self.lookup_input = QLineEdit()
        self.lookup_input.setPlaceholderText(
            "Problem number (e.g. 1)  or  LeetCode URL"
        )
        self.lookup_input.setToolTip("Enter a LeetCode problem number or its full URL")
        self.lookup_input.setMinimumHeight(40)
        self.lookup_input.returnPressed.connect(self._on_fetch)
        card_layout.addWidget(self.lookup_input)

        self.fetch_btn = make_primary_btn(
            "Fetch Metadata",
            tooltip="Fetch problem details from LeetCode",
        )
        self.fetch_btn.clicked.connect(self._on_fetch)
        card_layout.addWidget(self.fetch_btn)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("muted_label")
        self.status_label.hide()
        card_layout.addWidget(self.status_label)

        content.addWidget(input_card)

        # ── 2b. Manual metadata entry (shown when GraphQL fetch fails) ───
        self.manual_entry_section = make_section_card("Enter Metadata Manually")
        manual_layout = self.manual_entry_section.layout()
        manual_layout.setContentsMargins(22, 16, 22, 20)
        manual_layout.setSpacing(10)

        manual_layout.addWidget(make_muted_label(
            "GraphQL fetch failed. Fill in the fields below to continue."
        ))

        self._manual_number_input = QLineEdit()
        self._manual_number_input.setPlaceholderText("Problem number (e.g. 1)")
        self._manual_number_input.setMinimumHeight(36)
        manual_layout.addWidget(make_section_header("Problem Number"))
        manual_layout.addWidget(self._manual_number_input)

        self._manual_title_input = QLineEdit()
        self._manual_title_input.setPlaceholderText("Problem title (e.g. Two Sum)")
        self._manual_title_input.setMinimumHeight(36)
        manual_layout.addWidget(make_section_header("Problem Title"))
        manual_layout.addWidget(self._manual_title_input)

        self._manual_slug_input = QLineEdit()
        self._manual_slug_input.setPlaceholderText("Slug (e.g. two-sum)")
        self._manual_slug_input.setMinimumHeight(36)
        manual_layout.addWidget(make_section_header("Slug"))
        manual_layout.addWidget(self._manual_slug_input)

        from PySide6.QtWidgets import QComboBox
        self._manual_difficulty_combo = QComboBox()
        self._manual_difficulty_combo.addItems(["Easy", "Medium", "Hard"])
        manual_layout.addWidget(make_section_header("Difficulty"))
        manual_layout.addWidget(self._manual_difficulty_combo)

        self._manual_url_input = QLineEdit()
        self._manual_url_input.setPlaceholderText("URL (optional)")
        self._manual_url_input.setMinimumHeight(36)
        manual_layout.addWidget(make_section_header("URL (optional)"))
        manual_layout.addWidget(self._manual_url_input)

        use_manual_btn = make_primary_btn(
            "Use Manual Entry",
            tooltip="Populate problem details from the fields above",
        )
        use_manual_btn.clicked.connect(self._on_manual_entry)
        manual_layout.addWidget(use_manual_btn)

        self.manual_entry_section.hide()
        content.addWidget(self.manual_entry_section)

        # ── 3. Metadata preview card ───────────────────────────────────────
        self.preview_card = make_card()
        self.preview_card.setObjectName("card_elevated")
        preview_layout = QVBoxLayout(self.preview_card)
        preview_layout.setContentsMargins(22, 18, 22, 18)
        preview_layout.setSpacing(14)

        ph_row = QHBoxLayout()
        ph_row.setSpacing(10)
        ph_row.addWidget(make_card_title("Problem Details"))
        ph_row.addStretch()
        self._diff_badge = make_difficulty_badge("—")
        ph_row.addWidget(self._diff_badge)
        preview_layout.addLayout(ph_row)
        preview_layout.addWidget(make_divider())

        num_title_row = QHBoxLayout()
        num_title_row.setSpacing(12)

        num_col = QVBoxLayout()
        num_col.setSpacing(2)
        num_col.addWidget(make_section_header("Number"))
        self.preview_number = QLabel("")
        self.preview_number.setStyleSheet(
            f"font-size: 22px; font-weight: 800; color: {theme.color('text')};"
        )
        num_col.addWidget(self.preview_number)
        num_title_row.addLayout(num_col)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(make_section_header("Title"))
        self.preview_title = QLabel("")
        self.preview_title.setWordWrap(True)
        self.preview_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {theme.color('primary')};"
        )
        title_col.addWidget(self.preview_title)
        num_title_row.addLayout(title_col, 1)

        preview_layout.addLayout(num_title_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(16)

        slug_col = QVBoxLayout()
        slug_col.setSpacing(2)
        slug_col.addWidget(make_section_header("Slug"))
        self.preview_slug = QLabel("")
        self.preview_slug.setObjectName("mono_label")
        slug_col.addWidget(self.preview_slug)
        meta_row.addLayout(slug_col)

        folder_col = QVBoxLayout()
        folder_col.setSpacing(2)
        folder_col.addWidget(make_section_header("Folder Preview"))
        self.preview_folder = QLabel("")
        self.preview_folder.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {theme.color('secondary')}; "
            "font-family: 'JetBrains Mono', 'Cascadia Code', 'Consolas', monospace;"
        )
        folder_col.addWidget(self.preview_folder)
        meta_row.addLayout(folder_col, 1)

        preview_layout.addLayout(meta_row)

        self.preview_card.hide()
        content.addWidget(self.preview_card)

        # ── 4. Language selection ──────────────────────────────────────────
        self.lang_section = QWidget()
        lang_layout = QVBoxLayout(self.lang_section)
        lang_layout.setContentsMargins(0, 0, 0, 0)
        lang_layout.setSpacing(10)

        lang_layout.addWidget(make_card_title("Select Language"))
        lang_layout.addWidget(
            make_info_banner("Selecting a language loads the starter template into the editor.")
        )

        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        self._lang_buttons: dict[str, QPushButton] = {}
        for key, display in SolutionManager.supported_languages().items():
            btn = make_pill_btn(display, tooltip=f"Use {display} for this solution")
            btn.clicked.connect(lambda checked, k=key: self._change_language_by_user(k))
            self._lang_buttons[key] = btn
            pills_row.addWidget(btn)
        pills_row.addStretch()
        lang_layout.addLayout(pills_row)

        self.lang_section.hide()
        content.addWidget(self.lang_section)

        # Default pill state set now; template load happens after editor is built

        # ── 5. Solution Editor (primary focus) ────────────────────────────
        self.editor_section = QWidget()
        editor_outer = QVBoxLayout(self.editor_section)
        editor_outer.setContentsMargins(0, 0, 0, 0)
        editor_outer.setSpacing(0)  # toolbar and editor connect flush

        # Header row: title + line count label
        editor_hdr = QHBoxLayout()
        editor_hdr.setSpacing(10)
        editor_hdr.addWidget(make_card_title("Your Solution"))
        editor_hdr.addStretch()
        self.line_count_label = QLabel("")
        self.line_count_label.setObjectName("muted_label")
        editor_hdr.addWidget(self.line_count_label)
        editor_outer.addLayout(editor_hdr)
        editor_outer.addSpacing(8)

        # Editor widget from CodeEditor (via component factory)
        # Height and font are owned by CodeEditor — no overrides here
        self.code_editor: CodeEditor = make_code_editor(tab_width=4)
        # Connect line count display
        self.code_editor.document().blockCountChanged.connect(self._update_line_count)
        self._update_line_count(1)

        # Toolbar wired to the editor
        self.editor_toolbar = make_editor_toolbar(self.code_editor)
        editor_outer.addWidget(self.editor_toolbar)
        editor_outer.addWidget(self.code_editor)

        self.editor_section.hide()
        content.addWidget(self.editor_section)

        # Set default language pill state now that editor exists
        self._select_language(self._get_default_language_key())

        # ── 5.5. Solution Explanation (Markdown) ─────────────────────────
        self.explanation_section = QWidget()
        explanation_outer = QVBoxLayout(self.explanation_section)
        explanation_outer.setContentsMargins(0, 0, 0, 0)
        explanation_outer.setSpacing(8)

        explanation_outer.addWidget(make_card_title("Solution Explanation (Markdown)"))
        explanation_outer.addWidget(
            make_muted_label("Explain how this solution works — included in problem README.")
        )

        self.explanation_editor = QPlainTextEdit()
        self.explanation_editor.setPlaceholderText(
            "Explain the algorithm, time & space complexity, approach, and trade-offs..."
        )
        self.explanation_editor.setMinimumHeight(100)
        self.explanation_editor.setMaximumHeight(200)
        explanation_outer.addWidget(self.explanation_editor)

        self.explanation_section.hide()
        content.addWidget(self.explanation_section)

        # ── 6. Personal Notes ─────────────────────────────────────────────
        self.notes_section = QWidget()
        notes_outer = QVBoxLayout(self.notes_section)
        notes_outer.setContentsMargins(0, 0, 0, 0)
        notes_outer.setSpacing(8)

        notes_outer.addWidget(make_card_title("My Notes"))
        notes_outer.addWidget(
            make_muted_label("Optional personal notes — supports Markdown.")
        )

        self.notes_editor = QPlainTextEdit()
        self.notes_editor.setPlaceholderText(
            "What mistake did you make?\n"
            "Why is this solution important?\n"
            "What should you remember next time?"
        )
        self.notes_editor.setMinimumHeight(120)
        self.notes_editor.setMaximumHeight(220)
        notes_outer.addWidget(self.notes_editor)

        self.notes_section.hide()
        content.addWidget(self.notes_section)

        # ── 7. Action row ─────────────────────────────────────────────────
        self.action_section = QWidget()
        action_layout = QVBoxLayout(self.action_section)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(8)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.create_btn = make_success_btn(
            "Create Solution",
            tooltip="Write solution to disk and validate for GitHub",
        )
        self.create_btn.clicked.connect(self._on_create)
        btn_row.addWidget(self.create_btn)

        self.clear_btn = make_ghost_btn("Clear", tooltip="Reset the form")
        self.clear_btn.clicked.connect(self._reset)
        btn_row.addWidget(self.clear_btn)

        btn_row.addStretch()
        action_layout.addLayout(btn_row)

        # Success banner — shown after successful creation
        self.success_banner, self.success_label = make_status_banner_with_label(
            "", kind="success"
        )
        self.success_banner.hide()
        action_layout.addWidget(self.success_banner)
        self._success_label = self.success_label

        self.action_section.hide()
        content.addWidget(self.action_section)

        # ── 8. Sync panel ─────────────────────────────────────────────────
        self.sync_panel = QWidget()
        sync_layout = QVBoxLayout(self.sync_panel)
        sync_layout.setContentsMargins(0, 0, 0, 0)
        sync_layout.setSpacing(8)

        sync_layout.addWidget(make_card_title("Sync to GitHub"))
        sync_layout.addWidget(
            make_muted_label("Review or edit the commit message, then push to GitHub.")
        )

        self.commit_msg_input = QLineEdit()
        self.commit_msg_input.setPlaceholderText("LeetCode NNN: Problem Title")
        self.commit_msg_input.setMinimumHeight(38)
        self.commit_msg_input.setToolTip("Commit message for this solution push")
        sync_layout.addWidget(self.commit_msg_input)

        self.sync_btn = make_primary_btn(
            "Sync to GitHub",
            tooltip="Stage, commit, and push this solution to GitHub",
        )
        self.sync_btn.clicked.connect(self._on_sync)
        sync_layout.addWidget(self.sync_btn)

        self.sync_result_label = QLabel("")
        self.sync_result_label.setWordWrap(True)
        self.sync_result_label.setObjectName("muted_label")
        sync_layout.addWidget(self.sync_result_label)

        self.sync_panel.hide()
        content.addWidget(self.sync_panel)

        content.addStretch()

    # ── Language pill management ──────────────────────────────────────────────

    def _change_language_by_user(self, key: str) -> None:
        """
        User-initiated language change handler (e.g. pill button click).
        Updates the ephemeral session language state if UI selection succeeds.
        """
        self._select_language(key)
        if self._selected_language == key:
            self._session_language = key

    def _select_language(self, key: str) -> None:
        """
        Renders the active UI language state and loads the template into the editor.
        Reserved strictly for UI display rendering. Does NOT update _session_language.

        If the editor has unsaved changes, asks for confirmation before
        replacing the code. Declines gracefully without data loss.
        """
        # Abort if same language (avoids spurious confirmation dialogs)
        if self._editor_ready and key == self._selected_language and self.code_editor.is_modified():
            return

        if self._editor_ready and key != self._selected_language and self.code_editor.is_modified():
            lang_display = SolutionManager.supported_languages().get(key, key)
            reply = QMessageBox.question(
                self,
                "Replace Editor Contents?",
                f"Switching to {lang_display} will replace your current code with a new template.\n\n"
                "Proceed?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                # Restore pill states — keep the old language active
                for k, btn in self._lang_buttons.items():
                    set_pill_active(btn, k == self._selected_language)
                return

        self._selected_language = key
        for k, btn in self._lang_buttons.items():
            set_pill_active(btn, k == key)

        # Load template if metadata is already set
        if self._current_metadata:
            self._load_template_into_editor()
        # Update folder preview and duplicate status indicator
        if self._current_metadata:
            self._refresh_preview_folder()
            self._update_duplicate_status()

    def _load_template_into_editor(self) -> None:
        """
        Fetches the starter template for the selected language and loads it
        into the CodeEditor WITHOUT marking the document modified.

        After this call:
          • code_editor.is_modified() == False
          • Undo history is cleared (set_content() clears it)
          • self._template_content stores the loaded text
        """
        result = self.template_manager.get_template(self._selected_language)
        if result.success:
            self._template_content = result.template.content
            self.code_editor.set_content(self._template_content)
            self._update_line_count(self.code_editor.document().blockCount())
        else:
            logging.warning("Template load failed for '%s': %s",
                            self._selected_language, result.message)
            self._set_status(
                f"Template unavailable for {self._selected_language}: {result.message}",
                "warning",
            )

    # ── Fetch flow ────────────────────────────────────────────────────────────

    def _on_fetch(self) -> None:
        raw = self.lookup_input.text().strip()
        if not raw:
            self._set_status("Please enter a problem number or URL.", "warning")
            return

        # Guard: unsaved code in editor
        if not self._warn_unsaved("Fetch a new problem?"):
            return

        self._current_metadata = None
        self.preview_card.hide()
        self.lang_section.hide()
        self.editor_section.hide()
        self.notes_section.hide()
        self.action_section.hide()
        self.success_banner.hide()

        self._set_status("Fetching metadata from LeetCode…", "warning")
        self.fetch_btn.setEnabled(False)
        self.lookup_input.setEnabled(False)

        self._fetch_worker = FetchWorker(self.metadata_manager, raw)
        self._fetch_worker.result_ready.connect(self._on_fetch_result)
        self._fetch_worker.start()

    def _on_fetch_result(self, result) -> None:
        self.fetch_btn.setEnabled(True)
        self.lookup_input.setEnabled(True)

        if not result.success:
            # Prefill available information from lookup input
            raw = self.lookup_input.text().strip()
            if raw.isdigit():
                self._manual_number_input.setText(raw)
            elif "leetcode.com/problems/" in raw:
                try:
                    slug = raw.split("leetcode.com/problems/")[1].split("/")[0]
                    self._manual_slug_input.setText(slug)
                except Exception:
                    pass

            # Show manual entry panel so the user is never blocked
            self._set_status(
                f"{result.message}  —  You can also enter metadata manually below.",
                "error",
            )
            self.manual_entry_section.show()
            return

        self.manual_entry_section.hide()
        self._current_metadata = result.metadata
        self._populate_preview(result.metadata)

    def _populate_preview(self, meta: ProblemMetadata) -> None:
        self.preview_number.setText(f"#{meta.problem_number}")
        self.preview_title.setText(meta.problem_title)
        self.preview_slug.setText(meta.problem_slug)

        self._diff_value = meta.difficulty
        refresh_difficulty_badge(self._diff_badge, meta.difficulty)
        self._diff_badge.setText(meta.difficulty)

        self._refresh_preview_folder()

        # Load template into editor for the currently selected language
        self._load_template_into_editor()

        self.preview_card.show()
        self.lang_section.show()
        self.editor_section.show()
        self.explanation_section.show()
        self.notes_section.show()
        self.action_section.show()
        self._update_duplicate_status()

    def _update_duplicate_status(self) -> None:
        """
        Recomputes state-driven duplicate info message below Fetch Metadata.

        Case A: Problem does not exist in state -> Hide status_label.
        Case B: Problem exists & language exists -> Show warning "Java solution already exists for this problem."
        Case C: Problem exists & language does NOT exist -> Show info "This problem already exists.\nA Java solution will be added alongside the existing C++ and Python solutions."

        This indicator is INFORMATION ONLY — it never blocks creation or acts as an overwrite.
        """
        if not self._current_metadata or not self.state_manager:
            self.status_label.hide()
            return

        info = self._build_problem_info()
        current_state = self.state_manager.load_state() or self.state_manager.empty_state()
        sync_case = self.state_manager.detect_sync_case(info.problem_number, info.language, current_state)

        if sync_case == "A":
            self.status_label.hide()
        elif sync_case == "B":
            lang_display = SolutionManager.supported_languages().get(info.language, info.language)
            self._set_status(f"{lang_display} solution already exists for this problem.", "warning")
        elif sync_case == "C":
            lang_display = SolutionManager.supported_languages().get(info.language, info.language)
            existing_entry = next((p for p in current_state.problems if p.problem_number == info.problem_number), None)
            existing_langs = list(existing_entry.languages) if existing_entry else []
            existing_displays = [SolutionManager.supported_languages().get(l, l) for l in existing_langs]

            if len(existing_displays) == 1:
                langs_str = f"{existing_displays[0]} solution"
            elif len(existing_displays) == 2:
                langs_str = f"{existing_displays[0]} and {existing_displays[1]} solutions"
            else:
                comma_part = ", ".join(existing_displays[:-1])
                langs_str = f"{comma_part} and {existing_displays[-1]} solutions"

            self._set_status(
                f"This problem already exists.\nA {lang_display} solution will be added alongside the existing {langs_str}.",
                "warning"
            )

    def _refresh_preview_folder(self) -> None:
        if not self._current_metadata:
            return
        info   = self._build_problem_info()
        folder = self.solution_manager.generate_folder_name(info)
        self.preview_folder.setText(f"{folder}/")

    # ── Create flow ───────────────────────────────────────────────────────────

    def _on_create(self) -> None:
        if not self._current_metadata:
            return

        # ── Protected Mode guard ─────────────────────────────────────────
        # Check BEFORE touching any files (no-op detection also happens here)
        is_initializing = False
        if self.health_manager:
            report = self.health_manager.check_repository_health()
            if not report.can_create_solution:
                self._set_status(
                    f"⛔ Repository is in Protected Mode: {report.message} "
                    "Please restore the repository before creating solutions.",
                    "error",
                )
                return
            is_initializing = (report.mode == "initializing")

        self.success_banner.hide()
        info        = self._build_problem_info()
        explanation = self._build_solution_explanation()
        notes       = self._build_solution_notes()

        # ── Step 0: State-driven Duplicate Guard (Phase 17B) ─────────────
        # State determines Case A / B / C. Overwrite prompt appears ONLY for Case B.
        if self.state_manager and not is_initializing:
            current_state = self.state_manager.load_state() or self.state_manager.empty_state()
            sync_case = self.state_manager.detect_sync_case(
                info.problem_number, info.language, current_state
            )
            if sync_case == "B":
                lang_display = SolutionManager.supported_languages().get(info.language, info.language)
                reply = QMessageBox.question(
                    self,
                    "Solution Already Exists",
                    f"A {lang_display} solution already exists for #{info.problem_number}.\n\n"
                    f"Replace the existing {lang_display} solution?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

        # ── Step 1: Read editor contents — editor is source of truth ──────
        editor_content = self.code_editor.toPlainText()
        if not editor_content.strip():
            self._set_status(
                "The editor is empty. Write your solution before creating.", "warning"
            )
            return

        # ── Step 1b: Atomic Bootstrapping (for empty repo initializing mode)
        # Generates .leetsync.json inside the SAME transaction as the solution files.
        if is_initializing and self.repository_manager.repo_path:
            repo_path = self.repository_manager.repo_path
            # 1. Identity file
            (repo_path / ".leetsync.json").write_text(
                '{\n  "version": 1,\n  "created_by": "LeetSync"\n}\n',
                encoding="utf-8",
            )

        # ── Step 2: Create folder + empty stub files ───────────────────────
        creation_result = self.solution_manager.create_solution(info)
        if not creation_result.success:
            self._set_status(creation_result.message, "error")
            return

        # ── Step 3: Write editor contents to disk (editor is source of truth)
        sol_write = self.solution_manager.write_solution_file(info, editor_content)
        if not sol_write.success:
            logging.warning("Solution file write failed: %s", sol_write.message)
            self.solution_manager._rollback_folder(creation_result.folder_path)
            self._set_status(f"Failed to write solution file: {sol_write.message}", "error")
            return

        # ── Step 4: Generate problem README ────────────────────────────────
        existing_readme_text = None
        existing_readme_path = self.solution_manager.get_readme_path(info)
        if existing_readme_path and existing_readme_path.exists():
            try:
                existing_readme_text = existing_readme_path.read_text(encoding="utf-8")
            except OSError:
                existing_readme_text = None

        readme_result = self.readme_manager.generate(
            self._current_metadata,
            info,
            explanation,
            notes,
            existing_markdown=existing_readme_text,
        )
        if not readme_result.success:
            self.solution_manager._rollback_folder(creation_result.folder_path)
            self._set_status(f"README generation failed: {readme_result.message}", "error")
            return

        # ── Step 5: Write problem README ───────────────────────────────────
        write_result = self.solution_manager.write_readme(info, readme_result.document)
        if not write_result.success:
            self.solution_manager._rollback_folder(creation_result.folder_path)
            self._set_status(f"README write failed: {write_result.message}", "error")
            return

        # ── Step 5b: Finalize Repository State & Root README BEFORE Staging ──
        # PHASE 17A REQUIREMENT: State file & Root README MUST be updated on disk
        # BEFORE Git staging begins so a single commit captures ALL files atomically.
        self._finalize_state_and_readme(info, explanation, notes)

        # ── Step 6: Pre-commit validation gate ────────────────────────────
        folder_path   = creation_result.folder_path
        solution_file = sol_write.solution_file
        readme_file   = write_result.readme_file
        folder_name   = self.solution_manager.generate_folder_name(info)

        validation = self.repository_manager.validate_solution(
            folder_path, solution_file, readme_file, folder_name
        )
        if not validation.success:
            self.solution_manager._rollback_folder(creation_result.folder_path)
            self._set_status(f"Validation failed: {validation.message}", "error")
            return

        # ── All steps passed ───────────────────────────────────────────────
        self._last_creation_result = creation_result
        self._last_problem_info    = info
        self._show_success(creation_result, info)

    def _finalize_state_and_readme(
        self,
        info: ProblemInfo,
        explanation: Optional[str] = None,
        notes: Optional[SolutionNotes] = None,
    ) -> Optional[RepositoryState]:
        """
        Phase 17A Core Transaction Rule:
        Finalizes .leetsync-state.json and root README.md ON DISK BEFORE Git staging starts.

        This guarantees that Git commit captures solution files + problem README +
        .leetsync-state.json + root README.md ATOMICALLY in a single commit.
        """
        if not self.state_manager:
            return None

        try:
            current_state = self.state_manager.load_state() or self.state_manager.empty_state()
            sync_case = self.state_manager.detect_sync_case(
                info.problem_number, info.language, current_state
            )

            notes_text = notes.content if notes else ""
            folder_name = self.solution_manager.generate_folder_name(info)

            if sync_case == "A":
                entry = ProblemStateEntry(
                    problem_number=info.problem_number,
                    problem_slug=info.problem_slug,
                    problem_title=info.problem_title,
                    difficulty=info.difficulty or "",
                    languages=(info.language,),
                    folder_name=folder_name,
                    last_synced=datetime.now(timezone.utc).isoformat(),
                    notes=notes_text,
                )
                new_state = self.state_manager.apply_sync_case_a(entry, current_state)
            elif sync_case == "B":
                new_state = self.state_manager.apply_sync_case_b(
                    problem_number=info.problem_number,
                    language=info.language,
                    notes=notes_text,
                    state=current_state,
                )
            else:  # Case C
                new_state = self.state_manager.apply_sync_case_c(
                    problem_number=info.problem_number,
                    new_language=info.language,
                    state=current_state,
                )

            # Save state BEFORE staging
            save_res = self.state_manager.save_state(new_state)
            if not save_res.success:
                logging.error("Pre-staging save_state failed: %s", save_res.message)

            # Save root README BEFORE staging
            if self.repo_readme_manager and self.repository_manager.repo_path:
                content = self.repo_readme_manager.generate(new_state)
                readme_path = self.repository_manager.repo_path / "README.md"
                self.repo_readme_manager.write(readme_path, content)

            logging.info("[PHASE_17A] Finalized state & root README on disk before staging (%d solved)", new_state.total_solved)
            return new_state
        except Exception as exc:
            logging.error("Failed to finalize state & root README: %s", exc)
            return None

    def _show_success(self, creation_result, info: ProblemInfo) -> None:
        """
        Displays the success banner and reveals the Sync panel.

        Per Phase 15 spec:
          • Editor is NOT cleared — user can review what was written.
          • Document is marked clean (is_modified() → False).
          • Success banner shows folder name.
          • Preview, language, and metadata sections remain visible.
          • Sync panel slides in with auto-generated commit message.
        """
        # Mark editor as clean — contents are now the saved version on disk
        self.code_editor.mark_clean()

        self.success_label.setText(
            f"✓  {creation_result.folder_path.name}/ created successfully."
        )
        self.success_banner.show()

        # Prepare sync panel
        self.commit_msg_input.setText(
            self.repository_manager.build_commit_message(
                info.problem_number, info.problem_title
            )
        )
        self.sync_panel.show()
        self.sync_result_label.setText("")

    # ── Sync flow ──────────────────────────────────────────────────────────────

    def _on_sync(self) -> None:
        """Triggered by 'Sync to GitHub' button."""
        if not self._last_creation_result or not self._last_problem_info:
            return

        commit_msg = self.commit_msg_input.text().strip()
        if not commit_msg:
            self._set_sync_status("Please enter a commit message.", "warning")
            return

        info          = self._last_problem_info
        creation      = self._last_creation_result
        folder_path   = creation.folder_path
        solution_file = self.solution_manager.get_solution_file_path(info)
        readme_file   = self.solution_manager.get_readme_path(info)
        folder_name   = self.solution_manager.generate_folder_name(info)

        # Ensure state file and root README are 100% updated on disk before staging
        explanation = self._build_solution_explanation()
        notes       = self._build_solution_notes()
        self._finalize_state_and_readme(info, explanation, notes)

        sync_request = SyncRequest(
            folder_path    = folder_path,
            solution_file  = solution_file,
            readme_file    = readme_file,
            folder_name    = folder_name,
            commit_request = CommitRequest(message=commit_msg),
        )

        self.sync_btn.setEnabled(False)
        self._set_sync_status("Starting sync…", "warning")

        self._sync_worker = SyncWorker(self.repository_manager, sync_request)
        self._sync_worker.progress.connect(self._on_sync_progress)
        self._sync_worker.result_ready.connect(self._on_sync_result)
        self._sync_worker.start()

    def _on_sync_progress(self, msg: str) -> None:
        self._set_sync_status(msg, "warning")

    def _on_sync_result(self, result) -> None:
        """
        Handles PushResult from SyncWorker.

        Phase 17A Strict Rule:
        NO REPOSITORY FILES MAY BE MODIFIED AFTER PUSH SUCCEEDS.
        """
        self.sync_btn.setEnabled(True)

        if result.success:
            self._set_sync_status(f"✓  {result.message}", "success")

            # Rebuild SQLite cache directly from disk state
            if self.state_manager and self.database_manager:
                latest_state = self.state_manager.load_state()
                if latest_state:
                    db_res = self.database_manager.rebuild_cache_from_state(latest_state)
                    if not db_res.success:
                        logging.warning("SQLite cache rebuild warning: %s", db_res.message)

            self._reset(force=True)
            self._update_duplicate_status()
        else:
            self._set_sync_status(f"✗  {result.message}", "error")

    def showEvent(self, event) -> None:
        """Refreshes status label and default language when page becomes visible or workspace switches."""
        super().showEvent(event)
        self._update_duplicate_status()
        if self._current_metadata is None:
            self._select_language(self._session_language)

    def _on_persist_result(self, result) -> None:
        """Receives DatabaseTransactionResult from PersistWorker."""
        if not result.success:
            logging.error("Persist after sync failed: %s", result.message)
            self._set_sync_status(
                f"⚠  Sync succeeded but history could not be saved: {result.message}",
                "warning",
            )

    # ── Build helpers ─────────────────────────────────────────────────────────

    def _build_solution_explanation(self) -> Optional[str]:
        """Builds solution explanation from explanation editor content."""
        content = self.explanation_editor.toPlainText()
        if not content.strip():
            return None
        return content.strip()

    def _build_solution_notes(self) -> Optional[SolutionNotes]:
        """Builds SolutionNotes from the notes editor content."""
        content = self.notes_editor.toPlainText()
        if not content.strip():
            return None
        return SolutionNotes(
            content    = content,
            created_at = datetime.now(timezone.utc).isoformat(),
        )

    def _build_problem_info(self) -> ProblemInfo:
        """Builds ProblemInfo from current metadata and selected language."""
        meta = self._current_metadata
        return ProblemInfo(
            problem_number = meta.problem_number,
            problem_slug   = meta.problem_slug,
            problem_title  = meta.problem_title,
            language       = self._selected_language,
            difficulty     = meta.difficulty,
        )

    # ── Manual metadata entry ────────────────────────────────────────────

    def _on_manual_entry(self) -> None:
        """
        Reads the manual entry fields, validates them via validate_manual_entry(),
        and converts the result into a ProblemMetadata.

        After this call, _current_metadata is set to a ProblemMetadata identical
        to what GraphQL would return.  The remainder of the pipeline does NOT know
        whether metadata came from GraphQL or manual entry — zero branching.
        """
        try:
            number = int(self._manual_number_input.text().strip())
        except ValueError:
            self._set_status("Problem number must be a positive integer.", "error")
            return

        entry = ManualMetadataEntry(
            problem_number=number,
            problem_title=self._manual_title_input.text().strip(),
            problem_slug=self._manual_slug_input.text().strip(),
            difficulty=self._manual_difficulty_combo.currentText(),
            url=self._manual_url_input.text().strip(),
        )
        result = validate_manual_entry(entry)
        if not result.success:
            self._set_status(f"Manual entry invalid: {result.message}", "error")
            return

        # From this point the pipeline is identical to after a successful GraphQL fetch
        self.manual_entry_section.hide()
        self._current_metadata = result.metadata
        self._populate_preview(result.metadata)
        self.status_label.hide()

    # ── Unsaved-changes guard ─────────────────────────────────────────────────

    def _warn_unsaved(self, action: str) -> bool:
        """
        If the editor has unsaved code, asks for confirmation.

        Returns True if safe to proceed (no unsaved changes, or user agreed).
        Returns False if user wants to keep editing.

        Parameters
        ──────────
        action  Short description of the destructive action (shown in dialog).
        """
        if not self.code_editor.is_modified():
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved Code in Editor",
            f"You have unsaved code in the editor.\n\n{action}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    # ── Reset ─────────────────────────────────────────────────────────────────

    def _reset(self, force: bool = False) -> None:
        """Resets the entire form. Warns if editor has unsaved code unless force=True."""
        if not force and not self._warn_unsaved("Clear everything and start over?"):
            return

        self._current_metadata     = None
        self._last_creation_result = None
        self._last_problem_info    = None
        self._template_content     = ""

        self.lookup_input.clear()
        self.explanation_editor.clear()
        self.notes_editor.clear()
        self._manual_number_input.clear()
        self._manual_title_input.clear()
        self._manual_slug_input.clear()
        self._manual_url_input.clear()
        self._manual_difficulty_combo.setCurrentIndex(0)
        self.preview_number.setText("")
        self.preview_title.setText("")
        self.preview_slug.setText("")
        self.preview_folder.setText("")

        # Clear editor without triggering modification flag
        self.code_editor.set_content("")

        self.preview_card.hide()
        self.lang_section.hide()
        self.editor_section.hide()
        self.explanation_section.hide()
        self.notes_section.hide()
        self.action_section.hide()
        self.success_banner.hide()
        self.sync_panel.hide()
        self.sync_result_label.setText("")
        self.status_label.hide()
        self.manual_entry_section.hide()
        self.create_btn.show()

        self._select_language(self._session_language)

    # ── Manual metadata entry ────────────────────────────────────────────

    def _on_manual_entry(self) -> None:
        """
        Reads the manual entry fields, validates them via validate_manual_entry(),
        and converts the result into a ProblemMetadata.

        After this call, _current_metadata is set to a ProblemMetadata identical
        to what GraphQL would return.  The remainder of the pipeline does NOT know
        whether metadata came from GraphQL or manual entry — zero branching.
        """
        try:
            number = int(self._manual_number_input.text().strip())
        except ValueError:
            self._set_status("Problem number must be a positive integer.", "error")
            return

        entry = ManualMetadataEntry(
            problem_number=number,
            problem_title=self._manual_title_input.text().strip(),
            problem_slug=self._manual_slug_input.text().strip(),
            difficulty=self._manual_difficulty_combo.currentText(),
            url=self._manual_url_input.text().strip(),
        )
        result = validate_manual_entry(entry)
        if not result.success:
            self._set_status(f"Manual entry invalid: {result.message}", "error")
            return

        # From this point the pipeline is identical to after a successful GraphQL fetch
        self.manual_entry_section.hide()
        self._current_metadata = result.metadata
        self._populate_preview(result.metadata)
        self.status_label.hide()




    # ── Unsaved-changes guard ─────────────────────────────────────────────────

    def _warn_unsaved(self, action: str) -> bool:
        """
        If the editor has unsaved code, asks for confirmation.

        Returns True if safe to proceed (no unsaved changes, or user agreed).
        Returns False if user wants to keep editing.

        Parameters
        ──────────
        action  Short description of the destructive action (shown in dialog).
        """
        if not self.code_editor.is_modified():
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved Code in Editor",
            f"You have unsaved code in the editor.\n\n{action}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    # ── Utilities ─────────────────────────────────────────────────────────────

    def _update_line_count(self, block_count: int) -> None:
        """Updates the line count label in the editor header."""
        self.line_count_label.setText(
            f"{block_count} line{'s' if block_count != 1 else ''}"
        )

    def _set_status(self, text: str, kind: str = "muted") -> None:
        """Updates the fetch-area status label with a ThemeManager color."""
        token_map = {
            "info":    "muted",
            "success": "success",
            "warning": "warning",
            "error":   "error",
            "muted":   "muted",
        }
        color = theme.color(token_map.get(kind, "muted"))
        self.status_label.setStyleSheet(f"font-size: 12px; color: {color};")
        self.status_label.setText(text)
        self.status_label.show()

    def _set_sync_status(self, text: str, kind: str = "muted") -> None:
        """Updates the sync result label with a ThemeManager color."""
        token_map = {
            "info":    "muted",
            "success": "success",
            "warning": "warning",
            "error":   "error",
            "muted":   "muted",
        }
        color = theme.color(token_map.get(kind, "muted"))
        self.sync_result_label.setStyleSheet(f"font-size: 12px; color: {color};")
        self.sync_result_label.setText(text)

    # ── Theme handling ─────────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """
        Re-applies dynamic inline styles after a theme switch.

        IMPORTANT: This callback must NEVER touch editor contents.
        Only visual chrome (badge colors, label colors) is refreshed.
        """
        # Difficulty badge
        if self._diff_badge is not None:
            refresh_difficulty_badge(self._diff_badge, self._diff_value)

        # Success banner label
        if self._success_label is not None:
            refresh_banner_label(self._success_label)

        # Preview label inline styles
        self.preview_number.setStyleSheet(
            f"font-size: 22px; font-weight: 800; color: {theme.color('text')};"
        )
        self.preview_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {theme.color('primary')};"
        )
        self.preview_folder.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {theme.color('secondary')}; "
            "font-family: 'JetBrains Mono', 'Cascadia Code', 'Consolas', monospace;"
        )
