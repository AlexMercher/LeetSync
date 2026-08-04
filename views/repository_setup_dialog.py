"""
views/repository_setup_dialog.py
──────────────────────────────────────────────────────────────────────────────
Repository provisioning dialog (Phase 14: UI refactored).

No styling is hardcoded. All colors via global QSS (object names /
button properties) or ThemeManager.color() for dynamic status text.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
    QFrame,
)

from core.repository_manager import RepositoryManager
from core.settings_manager import SettingsManager
from ui.theme import theme
from ui.components import (
    make_card_title,
    make_divider,
    make_ghost_btn,
    make_muted_label,
    make_primary_btn,
    make_section_header,
)


class CloneWorker(QThread):
    progress_update = Signal(str, int, int)
    finished_result = Signal(object)

    def __init__(
        self,
        repository_manager: RepositoryManager,
        url: str,
        branch: str,
    ) -> None:
        super().__init__()
        self.repository_manager = repository_manager
        self.url = url
        self.branch = branch

    def run(self) -> None:
        try:
            def progress_callback(status: str, current: int, total: int) -> None:
                self.progress_update.emit(status, current, total)

            result = self.repository_manager.provision_repository(
                self.url, self.branch, progress_callback
            )
            self.finished_result.emit(result)
        except Exception as exc:
            from core.repository_manager import ProvisionResult
            res = ProvisionResult(success=False, message=str(exc), error=exc)
            self.finished_result.emit(res)


class RepositorySetupDialog(QDialog):
    """Modal dialog for cloning a GitHub repository into the workspace."""

    def __init__(
        self,
        repository_manager: RepositoryManager,
        settings_manager: SettingsManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.repository_manager = repository_manager
        self.settings_manager = settings_manager
        self.worker = None
        self._setup_ui()
        theme.register(self._on_theme_changed)

    def closeEvent(self, event) -> None:
        """Unregister theme callback when dialog closes to prevent stale refs."""
        theme.unregister(self._on_theme_changed)
        super().closeEvent(event)

    # ── UI construction ──────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setWindowTitle("Repository Setup")
        self.setMinimumWidth(540)
        self.setMinimumHeight(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        # ── Title area ───────────────────────────────────────────────────
        layout.addWidget(make_card_title("Provision Git Repository"))
        layout.addWidget(
            make_muted_label(
                "Enter the GitHub repository URL and target branch to clone into your workspace."
            )
        )
        layout.addWidget(make_divider())

        # ── URL field ────────────────────────────────────────────────────
        layout.addWidget(make_section_header("GitHub Repository URL"))
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://github.com/Username/Repo.git")
        self.url_input.setToolTip("HTTPS URL of the GitHub repository to clone")
        layout.addWidget(self.url_input)

        # ── Branch field ─────────────────────────────────────────────────
        layout.addWidget(make_section_header("Branch"))
        self.branch_input = QLineEdit("main")
        self.branch_input.setToolTip("Branch to clone and track (e.g. main, master)")
        layout.addWidget(self.branch_input)

        # ── Progress bar (hidden until clone starts) ─────────────────────
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        # ── Status label ─────────────────────────────────────────────────
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("muted_label")
        self.status_label.hide()
        layout.addWidget(self.status_label)

        layout.addSpacerItem(
            QSpacerItem(20, 20, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )

        # ── Buttons ──────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        self.cancel_btn = make_ghost_btn("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.clone_btn = make_primary_btn("Clone Repository")
        self.clone_btn.clicked.connect(self.start_cloning)
        btn_row.addWidget(self.clone_btn)

        layout.addLayout(btn_row)

    # ── Clone logic ───────────────────────────────────────────────────────

    def start_cloning(self) -> None:
        url = self.url_input.text().strip()
        branch = self.branch_input.text().strip()

        if not url:
            QMessageBox.warning(self, "Invalid URL", "Please enter a valid GitHub repository URL.")
            return
        if not branch:
            QMessageBox.warning(self, "Invalid Branch", "Please enter a valid branch name.")
            return

        # Disable inputs while cloning
        self.url_input.setEnabled(False)
        self.branch_input.setEnabled(False)
        self.clone_btn.setEnabled(False)
        self.progress_bar.show()
        self.status_label.show()
        self._set_status("Preparing to clone…", "info")

        self.worker = CloneWorker(self.repository_manager, url, branch)
        self.worker.progress_update.connect(self.on_progress)
        self.worker.finished_result.connect(self.on_result)
        self.worker.start()

    def on_progress(self, status: str, current: int, total: int) -> None:
        self._set_status(status, "info")
        if total > 0:
            self.progress_bar.setValue(int((current / total) * 100))

    def on_result(self, result) -> None:
        if result.success:
            self._set_status("Repository cloned successfully!", "success")
            self.progress_bar.setValue(100)

            self.settings_manager.set("workspace", "remote_url", result.remote_url)
            self.settings_manager.set("workspace", "branch", result.branch)
            self.settings_manager.save_settings()

            self.accept()
        else:
            self._set_status(f"Error: {result.message}", "error")
            self.progress_bar.hide()

            self.url_input.setEnabled(True)
            self.branch_input.setEnabled(True)
            self.clone_btn.setEnabled(True)

    def _set_status(self, text: str, kind: str = "info") -> None:
        """Sets status text with a color from ThemeManager."""
        token_map = {
            "info":    "muted",
            "success": "success",
            "warning": "warning",
            "error":   "error",
        }
        color = theme.color(token_map.get(kind, "muted"))
        self.status_label.setText(text)
        self.status_label.setStyleSheet(
            f"font-size: 12px; color: {color}; font-weight: 600;"
        )
        self.status_label.show()

    # ── Theme handling ─────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """Dialog is modal and short-lived — no special refresh needed."""
        pass
