"""
views/settings_view.py
──────────────────────────────────────────────────────────────────────────────
Settings page (Phase 14: UI refactored).

Styling rules
─────────────
  • Zero hardcoded colors.
  • All QSS styling from global stylesheet (object names / widget types).
  • Live theme switching: saving the Theme setting immediately applies the
    new theme to the root widget via ThemeManager.set_theme().
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
    QFrame,
)

from core.settings_manager import SettingsManager
from ui.theme import theme
from ui.components import (
    make_card,
    make_card_title,
    make_danger_btn,
    make_divider,
    make_ghost_btn,
    make_page_subtitle,
    make_page_title,
    make_primary_btn,
    make_secondary_btn,
    make_section_header,
)


class SettingsView(QWidget):
    """Settings page – workspace, git, UI, and LeetCode preferences."""

    def __init__(
        self,
        settings_manager: SettingsManager = None,
        workspace_manager=None,
    ) -> None:
        super().__init__()
        self.settings_manager = (
            settings_manager if settings_manager else SettingsManager()
        )
        self.workspace_manager = workspace_manager
        self.setup_ui()
        self.load_from_manager()
        theme.register(self._on_theme_changed)

    # ── UI construction ──────────────────────────────────────────────────

    def setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        container = QWidget()
        self._content = QVBoxLayout(container)
        self._content.setContentsMargins(28, 28, 28, 28)
        self._content.setSpacing(20)
        scroll.setWidget(container)

        # ── Header ──────────────────────────────────────────────────────
        self._content.addWidget(make_page_title("Settings"))
        self._content.addWidget(
            make_page_subtitle("Configure workspace, Git, appearance, and LeetCode preferences.")
        )
        self._content.addWidget(make_divider())

        # ── Workspace card ───────────────────────────────────────────────
        workspace_card = self._make_settings_card("Workspace")
        ws_form = QFormLayout()
        ws_form.setSpacing(10)
        ws_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.workspace_root_input = QLineEdit()
        self.workspace_root_input.setPlaceholderText("e.g. C:/LeetSync/workspace")
        self.workspace_root_input.setToolTip("Absolute path to the LeetSync workspace root directory")

        self.workspace_browse_btn = make_secondary_btn("Browse…", tooltip="Choose workspace folder")
        self.workspace_browse_btn.clicked.connect(self.browse_workspace)

        ws_row = QHBoxLayout()
        ws_row.setSpacing(8)
        ws_row.addWidget(self.workspace_root_input)
        ws_row.addWidget(self.workspace_browse_btn)

        ws_form.addRow("Workspace Root:", ws_row)
        workspace_card.layout().addLayout(ws_form)
        self._content.addWidget(workspace_card)

        # ── Git card ─────────────────────────────────────────────────────
        git_card = self._make_settings_card("Git")
        self.auto_commit_checkbox = QCheckBox("Auto Commit on solution creation")
        self.auto_commit_checkbox.setToolTip("Automatically stage and commit after a solution is created")
        self.auto_push_checkbox = QCheckBox("Auto Push to GitHub")
        self.auto_push_checkbox.setToolTip("Automatically push commits to the remote origin")
        git_card.layout().addWidget(self.auto_commit_checkbox)
        git_card.layout().addWidget(self.auto_push_checkbox)
        self._content.addWidget(git_card)

        # ── UI / Appearance card ──────────────────────────────────────────
        ui_card = self._make_settings_card("Appearance")
        ui_form = QFormLayout()
        ui_form.setSpacing(10)
        ui_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["dark", "light"])
        self.theme_combo.setToolTip("Switch between Dark (Catppuccin Mocha) and Light (Catppuccin Latte) themes")

        self.font_size_combo = QComboBox()
        self.font_size_combo.addItems(["small", "medium", "large"])
        self.font_size_combo.setToolTip("Adjust base font size for the application")

        ui_form.addRow("Theme:", self.theme_combo)
        ui_form.addRow("Font Size:", self.font_size_combo)
        ui_card.layout().addLayout(ui_form)
        self._content.addWidget(ui_card)

        # ── LeetCode card ─────────────────────────────────────────────────
        lc_card = self._make_settings_card("LeetCode")
        lc_form = QFormLayout()
        lc_form.setSpacing(10)
        lc_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.language_combo = QComboBox()
        self.language_combo.addItems(["C++", "Python", "Java", "JavaScript", "Go", "Rust"])
        self.language_combo.setToolTip("Default programming language for new solutions")

        lc_form.addRow("Default Language:", self.language_combo)
        lc_card.layout().addLayout(lc_form)
        self._content.addWidget(lc_card)

        # ── Spacer ────────────────────────────────────────────────────────
        self._content.addSpacerItem(
            QSpacerItem(20, 20, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )

        # ── Action buttons ────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.save_btn = make_primary_btn("Save Settings", tooltip="Save and apply all settings")
        self.save_btn.clicked.connect(self.save_settings)

        self.reset_btn = make_danger_btn("Reset to Defaults", tooltip="Discard all settings and restore defaults")
        self.reset_btn.clicked.connect(self.reset_settings)

        self.cancel_btn = make_ghost_btn("Cancel", tooltip="Discard unsaved changes")
        self.cancel_btn.clicked.connect(self.cancel_settings)

        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.reset_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch()
        self._content.addLayout(btn_row)

    def _make_settings_card(self, title: str) -> QWidget:
        """Creates a settings section card with a title and divider."""
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        layout.addWidget(make_card_title(title))
        layout.addWidget(make_divider())
        return card

    # ── Data loading ──────────────────────────────────────────────────────

    def load_from_manager(self) -> None:
        """Loads settings from SettingsManager into the UI fields."""
        settings = self.settings_manager.get_all()

        self.workspace_root_input.setText(
            settings.get("workspace", {}).get("root", "")
        )

        git = settings.get("git", {})
        self.auto_commit_checkbox.setChecked(git.get("auto_commit", True))
        self.auto_push_checkbox.setChecked(git.get("auto_push", True))

        ui = settings.get("ui", {})
        self.theme_combo.setCurrentText(ui.get("theme", "dark"))
        self.font_size_combo.setCurrentText(ui.get("font_size", "medium"))

        leetcode = settings.get("leetcode", {})
        self.language_combo.setCurrentText(
            leetcode.get("default_language", "C++")
        )

    # ── Actions ───────────────────────────────────────────────────────────

    def browse_workspace(self) -> None:
        """Opens a folder picker to select the workspace folder."""
        folder = QFileDialog.getExistingDirectory(self, "Select Workspace Folder")
        if folder:
            self.workspace_root_input.setText(folder)

    def save_settings(self) -> None:
        """Saves current UI values to SettingsManager and applies the theme live."""
        new_root = self.workspace_root_input.text().strip()
        self.settings_manager.set("workspace", "root", new_root)
        self.settings_manager.set("git", "auto_commit", self.auto_commit_checkbox.isChecked())
        self.settings_manager.set("git", "auto_push", self.auto_push_checkbox.isChecked())

        new_theme = self.theme_combo.currentText()
        self.settings_manager.set("ui", "theme", new_theme)
        self.settings_manager.set("ui", "font_size", self.font_size_combo.currentText())
        self.settings_manager.set("leetcode", "default_language", self.language_combo.currentText())

        self.settings_manager.save_settings()
        self.settings_manager.load_settings()
        self.load_from_manager()

        # ── Live theme switching ──────────────────────────────────────────
        # Apply to root window immediately — purely visual, no backend involved.
        root = self.window()
        if root:
            theme.set_theme(new_theme, root_widget=root)
        else:
            theme.set_theme(new_theme, root_widget=QApplication.instance())

        # ── Optional workspace initialization ─────────────────────────────
        if self.workspace_manager and new_root:
            root_path = Path(new_root).resolve()
            if not root_path.exists() or not (root_path / "repository").exists():
                reply = QMessageBox.question(
                    self,
                    "Initialize Workspace?",
                    f"The workspace at '{new_root}' does not exist or is not fully initialized.\n\n"
                    "Do you want to initialize it now?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self.workspace_manager.initialize_workspace(str(root_path))
            else:
                self.workspace_manager.load_workspace()

        # Trigger shared workspace initialization and context reload
        root_window = self.window()
        if root_window and hasattr(root_window, "initialize_workspace_context"):
            root_window.initialize_workspace_context()

    def reset_settings(self) -> None:
        """Resets the UI fields to default values without saving."""
        self.settings_manager.reset_to_defaults()
        self.load_from_manager()

    def cancel_settings(self) -> None:
        """Discards unsaved changes by reloading from disk."""
        self.settings_manager.load_settings()
        self.load_from_manager()

    # ── Theme handling ─────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """No dynamic inline styles on this view — QSS handles everything."""
        pass
