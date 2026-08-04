"""
views/dashboard_view.py
──────────────────────────────────────────────────────────────────────────────
Dashboard page – shows repository status and quick stats.

Styling rules
─────────────
  • Zero hardcoded colors.  All styling from global QSS (object names /
    button properties) or from ThemeManager.color() for dynamic values.
  • Registers _on_theme_changed() with ThemeManager for live theme refresh.
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.database_manager import DatabaseManager
from core.repository_manager import RepositoryManager
from core.settings_manager import SettingsManager
from core.health_manager import HealthManager
from ui.theme import theme
from ui.components import (
    make_card,
    make_card_title,
    make_count_badge,
    make_danger_btn,
    make_divider,
    make_muted_label,
    make_mono_label,
    make_page_subtitle,
    make_page_title,
    make_primary_btn,
    make_section_card,
    make_section_header,
    make_stat_card,
    make_status_badge,
    refresh_stat_card_accent,
    update_stat_card,
)


class DashboardView(QWidget):
    """Dashboard page – repository overview and submission quick-stats."""

    def __init__(
        self,
        database_manager: Optional[DatabaseManager] = None,
        repository_manager: Optional[RepositoryManager] = None,
        settings_manager: Optional[SettingsManager] = None,
        health_manager: Optional[HealthManager] = None,
    ) -> None:
        super().__init__()
        self.database_manager    = database_manager
        self.repository_manager  = repository_manager
        self.settings_manager    = settings_manager
        self.health_manager      = health_manager

        self._theme_applied = False  # handled by ui.bootstrap now, kept for safety
        self._setup_ui()
        theme.register(self._on_theme_changed)

    # ── UI construction ──────────────────────────────────────────────────

    def _setup_ui(self) -> None:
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
        title = make_page_title("Dashboard")
        self._content.addWidget(title)

        subtitle = make_page_subtitle(
            "Overview of your LeetCode repository and submission activity."
        )
        self._content.addWidget(subtitle)
        self._content.addWidget(make_divider())

        # ── Quick-stat row ───────────────────────────────────────────────
        self._total_card  = make_stat_card("Total Submissions", "—", "primary")
        self._easy_card   = make_stat_card("Easy", "—", "success")
        self._medium_card = make_stat_card("Medium", "—", "warning")
        self._hard_card   = make_stat_card("Hard", "—", "error")

        stat_row = QHBoxLayout()
        stat_row.setSpacing(12)
        for card in (self._total_card, self._easy_card, self._medium_card, self._hard_card):
            stat_row.addWidget(card, 1)
        self._content.addLayout(stat_row)

        # ── Repository info card ─────────────────────────────────────────
        repo_card = make_card()
        repo_layout = QVBoxLayout(repo_card)
        repo_layout.setContentsMargins(20, 16, 20, 16)
        repo_layout.setSpacing(12)

        repo_header_row = QHBoxLayout()
        repo_header_row.setSpacing(8)
        repo_header_row.addWidget(make_card_title("Repository Information"))
        repo_header_row.addStretch()

        # Status badge (shows Git/No Git)
        self._git_badge = make_status_badge("Checking…", "info")
        repo_header_row.addWidget(self._git_badge)
        repo_layout.addLayout(repo_header_row)
        repo_layout.addWidget(make_divider())

        # Info grid
        grid = QVBoxLayout()
        grid.setSpacing(10)

        self._repo_name_row   = self._make_info_row("Repository", "—")
        self._repo_path_row   = self._make_info_row("Path", "—")
        self._branch_row      = self._make_info_row("Branch", "—")
        self._status_row      = self._make_info_row("Status", "—")
        self._health_row      = self._make_info_row("Health", "—")

        for row in (
            self._repo_name_row,
            self._repo_path_row,
            self._branch_row,
            self._status_row,
            self._health_row,
        ):
            grid.addLayout(row)

        repo_layout.addLayout(grid)

        # Setup Repository button (hidden when repo is already configured)
        self.setup_repo_btn = make_primary_btn(
            "Setup Repository",
            tooltip="Clone or link a GitHub repository to this workspace",
        )
        self.setup_repo_btn.clicked.connect(self.setup_repository)
        self.setup_repo_btn.hide()
        repo_layout.addWidget(self.setup_repo_btn)

        self._content.addWidget(repo_card)
        self._content.addStretch()

    def _make_info_row(self, label: str, value: str) -> QHBoxLayout:
        """Creates a label-value row pair. Stores value label for later updates."""
        row = QHBoxLayout()
        row.setSpacing(12)

        key_lbl = make_section_header(label)
        key_lbl.setFixedWidth(110)
        row.addWidget(key_lbl)

        val_lbl = make_mono_label(value)
        val_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        val_lbl.setWordWrap(True)
        row.addWidget(val_lbl, 1)

        # Store reference on the layout object for later value updates
        row._value_label = val_lbl
        return row

    # ── Public API ────────────────────────────────────────────────────────

    def setup_repository(self) -> None:
        """Launches the repository provisioning dialog."""
        from views.repository_setup_dialog import RepositorySetupDialog
        dialog = RepositorySetupDialog(
            self.repository_manager, self.settings_manager, self
        )
        if dialog.exec_():
            self.refresh_ui()

    def refresh_ui(self) -> None:
        """Refreshes all displayed data from the managers."""
        self._refresh_stats()
        self._refresh_repo()

    def _refresh_stats(self) -> None:
        """Pulls quick stats from DatabaseManager."""
        if not self.database_manager:
            return
        try:
            snap = self.database_manager.statistics_snapshot()
            update_stat_card(self._total_card,  str(snap.total_submissions))
            update_stat_card(self._easy_card,   str(snap.easy))
            update_stat_card(self._medium_card, str(snap.medium))
            update_stat_card(self._hard_card,   str(snap.hard))
        except Exception as exc:
            logging.warning("DashboardView: stats error: %s", exc)

    def _refresh_repo(self) -> None:
        """Pulls repository info from RepositoryManager."""
        if not self.repository_manager:
            return

        self.repository_manager.refresh_repository()

        name   = self.repository_manager.get_repository_name()
        path   = (
            str(self.repository_manager.repo_path)
            if self.repository_manager.repo_path
            else "Not Set"
        )
        is_git = self.repository_manager.is_git_repository()
        branch = self.repository_manager.get_default_branch()
        status = self.repository_manager.get_repository_status()

        self._repo_name_row._value_label.setText(name)
        self._repo_path_row._value_label.setText(path)
        self._branch_row._value_label.setText(branch)
        self._status_row._value_label.setText(status)

        # Update git status badge
        if is_git:
            self._git_badge.setText("Git ✓")
            self._git_badge._kind = "success"
            from ui.components import _apply_status_badge_style
            _apply_status_badge_style(self._git_badge, "success")
            self.setup_repo_btn.hide()
        else:
            self._git_badge.setText("No Git")
            self._git_badge._kind = "warning"
            from ui.components import _apply_status_badge_style
            _apply_status_badge_style(self._git_badge, "warning")
            self.setup_repo_btn.show()

        # Update health indicator — only when health_manager is available
        if self.health_manager and is_git:
            report = self.health_manager.check_repository_health()
            mode = report.mode
            if mode == "protected":
                self._health_row._value_label.setText("⛔ Protected")
            elif mode == "initializing":
                self._health_row._value_label.setText("🚀 Initializing")
            elif mode == "offline":
                self._health_row._value_label.setText("⚠ Offline")
            else:
                self._health_row._value_label.setText("✓ Healthy")
        elif not is_git:
            self._health_row._value_label.setText("— No repository")
        else:
            self._health_row._value_label.setText("—")

    # ── Theme handling ────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """Re-applies all dynamic inline styles after a theme switch."""
        for card in (self._total_card, self._easy_card, self._medium_card, self._hard_card):
            refresh_stat_card_accent(card)
        # Badge colors are dynamic inline styles – re-apply current kind
        from ui.components import _apply_status_badge_style
        kind = getattr(self._git_badge, "_kind", "info")
        _apply_status_badge_style(self._git_badge, kind)

    # ── Qt events ─────────────────────────────────────────────────────────

    def showEvent(self, event) -> None:
        """Refreshes data whenever the page becomes visible."""
        super().showEvent(event)
        self.refresh_ui()
